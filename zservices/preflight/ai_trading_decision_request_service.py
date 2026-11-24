"""
文件路径：zservices/preflight/ai_trading_decision_request_service.py
文件名：ai_trading_decision_request_service.py
主要功能/职责：
- 只读构建 research-only AI 组合决策 compact request。
- 统一决策时钟、上游内容身份、输入就绪检查与模型可见字段白名单。
- 不调用 replay runner，不写 outbox/inbox，不接入正式计划、订单、账户或 registry。
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.accounting.account_snapshot_service import (
    ACCOUNT_EVENT_ORDERING_SEMANTICS,
    SEAT_POSITION_ORDERING_SEMANTICS,
)
from zservices.preflight.ai_event_risk_ledger import (
    DEFAULT_LEDGER_RELATIVE_PATH,
    load_relevant_events,
    scan_is_due,
)
from zservices.preflight.ai_stock_watch_service import resolve_ai_stock_watch_root
from zservices.preflight.ai_trading_decision_request_evidence import (
    EvidenceSupport,
    load_funding_evidence,
    load_symbol_sector_evidence,
    validate_optional_symbol_evidence,
)
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.trading.production_aligned_replay_account_timeline import (
    validate_rolling_research_account_snapshot_provenance,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_INPUT_SCHEMA_VERSION = "ai_trading_decision_input_v4"
AI_REQUEST_SCHEMA_VERSION = "ai_trading_decision_compact_request_v4"
# v10 keeps optional funding/sector facts in evidence.symbols, but limits
# membership previews to typed I/N instead of arbitrary broad indices.
# The top-level schema remains v4; these facts are additive and optional.
AI_INPUT_ALLOWLIST_VERSION = "ai_trading_decision_model_input_allowlist_v10"
AI_TRACK_ID = "A"

_MARKET_ENV_FIELDS: tuple[str, ...] = (
    "as_of_date",
    "index_symbol",
    "probability_direction_top1",
    "probability_direction_confidence",
    "probability_direction_top2_margin",
    "probability_volatility_top1",
    "probability_volatility_confidence",
    "probability_volatility_top2_margin",
    "probability_combined_state",
    "probability_combined_confidence",
    "probability_combined_margin",
    "probability_axis_uncertain",
    "volatility_state",
    "trend_direction",
    "trend_strength",
    "model_version",
)
_MARKET_BREADTH_FIELDS: tuple[str, ...] = (
    "as_of_date",
    "breadth",
    "down_breadth",
    "net_breadth",
    "breadth_3d_avg",
    "breadth_5d_avg",
    "breadth_3d_trend",
    "breadth_5d_trend",
    "health_state",
)
_RAW_TARGET_FIELDS: tuple[str, ...] = (
    "symbol",
    "slot_index",
    "rl_target_position_seat_local",
    "confidence",
    "effective_selection_score",
)
_ACCOUNT_POSITION_FIELDS: tuple[str, ...] = (
    "shares_total",
    "sellable_shares",
    "locked_shares_today",
    "avg_cost",
    "last_price",
    "market_value",
)
_STYLE_PROFILE_FIELDS: tuple[str, ...] = (
    "facts_only",
    "trader_type",
    "style_goal",
    "turnover_bias",
    "exploration_bias",
    "buy_step_ratio",
    "continue_stage1_scale",
    "continue_stage2_scale",
    "stage1_pool_strategy",
    "stage2_pool_strategy",
)
_DISCOVERY_FACTOR_FIELDS: tuple[str, ...] = (
    "avg_amount_60d",
    "float_mv_billion",
    "return_20d",
    "volatility_20d",
)
_STOCK_BEHAVIOR_FIELDS: tuple[str, ...] = (
    "amplitude_mean_20d",
    "gap_up_freq_20d",
    "limit_up_like_freq_60d",
    "long_upper_shadow_freq_20d",
    "long_lower_shadow_freq_20d",
    "turnover_spike_freq_20d",
    "return_skew_20d",
    "crash_tail_ratio_20d",
    "volume_ratio_10d",
    "relative_strength_20d",
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "quiet_pullback_quality",
)
_STOCK_BEHAVIOR_STATUS_FIELDS: tuple[str, ...] = (
    "feature_version",
    "ready",
    "missing_reason",
    "source_window_start",
    "source_window_end",
)
_PRICE_POSITION_FIELDS: tuple[str, ...] = (
    "last_close",
    "return_5d",
    "return_10d",
    "return_20d",
    "return_60d",
    "close_to_ma5_pct",
    "close_to_ma10_pct",
    "close_to_ma20_pct",
    "close_to_ma60_pct",
    "drawdown_from_60d_high",
)
_STRUCTURE_INTENT_STATUS_FIELDS: tuple[str, ...] = (
    "risk_flags",
    "row_status",
    "coverage_ratio",
    "coverage_ratio_bucket",
    "missing_required_features",
    "freshness_days",
)
_STRUCTURE_SCORE_FIELDS: tuple[str, ...] = (
    "startup_strength",
    "pullback_quality",
    "distribution_risk_score",
    "breakdown_risk_score",
)
_SECTOR_RESONANCE_FIELDS: tuple[str, ...] = (
    "sector_heat_resonance_score",
    "sector_breadth_ratio",
    "sector_concentration_hhi",
)
_FORBIDDEN_MODEL_INPUT_KEYS: frozenset[str] = frozenset(
    {
        "formal_target",
        "formal_targets",
        "orders",
        "trading_plan",
        "team_gate",
        "position_sizing",
        "future_outcome",
        "future_outcomes",
        "cloud_review",
        "ai_response",
    }
)
_MODEL_INPUT_KEYS = frozenset(
    {
        "decision_context",
        "market",
        "execution_contract",
        "traders",
        "evidence",
        "evidence_gaps",
    }
)
_DECISION_CONTEXT_KEYS = frozenset({"as_of_date", "decision_cutoff", "execution_date"})
_MARKET_KEYS = frozenset({"market_env", "market_breadth"})
_MARKET_BREADTH_CROSSCHECK_KEYS = frozenset(
    {
        "signal",
        "risk_note",
        "index_direction",
        "sector_direction",
        "stock_direction",
        "sector_breadth_ratio",
    }
)
_EXECUTION_CONTRACT_KEYS = frozenset(
    {
        "cost_model",
        "execution_semantics",
        "account_event_ordering_semantics",
        "seat_position_ordering_semantics",
    }
)
_COST_MODEL_KEYS = frozenset({"model_id", "commission", "slippage", "transaction_cost_rate"})
_TRADER_INPUT_KEYS = frozenset(
    {
        "selector_topn",
        "discovery_candidates",
        "policy_raw_target_rows",
        "account",
        "eligible_symbols",
        "style_profile",
    }
)
_EVIDENCE_KEYS = frozenset({"as_of_date", "sector_resonance", "event_risk", "symbols"})
_EVENT_RISK_KEYS = frozenset({"status", "scan_due", "events"})
_EVENT_ROW_KEYS = frozenset(
    {
        "schema_version", "event_id", "symbol", "event_type", "announcement_date",
        "event_date", "event_stage", "quantity", "shares_ratio", "estimated_value",
        "holder_identity", "source_url", "source_tier", "source_published_at",
        "observed_at", "status", "next_check_date", "content_sha256",
    }
)
_SECTOR_RESONANCE_KEYS = frozenset(("as_of_date", *_SECTOR_RESONANCE_FIELDS))
_SYMBOL_EVIDENCE_KEYS = frozenset(
    {
        "stock_behavior",
        "structure_intent",
        "price_position",
        "funding",
        "sector_membership",
    }
)
_STOCK_BEHAVIOR_KEYS = frozenset((*_STOCK_BEHAVIOR_STATUS_FIELDS, *_STOCK_BEHAVIOR_FIELDS))
_PRICE_POSITION_KEYS = frozenset(_PRICE_POSITION_FIELDS)
_STRUCTURE_INTENT_KEYS = frozenset((*_STRUCTURE_INTENT_STATUS_FIELDS, "structure_scores"))
_STRUCTURE_SCORE_KEYS = frozenset(_STRUCTURE_SCORE_FIELDS)
_SELECTOR_TOPN_KEYS = frozenset({"symbol", "score"})
_DISCOVERY_CANDIDATE_KEYS = frozenset(
    {"symbol", "rank", "score", "factors", "stock_watch"}
)
_DISCOVERY_FACTOR_KEYS = frozenset(_DISCOVERY_FACTOR_FIELDS)
_STOCK_WATCH_KEYS = frozenset(
    {"status", "historical_probabilities", "price_zones"}
)
_STOCK_WATCH_HORIZONS = ("H1", "H5", "H10", "H20")
_STOCK_WATCH_HORIZON_KEYS = frozenset(
    {
        "status",
        "sample_count",
        "fallback_level",
        "direction",
        "fee_after_return",
        "mfe",
        "mae",
        "max_drawdown",
    }
)
_STOCK_WATCH_DIRECTION_KEYS = frozenset({"up", "flat", "down"})
_STOCK_WATCH_DIRECTION_VALUE_KEYS = frozenset(
    {"probability_pct", "wilson_95_pct"}
)
_STOCK_WATCH_DISTRIBUTION_KEYS = frozenset({"mean", "median", "p10", "p90"})
_STOCK_WATCH_PRICE_ZONE_KEYS = frozenset(
    {
        "status",
        "zones_valid",
        "current_state",
        "observation_zone",
        "trial_zone",
        "confirmation_line",
        "cancellation_line",
        "touch",
        "event_state",
    }
)
_STOCK_WATCH_TOUCH_KEYS = frozenset(
    {
        "observation_zone_touched",
        "trial_zone_touched",
        "confirmation_line_crossed",
        "cancellation_line_breached",
    }
)
_STOCK_WATCH_EVENT_KEYS = frozenset(
    {"invalidated", "reason", "evidence_time", "source_url"}
)
_ACCOUNT_KEYS = frozenset({"cash", "positions"})
_STYLE_PROFILE_KEYS = frozenset(_STYLE_PROFILE_FIELDS)


class TradingCalendarLike(Protocol):
    def get_trading_dates(
        self,
        start_date: str,
        end_date: str,
    ) -> list[str]: ...


class AccountSnapshotValidatorLike(Protocol):
    def validate_snapshot_provenance(
        self,
        *,
        snapshot: Mapping[str, object],
        as_of_date: str,
        require_provenance: bool = False,
    ) -> str | None: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, dict) else None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _content_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_path(raw_path: object, *, project_root: Path) -> Path | None:
    text = str(raw_path or "").strip().replace("\\", "/")
    if not text:
        return None
    if text == "/app":
        return project_root
    if text.startswith("/app/"):
        return project_root / text[len("/app/") :]
    candidate = Path(text)
    return candidate if candidate.is_absolute() else project_root / candidate


def _path_label(path: Path, *, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _select_fields(value: Mapping[str, object], fields: tuple[str, ...]) -> JsonDict:
    return {field: value.get(field) for field in fields if field in value}


def _parse_aware_datetime(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _resolve_next_trading_day(
    *,
    as_of_date: str,
    calendar_service: TradingCalendarLike,
    through_date: str | None = None,
) -> str | None:
    try:
        current = date.fromisoformat(as_of_date)
    except ValueError:
        return None
    start = (current + timedelta(days=1)).isoformat()
    end = through_date or (current + timedelta(days=31)).isoformat()
    try:
        candidates = calendar_service.get_trading_dates(start, end)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    valid: list[str] = []
    for candidate in candidates:
        text = str(candidate).strip()
        try:
            parsed = date.fromisoformat(text)
        except ValueError:
            continue
        if parsed > current and (through_date is None or parsed.isoformat() <= through_date):
            valid.append(parsed.isoformat())
    return min(valid) if valid else None


def resolve_ai_decision_clock(
    *,
    plan_payload: Mapping[str, object],
    selector_snapshot: Mapping[str, object],
    calendar_service: TradingCalendarLike | None = None,
) -> JsonDict:
    """Resolve one fail-closed clock for all four A-track seats."""
    blockers: list[str] = []
    metadata = _dict_or_empty(plan_payload.get("plan_metadata"))
    plan_day = str(metadata.get("as_of_date") or "").strip()
    selector_day = str(selector_snapshot.get("as_of_date") or "").strip()
    try:
        _ = date.fromisoformat(plan_day)
    except ValueError:
        blockers.append("formal_plan_as_of_date_invalid")
    if selector_day != plan_day:
        blockers.append("selector_snapshot_as_of_date_mismatch")
    cutoff = _parse_aware_datetime(metadata.get("generated_at"))
    if cutoff is None:
        blockers.append("formal_plan_decision_cutoff_invalid")
    elif cutoff.date().isoformat() != plan_day:
        blockers.append("formal_plan_decision_cutoff_date_mismatch")

    resolved_calendar = calendar_service
    if resolved_calendar is None:
        try:
            resolved_calendar = get_calendar_service()
        except RuntimeError:
            blockers.append("trading_calendar_service_unavailable")
    execution_date = _resolve_next_trading_day(as_of_date=plan_day, calendar_service=resolved_calendar) if resolved_calendar is not None and plan_day else None
    if execution_date is None:
        blockers.append("next_trading_day_unavailable")
    return {
        "status": "ready" if not blockers else "unavailable",
        "as_of_date": plan_day,
        "decision_cutoff": cutoff.isoformat() if cutoff is not None else "",
        "execution_date": execution_date or "",
        "timezone_semantics": "explicit_offset_from_formal_plan_generated_at",
        "blockers": sorted(set(blockers)),
    }


def _identity_for_file(path: Path | None, *, project_root: Path) -> JsonDict:
    if path is None or not path.is_file():
        return {
            "status": "missing",
            "path": _path_label(path, project_root=project_root) if path is not None else "",
            "content_digest": "",
            "modified_at": "",
        }
    try:
        digest = _file_digest(path)
    except OSError:
        return {
            "status": "error",
            "path": _path_label(path, project_root=project_root),
            "content_digest": "",
            "modified_at": "",
        }
    try:
        modified_at = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()
    except OSError:
        modified_at = ""
    return {
        "status": "ok",
        "path": _path_label(path, project_root=project_root),
        "content_digest": digest,
        "modified_at": modified_at,
    }


def _identity_not_after(
    identity: Mapping[str, object], decision_cutoff: datetime | None
) -> bool:
    modified_at = _parse_aware_datetime(identity.get("modified_at"))
    return (
        modified_at is not None
        and decision_cutoff is not None
        and modified_at <= decision_cutoff
    )


def _build_selector_identity_refs(
    *,
    selector_snapshot: Mapping[str, object],
    selector_path: Path,
    project_root: Path,
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    snapshot_identity = _identity_for_file(selector_path, project_root=project_root)
    if str(snapshot_identity.get("status") or "") != "ok":
        blockers.append("canonical_selector_snapshot_digest_missing")
    by_trader = _dict_or_empty(selector_snapshot.get("stock_selection_by_trader"))
    trader_refs: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        row = _dict_or_empty(by_trader.get(trader))
        diagnostics = _dict_or_empty(row.get("diagnostics"))
        model_path = _project_path(diagnostics.get("model_path"), project_root=project_root)
        model_identity = _identity_for_file(model_path, project_root=project_root)
        if not row:
            blockers.append(f"selector_identity_missing:{trader}")
        if not str(row.get("stock_selector_version_id") or "").strip():
            blockers.append(f"selector_version_identity_missing:{trader}")
        if not str(row.get("feature_scope_signature") or "").strip():
            blockers.append(f"selector_feature_scope_identity_missing:{trader}")
        if str(model_identity.get("status") or "") != "ok":
            blockers.append(f"selector_model_content_identity_missing:{trader}")
        trader_refs[str(trader)] = {
            "stock_selector_version_id": str(row.get("stock_selector_version_id") or ""),
            "feature_scope_signature": str(row.get("feature_scope_signature") or ""),
            "label_version": str(diagnostics.get("label_version") or ""),
            "model_content_digest": str(model_identity.get("content_digest") or ""),
        }
    manifest_path = _project_path(
        selector_snapshot.get("stock_selector_manifest_path"),
        project_root=project_root,
    )
    manifest_identity = _identity_for_file(manifest_path, project_root=project_root)
    if str(manifest_identity.get("status") or "") != "ok":
        blockers.append("selector_manifest_content_identity_missing")
    return (
        {
            "snapshot_content_digest": str(snapshot_identity.get("content_digest") or ""),
            "snapshot_schema_version": str(selector_snapshot.get("snapshot_schema_version") or ""),
            "candidate_generation_version_id": str(selector_snapshot.get("candidate_generation_version_id") or ""),
            "manifest_content_digest": str(manifest_identity.get("content_digest") or ""),
            "by_trader": trader_refs,
        },
        blockers,
    )


def _build_rl_identity_refs(
    *,
    plan_payload: Mapping[str, object],
    project_root: Path,
) -> tuple[JsonDict, JsonDict, list[str]]:
    blockers: list[str] = []
    metadata = _dict_or_empty(plan_payload.get("plan_metadata"))
    runtime = _dict_or_empty(metadata.get("rl_runtime"))
    incumbents = _dict_or_empty(runtime.get("incumbents_by_trader"))
    per_trader = _dict_or_empty(_dict_or_empty(plan_payload.get("diagnostics")).get("per_trader"))
    trader_refs: JsonDict = {}
    style_profiles: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        identity = _dict_or_empty(incumbents.get(trader))
        serving = _dict_or_empty(_dict_or_empty(per_trader.get(trader)).get("rl_serving_summary"))
        artifact_id = str(identity.get("artifact_id") or "").strip()
        manifest_path = _project_path(identity.get("manifest_path"), project_root=project_root)
        manifest_payload = _read_json_dict(manifest_path) if manifest_path is not None else None
        manifest_identity = _identity_for_file(manifest_path, project_root=project_root)
        model_identity = _identity_for_file(
            project_root / "models" / "models" / f"{artifact_id}.zip" if artifact_id else None,
            project_root=project_root,
        )
        metadata_identity = _identity_for_file(
            project_root / "models" / "metadata" / f"{artifact_id}.json" if artifact_id else None,
            project_root=project_root,
        )
        expected_serving_artifact = str(serving.get("rl_artifact_id") or serving.get("artifact_id") or "").strip()
        if not identity:
            blockers.append(f"rl_incumbent_identity_missing:{trader}")
        if not artifact_id or not str(identity.get("run_id") or "").strip():
            blockers.append(f"rl_incumbent_artifact_identity_missing:{trader}")
        if expected_serving_artifact != artifact_id:
            blockers.append(f"rl_serving_artifact_identity_mismatch:{trader}")
        for kind, content_identity in (
            ("manifest", manifest_identity),
            ("model", model_identity),
            ("metadata", metadata_identity),
        ):
            if str(content_identity.get("status") or "") != "ok":
                blockers.append(f"rl_{kind}_content_identity_missing:{trader}")
        signature_digest = str(identity.get("signature_digest") or "").strip()
        if not signature_digest or signature_digest == "unknown":
            blockers.append(f"rl_signature_digest_missing:{trader}")
        manifest_metadata = _dict_or_empty(_dict_or_empty(manifest_payload).get("metadata"))
        raw_style_profile = _dict_or_empty(manifest_metadata.get("trader_style_profile"))
        style_profile = _select_fields(raw_style_profile, _STYLE_PROFILE_FIELDS)
        if (
            set(style_profile) != set(_STYLE_PROFILE_FIELDS)
            or style_profile.get("facts_only") is not True
            or str(style_profile.get("trader_type") or "") != str(trader)
            or not str(style_profile.get("style_goal") or "").strip()
            or not str(style_profile.get("turnover_bias") or "").strip()
            or not str(style_profile.get("exploration_bias") or "").strip()
            or not str(style_profile.get("stage1_pool_strategy") or "").strip()
            or not str(style_profile.get("stage2_pool_strategy") or "").strip()
            or any(
                _finite_number(style_profile.get(field)) is None
                for field in (
                    "buy_step_ratio",
                    "continue_stage1_scale",
                    "continue_stage2_scale",
                )
            )
        ):
            blockers.append(f"rl_trader_style_profile_missing_or_invalid:{trader}")
        style_profiles[str(trader)] = style_profile
        trader_refs[str(trader)] = {
            "artifact_id": artifact_id,
            "run_id": str(identity.get("run_id") or ""),
            "signature_digest": signature_digest,
            "manifest_content_digest": str(manifest_identity.get("content_digest") or ""),
            "model_content_digest": str(model_identity.get("content_digest") or ""),
            "metadata_content_digest": str(metadata_identity.get("content_digest") or ""),
        }
    contract_version = str(runtime.get("incumbent_identity_contract_version") or "")
    if contract_version != "rl_incumbent_identity_v1":
        blockers.append("rl_incumbent_identity_contract_invalid")
    return (
        {
            "identity_contract_version": contract_version,
            "by_trader": trader_refs,
        },
        style_profiles,
        blockers,
    )


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _build_account_input(
    *,
    account_snapshot: Mapping[str, object],
    account_snapshot_path: Path,
    account_root: Path,
    project_root: Path,
    as_of_date: str,
    validator: AccountSnapshotValidatorLike | None,
) -> tuple[JsonDict, JsonDict, list[str]]:
    blockers: list[str] = []
    try:
        resolved_root = account_root.resolve(strict=False)
        resolved_snapshot = account_snapshot_path.resolve(strict=False)
        resolved_history_root = (account_root / "account_snapshot_history").resolve(strict=False)
        resolved_formal_root = (project_root / "runtime_data" / "accounting").resolve(strict=False)
    except (OSError, RuntimeError):
        blockers.append("a_track_account_path_unresolvable")
        resolved_root = account_root
        resolved_snapshot = account_snapshot_path
        resolved_history_root = account_root / "account_snapshot_history"
        resolved_formal_root = project_root / "runtime_data" / "accounting"
    if resolved_root == resolved_formal_root or resolved_formal_root in resolved_root.parents:
        blockers.append("a_track_formal_account_root_forbidden")
    if resolved_snapshot == resolved_history_root or resolved_history_root not in resolved_snapshot.parents:
        blockers.append("a_track_account_snapshot_outside_history_root")

    epoch_path = account_root / "account_epoch.json"
    epoch = _read_json_dict(epoch_path)
    epoch_identity = _identity_for_file(epoch_path, project_root=project_root)
    snapshot_identity = _identity_for_file(account_snapshot_path, project_root=project_root)
    epoch_id = str(_dict_or_empty(epoch).get("epoch_id") or "").strip()
    seed_state_digest = str(_dict_or_empty(epoch).get("seed_state_digest") or "").strip()
    if epoch is None or epoch.get("research_only") is not True or str(epoch.get("lane_id") or "") != AI_TRACK_ID or not epoch_id or not seed_state_digest:
        blockers.append("a_track_account_epoch_identity_invalid")
    if str(epoch_identity.get("status") or "") != "ok":
        blockers.append("a_track_account_epoch_content_identity_missing")
    if str(snapshot_identity.get("status") or "") != "ok":
        blockers.append("a_track_account_snapshot_content_identity_missing")
    if str(account_snapshot.get("as_of_date") or "") != as_of_date:
        blockers.append("a_track_account_snapshot_as_of_date_mismatch")
    if str(account_snapshot.get("epoch_id") or "") != epoch_id:
        blockers.append("a_track_account_snapshot_epoch_mismatch")
    snapshot_evidence = _dict_or_empty(account_snapshot.get("evidence"))
    if snapshot_evidence:
        if snapshot_evidence.get("research_only") is not True:
            blockers.append("a_track_account_snapshot_research_boundary_invalid")
        evidence_lane = str(snapshot_evidence.get("lane_id") or "").strip()
        if evidence_lane and evidence_lane != AI_TRACK_ID:
            blockers.append("a_track_account_snapshot_lane_mismatch")
        evidence_seed = str(snapshot_evidence.get("seed_state_digest") or "").strip()
        if evidence_seed and evidence_seed != seed_state_digest:
            blockers.append("a_track_account_snapshot_seed_mismatch")

    if validator is None:
        failure = validate_rolling_research_account_snapshot_provenance(
            account_root=account_root,
            snapshot=account_snapshot,
            as_of_date=as_of_date,
            lane_id=AI_TRACK_ID,
        )
    else:
        failure = validator.validate_snapshot_provenance(
            snapshot=account_snapshot,
            as_of_date=as_of_date,
            require_provenance=True,
        )
    if failure:
        blockers.append(str(failure))
    if str(account_snapshot.get("status") or "") != "ok":
        blockers.append("account_snapshot_status_not_ok")
    seats = _dict_or_empty(account_snapshot.get("seats"))
    seat_inputs: JsonDict = {}
    unified_a_seat = _dict_or_empty(seats.get(AI_TRACK_ID))
    unified_a_input: JsonDict | None = None
    if unified_a_seat:
        unified_cash = _finite_number(unified_a_seat.get("cash"))
        if unified_cash is None or unified_cash < 0.0:
            blockers.append("account_unified_a_cash_invalid")
        unified_positions = _dict_or_empty(unified_a_seat.get("positions"))
        unified_position_rows: JsonRows = []
        for symbol, raw_position in sorted(unified_positions.items()):
            row = _dict_or_empty(raw_position)
            unified_position_rows.append(
                {
                    "symbol": str(symbol),
                    **_select_fields(row, _ACCOUNT_POSITION_FIELDS),
                }
            )
        unified_a_input = {
            "cash": unified_cash if unified_cash is not None else 0.0,
            "positions": unified_position_rows,
        }
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        if unified_a_input is not None:
            # All four style agents inspect the same A-account facts.  The
            # compiler merges their targets and consumes this cash only once.
            seat_inputs[str(trader)] = {
                "cash": unified_a_input["cash"],
                "positions": list(_list_or_empty(unified_a_input["positions"])),
            }
            continue
        seat = _dict_or_empty(seats.get(trader))
        cash = _finite_number(seat.get("cash"))
        if cash is None or cash < 0.0:
            blockers.append(f"account_seat_cash_invalid:{trader}")
        positions = _dict_or_empty(seat.get("positions"))
        position_rows: JsonRows = []
        for symbol, raw_position in sorted(positions.items()):
            row = _dict_or_empty(raw_position)
            position_rows.append(
                {
                    "symbol": str(symbol),
                    **_select_fields(row, _ACCOUNT_POSITION_FIELDS),
                }
            )
        seat_inputs[str(trader)] = {
            "cash": cash if cash is not None else 0.0,
            "positions": position_rows,
        }
    identity = {
        "track_id": AI_TRACK_ID,
        "lane_id": AI_TRACK_ID,
        "research_only": True,
        # ``research_only`` is a release/consumer boundary (A must not write
        # the formal F account); it does not mean that A is a static study.
        # Keep the compatibility flag above and expose the business meaning
        # explicitly for UI, reports and future consumers.
        "business_track": True,
        "release_boundary": "non_formal",
        "state_mode": "continuous_ai_business_account",
        "account_scope": (
            "unified_a_account" if unified_a_input is not None else "legacy_named_seats"
        ),
        "account_root": _path_label(account_root, project_root=project_root),
        "account_snapshot_path": _path_label(
            account_snapshot_path,
            project_root=project_root,
        ),
        "epoch_id": epoch_id,
        "seed_state_digest": seed_state_digest,
        "epoch_content_digest": str(epoch_identity.get("content_digest") or ""),
        "snapshot_content_digest": str(snapshot_identity.get("content_digest") or ""),
        "source_event_count": account_snapshot.get("source_event_count"),
        "source_events_sha256": str(account_snapshot.get("source_events_sha256") or ""),
        "seat_state_content_digest": _content_digest(seat_inputs),
    }
    if not identity["source_events_sha256"]:
        blockers.append("account_snapshot_identity_missing")
    return seat_inputs, identity, blockers


def build_ai_trading_decision_account_input(
    *,
    project_root: str | Path,
    a_track_account_root: str | Path,
    a_track_account_snapshot_path: str | Path,
    as_of_date: str,
    account_snapshot_validator: AccountSnapshotValidatorLike | None = None,
) -> tuple[JsonDict, JsonDict, list[str]]:
    """Load one exact-date A account snapshot and reuse the compact-request identity rules."""
    root = Path(project_root)
    account_root = _project_path(a_track_account_root, project_root=root)
    account_snapshot_path = _project_path(
        a_track_account_snapshot_path,
        project_root=root,
    )
    blockers: list[str] = []
    if account_root is None:
        blockers.append("a_track_account_root_missing")
    account_snapshot = _read_json_dict(account_snapshot_path) if account_snapshot_path is not None else None
    if account_snapshot_path is None or account_snapshot is None:
        blockers.append("a_track_account_snapshot_missing_or_invalid")
    if account_root is None or account_snapshot_path is None or account_snapshot is None:
        return {}, {}, blockers
    return _build_account_input(
        account_snapshot=account_snapshot,
        account_snapshot_path=account_snapshot_path,
        account_root=account_root,
        project_root=root,
        as_of_date=as_of_date,
        validator=account_snapshot_validator,
    )


def _validate_a_track_raw_plan(
    *,
    raw_plan_payload: Mapping[str, object],
    decision_clock: Mapping[str, object],
    account_identity: Mapping[str, object],
    formal_plan_content_digest: str,
) -> list[str]:
    blockers: list[str] = []
    metadata = _dict_or_empty(raw_plan_payload.get("plan_metadata"))
    if raw_plan_payload.get("research_only") is not True:
        blockers.append("a_track_raw_research_boundary_invalid")
    if str(raw_plan_payload.get("track_id") or "") != AI_TRACK_ID:
        blockers.append("a_track_raw_track_id_invalid")
    if str(metadata.get("plan_type") or "") == "official":
        blockers.append("a_track_raw_plan_type_invalid")
    if str(metadata.get("as_of_date") or "") != str(decision_clock.get("as_of_date") or ""):
        blockers.append("a_track_raw_as_of_date_mismatch")
    raw_cutoff = _parse_aware_datetime(metadata.get("decision_cutoff"))
    request_cutoff = _parse_aware_datetime(decision_clock.get("decision_cutoff"))
    if raw_cutoff is None or request_cutoff is None or raw_cutoff != request_cutoff:
        blockers.append("a_track_raw_decision_cutoff_mismatch")
    if str(metadata.get("source_formal_plan_sha256") or "") != formal_plan_content_digest:
        blockers.append("a_track_raw_formal_plan_digest_mismatch")

    raw_account_identity = _dict_or_empty(raw_plan_payload.get("account_identity"))
    for field in (
        "track_id",
        "lane_id",
        "epoch_id",
        "seed_state_digest",
        "snapshot_content_digest",
        "seat_state_content_digest",
    ):
        if raw_account_identity.get(field) != account_identity.get(field):
            blockers.append(f"a_track_raw_account_identity_mismatch:{field}")
    return blockers


def _build_execution_contract(
    *,
    plan_payload: Mapping[str, object],
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    metadata = _dict_or_empty(plan_payload.get("plan_metadata"))
    cost = _dict_or_empty(metadata.get("cost_model"))
    if not str(cost.get("model_id") or "").strip():
        blockers.append("cost_model_id_missing")
    for field in ("commission", "slippage", "transaction_cost_rate"):
        number = _finite_number(cost.get(field))
        if number is None or number < 0.0:
            blockers.append(f"cost_model_value_invalid:{field}")
    contract: JsonDict = {
        "cost_model": _select_fields(
            cost,
            ("model_id", "commission", "slippage", "transaction_cost_rate"),
        ),
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "account_event_ordering_semantics": ACCOUNT_EVENT_ORDERING_SEMANTICS,
        "seat_position_ordering_semantics": SEAT_POSITION_ORDERING_SEMANTICS,
    }
    return contract, blockers


def _resolve_market_breadth_path(
    *,
    as_of_date: str,
    decision_cutoff: datetime | None,
    project_root: Path,
) -> Path | None:
    history_root = project_root / "runtime_data" / "market_breadth_daily_history"
    eligible: list[tuple[datetime, Path]] = []
    for candidate in history_root.glob(f"{as_of_date}_*_market_breadth_daily.json"):
        payload = _read_json_dict(candidate)
        if payload is None or str(payload.get("as_of_date") or "") != as_of_date:
            continue
        generated_at = _parse_aware_datetime(payload.get("generated_at_utc"))
        if generated_at is None or decision_cutoff is None or generated_at > decision_cutoff:
            continue
        eligible.append((generated_at, candidate))
    return max(eligible, key=lambda item: item[0])[1] if eligible else None


def _build_market_input(
    *,
    plan_payload: Mapping[str, object],
    breadth_payload: Mapping[str, object],
    as_of_date: str,
    decision_cutoff: datetime | None,
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    diagnostics = _dict_or_empty(plan_payload.get("diagnostics"))
    market_env = _dict_or_empty(diagnostics.get("market_env"))
    cache_diag = _dict_or_empty(market_env.get("cache_diag"))
    pointer_generated_at = _parse_aware_datetime(cache_diag.get("pointer_generated_at"))
    if str(market_env.get("as_of_date") or "") != as_of_date:
        blockers.append("market_env_as_of_date_mismatch")
    if pointer_generated_at is None or decision_cutoff is None or pointer_generated_at > decision_cutoff:
        blockers.append("market_env_cutoff_invalid")
    breadth_generated_at = _parse_aware_datetime(breadth_payload.get("generated_at_utc"))
    if str(breadth_payload.get("as_of_date") or "") != as_of_date:
        blockers.append("market_breadth_as_of_date_mismatch")
    if breadth_generated_at is None or decision_cutoff is None or breadth_generated_at > decision_cutoff:
        blockers.append("market_breadth_cutoff_invalid")
    crosscheck = _dict_or_empty(breadth_payload.get("market_state_crosscheck"))
    breadth = _select_fields(breadth_payload, _MARKET_BREADTH_FIELDS)
    breadth["crosscheck"] = _select_fields(
        crosscheck,
        (
            "signal",
            "risk_note",
            "index_direction",
            "sector_direction",
            "stock_direction",
            "sector_breadth_ratio",
        ),
    )
    return (
        {
            "market_env": _select_fields(market_env, _MARKET_ENV_FIELDS),
            "market_breadth": breadth,
        },
        blockers,
    )


def _csv_scalar(value: object) -> object:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return text
    return number if math.isfinite(number) else None


def _evidence_source_identity(
    *,
    path: Path | None,
    project_root: Path,
    status: str,
    source_date: str = "",
    generated_at: str = "",
    cutoff_valid: bool = False,
    projected_symbol_count: int | None = None,
) -> JsonDict:
    file_identity = _identity_for_file(path, project_root=project_root)
    identity: JsonDict = {
        "status": status,
        "path": str(file_identity.get("path") or ""),
        "content_digest": str(file_identity.get("content_digest") or ""),
        "source_date": source_date,
        "generated_at": generated_at,
        "cutoff_valid": cutoff_valid,
    }
    if projected_symbol_count is not None:
        identity["projected_symbol_count"] = projected_symbol_count
    return identity


def _load_stock_behavior_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    yyyymmdd = as_of_date.replace("-", "")
    manifest_path = project_root / "trad_data" / "unified" / "derived" / "stock_behavior" / "manifest" / f"{yyyymmdd}_stock_behavior_manifest.json"
    manifest = _read_json_dict(manifest_path)
    generated = _parse_aware_datetime(_dict_or_empty(manifest).get("generated_at_utc"))
    generated_text = generated.isoformat() if generated is not None else ""
    cutoff_valid = generated is not None and decision_cutoff is not None and generated <= decision_cutoff
    source_date = str(_dict_or_empty(manifest).get("trade_date_iso") or "")
    manifest_status = "missing" if manifest is None else "invalid"
    if (
        manifest is None
        or str(manifest.get("status") or "") != "ready"
        or source_date != as_of_date
        or not cutoff_valid
        or not set(_STOCK_BEHAVIOR_FIELDS).issubset(str(item) for item in _list_or_empty(manifest.get("feature_columns")))
    ):
        if manifest is not None and generated is not None and not cutoff_valid:
            manifest_status = "late"
        identity: JsonDict = {
            "manifest": _evidence_source_identity(
                path=manifest_path,
                project_root=project_root,
                status=manifest_status,
                source_date=source_date,
                generated_at=generated_text,
                cutoff_valid=cutoff_valid,
            )
        }
        return (
            {},
            identity,
            ["stock_behavior_evidence_missing"],
            _path_label(
                manifest_path,
                project_root=project_root,
            ),
        )
    daily_path = _project_path(manifest.get("daily_path"), project_root=project_root)
    if daily_path is None or not daily_path.is_file():
        identity = {
            "manifest": _evidence_source_identity(
                path=manifest_path,
                project_root=project_root,
                status="ready",
                source_date=source_date,
                generated_at=generated_text,
                cutoff_valid=True,
            ),
            "daily": _evidence_source_identity(
                path=daily_path,
                project_root=project_root,
                status="missing",
                source_date=source_date,
                generated_at=generated_text,
                cutoff_valid=True,
            ),
        }
        return {}, identity, ["stock_behavior_evidence_missing"], (_path_label(daily_path, project_root=project_root) if daily_path is not None else "")
    rows: dict[str, JsonDict] = {}
    duplicate_symbols: set[str] = set()
    observed_dates: set[str] = set()
    fieldnames: set[str] = set()
    try:
        with daily_path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            fieldnames = {str(item) for item in (reader.fieldnames or [])}
            for raw in reader:
                observed_dates.add(str(raw.get("trade_date") or "").strip())
                symbol = str(raw.get("symbol") or "").strip()
                if symbol not in eligible_symbols:
                    continue
                if symbol in rows:
                    duplicate_symbols.add(symbol)
                    continue
                feature_values = {field: _csv_scalar(raw.get(field)) for field in _STOCK_BEHAVIOR_FIELDS}
                ready = _csv_scalar(raw.get("ready_flag")) == 1.0 and all(isinstance(value, (int, float)) for value in feature_values.values())
                projected: JsonDict = {
                    "feature_version": str(raw.get("feature_version") or ""),
                    "ready": ready,
                    "missing_reason": str(raw.get("missing_reason") or "") if ready else str(raw.get("missing_reason") or "projected_feature_missing_or_invalid"),
                    "source_window_start": str(raw.get("source_window_start") or ""),
                    "source_window_end": str(raw.get("source_window_end") or ""),
                }
                if ready:
                    projected.update(feature_values)
                rows[symbol] = projected
    except (OSError, csv.Error, UnicodeError):
        rows = {}
    required_columns = {
        "trade_date",
        "symbol",
        "feature_version",
        "ready_flag",
        "missing_reason",
        "source_window_start",
        "source_window_end",
        *_STOCK_BEHAVIOR_FIELDS,
    }
    source_ready = rows != {} and required_columns.issubset(fieldnames) and observed_dates == {as_of_date} and not duplicate_symbols
    if not source_ready:
        rows = {}
    ready_count = sum(1 for row in rows.values() if row.get("ready") is True)
    gaps = [] if source_ready and ready_count == len(eligible_symbols) else ["stock_behavior_evidence_partial"] if source_ready else ["stock_behavior_evidence_missing"]
    identity = {
        "manifest": _evidence_source_identity(
            path=manifest_path,
            project_root=project_root,
            status="ready",
            source_date=source_date,
            generated_at=generated_text,
            cutoff_valid=True,
        ),
        "daily": _evidence_source_identity(
            path=daily_path,
            project_root=project_root,
            status="ready" if source_ready else "invalid",
            source_date=source_date,
            generated_at=generated_text,
            cutoff_valid=True,
            projected_symbol_count=len(rows),
        ),
        "eligible_symbol_count": len(eligible_symbols),
        "ready_symbol_count": ready_count,
    }
    return rows, identity, gaps, _path_label(daily_path, project_root=project_root)


def _stock_daily_snapshot_date(path: Path) -> str:
    suffix = "_stock_daily.csv"
    if not path.name.endswith(suffix):
        return ""
    raw = path.name[: -len(suffix)]
    if len(raw) != 8 or not raw.isdigit():
        return ""
    try:
        return date(int(raw[:4]), int(raw[4:6]), int(raw[6:8])).isoformat()
    except ValueError:
        return ""


def _build_price_position_row(daily_changes_pct: list[float]) -> JsonDict | None:
    if len(daily_changes_pct) != 61:
        return None
    relative_closes = [1.0]
    for daily_change_pct in daily_changes_pct[1:]:
        factor = 1.0 + daily_change_pct / 100.0
        if not math.isfinite(factor) or factor <= 0.0:
            return None
        relative_closes.append(relative_closes[-1] * factor)
    current = relative_closes[-1]
    metrics: JsonDict = {}
    for horizon in (5, 10, 20, 60):
        metrics[f"return_{horizon}d"] = round(
            current / relative_closes[-1 - horizon] - 1.0,
            10,
        )
        moving_average = sum(relative_closes[-horizon:]) / float(horizon)
        metrics[f"close_to_ma{horizon}_pct"] = round(
            current / moving_average - 1.0,
            10,
        )
    rolling_high = max(relative_closes[-60:])
    metrics["drawdown_from_60d_high"] = round(current / rolling_high - 1.0, 10)
    if any(_finite_number(value) is None for value in metrics.values()):
        return None
    return metrics


def _load_price_position_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    daily_root = (
        project_root
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "daily"
    )
    source_path = _path_label(daily_root, project_root=project_root)
    candidates = sorted(
        (
            (source_date, path)
            for path in daily_root.glob("*_stock_daily.csv")
            if (source_date := _stock_daily_snapshot_date(path))
            and source_date <= as_of_date
        ),
        key=lambda item: (item[0], item[1].as_posix()),
    )
    selected = candidates[-61:]
    cutoff_valid = (
        decision_cutoff is not None
        and bool(selected)
        and selected[-1][0] <= decision_cutoff.date().isoformat()
    )
    window_ready = (
        len(selected) == 61
        and selected[-1][0] == as_of_date
        and cutoff_valid
    )
    source_identities = [
        {
            "trade_date": source_date,
            "path": _path_label(path, project_root=project_root),
            "content_digest": _file_digest(path),
        }
        for source_date, path in selected
    ]
    content_identity_ready = window_ready and all(
        str(item.get("content_digest") or "") for item in source_identities
    )
    identity: JsonDict = {
        "status": "missing" if not window_ready else "invalid",
        "path": source_path,
        "content_digest": (
            _content_digest(source_identities) if content_identity_ready else ""
        ),
        "source_date": selected[-1][0] if selected else "",
        "source_window_start": selected[0][0] if selected else "",
        "source_window_end": selected[-1][0] if selected else "",
        "source_file_count": len(selected),
        "source_identity_semantics": "ordered_trade_date_path_sha256_v1",
        "cutoff_valid": cutoff_valid,
        "eligible_symbol_count": len(eligible_symbols),
        "ready_symbol_count": 0,
    }
    if not content_identity_ready:
        return {}, identity, ["price_position_evidence_missing"], source_path

    changes_by_symbol: dict[str, dict[str, float]] = {
        symbol: {} for symbol in eligible_symbols
    }
    last_close_by_symbol: dict[str, float] = {}
    source_ready = True
    for source_date, path in selected:
        observed_dates: set[str] = set()
        seen_symbols: set[str] = set()
        duplicate_symbols: set[str] = set()
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                fieldnames = {str(item) for item in (reader.fieldnames or [])}
                if not {"trade_date", "symbol", "close", "pct_chg"}.issubset(
                    fieldnames
                ):
                    source_ready = False
                    break
                for raw in reader:
                    row_date = str(raw.get("trade_date") or "").strip()
                    observed_dates.add(row_date)
                    symbol = str(raw.get("symbol") or "").strip()
                    if symbol not in eligible_symbols:
                        continue
                    if symbol in seen_symbols:
                        duplicate_symbols.add(symbol)
                        continue
                    seen_symbols.add(symbol)
                    change_pct = _finite_number(_csv_scalar(raw.get("pct_chg")))
                    if change_pct is not None and change_pct > -100.0:
                        changes_by_symbol[symbol][row_date] = change_pct
                    if source_date == as_of_date:
                        close = _finite_number(_csv_scalar(raw.get("close")))
                        if close is not None and close > 0.0:
                            last_close_by_symbol[symbol] = close
        except (OSError, csv.Error, UnicodeError):
            source_ready = False
            break
        if observed_dates != {source_date} or duplicate_symbols:
            source_ready = False
            break
    if not source_ready:
        identity["status"] = "invalid"
        return {}, identity, ["price_position_evidence_missing"], source_path

    source_dates = [source_date for source_date, _ in selected]
    rows: dict[str, JsonDict] = {}
    ready_symbol_count = 0
    for symbol in sorted(eligible_symbols):
        last_close = last_close_by_symbol.get(symbol)
        if last_close is None:
            continue
        row: JsonDict = {"last_close": float(last_close)}
        rows[symbol] = row
        symbol_changes = changes_by_symbol[symbol]
        if set(symbol_changes) != set(source_dates):
            continue
        projected = _build_price_position_row(
            [symbol_changes[source_date] for source_date in source_dates]
        )
        if projected is not None:
            row.update(projected)
            ready_symbol_count += 1
    identity["status"] = "ready"
    identity["ready_symbol_count"] = ready_symbol_count
    gaps = (
        []
        if ready_symbol_count == len(eligible_symbols)
        else ["price_position_evidence_partial"]
    )
    return rows, identity, gaps, source_path


def _structure_intent_exact_window(
    payload: Mapping[str, object],
    *,
    as_of_date: str,
) -> JsonDict:
    results = _dict_or_empty(payload.get("results"))
    matches = [_dict_or_empty(item) for item in _list_or_empty(results.get("windows")) if isinstance(item, Mapping) and str(item.get("trade_date") or "") == as_of_date]
    return matches[0] if len(matches) == 1 else {}


def _resolve_structure_intent_source(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
) -> tuple[Path | None, JsonDict | None]:
    history_root = project_root / "runtime_data" / "tmp" / "structure_intent_fullscope" / "structure_intent_report_history"
    candidates: list[tuple[datetime | None, Path, JsonDict]] = []
    for path in sorted(history_root.glob(f"{as_of_date}_*_structure_intent_report.json")):
        payload = _read_json_dict(path)
        if payload is None:
            continue
        generated = _parse_aware_datetime(payload.get("generated_at"))
        candidates.append((generated, path, payload))
    if not candidates:
        return None, None
    eligible = [
        item
        for item in candidates
        if item[0] is not None
        and decision_cutoff is not None
        and item[0] <= decision_cutoff
        and _structure_intent_exact_window(item[2], as_of_date=as_of_date)
    ]
    # A late report is evidence of an unavailable cutoff, not a usable fallback.
    if not eligible:
        return None, None
    pool = eligible
    _, path, payload = max(
        pool,
        key=lambda item: (
            item[0].timestamp() if item[0] is not None else float("-inf"),
            item[1].as_posix(),
        ),
    )
    return path, payload


def _load_structure_intent_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    path, payload = _resolve_structure_intent_source(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
    )
    source_path = _path_label(path, project_root=project_root) if path is not None else ""
    if payload is None:
        identity = _evidence_source_identity(
            path=path,
            project_root=project_root,
            status="missing",
        )
        return {}, identity, ["structure_intent_evidence_missing"], source_path
    generated = _parse_aware_datetime(payload.get("generated_at"))
    generated_text = generated.isoformat() if generated is not None else ""
    cutoff_valid = generated is not None and decision_cutoff is not None and generated <= decision_cutoff
    exact = _structure_intent_exact_window(payload, as_of_date=as_of_date)
    symbol_map = _dict_or_empty(exact.get("symbol_readout_map"))
    source_ready = (
        str(payload.get("status") or "") == "ready"
        and payload.get("research_only") is True
        and payload.get("facts_only") is True
        and cutoff_valid
        and str(exact.get("status") or "") == "ready"
        and str(exact.get("symbol_scope") or "") == "stock_daily_symbols"
        and bool(symbol_map)
    )
    if not source_ready:
        status = "late" if generated is not None and not cutoff_valid else "invalid"
        identity = _evidence_source_identity(
            path=path,
            project_root=project_root,
            status=status,
            source_date=str(exact.get("trade_date") or ""),
            generated_at=generated_text,
            cutoff_valid=cutoff_valid,
        )
        return {}, identity, ["structure_intent_evidence_missing"], source_path
    rows: dict[str, JsonDict] = {}
    complete_symbols: set[str] = set()
    for symbol in sorted(eligible_symbols):
        source = _dict_or_empty(symbol_map.get(symbol))
        if not source:
            continue
        scores = {field: value for field in _STRUCTURE_SCORE_FIELDS if (value := _finite_number(_dict_or_empty(source.get("structure_scores")).get(field))) is not None}
        risk_flags = [str(item) for item in _list_or_empty(source.get("risk_flags")) if isinstance(item, str)]
        missing_features = [str(item) for item in _list_or_empty(source.get("missing_required_features")) if isinstance(item, str)]
        coverage_ratio = _finite_number(source.get("coverage_ratio"))
        freshness_days = _finite_number(source.get("freshness_days"))
        projected: JsonDict = {
            "risk_flags": risk_flags,
            "row_status": str(source.get("row_status") or ""),
            "coverage_ratio_bucket": str(source.get("coverage_ratio_bucket") or ""),
            "missing_required_features": missing_features,
            "structure_scores": scores,
        }
        if coverage_ratio is not None:
            projected["coverage_ratio"] = coverage_ratio
        if freshness_days is not None:
            projected["freshness_days"] = freshness_days
        rows[symbol] = projected
        if len(scores) == len(_STRUCTURE_SCORE_FIELDS) and projected["row_status"] == "ready" and coverage_ratio is not None and freshness_days == 0.0 and not missing_features:
            complete_symbols.add(symbol)
    gaps = [] if len(complete_symbols) == len(eligible_symbols) else ["structure_intent_evidence_partial"]
    identity = _evidence_source_identity(
        path=path,
        project_root=project_root,
        status="ready",
        source_date=str(exact.get("trade_date") or ""),
        generated_at=generated_text,
        cutoff_valid=True,
        projected_symbol_count=len(rows),
    )
    identity["eligible_symbol_count"] = len(eligible_symbols)
    identity["ready_symbol_count"] = len(complete_symbols)
    return rows, identity, gaps, source_path


def _load_sector_resonance_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
) -> tuple[JsonDict, JsonDict, list[str], str]:
    path = project_root / "runtime_data" / "sector_resonance_daily_history" / f"{as_of_date}_sector_resonance_daily.json"
    payload = _read_json_dict(path)
    generated = _parse_aware_datetime(_dict_or_empty(payload).get("generated_at"))
    generated_text = generated.isoformat() if generated is not None else ""
    cutoff_valid = generated is not None and decision_cutoff is not None and generated <= decision_cutoff
    source_date = str(_dict_or_empty(payload).get("source_trade_date") or "")
    if payload is None:
        identity = _evidence_source_identity(
            path=path,
            project_root=project_root,
            status="missing",
        )
        return (
            {},
            identity,
            ["sector_evidence_missing"],
            _path_label(
                path,
                project_root=project_root,
            ),
        )
    latest = _dict_or_empty(payload.get("latest"))
    projected_values = {field: value for field in _SECTOR_RESONANCE_FIELDS if (value := _finite_number(latest.get(field))) is not None}
    source_ready = (
        str(payload.get("status") or "") == "ready"
        and payload.get("research_only") is True
        and payload.get("facts_only") is True
        and str(payload.get("as_of_date") or "") == as_of_date
        and source_date == as_of_date
        and cutoff_valid
        and len(projected_values) == len(_SECTOR_RESONANCE_FIELDS)
    )
    if not source_ready:
        status = "late" if generated is not None and not cutoff_valid else "invalid"
        identity = _evidence_source_identity(
            path=path,
            project_root=project_root,
            status=status,
            source_date=source_date,
            generated_at=generated_text,
            cutoff_valid=cutoff_valid,
        )
        return (
            {},
            identity,
            ["sector_evidence_missing"],
            _path_label(
                path,
                project_root=project_root,
            ),
        )
    projected = {
        "as_of_date": as_of_date,
        **projected_values,
    }
    identity = _evidence_source_identity(
        path=path,
        project_root=project_root,
        status="ready",
        source_date=source_date,
        generated_at=generated_text,
        cutoff_valid=True,
    )
    return projected, identity, [], _path_label(path, project_root=project_root)


def _evidence_support() -> EvidenceSupport:
    return EvidenceSupport(
        identity_for_file=_identity_for_file,
        identity_not_after=_identity_not_after,
        evidence_source_identity=_evidence_source_identity,
        path_label=_path_label,
        finite_number=_finite_number,
        csv_scalar=_csv_scalar,
        content_digest=_content_digest,
    )


def _load_funding_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    return load_funding_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
        eligible_symbols=eligible_symbols,
        support=_evidence_support(),
    )


def _load_symbol_sector_evidence(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    eligible_symbols: set[str],
) -> tuple[dict[str, JsonDict], JsonDict, list[str], str]:
    return load_symbol_sector_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
        eligible_symbols=eligible_symbols,
        support=_evidence_support(),
    )


def _build_optional_evidence_input(
    *,
    project_root: Path,
    as_of_date: str,
    execution_date: str | None,
    decision_cutoff: datetime | None,
    trader_inputs: Mapping[str, object],
) -> tuple[JsonDict, JsonDict, list[str], JsonDict]:
    eligible_symbols = {
        str(symbol) for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES for symbol in _list_or_empty(_dict_or_empty(trader_inputs.get(trader)).get("eligible_symbols")) if str(symbol).strip()
    }
    stock_rows, stock_identity, stock_gaps, stock_path = _load_stock_behavior_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
        eligible_symbols=eligible_symbols,
    )
    price_rows, price_identity, price_gaps, price_path = _load_price_position_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
        eligible_symbols=eligible_symbols,
    )
    structure_rows, structure_identity, structure_gaps, structure_path = _load_structure_intent_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
        eligible_symbols=eligible_symbols,
    )
    funding_rows, funding_identity, funding_gaps, funding_path = _load_funding_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
        eligible_symbols=eligible_symbols,
    )
    symbol_sector_rows, symbol_sector_identity, symbol_sector_gaps, symbol_sector_path = (
        _load_symbol_sector_evidence(
            project_root=project_root,
            as_of_date=as_of_date,
            decision_cutoff=decision_cutoff,
            eligible_symbols=eligible_symbols,
        )
    )
    sector, sector_identity, sector_gaps, sector_path = _load_sector_resonance_evidence(
        project_root=project_root,
        as_of_date=as_of_date,
        decision_cutoff=decision_cutoff,
    )
    event_path = project_root / DEFAULT_LEDGER_RELATIVE_PATH
    event_rows = load_relevant_events(
        ledger_path=event_path,
        symbols=eligible_symbols,
        as_of_date=as_of_date,
        observed_not_after=(
            decision_cutoff.isoformat() if decision_cutoff is not None else None
        ),
    )
    # Event scans are a premarket execution concern.  On weekends and long
    # holidays the latest local market facts may still be anchored to the
    # prior trading day, while the next execution day can be many calendar
    # days later.  Use that next execution day only for the due trigger; event
    # facts themselves remain PIT-filtered by ``as_of_date`` and the frozen
    # decision cutoff below.
    scan_reference_day = as_of_date
    execution_day = str(execution_date or "").strip()
    try:
        scan_reference_day = date.fromisoformat(execution_day).isoformat()
    except ValueError:
        pass
    scan_due = scan_is_due(
        ledger_path=event_path,
        today=date.fromisoformat(scan_reference_day),
    )
    symbols = {
        symbol: {
            **({"stock_behavior": stock_rows[symbol]} if symbol in stock_rows else {}),
            **({"price_position": price_rows[symbol]} if symbol in price_rows else {}),
            **({"structure_intent": structure_rows[symbol]} if symbol in structure_rows else {}),
            **({"funding": funding_rows[symbol]} if symbol in funding_rows else {}),
            **(
                {"sector_membership": symbol_sector_rows[symbol]}
                if symbol in symbol_sector_rows
                else {}
            ),
        }
        for symbol in sorted(eligible_symbols)
    }
    identities: JsonDict = {
        "stock_behavior": stock_identity,
        "price_position": price_identity,
        "structure_intent": structure_identity,
        "funding": funding_identity,
        "sector_membership": symbol_sector_identity,
        "sector_resonance": sector_identity,
        "event_risk": {"status": "ready" if event_rows else "no_matching_events", "scan_due": scan_due},
    }
    source_paths: JsonDict = {
        "stock_behavior": stock_path,
        "price_position": price_path,
        "structure_intent": structure_path,
        "funding": funding_path,
        "sector_membership": symbol_sector_path,
        "sector_resonance": sector_path,
        "event_risk": _path_label(event_path, project_root=project_root),
    }
    return (
        {
            "as_of_date": as_of_date,
            "sector_resonance": sector,
            "event_risk": {"status": "ready" if event_rows else "no_matching_events", "scan_due": scan_due, "events": event_rows},
            "symbols": symbols,
        },
        identities,
        sorted(
            set(
                [
                    *stock_gaps,
                    *price_gaps,
                    *structure_gaps,
                    *sector_gaps,
                    *funding_gaps,
                    *symbol_sector_gaps,
                    "external_evidence_missing",
                ]
            )
        ),
        source_paths,
    )


def _build_trader_inputs(
    *,
    plan_payload: Mapping[str, object],
    selector_snapshot: Mapping[str, object],
    account_inputs: Mapping[str, object],
    style_profiles: Mapping[str, object],
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    selector_by_trader = _dict_or_empty(selector_snapshot.get("stock_selection_by_trader"))
    per_trader_diag = _dict_or_empty(_dict_or_empty(plan_payload.get("diagnostics")).get("per_trader"))
    trader_inputs: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        selector_row = _dict_or_empty(selector_by_trader.get(trader))
        all_selected_symbols = [str(item) for item in _list_or_empty(selector_row.get("selected_symbols"))]
        all_scores = _list_or_empty(selector_row.get("scores"))
        if not all_selected_symbols or len(all_selected_symbols) != len(all_scores):
            blockers.append(f"selector_topn_invalid:{trader}")
        selected_symbols = all_selected_symbols[:20]
        scores = all_scores[:20]
        selector_topn: JsonRows = [{"symbol": symbol, "score": scores[index]} for index, symbol in enumerate(selected_symbols) if index < len(scores)]
        serving = _dict_or_empty(_dict_or_empty(per_trader_diag.get(trader)).get("rl_serving_summary"))
        raw_rows_value = serving.get("policy_raw_target_rows")
        raw_rows = raw_rows_value if isinstance(raw_rows_value, list) else []
        active_symbols = [str(item).strip() for item in _list_or_empty(serving.get("active_symbols")) if str(item).strip()]
        projected_raw: JsonRows = []
        observed_symbols: list[str] = []
        for raw_row in raw_rows:
            row = _dict_or_empty(raw_row)
            symbol = str(row.get("symbol") or "").strip()
            if (
                not symbol
                or _finite_number(row.get("rl_target_position_seat_local")) is None
            ):
                continue
            observed_symbols.append(symbol)
            projected_raw.append(_select_fields(row, _RAW_TARGET_FIELDS))
        raw_status = str(serving.get("policy_raw_target_rows_status") or "")
        if raw_status != "complete_serving_rows":
            blockers.append(f"policy_raw_target_rows_status_invalid:{trader}")
        if not projected_raw or len(projected_raw) != len(raw_rows) or len(observed_symbols) != len(set(observed_symbols)) or set(observed_symbols) != set(active_symbols):
            blockers.append(f"policy_raw_target_rows_incomplete:{trader}")
        account = _dict_or_empty(account_inputs.get(trader))
        style_profile = _dict_or_empty(style_profiles.get(trader))
        if not style_profile:
            blockers.append(f"trader_style_profile_missing:{trader}")
        holdings = [str(_dict_or_empty(item).get("symbol") or "") for item in _list_or_empty(account.get("positions"))]
        policy_raw_symbols = [
            str(row.get("symbol") or "").strip()
            for row in projected_raw
            if str(row.get("symbol") or "").strip()
        ]
        eligible_symbols = list(
            dict.fromkeys(
                [
                    *selected_symbols,
                    *[item for item in holdings if item],
                    *policy_raw_symbols,
                ]
            )
        )
        trader_inputs[str(trader)] = {
            "selector_topn": selector_topn,
            "discovery_candidates": [],
            "policy_raw_target_rows": projected_raw,
            "account": account,
            "eligible_symbols": eligible_symbols,
            "style_profile": style_profile,
        }
    return trader_inputs, blockers


def _load_stock_discovery_candidates(
    *,
    project_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    trader_inputs: Mapping[str, object],
) -> tuple[JsonDict, JsonDict, list[str], str]:
    path = project_root / "runtime_data" / "candidate_history" / f"{as_of_date}_candidate_symbols_by_trader.json"
    path_label = _path_label(path, project_root=project_root)
    file_identity = _identity_for_file(path, project_root=project_root)
    payload = _read_json_dict(path)
    reason = ""
    incomplete_factor_reasons: list[str] = []
    projected_by_trader: JsonDict = {
        str(trader): [] for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    if payload is None:
        reason = "candidate_history_missing_or_invalid"
    elif not _identity_not_after(file_identity, decision_cutoff):
        reason = "candidate_history_generated_after_decision_cutoff"
    else:
        request = _dict_or_empty(payload.get("request"))
        candidate_symbols = _dict_or_empty(payload.get("candidate_symbols_by_trader"))
        candidate_scores = _dict_or_empty(payload.get("candidate_scores_by_trader"))
        expected_traders = {str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
        if (
            str(request.get("as_of_date") or "") != as_of_date
            or str(payload.get("base_trade_date") or "") != as_of_date
            or not expected_traders.issubset(candidate_symbols)
            or not expected_traders.issubset(candidate_scores)
        ):
            reason = "candidate_history_identity_or_trader_coverage_invalid"
        else:
            for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                symbol_values = candidate_symbols.get(trader)
                score_values = candidate_scores.get(trader)
                if not isinstance(symbol_values, list) or not isinstance(score_values, list):
                    reason = f"candidate_history_rows_invalid:{trader}"
                    break
                expected_discovery_ranks = set(range(21, 29))
                if len(symbol_values) < 28:
                    short_symbols = [
                        item.strip() if isinstance(item, str) else ""
                        for item in symbol_values
                    ]
                    complete_short_pool = (
                        bool(short_symbols)
                        and all(short_symbols)
                        and len(set(short_symbols)) == len(short_symbols)
                        and len(score_values) == len(short_symbols)
                    )
                    for expected_rank, raw_short_row in enumerate(score_values, start=1):
                        short_row = _dict_or_empty(raw_short_row)
                        if (
                            expected_rank > len(short_symbols)
                            or type(short_row.get("rank")) is not int
                            or short_row.get("rank") != expected_rank
                            or str(short_row.get("symbol") or "").strip()
                            != short_symbols[expected_rank - 1]
                            or _finite_number(short_row.get("score")) is None
                        ):
                            complete_short_pool = False
                            break
                    if not complete_short_pool:
                        reason = f"candidate_history_rank_21_28_incomplete:{trader}"
                        break
                    expected_discovery_ranks = set(range(21, len(short_symbols) + 1))
                declared_symbols = {
                    str(item).strip() for item in symbol_values if str(item).strip()
                }
                trader_input = _dict_or_empty(trader_inputs.get(trader))
                excluded_symbols = {
                    str(item).strip()
                    for item in _list_or_empty(trader_input.get("eligible_symbols"))
                    if str(item).strip()
                }
                ranked_rows: dict[int, JsonDict] = {}
                seen_symbols: set[str] = set()
                for raw_row in score_values:
                    row = _dict_or_empty(raw_row)
                    raw_rank = row.get("rank")
                    if isinstance(raw_rank, bool) or not isinstance(raw_rank, int):
                        continue
                    rank = int(raw_rank)
                    if rank < 21 or rank > 28:
                        continue
                    symbol = str(row.get("symbol") or "").strip()
                    score = _finite_number(row.get("score"))
                    factors = _dict_or_empty(row.get("factors"))
                    projected_factors = {
                        field: _finite_number(factors.get(field))
                        for field in _DISCOVERY_FACTOR_FIELDS
                    }
                    if (
                        not symbol
                        or symbol not in declared_symbols
                        or symbol in seen_symbols
                        or rank in ranked_rows
                        or score is None
                    ):
                        reason = f"candidate_history_rank_21_28_invalid:{trader}"
                        break
                    seen_symbols.add(symbol)
                    # A missing factor disqualifies this candidate, not the
                    # other seats. Keep its rank for source-completeness checks.
                    if any(value is None for value in projected_factors.values()):
                        excluded_symbols.add(symbol)
                        incomplete_factor_reasons.append(
                            f"candidate_history_factors_incomplete:{trader}:{symbol}"
                        )
                    ranked_rows[rank] = {
                        "symbol": symbol,
                        "rank": rank,
                        "score": score,
                        "factors": {
                            field: float(value)
                            for field, value in projected_factors.items()
                            if value is not None
                        },
                    }
                if reason:
                    break
                if set(ranked_rows) != expected_discovery_ranks:
                    reason = f"candidate_history_rank_21_28_incomplete:{trader}"
                    break
                projected_by_trader[str(trader)] = [
                    ranked_rows[rank]
                    for rank in sorted(ranked_rows)
                    if str(ranked_rows[rank].get("symbol") or "") not in excluded_symbols
                ]

    status = (
        "missing_or_invalid" if reason
        else "partial" if incomplete_factor_reasons
        else "ready"
    )
    identity = {
        **file_identity,
        "status": status,
        "as_of_date": as_of_date,
        "validation_reason": reason or ";".join(incomplete_factor_reasons),
        "projected_count_by_trader": {
            str(trader): len(_list_or_empty(projected_by_trader.get(trader)))
            if not reason
            else 0
            for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        },
    }
    if reason:
        return (
            {
                str(trader): []
                for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            },
            identity,
            ["stock_discovery_candidates_missing_or_invalid"],
            path_label,
        )
    gaps = (
        ["stock_discovery_candidate_factors_incomplete"]
        if incomplete_factor_reasons else []
    )
    return projected_by_trader, identity, gaps, path_label


def _attach_stock_discovery_candidates(
    *,
    trader_inputs: Mapping[str, object],
    discovery_by_trader: Mapping[str, object],
) -> JsonDict:
    enriched: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        trader_input = dict(_dict_or_empty(trader_inputs.get(trader)))
        discovery_rows = [
            dict(_dict_or_empty(item))
            for item in _list_or_empty(discovery_by_trader.get(trader))
        ]
        eligible = [
            str(item).strip()
            for item in _list_or_empty(trader_input.get("eligible_symbols"))
            if str(item).strip()
        ]
        discovery_symbols = [
            str(row.get("symbol") or "").strip()
            for row in discovery_rows
            if str(row.get("symbol") or "").strip()
        ]
        trader_input["discovery_candidates"] = discovery_rows
        trader_input["eligible_symbols"] = list(
            dict.fromkeys([*eligible, *discovery_symbols])
        )
        enriched[str(trader)] = trader_input
    return enriched


def _project_watch_distribution(value: object) -> JsonDict:
    source = _dict_or_empty(value)
    return {
        key: number
        for key in _STOCK_WATCH_DISTRIBUTION_KEYS
        if (number := _finite_number(source.get(key))) is not None
    }


def _project_watch_horizon(value: object) -> JsonDict:
    source = _dict_or_empty(value)
    projected: JsonDict = {
        "status": str(source.get("status") or ""),
        "sample_count": int(_finite_number(source.get("sample_count")) or 0),
        "fallback_level": str(source.get("fallback_level") or ""),
    }
    direction = _dict_or_empty(source.get("direction"))
    projected_direction: JsonDict = {}
    for name in ("up", "flat", "down"):
        row = _dict_or_empty(direction.get(name))
        probability = _finite_number(row.get("probability_pct"))
        wilson = _list_or_empty(row.get("wilson_95_pct"))
        finite_wilson = [_finite_number(item) for item in wilson]
        if probability is not None and len(finite_wilson) == 2 and all(
            item is not None for item in finite_wilson
        ):
            projected_direction[name] = {
                "probability_pct": probability,
                "wilson_95_pct": [float(item) for item in finite_wilson if item is not None],
            }
    if projected_direction:
        projected["direction"] = projected_direction
    for field in ("fee_after_return", "mfe", "mae", "max_drawdown"):
        distribution = _project_watch_distribution(source.get(field))
        if distribution:
            projected[field] = distribution
    return projected


def _project_stock_watch_item(value: Mapping[str, object]) -> JsonDict:
    probabilities = _dict_or_empty(value.get("historical_probabilities"))
    horizons = _dict_or_empty(probabilities.get("horizons"))
    projected_horizons = {
        horizon: _project_watch_horizon(horizons.get(horizon))
        for horizon in _STOCK_WATCH_HORIZONS
        if _dict_or_empty(horizons.get(horizon))
    }
    zones = _dict_or_empty(value.get("price_zones"))
    projected_zones: JsonDict = {
        "status": str(zones.get("status") or ""),
        "zones_valid": zones.get("zones_valid") is True,
        "current_state": str(zones.get("current_state") or ""),
    }
    for field in (
        "observation_zone",
        "trial_zone",
        "confirmation_line",
        "cancellation_line",
    ):
        raw_value = zones.get(field)
        if isinstance(raw_value, list):
            numbers = [_finite_number(item) for item in raw_value]
            if numbers and all(item is not None for item in numbers):
                projected_zones[field] = [
                    float(item) for item in numbers if item is not None
                ]
        elif (number := _finite_number(raw_value)) is not None:
            projected_zones[field] = number
    touch = _dict_or_empty(zones.get("touch"))
    projected_zones["touch"] = {
        key: touch.get(key) is True for key in _STOCK_WATCH_TOUCH_KEYS
    }
    event_state = _dict_or_empty(zones.get("event_state"))
    projected_zones["event_state"] = {
        "invalidated": event_state.get("invalidated") is True,
        "reason": str(event_state.get("reason") or "") or None,
        "evidence_time": str(event_state.get("evidence_time") or "") or None,
        "source_url": str(event_state.get("source_url") or "") or None,
    }
    return {
        "status": str(value.get("status") or ""),
        "historical_probabilities": projected_horizons,
        "price_zones": projected_zones,
    }


def _load_stock_watch_candidate_evidence(
    *,
    project_root: Path,
    stock_watch_root: Path,
    as_of_date: str,
    decision_cutoff: datetime | None,
    discovery_by_trader: Mapping[str, object],
) -> tuple[JsonDict, JsonDict, list[str], JsonDict]:
    candidate_symbols = {
        str(_dict_or_empty(row).get("symbol") or "").strip()
        for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
        for row in _list_or_empty(discovery_by_trader.get(trader))
        if str(_dict_or_empty(row).get("symbol") or "").strip()
    }
    report_path = stock_watch_root / "daily" / as_of_date / "report.json"
    receipt_path = report_path.with_name("receipt.json")
    source_paths: JsonDict = {
        "report": _path_label(report_path, project_root=project_root),
        "receipt": _path_label(receipt_path, project_root=project_root),
    }
    if not candidate_symbols:
        return (
            {},
            {
                "status": "not_applicable",
                "as_of_date": as_of_date,
                "report": _identity_for_file(report_path, project_root=project_root),
                "receipt": _identity_for_file(receipt_path, project_root=project_root),
                "matched_symbols": [],
            },
            [],
            source_paths,
        )
    report = _read_json_dict(report_path)
    receipt = _read_json_dict(receipt_path)
    report_identity = _identity_for_file(report_path, project_root=project_root)
    receipt_identity = _identity_for_file(receipt_path, project_root=project_root)
    valid = (
        report is not None
        and receipt is not None
        and str(report.get("schema_version") or "") == "ai_stock_watch_report_v1"
        and str(receipt.get("schema_version") or "")
        == "ai_stock_watch_maintenance_receipt_v1"
        and str(report.get("as_of_date") or "") == as_of_date
        and str(receipt.get("as_of_date") or "") == as_of_date
        and str(receipt.get("status") or "")
        in {"completed", "completed_with_partial_evidence"}
        and receipt.get("automatic_buy") is False
        and report.get("automatic_buy") is False
        and report.get("holdings_mutual_exclusion_enforced") is True
        and str(receipt.get("report_sha256") or "")
        == str(report_identity.get("content_digest") or "")
        and _identity_not_after(report_identity, decision_cutoff)
        and _identity_not_after(receipt_identity, decision_cutoff)
    )
    if not valid or report is None:
        return (
            {},
            {
                "status": "missing_or_invalid",
                "as_of_date": as_of_date,
                "report": report_identity,
                "receipt": receipt_identity,
                "matched_symbols": [],
            },
            ["stock_watch_candidate_evidence_missing_or_invalid"],
            source_paths,
        )
    watch_symbols = {
        str(item).strip()
        for item in _list_or_empty(report.get("watch_symbols"))
        if str(item).strip()
    }
    items = report.get("items")
    rows = items if isinstance(items, list) else []
    projected: JsonDict = {}
    duplicate = False
    for raw_item in rows:
        item = _dict_or_empty(raw_item)
        symbol = str(item.get("symbol") or "").strip()
        if symbol not in candidate_symbols or symbol not in watch_symbols:
            continue
        if symbol in projected:
            duplicate = True
            break
        projected[symbol] = _project_stock_watch_item(item)
    if duplicate:
        projected = {}
    gaps = []
    if duplicate:
        gaps.append("stock_watch_candidate_evidence_missing_or_invalid")
    elif set(projected) != candidate_symbols:
        gaps.append("stock_watch_candidate_evidence_partial")
    return (
        projected,
        {
            "status": "ready" if not duplicate else "missing_or_invalid",
            "as_of_date": as_of_date,
            "report": report_identity,
            "receipt": receipt_identity,
            "matched_symbols": sorted(projected),
        },
        gaps,
        source_paths,
    )


def _attach_stock_watch_evidence(
    *,
    trader_inputs: Mapping[str, object],
    watch_by_symbol: Mapping[str, object],
) -> JsonDict:
    enriched: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        trader_input = dict(_dict_or_empty(trader_inputs.get(trader)))
        discovery_rows: JsonRows = []
        for raw_row in _list_or_empty(trader_input.get("discovery_candidates")):
            row = dict(_dict_or_empty(raw_row))
            symbol = str(row.get("symbol") or "").strip()
            watch = _dict_or_empty(watch_by_symbol.get(symbol))
            if watch:
                row["stock_watch"] = watch
            discovery_rows.append(row)
        trader_input["discovery_candidates"] = discovery_rows
        enriched[str(trader)] = trader_input
    return enriched


def _forbidden_model_input_paths(value: object, *, prefix: str = "model_input") -> list[str]:
    findings: list[str] = []
    if isinstance(value, Mapping):
        for raw_key, child in value.items():
            key = str(raw_key)
            path = f"{prefix}.{key}"
            if key.lower() in _FORBIDDEN_MODEL_INPUT_KEYS:
                findings.append(path)
            findings.extend(_forbidden_model_input_paths(child, prefix=path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            findings.extend(_forbidden_model_input_paths(child, prefix=f"{prefix}[{index}]"))
    return findings


def _unexpected_mapping_keys(
    value: object,
    *,
    allowed: frozenset[str],
    prefix: str,
) -> list[str]:
    if not isinstance(value, Mapping):
        return [f"{prefix}:expected_mapping"]
    return [f"{prefix}.{key}" for key in sorted(str(item) for item in value) if key not in allowed]


def _row_allowlist_violations(
    value: object,
    *,
    allowed: frozenset[str],
    prefix: str,
) -> list[str]:
    if not isinstance(value, list):
        return [f"{prefix}:expected_list"]
    findings: list[str] = []
    for index, row in enumerate(value):
        findings.extend(
            _unexpected_mapping_keys(
                row,
                allowed=allowed,
                prefix=f"{prefix}[{index}]",
            )
        )
    return findings


def _stock_watch_allowlist_violations(value: object, *, prefix: str) -> list[str]:
    findings = _unexpected_mapping_keys(
        value,
        allowed=_STOCK_WATCH_KEYS,
        prefix=prefix,
    )
    if not isinstance(value, Mapping):
        return findings
    horizons = value.get("historical_probabilities")
    findings.extend(
        _unexpected_mapping_keys(
            horizons,
            allowed=frozenset(_STOCK_WATCH_HORIZONS),
            prefix=f"{prefix}.historical_probabilities",
        )
    )
    if isinstance(horizons, Mapping):
        for horizon in _STOCK_WATCH_HORIZONS:
            horizon_value = horizons.get(horizon)
            if horizon_value is None:
                continue
            horizon_prefix = f"{prefix}.historical_probabilities.{horizon}"
            findings.extend(
                _unexpected_mapping_keys(
                    horizon_value,
                    allowed=_STOCK_WATCH_HORIZON_KEYS,
                    prefix=horizon_prefix,
                )
            )
            if not isinstance(horizon_value, Mapping):
                continue
            direction = horizon_value.get("direction")
            if direction is not None:
                findings.extend(
                    _unexpected_mapping_keys(
                        direction,
                        allowed=_STOCK_WATCH_DIRECTION_KEYS,
                        prefix=f"{horizon_prefix}.direction",
                    )
                )
                if isinstance(direction, Mapping):
                    for name in _STOCK_WATCH_DIRECTION_KEYS:
                        row = direction.get(name)
                        if row is not None:
                            findings.extend(
                                _unexpected_mapping_keys(
                                    row,
                                    allowed=_STOCK_WATCH_DIRECTION_VALUE_KEYS,
                                    prefix=f"{horizon_prefix}.direction.{name}",
                                )
                            )
            for field in ("fee_after_return", "mfe", "mae", "max_drawdown"):
                distribution = horizon_value.get(field)
                if distribution is not None:
                    findings.extend(
                        _unexpected_mapping_keys(
                            distribution,
                            allowed=_STOCK_WATCH_DISTRIBUTION_KEYS,
                            prefix=f"{horizon_prefix}.{field}",
                        )
                    )
    zones = value.get("price_zones")
    findings.extend(
        _unexpected_mapping_keys(
            zones,
            allowed=_STOCK_WATCH_PRICE_ZONE_KEYS,
            prefix=f"{prefix}.price_zones",
        )
    )
    if isinstance(zones, Mapping):
        findings.extend(
            _unexpected_mapping_keys(
                zones.get("touch"),
                allowed=_STOCK_WATCH_TOUCH_KEYS,
                prefix=f"{prefix}.price_zones.touch",
            )
        )
        findings.extend(
            _unexpected_mapping_keys(
                zones.get("event_state"),
                allowed=_STOCK_WATCH_EVENT_KEYS,
                prefix=f"{prefix}.price_zones.event_state",
            )
        )
    return findings


def validate_ai_model_input_allowlist(model_input: object) -> list[str]:
    """Return every path outside the explicit model-visible P1 contract."""
    findings = _unexpected_mapping_keys(
        model_input,
        allowed=_MODEL_INPUT_KEYS,
        prefix="model_input",
    )
    if not isinstance(model_input, Mapping):
        return findings

    for field, allowed in (
        ("decision_context", _DECISION_CONTEXT_KEYS),
        ("market", _MARKET_KEYS),
        ("execution_contract", _EXECUTION_CONTRACT_KEYS),
    ):
        findings.extend(
            _unexpected_mapping_keys(
                model_input.get(field),
                allowed=allowed,
                prefix=f"model_input.{field}",
            )
        )
    market = model_input.get("market")
    if isinstance(market, Mapping):
        findings.extend(
            _unexpected_mapping_keys(
                market.get("market_env"),
                allowed=frozenset(_MARKET_ENV_FIELDS),
                prefix="model_input.market.market_env",
            )
        )
        breadth = market.get("market_breadth")
        findings.extend(
            _unexpected_mapping_keys(
                breadth,
                allowed=frozenset((*_MARKET_BREADTH_FIELDS, "crosscheck")),
                prefix="model_input.market.market_breadth",
            )
        )
        if isinstance(breadth, Mapping):
            findings.extend(
                _unexpected_mapping_keys(
                    breadth.get("crosscheck"),
                    allowed=_MARKET_BREADTH_CROSSCHECK_KEYS,
                    prefix="model_input.market.market_breadth.crosscheck",
                )
            )

    execution_contract = model_input.get("execution_contract")
    if isinstance(execution_contract, Mapping):
        findings.extend(
            _unexpected_mapping_keys(
                execution_contract.get("cost_model"),
                allowed=_COST_MODEL_KEYS,
                prefix="model_input.execution_contract.cost_model",
            )
        )

    traders = model_input.get("traders")
    findings.extend(
        _unexpected_mapping_keys(
            traders,
            allowed=frozenset(str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES),
            prefix="model_input.traders",
        )
    )
    if isinstance(traders, Mapping):
        for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            trader_input = traders.get(trader)
            trader_prefix = f"model_input.traders.{trader}"
            findings.extend(
                _unexpected_mapping_keys(
                    trader_input,
                    allowed=_TRADER_INPUT_KEYS,
                    prefix=trader_prefix,
                )
            )
            if not isinstance(trader_input, Mapping):
                continue
            findings.extend(
                _row_allowlist_violations(
                    trader_input.get("selector_topn"),
                    allowed=_SELECTOR_TOPN_KEYS,
                    prefix=f"{trader_prefix}.selector_topn",
                )
            )
            discovery_candidates = trader_input.get("discovery_candidates")
            findings.extend(
                _row_allowlist_violations(
                    discovery_candidates,
                    allowed=_DISCOVERY_CANDIDATE_KEYS,
                    prefix=f"{trader_prefix}.discovery_candidates",
                )
            )
            if isinstance(discovery_candidates, list):
                for index, raw_candidate in enumerate(discovery_candidates):
                    candidate = _dict_or_empty(raw_candidate)
                    findings.extend(
                        _unexpected_mapping_keys(
                            candidate.get("factors"),
                            allowed=_DISCOVERY_FACTOR_KEYS,
                            prefix=f"{trader_prefix}.discovery_candidates[{index}].factors",
                        )
                    )
                    stock_watch = candidate.get("stock_watch")
                    if stock_watch is not None:
                        findings.extend(
                            _stock_watch_allowlist_violations(
                                stock_watch,
                                prefix=(
                                    f"{trader_prefix}.discovery_candidates[{index}].stock_watch"
                                ),
                            )
                        )
            findings.extend(
                _row_allowlist_violations(
                    trader_input.get("policy_raw_target_rows"),
                    allowed=frozenset(_RAW_TARGET_FIELDS),
                    prefix=f"{trader_prefix}.policy_raw_target_rows",
                )
            )
            findings.extend(
                _unexpected_mapping_keys(
                    trader_input.get("style_profile"),
                    allowed=_STYLE_PROFILE_KEYS,
                    prefix=f"{trader_prefix}.style_profile",
                )
            )
            account = trader_input.get("account")
            findings.extend(
                _unexpected_mapping_keys(
                    account,
                    allowed=_ACCOUNT_KEYS,
                    prefix=f"{trader_prefix}.account",
                )
            )
            if isinstance(account, Mapping):
                findings.extend(
                    _row_allowlist_violations(
                        account.get("positions"),
                        allowed=frozenset(("symbol", *_ACCOUNT_POSITION_FIELDS)),
                        prefix=f"{trader_prefix}.account.positions",
                    )
                )

    evidence = model_input.get("evidence")
    findings.extend(
        _unexpected_mapping_keys(
            evidence,
            allowed=_EVIDENCE_KEYS,
            prefix="model_input.evidence",
        )
    )
    eligible_symbols: set[str] = set()
    if isinstance(traders, Mapping):
        for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            trader_input = _dict_or_empty(traders.get(trader))
            eligible_symbols.update(str(item) for item in _list_or_empty(trader_input.get("eligible_symbols")) if str(item).strip())
    if isinstance(evidence, Mapping):
        event_risk = evidence.get("event_risk")
        if event_risk is not None:
            findings.extend(_unexpected_mapping_keys(event_risk, allowed=_EVENT_RISK_KEYS, prefix="model_input.evidence.event_risk"))
        if isinstance(event_risk, Mapping):
            events = event_risk.get("events")
            if not isinstance(events, list):
                findings.append("model_input.evidence.event_risk.events:expected_list")
            else:
                for index, event in enumerate(events):
                    findings.extend(_unexpected_mapping_keys(event, allowed=_EVENT_ROW_KEYS, prefix=f"model_input.evidence.event_risk.events[{index}]"))
        findings.extend(
            _unexpected_mapping_keys(
                evidence.get("sector_resonance"),
                allowed=_SECTOR_RESONANCE_KEYS,
                prefix="model_input.evidence.sector_resonance",
            )
        )
        symbols = evidence.get("symbols")
        if not isinstance(symbols, Mapping):
            findings.append("model_input.evidence.symbols:expected_mapping")
        else:
            for raw_symbol, symbol_value in symbols.items():
                symbol = str(raw_symbol)
                symbol_prefix = f"model_input.evidence.symbols.{symbol}"
                if symbol not in eligible_symbols:
                    findings.append(f"{symbol_prefix}:outside_eligible_universe")
                findings.extend(
                    _unexpected_mapping_keys(
                        symbol_value,
                        allowed=_SYMBOL_EVIDENCE_KEYS,
                        prefix=symbol_prefix,
                    )
                )
                if not isinstance(symbol_value, Mapping):
                    continue
                for field, allowed in (
                    ("stock_behavior", _STOCK_BEHAVIOR_KEYS),
                    ("price_position", _PRICE_POSITION_KEYS),
                ):
                    value = symbol_value.get(field)
                    if value is not None:
                        findings.extend(
                            _unexpected_mapping_keys(
                                value,
                                allowed=allowed,
                                prefix=f"{symbol_prefix}.{field}",
                            )
                        )
                structure_intent = symbol_value.get("structure_intent")
                if structure_intent is not None:
                    findings.extend(
                        _unexpected_mapping_keys(
                            structure_intent,
                            allowed=_STRUCTURE_INTENT_KEYS,
                            prefix=f"{symbol_prefix}.structure_intent",
                        )
                    )
                    if isinstance(structure_intent, Mapping):
                        findings.extend(
                            _unexpected_mapping_keys(
                                structure_intent.get("structure_scores"),
                                allowed=_STRUCTURE_SCORE_KEYS,
                                prefix=(f"{symbol_prefix}.structure_intent.structure_scores"),
                            )
                        )
                findings.extend(
                    validate_optional_symbol_evidence(symbol_value, symbol_prefix=symbol_prefix)
                )
    evidence_gaps = model_input.get("evidence_gaps")
    if not isinstance(evidence_gaps, list) or any(not isinstance(item, str) for item in evidence_gaps):
        findings.append("model_input.evidence_gaps:expected_string_list")
    findings.extend(_forbidden_model_input_paths(model_input))
    return sorted(set(findings))


def calculate_ai_input_fingerprint(
    *,
    decision_clock: Mapping[str, object],
    upstream_identity_refs: Mapping[str, object],
    model_input: Mapping[str, object],
) -> str:
    """Hash input content only; model/skill/provider policy is deliberately excluded."""
    identity_payload = {
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "decision_clock": {
            "as_of_date": decision_clock.get("as_of_date"),
            "decision_cutoff": decision_clock.get("decision_cutoff"),
            "execution_date": decision_clock.get("execution_date"),
        },
        "upstream_identity_refs": dict(upstream_identity_refs),
        "model_input": dict(model_input),
    }
    return _content_digest(identity_payload)


def _unavailable_request(*, blockers: list[str]) -> JsonDict:
    return {
        "schema_version": AI_REQUEST_SCHEMA_VERSION,
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "track_id": AI_TRACK_ID,
        "research_only": True,
        "write_performed": False,
        "status": "unavailable",
        "ai_input_fingerprint": "",
        "decision_clock": {},
        "upstream_identity_refs": {},
        "model_input": {},
        "preflight": {
            "status": "unavailable",
            "blockers": sorted(set(blockers)),
            "warnings": [],
        },
        "leakage_guard": {
            "status": "not_evaluated",
            "allowlist_version": AI_INPUT_ALLOWLIST_VERSION,
            "forbidden_paths": [],
        },
    }


def build_ai_trading_decision_request(
    *,
    as_of_date: str,
    project_root: str | Path = ".",
    formal_plan_path: str | Path | None = None,
    raw_plan_path: str | Path | None = None,
    selector_snapshot_path: str | Path | None = None,
    a_track_account_root: str | Path | None = None,
    a_track_account_snapshot_path: str | Path | None = None,
    market_breadth_path: str | Path | None = None,
    stock_watch_root: str | Path | None = None,
    calendar_service: TradingCalendarLike | None = None,
    account_snapshot_validator: AccountSnapshotValidatorLike | None = None,
) -> JsonDict:
    """Build one deterministic, no-write P0 compact request."""
    root = Path(project_root)
    resolved_stock_watch_root = resolve_ai_stock_watch_root(
        project_root=root,
        watch_root=stock_watch_root,
    )
    formal_plan_file = _project_path(
        formal_plan_path or f"reports/trader_plans/{as_of_date}/trading_plan_final.json",
        project_root=root,
    )
    raw_plan_file = _project_path(raw_plan_path, project_root=root)
    selector_file = _project_path(
        selector_snapshot_path or f"runtime_data/stock_selection_history/{as_of_date}_stock_selection_by_trader.json",
        project_root=root,
    )
    account_root = _project_path(a_track_account_root, project_root=root)
    account_file = _project_path(a_track_account_snapshot_path, project_root=root)
    formal_plan_payload = _read_json_dict(formal_plan_file) if formal_plan_file is not None else None
    raw_plan_payload = _read_json_dict(raw_plan_file) if raw_plan_file is not None else None
    selector_snapshot = _read_json_dict(selector_file) if selector_file is not None else None
    account_snapshot = _read_json_dict(account_file) if account_file is not None else None
    blockers: list[str] = []
    if formal_plan_file is None or formal_plan_payload is None:
        blockers.append("formal_plan_missing_or_invalid")
    if raw_plan_file is None:
        blockers.append("a_track_raw_source_missing")
    elif raw_plan_payload is None:
        blockers.append("a_track_raw_plan_missing_or_invalid")
    if selector_file is None or selector_snapshot is None:
        blockers.append("canonical_selector_snapshot_missing_or_invalid")
    if account_root is None:
        blockers.append("a_track_account_root_missing")
    if account_file is None or account_snapshot is None:
        blockers.append("a_track_account_snapshot_missing_or_invalid")
    if (
        blockers
        or formal_plan_file is None
        or raw_plan_file is None
        or selector_file is None
        or account_root is None
        or account_file is None
        or formal_plan_payload is None
        or raw_plan_payload is None
        or selector_snapshot is None
        or account_snapshot is None
    ):
        return _unavailable_request(blockers=blockers)
    try:
        if raw_plan_file.resolve(strict=False) == formal_plan_file.resolve(strict=False):
            blockers.append("a_track_raw_plan_must_not_be_formal_plan")
    except (OSError, RuntimeError):
        blockers.append("a_track_raw_plan_path_unresolvable")

    decision_clock = resolve_ai_decision_clock(
        plan_payload=formal_plan_payload,
        selector_snapshot=selector_snapshot,
        calendar_service=calendar_service,
    )
    blockers.extend(str(item) for item in _list_or_empty(decision_clock.get("blockers")))
    if str(decision_clock.get("as_of_date") or "") != str(as_of_date):
        blockers.append("requested_as_of_date_mismatch")
    plan_metadata = _dict_or_empty(formal_plan_payload.get("plan_metadata"))
    if str(plan_metadata.get("plan_type") or "") != "official":
        blockers.append("formal_plan_type_not_official")
    formal_plan_content_digest = _file_digest(formal_plan_file)
    cutoff = _parse_aware_datetime(decision_clock.get("decision_cutoff"))
    resolved_breadth_path = _project_path(market_breadth_path, project_root=root)
    if resolved_breadth_path is None:
        resolved_breadth_path = _resolve_market_breadth_path(
            as_of_date=as_of_date,
            decision_cutoff=cutoff,
            project_root=root,
        )
    breadth_payload = _read_json_dict(resolved_breadth_path) if resolved_breadth_path is not None else None
    if breadth_payload is None:
        blockers.append("market_breadth_source_missing_or_invalid")
        breadth_payload = {}

    selector_refs, selector_blockers = _build_selector_identity_refs(
        selector_snapshot=selector_snapshot,
        selector_path=selector_file,
        project_root=root,
    )
    rl_refs, style_profiles, rl_blockers = _build_rl_identity_refs(
        plan_payload=raw_plan_payload,
        project_root=root,
    )
    account_inputs, account_ref, account_blockers = _build_account_input(
        account_snapshot=account_snapshot,
        account_snapshot_path=account_file,
        account_root=account_root,
        project_root=root,
        as_of_date=as_of_date,
        validator=account_snapshot_validator,
    )
    raw_plan_blockers = _validate_a_track_raw_plan(
        raw_plan_payload=raw_plan_payload,
        decision_clock=decision_clock,
        account_identity=account_ref,
        formal_plan_content_digest=formal_plan_content_digest,
    )
    execution_contract, execution_blockers = _build_execution_contract(plan_payload=raw_plan_payload)
    market_input, market_blockers = _build_market_input(
        plan_payload=raw_plan_payload,
        breadth_payload=breadth_payload,
        as_of_date=as_of_date,
        decision_cutoff=cutoff,
    )
    trader_inputs, trader_blockers = _build_trader_inputs(
        plan_payload=raw_plan_payload,
        selector_snapshot=selector_snapshot,
        account_inputs=account_inputs,
        style_profiles=style_profiles,
    )
    discovery_by_trader, discovery_ref, discovery_gaps, discovery_source_path = (
        _load_stock_discovery_candidates(
            project_root=root,
            as_of_date=as_of_date,
            decision_cutoff=cutoff,
            trader_inputs=trader_inputs,
        )
    )
    trader_inputs = _attach_stock_discovery_candidates(
        trader_inputs=trader_inputs,
        discovery_by_trader=discovery_by_trader,
    )
    watch_by_symbol, watch_ref, watch_gaps, watch_source_paths = (
        _load_stock_watch_candidate_evidence(
            project_root=root,
            stock_watch_root=resolved_stock_watch_root,
            as_of_date=as_of_date,
            decision_cutoff=cutoff,
            discovery_by_trader=discovery_by_trader,
        )
    )
    trader_inputs = _attach_stock_watch_evidence(
        trader_inputs=trader_inputs,
        watch_by_symbol=watch_by_symbol,
    )
    evidence_input, evidence_refs, evidence_gaps, evidence_source_paths = _build_optional_evidence_input(
        project_root=root,
        as_of_date=as_of_date,
        execution_date=str(decision_clock.get("execution_date") or "").strip(),
        decision_cutoff=cutoff,
        trader_inputs=trader_inputs,
    )
    blockers.extend(
        [
            *selector_blockers,
            *rl_blockers,
            *account_blockers,
            *raw_plan_blockers,
            *execution_blockers,
            *market_blockers,
            *trader_blockers,
        ]
    )

    upstream_refs = {
        "formal_plan_content_digest": formal_plan_content_digest,
        "selector": selector_refs,
        "rl_serving": rl_refs,
        "account_state": account_ref,
        "a_track_raw_plan_content_digest": _file_digest(raw_plan_file),
        "execution_contract_digest": _content_digest(execution_contract),
        "market_env_content_digest": _content_digest(market_input.get("market_env")),
        "market_breadth_content_digest": _content_digest(market_input.get("market_breadth")),
        "stock_discovery_candidates": discovery_ref,
        "stock_watch_candidate_evidence": watch_ref,
        "evidence_sources": evidence_refs,
    }
    model_input = {
        "decision_context": {
            "as_of_date": decision_clock.get("as_of_date"),
            "decision_cutoff": decision_clock.get("decision_cutoff"),
            "execution_date": decision_clock.get("execution_date"),
        },
        "market": market_input,
        "execution_contract": execution_contract,
        "traders": trader_inputs,
        "evidence": evidence_input,
        "evidence_gaps": sorted(
            set([*discovery_gaps, *watch_gaps, *evidence_gaps])
        ),
    }
    forbidden_paths = validate_ai_model_input_allowlist(model_input)
    if forbidden_paths:
        blockers.append("model_input_allowlist_violation")
    unique_blockers = sorted(set(blockers))
    ready = not unique_blockers
    fingerprint = (
        calculate_ai_input_fingerprint(
            decision_clock=decision_clock,
            upstream_identity_refs=upstream_refs,
            model_input=model_input,
        )
        if ready
        else ""
    )
    return {
        "schema_version": AI_REQUEST_SCHEMA_VERSION,
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "track_id": AI_TRACK_ID,
        "research_only": True,
        "write_performed": False,
        "status": "ready" if ready else "unavailable",
        "ai_input_fingerprint": fingerprint,
        "decision_clock": decision_clock,
        "upstream_identity_refs": upstream_refs,
        "model_input": model_input if ready else {},
        "preflight": {
            "status": "ready" if ready else "unavailable",
            "blockers": unique_blockers,
            "warnings": sorted(
                set([*discovery_gaps, *watch_gaps, *evidence_gaps])
            ),
        },
        "leakage_guard": {
            "status": "passed" if not forbidden_paths else "failed",
            "allowlist_version": AI_INPUT_ALLOWLIST_VERSION,
            "forbidden_paths": forbidden_paths,
        },
        "source_paths": {
            "formal_plan": _path_label(formal_plan_file, project_root=root),
            "a_track_raw_plan": _path_label(raw_plan_file, project_root=root),
            "selector_snapshot": _path_label(selector_file, project_root=root),
            "a_track_account_root": _path_label(account_root, project_root=root),
            "a_track_account_snapshot": _path_label(account_file, project_root=root),
            "market_breadth": (_path_label(resolved_breadth_path, project_root=root) if resolved_breadth_path is not None else ""),
            "stock_discovery_candidates": discovery_source_path,
            "stock_watch_candidate_evidence": watch_source_paths,
            "evidence": evidence_source_paths,
        },
    }


__all__ = [
    "AI_INPUT_ALLOWLIST_VERSION",
    "AI_INPUT_SCHEMA_VERSION",
    "AI_REQUEST_SCHEMA_VERSION",
    "build_ai_trading_decision_account_input",
    "build_ai_trading_decision_request",
    "calculate_ai_input_fingerprint",
    "resolve_ai_decision_clock",
    "validate_ai_model_input_allowlist",
]
