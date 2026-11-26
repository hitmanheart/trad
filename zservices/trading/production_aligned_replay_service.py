"""
文件路径：zservices/trading/production_aligned_replay_service.py
文件名：production_aligned_replay_service.py
文件职责：
- 提供“生产对齐回放外壳”的稳定服务入口；
- 明确区分“历史证据回放 / 补缺口回放 / 用当前正式主链重建整段历史”三种语义；
- 维护回放运行态、唯一进程锁与低风险 resume，方便 UI / CLI / 新人统一查看。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
import uuid
from collections.abc import Mapping, MutableMapping, Sequence
from contextlib import ExitStack, nullcontext
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL,
    RL_SERVING_DATE_SEMANTICS as REPLAY_RL_SERVING_DATE_SEMANTICS,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zinfra.utils.process_lock import try_acquire_process_lock
from zservices.accounting.account_snapshot_service import (
    ACCOUNT_EVENT_ORDERING_SEMANTICS,
    ACCOUNT_VALUATION_SEMANTICS,
    SEAT_POSITION_ORDERING_SEMANTICS,
)
from zservices.data.trad_data_snapshot_runtime import hold_unified_snapshot_read_lease
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1,
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    NAMED_SEAT_EXECUTION_SEMANTICS,
    SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES,
    build_named_seat_execution_market_snapshot,
    frozen_suspension_valuation_close,
    interpret_execution_input_identity,
)
from zservices.trading.offline_eval_history_source_policy import (
    build_report_provenance,
    resolve_offline_eval_artifact_path,
    stamp_offline_eval_artifact_identity,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    FROZEN_REPLAY_ACCOUNT_VALUATION_INPUT_SEMANTICS,
    append_prior_plan_fills_and_build_next_account_config,
    build_account_config_from_rolling_snapshot,
    build_replay_account_seats,
    inspect_static_research_seed_account_root,
    prepare_rolling_research_account,
    read_named_seat_replay_plan_set_digest,
)
from zservices.trading.stock_selector_config_registry import get_stock_selector_config_registry
from zservices.trading.trading_plan_backfill_service import (
    DEFAULT_BACKFILL_TRADER_TYPES,
    backfill_missing_trader_plans,
    plan_path_for,
    snapshot_path_for,
)
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    build_cost_model_snapshot,
    build_executable_orders_from_signals,
    generate_trading_plan_for_date,
    try_build_trading_plan_generation_config_from_ssot,
)
from zservices.trading.trading_plan_generation_shared import (
    build_plan_summary,
    build_success_trading_plan_result,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    ORDER_REPLAY_INITIAL_ACCOUNT_SEMANTICS,
    ResolvedCostModel,
    generate_trading_plan_offline_evaluation_report,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]
RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "production_aligned_replay_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "production_aligned_replay_history"
RUNTIME_STATUS_PATH = RUNTIME_DIR / "production_aligned_replay_runtime.json"
LOCK_PATH = RUNTIME_DIR / "locks" / "production_aligned_replay.lock"
GENERATED_PLAN_ROOT = RUNTIME_DIR / "production_aligned_replay_generated_plans"
REPLAY_OFFLINE_EVAL_SEED_RELATIVE_PATH = Path("research_inputs") / "fair25d_evidence_seed.json"
REPLAY_MARKET_ENV_EVIDENCE_SEMANTICS = "replay_bound_pit_only_v1"
REPLAY_SELECTOR_INPUT_FREEZE_SEMANTICS = "run_local_selector_snapshot_copy_v1"
REPLAY_SECTOR_INPUT_FREEZE_SEMANTICS = "run_scoped_sector_calibration_v1"
# Preserve the recorded valuation identity for downstream equal-seat replays.
_FORMAL_CURRENT_EQUAL_SEAT_NAV_SEMANTICS = "policy_raw_equal_seat_200k_four_50k_nav_v2"
REPLAY_BOUND_MARKET_ENV_INPUT_FREEZE_SEMANTICS = "run_scoped_bound_market_env_csv_v1"
RL_INCIDENCE_REGISTRY_PATH = RUNTIME_DIR / "trader_rl_incumbent_registry.json"
# Replay emits immutable input/evidence facts under this name.  The old
# ``fairness_window_qualification`` key is history-only and is never written
# by new runs, because final promotion qualification belongs to policy-RAW
# compare and is produced once by its canonical builder.
REPLAY_WINDOW_COVERAGE_FACTS_KEY = "replay_window_coverage_facts"
LEGACY_REPLAY_QUALIFICATION_KEY = "fairness_window_qualification"

SUPPORTED_REPLAY_MODES = {
    "historical_artifacts_only",
    "rebuild_missing_artifacts",
    "rebuild_all_with_current_incumbents",
}
SUPPORTED_WINDOW_SAMPLING = {"latest_only", "weekly"}
DEFAULT_RUNTIME_CHANNEL = "official"
MAX_RUNTIME_CHANNEL_LENGTH = 96
_REGISTERED_RESEARCH_EXPERIMENT_FLAGS = frozenset(
    {
        "preserve_selector_candidate_order_v1",
        "research_candidate_budget_prelimit_v1",
    }
)
FORMAL_TRADING_PLAN_ROOT = Path("reports/trader_plans")
FORMAL_ACCOUNTING_ROOT = Path("runtime_data/accounting")
DERIVED_REPORT_BEST_EFFORT_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    KeyError,
    TypeError,
    ValueError,
    AttributeError,
)
RECOVERABLE_PRODUCTION_ALIGNED_REPLAY_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
SUPPORTED_ALIGNMENT_MODES = {
    "formal-current",
    "historical-baseline",
    "research-compare",
}
SUPPORTED_EVALUATION_SEAT_ALLOCATION_MODES = {"production", "equal_seat"}
POLICY_RAW_EVALUATION_TARGET_FIELDS = {
    "policy_raw_seat_local": "rl_target_position_seat_local",
    "policy_raw_seat_local_after_budget": "rl_target_position_seat_local_after_budget",
}
SUPPORTED_EVALUATION_TARGET_SOURCES = {
    "formal_current",
    *POLICY_RAW_EVALUATION_TARGET_FIELDS,
}
SHARED_EXECUTION_CONDITION_IDENTITY_VERSION = "production_aligned_shared_execution_conditions_v1"
LANE_PLAN_SET_IDENTITY_VERSION = "production_aligned_lane_plan_set_v1"
PRODUCTION_ALIGNED_REPLAY_REPORT_REVISION = "production_aligned_replay_report_v1"
FRA_COMPARISON_LANES = ("F", "R", "A")


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _read_json_dict(path: Path) -> JsonDict:
    try:
        if not path.exists():
            return {}
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _file_content_identity(path: Path) -> JsonDict:
    if not path.is_file():
        return {
            "status": "missing",
            "path": str(path).replace("\\", "/"),
            "facts_only": True,
        }
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        return {
            "status": "ok",
            "path": str(path).replace("\\", "/"),
            "size_bytes": int(path.stat().st_size),
            "content_digest": digest.hexdigest(),
            "facts_only": True,
        }
    except OSError as exc:
        return {
            "status": "error",
            "path": str(path).replace("\\", "/"),
            "reason": f"file_identity_read_error:{type(exc).__name__}",
            "facts_only": True,
        }


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _dict_value_or_empty(mapping: Mapping[str, object], key: str) -> JsonDict:
    value = mapping.get(key)
    return dict(value) if isinstance(value, dict) else {}


def _build_replay_bound_market_env_evidence_by_date(
    *,
    bound_market_env_identity: Mapping[str, object],
    trading_days: Sequence[str],
    registry_path: str | None = None,
) -> dict[str, JsonDict]:
    """Project frozen per-seat MarketEnv facts into plan diagnostics.

    RL serving already consumes the bound CSV frames through its context
    manager.  Plan generation needs the same facts for diagnostics, but must
    not read the mutable active pointer.  The stable seat is the existing
    plan-level display representative; all enabled seats are still loaded and
    validated before any day's evidence is returned.
    """
    from share.contracts.market_env_contracts import build_market_env_axis_probability_read
    from zservices.market_env.daily_facts_runtime import load_bound_market_env_daily_facts_frame
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        _load_replay_serving_input_profile,
    )

    enabled: dict[str, JsonDict] = {
        str(trader): dict(payload)
        for trader, payload in bound_market_env_identity.items()
        if isinstance(payload, Mapping) and str(payload.get("status") or "") != "disabled"
    }
    if not enabled:
        return {}

    def _as_float(value: object, default: float = 0.0) -> float:
        try:
            return float(str(value))
        except (TypeError, ValueError, OverflowError):
            return float(default)

    def _probabilities(row: Mapping[str, object]) -> dict[str, float]:
        raw = row.get("market_env_probability_distribution_json")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (TypeError, ValueError, json.JSONDecodeError):
                raw = {}
        if not isinstance(raw, Mapping):
            return {}
        return {
            str(key): max(0.0, min(1.0, _as_float(value)))
            for key, value in raw.items()
            if str(key).strip()
        }

    evidence_by_date: dict[str, JsonDict] = {}
    feature_profile_by_trader: dict[str, str] = {}
    if registry_path:
        for trader in enabled:
            meta, _ = _load_replay_serving_input_profile(
                registry_path=str(registry_path), trader=str(trader)
            )
            market_features = _dict_or_empty(meta.get("market_env_features"))
            preflight = _dict_or_empty(market_features.get("preflight"))
            feature_profile = str(
                preflight.get("feature_profile")
                or _dict_or_empty(market_features.get("coverage")).get("feature_profile")
                or ""
            ).strip()
            feature_profile_by_trader[trader] = feature_profile
    for trading_day in trading_days:
        day = str(trading_day)
        rows_by_trader: dict[str, JsonDict] = {}
        raw_rows_by_trader: dict[str, JsonDict] = {}
        for trader, identity in enabled.items():
            index_symbol = str(identity.get("index_symbol") or "").strip()
            model_version_id = str(identity.get("model_version_id") or "").strip()
            if not index_symbol or not model_version_id:
                raise ValueError(f"replay_bound_market_env_identity_invalid:{trader}")
            frame, diag = load_bound_market_env_daily_facts_frame(
                index_symbol=index_symbol,
                model_version_id=model_version_id,
                required_start_date=day,
                required_end_date=day,
                validate_trade_date_coverage=True,
            )
            if frame.empty:
                raise ValueError(
                    f"replay_bound_market_env_evidence_unavailable:{trader}:{diag.get('status')}"
                )
            raw_row = frame.iloc[-1].to_dict()
            rows_by_trader[trader] = {
                "status": "ready",
                "model_version_id": model_version_id,
                "index_symbol": index_symbol,
                "trade_date": day,
                "source": "replay_bound_market_env_daily_facts",
                "binding_semantics": "immutable_consumer_model_version",
                "loader_diag": dict(diag),
            }
            raw_rows_by_trader[trader] = {
                str(key): value.item() if hasattr(value, "item") else value
                for key, value in raw_row.items()
            }

        representative_trader = "stable" if "stable" in rows_by_trader else sorted(rows_by_trader)[0]
        representative = rows_by_trader[representative_trader]
        representative_row = raw_rows_by_trader[representative_trader]
        feature_profile = feature_profile_by_trader.get(representative_trader, "")
        probabilities = _probabilities(representative_row)
        axis = build_market_env_axis_probability_read(probabilities)
        evidence_by_date[day] = {
            "status": "success",
            "as_of_date": day,
            "start_date": day,
            "end_date": day,
            "index_symbol": str(representative.get("index_symbol") or ""),
            "model_version": str(representative.get("model_version_id") or ""),
            "feature_profile": feature_profile,
            "probability_distribution": probabilities,
            "probability_market_top1": str(axis.get("probability_market_top1") or ""),
            "probability_market_top1_probability": _as_float(axis.get("probability_market_top1_probability")),
            "probability_market_top2_margin": _as_float(axis.get("probability_market_top2_margin")),
            "probability_market_top2_margin_scope": str(axis.get("probability_market_top2_margin_scope") or ""),
            "probability_direction_top1": str(axis.get("probability_direction_top1") or ""),
            "probability_direction_top1_probability": _as_float(axis.get("probability_direction_top1_probability")),
            "probability_direction_confidence": _as_float(axis.get("probability_direction_confidence")),
            "probability_direction_top2_margin": _as_float(axis.get("probability_direction_top2_margin")),
            "probability_volatility_top1": str(axis.get("probability_volatility_top1") or ""),
            "probability_volatility_top1_probability": _as_float(axis.get("probability_volatility_top1_probability")),
            "probability_volatility_confidence": _as_float(axis.get("probability_volatility_confidence")),
            "probability_volatility_top2_margin": _as_float(axis.get("probability_volatility_top2_margin")),
            "probability_combined_state": str(axis.get("probability_combined_state") or ""),
            "probability_combined_confidence": _as_float(axis.get("probability_combined_confidence")),
            "probability_combined_margin": _as_float(axis.get("probability_combined_margin")),
            "probability_axis_uncertain": bool(axis.get("probability_axis_uncertain")),
            "confidence": _as_float(axis.get("probability_combined_confidence")),
            "confidence_semantics": "direction_volatility_axis_combined",
            "legacy_cross_axis_confidence": _as_float(representative_row.get("market_env_legacy_cross_axis_confidence")),
            "volatility_state": str(representative_row.get("market_volatility_state") or ""),
            "trend_direction": str(representative_row.get("market_trend_direction") or ""),
            "trend_strength": _as_float(representative_row.get("market_trend_strength")),
            "source": "replay_bound_market_env_daily_facts",
            "replay_bound": True,
            "binding_scope": "replay_bound_evidence",
            "cache_diag": {
                "feature_profile": feature_profile,
                "model_version_id": str(representative.get("model_version_id") or ""),
                "source": "replay_bound_market_env_daily_facts",
            },
            "bound_by_trader": rows_by_trader,
        }
    return evidence_by_date


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _load_research_override(
    *,
    override_path: str | None,
    runtime_channel: str,
    override_name: str,
    summary_fields: tuple[str, str],
) -> tuple[JsonDict | None, JsonDict]:
    path_text = str(override_path or "").strip()
    channel = _normalize_runtime_channel(runtime_channel)
    if not path_text:
        return None, {
            "status": "not_requested",
            "runtime_channel": channel,
            "facts_only": True,
        }
    if channel == DEFAULT_RUNTIME_CHANNEL:
        raise ValueError(f"official_runtime_channel_cannot_use_{override_name}_override_path")
    path = Path(path_text)
    payload = _read_json_dict(path)
    if not isinstance(payload, dict) or not payload:
        raise ValueError(f"invalid_{override_name}_override_path:{path_text}")
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    return dict(payload), {
        "status": "loaded",
        "runtime_channel": channel,
        "path": str(path).replace("\\", "/"),
        summary_fields[0]: str(payload.get(summary_fields[0]) or ""),
        summary_fields[1]: payload.get(summary_fields[1]),
        "content_digest": digest,
        "facts_only": True,
    }


def _match_protected_generated_plan_root(path: str | Path) -> dict[str, str] | None:
    try:
        candidate = Path(str(path)).resolve()
    except (OSError, RuntimeError):
        return None
    protected_roots = (
        (
            "formal_trading_plan_root",
            "generated_plan_root_base_points_to_formal_trading_plan_root",
            FORMAL_TRADING_PLAN_ROOT.resolve(),
        ),
        (
            "formal_accounting_root",
            "generated_plan_root_base_points_to_formal_accounting_root",
            FORMAL_ACCOUNTING_ROOT.resolve(),
        ),
    )
    for root_kind, reason, formal_root in protected_roots:
        try:
            candidate.relative_to(formal_root)
        except ValueError:
            continue
        return {
            "root_kind": root_kind,
            "reason": reason,
            "formal_root": str(formal_root).replace("\\", "/"),
        }
    return None


def _match_formal_accounting_snapshot_root(path: str | Path) -> dict[str, str] | None:
    """Return a guard payload when a research seed resolves into formal accounting."""
    try:
        candidate = Path(str(path)).resolve()
        configured_root = FORMAL_ACCOUNTING_ROOT
        formal_root = (
            configured_root
            if configured_root.is_absolute()
            else Path(__file__).resolve().parents[2] / configured_root
        ).resolve()
    except (OSError, RuntimeError):
        return None
    try:
        candidate.relative_to(formal_root)
    except ValueError:
        return None
    return {
        "formal_root_kind": "formal_accounting_root",
        "formal_root": str(formal_root).replace("\\", "/"),
        "account_snapshot_root": str(candidate).replace("\\", "/"),
    }


def _normalize_trader_types(trader_types: list[str] | None) -> list[str]:
    normalized = [
        str(item).strip()
        for item in (trader_types or list(DEFAULT_BACKFILL_TRADER_TYPES))
        if str(item).strip()
    ]
    deduped: list[str] = []
    seen: set[str] = set()
    for item in normalized:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped


def _normalize_horizons(horizons: list[int] | None) -> list[int]:
    raw = horizons or [25]
    out: list[int] = []
    seen: set[int] = set()
    for item in raw:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if value <= 0 or value in seen:
            continue
        seen.add(value)
        out.append(value)
    return sorted(out) or [25]


def _normalize_evaluation_seat_allocation_mode(raw: str | None) -> str:
    text = str(raw or "production").strip().lower()
    if text not in SUPPORTED_EVALUATION_SEAT_ALLOCATION_MODES:
        raise ValueError(f"unsupported_evaluation_seat_allocation_mode:{text}")
    return text


def _normalize_evaluation_target_source(raw: str | None) -> str:
    text = str(raw or "formal_current").strip().lower()
    if text not in SUPPORTED_EVALUATION_TARGET_SOURCES:
        raise ValueError(f"unsupported_evaluation_target_source:{text}")
    return text


def _is_policy_raw_evaluation_target_source(raw: str | None) -> bool:
    return str(raw or "").strip().lower() in POLICY_RAW_EVALUATION_TARGET_FIELDS


def _policy_raw_target_field(evaluation_target_source: str) -> str:
    target_source = str(evaluation_target_source or "").strip().lower()
    target_field = POLICY_RAW_EVALUATION_TARGET_FIELDS.get(target_source)
    if not target_field:
        raise ValueError(f"unsupported_policy_raw_evaluation_target_source:{target_source}")
    return target_field


def _extract_policy_raw_seat_snapshot(plan_payload: Mapping[str, object]) -> JsonDict:
    plan_inputs = _dict_value_or_empty(plan_payload, "plan_inputs")
    default_inputs = _dict_value_or_empty(plan_inputs, "default")
    portfolio_context = _dict_value_or_empty(default_inputs, "portfolio_context")
    return _dict_value_or_empty(portfolio_context, "seat_state_snapshot")


def _build_policy_raw_signals(
    *,
    plan_payload: Mapping[str, object],
    trader_type: str,
    evaluation_target_source: str = "policy_raw_seat_local",
) -> tuple[dict[str, JsonDict], dict[str, float]]:
    target_field = _policy_raw_target_field(evaluation_target_source)
    diagnostics = _dict_value_or_empty(plan_payload, "diagnostics")
    trader_diagnostics = _dict_value_or_empty(diagnostics, "trader")
    serving_summary = _dict_value_or_empty(trader_diagnostics, "rl_serving_summary")
    raw_target_rows = serving_summary.get("policy_raw_target_rows")
    signal_rows = raw_target_rows if isinstance(raw_target_rows, list) else []
    raw_active_symbols = serving_summary.get("active_symbols")
    active_symbols = {
        str(symbol).strip()
        for symbol in raw_active_symbols
        if str(symbol).strip()
    } if isinstance(raw_active_symbols, list) else set()
    serving_status = str(serving_summary.get("status") or "").strip().lower()
    serving_error = str(serving_summary.get("error") or "").strip()
    if serving_status == "error" or serving_error:
        upstream_reason = serving_error or "rl_serving_error"
        raise ValueError(
            f"policy_raw_target_rows_upstream_error:{trader_type}:{upstream_reason}"
        )
    # The policy-RAW adapter replaces the executable plan's top-level signals
    # with the frozen serving rows. Carry the serving identity onto each row so
    # the resulting research artifact remains consumable by the shared plan
    # contract; this is metadata only and does not alter target positions.
    serving_manifest_path = str(
        serving_summary.get("rl_manifest_path")
        or serving_summary.get("manifest_path")
        or ""
    ).strip()
    serving_artifact_id = str(
        serving_summary.get("rl_artifact_id")
        or serving_summary.get("artifact_id")
        or ""
    ).strip()
    serving_signature_summary = _dict_or_empty(
        serving_summary.get("rl_signature_summary")
        or serving_summary.get("signature_summary")
    )
    if not signal_rows or not active_symbols:
        raise ValueError(f"policy_raw_target_rows_missing:{trader_type}")
    signals: dict[str, JsonDict] = {}
    shares_by_symbol: dict[str, float] = {}
    for item in signal_rows:
        if not isinstance(item, Mapping):
            continue
        row = dict(item)
        symbol = str(row.get("symbol") or "").strip()
        raw_target = _float_or_none(row.get(target_field))
        raw_local_intent = _float_or_none(row.get("rl_target_position_seat_local"))
        raw_current = _float_or_none(row.get("rl_current_position_seat_local"))
        account_scale = _float_or_none(row.get("seat_to_account_position_scale"))
        if (
            not symbol
            or raw_target is None
            or raw_local_intent is None
            or raw_current is None
            or account_scale is None
            or not math.isfinite(raw_target)
            or not math.isfinite(raw_local_intent)
            or not math.isfinite(raw_current)
            or not math.isfinite(account_scale)
            or not 0.0 < account_scale <= 1.0
        ):
            continue
        current_symbol_position = _dict_value_or_empty(row, "current_symbol_position")
        current_shares = _float_or_none(current_symbol_position.get("shares_total"))
        if current_shares is not None and current_shares > 0.0:
            shares_by_symbol[symbol] = float(current_shares)
        target_position = float(max(0.0, min(1.0, raw_target)) * account_scale)
        current_position = float(max(0.0, min(1.0, raw_current)) * account_scale)
        row["target_position"] = float(target_position)
        row["current_position"] = float(current_position)
        row["delta_target_position"] = float(target_position - current_position)
        # Learning intent stays before budget sizing in account coordinates,
        # even when the requested execution target is the after-budget target.
        row["local_intended_target_position_before_position_sizing"] = float(
            max(0.0, min(1.0, raw_local_intent)) * account_scale
        )
        row["target_position_semantic"] = (
            "policy_raw_seat_local_scaled_to_account_for_execution_v1"
            if target_field == "rl_target_position_seat_local"
            else "policy_raw_seat_local_after_budget_scaled_to_account_for_execution_v1"
        )
        row["target_position_role"] = (
            "paired_policy_raw_fair25d_execution_only"
            if target_field == "rl_target_position_seat_local"
            else "research_only_budget_scaled_policy_attribution_v1"
        )
        row["owner_trader"] = str(row.get("owner_trader") or trader_type)
        row["seat_id"] = str(row.get("seat_id") or trader_type)
        row["policy_scope"] = "seat"
        if not str(row.get("policy_entry_score_source") or "").strip():
            row["policy_entry_score_source"] = "policy_raw_target_not_entry_scored_v1"
        if serving_manifest_path and not str(row.get("rl_manifest_path") or "").strip():
            row["rl_manifest_path"] = serving_manifest_path
        if serving_artifact_id and not str(row.get("rl_artifact_id") or "").strip():
            row["rl_artifact_id"] = serving_artifact_id
        if serving_signature_summary and not isinstance(row.get("rl_signature_summary"), Mapping):
            row["rl_signature_summary"] = dict(serving_signature_summary)
        signals[symbol] = row
    if set(signals) != active_symbols or len(signals) != len(signal_rows):
        raise ValueError(
            f"policy_raw_target_rows_incomplete:{trader_type}:"
            f"expected={len(active_symbols)}:actual={len(signals)}"
        )
    return signals, shares_by_symbol


def _attach_policy_raw_owned_positions(
    *,
    signals: dict[str, JsonDict],
    shares_by_symbol: dict[str, float],
    account_config: Mapping[str, object],
    trader_type: str,
) -> None:
    raw_seats = account_config.get("seats")
    if not isinstance(raw_seats, Mapping):
        raise ValueError("account_snapshot_seats_missing")
    ledger_seats = raw_seats
    ledger_seat = _dict_value_or_empty(ledger_seats, str(trader_type))
    ledger_positions = _dict_value_or_empty(ledger_seat, "positions")
    for symbol, value in ledger_positions.items():
        row = dict(value) if isinstance(value, Mapping) else {"shares_total": value}
        shares = _to_float(row.get("shares_total"), 0.0)
        if shares <= 0.0:
            continue
        if str(symbol) not in signals:
            continue
        serving_position = _dict_value_or_empty(
            signals[str(symbol)],
            "current_symbol_position",
        )
        serving_shares = _float_or_none(serving_position.get("shares_total"))
        if serving_shares is not None and abs(float(serving_shares) - float(shares)) > 1e-6:
            raise ValueError(
                f"policy_raw_serving_ledger_current_position_mismatch:{trader_type}:{symbol}"
            )
        row["symbol"] = str(row.get("symbol") or symbol)
        row["owner_trader"] = str(row.get("owner_trader") or trader_type)
        row["seat_id"] = str(row.get("seat_id") or trader_type)
        row["has_position"] = True
        signals[str(symbol)]["current_symbol_position"] = dict(row)
        shares_by_symbol[str(symbol)] = float(shares)


def _build_policy_raw_execution_seat_snapshot(
    *,
    seat_state_snapshot: Mapping[str, object],
    trader_type: str,
) -> JsonDict:
    snapshot = dict(seat_state_snapshot)
    seats = _dict_value_or_empty(snapshot, "seats")
    seat = _dict_value_or_empty(seats, str(trader_type))
    if not seat:
        raise ValueError(f"policy_raw_seat_state_missing:{trader_type}")
    seat["status"] = "active"
    constraints = seat.get("constraints_applied")
    seat["constraints_applied"] = [
        value
        for value in constraints
        if str(value) != "no_owned_signals_today"
    ] if isinstance(constraints, list) else []
    # Policy-RAW is an equal-seat research execution view.  The generated
    # formal plan may carry a zero approved_buying_power from its drawdown or
    # re-entry gate; carrying that value would silently suppress the frozen RL
    # target before the shared cash/lot/T+1 executor sees it.  Rebuild this
    # research budget from the isolated seat's actual cash instead.
    deployable_cash = _float_or_none(seat.get("deployable_cash"))
    if deployable_cash is None:
        deployable_cash = _float_or_none(seat.get("cash"))
    if deployable_cash is None or not math.isfinite(deployable_cash) or deployable_cash < 0.0:
        raise ValueError("policy_raw_seat_deployable_cash_invalid")
    seat["approved_buying_power"] = float(deployable_cash)
    seat["constraints_applied"] = []
    seat["override_reason"] = "policy_raw_equal_seat_research_budget"
    seat["evidence_source_summary"] = {
        "account_snapshot_status": "ok",
        "deployable_cash_source": "policy_raw_isolated_seat_deployable_cash",
        "formal_risk_budget_ignored": True,
    }
    seat["policy_raw_execution_semantic"] = "equal_seat_pre_downstream_status_v1"
    seats[str(trader_type)] = seat
    snapshot["seats"] = seats
    return snapshot


def _validate_policy_raw_position_coverage(
    *,
    account_config: Mapping[str, object],
    seat_state_snapshot: Mapping[str, object],
    trader_type: str,
    shares_by_symbol: Mapping[str, float],
) -> JsonDict:
    seats = _dict_value_or_empty(seat_state_snapshot, "seats")
    seat_row = _dict_value_or_empty(seats, str(trader_type))
    positions_summary = _dict_value_or_empty(seat_row, "positions_summary")
    expected_count = int(_to_float(positions_summary.get("symbol_count"), 0.0))
    actual_symbols = {
        str(symbol)
        for symbol, shares in shares_by_symbol.items()
        if str(symbol).strip() and float(shares) > 0.0
    }

    ledger_seats = _dict_or_empty(account_config.get("seats"))
    if not ledger_seats:
        if expected_count > 0 or actual_symbols:
            raise ValueError(f"policy_raw_seat_positions_unresolved:{trader_type}")
        return {
            "status": "ok",
            "source": "empty_seat_position_summary",
            "expected_position_count": 0,
            "signal_position_count": 0,
            "facts_only": True,
        }

    ledger_seat = _dict_value_or_empty(ledger_seats, str(trader_type))
    ledger_positions = _dict_value_or_empty(ledger_seat, "positions")
    expected_symbols = {
        str(symbol)
        for symbol, row in ledger_positions.items()
        if str(symbol).strip()
        and _to_float(
            row.get("shares_total") if isinstance(row, Mapping) else row,
            0.0,
        )
        > 0.0
    }
    missing_symbols = sorted(expected_symbols - actual_symbols)
    unexpected_symbols = sorted(actual_symbols - expected_symbols)
    if expected_count != len(expected_symbols):
        raise ValueError(
            f"policy_raw_seat_position_count_mismatch:{trader_type}:"
            f"snapshot={expected_count}:ledger={len(expected_symbols)}"
        )
    if missing_symbols or unexpected_symbols:
        raise ValueError(
            f"policy_raw_signal_position_coverage_mismatch:{trader_type}:"
            f"missing={','.join(missing_symbols)}:unexpected={','.join(unexpected_symbols)}"
        )
    return {
        "status": "ok",
        "source": "account_snapshot_seats",
        "expected_position_count": int(len(expected_symbols)),
        "signal_position_count": int(len(actual_symbols)),
        "facts_only": True,
    }


def _replace_generated_plan_orders_with_policy_raw(
    *,
    plan_path: Path,
    trader_type: str,
    as_of_date: str,
    account_config: Mapping[str, object],
    generation_config: TradingPlanGenerationConfig,
    evaluation_target_source: str = "policy_raw_seat_local",
    sector_calibration_manifest_sha256: str = "",
) -> JsonDict:
    target_field = _policy_raw_target_field(evaluation_target_source)
    payload = _read_json_dict(plan_path)
    signals, shares_by_symbol = _build_policy_raw_signals(
        plan_payload=payload,
        trader_type=str(trader_type),
        evaluation_target_source=evaluation_target_source,
    )
    _attach_policy_raw_owned_positions(
        signals=signals,
        shares_by_symbol=shares_by_symbol,
        account_config=account_config,
        trader_type=str(trader_type),
    )
    seat_state_snapshot = _extract_policy_raw_seat_snapshot(payload)
    position_coverage = _validate_policy_raw_position_coverage(
        account_config=account_config,
        seat_state_snapshot=seat_state_snapshot,
        trader_type=str(trader_type),
        shares_by_symbol=shares_by_symbol,
    )
    raw_execution_seat_snapshot = _build_policy_raw_execution_seat_snapshot(
        seat_state_snapshot=seat_state_snapshot,
        trader_type=str(trader_type),
    )
    raw_order_config = replace(
        generation_config,
        max_position_size=1.0,
        max_orders_per_trader=max(8, int(generation_config.max_orders_per_trader)),
        max_orders_per_trader_cap=max(8, int(generation_config.max_orders_per_trader_cap)),
        rebalance_scheduler_mode_requested_override="off",
        rebalance_scheduler_apply_mode_requested_override="shadow",
    )
    orders, order_diagnostics = build_executable_orders_from_signals(
        as_of_date=str(as_of_date),
        cfg=raw_order_config,
        portfolio={
            "total_value": account_config.get("total_value"),
            "cash": account_config.get("cash"),
        },
        shares_by_symbol=shares_by_symbol,
        signals=signals,
        seat_state_snapshot=raw_execution_seat_snapshot,
        risk_hard_limits=None,
        enable_rebalance=False,
    )
    trading_plan = _dict_value_or_empty(payload, "trading_plan")
    raw_plan_result = build_success_trading_plan_result(
        orders=[dict(row) for row in orders],
        source="policy_raw_signal_converter_v1",
    )
    trading_plan.update(_dict_value_or_empty(raw_plan_result, "trading_plan"))
    trading_plan["status"] = "success" if orders else "no_orders"
    payload["trading_plan"] = trading_plan
    payload["signals"] = [dict(row) for row in signals.values()]
    trader_evidence = _dict_value_or_empty(payload, "trader_evidence")
    if trader_evidence:
        signal_summary = _dict_value_or_empty(trader_evidence, "signals")
        signal_summary["count"] = len(signals)
        trader_evidence["signals"] = signal_summary
        plan_summary = _dict_value_or_empty(trader_evidence, "plan_summary")
        plan_summary.update(build_plan_summary(trading_plan))
        trader_evidence["plan_summary"] = plan_summary
        payload["trader_evidence"] = trader_evidence
    plan_metadata = _dict_value_or_empty(payload, "plan_metadata")
    plan_metadata["evaluation_target_source"] = str(evaluation_target_source)
    plan_metadata["evaluation_target_semantics"] = (
        "rl_target_position_seat_local_before_budget_sizing_arbitration_and_scheduler"
        if target_field == "rl_target_position_seat_local"
        else "rl_target_position_seat_local_after_budget_before_arbitration_and_scheduler"
    )
    payload["plan_metadata"] = plan_metadata
    diagnostics = _dict_value_or_empty(payload, "diagnostics")
    # The adapter replaces the plan's executable orders. Keep the generic
    # executable-orders diagnostic aligned with that same rebuilt result.
    diagnostics["executable_orders"] = dict(order_diagnostics)
    diagnostics["policy_raw_order_adapter"] = {
        "status": "ok",
        "source_field": target_field,
        "account_scale_field": "seat_to_account_position_scale",
        "signal_count": int(len(signals)),
        "order_count": int(len(orders)),
        "position_coverage": dict(position_coverage),
        "seat_status_semantic": "equal_seat_pre_downstream_status_v1",
        **({"sector_calibration_manifest_sha256": sector_calibration_manifest_sha256}
           if sector_calibration_manifest_sha256 else {}),
        "excluded_layers": (
            [
                "position_sizing",
                "strategy_arbitration",
                "team_gate",
                "rebalance_scheduler",
                "formal_risk_target_transform",
            ]
            if target_field == "rl_target_position_seat_local"
            else [
                "strategy_arbitration",
                "team_gate",
                "rebalance_scheduler",
                "formal_risk_target_transform",
            ]
        ),
        "retained_execution_constraints": [
            "cash",
            "a_share_lot_size",
            "t_plus_one",
            "commission",
            "slippage",
        ],
        "order_builder": dict(order_diagnostics),
        "facts_only": True,
    }
    payload["diagnostics"] = diagnostics
    _safe_write_json(plan_path, payload)
    return {
        "status": "ok",
        "trader_type": str(trader_type),
        "plan_path": str(plan_path).replace("\\", "/"),
        "signal_count": int(len(signals)),
        "order_count": int(len(orders)),
        "facts_only": True,
    }


def adapt_generated_plan_orders_from_policy_raw(
    *,
    plan_path: Path,
    trader_type: str,
    as_of_date: str,
    account_config: Mapping[str, object],
    generation_config: TradingPlanGenerationConfig,
    evaluation_target_source: str = "policy_raw_seat_local",
) -> JsonDict:
    """Expose the replay policy-RAW order adapter without duplicating its business rules."""
    return _replace_generated_plan_orders_with_policy_raw(
        plan_path=plan_path,
        trader_type=trader_type,
        as_of_date=as_of_date,
        account_config=account_config,
        generation_config=generation_config,
        evaluation_target_source=evaluation_target_source,
    )


def _extract_research_max_orders_override(
    trading_policy_override: Mapping[str, object] | None,
) -> int | None:
    if not isinstance(trading_policy_override, Mapping) or not trading_policy_override:
        return None
    raw = trading_policy_override.get("max_orders_per_trader_override")
    if raw is None:
        return None
    if not isinstance(raw, (str, int, float)):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0, value)


def _build_replay_plan_generation_config(
    *,
    offline_eval_horizon_override: int | None = None,
    generated_plan_root: Path | None = None,
    trader_rl_serving_registry_path: str | None = None,
    trading_policy_override: Mapping[str, object] | None = None,
    evaluation_seat_allocation_mode: str = "production",
    evaluation_target_source: str = "formal_current",
    market_env_evidence_override: Mapping[str, object] | None = None,
    base_config: TradingPlanGenerationConfig | None = None,
) -> TradingPlanGenerationConfig:
    if generated_plan_root is None:
        # A replay-local offline-eval path must never fall back to the retired
        # repository-level runtime_data/trading_plan_offline_eval_last.json.
        raise ValueError("replay_plan_root_required_for_isolated_offline_eval")
    cfg = (
        base_config
        if isinstance(base_config, TradingPlanGenerationConfig)
        else _load_replay_generation_base_config()
    )
    offline_eval_seed_path = Path(generated_plan_root) / REPLAY_OFFLINE_EVAL_SEED_RELATIVE_PATH
    research_max_orders_override = _extract_research_max_orders_override(trading_policy_override)
    offline_eval_horizon = int(getattr(cfg, "offline_eval_horizon", 60) or 60)
    if offline_eval_horizon_override is not None:
        try:
            offline_eval_horizon = max(1, int(offline_eval_horizon_override))
        except (TypeError, ValueError, OverflowError):
            offline_eval_horizon = int(getattr(cfg, "offline_eval_horizon", 60) or 60)
    max_orders_per_trader = (
        int(research_max_orders_override)
        if research_max_orders_override is not None
        else int(getattr(cfg, "max_orders_per_trader", 3) or 3)
    )
    if _is_policy_raw_evaluation_target_source(evaluation_target_source):
        max_orders_per_trader = max(8, max_orders_per_trader)
    # No historical replay target may fall back to the mutable current
    # MarketEnv pointer.  This applies to both formal-current and policy-raw
    # research lanes: a replay target is still historical evidence, and the
    # active pointer may have been trained/generated after the replay dates.
    # Callers with valid PIT facts pass an explicit replay-bound override;
    # otherwise keep the evidence unavailable and let the plan record the gap
    # instead of reading future data.
    replay_market_env_override = market_env_evidence_override
    if not isinstance(replay_market_env_override, Mapping):
        replay_market_env_override = {
            "status": "missing",
            "as_of_date": None,
            "source": "replay_pit_evidence_required",
            "replay_bound": True,
            "reason": "replay_market_env_evidence_not_supplied",
        }
    return replace(
        cfg,
        max_orders_per_trader=int(max_orders_per_trader),
        max_orders_per_trader_cap=max(
            int(max_orders_per_trader),
            int(getattr(cfg, "max_orders_per_trader_cap", 15) or 15),
        ),
        trader_rl_serving_registry_path=(
            str(trader_rl_serving_registry_path or getattr(cfg, "trader_rl_serving_registry_path", "")).strip()
            or "runtime_data/trader_rl_incumbent_registry.json"
        ),
        offline_eval_horizon=int(offline_eval_horizon),
        offline_eval_report_path=str(offline_eval_seed_path.as_posix()),
        evaluation_seat_allocation_mode=str(evaluation_seat_allocation_mode),
        market_env_evidence_override=(
            dict(replay_market_env_override)
            if isinstance(replay_market_env_override, Mapping)
            else None
        ),
    )


def build_replay_plan_generation_config(
    *,
    offline_eval_horizon_override: int | None = None,
    generated_plan_root: Path | None = None,
    trader_rl_serving_registry_path: str | None = None,
    trading_policy_override: Mapping[str, object] | None = None,
    evaluation_seat_allocation_mode: str = "production",
    evaluation_target_source: str = "formal_current",
    market_env_evidence_override: Mapping[str, object] | None = None,
    base_config: TradingPlanGenerationConfig | None = None,
) -> TradingPlanGenerationConfig:
    """Expose the isolated replay config builder for research-only plan generation."""
    return _build_replay_plan_generation_config(
        offline_eval_horizon_override=offline_eval_horizon_override,
        generated_plan_root=generated_plan_root,
        trader_rl_serving_registry_path=trader_rl_serving_registry_path,
        trading_policy_override=trading_policy_override,
        evaluation_seat_allocation_mode=evaluation_seat_allocation_mode,
        evaluation_target_source=evaluation_target_source,
        market_env_evidence_override=market_env_evidence_override,
        base_config=base_config,
    )


def _load_replay_generation_base_config() -> TradingPlanGenerationConfig:
    try:
        return try_build_trading_plan_generation_config_from_ssot()
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return TradingPlanGenerationConfig()


def resolve_replay_cost_model_snapshot(snapshot: object = None) -> JsonDict:
    """Normalise the three effective cost parameters used by replay."""
    raw = build_cost_model_snapshot(_load_replay_generation_base_config()) if snapshot is None else snapshot
    if not isinstance(raw, Mapping):
        raise ValueError("replay_cost_model_snapshot_invalid")
    commission = _float_or_none(raw.get("commission"))
    slippage = _float_or_none(raw.get("slippage"))
    model_id = raw.get("model_id")
    if (commission is None or not math.isfinite(commission) or commission < 0
        or slippage is None or not math.isfinite(slippage) or slippage < 0
        or not isinstance(model_id, str) or not model_id.strip()):
        raise ValueError("replay_cost_model_snapshot_invalid")
    return {"commission": commission, "slippage": slippage, "model_id": model_id.strip()}


def replay_cost_model_snapshot_matches_execution(
    snapshot: object, execution_identity: object,
) -> bool:
    """Compare an explicit frozen request with the effective replay cost."""
    if not isinstance(snapshot, Mapping) or not isinstance(execution_identity, Mapping):
        return False
    try:
        expected = resolve_replay_cost_model_snapshot(snapshot)
    except ValueError:
        return False
    return expected == {
        "commission": execution_identity.get("commission"),
        "slippage": execution_identity.get("slippage"),
        "model_id": execution_identity.get("cost_model_id"),
    }


def _seed_replay_offline_eval_report(
    *,
    plan_root: Path,
    payload: Mapping[str, object] | None,
) -> JsonDict:
    if not isinstance(payload, Mapping) or not payload:
        return {
            "status": "not_requested",
            "facts_only": True,
        }
    target = Path(plan_root) / REPLAY_OFFLINE_EVAL_SEED_RELATIVE_PATH
    _safe_write_json(target, dict(payload))
    return {
        "status": "seeded",
        "path": str(target).replace("\\", "/"),
        "run_id": str(payload.get("run_id") or ""),
        "window_end": payload.get("window_end"),
        "facts_only": True,
    }


def _load_trading_days(*, start_date: str, end_date: str) -> list[str]:
    result = get_calendar_service().get_trading_days(start_date=start_date, end_date=end_date)
    days = [str(item).strip() for item in (result.trading_days or []) if str(item).strip()]
    if not days:
        raise RuntimeError(
            f"calendar_empty:{start_date}->{end_date}:{getattr(result, 'error_message', None) or 'unknown'}"
        )
    return days


def _canonical_payload_digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _unavailable_shared_execution_condition_identity(
    *,
    trading_days: Sequence[str],
    reason: str,
) -> JsonDict:
    body: JsonDict = {
        "identity_version": SHARED_EXECUTION_CONDITION_IDENTITY_VERSION,
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "calendar_digest": _canonical_payload_digest([str(day) for day in trading_days]),
        "expected_transition_count": max(0, len(trading_days) - 1),
        "transition_market_identities": [],
    }
    return {
        **body,
        "status": "incomplete",
        "reasons": [str(reason)],
        "content_digest": _canonical_payload_digest(body),
        "facts_only": True,
    }


def _build_policy_config_snapshot(
    config: Mapping[str, object],
    *,
    source: str,
) -> JsonDict:
    if not config:
        raise ValueError("formal_current_policy_config_empty")
    frozen_config = {str(key): value for key, value in config.items()}
    return {
        "schema_version": 1,
        "config": frozen_config,
        "config_sha256": _canonical_payload_digest(frozen_config),
        "source": str(source),
    }


def _freeze_shared_execution_conditions(
    *,
    snapshot_root: Path,
    trading_days: Sequence[str],
    base_config: TradingPlanGenerationConfig,
    bind_serving_risk: bool = False,
    evaluation_policy_config_snapshot: Mapping[str, object] | None = None,
) -> tuple[JsonDict, dict[str, JsonDict]]:
    """Freeze execution facts before plan generation without binding lane decisions or accounts."""
    normalised_days = [str(day).strip() for day in trading_days if str(day).strip()]
    cost_model_snapshot = build_cost_model_snapshot(base_config)
    commission = _float_or_none(cost_model_snapshot.get("commission"))
    slippage = _float_or_none(cost_model_snapshot.get("slippage"))
    if commission is None or slippage is None:
        raise ValueError("shared_execution_cost_model_invalid")
    cost_model_id = str(cost_model_snapshot["model_id"])
    reasons: list[str] = []
    universe_by_plan_date: dict[str, list[str]] = {}
    transition_market_identities: JsonRows = []
    frozen_snapshots_by_execution_date: dict[str, JsonDict] = {}

    if len(normalised_days) < 2:
        reasons.append("shared_execution_transition_axis_missing")
    for plan_date in normalised_days[:-1]:
        snapshot_path = snapshot_path_for(
            snapshot_root=snapshot_root,
            as_of=date.fromisoformat(plan_date),
        )
        selector_snapshot = _read_json_dict(snapshot_path)
        tradable_raw = selector_snapshot.get("candidate_universe_tradable")
        if not isinstance(tradable_raw, list):
            reasons.append(f"shared_tradable_universe_missing:{plan_date}")
            continue
        symbols = sorted({str(symbol).strip() for symbol in tradable_raw if str(symbol).strip()})
        if not symbols:
            reasons.append(f"shared_tradable_universe_empty:{plan_date}")
            continue
        universe_by_plan_date[plan_date] = symbols

    cumulative_symbols: set[str] = set()
    for plan_date, execution_date in zip(
        normalised_days[:-1],
        normalised_days[1:],
        strict=True,
    ):
        # A position opened on an earlier plan date can be sold several days
        # later, even when it has left the current selector universe.  Freeze
        # the cumulative selector universe so the shared execution facts also
        # cover those carried positions without waiting for lane-specific
        # orders to be generated.
        cumulative_symbols.update(universe_by_plan_date.get(plan_date, ()))
        transition_symbols = sorted(cumulative_symbols)
        if not transition_symbols:
            continue
        try:
            market_snapshot = build_named_seat_execution_market_snapshot(
                symbols=transition_symbols,
                plan_date=plan_date,
                execution_date=execution_date,
                require_valid_suspension=bind_serving_risk,
            )
        except RECOVERABLE_PRODUCTION_ALIGNED_REPLAY_EXCEPTIONS as exc:
            reasons.append(
                f"shared_execution_market_freeze_failed:{plan_date}:{execution_date}:{type(exc).__name__}"
            )
            continue
        missing_limits = set(transition_symbols).difference(
            _dict_or_empty(market_snapshot.get("limits")),
            _list_or_empty(market_snapshot.get("suspended_symbols")),
        )
        if missing_limits:
            sample = ",".join(sorted(missing_limits)[:5])
            reasons.append(f"shared_execution_limit_coverage_missing:{execution_date}:{len(missing_limits)}:{sample}")
            continue
        if bind_serving_risk:
            previous_market = frozen_snapshots_by_execution_date.get(plan_date, {})
            prior_daily = _dict_or_empty(previous_market.get("daily_by_symbol"))
            prior_suspended = {str(symbol) for symbol in _list_or_empty(previous_market.get("suspended_symbols"))}
            suspended = {str(symbol) for symbol in _list_or_empty(market_snapshot.get("suspended_symbols"))}
            daily = _dict_or_empty(market_snapshot.get("daily_by_symbol"))
            for symbol in suspended.intersection(daily):
                row = _dict_or_empty(daily.get(symbol))
                if row.get("suspended_without_bar") is not True:
                    continue
                if frozen_suspension_valuation_close(
                    symbol=symbol, row=row, suspended_symbols=suspended,
                ) is not None:
                    continue
                # In the RAW empty-seed window a held symbol has history in the
                # cumulative pool. Continue an uninterrupted confirmed suspension.
                prior_close = frozen_suspension_valuation_close(
                    symbol=symbol, row=_dict_or_empty(prior_daily.get(symbol)),
                    suspended_symbols=prior_suspended,
                )
                if prior_close is not None:
                    daily[symbol] = {**row, "previous_close": prior_close}
            market_snapshot = {**market_snapshot, "daily_by_symbol": daily}
        frozen_snapshots_by_execution_date[execution_date] = dict(market_snapshot)
        transition_market_identities.append(
            {
                "plan_date": plan_date,
                "execution_date": execution_date,
                "universe_count": int(len(transition_symbols)),
                "universe_digest": _canonical_payload_digest(transition_symbols),
                "daily_digest": _canonical_payload_digest(
                    _dict_or_empty(market_snapshot.get("daily_by_symbol"))
                ),
                "limit_digest": _canonical_payload_digest(
                    _dict_or_empty(market_snapshot.get("limits"))
                ),
                "suspend_digest": _canonical_payload_digest(
                    _list_or_empty(market_snapshot.get("suspended_symbols"))
                ),
                "calendar_digest": _canonical_payload_digest(
                    _dict_or_empty(market_snapshot.get("calendar"))
                ),
            }
        )

    expected_transition_count = max(0, len(normalised_days) - 1)
    if len(transition_market_identities) != expected_transition_count:
        reasons.append("shared_execution_transition_identity_incomplete")
    unique_reasons = list(dict.fromkeys(reasons))
    body: JsonDict = {
        "identity_version": SHARED_EXECUTION_CONDITION_IDENTITY_VERSION,
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "commission": float(commission),
        "slippage": float(slippage),
        "cost_model_id": str(cost_model_id),
        "calendar_digest": _canonical_payload_digest(normalised_days),
        "expected_transition_count": int(expected_transition_count),
        "transition_market_identities": transition_market_identities,
    }
    if bind_serving_risk:
        from zservices.training import rl_serving_runtime_observation as serving_inputs

        for kind, snapshot in (("risk", serving_inputs.get_bound_serving_risk_snapshot()),
                               ("policy", serving_inputs.get_bound_serving_policy_snapshot())):
            if snapshot is None:
                raise ValueError(f"policy_raw_serving_{kind}_snapshot_not_bound")
            body[f"evaluation_{kind}_config_snapshot"] = snapshot
    elif evaluation_policy_config_snapshot is not None:
        body["evaluation_policy_config_snapshot"] = dict(evaluation_policy_config_snapshot)
    return (
        {
            **body,
            "status": "ok" if not unique_reasons else "incomplete",
            "reasons": unique_reasons,
            "content_digest": _canonical_payload_digest(body),
            "facts_only": True,
        },
        frozen_snapshots_by_execution_date,
    )


def _resolve_fair25d_replay_window(
    *,
    requested_days: Sequence[str],
    alignment_mode: str,
    window_sampling: str,
    horizons: Sequence[int],
) -> tuple[list[str], list[str]]:
    """Return ``(replay_days, evaluation_days)`` for the fair25d contract.

    Callers historically passed only the 25 evaluation days.  The rolling
    account, however, needs the preceding plan day so its first evaluation-day
    execution is a real ``T -> T+1`` transition.  A caller that already passes
    the 26-day axis (the sidecar contract) is accepted unchanged.
    """
    normalized = [str(item).strip() for item in requested_days if str(item).strip()]
    is_fair25d = (
        str(alignment_mode).strip().lower() == "formal-current"
        and str(window_sampling).strip().lower() == "latest_only"
        and [int(item) for item in horizons] == [25]
    )
    if not is_fair25d or len(normalized) not in {25, 26}:
        return list(normalized), list(normalized)
    if normalized != sorted(set(normalized)):
        raise ValueError("fair25d_replay_trading_days_not_strictly_increasing")
    if len(normalized) == 26:
        return list(normalized), list(normalized[1:])

    first_day = date.fromisoformat(normalized[0])
    lookback_days = _load_trading_days(
        start_date=(first_day - timedelta(days=40)).isoformat(),
        end_date=normalized[0],
    )
    prior_days = [day for day in lookback_days if str(day) < normalized[0]]
    if not prior_days:
        raise RuntimeError("fair25d_preroll_trading_day_missing")
    return [str(max(prior_days)), *normalized], list(normalized)


def _pick_weekly_window_ends(days: list[str]) -> list[str]:
    by_week: dict[tuple[int, int], list[str]] = {}
    for day_str in days:
        day = date.fromisoformat(str(day_str))
        iso = day.isocalendar()
        by_week.setdefault((int(iso.year), int(iso.week)), []).append(day_str)
    return [sorted(items)[-1] for _key, items in sorted(by_week.items(), key=lambda row: row[0])]


def _plan_has_complete_policy_raw_targets(
    *,
    plan_path: Path,
    trader_type: str,
    evaluation_target_source: str = "policy_raw_seat_local",
) -> bool:
    """Treat a policy-RAW plan as resumable only when source identity and rows match."""
    plan_payload = _read_json_dict(plan_path)
    if not plan_payload:
        return False
    plan_metadata = _dict_value_or_empty(plan_payload, "plan_metadata")
    if str(plan_metadata.get("evaluation_target_source") or "").strip().lower() != str(
        evaluation_target_source
    ).strip().lower():
        return False
    try:
        _build_policy_raw_signals(
            plan_payload=plan_payload,
            trader_type=str(trader_type),
            evaluation_target_source=evaluation_target_source,
        )
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
    return True


def _plan_exists_for_all_traders(
    *,
    plan_root: Path,
    as_of: str,
    trader_types: list[str],
    evaluation_target_source: str = "formal_current",
) -> bool:
    day = date.fromisoformat(str(as_of))
    require_policy_raw_targets = _is_policy_raw_evaluation_target_source(
        evaluation_target_source
    )
    for trader_type in trader_types:
        plan_path = plan_path_for(plan_root=plan_root, as_of=day, trader_type=str(trader_type))
        if not plan_path.exists():
            return False
        if (
            require_policy_raw_targets
            and str(trader_type) != "default"
            and not _plan_has_complete_policy_raw_targets(
                plan_path=plan_path,
                trader_type=str(trader_type),
                evaluation_target_source=evaluation_target_source,
            )
        ):
            return False
    return True


def _int_or_zero(value: object) -> int:
    if isinstance(value, (str, int, float)):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return 0
    return 0


def _int_or_none(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (str, int, float)):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return None
    return None


def _float_or_none(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (str, int, float)):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return None
    return None


def _inspect_plan_coverage(
    *,
    plan_root: Path,
    trading_days: list[str],
    trader_types: list[str],
    evaluation_target_source: str = "formal_current",
) -> JsonDict:
    per_trader: JsonDict = {}
    missing_days_union: set[str] = set()
    total_expected = int(len(trading_days))
    for trader_type in trader_types:
        missing_days: list[str] = []
        for day_str in trading_days:
            path = plan_path_for(
                plan_root=plan_root,
                as_of=date.fromisoformat(str(day_str)),
                trader_type=str(trader_type),
            )
            if not path.exists() or (
                _is_policy_raw_evaluation_target_source(evaluation_target_source)
                and str(trader_type) != "default"
                and not _plan_has_complete_policy_raw_targets(
                    plan_path=path,
                    trader_type=str(trader_type),
                    evaluation_target_source=evaluation_target_source,
                )
            ):
                missing_days.append(day_str)
                missing_days_union.add(day_str)
        present = max(0, total_expected - len(missing_days))
        per_trader[str(trader_type)] = {
            "expected_days": total_expected,
            "present_days": int(present),
            "missing_days_count": int(len(missing_days)),
            "coverage_ratio": float(present / total_expected) if total_expected > 0 else 0.0,
            "missing_days_sample": list(missing_days[:10]),
        }
    complete_days = [
        day
        for day in trading_days
        if _plan_exists_for_all_traders(
            plan_root=plan_root,
            as_of=day,
            trader_types=trader_types,
            evaluation_target_source=evaluation_target_source,
        )
    ]
    return {
        "plan_root": str(plan_root).replace("\\", "/"),
        "trading_days_expected": int(total_expected),
        "trading_days_complete_for_all_traders": int(len(complete_days)),
        "complete_days_sample": list(complete_days[:10]),
        "missing_days_union_count": int(len(missing_days_union)),
        "missing_days_union_sample": sorted(missing_days_union)[:10],
        "per_trader": per_trader,
        "facts_only": True,
    }


def _build_replay_window_coverage_facts(
    *,
    alignment_mode: str,
    window_sampling: str,
    horizons: list[int],
    coverage_after: Mapping[str, object],
) -> JsonDict:
    expected_days = _int_or_zero(coverage_after.get("trading_days_expected"))
    complete_days = _int_or_zero(coverage_after.get("trading_days_complete_for_all_traders"))
    missing_days = _int_or_zero(coverage_after.get("missing_days_union_count"))
    required_for_replace = bool(
        alignment_mode == "formal-current"
        and window_sampling == "latest_only"
        and horizons == [25]
    )
    full_coverage = bool(expected_days > 0 and complete_days == expected_days and missing_days == 0)
    if not required_for_replace:
        return {
            "status": "not_applicable",
            "can_be_used_for_replace_decision": False,
            "required_for_replace_decision": False,
            "reason": "not_current_fair25d_replace_compare",
            "expected_trading_days": int(expected_days),
            "complete_trading_days": int(complete_days),
            "missing_days_union_count": int(missing_days),
            "facts_only": True,
        }
    if full_coverage:
        return {
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
            "reason": "full_coverage_current_fair25d",
            "expected_trading_days": int(expected_days),
            "complete_trading_days": int(complete_days),
            "missing_days_union_count": int(missing_days),
            "facts_only": True,
        }
    return {
        "status": "insufficient_coverage",
        "can_be_used_for_replace_decision": False,
        "required_for_replace_decision": True,
        "reason": "current_fair25d_requires_full_coverage",
        "expected_trading_days": int(expected_days),
        "complete_trading_days": int(complete_days),
        "missing_days_union_count": int(missing_days),
        "facts_only": True,
    }


def resolve_replay_window_coverage_facts(
    results: Mapping[str, object] | None,
    *,
    allow_legacy: bool = True,
) -> JsonDict:
    """Read replay coverage facts without treating them as promotion facts.

    New replay reports use ``replay_window_coverage_facts``.  The old
    ``fairness_window_qualification`` node is accepted only as a read-only
    historical adapter so existing reports remain auditable; it is never
    written by the current replay producer and never establishes promotion.
    """
    payload = dict(results or {})
    current = payload.get(REPLAY_WINDOW_COVERAGE_FACTS_KEY)
    if isinstance(current, Mapping):
        return {**dict(current), "facts_source": REPLAY_WINDOW_COVERAGE_FACTS_KEY}
    if allow_legacy:
        legacy = payload.get(LEGACY_REPLAY_QUALIFICATION_KEY)
        if isinstance(legacy, Mapping):
            legacy_payload = dict(legacy)
            return {
                **legacy_payload,
                # Keep the historical values for audit, but never expose them
                # as the current qualification consumed by promotion readers.
                "status": "unavailable",
                "reason": "legacy_replay_window_coverage_read_only",
                "can_be_used_for_replace_decision": False,
                "can_be_used_for_model_promotion": False,
                "facts_source": LEGACY_REPLAY_QUALIFICATION_KEY,
                "legacy_read_only": True,
                "legacy_status": legacy_payload.get("status"),
                "legacy_can_be_used_for_replace_decision": legacy_payload.get(
                    "can_be_used_for_replace_decision"
                ),
            }
    return {
        "status": "unavailable",
        "reason": "replay_window_coverage_facts_missing",
        "facts_source": "missing",
        "facts_only": True,
    }


def _summarize_backfill_result(*, result: object, replay_mode: str, dry_run: bool) -> JsonDict:
    if result is None:
        return {
            "status": "skipped",
            "replay_mode": replay_mode,
            "dry_run": bool(dry_run),
            "facts_only": True,
        }
    return {
        "status": "ok",
        "replay_mode": replay_mode,
        "dry_run": bool(dry_run),
        "considered_days": int(getattr(result, "considered_days", 0) or 0),
        "days_with_missing_snapshot": int(getattr(result, "days_with_missing_snapshot", 0) or 0),
        "missing_files_total": int(getattr(result, "missing_files_total", 0) or 0),
        "missing_files_by_trader": dict(getattr(result, "missing_files_by_trader", {}) or {}),
        "files_written": int(getattr(result, "files_written", 0) or 0),
        "errors": int(getattr(result, "errors", 0) or 0),
        "facts_only": True,
    }


def _refresh_derived_reports() -> JsonDict:
    out: JsonDict = {"facts_only": True}
    try:
        from zservices.trading.promotion_evidence_service import (
            OUT_LAST as PROMOTION_LAST,
            generate_promotion_evidence_report,
        )

        promo = generate_promotion_evidence_report(write=True)
        out["promotion_evidence"] = {
            "status": str(promo.get("status") or "ok"),
            "path": str(PROMOTION_LAST).replace("\\", "/"),
        }
    except DERIVED_REPORT_BEST_EFFORT_EXCEPTIONS as exc:
        out["promotion_evidence"] = {"status": "error", "error": str(exc)}

    try:
        from zservices.preflight.weekly_governance_review_service import (
            OUT_LAST as WEEKLY_REVIEW_LAST,
            generate_weekly_governance_review_report,
        )

        review = generate_weekly_governance_review_report(write=True)
        out["weekly_governance_review"] = {
            "status": str(review.get("status") or "ok"),
            "path": str(WEEKLY_REVIEW_LAST).replace("\\", "/"),
        }
    except DERIVED_REPORT_BEST_EFFORT_EXCEPTIONS as exc:
        out["weekly_governance_review"] = {"status": "error", "error": str(exc)}
    return out


def _build_stock_selector_snapshot() -> JsonDict:
    registry = get_stock_selector_config_registry(bootstrap=False)
    current = _dict_or_empty(registry.get_current("global"))
    activation = registry.resolve_current_activation(env_tag="global")
    config = _dict_value_or_empty(current, "config")
    metadata = _dict_value_or_empty(current, "metadata")
    model_paths = _dict_value_or_empty(config, "lgbm_ranker_model_paths")
    existing_model_paths: dict[str, str] = {}
    missing_model_paths: dict[str, str] = {}
    for trader_type, raw_path in model_paths.items():
        path_str = str(raw_path or "").strip()
        if not path_str:
            continue
        path = Path(path_str)
        if path.exists():
            existing_model_paths[str(trader_type)] = str(path.as_posix())
        else:
            missing_model_paths[str(trader_type)] = str(path.as_posix())
    manifest_path = Path(str(metadata.get("manifest_path") or "").strip()) if str(metadata.get("manifest_path") or "").strip() else None
    manifest_exists = bool(manifest_path is not None and manifest_path.exists())
    model_content_identities = {
        trader_type: _file_content_identity(Path(path))
        for trader_type, path in existing_model_paths.items()
    }
    manifest_content_identity = (
        _file_content_identity(manifest_path)
        if manifest_path is not None
        else {"status": "missing", "path": "", "facts_only": True}
    )
    return {
        "status": (
            "ok"
            if existing_model_paths
            and not missing_model_paths
            and str(manifest_content_identity.get("status") or "") == "ok"
            else "error"
        ),
        "version_id": str(current.get("version_id") or ""),
        "selector_engine": str(metadata.get("selector_engine") or ""),
        "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
        "manifest_exists": bool(manifest_exists),
        "design_version": str(metadata.get("design_version") or ""),
        "feature_set_version": str(metadata.get("feature_set_version") or ""),
        "training_profile_id": str(metadata.get("training_profile_id") or ""),
        "model_paths": existing_model_paths,
        "model_path_by_trader": existing_model_paths,
        "model_content_identities_by_trader": model_content_identities,
        "missing_model_paths": missing_model_paths,
        "manifest_content_identity": manifest_content_identity,
        "registry_activation": activation,
        "facts_only": True,
    }


def _build_rl_incumbents_snapshot(*, trader_types: list[str]) -> JsonDict:
    payload = _read_json_dict(RL_INCIDENCE_REGISTRY_PATH)
    incumbents = _dict_value_or_empty(payload, "incumbents")
    requested = [item for item in trader_types if str(item) != "default"]
    by_trader: JsonDict = {}
    missing_traders: list[str] = []
    for trader_type in requested:
        node = _dict_value_or_empty(incumbents, str(trader_type))
        artifact_id = str(node.get("artifact_id") or "").strip()
        manifest_path_str = str(node.get("manifest_path") or "").strip()
        manifest_path = Path(manifest_path_str) if manifest_path_str else None
        signature = _dict_value_or_empty(node, "signature")
        signature_json = json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        signature_digest = hashlib.sha256(signature_json.encode("utf-8")).hexdigest()[:16] if signature else ""
        run_id = str(node.get("run_id") or "").strip() or (
            manifest_path.parent.name if manifest_path is not None else ""
        )
        manifest_exists = bool(manifest_path is not None and manifest_path.exists())
        manifest_content_identity = (
            _file_content_identity(manifest_path)
            if manifest_path is not None
            else {"status": "missing", "path": "", "facts_only": True}
        )
        model_content_identity = _file_content_identity(
            Path("models") / "models" / f"{artifact_id}.zip"
        )
        metadata_content_identity = _file_content_identity(
            Path("models") / "metadata" / f"{artifact_id}.json"
        )
        status = (
            "ok"
            if artifact_id
            and run_id
            and manifest_exists
            and signature_digest
            and str(manifest_content_identity.get("status") or "") == "ok"
            and str(model_content_identity.get("status") or "") == "ok"
            and str(metadata_content_identity.get("status") or "") == "ok"
            else "missing"
        )
        if status != "ok":
            missing_traders.append(str(trader_type))
        by_trader[str(trader_type)] = {
            "status": status,
            "artifact_id": artifact_id,
            "run_id": run_id,
            "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
            "manifest_exists": bool(manifest_exists),
            "manifest_content_identity": manifest_content_identity,
            "model_content_identity": model_content_identity,
            "metadata_content_identity": metadata_content_identity,
            "signature": signature,
            "signature_digest": signature_digest,
            "updated_at_utc": str(node.get("updated_at_utc") or ""),
            "as_of_date": str(node.get("as_of_date") or ""),
            "facts_only": True,
        }
    return {
        "status": "ok" if not missing_traders else "error",
        "identity_contract_version": "rl_incumbent_identity_v1",
        "registry_path": str(RL_INCIDENCE_REGISTRY_PATH.as_posix()),
        "updated_at_utc": str(payload.get("updated_at_utc") or ""),
        "missing_traders": missing_traders,
        "by_trader": by_trader,
        "facts_only": True,
    }


def _build_current_incumbents_snapshot(*, trader_types: list[str]) -> JsonDict:
    return {
        "generated_at": _utc_now_iso(),
        "stock_selector": _build_stock_selector_snapshot(),
        "rl_incumbents": _build_rl_incumbents_snapshot(trader_types=trader_types),
        "facts_only": True,
    }


def _build_current_incumbents_plan_alignment(
    *,
    plan_root: Path,
    trading_days: list[str],
    trader_types: list[str],
    current_incumbents_snapshot: Mapping[str, object] | None,
) -> JsonDict:
    """Verify rebuilt plans loaded the frozen selector and RL incumbents."""
    snapshot = _dict_or_empty(current_incumbents_snapshot)
    selector_snapshot = _dict_value_or_empty(snapshot, "stock_selector")
    rl_snapshot = _dict_value_or_empty(snapshot, "rl_incumbents")
    if str(rl_snapshot.get("identity_contract_version") or "") != "rl_incumbent_identity_v1":
        return {
            "status": "mismatch",
            "can_be_used_for_replace_decision": False,
            "reason": "identity_contract_missing",
            "facts_only": True,
        }

    expected_by_trader = _dict_value_or_empty(rl_snapshot, "by_trader")
    expected_selector_version_id = str(selector_snapshot.get("version_id") or "").strip()
    expected_selector_model_path_by_trader = _dict_value_or_empty(
        selector_snapshot,
        "model_path_by_trader",
    )
    requested = [trader for trader in trader_types if str(trader) != "default"]
    by_trader: JsonDict = {}
    mismatch_samples: JsonRows = []
    for trader_type in requested:
        trader_key = str(trader_type)
        expected = _dict_value_or_empty(expected_by_trader, trader_key)
        expected_identity = {
            "artifact_id": str(expected.get("artifact_id") or ""),
            "run_id": str(expected.get("run_id") or ""),
            "manifest_path": str(expected.get("manifest_path") or ""),
            "signature_digest": str(expected.get("signature_digest") or ""),
        }
        expected_selector_model_path = str(
            expected_selector_model_path_by_trader.get(trader_key) or ""
        ).strip().replace("\\", "/")
        missing_fields = [key for key, value in expected_identity.items() if not value]
        if not expected_selector_model_path and not expected_selector_version_id:
            missing_fields.append("stock_selector_version_id")
        mismatched_fields: set[str] = set()
        checked_plan_count = 0
        for day_str in trading_days:
            plan_path = plan_path_for(plan_root=plan_root, as_of=date.fromisoformat(day_str), trader_type=trader_key)
            payload = _read_json_dict(plan_path)
            plan_metadata = _dict_value_or_empty(payload, "plan_metadata")
            stock_selection = _dict_value_or_empty(plan_metadata, "stock_selection")
            rl_runtime = _dict_value_or_empty(plan_metadata, "rl_runtime")
            actual_by_trader = _dict_value_or_empty(rl_runtime, "incumbents_by_trader")
            actual = _dict_value_or_empty(actual_by_trader, trader_key)
            checked_plan_count += 1
            actual_identity = {
                "artifact_id": str(actual.get("artifact_id") or ""),
                "run_id": str(actual.get("run_id") or ""),
                "manifest_path": str(actual.get("manifest_path") or ""),
                "signature_digest": str(actual.get("signature_digest") or ""),
            }
            for field, expected_value in expected_identity.items():
                if not expected_value or actual_identity[field] != expected_value:
                    mismatched_fields.add(field)
            if expected_selector_model_path:
                selector_snapshot_path = Path(str(stock_selection.get("snapshot_path") or ""))
                selector_payload = _read_json_dict(selector_snapshot_path)
                selection_by_trader = _dict_value_or_empty(
                    selector_payload,
                    "stock_selection_by_trader",
                )
                trader_selection = _dict_value_or_empty(selection_by_trader, trader_key)
                diagnostics = _dict_value_or_empty(trader_selection, "diagnostics")
                actual_selector_model_path = str(
                    diagnostics.get("model_path") or ""
                ).strip().replace("\\", "/")
                if actual_selector_model_path != expected_selector_model_path:
                    mismatched_fields.add("stock_selector_model_path")
            elif (
                str(stock_selection.get("stock_selector_version_id") or "").strip()
                != expected_selector_version_id
            ):
                mismatched_fields.add("stock_selector_version_id")
            if mismatched_fields and len(mismatch_samples) < 8:
                mismatch_samples.append({
                    "as_of_date": str(day_str),
                    "trader_type": trader_key,
                    "plan_path": str(plan_path.as_posix()),
                    "facts_only": True,
                })
        status = "ok" if not missing_fields and not mismatched_fields else "mismatch"
        by_trader[trader_key] = {
            "status": status,
            "expected_identity": expected_identity,
            "expected_stock_selector_version_id": expected_selector_version_id,
            "expected_stock_selector_model_path": expected_selector_model_path,
            "checked_plan_count": int(checked_plan_count),
            "missing_expected_fields": missing_fields,
            "mismatch_fields": sorted(mismatched_fields),
            "facts_only": True,
        }

    mismatched_traders = [
        trader for trader, item in by_trader.items()
        if str(_dict_or_empty(item).get("status") or "") != "ok"
    ]
    return {
        "status": "ok" if not mismatched_traders else "mismatch",
        "can_be_used_for_replace_decision": not bool(mismatched_traders),
        "reason": "current_incumbent_plan_identity_matched" if not mismatched_traders else "current_incumbent_plan_identity_mismatch",
        "plan_root": str(plan_root.as_posix()),
        "checked_trading_days": int(len(trading_days)),
        "mismatched_traders": mismatched_traders,
        "mismatch_samples": mismatch_samples,
        "by_trader": by_trader,
        "facts_only": True,
    }


def _validate_current_selector_snapshot_root(
    *,
    snapshot_root: Path,
    trading_days: Sequence[str],
    trader_types: Sequence[str],
    current_incumbents_snapshot: Mapping[str, object] | None,
    snapshot_is_explicit_override: bool = False,
) -> JsonDict:
    """Fail before replay when formal-current snapshots use another selector.

    A live registry activation date bounds dynamically resolved snapshots. An
    explicit, fully fingerprinted snapshot override is already a frozen
    identity anchor for historical research and may span dates before that
    registry entry was activated.
    """
    incumbents = _dict_or_empty(current_incumbents_snapshot)
    selector = _dict_value_or_empty(incumbents, "stock_selector")
    expected_version = str(selector.get("version_id") or "").strip()
    expected_paths = _dict_value_or_empty(selector, "model_path_by_trader")
    activation = _dict_value_or_empty(selector, "registry_activation")
    activation_boundary = str(
        activation.get("plan_dates_must_be_strictly_after") or ""
    ).strip()
    requested = [str(trader) for trader in trader_types if str(trader) != "default"]
    if not expected_paths and not expected_version:
        return {
            "status": "not_required",
            "reason": "current_selector_identity_not_declared",
            "facts_only": True,
        }

    issues: JsonRows = []
    checked_snapshot_count = 0
    pre_activation_days: list[str] = []
    for raw_day in trading_days:
        day = str(raw_day)
        if (
            activation_boundary
            and day <= activation_boundary
        ):
            if snapshot_is_explicit_override:
                pre_activation_days.append(day)
            else:
                issues.append({
                    "as_of_date": day,
                    "issue": "selector_snapshot_predates_explicit_activation",
                    "plan_dates_must_be_strictly_after": activation_boundary,
                    "registry_updated_at": str(activation.get("registry_updated_at") or ""),
                })
                if len(issues) >= 12:
                    break
                continue
        snapshot_path = snapshot_path_for(
            snapshot_root=snapshot_root,
            as_of=date.fromisoformat(day),
        )
        payload = _read_json_dict(snapshot_path)
        if not payload:
            issues.append({
                "as_of_date": day,
                "issue": "selector_snapshot_missing_or_unreadable",
                "snapshot_path": str(snapshot_path.as_posix()),
            })
            continue
        checked_snapshot_count += 1
        selection_by_trader = _dict_value_or_empty(payload, "stock_selection_by_trader")
        for trader in requested:
            expected_path = str(expected_paths.get(trader) or "").strip().replace("\\", "/")
            if expected_path:
                trader_selection = _dict_value_or_empty(selection_by_trader, trader)
                diagnostics = _dict_value_or_empty(trader_selection, "diagnostics")
                actual_path = str(diagnostics.get("model_path") or "").strip().replace("\\", "/")
                if actual_path != expected_path:
                    issues.append({
                        "as_of_date": day,
                        "trader_type": trader,
                        "issue": "stock_selector_model_path_mismatch",
                        "expected": expected_path,
                        "actual": actual_path,
                        "snapshot_path": str(snapshot_path.as_posix()),
                    })
            elif str(payload.get("stock_selector_version_id") or "").strip() != expected_version:
                issues.append({
                    "as_of_date": day,
                    "trader_type": trader,
                    "issue": "stock_selector_version_id_mismatch",
                    "expected": expected_version,
                    "actual": str(payload.get("stock_selector_version_id") or "").strip(),
                    "snapshot_path": str(snapshot_path.as_posix()),
                })
            if len(issues) >= 12:
                break
        if len(issues) >= 12:
            break

    temporal_mismatch = any(
        str(_dict_or_empty(issue).get("issue") or "")
        == "selector_snapshot_predates_explicit_activation"
        for issue in issues
    )
    return {
        "status": "ok" if not issues else "mismatch",
        "reason": (
            "current_selector_snapshot_identity_matched"
            if not issues
            else (
                "current_selector_snapshot_predates_explicit_activation"
                if temporal_mismatch
                else "current_selector_snapshot_identity_mismatch"
            )
        ),
        "snapshot_root": str(snapshot_root.as_posix()),
        "expected_snapshot_count": int(len(trading_days)),
        "checked_snapshot_count": int(checked_snapshot_count),
        "snapshot_is_explicit_override": bool(snapshot_is_explicit_override),
        "pre_activation_day_count": int(len(pre_activation_days)),
        "pre_activation_days": list(pre_activation_days[:12]),
        "historical_override_only": bool(snapshot_is_explicit_override and pre_activation_days),
        "activation_boundary_enforced": bool(
            activation_boundary and not snapshot_is_explicit_override
        ),
        "expected_stock_selector_version_id": expected_version,
        "expected_stock_selector_model_path_by_trader": {
            str(key): str(value).strip().replace("\\", "/")
            for key, value in expected_paths.items()
            if str(key).strip() and str(value).strip()
        },
        "selector_registry_activation": activation,
        "issue_count": int(len(issues)),
        "issue_samples": issues,
        "facts_only": True,
    }


def _apply_incumbent_identity_qualification(
    *,
    qualification: Mapping[str, object],
    identity_alignment: Mapping[str, object],
) -> JsonDict:
    out = dict(qualification)
    if not bool(out.get("required_for_replace_decision")):
        return out
    if bool(identity_alignment.get("can_be_used_for_replace_decision")):
        return out
    if not bool(out.get("can_be_used_for_replace_decision")):
        out["incumbent_identity_alignment_status"] = str(
            identity_alignment.get("status") or "mismatch"
        )
        out["incumbent_identity_alignment_reason"] = str(
            identity_alignment.get("reason") or "current_incumbent_plan_identity_mismatch"
        )
        return out
    out["status"] = "incumbent_identity_mismatch"
    out["can_be_used_for_replace_decision"] = False
    out["reason"] = "current_fair25d_requires_matched_incumbent_identity"
    out["incumbent_identity_alignment_status"] = str(identity_alignment.get("status") or "mismatch")
    return out


def _apply_selector_temporal_qualification(
    *,
    qualification: Mapping[str, object],
    selector_identity: Mapping[str, object],
) -> JsonDict:
    """Keep pre-activation explicit overrides research-only in replay facts."""
    out = dict(qualification)
    if not bool(out.get("required_for_replace_decision")):
        return out
    if not bool(selector_identity.get("historical_override_only")):
        return out
    out["status"] = "historical_selector_override"
    out["can_be_used_for_replace_decision"] = False
    out["reason"] = "current_fair25d_requires_post_explicit_activation_selector_window"
    out["selector_temporal_identity"] = dict(selector_identity)
    return out


def _summarize_effective_25d_evidence(
    *,
    offline_eval_report: Mapping[str, object],
    trader_types: list[str],
) -> JsonDict:
    results = _dict_value_or_empty(offline_eval_report, "results")
    requested_traders = [trader_type for trader_type in trader_types if trader_type != "default"]
    if results and not any(f"{trader_type}__25" in results for trader_type in requested_traders):
        return {
            "status": "not_applicable",
            "reason": "non_25d_horizon",
            "by_trader": {},
            "insufficient_traders": [],
            "facts_only": True,
        }
    by_trader: JsonDict = {}
    insufficient_traders: list[str] = []
    for trader_type in trader_types:
        if trader_type == "default":
            continue
        row = _dict_value_or_empty(results, f"{trader_type}__25")
        gate = _dict_value_or_empty(row, "effective_25d_evidence")
        reported_status = str(gate.get("status") or "missing").strip().lower()
        valid_decision_days = _int_or_none(gate.get("days_with_valid_decision"))
        valid_decision_ratio = _float_or_none(gate.get("valid_decision_ratio"))
        canonical_decision_evidence = (
            valid_decision_days is not None and valid_decision_ratio is not None
        )
        status = reported_status if canonical_decision_evidence else "insufficient"
        reason = (
            str(gate.get("reason") or "missing_effective_25d_evidence")
            if canonical_decision_evidence
            else "valid_decision_evidence_missing_rebuild_required"
        )
        by_trader[trader_type] = {
            "status": status,
            "reason": reason,
            "days_total": _int_or_zero(gate.get("days_total")),
            "days_with_any_signal": _int_or_zero(gate.get("days_with_any_signal")),
            "days_with_non_hold_action": _int_or_zero(
                gate.get("days_with_non_hold_action", gate.get("days_with_any_signal"))
            ),
            "days_with_valid_decision": valid_decision_days,
            "effective_signal_ratio": gate.get("effective_signal_ratio"),
            "valid_decision_ratio": valid_decision_ratio,
            "valid_decision_evidence_present": canonical_decision_evidence,
            "facts_only": True,
        }
        if status != "ok":
            insufficient_traders.append(trader_type)
    return {
        "status": "ok" if by_trader and not insufficient_traders else "insufficient",
        "by_trader": by_trader,
        "insufficient_traders": insufficient_traders,
        "facts_only": True,
    }


def _load_effective_25d_evidence_from_replay_item(
    *,
    replay_item: Mapping[str, object],
    trader_types: list[str],
) -> JsonDict:
    existing = _dict_value_or_empty(replay_item, "effective_25d_evidence")
    if _dict_value_or_empty(existing, "by_trader"):
        return existing
    artifacts = _dict_value_or_empty(replay_item, "artifacts")
    _, report, _ = resolve_offline_eval_artifact_path(artifacts, view="history")
    if report:
        return _summarize_effective_25d_evidence(
            offline_eval_report=report,
            trader_types=trader_types,
        )
    return _summarize_effective_25d_evidence(
        offline_eval_report={},
        trader_types=trader_types,
    )


def _apply_effective_25d_evidence_qualification(
    *,
    qualification: Mapping[str, object],
    evidence: Mapping[str, object],
) -> JsonDict:
    out = dict(qualification)
    if not bool(out.get("required_for_replace_decision")):
        return out
    if not bool(out.get("can_be_used_for_replace_decision")):
        return out
    if str(evidence.get("status") or "").strip().lower() == "ok":
        return out
    out["status"] = "insufficient_effective_25d_evidence"
    out["can_be_used_for_replace_decision"] = False
    out["reason"] = "current_fair25d_requires_effective_25d_evidence"
    out["effective_25d_evidence"] = dict(evidence)
    return out


def _load_current_incumbents_snapshot_override(
    *,
    override_path: str | None,
    runtime_channel: str,
) -> tuple[JsonDict | None, JsonDict]:
    path_text = str(override_path or "").strip()
    channel = _normalize_runtime_channel(runtime_channel)
    if not path_text:
        return None, {
            "status": "not_requested",
            "runtime_channel": channel,
            "facts_only": True,
        }
    if channel == DEFAULT_RUNTIME_CHANNEL:
        raise ValueError("official_runtime_channel_cannot_use_current_incumbents_snapshot_override_path")
    path = Path(path_text)
    payload = _read_json_dict(path)
    snapshot_source = "standalone_snapshot"
    if isinstance(payload.get("current_incumbents_snapshot"), dict):
        snapshot = payload["current_incumbents_snapshot"]
        snapshot_source = "snapshot_envelope"
    else:
        replay_results = _dict_or_empty(payload.get("results"))
        if isinstance(replay_results.get("current_incumbents_snapshot"), dict):
            snapshot = replay_results["current_incumbents_snapshot"]
            snapshot_source = "replay_results"
        else:
            snapshot = payload
    if not isinstance(snapshot, dict) or not snapshot:
        raise ValueError(f"invalid_current_incumbents_snapshot_override_path:{path_text}")
    stock_selector = _dict_value_or_empty(snapshot, "stock_selector")
    model_paths = {
        str(trader_type): str(model_path or "").strip().replace("\\", "/")
        for trader_type, model_path in _dict_value_or_empty(
            stock_selector,
            "model_paths",
        ).items()
        if str(model_path or "").strip()
    }
    model_path_by_trader = {
        str(trader_type): str(model_path or "").strip().replace("\\", "/")
        for trader_type, model_path in _dict_value_or_empty(
            stock_selector,
            "model_path_by_trader",
        ).items()
        if str(model_path or "").strip()
    }
    if model_paths and model_path_by_trader and model_paths != model_path_by_trader:
        raise ValueError(
            "current_incumbents_snapshot_override_selector_model_path_alias_conflict"
        )
    digest = hashlib.sha256(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    return dict(snapshot), {
        "status": "loaded",
        "runtime_channel": channel,
        "path": str(path).replace("\\", "/"),
        "snapshot_source": snapshot_source,
        "content_digest": digest,
        "facts_only": True,
    }


def _resolve_trader_rl_serving_registry_path(
    *,
    override_path: str | None,
    runtime_channel: str,
) -> tuple[str, JsonDict]:
    path_text = str(override_path or "").strip()
    channel = _normalize_runtime_channel(runtime_channel)
    if not path_text:
        return str(RL_INCIDENCE_REGISTRY_PATH.as_posix()), {
            "status": "default",
            "runtime_channel": channel,
            "path": str(RL_INCIDENCE_REGISTRY_PATH.as_posix()),
            "facts_only": True,
        }
    if channel == DEFAULT_RUNTIME_CHANNEL:
        raise ValueError("official_runtime_channel_cannot_use_trader_rl_serving_registry_override_path")
    path = Path(path_text)
    payload = _read_json_dict(path)
    incumbents = payload.get("incumbents") if isinstance(payload.get("incumbents"), dict) else {}
    if not isinstance(payload, dict) or not payload or not incumbents:
        raise ValueError(f"invalid_trader_rl_serving_registry_override_path:{path_text}")
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    return str(path.as_posix()), {
        "status": "loaded",
        "runtime_channel": channel,
        "path": str(path).replace("\\", "/"),
        "content_digest": digest,
        "facts_only": True,
    }


def _validate_current_incumbents(snapshot: Mapping[str, object]) -> list[str]:
    issues: list[str] = []

    def _check_content(
        identity: Mapping[str, object],
        *,
        location: str,
        expected_path: str = "",
        allow_content_change: bool = False,
    ) -> None:
        if str(identity.get("status") or "") != "ok" or not str(identity.get("content_digest") or ""):
            return  # The existing contract checks below report missing evidence.
        path_text = str(identity.get("path") or "").strip()
        if not path_text:
            issues.append(f"{location}:path_missing")
            return
        if expected_path and Path(path_text).resolve() != Path(expected_path).resolve():
            issues.append(f"{location}:path_mismatch")
            return
        actual = _file_content_identity(Path(path_text))
        if actual.get("status") != "ok":
            issues.append(f"{location}:file_unavailable")
        elif not allow_content_change and (
            actual.get("content_digest") != identity.get("content_digest")
            or actual.get("size_bytes") != identity.get("size_bytes")
        ):
            issues.append(f"{location}:content_changed")

    stock_selector = _dict_value_or_empty(snapshot, "stock_selector")
    rl_incumbents = _dict_value_or_empty(snapshot, "rl_incumbents")
    if str(stock_selector.get("status") or "") != "ok":
        if not stock_selector.get("model_paths"):
            issues.append("stock_selector_current_model_paths_missing")
        if stock_selector.get("missing_model_paths"):
            issues.append("stock_selector_current_model_paths_broken")
        if str(stock_selector.get("manifest_path") or "").strip() and not bool(stock_selector.get("manifest_exists")):
            issues.append("stock_selector_manifest_missing")
    selector_manifest_identity = _dict_value_or_empty(
        stock_selector,
        "manifest_content_identity",
    )
    if str(selector_manifest_identity.get("status") or "") != "ok" or not str(
        selector_manifest_identity.get("content_digest") or ""
    ):
        issues.append("stock_selector_manifest_content_identity_missing")
    _check_content(selector_manifest_identity, location="stock_selector_manifest_content_identity",
                   expected_path=str(stock_selector.get("manifest_path") or ""))
    selector_model_identities = _dict_value_or_empty(
        stock_selector,
        "model_content_identities_by_trader",
    )
    for trader_type in _dict_or_empty(stock_selector.get("model_paths")):
        model_identity = _dict_or_empty(selector_model_identities.get(trader_type))
        if str(model_identity.get("status") or "") != "ok" or not str(
            model_identity.get("content_digest") or ""
        ):
            issues.append(
                f"stock_selector_model_content_identity_missing:{trader_type}"
            )
        _check_content(model_identity, location=f"stock_selector_model_content_identity:{trader_type}",
                       expected_path=str(_dict_or_empty(stock_selector.get("model_paths")).get(trader_type) or ""))
    if str(rl_incumbents.get("status") or "") != "ok":
        for missing_trader in _list_or_empty(rl_incumbents.get("missing_traders")):
            issues.append(f"rl_incumbent_missing:{str(missing_trader)}")
    for raw_trader_type, identity in _dict_value_or_empty(
        rl_incumbents,
        "by_trader",
    ).items():
        trader_type = str(raw_trader_type)
        identity_row = _dict_or_empty(identity)
        mutable_challenger_summary = (
            str(snapshot.get("paired_lane") or "") == "challenger"
            and trader_type == str(snapshot.get("challenger_trader_type") or "")
        )
        for field in ("artifact_id", "run_id", "manifest_path", "signature_digest"):
            if not str(identity_row.get(field) or "").strip():
                issues.append(f"rl_incumbent_identity_missing:{trader_type}:{field}")
        for field in (
            "manifest_content_identity",
            "model_content_identity",
            "metadata_content_identity",
        ):
            content_identity = _dict_or_empty(identity_row.get(field))
            if str(content_identity.get("status") or "") != "ok" or not str(
                content_identity.get("content_digest") or ""
            ):
                issues.append(
                    f"rl_incumbent_content_identity_missing:{trader_type}:{field}"
                )
            _check_content(content_identity, location=f"rl_incumbent_content_identity:{trader_type}:{field}",
                           expected_path=str(identity_row.get("manifest_path") or "") if field == "manifest_content_identity" else "",
                           allow_content_change=(
                               mutable_challenger_summary
                               and field in {"manifest_content_identity", "metadata_content_identity"}
                           ))
        if mutable_challenger_summary:
            manifest_identity = _dict_or_empty(identity_row.get("manifest_content_identity"))
            metadata_identity = _dict_or_empty(identity_row.get("metadata_content_identity"))
            manifest = _read_json_dict(Path(str(manifest_identity.get("path") or "")))
            stages = _dict_or_empty(manifest.get("stages"))
            artifact_stage = _dict_or_empty(stages.get("artifact"))
            expected_identity = {
                "run_id": str(identity_row.get("run_id") or ""),
                "trader_type": trader_type,
                "as_of_date": str(identity_row.get("as_of_date") or ""),
                "artifact_id": str(identity_row.get("artifact_id") or ""),
            }
            observed_manifest_identity = {
                "run_id": str(manifest.get("run_id") or ""),
                "trader_type": str(manifest.get("trader_type") or ""),
                "as_of_date": str(manifest.get("as_of_date") or ""),
                "artifact_id": str(artifact_stage.get("artifact_id") or ""),
            }
            metadata = _read_json_dict(Path(str(metadata_identity.get("path") or "")))
            observed_metadata_identity = {
                "run_id": str(metadata.get("run_id") or ""),
                "trader_type": str(metadata.get("trader_type") or ""),
                "as_of_date": str(metadata.get("as_of_date") or ""),
                "artifact_id": str(metadata.get("model_id") or ""),
            }
            if observed_manifest_identity != expected_identity:
                issues.append(f"rl_incumbent_manifest_identity:{trader_type}:mismatch")
            if observed_metadata_identity != expected_identity:
                issues.append(f"rl_incumbent_metadata_identity:{trader_type}:mismatch")
    return issues


def _uses_frozen_replay_selector_inputs(request_payload: Mapping[str, object]) -> bool:
    return (
        str(request_payload.get("alignment_mode") or "") == "formal-current"
        and str(request_payload.get("replay_mode") or "") == "rebuild_all_with_current_incumbents"
        and str(request_payload.get("evaluation_seat_allocation_mode") or "") == "equal_seat"
        and _is_policy_raw_evaluation_target_source(str(request_payload.get("evaluation_target_source") or ""))
    )


def build_request_fingerprint(
    *,
    request_payload: Mapping[str, object],
    current_incumbents_snapshot: Mapping[str, object] | None,
) -> str:
    target_source = str(request_payload.get("evaluation_target_source") or "")
    research_nav_semantics = ""
    if request_payload.get("evaluation_seat_allocation_mode") == "equal_seat":
        research_nav_semantics = (
            POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
            if _is_policy_raw_evaluation_target_source(target_source)
            else _FORMAL_CURRENT_EQUAL_SEAT_NAV_SEMANTICS
        )
    compact_request = {
        "account_valuation_semantics": (
            f"{ACCOUNT_VALUATION_SEMANTICS}:{ORDER_REPLAY_INITIAL_ACCOUNT_SEMANTICS}"
            + (f":{research_nav_semantics}" if research_nav_semantics else "")
        ),
        "start_date": str(request_payload.get("start_date") or ""),
        "end_date": str(request_payload.get("end_date") or ""),
        "evaluation_trading_days": _list_or_empty(request_payload.get("evaluation_trading_days")),
        "replay_trading_days": _list_or_empty(request_payload.get("replay_trading_days")),
        "trader_types": _list_or_empty(request_payload.get("trader_types")),
        "horizons": _list_or_empty(request_payload.get("horizons")),
        "replay_mode": str(request_payload.get("replay_mode") or ""),
        "window_sampling": str(request_payload.get("window_sampling") or ""),
        "plan_root": str(request_payload.get("plan_root") or ""),
        "snapshot_root": str(request_payload.get("snapshot_root") or ""),
        "account_snapshot_root": str(request_payload.get("account_snapshot_root") or ""),
        "generated_plan_root_base": str(request_payload.get("generated_plan_root_base") or ""),
        "research_experiment_flags": _dict_value_or_empty(
            request_payload,
            "research_experiment_flags",
        ),
        "trading_policy_override_path": str(request_payload.get("trading_policy_override_path") or ""),
        "trading_policy_override_digest": str(request_payload.get("trading_policy_override_digest") or ""),
        "current_incumbents_snapshot_override_path": str(
            request_payload.get("current_incumbents_snapshot_override_path") or ""
        ),
        "current_incumbents_snapshot_override_digest": str(
            request_payload.get("current_incumbents_snapshot_override_digest") or ""
        ),
        "trader_rl_serving_registry_override_path": str(
            request_payload.get("trader_rl_serving_registry_override_path") or ""
        ),
        "trader_rl_serving_registry_override_digest": str(
            request_payload.get("trader_rl_serving_registry_override_digest") or ""
        ),
        "selector_snapshot_content_digest": str(
            request_payload.get("selector_snapshot_content_digest") or ""
        ),
        "selection_identity": _dict_value_or_empty(
            request_payload,
            "selection_identity",
        ),
        "account_seed_content_digest": str(request_payload.get("account_seed_content_digest") or ""),
        "account_seed_contract_version": str(
            request_payload.get("account_seed_contract_version") or ""
        ),
        "account_event_ordering_semantics": str(
            request_payload.get("account_event_ordering_semantics")
            or ACCOUNT_EVENT_ORDERING_SEMANTICS
        ),
        "seat_position_ordering_semantics": str(
            request_payload.get("seat_position_ordering_semantics")
            or SEAT_POSITION_ORDERING_SEMANTICS
        ),
        "shared_execution_condition_identity": _dict_value_or_empty(
            request_payload,
            "shared_execution_condition_identity",
        ),
        "evaluation_target_source": target_source,
    }
    if (
        (target_source or "formal_current") == "formal_current"
        and str(request_payload.get("replay_mode") or "") == "rebuild_all_with_current_incumbents"
    ):
        compact_request["market_env_evidence_semantics"] = REPLAY_MARKET_ENV_EVIDENCE_SEMANTICS
    incumbents_digest = None
    if _uses_frozen_replay_selector_inputs(request_payload):
        compact_request["selector_input_freeze_semantics"] = REPLAY_SELECTOR_INPUT_FREEZE_SEMANTICS
        compact_request["sector_input_freeze_semantics"] = REPLAY_SECTOR_INPUT_FREEZE_SEMANTICS
        compact_request["bound_market_env_input_freeze_semantics"] = REPLAY_BOUND_MARKET_ENV_INPUT_FREEZE_SEMANTICS
    if str(request_payload.get("replay_mode") or "") in {"rebuild_missing_artifacts", "rebuild_all_with_current_incumbents"}:
        compact_request["rl_serving_date_semantics"] = REPLAY_RL_SERVING_DATE_SEMANTICS
        if _is_policy_raw_evaluation_target_source(
            str(request_payload.get("evaluation_target_source") or "")
        ):
            compact_request["frozen_account_valuation_input_semantics"] = FROZEN_REPLAY_ACCOUNT_VALUATION_INPUT_SEMANTICS
    if isinstance(current_incumbents_snapshot, Mapping) and current_incumbents_snapshot:
        selector = _dict_value_or_empty(current_incumbents_snapshot, "stock_selector")
        rl = _dict_value_or_empty(current_incumbents_snapshot, "rl_incumbents")
        rl_by_trader = _dict_value_or_empty(rl, "by_trader")
        incumbents_digest = {
            "selector": {
                "version_id": str(selector.get("version_id") or ""),
                "manifest_path": str(selector.get("manifest_path") or ""),
                "manifest_content_digest": str(
                    _dict_or_empty(selector.get("manifest_content_identity")).get(
                        "content_digest"
                    )
                    or ""
                ),
                "model_content_digests_by_trader": {
                    trader_type: str(
                        _dict_or_empty(identity).get("content_digest") or ""
                    )
                    for trader_type, identity in sorted(
                        _dict_or_empty(
                            selector.get("model_content_identities_by_trader")
                        ).items()
                    )
                },
            },
            "rl": {
                trader_type: {
                    "artifact_id": str(row.get("artifact_id") or ""),
                    "manifest_path": str(row.get("manifest_path") or ""),
                    "manifest_content_digest": str(
                        _dict_or_empty(row.get("manifest_content_identity")).get(
                            "content_digest"
                        )
                        or ""
                    ),
                    "model_content_digest": str(
                        _dict_or_empty(row.get("model_content_identity")).get(
                            "content_digest"
                        )
                        or ""
                    ),
                    "metadata_content_digest": str(
                        _dict_or_empty(row.get("metadata_content_identity")).get(
                            "content_digest"
                        )
                        or ""
                    ),
                    "signature_digest": str(row.get("signature_digest") or ""),
                }
                for trader_type, row in sorted(rl_by_trader.items())
                if isinstance(row, dict)
            },
        }
    body = {"request": compact_request, "incumbents": incumbents_digest}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _content_digest_for_file_set(
    *,
    root: Path,
    pattern: str,
    source_kind: str,
    ignored_json_keys: frozenset[str] = frozenset(),
    relative_paths: list[str] | None = None,
) -> JsonDict:
    """Fingerprint frozen replay inputs by file content, not only their path."""
    try:
        if relative_paths is None:
            files = sorted(path for path in root.glob(pattern) if path.is_file())
            missing_relative_paths: list[str] = []
        else:
            requested_paths = [root / item for item in relative_paths]
            files = [path for path in requested_paths if path.is_file()]
            missing_relative_paths = [
                path.relative_to(root).as_posix()
                for path in requested_paths
                if not path.is_file()
            ]
    except OSError as exc:
        return {
            "status": "error",
            "source_kind": source_kind,
            "root": str(root).replace("\\", "/"),
            "reason": f"input_digest_list_error:{type(exc).__name__}",
            "facts_only": True,
        }
    if not files or missing_relative_paths:
        return {
            "status": "missing",
            "source_kind": source_kind,
            "root": str(root).replace("\\", "/"),
            "file_count": 0,
            "missing_relative_paths": missing_relative_paths[:20],
            "facts_only": True,
        }

    digest = hashlib.sha256()
    try:
        for path in files:
            digest.update(path.name.encode("utf-8"))
            digest.update(b"\x00")
            if ignored_json_keys:
                payload = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("digest_json_root_not_mapping")
                def _normalize(value: object) -> object:
                    if isinstance(value, dict):
                        return {
                            str(key): _normalize(item)
                            for key, item in value.items()
                            if str(key) not in ignored_json_keys
                        }
                    if isinstance(value, list):
                        return [_normalize(item) for item in value]
                    return value

                normalized = _normalize(payload)
                digest.update(
                    json.dumps(
                        normalized,
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")
                )
            else:
                digest.update(path.read_bytes())
            digest.update(b"\x00")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "status": "error",
            "source_kind": source_kind,
            "root": str(root).replace("\\", "/"),
            "reason": f"input_digest_read_error:{type(exc).__name__}",
            "facts_only": True,
        }
    return {
        "status": "ok",
        "source_kind": source_kind,
        "root": str(root).replace("\\", "/"),
        "file_count": int(len(files)),
        "content_digest": digest.hexdigest()[:16],
        "facts_only": True,
    }


def _freeze_replay_selector_snapshots(
    *,
    snapshot_root: Path,
    generated_plan_root: Path,
    trading_days: list[str],
    expected_content_digest: str,
) -> Path:
    """Bind plan generation to run-owned files matching its original identity."""
    if not trading_days or not expected_content_digest:
        raise ValueError("frozen_selector_input_identity_missing")
    frozen_root = generated_plan_root / "research_inputs" / "selector_snapshots"
    frozen_root.mkdir(parents=True, exist_ok=True)
    relative_paths: list[str] = []
    for day in trading_days:
        as_of = date.fromisoformat(day)
        source = snapshot_path_for(snapshot_root=snapshot_root, as_of=as_of)
        target = snapshot_path_for(snapshot_root=frozen_root, as_of=as_of)
        payload = source.read_bytes()
        try:
            with target.open("xb") as stream:
                stream.write(payload)
        except FileExistsError:
            if target.read_bytes() != payload:
                raise ValueError(f"frozen_selector_input_existing_content_mismatch:{day}") from None
        relative_paths.append(target.relative_to(frozen_root).as_posix())
    identity = _content_digest_for_file_set(
        root=frozen_root,
        pattern="*_stock_selection_by_trader.json",
        source_kind="selector_snapshot_root",
        ignored_json_keys=frozenset({"generated_at", "trace_id"}),
        relative_paths=relative_paths,
    )
    if identity.get("status") != "ok" or identity.get("content_digest") != expected_content_digest:
        raise ValueError("frozen_selector_input_copy_digest_mismatch")
    return frozen_root


def _build_frozen_replay_input_digests(
    *,
    snapshot_root: Path,
    account_snapshot_root: Path | None,
    trading_days: list[str] | None = None,
) -> JsonDict:
    account_history_root = (
        _resolve_account_snapshot_history_dir(account_snapshot_root=account_snapshot_root)
        if account_snapshot_root is not None
        else Path()
    )
    selector_snapshot = _content_digest_for_file_set(
        root=snapshot_root,
        pattern="*_stock_selection_by_trader.json",
        source_kind="selector_snapshot_root",
        ignored_json_keys=frozenset({"generated_at", "trace_id"}),
        relative_paths=(
            [f"{day}_stock_selection_by_trader.json" for day in trading_days]
            if trading_days is not None
            else None
        ),
    )
    account_seed = (
        _content_digest_for_file_set(
            root=account_history_root,
            pattern="*_account_snapshot.json",
            source_kind="account_snapshot_root",
            ignored_json_keys=frozenset(),
        )
        if account_snapshot_root is not None
        else {
            "status": "not_requested",
            "source_kind": "account_snapshot_root",
            "facts_only": True,
        }
    )
    return {
        "selector_snapshot": selector_snapshot,
        "account_seed": account_seed,
        "facts_only": True,
    }


def _plan_order_symbols(
    *,
    plan_root: Path,
    plan_date: str,
    trader_types: Sequence[str],
) -> set[str]:
    symbols: set[str] = set()
    for trader_type in trader_types:
        plan_path = plan_path_for(
            plan_root=plan_root,
            as_of=date.fromisoformat(plan_date),
            trader_type=str(trader_type),
        )
        payload = _read_json_dict(plan_path)
        trading_plan = _dict_or_empty(payload.get("trading_plan"))
        for order_raw in _list_or_empty(trading_plan.get("orders")):
            order = _dict_or_empty(order_raw)
            symbol = str(order.get("symbol") or order.get("asset_id") or "").strip()
            if symbol:
                symbols.add(symbol)
    return symbols


def _build_lane_comparability_evidence(
    *,
    lane_id: str,
    shared_execution_condition_identity: Mapping[str, object],
    frozen_market_snapshots_by_execution_date: Mapping[str, Mapping[str, object]],
    backfill_summary: Mapping[str, object],
    plan_root: Path,
    trading_days: Sequence[str],
    trader_types: Sequence[str],
) -> JsonDict:
    expected_execution_days = [str(day) for day in trading_days[1:]]
    rolling_account = _dict_or_empty(backfill_summary.get("rolling_research_account"))
    alignment_reasons: list[str] = []
    execution_identity_scopes: set[str] = set()
    actual_rows: dict[str, JsonDict] = {}
    for item in _list_or_empty(rolling_account.get("execution_days")):
        row = _dict_or_empty(item)
        execution_date = str(row.get("execution_date") or "").strip()
        if not execution_date:
            alignment_reasons.append("execution_identity_date_missing")
            continue
        if execution_date in actual_rows:
            alignment_reasons.append(f"execution_identity_duplicate:{execution_date}")
            continue
        actual_rows[execution_date] = row
    plan_set_rows: JsonRows = []
    shared_status = str(shared_execution_condition_identity.get("status") or "")
    if shared_status != "ok" or not str(
        shared_execution_condition_identity.get("content_digest") or ""
    ):
        alignment_reasons.append("shared_execution_condition_identity_incomplete")
    if shared_execution_condition_identity.get("buy_quantity_contract_version") != BUY_QUANTITY_CONTRACT_VERSION:
        alignment_reasons.append("shared_execution_buy_quantity_contract_invalid")

    for index, execution_date in enumerate(expected_execution_days, start=1):
        plan_date = str(trading_days[index - 1])
        execution_row = actual_rows.get(execution_date)
        if execution_row is None:
            alignment_reasons.append(f"execution_identity_missing:{execution_date}")
            continue
        actual_identity = _dict_or_empty(execution_row.get("execution_input_identity"))
        identity_scope = str(actual_identity.get("identity_scope") or "")
        if identity_scope:
            execution_identity_scopes.add(identity_scope)
        if identity_scope not in SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES:
            alignment_reasons.append(f"execution_identity_scope_invalid:{execution_date}")
            continue
        if actual_identity.get("buy_quantity_contract_version") != BUY_QUANTITY_CONTRACT_VERSION:
            alignment_reasons.append(f"shared_execution_condition_changed:{execution_date}:buy_quantity_contract_version")
        required_identity_fields: tuple[str, ...] = (
            "digest",
            "daily_digest",
            "limit_digest",
            "suspend_digest",
            "calendar_digest",
            "plan_set_digest",
        )
        if identity_scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2:
            required_identity_fields = (*required_identity_fields, "order_daily_digest")
        missing_fields = [
            field for field in required_identity_fields if not str(actual_identity.get(field) or "")
        ]
        if missing_fields:
            alignment_reasons.extend(
                f"execution_identity_field_missing:{execution_date}:{field}"
                for field in missing_fields
            )
            continue
        actual_identity_body = dict(actual_identity)
        actual_digest = str(actual_identity_body.pop("digest", "") or "")
        if _canonical_payload_digest(actual_identity_body) != actual_digest:
            alignment_reasons.append(f"execution_identity_digest_mismatch:{execution_date}")
        if str(actual_identity.get("plan_date") or "") != plan_date:
            alignment_reasons.append(f"execution_identity_plan_date_mismatch:{execution_date}")
        if str(actual_identity.get("execution_date") or "") != execution_date:
            alignment_reasons.append(f"execution_identity_execution_date_mismatch:{execution_date}")
        frozen_snapshot = frozen_market_snapshots_by_execution_date.get(execution_date)
        if not isinstance(frozen_snapshot, Mapping):
            alignment_reasons.append(f"frozen_execution_market_snapshot_missing:{execution_date}")
            continue
        daily_by_symbol = _dict_or_empty(frozen_snapshot.get("daily_by_symbol"))
        order_symbols = _plan_order_symbols(
            plan_root=plan_root,
            plan_date=plan_date,
            trader_types=trader_types,
        )
        missing_order_symbols = sorted(order_symbols - set(daily_by_symbol))
        if missing_order_symbols:
            alignment_reasons.append(
                f"frozen_execution_symbol_coverage_missing:{execution_date}:"
                + ",".join(missing_order_symbols)
            )
            continue
        # V2 records an explicit digest for the symbols actually ordered.
        # V1's daily digest can cover either the injected shared snapshot or
        # the order-only snapshot, so compare it against the same order scope
        # projected from the already-frozen market facts.
        identity_interpretation = interpret_execution_input_identity(
            actual_identity,
            expected_plan_date=plan_date,
            expected_execution_date=execution_date,
            market_snapshot=frozen_snapshot,
            ordered_symbols=sorted(order_symbols),
        )
        if identity_interpretation.get("status") != "ok":
            reason = str(identity_interpretation.get("reason") or "identity_invalid")
            if reason == "identity_order_daily_digest_mismatch":
                alignment_reasons.append(
                    f"shared_execution_condition_changed:{execution_date}:order_daily_digest"
                )
            elif reason == "identity_daily_digest_mismatch":
                alignment_reasons.append(
                    f"shared_execution_condition_changed:{execution_date}:daily_digest"
                )
            else:
                alignment_reasons.append(f"execution_identity_invalid:{execution_date}:{reason}")
        elif (
            identity_scope == NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V1
            and identity_interpretation.get("daily_scope") == "unknown"
        ):
            alignment_reasons.append(
                f"shared_execution_condition_changed:{execution_date}:daily_digest"
            )
        expected_components = {
            "limit_digest": _canonical_payload_digest(
                _dict_or_empty(frozen_snapshot.get("limits"))
            ),
            "suspend_digest": _canonical_payload_digest(
                _list_or_empty(frozen_snapshot.get("suspended_symbols"))
            ),
            "calendar_digest": _canonical_payload_digest(
                _dict_or_empty(frozen_snapshot.get("calendar"))
            ),
        }
        for field, expected_digest in expected_components.items():
            if str(actual_identity.get(field) or "") != expected_digest:
                alignment_reasons.append(f"shared_execution_condition_changed:{execution_date}:{field}")
        if str(actual_identity.get("execution_semantics") or "") != str(
            shared_execution_condition_identity.get("execution_semantics") or ""
        ):
            alignment_reasons.append(
                f"shared_execution_condition_changed:{execution_date}:execution_semantics"
            )
        for field in ("commission", "slippage"):
            actual_value = _float_or_none(actual_identity.get(field))
            shared_value = _float_or_none(shared_execution_condition_identity.get(field))
            if actual_value is None or shared_value is None or actual_value != shared_value:
                alignment_reasons.append(
                    f"shared_execution_condition_changed:{execution_date}:{field}"
                )
        plan_set_rows.append(
            {
                "plan_date": plan_date,
                "execution_date": execution_date,
                "plan_set_digest": str(actual_identity.get("plan_set_digest") or ""),
            }
        )

    if len(plan_set_rows) != len(expected_execution_days):
        alignment_reasons.append("lane_plan_set_identity_incomplete")
    unique_reasons = list(dict.fromkeys(alignment_reasons))
    lane_plan_set_body: JsonDict = {
        "identity_version": LANE_PLAN_SET_IDENTITY_VERSION,
        "lane_id": str(lane_id),
        "expected_execution_day_count": int(len(expected_execution_days)),
        "plan_sets_by_execution_day": plan_set_rows,
    }
    lane_plan_set_identity: JsonDict = {
        **lane_plan_set_body,
        "status": "ok" if len(plan_set_rows) == len(expected_execution_days) else "incomplete",
        "content_digest": _canonical_payload_digest(lane_plan_set_body),
    }
    return {
        "lane_id": str(lane_id),
        "shared_execution_condition_identity": dict(shared_execution_condition_identity),
        "actual_execution_alignment": {
            "status": "ok" if not unique_reasons else "incomplete",
            "reasons": unique_reasons,
            "checked_execution_day_count": int(len(plan_set_rows)),
            "execution_identity_scopes": sorted(execution_identity_scopes),
        },
        "lane_plan_set_identity": lane_plan_set_identity,
        "facts_only": True,
    }


def _build_single_lane_comparability_result(
    *,
    lane_id: str,
    shared_execution_condition_identity: Mapping[str, object],
    frozen_market_snapshots_by_execution_date: Mapping[str, Mapping[str, object]],
    backfill_summary: Mapping[str, object],
    plan_root: Path,
    trading_days: Sequence[str],
    trader_types: Sequence[str],
) -> JsonDict:
    """Build one lane's evidence and explicit not-yet-aggregated F/R/A status."""
    lane_evidence = _build_lane_comparability_evidence(
        lane_id=lane_id,
        shared_execution_condition_identity=shared_execution_condition_identity,
        frozen_market_snapshots_by_execution_date=frozen_market_snapshots_by_execution_date,
        backfill_summary=backfill_summary,
        plan_root=plan_root,
        trading_days=trading_days,
        trader_types=trader_types,
    )
    return {
        "lane_comparability_evidence": lane_evidence,
        "fra_comparability_qualification": {
            "status": "not_available",
            "reason": "single_lane_replay_requires_external_fra_aggregation",
            "lanes_present": [lane_id],
            "required_lanes": list(FRA_COMPARISON_LANES),
            "facts_only": True,
        },
    }


def build_fra_comparability_qualification(
    lane_evidence_by_id: Mapping[str, Mapping[str, object]],
    *,
    required_lanes: Sequence[str] = FRA_COMPARISON_LANES,
) -> JsonDict:
    """Qualify requested lanes without requiring their decisions or accounts to match."""
    reasons: list[str] = []
    shared_digests: set[str] = set()
    lanes = tuple(required_lanes)
    if not lanes or len(set(lanes)) != len(lanes) or not set(lanes).issubset(FRA_COMPARISON_LANES):
        return {"status": "not_comparable", "reasons": ["required_lanes_invalid"]}
    for lane_id in lanes:
        evidence = lane_evidence_by_id.get(lane_id)
        if not isinstance(evidence, Mapping):
            reasons.append(f"lane_evidence_missing:{lane_id}")
            continue
        if str(evidence.get("lane_id") or "") != lane_id:
            reasons.append(f"lane_identity_mismatch:{lane_id}")
        shared_identity = _dict_or_empty(evidence.get("shared_execution_condition_identity"))
        shared_digest = str(shared_identity.get("content_digest") or "")
        if str(shared_identity.get("status") or "") != "ok" or not shared_digest:
            reasons.append(f"shared_execution_condition_identity_incomplete:{lane_id}")
        else:
            # RAW carries evaluation policy/risk snapshots inside the same
            # request identity so paired RAW seeds can prove that serving
            # consumed one frozen environment.  Those snapshots are
            # lane-specific research inputs, however; they are not shared
            # market/execution conditions for an F/R/A aggregation.  Keep the
            # full identity digest validation above, but compare only the
            # common execution-condition body across lanes.
            shared_identity_body = {
                key: value
                for key, value in shared_identity.items()
                if key not in {
                    "status",
                    "reasons",
                    "content_digest",
                    "facts_only",
                    "evaluation_policy_config_snapshot",
                    "evaluation_risk_config_snapshot",
                }
            }
            full_identity_body = {
                key: value
                for key, value in shared_identity.items()
                if key not in {"status", "reasons", "content_digest", "facts_only"}
            }
            if _canonical_payload_digest(full_identity_body) != shared_digest:
                reasons.append(f"shared_execution_condition_identity_digest_invalid:{lane_id}")
            shared_digests.add(_canonical_payload_digest(shared_identity_body))
        actual_alignment = _dict_or_empty(evidence.get("actual_execution_alignment"))
        if str(actual_alignment.get("status") or "") != "ok":
            reasons.append(f"actual_execution_alignment_incomplete:{lane_id}")
        plan_set_identity = _dict_or_empty(evidence.get("lane_plan_set_identity"))
        plan_set_digest = str(plan_set_identity.get("content_digest") or "")
        if str(plan_set_identity.get("status") or "") != "ok" or not plan_set_digest:
            reasons.append(f"lane_plan_set_identity_incomplete:{lane_id}")
        else:
            plan_set_identity_body = {
                key: value
                for key, value in plan_set_identity.items()
                if key not in {"status", "content_digest", "facts_only"}
            }
            if _canonical_payload_digest(plan_set_identity_body) != plan_set_digest:
                reasons.append(f"lane_plan_set_identity_digest_invalid:{lane_id}")
    if len(shared_digests) > 1:
        reasons.append("shared_execution_condition_digest_mismatch")
    unique_reasons = list(dict.fromkeys(reasons))
    return {
        "status": "comparable" if not unique_reasons else "not_comparable",
        "reasons": unique_reasons,
    }


def _validate_policy_raw_equal_seat_account_seed(*, account_snapshot_root: Path) -> JsonDict:
    """Validate the fixed-capital research seed used by policy RAW promotion."""
    history_root = _resolve_account_snapshot_history_dir(
        account_snapshot_root=account_snapshot_root
    )
    expected_seats = tuple(
        str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES if str(item)
    )
    expected_per_seat = POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL / float(len(expected_seats))
    files = sorted(history_root.glob("*_account_snapshot.json"))
    issues: list[str] = []
    if not expected_seats:
        issues.append("formal_trader_types_missing")
    if not files:
        issues.append("account_seed_snapshots_missing")

    for path in files:
        try:
            payload = _read_json_dict(path)
            seats = _dict_or_empty(payload.get("seats"))
            seat_cash = {
                str(seat_id): _float_or_none(_dict_or_empty(seat).get("cash"))
                for seat_id, seat in seats.items()
                if str(seat_id)
            }
            if set(seat_cash) != set(expected_seats):
                issues.append(f"seat_identity_mismatch:{path.name}")
                continue
            for seat_id in expected_seats:
                value = seat_cash[seat_id]
                if value is None or not math.isfinite(value) or abs(value - expected_per_seat) > 1e-6:
                    issues.append(f"seat_initial_capital_mismatch:{path.name}:{seat_id}")
            projected_seats = build_replay_account_seats(payload)
            for seat_id in expected_seats:
                seat = _dict_or_empty(projected_seats.get(seat_id))
                usable = _float_or_none(seat.get("deployable_cash"))
                if usable is None or not math.isfinite(usable) or abs(usable - expected_per_seat) > 1e-6:
                    issues.append(f"seat_initial_deployable_cash_mismatch:{path.name}:{seat_id}")
            cash = _float_or_none(payload.get("cash"))
            if cash is None or not math.isfinite(cash) or abs(cash - POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL) > 1e-6:
                issues.append(f"team_initial_capital_mismatch:{path.name}")
            if _dict_or_empty(payload.get("positions")):
                issues.append(f"seed_positions_not_empty:{path.name}")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            issues.append(f"account_seed_read_error:{path.name}:{type(exc).__name__}")

    unique_issues = list(dict.fromkeys(issues))
    return {
        "status": "ok" if not unique_issues else "error",
        "reason": "ok" if not unique_issues else str(unique_issues[0]),
        "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "account_snapshot_root": str(account_snapshot_root).replace("\\", "/"),
        "snapshot_count": int(len(files)),
        "total_initial_capital": float(POLICY_RAW_EQUAL_SEAT_TOTAL_CAPITAL),
        "per_seat_initial_capital": float(expected_per_seat),
        "seat_ids": list(expected_seats),
        "issues": unique_issues,
        "facts_only": True,
    }


def build_plan_inputs_for_snapshot(
    snapshot_path: Path,
    trader_types: list[str],
    *,
    research_experiment_flags: Mapping[str, object] | None = None,
) -> dict[str, JsonDict]:
    payload: JsonDict = {
        "candidate_pool": {
            "stock_selection_snapshot_paths": {
                "runtime_history": str(snapshot_path).replace("\\", "/"),
            }
        }
    }
    if isinstance(research_experiment_flags, Mapping) and research_experiment_flags:
        payload["research_experiment_flags"] = {
            str(key): value for key, value in research_experiment_flags.items()
        }
    out = {str(trader_type): dict(payload) for trader_type in trader_types}
    if isinstance(research_experiment_flags, Mapping) and research_experiment_flags:
        # RL serving reads shared research semantics from the default plan context.
        out.setdefault("default", {})["research_experiment_flags"] = {
            str(key): value for key, value in research_experiment_flags.items()
        }
    return out


def _resolve_account_snapshot_history_dir(*, account_snapshot_root: Path | None = None) -> Path:
    if isinstance(account_snapshot_root, Path):
        root = Path(account_snapshot_root)
        if root.name == "account_snapshot_history":
            return root
        if root.name == "accounting":
            return root / "account_snapshot_history"
        candidate = root / "account_snapshot_history"
        return candidate if candidate.exists() else root
    return RUNTIME_DIR / "accounting" / "account_snapshot_history"


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        if isinstance(value, (str, int, float)):
            return float(value)
        return float(default)
    except (TypeError, ValueError):
        return float(default)


def _snapshot_has_effective_account_context(snapshot: Mapping[str, object]) -> bool:
    cash = float(_to_float(snapshot.get("cash"), 0.0))
    total_value = float(_to_float(snapshot.get("current_portfolio_value"), 0.0))
    positions = _dict_value_or_empty(snapshot, "positions")
    has_position = False
    for row in positions.values():
        if isinstance(row, dict):
            qty = max(
                _to_float(row.get("shares"), 0.0),
                _to_float(row.get("shares_total"), 0.0),
            )
        else:
            qty = _to_float(row, 0.0)
        if qty > 0.0:
            has_position = True
            break
    return bool(cash > 0.0 or total_value > 0.0 or has_position)


def build_historical_account_config_for_replay_day(
    *,
    as_of_date: str,
    account_snapshot_root: Path | None = None,
    research_root: Path | None = None,
    research_lane_id: str = "R",
) -> JsonDict | None:
    snapshot_history_dir = _resolve_account_snapshot_history_dir(account_snapshot_root=account_snapshot_root)
    snapshot_path = snapshot_history_dir / f"{as_of_date}_account_snapshot.json"
    snapshot = _read_json_dict(snapshot_path)
    if str(snapshot.get("status") or "").strip().lower() != "ok":
        return None
    if not _snapshot_has_effective_account_context(snapshot):
        return None

    positions_raw = _dict_value_or_empty(snapshot, "positions")
    positions: JsonDict = {}
    for symbol, row in positions_raw.items():
        symbol_text = str(symbol or "").strip()
        if not symbol_text:
            continue
        if isinstance(row, dict):
            positions[symbol_text] = dict(row)
            continue
        qty = _to_float(row, 0.0)
        if qty <= 0.0:
            continue
        positions[symbol_text] = {"shares": float(qty), "cost_price": 0.0}

    account_config: JsonDict = {
        "as_of_date": str(as_of_date),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": f"ssot({snapshot_history_dir.as_posix()})",
        # Historical snapshots are always replay inputs. Keep the research
        # root and lane identity explicit so downstream team-fact writers
        # cannot infer "formal" from a path string and fall back to runtime_data/.
        "research_only": True,
        "research_root": str(research_root or "").replace("\\", "/"),
        "research_account_identity": {
            "source": "historical_replay_account_snapshot",
            "lane_id": str(research_lane_id),
            "epoch_id": f"historical_replay:{snapshot_history_dir.as_posix()}",
            "as_of_date": str(as_of_date),
            "research_only": True,
        },
        "account_snapshot": {
            "path": snapshot_path.as_posix(),
            "status": "ok",
            "as_of_date": str(as_of_date),
        },
        "positions_schema_version": "account_positions_v1",
        "total_value": float(_to_float(snapshot.get("current_portfolio_value"), 0.0)),
        "cash": float(_to_float(snapshot.get("cash"), 0.0)),
        "available_cash": float(_to_float(snapshot.get("cash"), 0.0)),
        "positions": dict(positions),
        "seats": build_replay_account_seats(snapshot),
        "seat_position_ordering_semantics": str(
            snapshot.get("seat_position_ordering_semantics") or SEAT_POSITION_ORDERING_SEMANTICS
        ),
        "risk_inputs": {
            "current_portfolio_value": float(_to_float(snapshot.get("current_portfolio_value"), 0.0)),
            "peak_portfolio_value": float(_to_float(snapshot.get("peak_portfolio_value"), 0.0)),
            "day_start_portfolio_value": float(_to_float(snapshot.get("day_start_portfolio_value"), 0.0)),
            "intraday_peak_portfolio_value": float(
                _to_float(snapshot.get("intraday_peak_portfolio_value"), 0.0)
            ),
        },
    }

    return account_config


def _estimate_eta_seconds(*, started_monotonic: float, completed: int, total: int) -> int | None:
    if total <= 0 or completed <= 0 or completed >= total:
        return None
    elapsed = max(0.0, float(time.monotonic() - started_monotonic))
    rate = elapsed / float(completed)
    return int(max(0.0, rate * float(total - completed)))


def _normalize_runtime_channel(raw: str | None) -> str:
    text = str(raw or DEFAULT_RUNTIME_CHANNEL).strip().lower()
    if not text:
        return DEFAULT_RUNTIME_CHANNEL
    safe = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in text)
    safe = safe.strip("_-")
    # Canonical fair25d channels with an explicit retry suffix (for example
    # ``..._20261023_r5_200kacct``) are longer than 64 characters.  Truncating
    # them makes the runtime payload identity differ from its on-disk path and
    # causes the canonical resolver to skip an otherwise valid report.
    return safe[:MAX_RUNTIME_CHANNEL_LENGTH] or DEFAULT_RUNTIME_CHANNEL


def _normalize_alignment_mode(raw: str | None) -> str:
    text = str(raw or "historical-baseline").strip().lower()
    return text if text in SUPPORTED_ALIGNMENT_MODES else "historical-baseline"


def _channel_suffix(runtime_channel: str) -> str:
    channel = _normalize_runtime_channel(runtime_channel)
    return "" if channel == DEFAULT_RUNTIME_CHANNEL else f"__{channel}"


def _resolve_runtime_paths(runtime_channel: str | None) -> dict[str, Path]:
    channel = _normalize_runtime_channel(runtime_channel)
    suffix = _channel_suffix(channel)
    if not suffix:
        return {
            "runtime_status": RUNTIME_STATUS_PATH,
            "lock": LOCK_PATH,
            "last": OUT_LAST,
            "history_dir": OUT_HIST_DIR,
        }
    return {
        "runtime_status": RUNTIME_STATUS_PATH.with_name(
            f"{RUNTIME_STATUS_PATH.stem}{suffix}{RUNTIME_STATUS_PATH.suffix}"
        ),
        "lock": LOCK_PATH.with_name(f"{LOCK_PATH.stem}{suffix}{LOCK_PATH.suffix}"),
        "last": OUT_LAST.with_name(f"{OUT_LAST.stem}{suffix}{OUT_LAST.suffix}"),
        "history_dir": OUT_HIST_DIR.with_name(f"{OUT_HIST_DIR.name}{suffix}"),
    }


def _write_research_offline_eval_snapshot(
    *,
    report: Mapping[str, object],
    history_dir: Path,
    window_end: str,
    request_fingerprint: str,
    run_id: str,
) -> str:
    """Persist a research-only scorecard without writing official eval history."""
    path = _research_offline_eval_snapshot_path(
        history_dir=history_dir,
        window_end=window_end,
        request_fingerprint=request_fingerprint,
        run_id=run_id,
    )
    _safe_write_json(path, report)
    return str(path).replace("\\", "/")


def _research_offline_eval_snapshot_path(
    *,
    history_dir: Path,
    window_end: str,
    request_fingerprint: str,
    run_id: str,
) -> Path:
    return history_dir / "offline_eval_reports" / (
        f"{window_end}_{request_fingerprint}_{run_id}_trading_plan_offline_eval.json"
    )


def _write_runtime_state(payload: Mapping[str, object]) -> None:
    public_payload = dict(payload)
    raw_path = str(public_payload.pop("_runtime_status_path", "") or "").strip()
    _safe_write_json(Path(raw_path) if raw_path else RUNTIME_STATUS_PATH, public_payload)


def _load_resume_items(
    *,
    request_fingerprint: str,
    history_dir: Path | None = None,
    require_complete_effective_25d_evidence: bool = False,
    trader_types: list[str] | None = None,
    expected_cost_snapshot: Mapping[str, object] | None = None,
) -> dict[str, JsonDict]:
    source_dir = history_dir or OUT_HIST_DIR
    if not source_dir.exists():
        return {}
    matched_files = sorted(source_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in matched_files:
        payload = _read_json_dict(path)
        if str(payload.get("request_fingerprint") or "") != str(request_fingerprint):
            continue
        results = _dict_or_empty(payload.get("results"))
        replay = _dict_or_empty(results.get("offline_eval_replay"))
        if not isinstance(replay, dict):
            continue
        items = replay.get("items")
        if not isinstance(items, list):
            continue
        out: dict[str, JsonDict] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            window_end = str(item.get("window_end") or "").strip()
            if not window_end:
                continue
            status = str(item.get("status") or "").lower().strip()
            if status == "error":
                continue
            if expected_cost_snapshot is not None:
                artifacts = _dict_value_or_empty(item, "artifacts")
                _, scorecard, _ = resolve_offline_eval_artifact_path(artifacts, view="active")
                if not replay_cost_model_snapshot_matches_execution(expected_cost_snapshot, scorecard.get("config")):
                    continue
            if require_complete_effective_25d_evidence:
                evidence = _load_effective_25d_evidence_from_replay_item(
                    replay_item=item,
                    trader_types=list(trader_types or []),
                )
                if str(evidence.get("status") or "").strip().lower() != "ok":
                    continue
            out[window_end] = dict(item)
        if out:
            return out
    return {}


def _load_resume_execution_days(
    *,
    request_fingerprint: str,
    history_dir: Path,
    expected_execution_days: Sequence[str],
    expected_account_root: Path,
) -> JsonRows:
    """Restore a complete execution timeline from the same replay identity."""
    expected_days = [str(item) for item in expected_execution_days]
    expected_root = expected_account_root.resolve()

    def _resolve_reported_path(raw_path: str) -> Path:
        candidate = Path(raw_path)
        if candidate.is_absolute():
            return candidate.resolve()
        repo_root = Path(__file__).resolve().parents[2]
        return (repo_root / candidate).resolve()
    if not history_dir.exists() or not expected_days:
        return []
    matched_files = sorted(
        history_dir.glob("*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in matched_files:
        payload = _read_json_dict(path)
        if str(payload.get("request_fingerprint") or "") != str(request_fingerprint):
            continue
        rolling_account = _dict_or_empty(
            _dict_or_empty(_dict_or_empty(payload.get("results")).get("backfill")).get(
                "rolling_research_account"
            )
        )
        raw_execution_days = rolling_account.get("execution_days")
        if not isinstance(raw_execution_days, list):
            continue
        execution_days = [dict(item) for item in raw_execution_days if isinstance(item, dict)]
        observed_days = [str(item.get("execution_date") or "").strip() for item in execution_days]
        raw_account_root = str(rolling_account.get("account_snapshot_root") or "").strip()
        if (
            str(rolling_account.get("status") or "").strip().lower() != "ok"
            or _int_or_zero(rolling_account.get("execution_day_count")) != len(expected_days)
            or len(execution_days) != len(expected_days)
            or observed_days != expected_days
            or not raw_account_root
            or _resolve_reported_path(raw_account_root) != expected_root
        ):
            continue
        history_root = expected_root / "account_snapshot_history"
        if not all((history_root / f"{day}_account_snapshot.json").is_file() for day in expected_days):
            continue
        return execution_days
    return []




def _read_replay_sector_calibration_archive(*, version: str, day: str) -> JsonDict:
    from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir
    from zservices.sector.sector_feature_provider import resolve_sector_heat_thresholds

    if re.fullmatch(r"sector_env_calibration_[0-9_]+", version) is None:
        raise ValueError(f"policy_raw_sector_calibration_version_invalid:{day}")
    zone = ZoneInfo("Asia/Shanghai")
    history_root = Path(resolve_history_dir())
    path = RUNTIME_DIR / "sector_env_training_runs" / version / "manifest.json"
    source = path.read_bytes()
    archive = json.loads(source)
    if not isinstance(archive, dict) or archive.get("job_id") != version or archive.get("status") != "completed":
        raise ValueError(f"policy_raw_sector_calibration_archive_invalid:{day}")
    task_id = _dict_value_or_empty(archive, "metadata").get("data_update_task_id")
    if not isinstance(task_id, str) or re.fullmatch(r"[A-Za-z0-9_-]+", task_id) is None:
        raise ValueError(f"policy_raw_sector_calibration_receipt_missing:{day}")
    receipt = _read_json_dict(history_root / f"{task_id}.json")
    result = _dict_value_or_empty(_dict_value_or_empty(receipt, "metadata"), "market_env_training")
    calibration = _dict_value_or_empty(archive, "calibration")
    if (receipt.get("status") != "completed" or result.get("success") is not True
            or result.get("model_version_id") != version or result.get("calibration") != calibration
            or result.get("artifact_path") != path.as_posix()
            or not {"heat_strength_high", "heat_strength_low"} <= set(calibration)):
        raise ValueError(f"policy_raw_sector_calibration_receipt_mismatch:{day}")
    published = datetime.fromisoformat(str(receipt.get("completed_at") or ""))
    if published.tzinfo is None:
        published = published.replace(tzinfo=zone)
    high, low = resolve_sector_heat_thresholds(calibration)
    if not math.isfinite(high) or not math.isfinite(low):
        raise ValueError(f"policy_raw_sector_calibration_thresholds_invalid:{day}")
    return {
        "ready": True, "status": "ready", "artifact_path": path.as_posix(), "calibration": calibration,
        "created_at_utc": archive.get("created_at_utc"),
        "identity": {"model_version_id": version, "manifest_sha256": hashlib.sha256(source).hexdigest(),
                     "fit_end": archive.get("data_end_date"), "published_at": published.isoformat(),
                     "heat_strength_high": high, "heat_strength_low": low},
    }


def build_replay_sector_calibration_timeline(*, plan_dates: Sequence[str]) -> dict[str, JsonDict]:
    """Resolve the latest archive with a completed, ordered publication before each plan date."""
    payload = json.loads((RUNTIME_DIR / "sector_env_training_history.json").read_bytes())
    if not isinstance(payload, list) or not plan_dates:
        raise ValueError("policy_raw_sector_calibration_history_unavailable")
    zone = ZoneInfo("Asia/Shanghai")
    catalog: list[tuple[datetime, str]] = []
    for entry in payload:
        if not isinstance(entry, dict):
            raise ValueError("policy_raw_sector_calibration_history_invalid")
        created = datetime.fromisoformat(str(entry.get("created_at_utc") or ""))
        version = entry.get("model_version_id")
        if created.tzinfo is None or not isinstance(version, str) or not version:
            raise ValueError("policy_raw_sector_calibration_history_invalid")
        catalog.append((created, version))
    catalog.sort(reverse=True)
    timeline: dict[str, JsonDict] = {}
    archives: dict[str, tuple[datetime, JsonDict]] = {}

    def read_archive(*, created: datetime, version: str, day: str) -> tuple[datetime, JsonDict]:
        if version not in archives:
            archive = _read_replay_sector_calibration_archive(version=version, day=day)
            archive_created = datetime.fromisoformat(str(archive.get("created_at_utc") or ""))
            observed = _dict_value_or_empty(archive, "identity")
            completed = datetime.fromisoformat(str(observed["published_at"]))
            if archive_created != created or completed < created:
                raise ValueError(f"policy_raw_sector_calibration_publication_invalid:{day}")
            archives[version] = completed, observed
        return archives[version]

    for day in plan_dates:
        cutoff = date.fromisoformat(day)
        for index, (created, version) in enumerate(catalog):
            if created.astimezone(zone).date() >= cutoff:
                continue
            completed, observed = read_archive(created=created, version=version, day=day)
            # The pointer is written between archive creation and task completion.
            # If that interval crosses the cutoff, the older archive is not a safe fallback.
            if completed.astimezone(zone).date() >= cutoff:
                raise ValueError(f"policy_raw_sector_calibration_publication_crosses_cutoff:{day}")
            if index + 1 < len(catalog):
                prev_created, prev_version = catalog[index + 1]
                prev_completed, _ = read_archive(created=prev_created, version=prev_version, day=day)
                if prev_completed >= created:
                    raise ValueError(f"policy_raw_sector_calibration_publications_overlap:{day}")
            if date.fromisoformat(str(observed["fit_end"])) > cutoff:
                raise ValueError(f"policy_raw_sector_calibration_fit_after_plan:{day}")
            timeline[day] = observed
            break
        if day not in timeline:
            raise ValueError(f"policy_raw_sector_calibration_no_archive_before_plan:{day}")
    return timeline


def resolve_replay_sector_calibration_inputs(
    *, identity: Mapping[str, object], plan_dates: Sequence[str],
) -> tuple[set[str], dict[str, JsonDict]]:
    """Read each selected archive once before plan generation or reuse."""
    seats: set[str] = set()
    timeline: JsonDict = {}
    for trader, value in identity.items():
        if not isinstance(value, Mapping) or value.get("binding_version") != "legacy_runtime_plan_date_v1":
            continue
        by_date = _dict_value_or_empty(value, "by_plan_date")
        if set(value) != {"binding_version", "by_plan_date"} or set(by_date) != set(plan_dates):
            raise ValueError("policy_raw_sector_calibration_plan_axis_mismatch")
        if timeline and timeline != by_date:
            raise ValueError("policy_raw_sector_calibration_plan_sources_mismatch")
        seats.add(trader)
        timeline = by_date
    if not seats:
        return seats, {}

    snapshots: dict[str, JsonDict] = {}
    archives: dict[str, JsonDict] = {}
    zone = ZoneInfo("Asia/Shanghai")
    for day in plan_dates:
        row = _dict_value_or_empty(timeline, day)
        version = row.get("model_version_id")
        if not isinstance(version, str) or re.fullmatch(r"sector_env_calibration_[0-9_]+", version) is None:
            raise ValueError(f"policy_raw_sector_calibration_version_invalid:{day}")
        if version not in archives:
            archives[version] = _read_replay_sector_calibration_archive(version=version, day=day)
        snapshot = archives[version]
        observed = _dict_value_or_empty(snapshot, "identity")
        if (row != observed or datetime.fromisoformat(str(row["published_at"])).astimezone(zone).date() >= date.fromisoformat(day)
                or date.fromisoformat(str(row["fit_end"])) > date.fromisoformat(day)):
            raise ValueError(f"policy_raw_sector_calibration_archive_mismatch:{day}")
        snapshots[day] = {**snapshot, "model_version_id": version}
    return seats, snapshots


def _verify_replay_plan_sector_source(
    *, plan_path: Path, snapshot: Mapping[str, object], require_manifest_digest: bool,
) -> None:
    diagnostics = _dict_value_or_empty(_read_json_dict(plan_path), "diagnostics")
    serving = _dict_value_or_empty(_dict_value_or_empty(diagnostics, "trader"), "rl_serving_summary")
    actual = _dict_value_or_empty(serving, "sector_calibration_binding")
    expected = _dict_value_or_empty(snapshot, "identity")
    common = ("model_version_id", "heat_strength_high", "heat_strength_low")
    adapter = _dict_value_or_empty(diagnostics, "policy_raw_order_adapter")
    if (any(actual.get(key) != expected[key] for key in common)
            or (require_manifest_digest and adapter.get("sector_calibration_manifest_sha256") != expected["manifest_sha256"])):
        raise ValueError(f"policy_raw_replay_plan_sector_source_mismatch:{plan_path.parent.name}:{plan_path.name}")


def _rebuild_all_plans_with_current_incumbents(
    *,
    plan_root: Path,
    snapshot_root: Path,
    account_snapshot_root: Path | None,
    trading_days: list[str],
    trader_types: list[str],
    use_resume: bool,
    started_monotonic: float,
    runtime_state: MutableMapping[str, object],
    research_experiment_flags: Mapping[str, object] | None = None,
    trading_policy_override: Mapping[str, object] | None = None,
    trading_policy_override_source: str | None = None,
    trader_rl_serving_registry_path: str | None = None,
    offline_eval_report_override: Mapping[str, object] | None = None,
    offline_eval_horizon_override: int | None = None,
    rolling_research_seed_account_root: Path | None = None,
    evaluation_seat_allocation_mode: str = "production",
    evaluation_target_source: str = "formal_current",
    resume_execution_days: Sequence[Mapping[str, object]] | None = None,
    replay_generation_base_config: TradingPlanGenerationConfig | None = None,
    frozen_execution_market_snapshots: Mapping[str, Mapping[str, object]] | None = None,
    replay_market_env_evidence_by_date: Mapping[str, Mapping[str, object]] | None = None,
    replay_sector_calibration_seats: set[str] | None = None,
    replay_sector_calibration_by_date: Mapping[str, JsonDict] | None = None,
) -> JsonDict:
    from zservices.sector.sector_feature_provider import freeze_sector_env_calibration_snapshot

    sector_seats = replay_sector_calibration_seats or set()
    sector_dates = replay_sector_calibration_by_date or {}
    if sector_seats and (not sector_seats <= set(trader_types) or set(sector_dates) != set(trading_days)
                         or not _is_policy_raw_evaluation_target_source(evaluation_target_source)):
        raise ValueError("policy_raw_sector_calibration_rebuild_scope_invalid")
    if sector_seats and use_resume:
        for plan_date in trading_days:
            for trader in sorted(sector_seats):
                plan_path = plan_path_for(plan_root=plan_root, as_of=date.fromisoformat(plan_date), trader_type=trader)
                if plan_path.exists():
                    _verify_replay_plan_sector_source(
                        plan_path=plan_path, snapshot=sector_dates[plan_date], require_manifest_digest=True,
                    )
    research_lane_id = (
        "R" if _is_policy_raw_evaluation_target_source(evaluation_target_source) else "F"
    )
    files_written = 0
    days_with_missing_snapshot = 0
    days_with_missing_account_snapshot = 0
    errors = 0
    skipped_complete_days = 0
    generated_days = 0
    missing_files_by_trader: dict[str, int] = {str(trader): 0 for trader in trader_types}
    error_type_counts: dict[str, int] = {}
    error_samples: JsonRows = []
    rolling_account: JsonDict = {}
    rolling_execution_days_by_date: dict[str, JsonDict] = {
        str(item.get("execution_date") or "").strip(): dict(item)
        for item in (resume_execution_days or [])
        if str(item.get("execution_date") or "").strip()
    }
    for plan_day, execution_day in zip(trading_days[:-1], trading_days[1:], strict=True):
        resumed_day = rolling_execution_days_by_date.get(execution_day)
        if resumed_day is None:
            continue
        identity = _dict_or_empty(resumed_day.get("execution_input_identity"))
        plan_set_digest = read_named_seat_replay_plan_set_digest(
            plan_day_root=plan_root / plan_day, trader_types=trader_types,
        )
        if identity.get("plan_set_digest") != plan_set_digest:
            raise ValueError(f"rolling_research_resume_plan_set_mismatch:{execution_day}")
    policy_raw_adapter_days: JsonRows = []
    replay_plan_generation_config = _build_replay_plan_generation_config(
        offline_eval_horizon_override=offline_eval_horizon_override,
        generated_plan_root=plan_root,
        trader_rl_serving_registry_path=trader_rl_serving_registry_path,
        trading_policy_override=trading_policy_override,
        evaluation_seat_allocation_mode=evaluation_seat_allocation_mode,
        evaluation_target_source=evaluation_target_source,
        base_config=replay_generation_base_config,
    )
    offline_eval_seed = _seed_replay_offline_eval_report(
        plan_root=plan_root,
        payload=dict(offline_eval_report_override) if isinstance(offline_eval_report_override, dict) else None,
    )

    total_days = int(len(trading_days))
    rolling_account_root: Path | None = None
    if rolling_research_seed_account_root is not None:
        if not trading_days:
            raise ValueError("rolling_research_account_requires_trading_days")
        rolling_account_root = plan_root / "research_accounting"
        rolling_account = prepare_rolling_research_account(
            seed_account_root=rolling_research_seed_account_root,
            output_root=rolling_account_root,
            first_day=str(trading_days[0]),
            lane_id=research_lane_id,
        )

    def advance_account(prior_day: str, execution_day: str) -> tuple[JsonDict, JsonDict]:
        if rolling_account_root is None:
            raise ValueError("rolling_research_account_root_missing")
        market_snapshot = None
        if frozen_execution_market_snapshots is not None:
            market_snapshot = frozen_execution_market_snapshots.get(execution_day)
            if not isinstance(market_snapshot, Mapping):
                raise ValueError(f"frozen_execution_market_snapshot_missing:{execution_day}")
        return append_prior_plan_fills_and_build_next_account_config(
            account_root=rolling_account_root, prior_plan_day_root=plan_root / prior_day,
            prior_snapshot_date=prior_day, execution_date=execution_day,
            trader_types=trader_types, lane_id=research_lane_id, execution_market_snapshot=market_snapshot,
        )

    def write_day_progress(completed: int, day: str, **extra: object) -> None:
        runtime_state["phase"] = "rebuild_all_with_current_incumbents"
        runtime_state["progress"] = {
            "completed_days": int(completed),
            "total_days": total_days,
            "current_day": str(day),
            "generated_days": int(generated_days),
            "skipped_complete_days": int(skipped_complete_days),
            **extra,
            "eta_seconds": _estimate_eta_seconds(started_monotonic=started_monotonic, completed=completed, total=total_days),
        }
        _write_runtime_state(runtime_state)

    for index, trading_day in enumerate(trading_days, start=1):
        day = date.fromisoformat(str(trading_day))
        day_dir = plan_root / day.isoformat()
        day_market_env_evidence = (
            dict(replay_market_env_evidence_by_date.get(str(trading_day)) or {})
            if isinstance(replay_market_env_evidence_by_date, Mapping)
            else {}
        )
        day_replay_plan_generation_config = replace(
            replay_plan_generation_config,
            market_env_evidence_override=(
                day_market_env_evidence
                if day_market_env_evidence
                else replay_plan_generation_config.market_env_evidence_override
            ),
        )

        if use_resume and _plan_exists_for_all_traders(
            plan_root=plan_root,
            as_of=trading_day,
            trader_types=trader_types,
            evaluation_target_source=evaluation_target_source,
        ):
            if rolling_account_root is not None and index > 1:
                execution_day = day.isoformat()
                if execution_day not in rolling_execution_days_by_date:
                    prior_day = str(trading_days[index - 2])
                    _, execution_summary = advance_account(prior_day, day.isoformat())
                    rolling_execution_days_by_date[execution_day] = dict(execution_summary)
                else:
                    try:
                        build_account_config_from_rolling_snapshot(
                            account_root=rolling_account_root,
                            as_of_date=execution_day,
                            lane_id=research_lane_id,
                        )
                    except ValueError:
                        prior_day = str(trading_days[index - 2])
                        _, execution_summary = advance_account(prior_day, execution_day)
                        rolling_execution_days_by_date[execution_day] = dict(execution_summary)
            skipped_complete_days += 1
            write_day_progress(index, str(trading_day))
            continue

        snapshot_path = snapshot_path_for(snapshot_root=snapshot_root, as_of=day)
        if not snapshot_path.exists():
            days_with_missing_snapshot += 1
            for trader_type in trader_types:
                missing_files_by_trader[str(trader_type)] = int(missing_files_by_trader.get(str(trader_type), 0) or 0) + 1
            write_day_progress(index, str(trading_day), days_with_missing_snapshot=int(days_with_missing_snapshot))
            continue

        try:
            account_config: JsonDict | None
            if rolling_account_root is not None:
                if index == 1:
                    account_config = build_account_config_from_rolling_snapshot(
                        account_root=rolling_account_root,
                        as_of_date=day.isoformat(),
                        lane_id=research_lane_id,
                    )
                else:
                    prior_day = str(trading_days[index - 2])
                    account_config, execution_summary = advance_account(prior_day, day.isoformat())
                    rolling_execution_days_by_date[day.isoformat()] = dict(execution_summary)
            else:
                account_config = build_historical_account_config_for_replay_day(
                    as_of_date=day.isoformat(),
                    account_snapshot_root=account_snapshot_root,
                    # Team facts are account-owned.  Binding the output root
                    # to the lane account prevents sibling lane ``last`` snapshots
                    # from overwriting one another under the replay root.
                    research_root=plan_root.parent.parent / "accounts" / str(research_lane_id),
                    research_lane_id=research_lane_id,
                )
            if not isinstance(account_config, dict):
                days_with_missing_account_snapshot += 1
                for trader_type in trader_types:
                    missing_files_by_trader[str(trader_type)] = int(missing_files_by_trader.get(str(trader_type), 0) or 0) + 1
                write_day_progress(
                    index, str(trading_day), days_with_missing_snapshot=int(days_with_missing_snapshot),
                    days_with_missing_account_snapshot=int(days_with_missing_account_snapshot), errors=int(errors),
                )
                continue
            # Create the isolated day directory only after all required local
            # inputs are present.  Missing snapshots/accounts must not leave an
            # empty directory that looks like a generated research day.
            day_dir.mkdir(parents=True, exist_ok=True)
            day_calibration = sector_dates.get(str(trading_day))
            with (freeze_sector_env_calibration_snapshot(bound_snapshot=day_calibration)
                  if day_calibration is not None else nullcontext()):
                generate_trading_plan_for_date(
                    as_of_date=day.isoformat(),
                    trader_types=list(trader_types),
                    account_config=account_config,
                    output_dir=str(day_dir).replace("\\", "/"),
                    plan_inputs=build_plan_inputs_for_snapshot(
                        snapshot_path,
                        trader_types,
                        research_experiment_flags={
                            **(
                                dict(research_experiment_flags)
                                if isinstance(research_experiment_flags, Mapping)
                                else {}
                            ),
                            "evaluation_target_source": str(evaluation_target_source),
                        },
                    ),
                    config=day_replay_plan_generation_config,
                    prefer_governed_output=False,
                    policy_config_override=(
                        dict(trading_policy_override) if isinstance(trading_policy_override, dict) else None
                    ),
                    policy_config_override_source=(
                        str(trading_policy_override_source or "")
                        if trading_policy_override is not None
                        else None
                    ),
                )
            if day_calibration is not None:
                for trader in sorted(sector_seats):
                    _verify_replay_plan_sector_source(
                        plan_path=plan_path_for(plan_root=plan_root, as_of=day, trader_type=trader),
                        snapshot=day_calibration, require_manifest_digest=False,
                    )
            if _is_policy_raw_evaluation_target_source(evaluation_target_source):
                for trader_type in trader_types:
                    if str(trader_type) == "default":
                        continue
                    policy_raw_adapter_days.append(
                        _replace_generated_plan_orders_with_policy_raw(
                            plan_path=plan_path_for(
                                plan_root=plan_root,
                                as_of=day,
                                trader_type=str(trader_type),
                            ),
                            trader_type=str(trader_type),
                            as_of_date=day.isoformat(),
                            account_config=account_config,
                            generation_config=day_replay_plan_generation_config,
                            evaluation_target_source=evaluation_target_source,
                            sector_calibration_manifest_sha256=(
                                str(_dict_value_or_empty(day_calibration, "identity")["manifest_sha256"])
                                if day_calibration is not None and trader_type in sector_seats else ""
                            ),
                        )
                    )
            generated_days += 1
            for trader_type in trader_types:
                written_path = plan_path_for(plan_root=plan_root, as_of=day, trader_type=trader_type)
                if written_path.exists():
                    files_written += 1
                else:
                    missing_files_by_trader[str(trader_type)] = int(missing_files_by_trader.get(str(trader_type), 0) or 0) + 1
        except RECOVERABLE_PRODUCTION_ALIGNED_REPLAY_EXCEPTIONS as exc:
            errors += 1
            error_type = type(exc).__name__
            error_type_counts[error_type] = int(error_type_counts.get(error_type, 0) or 0) + 1
            if len(error_samples) < 20:
                error_samples.append(
                    {
                        "day": str(trading_day),
                        "error_type": str(error_type),
                        "error_message": str(exc),
                    }
                )
            for trader_type in trader_types:
                missing_files_by_trader[str(trader_type)] = int(missing_files_by_trader.get(str(trader_type), 0) or 0) + 1

        write_day_progress(
            index, str(trading_day), days_with_missing_snapshot=int(days_with_missing_snapshot),
            days_with_missing_account_snapshot=int(days_with_missing_account_snapshot), errors=int(errors),
            error_samples=list(error_samples[-3:]), error_type_counts=dict(error_type_counts),
        )

    return {
        "status": "ok",
        "replay_mode": "rebuild_all_with_current_incumbents",
        "considered_days": total_days,
        "days_with_missing_snapshot": int(days_with_missing_snapshot),
        "days_with_missing_account_snapshot": int(days_with_missing_account_snapshot),
        "missing_files_total": int(sum(int(value or 0) for value in missing_files_by_trader.values())),
        "missing_files_by_trader": dict(missing_files_by_trader),
        "files_written": int(files_written),
        "errors": int(errors),
        "generated_days": int(generated_days),
        "skipped_complete_days": int(skipped_complete_days),
        "error_samples": list(error_samples),
        "error_type_counts": dict(error_type_counts),
        "offline_eval_horizon_override": offline_eval_horizon_override,
        "evaluation_seat_allocation_mode": str(evaluation_seat_allocation_mode),
        "evaluation_target_source": str(evaluation_target_source),
        "policy_raw_order_adapter_days": list(policy_raw_adapter_days),
        "offline_eval_seed": dict(offline_eval_seed),
        "rolling_research_account": {
            **dict(rolling_account),
            "execution_days": [
                dict(rolling_execution_days_by_date[execution_day])
                for execution_day in trading_days[1:]
                if execution_day in rolling_execution_days_by_date
            ],
            "execution_day_count": int(
                sum(1 for execution_day in trading_days[1:] if execution_day in rolling_execution_days_by_date)
            ),
        }
        if rolling_account_root is not None
        else {"status": "not_requested", "facts_only": True},
        "facts_only": True,
    }


def _write_report_artifacts(*, report: MutableMapping[str, object], request: ProductionAlignedReplayRequest) -> None:
    if not request.write_reports:
        return
    runtime_paths = _resolve_runtime_paths(request.runtime_channel)
    out_last = runtime_paths["last"]
    out_hist_dir = runtime_paths["history_dir"]
    out_hist_dir.mkdir(parents=True, exist_ok=True)
    hist_path = out_hist_dir / f"{request.end_date}_{str(report.get('request_fingerprint') or 'na')}_{str(report.get('run_id') or 'run')}.json"
    artifacts = _dict_or_empty(report.get("artifacts"))
    artifacts["last"] = str(out_last).replace("\\", "/")
    artifacts["history"] = str(hist_path).replace("\\", "/")
    identity_payload = dict(report)
    # Provenance is derived metadata and is excluded by the reader when
    # validating the content identity. Exclude an older copy before hashing
    # so the second write cannot invalidate the report identity.
    identity_payload.pop("report_provenance", None)
    identity_artifacts = dict(artifacts)
    identity_artifacts.pop("report_content_identity", None)
    identity_payload["artifacts"] = identity_artifacts
    artifacts["report_content_identity"] = {
        "identity_scope": "production_aligned_replay_report_content_sha256_v1",
        "report_revision": PRODUCTION_ALIGNED_REPLAY_REPORT_REVISION,
        "content_digest": _canonical_payload_digest(identity_payload),
        "facts_only": True,
    }
    report["artifacts"] = artifacts
    report["report_provenance"] = build_report_provenance(report)
    _safe_write_json(out_last, report)
    _safe_write_json(hist_path, report)


@dataclass(frozen=True)
class ProductionAlignedReplayRequest:
    start_date: str
    end_date: str
    trader_types: list[str] | None = None
    horizons: list[int] | None = None
    replay_mode: str = "historical_artifacts_only"
    window_sampling: str = "latest_only"
    plan_root: str = "reports/trader_plans"
    snapshot_root: str = "runtime_data/stock_selection_history"
    generated_plan_root_base: str = str(GENERATED_PLAN_ROOT).replace("\\", "/")
    account_snapshot_root: str | None = None
    write_reports: bool = True
    retention_days: int = 365
    refresh_derived: bool = False
    dry_run: bool = False
    prepare_only: bool = False
    use_resume: bool = True
    request_source: str = "cli"
    runtime_channel: str = DEFAULT_RUNTIME_CHANNEL
    alignment_mode: str = "historical-baseline"
    research_experiment_flags: JsonDict | None = None
    selection_identity: JsonDict | None = None
    trading_policy_override_path: str | None = None
    offline_eval_report_override_path: str | None = None
    offline_eval_horizon_override: int | None = None
    evaluation_seat_allocation_mode: str = "production"
    evaluation_target_source: str = "formal_current"
    current_incumbents_snapshot_override_path: str | None = None
    trader_rl_serving_registry_override_path: str | None = None
    trajectory_output_dir: str | None = None
    evaluation_cost_model_snapshot: JsonDict | None = None
    trace_id: str = ""
    parent_trace_id: str = ""


def run_production_aligned_replay(request: ProductionAlignedReplayRequest) -> JsonDict:
    with ExitStack() as input_scope:
        if (_is_policy_raw_evaluation_target_source(str(request.evaluation_target_source).strip().lower())
            and str(request.replay_mode).strip().lower() == "rebuild_all_with_current_incumbents"
            and str(request.alignment_mode).strip().lower() == "formal-current"):
            from zservices.sector.sector_feature_provider import freeze_sector_env_calibration_snapshot
            from zservices.training import rl_serving_runtime_observation as serving_inputs

            snapshot = serving_inputs.get_bound_serving_risk_snapshot()
            if snapshot is None:
                _, snapshot = serving_inputs.capture_initial_risk_config_snapshot()
            policy_snapshot = serving_inputs.get_bound_serving_policy_snapshot()
            if policy_snapshot is None:
                _, policy_snapshot = serving_inputs.capture_initial_policy_config_snapshot()
            input_scope.enter_context(serving_inputs.use_bound_serving_risk_snapshot(snapshot))
            input_scope.enter_context(serving_inputs.use_bound_serving_policy_snapshot(policy_snapshot))
            input_scope.enter_context(freeze_sector_env_calibration_snapshot())
        return _run_production_aligned_replay_impl(request, input_scope=input_scope)


def _run_production_aligned_replay_impl(
    request: ProductionAlignedReplayRequest, *, input_scope: ExitStack,
) -> JsonDict:
    started_monotonic = time.monotonic()
    trader_types = _normalize_trader_types(request.trader_types)
    horizons = _normalize_horizons(request.horizons)
    replay_mode = str(request.replay_mode or "historical_artifacts_only").strip().lower()
    window_sampling = str(request.window_sampling or "latest_only").strip().lower()
    runtime_channel = _normalize_runtime_channel(request.runtime_channel)
    alignment_mode = _normalize_alignment_mode(request.alignment_mode)
    evaluation_seat_allocation_mode = _normalize_evaluation_seat_allocation_mode(
        request.evaluation_seat_allocation_mode
    )
    evaluation_target_source = _normalize_evaluation_target_source(request.evaluation_target_source)
    research_experiment_flags = _dict_or_empty(request.research_experiment_flags)
    runtime_paths = _resolve_runtime_paths(runtime_channel)
    runtime_status_path = runtime_paths["runtime_status"]
    lock_path = runtime_paths["lock"]
    out_last_path = runtime_paths["last"]
    out_hist_dir = runtime_paths["history_dir"]
    base_plan_root = Path(str(request.plan_root))
    snapshot_root = Path(str(request.snapshot_root))
    trajectory_output_dir = str(request.trajectory_output_dir or "").strip()
    artifacts_payload: JsonDict = {
        "runtime_status": str(runtime_status_path).replace("\\", "/"),
        "lock_path": str(lock_path).replace("\\", "/"),
        "last": str(out_last_path).replace("\\", "/"),
        "history_dir": str(out_hist_dir).replace("\\", "/"),
    }
    try:
        if trajectory_output_dir and runtime_channel == DEFAULT_RUNTIME_CHANNEL:
            raise ValueError("official_runtime_channel_cannot_write_research_trajectory")
        if research_experiment_flags and runtime_channel == DEFAULT_RUNTIME_CHANNEL:
            raise ValueError("official_runtime_channel_cannot_use_research_experiment_flags")
        unknown_research_flags = sorted(
            set(research_experiment_flags) - set(_REGISTERED_RESEARCH_EXPERIMENT_FLAGS)
        )
        if unknown_research_flags:
            raise ValueError(
                "research_experiment_flags_not_supported:"
                + ",".join(str(key) for key in unknown_research_flags)
            )
        if research_experiment_flags and not _is_policy_raw_evaluation_target_source(
            evaluation_target_source
        ):
            raise ValueError("selector_candidate_order_control_requires_policy_raw_target_source")
        trading_policy_override, trading_policy_override_diag = _load_research_override(
            override_path=request.trading_policy_override_path,
            runtime_channel=runtime_channel,
            override_name="trading_policy",
            summary_fields=("policy_version", "schema_version"),
        )
        plan_trading_policy_config = (
            dict(trading_policy_override) if isinstance(trading_policy_override, Mapping) else None
        )
        plan_trading_policy_config_source = (
            str(trading_policy_override_diag.get("path") or "")
            if plan_trading_policy_config is not None
            else None
        )
        formal_trading_policy_config_snapshot: JsonDict | None = None
        if (
            replay_mode == "rebuild_all_with_current_incumbents"
            and alignment_mode == "formal-current"
            and evaluation_target_source == "formal_current"
            and not bool(request.dry_run)
        ):
            if plan_trading_policy_config is not None:
                formal_trading_policy_config_snapshot = _build_policy_config_snapshot(
                    plan_trading_policy_config,
                    source=plan_trading_policy_config_source or "request_override",
                )
            else:
                from zservices.training.rl_serving_runtime_observation import (
                    capture_initial_policy_config_snapshot,
                )

                plan_trading_policy_config, formal_trading_policy_config_snapshot = (
                    capture_initial_policy_config_snapshot()
                )
                plan_trading_policy_config = dict(plan_trading_policy_config)
                plan_trading_policy_config_source = str(
                    formal_trading_policy_config_snapshot.get("source") or ""
                )
        offline_eval_report_override, offline_eval_report_override_diag = _load_research_override(
            override_path=request.offline_eval_report_override_path,
            runtime_channel=runtime_channel,
            override_name="offline_eval_report",
            summary_fields=("run_id", "window_end"),
        )
        current_incumbents_snapshot_override, current_incumbents_snapshot_override_diag = (
            _load_current_incumbents_snapshot_override(
                override_path=request.current_incumbents_snapshot_override_path,
                runtime_channel=runtime_channel,
            )
        )
        trader_rl_serving_registry_path, trader_rl_serving_registry_diag = (
            _resolve_trader_rl_serving_registry_path(
                override_path=request.trader_rl_serving_registry_override_path,
                runtime_channel=runtime_channel,
            )
        )
        if runtime_channel == DEFAULT_RUNTIME_CHANNEL and request.offline_eval_horizon_override is not None:
            raise ValueError("official_runtime_channel_cannot_use_offline_eval_horizon_override")
        if evaluation_seat_allocation_mode != "production" and runtime_channel == DEFAULT_RUNTIME_CHANNEL:
            raise ValueError("official_runtime_channel_cannot_use_research_equal_seat_allocation")
        if evaluation_seat_allocation_mode != "production" and alignment_mode != "formal-current":
            raise ValueError("research_equal_seat_requires_formal_current_alignment")
        if evaluation_seat_allocation_mode == "equal_seat" and any(
            item.strip().lower() == "default" for item in trader_types
        ):
            raise ValueError("default_team_target_requires_production_allocation")
        if evaluation_target_source != "formal_current" and runtime_channel == DEFAULT_RUNTIME_CHANNEL:
            raise ValueError("official_runtime_channel_cannot_use_policy_raw_target_source")
        if _is_policy_raw_evaluation_target_source(evaluation_target_source) and (
            alignment_mode != "formal-current" or evaluation_seat_allocation_mode != "equal_seat"
        ):
            raise ValueError("policy_raw_target_source_requires_research_equal_seat_formal_current")
    except ValueError as exc:
        return {
            "run_id": f"production_aligned_replay_{uuid.uuid4().hex[:12]}",
            "trace_id": str(request.trace_id or "").strip() or "",
            "parent_trace_id": str(request.parent_trace_id or "").strip(),
            "runtime_channel": runtime_channel,
            "alignment_mode": alignment_mode,
            "offline_eval_horizon_override": request.offline_eval_horizon_override,
            "evaluation_seat_allocation_mode": evaluation_seat_allocation_mode,
            "evaluation_target_source": evaluation_target_source,
            "generated_at": _utc_now_iso(),
            "status": "error",
            "reason": "invalid_research_override_request",
            "error": str(exc),
            "facts_only": True,
            "request": {
                **asdict(request),
                "trader_types": list(trader_types),
                "horizons": list(horizons),
                "plan_root": str(base_plan_root).replace("\\", "/"),
                "snapshot_root": str(snapshot_root).replace("\\", "/"),
                "alignment_mode": alignment_mode,
                "offline_eval_horizon_override": request.offline_eval_horizon_override,
            },
            "artifacts": artifacts_payload,
            "results": {
                name: {
                    "status": "error",
                    "runtime_channel": runtime_channel,
                    "path": str(path or ""),
                    "reason": str(exc),
                    "facts_only": True,
                }
                for name, path in (
                    ("trading_policy_override", request.trading_policy_override_path),
                    ("offline_eval_report_override", request.offline_eval_report_override_path),
                )
            },
        }
    trading_policy_override_digest = str(trading_policy_override_diag.get("content_digest") or "")
    offline_eval_report_override_digest = str(
        offline_eval_report_override_diag.get("content_digest") or ""
    )
    current_incumbents_snapshot_override_digest = str(
        current_incumbents_snapshot_override_diag.get("content_digest") or ""
    )
    trader_rl_serving_registry_override_digest = str(
        trader_rl_serving_registry_diag.get("content_digest") or ""
    )
    current_incumbents_snapshot: JsonDict | None = None
    serving_registry_path = Path(trader_rl_serving_registry_path)
    serving_registry_identity = _file_content_identity(serving_registry_path)
    frozen_serving_entries = _dict_value_or_empty(_read_json_dict(serving_registry_path), "incumbents")
    run_id = f"production_aligned_replay_{uuid.uuid4().hex[:12]}"
    trace_id = str(request.trace_id or "").strip() or run_id

    request_payload: JsonDict = {
        **asdict(request),
        "trader_types": list(trader_types),
        "horizons": list(horizons),
        "plan_root": str(base_plan_root).replace("\\", "/"),
        "snapshot_root": str(snapshot_root).replace("\\", "/"),
        "alignment_mode": alignment_mode,
        "offline_eval_horizon_override": request.offline_eval_horizon_override,
        "evaluation_seat_allocation_mode": evaluation_seat_allocation_mode,
        "evaluation_target_source": evaluation_target_source,
        "account_event_ordering_semantics": ACCOUNT_EVENT_ORDERING_SEMANTICS,
        "seat_position_ordering_semantics": SEAT_POSITION_ORDERING_SEMANTICS,
    }
    results_payload: JsonDict = {}
    out: JsonDict = {
        "run_id": run_id,
        "trace_id": trace_id,
        "parent_trace_id": str(request.parent_trace_id or "").strip(),
        "runtime_channel": runtime_channel,
        "alignment_mode": alignment_mode,
        "offline_eval_horizon_override": request.offline_eval_horizon_override,
        "evaluation_seat_allocation_mode": evaluation_seat_allocation_mode,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "facts_only": True,
        "request": request_payload,
        "artifacts": artifacts_payload,
        "results": results_payload,
    }
    results_payload["trading_policy_override"] = dict(trading_policy_override_diag)
    results_payload["offline_eval_report_override"] = dict(offline_eval_report_override_diag)
    results_payload["current_incumbents_snapshot_override"] = dict(
        current_incumbents_snapshot_override_diag
    )
    results_payload["trader_rl_serving_registry_override"] = dict(
        trader_rl_serving_registry_diag
    )
    request_payload["trading_policy_override_digest"] = trading_policy_override_digest
    request_payload["offline_eval_report_override_digest"] = offline_eval_report_override_digest
    request_payload[
        "current_incumbents_snapshot_override_digest"
    ] = current_incumbents_snapshot_override_digest
    request_payload[
        "trader_rl_serving_registry_override_digest"
    ] = trader_rl_serving_registry_override_digest

    if replay_mode not in SUPPORTED_REPLAY_MODES:
        raise ValueError(f"unsupported_replay_mode:{replay_mode}")
    if window_sampling not in SUPPORTED_WINDOW_SAMPLING:
        raise ValueError(f"unsupported_window_sampling:{window_sampling}")
    # `historical_artifacts_only` is the default historical-baseline read path.
    # Only explicit `formal-current` requests must be blocked here, because
    # current-formal alignment requires a rebuild/current-mainline replay mode.
    if alignment_mode == "formal-current" and replay_mode == "historical_artifacts_only":
        out["status"] = "error"
        out["reason"] = "formal_current_requires_current_aligned_replay_mode"
        results_payload["alignment_guard"] = {
            "status": "blocked",
            "alignment_mode": alignment_mode,
            "replay_mode": replay_mode,
            "allowed_replay_modes": [
                "rebuild_missing_artifacts",
                "rebuild_all_with_current_incumbents",
            ],
            "facts_only": True,
        }
        _write_report_artifacts(report=out, request=request)
        return out
    protected_root = (
        _match_protected_generated_plan_root(request.generated_plan_root_base)
        if replay_mode == "rebuild_all_with_current_incumbents"
        else None
    )
    if protected_root is not None:
        out["status"] = "error"
        out["reason"] = protected_root["reason"]
        guard_payload = {
            "status": "blocked",
            "generated_plan_root_base": str(request.generated_plan_root_base).replace("\\", "/"),
            "formal_root_kind": protected_root["root_kind"],
            "formal_root": protected_root["formal_root"],
            "facts_only": True,
        }
        if protected_root["root_kind"] == "formal_trading_plan_root":
            guard_payload["formal_plan_root"] = protected_root["formal_root"]
        elif protected_root["root_kind"] == "formal_accounting_root":
            guard_payload["formal_accounting_root"] = protected_root["formal_root"]
        results_payload["generated_plan_root_guard"] = guard_payload
        _write_report_artifacts(report=out, request=request)
        return out

    rolling_research_seed_account_root: Path | None = None
    if replay_mode == "rebuild_all_with_current_incumbents" and alignment_mode == "formal-current":
        account_snapshot_root_raw = str(request.account_snapshot_root or "").strip()
        if not account_snapshot_root_raw:
            out["status"] = "error"
            out["reason"] = "account_snapshot_root_required_for_rebuild_all_with_current_incumbents"
            results_payload["account_snapshot_root_guard"] = {
                "status": "blocked",
                "replay_mode": replay_mode,
                "alignment_mode": alignment_mode,
                "required_account_snapshot_root": "explicit_research_account_snapshot_root",
                "facts_only": True,
            }
            _write_report_artifacts(report=out, request=request)
            return out
        if _is_policy_raw_evaluation_target_source(evaluation_target_source):
            formal_accounting_guard = _match_formal_accounting_snapshot_root(
                account_snapshot_root_raw
            )
            if formal_accounting_guard is not None:
                out["status"] = "error"
                out["reason"] = "policy_raw_equal_seat_account_root_points_to_formal_accounting_root"
                results_payload["account_snapshot_root_guard"] = {
                    "status": "blocked",
                    **formal_accounting_guard,
                    "facts_only": True,
                }
                _write_report_artifacts(report=out, request=request)
                return out
        account_snapshot_guard = inspect_static_research_seed_account_root(
            account_root=Path(account_snapshot_root_raw)
        )
        results_payload["account_snapshot_temporal_integrity_guard"] = account_snapshot_guard
        if str(account_snapshot_guard.get("status") or "").strip().lower() == "blocked":
            out["status"] = "error"
            out["reason"] = str(
                account_snapshot_guard.get("reason")
                or "account_snapshot_root_seed_invalid"
            )
            results_payload["account_snapshot_root_guard"] = {
                **account_snapshot_guard,
                "replay_mode": replay_mode,
                "alignment_mode": alignment_mode,
                "facts_only": True,
            }
            _write_report_artifacts(report=out, request=request)
            return out
        if str(account_snapshot_guard.get("status") or "").strip().lower() == "requires_rolling_reconstruction":
            rolling_research_seed_account_root = Path(account_snapshot_root_raw)
        current_incumbents_snapshot = (
            dict(current_incumbents_snapshot_override)
            if isinstance(current_incumbents_snapshot_override, dict)
            else _build_current_incumbents_snapshot(trader_types=trader_types)
        )

    requested_trading_days = _load_trading_days(
        start_date=str(request.start_date),
        end_date=str(request.end_date),
    )
    trading_days, evaluation_trading_days = _resolve_fair25d_replay_window(
        requested_days=requested_trading_days,
        alignment_mode=alignment_mode,
        window_sampling=window_sampling,
        horizons=horizons,
    )
    fair25d_replay_axis = len(trading_days) == 26 and len(evaluation_trading_days) == 25
    if fair25d_replay_axis:
        request_payload["start_date"] = str(trading_days[0])
        request_payload["evaluation_trading_days"] = list(evaluation_trading_days)
        request_payload["replay_trading_days"] = list(trading_days)
        request_payload["replay_preroll_date"] = str(trading_days[0])
        request_payload["evaluation_window_start"] = str(evaluation_trading_days[0])
        request_payload["evaluation_window_end"] = str(evaluation_trading_days[-1])
    results_payload["trading_days"] = {
        "count": int(len(trading_days)),
        "first": trading_days[0],
        "last": trading_days[-1],
        **(
            {
                "evaluation_count": int(len(evaluation_trading_days)),
                "evaluation_first": evaluation_trading_days[0],
                "evaluation_last": evaluation_trading_days[-1],
                "replay_preroll_date": str(trading_days[0]),
            }
            if fair25d_replay_axis
            else {}
        ),
        "sample": list(trading_days[:10]),
        "facts_only": True,
    }

    frozen_input_digests = _build_frozen_replay_input_digests(
        snapshot_root=snapshot_root,
        trading_days=list(trading_days),
        account_snapshot_root=(
            Path(str(request.account_snapshot_root))
            if str(request.account_snapshot_root or "").strip()
            else None
        ),
    )
    selector_snapshot_digest = _dict_or_empty(frozen_input_digests.get("selector_snapshot"))
    account_seed_digest = _dict_or_empty(frozen_input_digests.get("account_seed"))
    request_payload["selector_snapshot_content_digest"] = str(
        selector_snapshot_digest.get("content_digest") or ""
    )
    request_payload["account_seed_content_digest"] = str(account_seed_digest.get("content_digest") or "")
    results_payload["frozen_replay_input_digests"] = dict(frozen_input_digests)
    replay_generation_base_config: TradingPlanGenerationConfig | None = None
    frozen_cost_snapshot: JsonDict | None = None
    frozen_execution_cost_model: ResolvedCostModel | None = None
    frozen_execution_market_snapshots: dict[str, JsonDict] = {}
    replay_market_env_evidence_by_date: dict[str, JsonDict] = {}
    replay_sector_calibration_seats: set[str] = set()
    replay_sector_calibration_by_date: dict[str, JsonDict] = {}
    # The selector identity is only validated for formal-current rebuilds, but
    # fairness qualification is assembled for every replay mode below. Keep an
    # explicit facts-only sentinel so historical/off-lane replays cannot reach
    # that shared path with an unbound local.
    selector_snapshot_identity: JsonDict = {
        "status": "not_required",
        "reason": "current_selector_identity_not_required_for_replay_mode",
        "facts_only": True,
    }
    shared_execution_condition_identity = _unavailable_shared_execution_condition_identity(
        trading_days=trading_days,
        reason="shared_execution_condition_identity_not_required_for_replay_mode",
    )
    if replay_mode == "rebuild_all_with_current_incumbents" and alignment_mode == "formal-current":
        if bool(request.dry_run):
            # A dry-run only inspects coverage and request identity.  Freezing
            # every transition market snapshot here would load each symbol
            # through the data manager (and may fall back to a provider), even
            # though no plan or evaluation can consume those snapshots.
            # Keep the identity explicit and incomplete so this diagnostic
            # cannot be mistaken for execution-condition evidence.
            shared_execution_condition_identity = _unavailable_shared_execution_condition_identity(
                trading_days=trading_days,
                reason="dry_run_market_freeze_skipped",
            )
            frozen_execution_market_snapshots = {}
        else:
            replay_generation_base_config = _load_replay_generation_base_config()
            if request.evaluation_cost_model_snapshot is not None:
                frozen_cost_snapshot = resolve_replay_cost_model_snapshot(request.evaluation_cost_model_snapshot)
                frozen_execution_cost_model = ResolvedCostModel(
                    commission=cast(float, frozen_cost_snapshot["commission"]),
                    slippage=cast(float, frozen_cost_snapshot["slippage"]),
                    model_id=cast(str, frozen_cost_snapshot["model_id"]),
                    source="frozen_replay_request",
                )
                replay_generation_base_config = replace(
                    replay_generation_base_config,
                    commission=frozen_execution_cost_model.commission,
                    slippage=frozen_execution_cost_model.slippage,
                    cost_model_id=frozen_execution_cost_model.model_id,
                )
            (
                shared_execution_condition_identity,
                frozen_execution_market_snapshots,
            ) = _freeze_shared_execution_conditions(
                snapshot_root=snapshot_root,
                trading_days=trading_days,
                base_config=replay_generation_base_config,
                bind_serving_risk=_is_policy_raw_evaluation_target_source(evaluation_target_source),
                evaluation_policy_config_snapshot=formal_trading_policy_config_snapshot,
            )
    request_payload["shared_execution_condition_identity"] = dict(
        shared_execution_condition_identity
    )
    results_payload["shared_execution_condition_identity"] = dict(
        shared_execution_condition_identity
    )
    if _is_policy_raw_evaluation_target_source(evaluation_target_source):
        account_seed_contract = _validate_policy_raw_equal_seat_account_seed(
            account_snapshot_root=Path(str(request.account_snapshot_root))
        )
        results_payload["policy_raw_equal_seat_account_contract"] = dict(
            account_seed_contract
        )
        request_payload["account_seed_contract_version"] = str(
            account_seed_contract.get("contract_version") or ""
        )
        if str(account_seed_contract.get("status") or "") != "ok":
            out["status"] = "error"
            out["reason"] = "policy_raw_equal_seat_account_seed_invalid"
            _write_report_artifacts(report=out, request=request)
            return out

    if _uses_frozen_replay_selector_inputs(request_payload):
        from zservices.training.rl_training_runtime_training_setup_helpers import (
            build_replay_sector_calibration_identity,
            freeze_replay_bound_market_env_inputs,
        )

        selection_identity = _dict_value_or_empty(request_payload, "selection_identity")
        try:
            from zservices.sector.sector_feature_provider import freeze_sector_env_calibration_snapshot

            requested_sector = _dict_value_or_empty(selection_identity, "sector_calibration")
            replay_sector_calibration_seats, replay_sector_calibration_by_date = resolve_replay_sector_calibration_inputs(
                identity=requested_sector, plan_dates=trading_days,
            )
            first_calibration = replay_sector_calibration_by_date.get(trading_days[0]) if trading_days else None
            with (freeze_sector_env_calibration_snapshot(bound_snapshot=first_calibration)
                  if first_calibration is not None else nullcontext()):
                sector_identity = build_replay_sector_calibration_identity(
                    registry_path=str(serving_registry_path), trader_types=trader_types,
                )
            if replay_sector_calibration_seats:
                legacy_seats = {
                    seat for seat, value in sector_identity.items()
                    if isinstance(value, Mapping) and value.get("binding_version") == "legacy_runtime_snapshot"
                }
                if replay_sector_calibration_seats != legacy_seats:
                    raise ValueError("policy_raw_sector_calibration_seats_mismatch")
                for seat in legacy_seats:
                    sector_identity[seat] = requested_sector[seat]
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            out["status"] = "error"
            out["reason"] = "policy_raw_sector_calibration_identity_unavailable"
            out["error"] = str(exc)
            _write_report_artifacts(report=out, request=request)
            return out
        if "sector_calibration" in selection_identity and selection_identity["sector_calibration"] != sector_identity:
            out["status"] = "error"
            out["reason"] = "policy_raw_sector_calibration_identity_mismatch"
            _write_report_artifacts(report=out, request=request)
            return out
        request_payload["selection_identity"] = {**selection_identity, "sector_calibration": sector_identity}

        try:
            bound_identities = input_scope.enter_context(freeze_replay_bound_market_env_inputs(
                registry_paths=[str(serving_registry_path)], trader_types=trader_types, plan_dates=trading_days,
                allow_research_bound_facts=True,
            ))
            bound_market_env_identity = bound_identities[str(serving_registry_path)]
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            out["status"] = "error"
            out["reason"] = "policy_raw_bound_market_env_identity_unavailable"
            out["error"] = str(exc)
            _write_report_artifacts(report=out, request=request)
            return out
        if "bound_market_env" in selection_identity and selection_identity["bound_market_env"] != bound_market_env_identity:
            out["status"] = "error"
            out["reason"] = "policy_raw_bound_market_env_identity_mismatch"
            _write_report_artifacts(report=out, request=request)
            return out
        request_payload["selection_identity"] = {
            **_dict_value_or_empty(request_payload, "selection_identity"), "bound_market_env": bound_market_env_identity,
        }
        try:
            replay_market_env_evidence_by_date = _build_replay_bound_market_env_evidence_by_date(
                bound_market_env_identity=bound_market_env_identity,
                trading_days=trading_days,
                registry_path=str(serving_registry_path),
            )
        except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
            out["status"] = "error"
            out["reason"] = "policy_raw_bound_market_env_evidence_unavailable"
            out["error"] = str(exc)
            _write_report_artifacts(report=out, request=request)
            return out

    request_fingerprint = build_request_fingerprint(
        request_payload={
            **dict(request_payload),
            "trading_policy_override_digest": trading_policy_override_digest,
            "current_incumbents_snapshot_override_digest": current_incumbents_snapshot_override_digest,
            "trader_rl_serving_registry_override_digest": trader_rl_serving_registry_override_digest,
            "selector_snapshot_content_digest": request_payload["selector_snapshot_content_digest"],
            "account_seed_content_digest": request_payload["account_seed_content_digest"],
            "account_seed_contract_version": str(
                request_payload.get("account_seed_contract_version") or ""
            ),
            "account_event_ordering_semantics": ACCOUNT_EVENT_ORDERING_SEMANTICS,
            "seat_position_ordering_semantics": SEAT_POSITION_ORDERING_SEMANTICS,
        },
        current_incumbents_snapshot=current_incumbents_snapshot,
    )
    out["request_fingerprint"] = str(request_fingerprint)

    effective_plan_root = (
        Path(str(request.generated_plan_root_base)) / str(request_fingerprint)
        if replay_mode == "rebuild_all_with_current_incumbents"
        else base_plan_root
    )
    results_payload["effective_plan_root"] = str(effective_plan_root).replace("\\", "/")

    lock = try_acquire_process_lock(path=str(lock_path))
    if lock is None:
        busy_payload = _read_json_dict(runtime_status_path)
        return {
                **out,
                "status": "busy",
                "reason": "process_lock_busy",
                "results": {
                    **dict(results_payload),
                    "busy_runtime_state": busy_payload,
                },
            }

    runtime_state: JsonDict = {
        "_runtime_status_path": str(runtime_status_path),
        "run_id": str(out["run_id"]),
        "trace_id": str(trace_id),
        "parent_trace_id": str(request.parent_trace_id or "").strip(),
        "runtime_channel": str(runtime_channel),
        "alignment_mode": str(alignment_mode),
        "request_fingerprint": str(request_fingerprint),
        "status": "running",
        "phase": "initializing",
        "started_at": out["generated_at"],
        "request": dict(request_payload),
        "effective_plan_root": str(effective_plan_root).replace("\\", "/"),
        "progress": {},
        "facts_only": True,
    }
    _write_runtime_state(runtime_state)
    completed_normally = False

    def _incumbents_invalid() -> bool:
        if current_incumbents_snapshot is None:
            return False
        results_payload["current_incumbents_snapshot"] = current_incumbents_snapshot
        incumbent_issues = _validate_current_incumbents(current_incumbents_snapshot)
        current_registry_identity = _file_content_identity(serving_registry_path)
        if (serving_registry_identity.get("status") != "ok"
            or current_registry_identity.get("status") != "ok"
            or current_registry_identity.get("content_digest") != serving_registry_identity.get("content_digest")):
            incumbent_issues.append("rl_serving_registry_content_changed_or_unavailable")
        for trader, raw_row in _dict_value_or_empty(
            _dict_value_or_empty(current_incumbents_snapshot, "rl_incumbents"), "by_trader",
        ).items():
            row = _dict_or_empty(raw_row)
            model_identity = _dict_value_or_empty(row, "model_content_identity")
            if not model_identity.get("path"):
                continue  # Missing identity is reported by the contract validator.
            entry = _dict_value_or_empty(frozen_serving_entries, str(trader))
            artifact = str(entry.get("artifact_id") or "")
            base_text = str(os.getenv("MODEL_BASE_DIR") or entry.get("model_artifact_store_base_dir") or "").strip()
            if base_text:
                base = Path(base_text)
            else:
                from config.path_manager import get_path_manager

                base = get_path_manager().get_model_dir()
            compressed = str(os.getenv("MODEL_COMPRESS") or "true").lower() in {"true", "1", "yes"}
            for field, expected in (
                ("model_content_identity", base / "models" / f"{artifact}{'.zip' if compressed else '.pkl'}"),
                ("metadata_content_identity", base / "metadata" / f"{artifact}.json"),
            ):
                recorded = str(_dict_value_or_empty(row, field).get("path") or "")
                if not recorded or Path(recorded).resolve() != expected.resolve():
                    incumbent_issues.append(f"rl_serving_identity_path_mismatch:{trader}:{field}")
            if (artifact != str(row.get("artifact_id") or "")
                or Path(str(entry.get("manifest_path") or "")).resolve() != Path(str(row.get("manifest_path") or "")).resolve()):
                incumbent_issues.append(f"rl_serving_registry_identity_mismatch:{trader}")
            signature = _dict_value_or_empty(entry, "signature")
            if signature:
                expected_signature = hashlib.sha256(json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]
                if expected_signature != str(row.get("signature_digest") or ""):
                    incumbent_issues.append(f"rl_serving_signature_mismatch:{trader}")
            if entry.get("run_id") and str(entry["run_id"]) != str(row.get("run_id") or ""):
                incumbent_issues.append(f"rl_serving_run_id_mismatch:{trader}")
        results_payload["current_incumbents_validation"] = {
            "status": "ok" if not incumbent_issues else "error",
            "issues": incumbent_issues,
            "facts_only": True,
        }
        if incumbent_issues:
            out["status"] = "error"
            out["reason"] = "current_incumbents_invalid"
            fairness = _dict_value_or_empty(results_payload, REPLAY_WINDOW_COVERAGE_FACTS_KEY)
            if fairness:
                results_payload[REPLAY_WINDOW_COVERAGE_FACTS_KEY] = {
                    **fairness, "status": "incumbent_identity_mismatch",
                    "can_be_used_for_replace_decision": False,
                    "reason": "current_incumbents_invalid",
                }
        return bool(incumbent_issues)

    try:
        if (
            replay_mode == "rebuild_all_with_current_incumbents"
            and not bool(request.dry_run)
            and not bool(request.use_resume)
            and effective_plan_root.exists()
            and (not effective_plan_root.is_dir() or any(effective_plan_root.iterdir()))
        ):
            out["status"] = "error"
            out["reason"] = "existing_fingerprinted_plan_root_requires_resume_or_new_base"
            results_payload["effective_plan_root_guard"] = {
                "status": "blocked",
                "effective_plan_root": str(effective_plan_root).replace("\\", "/"),
                "request_fingerprint": str(request_fingerprint),
                "use_resume": False,
                "required_action": "use_resume_or_new_generated_plan_root_base",
                "facts_only": True,
            }
            _write_report_artifacts(report=out, request=request)
            return out

        if _incumbents_invalid():
            _write_report_artifacts(report=out, request=request)
            return out

        if (
            replay_mode == "rebuild_all_with_current_incumbents"
            and alignment_mode == "formal-current"
        ):
            selector_snapshot_identity = _validate_current_selector_snapshot_root(
                snapshot_root=snapshot_root,
                trading_days=trading_days,
                trader_types=trader_types,
                current_incumbents_snapshot=current_incumbents_snapshot,
                snapshot_is_explicit_override=(
                    current_incumbents_snapshot_override is not None
                    or snapshot_root.resolve()
                    != Path("runtime_data/stock_selection_history").resolve()
                ),
            )
            results_payload["current_selector_snapshot_identity"] = selector_snapshot_identity
            if str(selector_snapshot_identity.get("status") or "") == "mismatch":
                out["status"] = "error"
                out["reason"] = (
                    "formal_current_selector_snapshot_predates_explicit_activation"
                    if str(selector_snapshot_identity.get("reason") or "")
                    == "current_selector_snapshot_predates_explicit_activation"
                    else "formal_current_selector_snapshot_identity_mismatch"
                )
                _write_report_artifacts(report=out, request=request)
                return out

        plan_generation_snapshot_root = snapshot_root
        if not bool(request.dry_run) and _uses_frozen_replay_selector_inputs(request_payload):
            plan_generation_snapshot_root = _freeze_replay_selector_snapshots(
                snapshot_root=snapshot_root,
                generated_plan_root=effective_plan_root,
                trading_days=list(trading_days),
                expected_content_digest=str(selector_snapshot_digest.get("content_digest") or ""),
            )

        coverage_before = _inspect_plan_coverage(
            plan_root=effective_plan_root,
            trading_days=trading_days,
            trader_types=trader_types,
            evaluation_target_source=evaluation_target_source,
        )
        results_payload["plan_coverage_before"] = coverage_before

        runtime_state["phase"] = "preparing_plan_artifacts"
        runtime_state["progress"] = {
            "total_days": int(len(trading_days)),
            "window_sampling": str(window_sampling),
            "replay_mode": str(replay_mode),
        }
        _write_runtime_state(runtime_state)

        backfill_summary: JsonDict
        if replay_mode == "rebuild_missing_artifacts" and not bool(request.dry_run):
            backfill_result = backfill_missing_trader_plans(
                plan_root=str(effective_plan_root).replace("\\", "/"),
                snapshot_root=str(snapshot_root).replace("\\", "/"),
                account_snapshot_root=None,
                start_date=None,
                end_date=str(request.end_date),
                horizon_trading_days=int(len(trading_days)),
                trader_types=list(trader_types),
                dry_run=False,
                plan_generation_config=_build_replay_plan_generation_config(
                    generated_plan_root=effective_plan_root,
                    offline_eval_horizon_override=request.offline_eval_horizon_override,
                    trader_rl_serving_registry_path=trader_rl_serving_registry_path,
                    trading_policy_override=plan_trading_policy_config,
                    evaluation_seat_allocation_mode=evaluation_seat_allocation_mode,
                    evaluation_target_source=evaluation_target_source,
                    base_config=replay_generation_base_config,
                ),
            )
            backfill_summary = _summarize_backfill_result(
                result=backfill_result,
                replay_mode=replay_mode,
                dry_run=bool(request.dry_run),
            )
        elif replay_mode == "rebuild_all_with_current_incumbents":
            if bool(request.dry_run):
                backfill_summary = {
                    "status": "skipped",
                    "replay_mode": replay_mode,
                    "dry_run": True,
                    "would_use_effective_plan_root": str(effective_plan_root).replace("\\", "/"),
                    "expected_days": int(len(trading_days)),
                    "facts_only": True,
                }
            else:
                resume_execution_days: JsonRows = []
                if (
                    bool(request.use_resume)
                    and rolling_research_seed_account_root is not None
                    and len(trading_days) > 1
                ):
                    resume_execution_days = _load_resume_execution_days(
                        request_fingerprint=request_fingerprint,
                        history_dir=out_hist_dir,
                        expected_execution_days=trading_days[1:],
                        expected_account_root=effective_plan_root / "research_accounting",
                    )
                backfill_summary = _rebuild_all_plans_with_current_incumbents(
                    plan_root=effective_plan_root,
                    snapshot_root=plan_generation_snapshot_root,
                    account_snapshot_root=(
                        Path(str(request.account_snapshot_root))
                        if str(request.account_snapshot_root or "").strip()
                        else None
                    ),
                    trading_days=trading_days,
                    trader_types=trader_types,
                    use_resume=bool(request.use_resume),
                    started_monotonic=started_monotonic,
                    runtime_state=runtime_state,
                    research_experiment_flags=(
                        dict(request.research_experiment_flags)
                        if isinstance(request.research_experiment_flags, dict)
                        else None
                    ),
                    trading_policy_override=(
                        dict(plan_trading_policy_config)
                        if isinstance(plan_trading_policy_config, dict)
                        else None
                    ),
                    trading_policy_override_source=(
                        plan_trading_policy_config_source
                    ),
                    trader_rl_serving_registry_path=trader_rl_serving_registry_path,
                    offline_eval_report_override=(
                        dict(offline_eval_report_override)
                        if isinstance(offline_eval_report_override, dict)
                        else None
                    ),
                    offline_eval_horizon_override=request.offline_eval_horizon_override,
                    rolling_research_seed_account_root=rolling_research_seed_account_root,
                    evaluation_seat_allocation_mode=evaluation_seat_allocation_mode,
                    evaluation_target_source=evaluation_target_source,
                    resume_execution_days=resume_execution_days,
                    replay_generation_base_config=replay_generation_base_config,
                    # Every formal-current rebuild must generate plans from the
                    # same frozen transition facts that identity validation
                    # checks.  Restricting this to policy-RAW lets formal-current
                    # rebuilds read the market source a second time and creates
                    # self-inconsistent daily digests.
                    frozen_execution_market_snapshots=(frozen_execution_market_snapshots
                        if alignment_mode == "formal-current"
                        else None),
                    replay_market_env_evidence_by_date=replay_market_env_evidence_by_date,
                    replay_sector_calibration_seats=replay_sector_calibration_seats,
                    replay_sector_calibration_by_date=replay_sector_calibration_by_date,
                )
        else:
            backfill_summary = _summarize_backfill_result(
                result=None,
                replay_mode=replay_mode,
                dry_run=bool(request.dry_run),
            )
        results_payload["backfill"] = backfill_summary
        if _incumbents_invalid():
            _write_report_artifacts(report=out, request=request)
            return out
        if replay_mode == "rebuild_all_with_current_incumbents" and alignment_mode == "formal-current":
            lane_id = (
                "R"
                if _is_policy_raw_evaluation_target_source(evaluation_target_source)
                else "F"
            )
            results_payload.update(_build_single_lane_comparability_result(
                lane_id=lane_id,
                shared_execution_condition_identity=shared_execution_condition_identity,
                frozen_market_snapshots_by_execution_date=frozen_execution_market_snapshots,
                backfill_summary=backfill_summary,
                plan_root=effective_plan_root,
                trading_days=trading_days,
                trader_types=trader_types,
            ))
        if (
            replay_mode == "rebuild_all_with_current_incumbents"
            and _int_or_zero(backfill_summary.get("errors")) > 0
        ):
            out["status"] = "error"
            out["reason"] = "rebuild_all_plan_generation_errors"
            results_payload["rebuild_all_error_guard"] = {
                "status": "blocked",
                "reason": "rebuild_all_plan_generation_errors",
                "error_count": _int_or_zero(backfill_summary.get("errors")),
                "facts_only": True,
            }
            _write_report_artifacts(report=out, request=request)
            return out
        if (
            replay_mode == "rebuild_all_with_current_incumbents"
            and _int_or_zero(backfill_summary.get("days_with_missing_snapshot")) > 0
        ):
            # A missing selector snapshot means no plan was generated. Report
            # that root cause before checking identities against absent plans.
            out["status"] = "error"
            out["reason"] = "rebuild_all_selector_snapshots_missing"
            results_payload["rebuild_all_snapshot_guard"] = {
                "status": "blocked",
                "reason": "rebuild_all_selector_snapshots_missing",
                "missing_snapshot_day_count": _int_or_zero(
                    backfill_summary.get("days_with_missing_snapshot")
                ),
                "facts_only": True,
            }
            _write_report_artifacts(report=out, request=request)
            return out

        coverage_after = _inspect_plan_coverage(
            plan_root=effective_plan_root,
            trading_days=trading_days,
            trader_types=trader_types,
            evaluation_target_source=evaluation_target_source,
        )
        results_payload["plan_coverage_after"] = coverage_after
        replay_window_coverage_facts = _build_replay_window_coverage_facts(
            alignment_mode=alignment_mode,
            window_sampling=window_sampling,
            horizons=horizons,
            coverage_after=coverage_after,
        )
        replay_window_coverage_facts = _apply_selector_temporal_qualification(
            qualification=replay_window_coverage_facts,
            selector_identity=selector_snapshot_identity,
        )
        incumbent_plan_alignment = _build_current_incumbents_plan_alignment(
            plan_root=effective_plan_root,
            trading_days=trading_days,
            trader_types=trader_types,
            current_incumbents_snapshot=current_incumbents_snapshot,
        )
        results_payload["current_incumbents_plan_alignment"] = incumbent_plan_alignment
        results_payload[REPLAY_WINDOW_COVERAGE_FACTS_KEY] = _apply_incumbent_identity_qualification(
            qualification=replay_window_coverage_facts,
            identity_alignment=incumbent_plan_alignment,
        )

        complete_days = [
            day_str
            for day_str in trading_days
            if _plan_exists_for_all_traders(
                plan_root=effective_plan_root,
                as_of=day_str,
                trader_types=trader_types,
                evaluation_target_source=evaluation_target_source,
            )
        ]
        results_payload["effective_plan_days"] = {
            "count": int(len(complete_days)),
            "sample": list(complete_days[:10]),
            "last": complete_days[-1] if complete_days else None,
            "facts_only": True,
        }

        if not complete_days:
            if bool(request.dry_run) and replay_mode == "rebuild_all_with_current_incumbents":
                out["status"] = "dry_run"
                out["reason"] = "dry_run_only_no_generated_plans_yet"
                out["duration_seconds"] = round(float(time.monotonic() - started_monotonic), 3)
                _write_report_artifacts(report=out, request=request)
                return out
            out["status"] = "error"
            out["reason"] = "no_complete_plan_days_in_range"
            _write_report_artifacts(report=out, request=request)
            return out

        if (
            replay_mode == "rebuild_all_with_current_incumbents"
            and not bool(request.dry_run)
            and not bool(request.prepare_only)
            and len(complete_days) != len(trading_days)
        ):
            out["status"] = "error"
            out["reason"] = "incomplete_replay_window"
            results_payload["completion_guard"] = {
                "status": "blocked",
                "expected_days": len(trading_days),
                "complete_days": len(complete_days),
                "missing_days": [day for day in trading_days if day not in complete_days],
                "facts_only": True,
            }
            _write_report_artifacts(report=out, request=request)
            return out

        if replay_mode == "historical_artifacts_only" and _int_or_zero(coverage_after.get("missing_days_union_count")) > 0:
            out["status"] = "error"
            out["reason"] = "historical_artifacts_missing_plan_days"
            results_payload["selected_window_ends"] = []
            _write_report_artifacts(report=out, request=request)
            return out

        selected_window_ends = [complete_days[-1]] if window_sampling == "latest_only" else _pick_weekly_window_ends(complete_days)
        results_payload["selected_window_ends"] = list(selected_window_ends)

        if bool(request.dry_run):
            out["status"] = "dry_run"
        elif bool(request.prepare_only):
            out["status"] = "prepare_only"
            out["reason"] = "prepare_only_stop_after_plan_artifacts"
            results_payload["prepare_only"] = {
                "status": "ok",
                "selected_window_ends": list(selected_window_ends),
                "effective_plan_root": str(effective_plan_root).replace("\\", "/"),
                "facts_only": True,
            }
        else:
            replay_items: JsonRows = []
            resumed_items = (
                _load_resume_items(
                    request_fingerprint=request_fingerprint,
                    history_dir=out_hist_dir,
                    require_complete_effective_25d_evidence=(
                        _is_policy_raw_evaluation_target_source(evaluation_target_source)
                        and 25 in horizons
                    ),
                    trader_types=list(trader_types),
                    expected_cost_snapshot=frozen_cost_snapshot,
                )
                if bool(request.use_resume)
                else {}
            )
            resume_hits = 0
            total_windows = int(len(selected_window_ends))

            def write_window_progress(completed: int, window_end: str) -> None:
                runtime_state["phase"] = "offline_eval_replay"
                runtime_state["progress"] = {
                    "completed_windows": int(completed),
                    "total_windows": total_windows,
                    "current_window_end": str(window_end),
                    "resume_hits": int(resume_hits),
                    "eta_seconds": _estimate_eta_seconds(started_monotonic=started_monotonic, completed=completed, total=total_windows),
                }
                _write_runtime_state(runtime_state)

            for index, window_end in enumerate(selected_window_ends, start=1):
                write_window_progress(index - 1, str(window_end))
                resumed = resumed_items.get(str(window_end))
                if isinstance(resumed, dict):
                    resume_hits += 1
                    resumed_item: JsonDict = {
                        "window_end": str(window_end),
                        "status": str(resumed.get("status") or "ok"),
                        "summary": resumed.get("summary"),
                        "artifacts": _dict_or_empty(resumed.get("artifacts")),
                        "resumed": True,
                    }
                    resumed_item["effective_25d_evidence"] = _load_effective_25d_evidence_from_replay_item(
                        replay_item=resumed_item,
                        trader_types=trader_types,
                    )
                    replay_items.append(resumed_item)
                    write_window_progress(index, str(window_end))
                    continue

                try:
                    report = generate_trading_plan_offline_evaluation_report(
                        plan_root=str(effective_plan_root).replace("\\", "/"),
                        window_end=str(window_end),
                        trader_types=list(trader_types),
                        horizons=list(horizons),
                        retention_days=int(request.retention_days),
                        write=bool(request.write_reports),
                        # Global historical-production offline_eval artifacts are
                        # retired. Every replay owns its fingerprinted scorecard
                        # below its isolated runtime root instead.
                        write_last=False,
                        write_history=False,
                        cleanup_history=False,
                        evidence_mode="production_aligned_replay",
                        alignment_mode=str(alignment_mode),
                        evaluation_target_source=str(evaluation_target_source),
                        trajectory_output_dir=trajectory_output_dir or None,
                        frozen_execution_cost_model=frozen_execution_cost_model,
                        frozen_execution_market_snapshots=(frozen_execution_market_snapshots
                            if replay_mode == "rebuild_all_with_current_incumbents"
                            and alignment_mode == "formal-current"
                            else None),
                    )
                    report_artifacts = _dict_or_empty(report.get("artifacts"))
                    research_snapshot_path: Path | None = None
                    if (
                        request.write_reports
                        and runtime_channel != DEFAULT_RUNTIME_CHANNEL
                    ):
                        research_snapshot_path = _research_offline_eval_snapshot_path(
                            history_dir=out_hist_dir,
                            window_end=str(window_end),
                            request_fingerprint=request_fingerprint,
                            run_id=run_id,
                        )
                        report_artifacts["research_snapshot"] = str(research_snapshot_path).replace("\\", "/")
                        report["artifacts"] = report_artifacts
                    report = stamp_offline_eval_artifact_identity(
                        report,
                        evaluation_target_source=str(evaluation_target_source),
                        runtime_channel=str(runtime_channel),
                        alignment_mode=str(alignment_mode),
                        provenance_context=out,
                    )
                    report_artifacts = _dict_or_empty(report.get("artifacts"))
                    if research_snapshot_path is not None:
                        _write_research_offline_eval_snapshot(
                            report=report,
                            history_dir=out_hist_dir,
                            window_end=str(window_end),
                            request_fingerprint=request_fingerprint,
                            run_id=run_id,
                        )
                    replay_items.append(
                        {
                            "window_end": str(window_end),
                            "status": str(report.get("status") or "ok"),
                            "summary": report.get("summary"),
                            "artifacts": report_artifacts,
                            "effective_25d_evidence": _summarize_effective_25d_evidence(
                                offline_eval_report=report,
                                trader_types=trader_types,
                            ),
                            "resumed": False,
                        }
                    )
                except RECOVERABLE_PRODUCTION_ALIGNED_REPLAY_EXCEPTIONS as exc:
                    replay_items.append(
                        {
                            "window_end": str(window_end),
                            "status": "error",
                            "error": str(exc),
                            "resumed": False,
                        }
                    )

                write_window_progress(index, str(window_end))

            results_payload["offline_eval_replay"] = {
                "mode": window_sampling,
                "alignment_mode": alignment_mode,
                "items": replay_items,
                "ok_count": int(sum(1 for item in replay_items if str(item.get("status") or "").lower() not in {"error"})),
                "error_count": int(sum(1 for item in replay_items if str(item.get("status") or "").lower() == "error")),
                "resume_hits": int(resume_hits),
                "facts_only": True,
            }
            current_qualification = _dict_value_or_empty(
                results_payload,
                REPLAY_WINDOW_COVERAGE_FACTS_KEY,
            )
            if bool(current_qualification.get("required_for_replace_decision")):
                latest_item = replay_items[-1] if replay_items else {}
                latest_evidence = _load_effective_25d_evidence_from_replay_item(
                    replay_item=latest_item,
                    trader_types=trader_types,
                )
                results_payload[REPLAY_WINDOW_COVERAGE_FACTS_KEY] = _apply_effective_25d_evidence_qualification(
                    qualification=current_qualification,
                    evidence=latest_evidence,
                )
            if any(str(item.get("status") or "").lower() == "error" for item in replay_items):
                out["status"] = "error"
                out["reason"] = "offline_eval_replay_item_error"
            if request.refresh_derived and request.write_reports:
                if runtime_channel == DEFAULT_RUNTIME_CHANNEL:
                    results_payload["derived_refresh"] = _refresh_derived_reports()
                else:
                    results_payload["derived_refresh"] = {
                        "status": "skipped",
                        "reason": "research_runtime_channel_cannot_refresh_official_derived_reports",
                        "runtime_channel": runtime_channel,
                        "facts_only": True,
                    }

        if _incumbents_invalid():
            _write_report_artifacts(report=out, request=request)
            return out
        out["duration_seconds"] = round(float(time.monotonic() - started_monotonic), 3)
        _write_report_artifacts(report=out, request=request)
        if request.write_reports and not bool(request.prepare_only):
            try:
                from zservices.preflight.profit_path_diagnostics_service import (
                    generate_profit_path_diagnostics,
                )

                profit_diag = generate_profit_path_diagnostics(
                    scene_type="production_aligned_replay",
                    scene_path=out_last_path,
                    artifact_scope=(
                        "production_aligned_replay"
                        if runtime_channel == DEFAULT_RUNTIME_CHANNEL
                        else f"production_aligned_replay__{runtime_channel}"
                    ),
                    write=True,
                    write_global_last=(runtime_channel == DEFAULT_RUNTIME_CHANNEL),
                )
                profit_artifacts = _dict_or_empty(profit_diag.get("artifacts"))
                results_payload["profit_path_diagnostics"] = {
                    "status": str(profit_diag.get("status") or "ok"),
                    "scene_last_path": str(profit_artifacts.get("scene_last_path") or ""),
                }
            except DERIVED_REPORT_BEST_EFFORT_EXCEPTIONS as exc:
                results_payload["profit_path_diagnostics"] = {
                    "status": "error",
                    "error": str(exc),
                }
            _write_report_artifacts(report=out, request=request)
        completed_normally = True
        return out
    except RECOVERABLE_PRODUCTION_ALIGNED_REPLAY_EXCEPTIONS as exc:
        out["status"] = "error"
        out["reason"] = f"exception:{type(exc).__name__}"
        out["error"] = str(exc)
        out["duration_seconds"] = round(float(time.monotonic() - started_monotonic), 3)
        _write_report_artifacts(report=out, request=request)
        return out
    except Exception as exc:
        out["status"] = "error"
        out["reason"] = f"unexpected_exception:{type(exc).__name__}"
        out["error"] = str(exc)
        out["duration_seconds"] = round(float(time.monotonic() - started_monotonic), 3)
        raise
    except (KeyboardInterrupt, SystemExit):
        out["status"] = "interrupted"
        out["reason"] = "replay_interrupted"
        out["duration_seconds"] = round(float(time.monotonic() - started_monotonic), 3)
        raise
    except BaseException as exc:
        out["status"] = "interrupted"
        out["reason"] = f"replay_aborted:{type(exc).__name__}"
        out["duration_seconds"] = round(float(time.monotonic() - started_monotonic), 3)
        raise
    finally:
        if str(out.get("status") or "") == "ok" and not completed_normally:
            out["status"] = "interrupted"
            out["reason"] = "replay_exited_before_normal_completion"
        final_status = str(out.get("status") or "error")
        final_runtime = {
            **runtime_state,
            "status": final_status,
            "phase": "interrupted" if final_status == "interrupted" else "finished",
            "finished_at": _utc_now_iso(),
            "duration_seconds": round(float(time.monotonic() - started_monotonic), 3),
            "result_status": final_status,
            "result_reason": str(out.get("reason") or ""),
            "report_last_path": str(out_last_path).replace("\\", "/") if bool(request.write_reports) else "",
            "report_history_dir": str(out_hist_dir).replace("\\", "/"),
        }
        _write_runtime_state(final_runtime)
        try:
            lock.release()
        except (RuntimeError, OSError, AttributeError):
            pass


def _kwargs_str(kwargs: dict[str, object], key: str, default: str = "") -> str:
    return str(kwargs.get(key) or default)


def _kwargs_optional_str(kwargs: dict[str, object], key: str) -> str | None:
    value = kwargs.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _kwargs_bool(kwargs: dict[str, object], key: str, default: bool) -> bool:
    return bool(kwargs.get(key, default))


def _kwargs_int(kwargs: dict[str, object], key: str, default: int) -> int:
    value = kwargs.get(key)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return int(value)
        except ValueError:
            return int(default)
    return int(default)


def _kwargs_str_list(kwargs: dict[str, object], key: str) -> list[str] | None:
    value = kwargs.get(key)
    if not isinstance(value, list):
        return None
    return [str(item) for item in value]


def _kwargs_int_list(kwargs: dict[str, object], key: str) -> list[int] | None:
    value = kwargs.get(key)
    if not isinstance(value, list):
        return None
    out: list[int] = []
    for item in value:
        if isinstance(item, int):
            out.append(item)
        elif isinstance(item, str) and item.strip():
            try:
                out.append(int(item))
            except ValueError:
                continue
    return out


def _kwargs_optional_dict(kwargs: dict[str, object], key: str) -> JsonDict | None:
    value = kwargs.get(key)
    return dict(value) if isinstance(value, dict) else None


def generate_production_aligned_replay_report(**kwargs: object) -> JsonDict:
    allowed_keys = {field.name for field in fields(ProductionAlignedReplayRequest)}
    unexpected_keys = sorted(set(kwargs) - allowed_keys)
    if unexpected_keys:
        raise TypeError(f"unexpected replay request argument: {unexpected_keys[0]}")
    if "start_date" not in kwargs or "end_date" not in kwargs:
        raise TypeError("start_date and end_date are required")
    request = ProductionAlignedReplayRequest(
        start_date=_kwargs_str(kwargs, "start_date"),
        end_date=_kwargs_str(kwargs, "end_date"),
        trader_types=_kwargs_str_list(kwargs, "trader_types"),
        horizons=_kwargs_int_list(kwargs, "horizons"),
        replay_mode=_kwargs_str(kwargs, "replay_mode", "historical_artifacts_only"),
        window_sampling=_kwargs_str(kwargs, "window_sampling", "latest_only"),
        plan_root=_kwargs_str(kwargs, "plan_root", "reports/trader_plans"),
        snapshot_root=_kwargs_str(kwargs, "snapshot_root", "runtime_data/stock_selection_history"),
        generated_plan_root_base=_kwargs_str(
            kwargs,
            "generated_plan_root_base",
            str(GENERATED_PLAN_ROOT).replace("\\", "/"),
        ),
        account_snapshot_root=_kwargs_optional_str(kwargs, "account_snapshot_root"),
        write_reports=_kwargs_bool(kwargs, "write_reports", True),
        retention_days=_kwargs_int(kwargs, "retention_days", 365),
        refresh_derived=_kwargs_bool(kwargs, "refresh_derived", False),
        dry_run=_kwargs_bool(kwargs, "dry_run", False),
        prepare_only=_kwargs_bool(kwargs, "prepare_only", False),
        use_resume=_kwargs_bool(kwargs, "use_resume", True),
        request_source=_kwargs_str(kwargs, "request_source", "cli"),
        runtime_channel=_kwargs_str(kwargs, "runtime_channel", DEFAULT_RUNTIME_CHANNEL),
        alignment_mode=_kwargs_str(kwargs, "alignment_mode", "historical-baseline"),
        research_experiment_flags=_kwargs_optional_dict(kwargs, "research_experiment_flags"),
        selection_identity=_kwargs_optional_dict(kwargs, "selection_identity"),
        evaluation_cost_model_snapshot=_kwargs_optional_dict(kwargs, "evaluation_cost_model_snapshot"),
        trading_policy_override_path=_kwargs_optional_str(kwargs, "trading_policy_override_path"),
        offline_eval_report_override_path=_kwargs_optional_str(kwargs, "offline_eval_report_override_path"),
        offline_eval_horizon_override=(
            _kwargs_int(kwargs, "offline_eval_horizon_override", 0)
            if kwargs.get("offline_eval_horizon_override") is not None
            else None
        ),
        evaluation_seat_allocation_mode=_kwargs_str(
            kwargs,
            "evaluation_seat_allocation_mode",
            "production",
        ),
        evaluation_target_source=_kwargs_str(
            kwargs,
            "evaluation_target_source",
            "formal_current",
        ),
        current_incumbents_snapshot_override_path=_kwargs_optional_str(
            kwargs,
            "current_incumbents_snapshot_override_path",
        ),
        trader_rl_serving_registry_override_path=_kwargs_optional_str(
            kwargs,
            "trader_rl_serving_registry_override_path",
        ),
        trajectory_output_dir=_kwargs_optional_str(kwargs, "trajectory_output_dir"),
        trace_id=_kwargs_str(kwargs, "trace_id"),
        parent_trace_id=_kwargs_str(kwargs, "parent_trace_id"),
    )
    is_snapshot_reader = str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() == "research_iofast"
    lease = (
        hold_unified_snapshot_read_lease(
            purpose=f"production_aligned_replay__{request.runtime_channel}"
        )
        if is_snapshot_reader
        else nullcontext()
    )
    with lease:
        return run_production_aligned_replay(request)


__all__ = [
    "GENERATED_PLAN_ROOT",
    "LOCK_PATH",
    "OUT_HIST_DIR",
    "OUT_LAST",
    "ProductionAlignedReplayRequest",
    "REPLAY_WINDOW_COVERAGE_FACTS_KEY",
    "RUNTIME_STATUS_PATH",
    "adapt_generated_plan_orders_from_policy_raw",
    "build_replay_plan_generation_config",
    "generate_production_aligned_replay_report",
    "run_production_aligned_replay",
    "resolve_replay_window_coverage_facts",
]
