"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py
文件名：trading_plan_generation_service_arbitration_weights.py
文件职责：
- 从 trading_plan_generation_service.py 拆分：Phase B2 离线评估权重读取/归一化/平滑/持久化，以及等权 fallback 逻辑；
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

from share.contracts.evaluation_contracts import (
    FORMAL_CURRENT_ORDER_REPLAY_MODE,
    POLICY_RAW_ORDER_REPLAY_MODE,
)
from share.utils.utc_time import utc_now
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS

ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    json.JSONDecodeError,
)

JsonDict = dict[str, object]
FORMAL_CURRENT_EXECUTION_SEMANTICS = NAMED_SEAT_EXECUTION_SEMANTICS
FORMAL_CURRENT_TARGET_SOURCE = "formal_current"
POLICY_RAW_TARGET_SOURCE = "policy_raw_seat_local"


def _current_research_fair25d_request_fingerprint(*, request: Mapping[str, object]) -> str | None:
    """Rebuild the replay fingerprint from the live selector and RL incumbent registry."""
    try:
        # Import lazily: the replay service depends on the public plan-generation
        # entrypoint that imports this module.
        from zservices.trading.production_aligned_replay_service import (
            _build_current_incumbents_snapshot,
            build_request_fingerprint,
        )

        requested_traders = request.get("trader_types")
        trader_list = [str(item) for item in requested_traders] if isinstance(requested_traders, list) else []
        if not trader_list:
            return None
        snapshot = _build_current_incumbents_snapshot(trader_types=trader_list)
        return build_request_fingerprint(
            request_payload=request,
            current_incumbents_snapshot=snapshot,
        )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
        return None


class _OfflineEvalWeightConfigLike(Protocol):
    @property
    def enable_offline_eval_weights(self) -> bool: ...

    @property
    def offline_eval_report_path(self) -> str: ...

    @property
    def offline_eval_horizon(self) -> int: ...

    @property
    def offline_eval_max_staleness_trading_days(self) -> int: ...

    @property
    def offline_eval_min_evidence_quality(self) -> float: ...

    @property
    def offline_eval_min_data_quality(self) -> float: ...

    @property
    def offline_eval_min_plan_coverage(self) -> float: ...

    @property
    def offline_eval_max_low_quality_traders(self) -> int: ...

    @property
    def offline_eval_weight_ema_alpha(self) -> float: ...

    @property
    def offline_eval_weight_max_delta_per_update(self) -> float: ...


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return dict(value)


def _has_current_formal_execution_semantics(value: object) -> bool:
    candidate = _dict_or_empty(value)
    return (
        str(candidate.get("replay_mode") or "").strip() == FORMAL_CURRENT_ORDER_REPLAY_MODE
        and str(candidate.get("execution_semantics") or "").strip()
        == FORMAL_CURRENT_EXECUTION_SEMANTICS
    )


def _has_expected_order_execution_semantics(
    value: object,
    *,
    evaluation_target_source: str,
) -> bool:
    candidate = _dict_or_empty(value)
    expected_replay_mode = (
        POLICY_RAW_ORDER_REPLAY_MODE
        if str(evaluation_target_source).strip().lower() == POLICY_RAW_TARGET_SOURCE
        else FORMAL_CURRENT_ORDER_REPLAY_MODE
    )
    return (
        str(candidate.get("replay_mode") or "").strip() == expected_replay_mode
        and str(candidate.get("execution_semantics") or "").strip()
        == FORMAL_CURRENT_EXECUTION_SEMANTICS
    )


def _as_yyyymmdd(v: object) -> str:
    """Best-effort: normalize date-like value into YYYYMMDD (facts-only helper)."""
    try:
        s = str(v or "").strip()
        if not s:
            return ""
        # Accept YYYY-MM-DD / ISO datetime; keep date part only.
        return s[:10].replace("-", "")
    except (TypeError, ValueError):
        return ""


def _int_or_default(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _read_json_dict_readonly(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return _dict_or_empty(payload) if isinstance(payload, dict) else None
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
        return None


def validate_research_fair25d_plan_contracts(
    *,
    plan_root: Path,
    trader_types: list[str],
    horizon: int,
    window_end: str,
    require_seat_position_scale: bool = False,
) -> JsonDict:
    """Validate the durable plan facts required to reuse a fair25d research window.

    This is deliberately narrower than ``TradingPlanArtifact.validate_minimal``.
    A fair25d window is historical evidence, so it must not become unusable merely
    because a later live-plan/UI contract adds an explanatory field.  Financial
    evidence, coverage and replay-mode checks remain enforced by the paired
    replay/offline-eval readers.
    """
    required_days = max(1, int(horizon))
    window_end_ymd = _as_yyyymmdd(window_end)
    if not plan_root.is_dir():
        return {"status": "rejected", "reason": "research_plan_root_missing"}
    try:
        plan_days = sorted(
            day.name
            for day in plan_root.iterdir()
            if day.is_dir()
            and len(day.name) == 10
            and _as_yyyymmdd(day.name)
            and (not window_end_ymd or _as_yyyymmdd(day.name) <= window_end_ymd)
        )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        return {"status": "rejected", "reason": f"research_plan_contract_read_error:{type(exc).__name__}"}
    selected_days = plan_days[-required_days:]
    if len(selected_days) != required_days:
        return {
            "status": "rejected",
            "reason": "research_plan_contract_days_insufficient",
            "expected_days": int(required_days),
            "found_days": int(len(selected_days)),
        }

    issue_counts: Counter[str] = Counter()
    invalid_plan_count = 0
    for day in selected_days:
        for trader_type in trader_types:
            plan_path = plan_root / day / f"trading_plan_{trader_type}.json"
            try:
                payload = json.loads(plan_path.read_text(encoding="utf-8"))
                issues = _validate_research_fair25d_plan_payload(
                    payload=payload,
                    expected_day=day,
                    expected_trader_type=trader_type,
                    require_seat_position_scale=bool(require_seat_position_scale),
                )
            except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
                issues = [f"plan_contract_read_error:{type(exc).__name__}"]
            if issues:
                invalid_plan_count += 1
                issue_counts.update(str(issue) for issue in issues)
    expected_plan_count = int(len(selected_days) * len(trader_types))
    if invalid_plan_count:
        return {
            "status": "rejected",
            "reason": "research_plan_contract_invalid",
            "expected_plan_count": expected_plan_count,
            "invalid_plan_count": int(invalid_plan_count),
            "issue_counts": dict(issue_counts),
        }
    return {
        "status": "ok",
        "expected_plan_count": expected_plan_count,
        "validated_plan_count": expected_plan_count,
    }


def _has_effective_fair25d_evidence(*, results: Mapping[str, object], trader_types: list[str]) -> bool:
    for trader_type in trader_types:
        row = _dict_or_empty(results.get(f"{trader_type}__25"))
        gate = _dict_or_empty(row.get("effective_25d_evidence"))
        if str(gate.get("status") or "").strip().lower() != "ok":
            return False
    return bool(trader_types)


def has_required_rolling_account_evidence(
    *,
    rolling_account: Mapping[str, object],
    required_execution_days: int,
) -> bool:
    """Accept a resumed research replay only when its persisted account timeline is complete."""
    if str(rolling_account.get("status") or "").strip().lower() != "ok":
        return False
    if _int_or_default(rolling_account.get("execution_day_count")) >= int(required_execution_days):
        return True

    account_root_text = str(rolling_account.get("account_snapshot_root") or "").strip()
    if not account_root_text:
        return False
    account_root = Path(account_root_text)
    history_dir = (
        account_root
        if account_root.name == "account_snapshot_history"
        else account_root / "account_snapshot_history"
    )
    try:
        valid_snapshot_count = sum(
            1
            for snapshot_path in history_dir.glob("*_account_snapshot.json")
            if str(_read_json_dict_readonly(snapshot_path).get("status") or "").strip().lower() == "ok"
        )
    except (OSError, ValueError):
        return False
    return valid_snapshot_count >= int(required_execution_days) + 1


def resolve_current_research_fair25d_evidence(
    *,
    as_of_date: str,
    trader_types: list[str],
    evaluation_target_source: str,
    horizon: int = 25,
    primary_reason: str = "",
) -> JsonDict:
    """Resolve a fingerprinted current-incumbents fair25d evidence channel.

    Formal-current remains the production-weight/downstream channel. Policy RAW is
    the current champion capability readout. Both reuse the same replay engine and
    identity checks, but callers must choose the business semantic explicitly.
    """
    target_source = str(evaluation_target_source or "").strip().lower()
    if target_source not in {FORMAL_CURRENT_TARGET_SOURCE, POLICY_RAW_TARGET_SOURCE}:
        return {
            "status": "rejected",
            "reason": "research_fair25d_evaluation_target_source_unsupported",
            "evaluation_target_source": target_source,
        }
    runtime_root = Path("runtime_data")
    if not runtime_root.exists():
        return {"status": "missing", "reason": "research_fair25d_runtime_missing"}

    candidate_mtimes: dict[Path, float] = {}
    patterns = (
        (
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*_200kacct.json",
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*.json",
        )
        if target_source == POLICY_RAW_TARGET_SOURCE
        else (
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json",
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*.json",
        )
    )
    for pattern in patterns:
        try:
            for item in runtime_root.glob(pattern):
                candidate_mtimes[item] = item.stat().st_mtime
        except (OSError, ValueError):
            continue

    as_of_ymd = _as_yyyymmdd(as_of_date)
    first_rejection: JsonDict | None = None
    for runtime_path in sorted(candidate_mtimes, key=lambda item: candidate_mtimes[item], reverse=True):
        runtime_payload = _read_json_dict_readonly(runtime_path)
        if not runtime_payload:
            continue
        if str(runtime_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
            continue
        if str(runtime_payload.get("phase") or "").strip().lower() not in {"finished", "done", ""}:
            continue
        request = _dict_or_empty(runtime_payload.get("request"))
        request_target_source = str(
            request.get("evaluation_target_source") or FORMAL_CURRENT_TARGET_SOURCE
        ).strip().lower()
        if request_target_source != target_source:
            continue
        if str(runtime_payload.get("alignment_mode") or request.get("alignment_mode") or "").strip() != "formal-current":
            continue
        if str(request.get("evaluation_seat_allocation_mode") or "").strip() != "equal_seat":
            continue
        if str(request.get("replay_mode") or "").strip() != "rebuild_all_with_current_incumbents":
            continue
        horizons = request.get("horizons")
        if not isinstance(horizons, list) or int(horizon) not in [
            _int_or_default(item, -1) for item in horizons
        ]:
            continue
        account_root = str(request.get("account_snapshot_root") or "").replace("\\", "/")
        if "200000" not in account_root and "200kacct" not in runtime_path.name:
            continue
        recorded_fingerprint = str(runtime_payload.get("request_fingerprint") or "").strip()
        expected_fingerprint = _current_research_fair25d_request_fingerprint(request=request)
        if not recorded_fingerprint or not expected_fingerprint or recorded_fingerprint != expected_fingerprint:
            if first_rejection is None:
                first_rejection = {
                    "status": "rejected",
                    "reason": "research_fair25d_current_incumbents_fingerprint_mismatch",
                    "runtime_path": runtime_path.as_posix(),
                }
            continue
        try:
            from zservices.trading.team_gate_long_window_compare_service import (
                validate_stock_selection_snapshot_time_alignment,
            )

            candidate_alignment = validate_stock_selection_snapshot_time_alignment(
                snapshot_root=Path(str(request.get("snapshot_root") or ""))
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
            candidate_alignment = {
                "status": "rejected",
                "reason": f"candidate_pool_time_alignment_read_error:{type(exc).__name__}",
            }
        if str(candidate_alignment.get("status") or "") != "ok":
            continue
        replay_path = Path(str(runtime_payload.get("report_last_path") or ""))
        replay_payload = _read_json_dict_readonly(replay_path)
        if not replay_payload or str(replay_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
            continue
        replay_results = _dict_or_empty(replay_payload.get("results"))
        qualification = _dict_or_empty(replay_results.get("fairness_window_qualification"))
        identity = _dict_or_empty(replay_results.get("current_incumbents_plan_alignment"))
        if (
            str(qualification.get("status") or "") != "ok"
            or not bool(qualification.get("can_be_used_for_replace_decision"))
            or str(identity.get("status") or "") != "ok"
            or not bool(identity.get("can_be_used_for_replace_decision"))
        ):
            continue
        rolling_account = _dict_or_empty(_dict_or_empty(replay_results.get("backfill")).get("rolling_research_account"))
        if not has_required_rolling_account_evidence(
            rolling_account=rolling_account,
            required_execution_days=max(0, int(horizon) - 1),
        ):
            continue
        raw_items = _dict_or_empty(replay_results.get("offline_eval_replay")).get("items")
        items = list(raw_items) if isinstance(raw_items, list) else []
        effective_plan_root = str(replay_results.get("effective_plan_root") or "").strip()
        if not effective_plan_root:
            continue
        for item in reversed(items):
            row = _dict_or_empty(item)
            if str(row.get("status") or "").strip().lower() not in {"ok", "success"}:
                continue
            window_end = str(row.get("window_end") or "").strip()
            if as_of_ymd and _as_yyyymmdd(window_end) > as_of_ymd:
                continue
            artifacts = _dict_or_empty(row.get("artifacts"))
            report_path = Path(str(artifacts.get("history") or artifacts.get("research_snapshot") or ""))
            report_payload = _read_json_dict_readonly(report_path)
            results = _dict_or_empty(report_payload.get("results") if report_payload else None)
            if not _has_effective_fair25d_evidence(results=results, trader_types=trader_types):
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_effective_25d_evidence_insufficient",
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": report_path.as_posix(),
                    }
                continue
            if not report_payload or any(
                not _has_expected_order_execution_semantics(
                    _dict_or_empty(results.get(f"{trader}__{int(horizon)}")).get("candidate"),
                    evaluation_target_source=target_source,
                )
                for trader in trader_types
            ):
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_execution_semantics_stale",
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": report_path.as_posix(),
                    }
                continue
            plan_contract = validate_research_fair25d_plan_contracts(
                plan_root=Path(effective_plan_root),
                trader_types=list(trader_types),
                horizon=int(horizon),
                window_end=window_end,
                require_seat_position_scale=True,
            )
            if str(plan_contract.get("status") or "") != "ok":
                continue
            return {
                "status": "ok",
                "primary_reason": str(primary_reason),
                "runtime_path": runtime_path.as_posix(),
                "replay_last_path": replay_path.as_posix(),
                "offline_eval_report_path": report_path.as_posix(),
                "window_end": window_end,
                "alignment_mode": "formal-current",
                "evaluation_target_source": target_source,
                "account_snapshot_root": str(rolling_account.get("account_snapshot_root") or account_root),
                "rolling_execution_day_count": _int_or_default(rolling_account.get("execution_day_count")),
                "replay_mode": (
                    POLICY_RAW_ORDER_REPLAY_MODE
                    if target_source == POLICY_RAW_TARGET_SOURCE
                    else FORMAL_CURRENT_ORDER_REPLAY_MODE
                ),
                "execution_semantics": FORMAL_CURRENT_EXECUTION_SEMANTICS,
                "plan_contract": plan_contract,
                "request_fingerprint": recorded_fingerprint,
            }
    missing_reason = (
        "research_current_incumbents_policy_raw_fair25d_missing"
        if target_source == POLICY_RAW_TARGET_SOURCE
        else "research_current_incumbents_fair25d_missing"
    )
    return first_rejection or {
        "status": "missing",
        "reason": missing_reason,
        "evaluation_target_source": target_source,
    }


def _validate_research_fair25d_plan_payload(
    *,
    payload: object,
    expected_day: str,
    expected_trader_type: str,
    require_seat_position_scale: bool = False,
) -> list[str]:
    """Check only immutable plan identity and replayable order/signal containers."""
    if not isinstance(payload, Mapping):
        return ["plan_payload_missing_or_invalid"]

    issues: list[str] = []
    metadata = payload.get("plan_metadata")
    if not isinstance(metadata, Mapping):
        return ["missing_plan_metadata"]
    if str(metadata.get("as_of_date") or "") != expected_day:
        issues.append("plan_metadata_as_of_date_mismatch")
    if str(metadata.get("trader_type") or "") != expected_trader_type:
        issues.append("plan_metadata_trader_type_mismatch")
    if not str(metadata.get("generator_id") or "").strip():
        issues.append("plan_metadata_missing:generator_id")

    trading_plan = payload.get("trading_plan")
    if not isinstance(trading_plan, Mapping):
        issues.append("trading_plan_not_dict")
    else:
        if "status" not in trading_plan:
            issues.append("trading_plan_missing:status")
        if not isinstance(trading_plan.get("orders"), list):
            issues.append("trading_plan_orders_not_list")

    signals = payload.get("signals")
    if not isinstance(signals, list):
        issues.append("signals_not_list")
    else:
        for index, signal in enumerate(signals):
            if not isinstance(signal, Mapping):
                issues.append(f"signals_row_not_dict:{index}")
                continue
            if not str(signal.get("symbol") or "").strip():
                issues.append(f"signals_missing:symbol:{index}")
            if "target_position" not in signal:
                issues.append(f"signals_missing:target_position:{index}")
            if require_seat_position_scale:
                if "rl_target_position_seat_local" not in signal:
                    issues.append(f"signals_missing:rl_target_position_seat_local:{index}")
                scale = signal.get("seat_to_account_position_scale")
                if not isinstance(scale, (int, float)) or not 0.0 < float(scale) <= 1.0:
                    issues.append(f"signals_invalid:seat_to_account_position_scale:{index}")
    return issues


def _load_trader_weights_from_offline_eval(
    *,
    cfg: _OfflineEvalWeightConfigLike,
    trader_types: list[str],
    as_of_date: str,
    market_env_trader_suggestions: Mapping[str, object] | None = None,
    _allow_research_fair25d_fallback: bool = True,
    _evidence_source: str = "production_fair25d",
    _source_meta: Mapping[str, object] | None = None,
    _persist_blocked_equal_fallback: bool = True,
) -> tuple[dict[str, float], JsonDict]:
    """Phase B2: derive per-trader weights from offline evaluation SSOT (local only).

    Minimal rule:
    - Prefer horizon=cfg.offline_eval_horizon if available.
    - Use each trader's own recent fair-window return/drawdown as the main cross-trader signal.
    - Treat equal_weight as manual diagnostic only; it must not drive money-facing weights.
    - Always return deterministic, normalized weights (no silent "equal-weight orders" fallback).
    """
    out_diag: JsonDict = {
        "enabled": bool(cfg.enable_offline_eval_weights),
        "report_path": str(cfg.offline_eval_report_path),
        "horizon": int(cfg.offline_eval_horizon),
        "as_of_date": str(as_of_date),
        "max_staleness_trading_days": int(cfg.offline_eval_max_staleness_trading_days),
        "smoothing": {
            "ema_alpha": float(cfg.offline_eval_weight_ema_alpha),
            "max_delta_per_update": float(cfg.offline_eval_weight_max_delta_per_update),
        },
        "weights": {},
        "raw": {},
        "evidence_source": str(_evidence_source or "production_fair25d"),
    }
    if isinstance(_source_meta, dict) and _source_meta:
        out_diag["evidence_source_meta"] = dict(_source_meta)
    if str(getattr(cfg, "evaluation_seat_allocation_mode", "production") or "production") == "equal_seat":
        seat_count = int(len(trader_types))
        weights = {str(trader): 1.0 / float(seat_count) for trader in trader_types} if seat_count else {}
        out_diag.update(
            {
                "mode": "research_equal_seat",
                "reason": "research_fair25d_fixed_equal_seat",
                "weights": dict(weights),
                "evaluation_seat_allocation_mode": "equal_seat",
                "persisted": False,
            }
        )
        return weights, out_diag
    seat_count = int(len(trader_types))
    weights = (
        {str(trader): 1.0 / float(seat_count) for trader in trader_types}
        if seat_count
        else {}
    )
    out_diag.update(
        {
            "mode": "production_equal_seat",
            "reason": "production_fixed_equal_seat",
            "weights": dict(weights),
            "persisted": False,
            "production_budget_version": "production_equal_seat_budget_v1",
        }
    )
    return weights, out_diag

    # Historical dynamic-weight derivation remains below only until its explicit
    # research consumers are migrated. It is unreachable from production.
    if not cfg.enable_offline_eval_weights:
        out_diag["mode"] = "disabled"
        return {}, out_diag

    try:
        preferred_h = int(cfg.offline_eval_horizon)
    except (TypeError, ValueError):
        preferred_h = 25

    # ---- Arbitration weights SSOT (facts-only) ----
    #
    # Why we need a separate SSOT:
    # - Offline-eval can be missing or stale (weekly job failure / data gap).
    # - We persist only evidence-backed formal weights; missing/stale/low-quality evidence
    #   uses same-run equal-weight fallback and must not overwrite this SSOT.
    weights_last_override = str(getattr(cfg, "arbitration_weights_last_path_override", "") or "").strip()
    weights_history_override = str(getattr(cfg, "arbitration_weights_history_dir_override", "") or "").strip()
    WEIGHTS_LAST = Path(weights_last_override) if weights_last_override else Path("runtime_data") / "trading_plan_arbitration_weights_last.json"
    WEIGHTS_HIST_DIR = (
        Path(weights_history_override)
        if weights_history_override
        else Path("runtime_data") / "trading_plan_arbitration_weights_history"
    )

    def _safe_read_json_dict(path: Path) -> JsonDict | None:
        try:
            if not path.exists():
                return None
            obj = json.loads(path.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else None
        except (OSError, json.JSONDecodeError):
            return None

    def _atomic_write_json(path: Path, payload: Mapping[str, object]) -> None:
        # Keep this best-effort and local-only. Atomic write reduces partial/corrupt SSOT risk.
        try:
            from zinfra.utils.atomic_file_writer import AtomicFileWriter

            path.parent.mkdir(parents=True, exist_ok=True)
            AtomicFileWriter.write_text(
                path,
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                backup=False,
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _now_utc_iso() -> str:
        return utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")

    def _load_last_weights() -> JsonDict | None:
        return _safe_read_json_dict(WEIGHTS_LAST)

    def _normalize_weights_for_traders(
        weights_raw: Mapping[str, object] | None,
        *,
        traders: list[str],
    ) -> dict[str, float]:
        base: dict[str, float] = {}
        for tr in traders:
            try:
                raw_weight = (weights_raw or {}).get(str(tr), 0.0)
                if not isinstance(raw_weight, (str, int, float)):
                    raw_weight = 0.0
                base[str(tr)] = float(raw_weight or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                base[str(tr)] = 0.0
        total = float(sum(base.values()))
        if total <= 0.0:
            n = int(len(traders))
            if n <= 0:
                return {}
            return {str(tr): 1.0 / float(n) for tr in traders}
        return {k: float(v) / total for k, v in base.items()}

    def _apply_market_env_weight_policy(
        weights_in: dict[str, float],
        *,
        trader_types2: list[str],
        env_key: str | None,
        market_env_trader_suggestions2: Mapping[str, object] | None,
    ) -> tuple[dict[str, float], JsonDict]:
        """Retired MarketEnv->trader policy hook; Team Gate weights are fair25d-only."""
        mode_raw = str(getattr(cfg, "market_env_weight_policy_mode", "off") or "off").lower().strip()
        requested_mode = mode_raw if mode_raw in {"off", "shadow", "apply"} else "off"
        diag: JsonDict = {
            "mode": "off",
            "requested_mode": requested_mode,
            "env_key": str(env_key or "") or "unknown",
            "status": "retired",
            "reason": "market_env_trader_weight_policy_retired_fair25d_only",
            "policy_path": "",
            "producer_status": "deleted",
            "fair25d_only": True,
            "weights_base": dict(weights_in),
            "weights_shadow": dict(weights_in),
            "multipliers": {},
            "multipliers_clipped": {},
            "market_env_suggestions_available": bool(market_env_trader_suggestions2),
            "trader_types": [str(tr) for tr in trader_types2],
        }
        return dict(weights_in), diag

    def _clip_delta(
        prev: dict[str, float],
        target: dict[str, float],
        *,
        max_delta: float,
    ) -> dict[str, float]:
        md = float(max(0.0, max_delta))
        if md <= 0.0:
            return dict(target)
        out: dict[str, float] = {}
        for k in prev.keys():
            p = float(prev.get(k, 0.0))
            t = float(target.get(k, 0.0))
            d = t - p
            if d > md:
                t = p + md
            elif d < -md:
                t = p - md
            out[k] = float(max(0.0, t))
        return out

    def _persist_weights(
        *,
        mode: str,
        window_end: str | None,
        weights: dict[str, float],
        meta: Mapping[str, object],
    ) -> dict[str, str]:
        generated_at = _now_utc_iso()
        payload = {
            "generated_at": generated_at,
            "as_of_date": str(as_of_date),
            "window_end": str(window_end or ""),
            "mode": str(mode),
            "execution_semantics": (
                FORMAL_CURRENT_EXECUTION_SEMANTICS if str(mode) == "offline_eval_applied" else ""
            ),
            "weights": dict(weights),
            "meta": dict(meta),
            "facts_only": True,
        }
        _atomic_write_json(WEIGHTS_LAST, payload)
        try:
            WEIGHTS_HIST_DIR.mkdir(parents=True, exist_ok=True)
            # Keep file name readable + low collision risk.
            suffix = utc_now().strftime("%H%M%S%f")
            hist = WEIGHTS_HIST_DIR / f"{str(as_of_date)}_{suffix}.json"
            _atomic_write_json(hist, payload)
            return {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "history": str(hist).replace("\\", "/"),
                "generated_at": str(generated_at),
            }
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
            return {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "generated_at": str(generated_at),
            }

    def _equal_weight_fallback(reason: str) -> tuple[dict[str, float], JsonDict]:
        if _allow_research_fair25d_fallback and int(preferred_h) == 25:
            research_meta = resolve_current_research_fair25d_evidence(
                as_of_date=str(as_of_date),
                trader_types=list(trader_types),
                evaluation_target_source=FORMAL_CURRENT_TARGET_SOURCE,
                horizon=int(preferred_h),
                primary_reason=str(reason or out_diag.get("reason") or "offline_eval_unusable"),
            )
            if str(research_meta.get("status") or "") == "ok":
                research_cfg = _clone_cfg_with_offline_eval_report_path(
                    cfg=cfg,
                    offline_eval_report_path=str(research_meta["offline_eval_report_path"]),
                )
                research_weights, research_diag = _load_trader_weights_from_offline_eval(
                    cfg=research_cfg,
                    trader_types=list(trader_types),
                    as_of_date=str(as_of_date),
                    market_env_trader_suggestions=market_env_trader_suggestions,
                    _allow_research_fair25d_fallback=False,
                    _evidence_source="research_current_incumbents_fair25d",
                    _source_meta=dict(research_meta),
                    _persist_blocked_equal_fallback=False,
                )
                if str((research_diag or {}).get("mode") or "") == "offline_eval_applied":
                    research_diag["primary_production_fair25d"] = {
                        "status": "insufficient",
                        "reason": str(reason or out_diag.get("reason") or "offline_eval_unusable"),
                        "report_path": str(path).replace("\\", "/"),
                        "window_end": out_diag.get("window_end"),
                    }
                    research_diag["fallback"] = {
                        "applied": True,
                        "type": "research_current_incumbents_fair25d",
                        "reason": "production_fair25d_insufficient",
                    }
                    return research_weights, research_diag
                out_diag["research_fair25d_fallback_attempt"] = {
                    "status": "unusable",
                    "reason": str((research_diag or {}).get("reason") or ""),
                    "mode": str((research_diag or {}).get("mode") or ""),
                    "source_meta": dict(research_meta),
                }
            else:
                out_diag["research_fair25d_fallback_attempt"] = {
                    "status": "unusable",
                    "reason": str(research_meta.get("reason") or "research_current_incumbents_fair25d_unusable"),
                    "source_meta": dict(research_meta),
                }
        n = int(len(trader_types))
        weights = {str(tr): 1.0 / float(n) for tr in trader_types} if n > 0 else {}
        out_diag["mode"] = "equal_weight_fallback"
        out_diag["reason"] = str(reason or out_diag.get("reason") or "offline_eval_unusable")
        out_diag["weights"] = dict(weights)
        out_diag["fallback"] = {
            "applied": True,
            "type": "equal_weight",
            "reason": str(out_diag.get("reason") or ""),
            "trader_types": list(trader_types),
        }
        if (
            _persist_blocked_equal_fallback
            and str(reason or "").strip() == "offline_eval_quality_insufficient"
        ):
            _persist_current_window_blocked_equal_weights("offline_eval_quality_insufficient")
        return weights, out_diag

    def _clone_cfg_with_offline_eval_report_path(
        *,
        cfg: _OfflineEvalWeightConfigLike,
        offline_eval_report_path: str,
    ) -> _OfflineEvalWeightConfigLike:
        try:
            from dataclasses import replace

            replace_config: Callable[..., object] = replace
            cloned = replace_config(cfg, offline_eval_report_path=str(offline_eval_report_path))
            return cast(_OfflineEvalWeightConfigLike, cloned)
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
            pass

        class _ConfigProxy:
            enable_offline_eval_weights: bool
            offline_eval_report_path: str
            offline_eval_horizon: int
            offline_eval_max_staleness_trading_days: int
            offline_eval_min_evidence_quality: float
            offline_eval_min_data_quality: float
            offline_eval_min_plan_coverage: float
            offline_eval_max_low_quality_traders: int
            offline_eval_weight_ema_alpha: float
            offline_eval_weight_max_delta_per_update: float

        proxy = _ConfigProxy()
        proxy.enable_offline_eval_weights = bool(cfg.enable_offline_eval_weights)
        proxy.offline_eval_report_path = str(offline_eval_report_path)
        proxy.offline_eval_horizon = int(cfg.offline_eval_horizon)
        proxy.offline_eval_max_staleness_trading_days = int(cfg.offline_eval_max_staleness_trading_days)
        proxy.offline_eval_min_evidence_quality = float(cfg.offline_eval_min_evidence_quality)
        proxy.offline_eval_min_data_quality = float(cfg.offline_eval_min_data_quality)
        proxy.offline_eval_min_plan_coverage = float(cfg.offline_eval_min_plan_coverage)
        proxy.offline_eval_max_low_quality_traders = int(cfg.offline_eval_max_low_quality_traders)
        proxy.offline_eval_weight_ema_alpha = float(cfg.offline_eval_weight_ema_alpha)
        proxy.offline_eval_weight_max_delta_per_update = float(cfg.offline_eval_weight_max_delta_per_update)
        return proxy

    def _find_research_current_incumbents_fair25d_report(*, primary_reason: str) -> JsonDict | None:
        runtime_root = Path("runtime_data")
        if not runtime_root.exists():
            return None

        candidate_mtimes: dict[Path, float] = {}
        for pattern in (
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json",
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*.json",
        ):
            try:
                for item in runtime_root.glob(pattern):
                    candidate_mtimes[item] = item.stat().st_mtime
            except (OSError, ValueError):
                continue
        candidates = sorted(candidate_mtimes, key=lambda path: candidate_mtimes[path], reverse=True)

        as_of_ymd_local = _as_yyyymmdd(as_of_date)
        first_rejection: JsonDict | None = None
        for runtime_path in candidates:
            runtime_payload = _safe_read_json_dict(runtime_path)
            if not isinstance(runtime_payload, dict) or not runtime_payload:
                continue
            if str(runtime_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
                continue
            if str(runtime_payload.get("phase") or "").strip().lower() not in {"finished", "done", ""}:
                continue
            request = _dict_or_empty(runtime_payload.get("request"))
            alignment_mode = str(runtime_payload.get("alignment_mode") or request.get("alignment_mode") or "").strip()
            if alignment_mode != "formal-current":
                continue
            if str(request.get("evaluation_seat_allocation_mode") or "").strip() != "equal_seat":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_requires_equal_seat_allocation",
                        "runtime_path": str(runtime_path.as_posix()),
                    }
                continue
            if str(request.get("replay_mode") or "").strip() != "rebuild_all_with_current_incumbents":
                continue
            snapshot_root = str(request.get("snapshot_root") or "").strip()
            try:
                from zservices.trading.team_gate_long_window_compare_service import (
                    validate_stock_selection_snapshot_time_alignment,
                )

                candidate_alignment = validate_stock_selection_snapshot_time_alignment(
                    snapshot_root=Path(snapshot_root)
                )
            except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
                candidate_alignment = {
                    "status": "rejected",
                    "reason": f"candidate_pool_time_alignment_read_error:{type(exc).__name__}",
                }
            if str(candidate_alignment.get("status") or "") != "ok":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": str(candidate_alignment.get("reason") or "candidate_pool_time_alignment_invalid"),
                        "runtime_path": str(runtime_path.as_posix()),
                        "candidate_pool_time_alignment": dict(candidate_alignment),
                    }
                continue
            recorded_fingerprint = str(runtime_payload.get("request_fingerprint") or "").strip()
            if recorded_fingerprint:
                expected_fingerprint = _current_research_fair25d_request_fingerprint(request=request)
                if not expected_fingerprint:
                    if first_rejection is None:
                        first_rejection = {
                            "status": "rejected",
                            "reason": "research_fair25d_current_incumbents_fingerprint_unavailable",
                            "runtime_path": str(runtime_path.as_posix()),
                        }
                    continue
                if recorded_fingerprint != expected_fingerprint:
                    if first_rejection is None:
                        first_rejection = {
                            "status": "rejected",
                            "reason": "research_fair25d_current_incumbents_fingerprint_mismatch",
                            "runtime_path": str(runtime_path.as_posix()),
                            "recorded_request_fingerprint": recorded_fingerprint,
                            "expected_request_fingerprint": expected_fingerprint,
                        }
                    continue
            horizons = request.get("horizons")
            if isinstance(horizons, list) and 25 not in [int(x) for x in horizons if str(x).strip().isdigit()]:
                continue
            account_root = str(request.get("account_snapshot_root") or "").replace("\\", "/")
            report_last_path = str(runtime_payload.get("report_last_path") or "").strip()
            if not report_last_path:
                continue
            replay_payload = _safe_read_json_dict(Path(report_last_path))
            if not isinstance(replay_payload, dict) or not replay_payload:
                continue
            if str(replay_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
                continue
            results = _dict_or_empty(replay_payload.get("results"))
            fairness_qualification = _dict_or_empty(results.get("fairness_window_qualification"))
            incumbent_alignment = _dict_or_empty(results.get("current_incumbents_plan_alignment"))
            if (
                str(fairness_qualification.get("status") or "") != "ok"
                or not bool(fairness_qualification.get("can_be_used_for_replace_decision"))
                or str(incumbent_alignment.get("status") or "") != "ok"
                or not bool(incumbent_alignment.get("can_be_used_for_replace_decision"))
            ):
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_incumbent_identity_or_qualification_invalid",
                        "runtime_path": str(runtime_path.as_posix()),
                        "fairness_window_qualification": dict(fairness_qualification),
                        "current_incumbents_plan_alignment": dict(incumbent_alignment),
                    }
                continue
            backfill = _dict_or_empty(results.get("backfill"))
            rolling_account = _dict_or_empty(backfill.get("rolling_research_account"))
            required_execution_days = max(0, int(preferred_h) - 1)
            if not has_required_rolling_account_evidence(
                rolling_account=rolling_account,
                required_execution_days=required_execution_days,
            ):
                continue
            offline_replay = _dict_or_empty(results.get("offline_eval_replay"))
            effective_plan_root = str(results.get("effective_plan_root") or "").strip()
            if not effective_plan_root:
                continue
            items = offline_replay.get("items")
            if not isinstance(items, list):
                continue
            for item in reversed(items):
                if not isinstance(item, dict):
                    continue
                if str(item.get("status") or "").strip().lower() not in {"ok", "success"}:
                    continue
                window_end = str(item.get("window_end") or "").strip()
                window_ymd = _as_yyyymmdd(window_end)
                if as_of_ymd_local and window_ymd and window_ymd > as_of_ymd_local:
                    continue
                artifacts = _dict_or_empty(item.get("artifacts"))
                offline_eval_path = str(
                    artifacts.get("history") or artifacts.get("research_snapshot") or ""
                ).strip()
                if not offline_eval_path or not Path(offline_eval_path).exists():
                    continue
                offline_eval_payload = _safe_read_json_dict(Path(offline_eval_path))
                offline_results = _dict_or_empty(
                    offline_eval_payload.get("results") if isinstance(offline_eval_payload, dict) else None
                )
                if any(
                    not _has_current_formal_execution_semantics(
                        _dict_or_empty(offline_results.get(f"{trader}__{preferred_h}")).get("candidate")
                    )
                    for trader in trader_types
                ):
                    continue
                plan_contract = validate_research_fair25d_plan_contracts(
                    plan_root=Path(effective_plan_root),
                    trader_types=list(trader_types),
                    horizon=int(preferred_h),
                    window_end=str(window_end),
                    require_seat_position_scale=True,
                )
                if str(plan_contract.get("status") or "") != "ok":
                    if first_rejection is None:
                        first_rejection = {
                            "status": "rejected",
                            "reason": str(plan_contract.get("reason") or "research_plan_contract_invalid"),
                            "runtime_path": str(runtime_path.as_posix()),
                            "offline_eval_report_path": str(Path(offline_eval_path).as_posix()),
                            "plan_contract": dict(plan_contract),
                        }
                    continue
                return {
                    "status": "ok",
                    "primary_reason": str(primary_reason or ""),
                    "runtime_path": str(runtime_path.as_posix()),
                    "replay_last_path": str(Path(report_last_path).as_posix()),
                    "offline_eval_report_path": str(Path(offline_eval_path).as_posix()),
                    "window_end": str(window_end),
                    "alignment_mode": str(alignment_mode),
                    "account_snapshot_root": str(rolling_account.get("account_snapshot_root") or account_root),
                    "rolling_execution_day_count": _int_or_default(rolling_account.get("execution_day_count")),
                    "replay_mode": FORMAL_CURRENT_ORDER_REPLAY_MODE,
                    "execution_semantics": FORMAL_CURRENT_EXECUTION_SEMANTICS,
                    "plan_contract": dict(plan_contract),
                    "account_hint": "200kacct" if "200000" in account_root or "200kacct" in runtime_path.name else "",
                    "request_fingerprint": recorded_fingerprint,
                }
        return first_rejection

    def _persist_current_window_blocked_equal_weights(reason: str) -> None:
        n = int(len(trader_types))
        weights = {str(tr): 1.0 / float(n) for tr in trader_types} if n > 0 else {}
        try:
            artifacts = _persist_weights(
                mode="offline_eval_evidence_insufficient_equal_fallback",
                window_end=str(out_diag.get("window_end") or ""),
                weights=weights,
                meta={
                    "report_path": str(path).replace("\\", "/"),
                    "reason": str(reason or "offline_eval_evidence_insufficient"),
                    "trader_types": list(trader_types),
                    "blocked": True,
                },
            )
            out_diag["artifacts"] = dict(artifacts)
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
            out_diag["weights_persist_error"] = str(exc)

    path = str(cfg.offline_eval_report_path or "").strip()
    if not path or not os.path.exists(path):
        out_diag["reason"] = "offline_eval_missing"
        return _equal_weight_fallback("offline_eval_missing")

    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        out_diag["reason"] = f"offline_eval_load_error: {exc}"
        return _equal_weight_fallback(str(out_diag["reason"]))

    # Staleness guard (facts-only): ignore weights when evidence is too old vs current as_of_date.
    # Motivation: a stale offline_eval report can silently bias weights away from current market regime.
    try:
        rep_end = payload.get("window_end") or (payload.get("inputs") or {}).get("window_end")
    except AttributeError:
        rep_end = None
    out_diag["window_end"] = rep_end
    rep_end_ymd = _as_yyyymmdd(rep_end)
    as_of_ymd = _as_yyyymmdd(as_of_date)
    if rep_end_ymd and as_of_ymd and rep_end_ymd > as_of_ymd:
        out_diag["reason"] = "offline_eval_future_window_end"
        return _equal_weight_fallback("offline_eval_future_window_end")

    def _read_local_open_days_upto(end_ymd: str) -> list[str]:
        try:
            from config.path_manager import PathManager

            pm = PathManager()
            p = pm.get_data_dir() / "trading_calendar.csv"
            if not p.exists():
                return []
            df = pd.read_csv(p, dtype=str)
            if df.empty:
                return []
            col = None
            for c in ("cal_date", "trade_date", "date"):
                if c in df.columns:
                    col = c
                    break
            if col is None:
                return []
            if "is_open" in df.columns:
                try:
                    df = df[df["is_open"].astype(int) == 1]
                except (TypeError, ValueError, OverflowError):
                    pass
            s = df[col].astype(str).str.replace("-", "", regex=False)
            s = s[s.str.len() >= 8]
            days = sorted({str(x)[:8] for x in s.tolist() if str(x)[:8].isdigit()})
            return [d for d in days if d <= str(end_ymd)[:8]]
        except (ImportError, OSError, KeyError, TypeError, ValueError):
            return []

    def _trading_day_gap(start_ymd: str, end_ymd2: str) -> int | None:
        if not start_ymd or not end_ymd2:
            return None
        if str(end_ymd2) <= str(start_ymd):
            return 0
        days = _read_local_open_days_upto(end_ymd2)
        if not days:
            return None
        # Map to nearest open day <= given date.
        s_idx = None
        e_idx = None
        for i, d in enumerate(days):
            if d <= str(start_ymd):
                s_idx = i
            if d <= str(end_ymd2):
                e_idx = i
        if s_idx is None or e_idx is None:
            return None
        return max(0, int(e_idx) - int(s_idx))

    gap = None
    if rep_end_ymd and as_of_ymd:
        gap = _trading_day_gap(rep_end_ymd, as_of_ymd)
    out_diag["staleness_trading_days"] = gap
    if gap is None:
        out_diag["reason"] = "offline_eval_staleness_unknown"
        return _equal_weight_fallback("offline_eval_staleness_unknown")
    if gap > int(cfg.offline_eval_max_staleness_trading_days):
        out_diag["reason"] = "offline_eval_stale"
        return _equal_weight_fallback("offline_eval_stale")

    results = payload.get("results") or {}
    if not isinstance(results, dict) or not results:
        out_diag["reason"] = "offline_eval_empty_results"
        return _equal_weight_fallback("offline_eval_empty_results")

    raw_scores: dict[str, float] = {}
    raw_meta: dict[str, JsonDict] = {}

    # Formal Team Gate weights are fair-window-only:
    # - cfg.offline_eval_horizon is the money-impacting comparison window (currently fair25d).
    # - Other horizons may exist in offline-eval reports for diagnostics, but must not alter
    #   capital allocation or a trader's chance to enter the final team plan.
    horizon_weights: dict[int, float] = {int(preferred_h): 1.0}
    horizons_to_try: list[int] = [int(preferred_h)]
    out_diag["horizons_to_try"] = list(horizons_to_try)
    out_diag["horizon_weights"] = dict(horizon_weights)
    out_diag["weight_horizon_mode"] = "preferred_horizon_only"
    out_diag["diagnostic_horizons_excluded_from_weighting"] = [
        h for h in [5, 20, 60] if int(h) != int(preferred_h)
    ]

    def _safe_metric(d: object, key: str) -> float | None:
        if not isinstance(d, dict):
            return None
        try:
            v = d.get(key)
            if v is None:
                return None
            return float(v)
        except (TypeError, ValueError):
            return None

    def _effective_25d_status(per: object) -> str:
        if not isinstance(per, dict):
            return "missing_row"
        gate = per.get("effective_25d_evidence")
        if isinstance(gate, dict):
            status = str(gate.get("status") or "").strip().lower()
            return status or "missing_status"
        return "missing_status"

    def _effective_25d_ok(per: object) -> bool:
        status = _effective_25d_status(per)
        candidate = _dict_or_empty(_dict_or_empty(per).get("candidate"))
        return status == "ok" and _has_current_formal_execution_semantics(candidate)

    # MarketEnv suggestions are still recorded for explainability.
    # NOTE: applying any MarketEnv->weight bias must be evidence-driven and gated.
    me_status = str((market_env_trader_suggestions or {}).get("status") or "").lower()
    out_diag["market_env_suggestions"] = {
        "status": me_status or "skipped",
        "mapping_version": (market_env_trader_suggestions or {}).get("mapping_version")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
        "environment": (market_env_trader_suggestions or {}).get("environment")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
        "confidence": (market_env_trader_suggestions or {}).get("confidence")
        if isinstance(market_env_trader_suggestions, dict)
        else None,
    }

    # Evidence quality baseline (赚钱语义优先):
    # - 缺少某个 horizon 的 report entry 视为“未尝试/未产出证据”并计入 attempted，
    #   否则会出现“只有 5d 有数据，20/60 缺失但 evidence_quality=1.0”的错误抬权。
    # - 但若本次 report 根本没有任何 trader 的该 horizon entry，则不应惩罚（视为未提供）。
    available_horizons: list[int] = []
    for h in horizons_to_try:
        try:
            hh = int(h)
        except (TypeError, ValueError):
            continue
        if hh not in horizon_weights:
            continue
        if any(
            isinstance(results.get(f"{tr}__{hh}"), dict) and bool(results.get(f"{tr}__{hh}"))
            for tr in trader_types
        ):
            available_horizons.append(hh)
    out_diag["available_horizons"] = list(available_horizons)
    # Evidence quality baseline is computed per-trader (below). Keep a global baseline for diagnostics.
    out_diag["attempted_weight_baseline"] = float(
        sum(float(horizon_weights.get(int(h), 0.0)) for h in available_horizons)
    )

    for tr in trader_types:
        per_horizon: JsonDict = {}
        score_sum = 0.0
        weight_sum = 0.0
        # Evidence quality attempted weight (per-trader):
        # - Count horizons where the trader has an entry (even if metrics fail), OR the preferred horizon.
        # - This prevents penalizing a "stable" trader just because another trader has extra horizons (5/20)
        #   while still penalizing a trader that lacks the preferred horizon evidence.
        attempted_weight_sum = 0.0
        for h in available_horizons:
            if int(h) not in horizon_weights:
                continue
            k0 = f"{tr}__{h}"
            has_entry = isinstance(results.get(k0), dict) and bool(results.get(k0))
            if has_entry or int(h) == int(preferred_h):
                attempted_weight_sum += float(horizon_weights.get(int(h), 0.0))
        success_weight_sum = 0.0
        data_quality_sum = 0.0
        data_quality_weight_sum = 0.0
        coverage_quality_sum = 0.0
        coverage_quality_weight_sum = 0.0

        for h in available_horizons:
            if int(h) not in horizon_weights:
                continue
            k = f"{tr}__{h}"
            per = results.get(k)
            if not isinstance(per, dict) or not per:
                per_horizon[str(int(h))] = {
                    "used_key": k,
                    "included_in_weighting": False,
                    "reason": "missing_entry",
                }
                continue

            cand_metrics = (
                ((per.get("candidate") or {}).get("metrics") or {})
                if isinstance(per.get("candidate"), dict)
                else {}
            )
            eq_metrics = (
                (((per.get("baselines") or {}).get("equal_weight") or {}).get("metrics") or {})
                if isinstance(per.get("baselines"), dict)
                else {}
            )
            cand_ok = bool(isinstance(cand_metrics, dict) and cand_metrics.get("success") is True)
            eq_ok = bool(isinstance(eq_metrics, dict) and eq_metrics.get("success") is True)
            if int(h) == 25 and not _effective_25d_ok(per):
                cand_ok = False

            cand_ret = _safe_metric(cand_metrics, "total_return") if cand_ok else None
            eq_ret = _safe_metric(eq_metrics, "total_return") if eq_ok else None
            cand_dd = _safe_metric(cand_metrics, "max_drawdown") if cand_ok else None
            eq_dd = _safe_metric(eq_metrics, "max_drawdown") if eq_ok else None

            w_h = float(horizon_weights.get(int(h), 0.0))

            # Do NOT synthesize "neutral" evidence when metrics are missing. Missing evidence
            # must not silently boost a trader weight.
            if cand_ret is None:
                per_horizon[str(int(h))] = {
                    "used_key": k,
                    "included_in_weighting": False,
                    "reason": "missing_metrics",
                    "candidate_success": bool(cand_ok),
                    "equal_weight_success": bool(eq_ok),
                    "equal_weight_diagnostic_only": True,
                    "candidate_reason": cand_metrics.get("reason") if isinstance(cand_metrics, dict) else None,
                    "equal_weight_reason": eq_metrics.get("reason") if isinstance(eq_metrics, dict) else None,
                    "effective_25d_evidence_status": _effective_25d_status(per)
                    if int(h) == 25
                    else "not_applicable",
                }
                continue

            candidate_return = float(cand_ret)
            candidate_drawdown_abs = abs(float(cand_dd)) if cand_dd is not None else 0.0
            raw = 1.0 + 2.0 * max(-0.35, min(0.35, candidate_return))
            raw = float(raw) - 0.75 * max(0.0, min(0.50, candidate_drawdown_abs))

            if cand_dd is not None and eq_dd is not None:
                delta_dd = abs(float(cand_dd)) - abs(float(eq_dd))
            else:
                delta_dd = None

            raw = float(max(0.05, min(1.75, raw)))
            score_sum += float(raw) * w_h
            weight_sum += w_h
            success_weight_sum += w_h

            # Prefer report-provided data quality (if present); otherwise assume 1.0.
            try:
                drop_ratio = float(per.get("universe_drop_ratio") or 0.0)
            except (AttributeError, TypeError, ValueError, OverflowError):
                drop_ratio = 0.0
            dq = float(max(0.0, min(1.0, 1.0 - drop_ratio)))
            data_quality_sum += dq * w_h
            data_quality_weight_sum += w_h

            # Plan coverage penalty: report.missing_days represents missing *plan files*,
            # which implies many days in the window are effectively "no-trade" (0 return)
            # and should not be treated as fully evidenced performance.
            try:
                cov_raw = per.get("plan_coverage_ratio")
                cov = float(cov_raw) if cov_raw is not None else 1.0
            except (AttributeError, TypeError, ValueError, OverflowError):
                cov = 1.0
            cov = float(max(0.0, min(1.0, cov)))
            coverage_quality_sum += cov * w_h
            coverage_quality_weight_sum += w_h
            delta_ret = float(cand_ret - eq_ret) if eq_ret is not None else None
            per_horizon[str(int(h))] = {
                "used_key": k,
                "included_in_weighting": True,
                "score_formula": "absolute_candidate_return_drawdown_v1",
                "candidate_total_return": candidate_return,
                "candidate_max_drawdown_abs": float(candidate_drawdown_abs),
                "delta_return_vs_equal_weight": delta_ret,
                "delta_drawdown_vs_equal_weight": delta_dd,
                "equal_weight_diagnostic_only": True,
                "candidate_success": bool(cand_ok),
                "equal_weight_success": bool(eq_ok),
                "universe_drop_ratio": float(drop_ratio),
                "plan_coverage_ratio": float(cov),
                "effective_25d_evidence_status": _effective_25d_status(per)
                if int(h) == 25
                else "not_applicable",
            }

        if weight_sum <= 0.0:
            base_raw = 0.5
            raw_meta[tr] = {
                "reason": "offline_eval_missing_trader_key" if not per_horizon else "offline_eval_no_successful_horizons",
                "per_horizon": per_horizon,
            }
        else:
            base_raw = float(score_sum) / float(weight_sum)
            raw_meta[tr] = {"reason": "ok", "per_horizon": per_horizon}

        # Evidence quality penalty:
        # - Only the configured fair comparison horizon contributes to money-impacting weights.
        if attempted_weight_sum > 0.0:
            evidence_quality = float(success_weight_sum) / float(attempted_weight_sum)
        else:
            evidence_quality = 0.0

        # Data quality penalty: reflect partial-data filtering ratio.
        if data_quality_weight_sum > 0.0:
            data_quality = float(data_quality_sum) / float(data_quality_weight_sum)
        else:
            data_quality = 1.0

        # Plan coverage penalty: reflect missing plan days within a horizon window.
        if coverage_quality_weight_sum > 0.0:
            plan_coverage = float(coverage_quality_sum) / float(coverage_quality_weight_sum)
        else:
            plan_coverage = 1.0

        final_raw = (
            float(base_raw)
            * float(evidence_quality)
            * float(data_quality)
            * float(plan_coverage)
        )
        raw_scores[tr] = float(max(0.01, final_raw))
        raw_meta[tr]["evidence_quality"] = float(evidence_quality)
        raw_meta[tr]["data_quality"] = float(data_quality)
        raw_meta[tr]["plan_coverage"] = float(plan_coverage)
        raw_meta[tr]["market_env_multiplier"] = 1.0

    missing = [
        t for t, meta in raw_meta.items() if (meta or {}).get("reason") == "offline_eval_missing_trader_key"
    ]
    if missing:
        out_diag["missing_trader_keys"] = list(missing)
        if len(missing) >= len(trader_types):
            out_diag["reason"] = "offline_eval_all_trader_keys_missing"
        else:
            out_diag["reason"] = "offline_eval_partial_trader_keys_missing"

    if not raw_scores:
        out_diag["reason"] = "offline_eval_no_trader_keys"
        return _equal_weight_fallback("offline_eval_no_trader_keys")

    # Evidence-quality gate (赚钱语义优先):
    # - If offline-eval exists but provides weak/partial evidence, do NOT overwrite
    #   the formal weight SSOT and do NOT reuse stale old weights.
    # - Use equal-weight fallback for this run only.
    try:
        def _f(d: Mapping[str, object] | None, key: str, default: float) -> float:
            try:
                if not isinstance(d, dict):
                    return float(default)
                v = d.get(key)
                if v is None:
                    return float(default)
                return float(v)
            except (TypeError, ValueError, OverflowError):
                return float(default)

        per_trader_quality: dict[str, dict[str, float]] = {}
        low_quality: list[str] = []
        for tr in trader_types:
            meta = raw_meta.get(tr) if isinstance(raw_meta, dict) else None
            ev = _f(meta if isinstance(meta, dict) else None, "evidence_quality", 0.0)
            dq = _f(meta if isinstance(meta, dict) else None, "data_quality", 1.0)
            pc = _f(meta if isinstance(meta, dict) else None, "plan_coverage", 1.0)
            per_trader_quality[str(tr)] = {
                "evidence_quality": float(ev),
                "data_quality": float(dq),
                "plan_coverage": float(pc),
            }
            if (
                ev < float(cfg.offline_eval_min_evidence_quality)
                or dq < float(cfg.offline_eval_min_data_quality)
                or pc < float(cfg.offline_eval_min_plan_coverage)
            ):
                low_quality.append(str(tr))

        min_ev_q = (
            min(v["evidence_quality"] for v in per_trader_quality.values())
            if per_trader_quality
            else 0.0
        )
        min_dq = (
            min(v["data_quality"] for v in per_trader_quality.values())
            if per_trader_quality
            else 1.0
        )
        min_pc = (
            min(v["plan_coverage"] for v in per_trader_quality.values())
            if per_trader_quality
            else 1.0
        )
        out_diag["evidence_quality_min"] = float(min_ev_q)
        out_diag["data_quality_min"] = float(min_dq)
        out_diag["plan_coverage_min"] = float(min_pc)
        out_diag["per_trader_quality"] = dict(per_trader_quality)
        out_diag["low_quality_traders"] = list(low_quality)
        out_diag["fair25d_requires_all_traders_qualified"] = int(preferred_h) == 25
        if (
            str(out_diag.get("reason") or "") == "offline_eval_all_trader_keys_missing"
            # A fair25d result is a single four-seat evidence set. A missing or
            # insufficient seat cannot be converted into a near-zero capital
            # weight: it is unknown, not proof of weak performance.
            or (int(preferred_h) == 25 and bool(low_quality))
            or len(low_quality) > int(cfg.offline_eval_max_low_quality_traders)
        ):
            out_diag["reason"] = "offline_eval_quality_insufficient"
            return _equal_weight_fallback("offline_eval_quality_insufficient")
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        # Be conservative if we cannot assess evidence quality.
        out_diag["reason"] = f"offline_eval_quality_gate_error:{exc}"
        return _equal_weight_fallback(str(out_diag["reason"]))

    total = float(sum(raw_scores.values()))
    if total <= 0.0:
        out_diag["reason"] = "offline_eval_invalid_weights"
        return _equal_weight_fallback("offline_eval_invalid_weights")

    weights_new = {k: float(v) / total for k, v in raw_scores.items()}

    # Smoothing + bounded update (赚钱语义优先): reduce churn and transaction cost.
    last_payload = _load_last_weights()
    prev_raw = (
        (last_payload.get("weights") if isinstance(last_payload, dict) else None)
        if last_payload is not None
        else None
    )
    prev_mode = str((last_payload or {}).get("mode") or "").strip() if isinstance(last_payload, dict) else ""
    prev_execution_semantics = (
        str((last_payload or {}).get("execution_semantics") or "").strip()
        if isinstance(last_payload, dict)
        else ""
    )
    prev_meta = _dict_or_empty((last_payload or {}).get("meta")) if isinstance(last_payload, dict) else {}
    prev_eligible = bool(
        isinstance(prev_raw, dict)
        and trader_types
        and prev_mode == "offline_eval_applied"
        and prev_execution_semantics == FORMAL_CURRENT_EXECUTION_SEMANTICS
        and not bool(prev_meta.get("blocked"))
    )
    current_trader_set = {str(trader) for trader in trader_types}
    prev_trader_types_raw = prev_meta.get("trader_types")
    prev_trader_set = (
        {str(trader) for trader in prev_trader_types_raw}
        if isinstance(prev_trader_types_raw, list)
        else {str(trader) for trader in prev_raw}
        if isinstance(prev_raw, dict)
        else set()
    )
    trader_set_matches = bool(prev_eligible and prev_trader_set == current_trader_set)
    current_report_path = str(path).replace("\\", "/")
    previous_report_path = str(prev_meta.get("report_path") or "").replace("\\", "/")
    same_evidence_identity = bool(
        trader_set_matches
        and str((last_payload or {}).get("window_end") or "") == str(rep_end or "")
        and previous_report_path == current_report_path
        and str(prev_meta.get("evidence_source") or "") == str(_evidence_source or "production_fair25d")
    )
    if same_evidence_identity:
        prev_norm = {
            str(trader): float(prev_raw.get(str(trader), 0.0))
            for trader in trader_types
        }
    elif prev_eligible and not trader_set_matches:
        seat_count = len(trader_types)
        prev_norm = {
            str(trader): 1.0 / float(seat_count)
            for trader in trader_types
        }
        out_diag["smoothing_reset_reason"] = "previous_weight_trader_set_mismatch"
    else:
        prev_norm = (
            _normalize_weights_for_traders(prev_raw, traders=trader_types)
            if trader_set_matches
            else {}
        )
    alpha = float(cfg.offline_eval_weight_ema_alpha)
    alpha = float(max(0.0, min(1.0, alpha)))
    if same_evidence_identity:
        weights = dict(prev_norm)
        out_diag["smoothing_applied"] = False
        out_diag["idempotent_weight_reuse"] = True
        out_diag["prev_weights_source"] = str(WEIGHTS_LAST).replace("\\", "/")
    elif prev_norm and alpha < 1.0:
        new_norm = _normalize_weights_for_traders(weights_new, traders=trader_types)
        blended = {
            tr: float(alpha * new_norm.get(tr, 0.0) + (1.0 - alpha) * prev_norm.get(tr, 0.0))
            for tr in trader_types
        }
        capped = _clip_delta(
            prev=prev_norm,
            target=blended,
            max_delta=float(cfg.offline_eval_weight_max_delta_per_update),
        )
        weights = _normalize_weights_for_traders(capped, traders=trader_types)
        out_diag["smoothing_applied"] = True
        out_diag["prev_weights_source"] = str(WEIGHTS_LAST).replace("\\", "/")
    else:
        weights = dict(weights_new)
        out_diag["smoothing_applied"] = False

    # Optional: apply calibrated MarketEnv->trader multipliers (shadow/apply/off).
    try:
        env_key = None
        if isinstance(market_env_trader_suggestions, dict):
            env_key = market_env_trader_suggestions.get("environment")
        weights2, me_diag = _apply_market_env_weight_policy(
            weights,
            trader_types2=trader_types,
            env_key=(str(env_key) if env_key is not None else None),
            market_env_trader_suggestions2=(
                dict(market_env_trader_suggestions)
                if isinstance(market_env_trader_suggestions, dict)
                else None
            ),
        )
        out_diag["market_env_bias"] = dict(me_diag)
        weights = dict(weights2)
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:  # pragma: no cover
        out_diag["market_env_bias"] = {"mode": "error", "status": "error", "reason": f"apply_error:{exc}"}

    out_diag["weights"] = dict(weights)
    out_diag["raw"] = dict(raw_meta)

    # Persist only applied evidence-backed weights as SSOT. Equal-weight fallback is a
    # same-run safety behavior and must not overwrite the formal weight history.
    try:
        mode = "offline_eval_applied"
        if same_evidence_identity:
            out_diag["artifacts"] = {
                "last": str(WEIGHTS_LAST).replace("\\", "/"),
                "reused": True,
            }
        else:
            artifacts = _persist_weights(
                mode=str(mode),
                window_end=str(rep_end or ""),
                weights=weights,
                meta={
                    "report_path": current_report_path,
                    "staleness_trading_days": gap,
                    "trader_types": list(trader_types),
                    "evidence_source": str(_evidence_source or "production_fair25d"),
                    "source_meta": dict(_source_meta or {}),
                },
            )
            out_diag["artifacts"] = dict(artifacts)
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        out_diag["weights_persist_error"] = str(exc)

    out_diag["mode"] = str(mode)
    return weights, out_diag
