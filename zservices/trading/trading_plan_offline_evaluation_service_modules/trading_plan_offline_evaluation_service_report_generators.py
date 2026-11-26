"""
文件路径：zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py
文件名：trading_plan_offline_evaluation_service_report_generators.py
文件职责：
- 从 trading_plan_offline_evaluation_service.py 拆分：离线评估报告/纸面交易报告/交易政策调参报告等大函数实现；
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, Protocol, SupportsFloat, SupportsIndex, TypedDict, cast, overload

import pandas as pd

import zservices.trading.trading_plan_offline_evaluation_service as svc
from share.contracts.evaluation_contracts import (
    FORMAL_CURRENT_ORDER_REPLAY_MODE,
    POLICY_RAW_ORDER_REPLAY_MODE,
    EvaluationConfig,
)
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from share.validation import (
    append_pandera_readonly_alert,
    get_pandera_readonly_alerts_path,
    validate_dataframe_contract,
)
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zinfra.logging import get_logger
from zservices.trading.trade_gate_offline_compare_service import compute_basic_metrics

# NOTE: 禁止在 internal module 顶层使用 from canonical import name（会导致静态绑定与 monkeypatch drift）。

# NOTE: execution diagnostics stays in the main service module for stable monkeypatch/test patch paths.
# This module should call _svc_helper("_extract_execution_diagnostics")(...) instead.

OFFLINE_REPORT_BEST_EFFORT_EXCEPTIONS = (
    RuntimeError,
    OSError,
    KeyError,
    TypeError,
    ValueError,
    AttributeError,
    OverflowError,
)
_PANDERA_WARNING_ONLY = "warning-only"
_PANDERA_FAIL_FAST = "fail-fast"
_FAIR25D_MIN_VALID_DECISION_DAYS = 20
_FAIR25D_MIN_VALID_DECISION_RATIO = 0.80
logger = get_logger(__name__)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class TeamArbitrationMarketEnvBiasPayload(TypedDict):
    mode: str
    status: str
    reason: object
    policy_path: object
    env_key: object
    apply_candidate: bool
    apply_candidate_delta_max: object
    apply_candidate_how_to_enable: object


class TeamArbitrationWeightPolicyComparePayload(TypedDict):
    status: str
    as_of_date: str
    plan_path: str
    weights_effective: JsonDict
    market_env_bias: TeamArbitrationMarketEnvBiasPayload
    weights_base: JsonDict
    weights_shadow: JsonDict
    weights_apply: JsonDict
    delta_shadow_minus_base: dict[str, float]
    delta_shadow_minus_base_abs_max: float
    facts_only: bool


class _TradingPolicyTuningConfigLike(Protocol):
    @property
    def horizon_trading_days(self) -> int: ...

    @property
    def cash_shift_options(self) -> Sequence[float]: ...

    @property
    def turnover_scale_options(self) -> Sequence[float]: ...

    @property
    def entry_delta_shift_options(self) -> Sequence[float]: ...

    @property
    def drawdown_penalty(self) -> float: ...

    @property
    def turnover_penalty(self) -> float: ...

    @property
    def max_candidates(self) -> int: ...


class _TradingPolicyTuningConfigCtor(Protocol):
    def __call__(self, *, horizon_trading_days: int) -> _TradingPolicyTuningConfigLike: ...


class _CalendarResultLike(Protocol):
    @property
    def source(self) -> object: ...

    @property
    def cache_hit(self) -> bool: ...

    @property
    def error_message(self) -> object: ...

    @property
    def trading_days(self) -> object: ...


class _CalendarServiceLike(Protocol):
    def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResultLike: ...


class _ResolvedCostModelLike(Protocol):
    @property
    def commission(self) -> float: ...

    @property
    def slippage(self) -> float: ...

    @property
    def model_id(self) -> str: ...

    @property
    def source(self) -> str: ...


@overload
def _svc_helper(name: Literal["_try_parse_iso_date"]) -> Callable[[object], date | None]: ...


@overload
def _svc_helper(name: Literal["_utc_now_iso"]) -> Callable[[], str]: ...


@overload
def _svc_helper(name: Literal["_list_plan_days"]) -> Callable[[Path], list[date]]: ...


@overload
def _svc_helper(name: Literal["_try_read_json_dict"]) -> Callable[[Path], JsonDict | None]: ...


@overload
def _svc_helper(name: Literal["_load_account_epoch"]) -> Callable[..., JsonDict]: ...


@overload
def _svc_helper(name: Literal["_resolve_epoch_reset_day"]) -> Callable[[Mapping[str, object] | None], str | None]: ...


@overload
def _svc_helper(name: Literal["_dedup_keep_order"]) -> Callable[[Iterable[str]], list[str]]: ...


@overload
def _svc_helper(
    name: Literal["_plan_path_for", "_governed_plan_path_for", "_held_add_experiment_plan_path_for"],
) -> Callable[..., Path]: ...


@overload
def _svc_helper(
    name: Literal["_extract_signals_list", "_extract_orders_list"],
) -> Callable[[Mapping[str, object]], JsonRows]: ...


@overload
def _svc_helper(
    name: Literal["_signals_to_engine_format", "_build_equal_weight_signals"],
) -> Callable[..., JsonRows]: ...


@overload
def _svc_helper(name: Literal["_load_cash_events_by_date"]) -> Callable[..., dict[str, JsonRows]]: ...


@overload
def _svc_helper(
    name: Literal[
        "_resolve_window_end_day_from_plan_dirs",
    ],
) -> Callable[..., tuple[date, JsonDict]]: ...


@overload
def _svc_helper(
    name: Literal["_expand_replay_signals_with_zero_targets"],
) -> Callable[..., tuple[JsonRows, set[str]]]: ...


@overload
def _svc_helper(
    name: Literal["_filter_universe_for_calendar_alignment"],
) -> Callable[..., tuple[list[str], JsonRows]]: ...


@overload
def _svc_helper(
    name: Literal["_get_ssot_default_cost_model", "_resolve_cost_model_for_report"],
) -> Callable[..., _ResolvedCostModelLike]: ...


@overload
def _svc_helper(name: Literal["get_calendar_service"]) -> Callable[[], _CalendarServiceLike]: ...


@overload
def _svc_helper(name: Literal["TradingPolicyTuningConfig"]) -> _TradingPolicyTuningConfigCtor: ...


@overload
def _svc_helper(name: Literal["ReplaySignalsStrategy"]) -> Callable[..., object]: ...


@overload
def _svc_helper(name: Literal["_run_backtest_via_unified"]) -> Callable[..., object]: ...


@overload
def _svc_helper(
    name: Literal[
        "_cleanup_history",
        "_cleanup_paper_history",
        "_safe_write_json",
    ],
) -> Callable[..., None]: ...


@overload
def _svc_helper(name: Literal["_avg_nav"]) -> Callable[[Sequence[Mapping[str, object]]], float | None]: ...


@overload
def _svc_helper(name: Literal["_compute_index_baseline_metrics"]) -> Callable[..., JsonDict | None]: ...


@overload
def _svc_helper(name: Literal["_extract_trader_evidence"]) -> Callable[[Mapping[str, object]], JsonDict | None]: ...


@overload
def _svc_helper(
    name: Literal[
        "_build_execution_day_owner_snapshots",
        "_build_execution_snapshot",
        "_build_official_order_based_paper_replay",
        "_build_plan_fs_diagnostics",
        "_build_policy_override_from_base",
        "_build_trader_plan_export_history_diagnostics",
        "_build_window_end_plan_diagnostics_snapshot",
        "_build_window_end_plan_input_consistency_snapshot",
        "_compute_periodic_return_summaries_from_portfolio_history",
        "_extract_engine_facts",
        "_extract_execution_diagnostics",
        "_try_load_trading_policy_config_ssot",
    ],
) -> Callable[..., JsonDict]: ...


@overload
def _svc_helper(name: str) -> Callable[..., object]: ...


def _svc_helper(name: str) -> Callable[..., object]:
    helper = getattr(svc, str(name))
    if not callable(helper):
        raise TypeError(f"service helper is not callable: {name}")
    return cast(Callable[..., object], helper)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _json_rows_or_empty(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [dict(row) for row in value if isinstance(row, dict)]


def _normalize_pandera_strictness(strictness: str | None) -> str:
    raw = str(strictness or _PANDERA_WARNING_ONLY).strip().lower()
    if raw in {"fail-fast", "fail_fast", "error", "raise"}:
        return _PANDERA_FAIL_FAST
    return _PANDERA_WARNING_ONLY


def _float_or_none(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_zero(value: object) -> int:
    parsed = _float_or_none(value)
    if parsed is None:
        return 0
    try:
        return int(parsed)
    except (TypeError, ValueError, OverflowError):
        return 0


def _has_complete_rl_serving_decision(plan_payload: Mapping[str, object]) -> bool:
    """Return whether a recorded plan proves every selected RL slot received a decision."""
    diagnostics = _dict_or_empty(plan_payload.get("diagnostics"))
    trader_diagnostics = _dict_or_empty(diagnostics.get("trader"))
    serving_summary = _dict_or_empty(trader_diagnostics.get("rl_serving_summary"))
    action_counts = _dict_or_empty(serving_summary.get("action_counts"))
    action_row_count = sum(
        _int_or_zero(action_counts.get(action_name))
        for action_name in ("buy", "reduce", "sell", "hold")
    )
    selected_slot_count = _int_or_zero(
        _dict_or_empty(serving_summary.get("projection")).get("selected_ranked_symbol_count")
    )
    return bool(
        str(serving_summary.get("status") or "").strip().lower() == "ready"
        and selected_slot_count > 0
        and action_row_count >= selected_slot_count
    )


def _build_effective_fair25d_evidence_gate(
    *,
    horizon: int,
    plan_coverage_ratio: object,
    candidate: Mapping[str, object] | None,
) -> JsonDict:
    """Return whether a 25d result has enough complete decision evidence to be money-facing.

    `plan_coverage_ratio` only proves plan files exist. A 25d profitability number can
    still be misleading when the recorded plans do not prove that RL serving completed
    every selected slot. Non-HOLD activity is diagnostic only: an all-HOLD serving pass
    is a valid decision, while a legacy report without the decision field must be rebuilt.
    """
    if int(horizon) != 25:
        return {
            "status": "not_applicable",
            "reason": "non_25d_horizon",
            "facts_only": True,
        }

    cand = _dict_or_empty(candidate)
    diag = _dict_or_empty(cand.get("execution_diagnostics"))
    signals_window = _dict_or_empty(diag.get("signals_window"))
    days_total = _int_or_zero(signals_window.get("days_total") or diag.get("portfolio_days"))
    days_with_non_hold_action = _int_or_zero(signals_window.get("days_with_any_signal"))
    valid_decision_evidence_present = "days_with_valid_decision" in signals_window
    days_with_decision = (
        _int_or_zero(signals_window.get("days_with_valid_decision"))
        if valid_decision_evidence_present
        else 0
    )
    min_days = min(int(_FAIR25D_MIN_VALID_DECISION_DAYS), max(0, days_total))
    ratio = (
        float(days_with_decision) / float(days_total)
        if valid_decision_evidence_present and days_total > 0
        else None
    )
    coverage = _float_or_none(plan_coverage_ratio)
    coverage_ok = coverage is not None and float(coverage) >= 0.999
    decision_days_ok = (
        valid_decision_evidence_present
        and days_total >= 25
        and days_with_decision >= min_days
    )
    decision_ratio_ok = (
        ratio is not None and ratio >= float(_FAIR25D_MIN_VALID_DECISION_RATIO)
    )

    status = "ok" if coverage_ok and decision_days_ok and decision_ratio_ok else "insufficient"
    reasons: list[str] = []
    if not coverage_ok:
        reasons.append("plan_coverage_below_1")
    if not valid_decision_evidence_present:
        reasons.append("valid_decision_evidence_missing_rebuild_required")
    else:
        if not decision_days_ok:
            reasons.append("valid_decision_days_insufficient")
        if not decision_ratio_ok:
            reasons.append("valid_decision_ratio_insufficient")

    return {
        "status": status,
        "reason": "ok" if status == "ok" else "insufficient_effective_25d_evidence",
        "reasons": list(reasons),
        "horizon": int(horizon),
        "plan_coverage_ratio": coverage,
        "days_total": int(days_total),
        "days_with_any_signal": int(days_with_non_hold_action),
        "days_with_non_hold_action": int(days_with_non_hold_action),
        "days_with_valid_decision": int(days_with_decision),
        "valid_decision_evidence_present": bool(valid_decision_evidence_present),
        "valid_decision_ratio": ratio,
        "effective_signal_ratio": ratio,
        "min_valid_decision_days": int(min_days),
        "min_valid_decision_ratio": float(_FAIR25D_MIN_VALID_DECISION_RATIO),
        "min_effective_signal_days": int(min_days),
        "min_effective_signal_ratio": float(_FAIR25D_MIN_VALID_DECISION_RATIO),
        "trade_days": diag.get("trade_days"),
        "idle_days": diag.get("idle_days"),
        "avg_sum_target_position": signals_window.get("avg_sum_target_position"),
        "facts_only": True,
    }


def _apply_effective_fair25d_evidence_gate(
    *,
    per: JsonDict,
    horizon: int,
) -> None:
    candidate = _dict_or_empty(per.get("candidate"))
    gate = _build_effective_fair25d_evidence_gate(
        horizon=int(horizon),
        plan_coverage_ratio=per.get("plan_coverage_ratio"),
        candidate=candidate,
    )
    per["effective_25d_evidence"] = dict(gate)
    if str(gate.get("status") or "") != "insufficient":
        return

    metrics = _dict_or_empty(candidate.get("metrics"))
    if metrics:
        candidate["raw_metrics_before_effective_25d_gate"] = dict(metrics)
        candidate["metrics"] = _build_insufficient_25d_metrics(gate=gate)
        per["candidate"] = candidate


def _build_insufficient_25d_metrics(*, gate: Mapping[str, object]) -> JsonDict:
    return {
        "success": False,
        "reason": "insufficient_effective_25d_evidence",
        "effective_25d_evidence": dict(gate),
        "facts_only": True,
        "raw_metrics_stored_at": "raw_metrics_before_effective_25d_gate",
    }


def _block_25d_section_when_effective_evidence_insufficient(
    *,
    section: Mapping[str, object],
    gate: Mapping[str, object],
) -> JsonDict:
    if str(gate.get("status") or "") != "insufficient":
        return dict(section)
    out = dict(section)
    metrics = _dict_or_empty(out.get("metrics"))
    if not metrics:
        return out
    out["raw_metrics_before_effective_25d_gate"] = dict(metrics)
    out["metrics"] = _build_insufficient_25d_metrics(gate=gate)
    return out


def _safe_float_for_snapshot_seed(value: object) -> float:
    try:
        if value in {None, ""}:
            return 0.0
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
        return 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _snapshot_has_positive_positions(snapshot: Mapping[str, object]) -> bool:
    positions = _dict_or_empty(snapshot.get("positions"))
    for row in positions.values():
        if isinstance(row, dict):
            qty = max(
                _safe_float_for_snapshot_seed(row.get("shares")),
                _safe_float_for_snapshot_seed(row.get("shares_total")),
            )
        else:
            qty = _safe_float_for_snapshot_seed(row)
        if qty > 0.0:
            return True
    return False


def _resolve_initial_snapshot_ignore_reason(
    *,
    snapshot: Mapping[str, object] | None,
    epoch: Mapping[str, object] | None,
) -> str | None:
    if not isinstance(snapshot, dict) or not snapshot:
        return None

    cash = _safe_float_for_snapshot_seed(snapshot.get("cash"))
    total_value = _safe_float_for_snapshot_seed(snapshot.get("current_portfolio_value"))
    if cash > 0.0 or total_value > 0.0 or _snapshot_has_positive_positions(snapshot):
        return None

    evidence = _dict_or_empty(snapshot.get("evidence"))
    seat_symbols = (
        evidence.get("seat_holdings_symbols")
        if isinstance(evidence.get("seat_holdings_symbols"), list)
        else []
    )
    if seat_symbols:
        return "zero_seed_conflicts_with_seat_holdings_evidence"

    epoch_initial_capital = _safe_float_for_snapshot_seed((epoch or {}).get("initial_capital"))
    if epoch_initial_capital > 0.0:
        return "zero_seed_conflicts_with_positive_epoch_initial_capital"

    return None


def _is_official_team_paper_replay(*, plan_root: Path, trader_type: str) -> bool:
    trader = str(trader_type or "").strip().lower() or "default"
    if trader != "default":
        return False
    try:
        normalized_plan_root = str(Path(plan_root).resolve(strict=False)).replace("\\", "/")
        official_plan_root = str((Path("reports") / "trader_plans").resolve(strict=False)).replace("\\", "/")
    except (OSError, RuntimeError, TypeError, ValueError):
        normalized_plan_root = str(Path(plan_root)).replace("\\", "/")
        official_plan_root = str(Path("reports") / "trader_plans").replace("\\", "/")
    return normalized_plan_root == official_plan_root


def _resolve_order_ssot_replay_mode(
    *,
    evidence_mode: str | None,
    alignment_mode: str | None,
    evaluation_target_source: str | None,
) -> str | None:
    """Resolve the business replay label while sharing the same order engine."""
    if not (
        str(evidence_mode or "").strip().lower() == "production_aligned_replay"
        and str(alignment_mode or "").strip().lower() == "formal-current"
    ):
        return None
    if str(evaluation_target_source or "").strip().lower() in {
        "policy_raw_seat_local",
        "policy_raw_seat_local_after_budget",
    }:
        return POLICY_RAW_ORDER_REPLAY_MODE
    return FORMAL_CURRENT_ORDER_REPLAY_MODE


def _build_offline_eval_result_rows(results: Mapping[str, object]) -> JsonRows:
    rows: JsonRows = []
    for result_key, payload in results.items():
        if not isinstance(payload, Mapping):
            continue
        held_add_coverage_ratio = (
            _safe_float_for_snapshot_seed(payload.get("held_add_experiment_coverage_ratio"))
            if payload.get("held_add_experiment_coverage_ratio") is not None
            else None
        )
        rows.append(
            {
                "result_key": str(result_key),
                "trader_type": str(payload.get("trader_type") or ""),
                "horizon": _int_or_zero(payload.get("horizon")),
                "window_start": str(payload.get("window_start") or ""),
                "window_end": str(payload.get("window_end") or ""),
                "plan_days_expected": _int_or_zero(payload.get("plan_days_expected")),
                "plan_days_present": _int_or_zero(payload.get("plan_days_present")),
                "plan_missing_days_count": _int_or_zero(payload.get("plan_missing_days_count")),
                "plan_coverage_ratio": _safe_float_for_snapshot_seed(payload.get("plan_coverage_ratio")),
                "universe_size": _int_or_zero(payload.get("universe_size")),
                "universe_dropped_count": _int_or_zero(payload.get("universe_dropped_count")),
                "universe_drop_ratio": _safe_float_for_snapshot_seed(payload.get("universe_drop_ratio")),
                "governed_days_present": _int_or_zero(payload.get("governed_days_present")),
                "held_add_experiment_days_present": _int_or_zero(payload.get("held_add_experiment_days_present")),
                "held_add_experiment_coverage_ratio": held_add_coverage_ratio,
            }
        )
    return rows


def _emit_offline_eval_pandera_alert(
    *,
    window_end: str,
    results: Mapping[str, object],
    enabled: bool | None = None,
    strictness: str = _PANDERA_WARNING_ONLY,
) -> str | None:
    rows = _build_offline_eval_result_rows(results)
    if not rows:
        return None
    report = validate_dataframe_contract(
        pd.DataFrame(rows),
        "trading_plan_offline_eval_result_rows",
        enabled=enabled,
    )
    if report is None or report.is_valid:
        return None
    runtime_root = svc.RUNTIME_DIR
    report_path = append_pandera_readonly_alert(
        source="zservices.trading.trading_plan_offline_evaluation_service",
        data_type="trading_plan_offline_eval_result_rows",
        contract_name="trading_plan_offline_eval_result_rows",
        report=report,
        extra={
            "module": "trading_plan_offline_evaluation_service_report_generators",
            "window_end": str(window_end or ""),
            "result_row_count": int(len(rows)),
            "strictness": str(strictness),
        },
        runtime_root=runtime_root,
    )
    messages = [str(getattr(issue, "message", "")).strip() for issue in report.issues[:5]]
    preview = "; ".join(msg for msg in messages if msg) or "unknown validation error"
    if strictness == _PANDERA_FAIL_FAST:
        raise ValueError(
            "trading_plan_offline_eval Pandera 契约校验失败并按 fail-fast 中止 "
            f"[window_end={window_end}, errors={int(report.error_files)}, preview={preview}, report_path={report_path or ''}]"
        )
    logger.warning(
        "trading_plan offline_eval Pandera 契约校验发现问题，但当前保持只读告警 "
        "[window_end=%s, errors=%s, preview=%s, report_path=%s]",
        str(window_end or ""),
        int(report.error_files),
        preview,
        str(report_path or ""),
    )
    return str(report_path or "")


def generate_paper_trading_last_report(
    *,
    plan_root: str = "reports/trader_plans",
    trader_type: str = "default",
    window_end: str | None = None,
    horizon: int = 60,
    retention_days: int = 90,
    apply_epoch_reset: bool = True,
    initial_account_snapshot_path: str | None = None,
    initial_account_snapshot: Mapping[str, object] | None = None,
    market_data_min_bars: int | None = None,
    available_plan_days: list[str] | None = None,
    lightweight: bool = False,
    write: bool = True,
) -> JsonDict:
    """Generate the paper-trading T+1 execution/replay monitoring report.

    The report state is a replay view, not the current formal account SSOT:
    - input: recorded trading_plan signals (per day)
    - execution: svc.RealDailyBacktestEngine (T+1 open) -> PaperTradingVenue
    - valuation: close (stable default for UI metrics)
    - formal current cash/positions come from ``account_events.jsonl`` and its
      derived ``account_snapshot_last.json`` with inline seat state;
      this report must never be read as a replacement for that chain.
    - this report never writes account events; formal fills are produced only by
      the single-day formal execution service.

    Output:
    - runtime_data/paper_trading_last.json (+ history)
    """
    plan_root_path = Path(plan_root)
    if isinstance(available_plan_days, list):
        days: list[date] = []
        for raw_day in available_plan_days:
            parsed_day = raw_day if isinstance(raw_day, date) else _svc_helper("_try_parse_iso_date")(raw_day)
            if parsed_day is not None:
                days.append(parsed_day)
        days = sorted(days)
    else:
        days = _svc_helper("_list_plan_days")(plan_root_path)
    if window_end is not None:
        wed = _svc_helper("_try_parse_iso_date")(window_end)
        if wed is None:
            return {
                "generated_at": _svc_helper("_utc_now_iso")(),
                "status": "error",
                "reasons": ["invalid_window_end"],
                "inputs": {"plan_root": str(plan_root_path).replace("\\", "/"), "window_end": str(window_end)},
            }
        window_end_day = wed
    else:
        if not days:
            return {
                "generated_at": _svc_helper("_utc_now_iso")(),
                "status": "no_data",
                "reasons": ["no_plan_days"],
                "inputs": {"plan_root": str(plan_root_path).replace("\\", "/")},
            }
        window_end_day = days[-1]

    window_end = window_end_day.isoformat()

    hz = int(horizon)
    if hz <= 0:
        hz = 60
    normalized_market_data_min_bars: int | None = None
    try:
        parsed_market_data_min_bars = int(market_data_min_bars) if market_data_min_bars is not None else 0
        if parsed_market_data_min_bars >= 2:
            normalized_market_data_min_bars = int(parsed_market_data_min_bars)
    except (TypeError, ValueError, OverflowError):
        normalized_market_data_min_bars = None

    # Resolve cost model and initial capital from SSOT config (consistent defaults).
    from config.unified_config_v2 import get_backtest_config

    bt = get_backtest_config()
    cost = _svc_helper("_resolve_cost_model_for_report")(
        plan_root=plan_root_path,
        window_end_day=window_end_day,
        commission=None,
        slippage=None,
    )

    ue = UnifiedTrainingEvaluator()
    run_id = uuid.uuid4().hex[:12]
    generated_at = _svc_helper("_utc_now_iso")()

    inputs: JsonDict = {
        "plan_root": str(plan_root_path).replace("\\", "/"),
        "trader_type": str(trader_type),
        "horizon": int(hz),
        "initial_capital": float(getattr(bt, "initial_capital", 0.0) or 0.0),
        "initial_account_snapshot_path": str(initial_account_snapshot_path or ""),
        "market_data_min_bars": normalized_market_data_min_bars,
        "commission": float(cost.commission),
        "slippage": float(cost.slippage),
        "cost_model_id": str(cost.model_id),
        "cost_model_source": str(cost.source),
    }
    reasons: list[str] = []
    out: JsonDict = {
        "run_id": run_id,
        "generated_at": generated_at,
        "status": "no_data",
        "reasons": reasons,
        "window_end": window_end,
        "inputs": inputs,
        "result": {},
    }

    plan_days_iso = [d.isoformat() for d in days if d.isoformat() <= window_end]
    if not plan_days_iso:
        reasons.append("no_plan_days_for_window_end")
        return out

    # Calendar is required; paper trading must not infer trading windows from plan directories.
    trading_days: list[str] = []
    calendar_meta: JsonDict = {}
    try:
        cal = _svc_helper("get_calendar_service")()
        start_guess = (window_end_day - timedelta(days=400)).isoformat()
        effective_plan_days = plan_days_iso[-hz:] if len(plan_days_iso) > hz else list(plan_days_iso)
        start_guess = str(effective_plan_days[0])
        inputs["calendar_start_guess_source"] = "plan_window_start"
        inputs["calendar_start_guess"] = str(start_guess)
        cal_result = cal.get_trading_days(start_date=start_guess, end_date=window_end)
        calendar_meta = {
            "source": getattr(cal_result.source, "value", str(cal_result.source)),
            "cache_hit": bool(cal_result.cache_hit),
            "error_message": cal_result.error_message,
        }
        if isinstance(cal_result.trading_days, list) and cal_result.trading_days:
            trading_days = [str(x) for x in cal_result.trading_days if str(x)]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        calendar_meta = {"error": str(exc)}
        trading_days = []

    if not trading_days:
        out["calendar"] = calendar_meta
        reasons.append("trading_calendar_unavailable")
        return out

    out["calendar"] = calendar_meta

    days2 = [d for d in trading_days if d <= window_end]
    if not days2:
        reasons.append("calendar_empty_for_window_end")
        return out
    days2 = days2[-hz:] if len(days2) > hz else list(days2)

    # If the system has fewer plan-day directories than the requested horizon,
    # use the available plan-day window to avoid "pre-system-start" cash dilution.
    # We keep calendar_meta for observability, but the effective evaluation window becomes plan-based.
    if plan_days_iso and len(plan_days_iso) < hz:
        inputs["window_mode"] = "available_plan_days_window"
        inputs["plan_days_available"] = int(len(plan_days_iso))
        inputs["calendar_days_available"] = int(len(days2))
        calendar_meta["effective_window_mode"] = "available_plan_days_window"
        days2 = list(plan_days_iso)
    else:
        inputs["window_mode"] = "calendar_trading_days"

    initial_snapshot_payload: JsonDict | None = None
    if isinstance(initial_account_snapshot, Mapping):
        initial_snapshot_payload = dict(initial_account_snapshot)
    else:
        snapshot_path_text = str(initial_account_snapshot_path or "").strip()
        if snapshot_path_text:
            snapshot_payload = _svc_helper("_try_read_json_dict")(Path(snapshot_path_text))
            if isinstance(snapshot_payload, dict):
                initial_snapshot_payload = dict(snapshot_payload)
                inputs["initial_account_snapshot_loaded"] = True
            else:
                inputs["initial_account_snapshot_loaded"] = False
                inputs["initial_account_snapshot_load_error"] = "snapshot_not_found_or_invalid"

    window_start = days2[0]
    window_end2 = days2[-1]
    out["window_start"] = window_start
    out["window_end"] = window_end2

    # Apply epoch reset marker (facts-only): start the replay from reset_day with a new initial capital.
    epoch = _svc_helper("_load_account_epoch")() if bool(apply_epoch_reset) else {}
    reset_day = _svc_helper("_resolve_epoch_reset_day")(epoch)
    if reset_day:
        if reset_day > window_end2:
            out["status"] = "no_data"
            reasons.append("epoch_reset_after_window_end")
            out["epoch"] = {"epoch_id": epoch.get("epoch_id"), "reset_day": reset_day}
            return out
        days2 = [d for d in days2 if d >= reset_day]
        if not days2:
            out["status"] = "no_data"
            reasons.append("epoch_window_empty_after_reset")
            out["epoch"] = {"epoch_id": epoch.get("epoch_id"), "reset_day": reset_day}
            return out
        window_start = days2[0]
        out["window_start"] = window_start
        out["epoch"] = {"epoch_id": epoch.get("epoch_id"), "reset_day": reset_day}
        try:
            ic = _safe_float_for_snapshot_seed(epoch.get("initial_capital"))
        except (TypeError, ValueError, OverflowError):
            ic = 0.0
        if ic > 0.0:
            inputs["initial_capital"] = float(ic)
        if len(days2) < 2:
            missing_days_before_replay: list[str] = []
            uni_syms_before_replay: list[str] = []
            for d in days2:
                p = _svc_helper("_plan_path_for")(
                    plan_root=plan_root_path,
                    as_of=date.fromisoformat(d),
                    trader_type=str(trader_type),
                )
                payload = _svc_helper("_try_read_json_dict")(p)
                if payload is None:
                    missing_days_before_replay.append(d)
                    continue
                sig_list = _svc_helper("_extract_signals_list")(payload)
                uni_syms_before_replay.extend([str(x.get("symbol") or "") for x in sig_list])

            expected_days = int(len(days2))
            missing_cnt = int(len(missing_days_before_replay))
            present_days = int(max(0, expected_days - missing_cnt))
            universe_before_replay = _svc_helper("_dedup_keep_order")([s for s in uni_syms_before_replay if s])

            out["status"] = "ok"
            out["purpose"] = "paper_replay_epoch_cold_start"
            out["window_start"] = str(days2[0])
            out["window_end"] = str(days2[-1])
            out["missing_days"] = list(missing_days_before_replay)
            out["plan_days_expected"] = expected_days
            out["plan_days_present"] = present_days
            out["plan_missing_days_count"] = missing_cnt
            out["plan_coverage_ratio"] = (
                float(present_days) / float(expected_days) if expected_days > 0 else 0.0
            )
            out["universe"] = universe_before_replay
            out["universe_size"] = int(len(universe_before_replay))
            inputs["effective_window_trading_days"] = expected_days
            inputs["min_effective_window_trading_days_for_replay"] = 2
            seed_capital = _safe_float_for_snapshot_seed(inputs.get("initial_capital"))
            cold_start_portfolio_history = [
                {
                    "date": str(days2[-1]),
                    "cash": seed_capital,
                    "portfolio_value": seed_capital,
                    "positions": {},
                }
            ]
            out["result"] = {
                "metrics": {
                    "success": False,
                    "reason": "new_formal_epoch_initial_state",
                },
                "metrics_basic": {
                    "success": False,
                    "reason": "new_formal_epoch_initial_state",
                },
                "metrics_periodic": {
                    "success": False,
                    "reason": "insufficient_portfolio_history",
                },
                "portfolio_history": cold_start_portfolio_history,
                "trade_history": [],
                "order_history": [],
                "facts_only": True,
                "replay_available": False,
                "account_source": "account_epoch_initial_state",
            }
            if write:
                _svc_helper("_cleanup_paper_history")(retention_days=int(retention_days))
                _svc_helper("_safe_write_json")(svc.PAPER_OUT_LAST, out)
                svc.PAPER_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
                hist_path = svc.PAPER_OUT_HIST_DIR / f"{out['window_end']}_{run_id}_paper_trading.json"
                _svc_helper("_safe_write_json")(hist_path, out)
                out.setdefault("artifacts", {})
                if isinstance(out["artifacts"], dict):
                    out["artifacts"]["last"] = str(svc.PAPER_OUT_LAST).replace("\\", "/")
                    out["artifacts"]["history"] = str(hist_path).replace("\\", "/")
            return out

    initial_snapshot_ignore_reason = _resolve_initial_snapshot_ignore_reason(
        snapshot=initial_snapshot_payload,
        epoch=epoch if isinstance(epoch, dict) else None,
    )
    if initial_snapshot_ignore_reason:
        inputs["initial_account_snapshot_ignored"] = True
        inputs["initial_account_snapshot_ignored_reason"] = str(initial_snapshot_ignore_reason)
        initial_snapshot_payload = None

    if _is_official_team_paper_replay(plan_root=plan_root_path, trader_type=str(trader_type)):
        if isinstance(initial_snapshot_payload, dict):
            inputs["initial_account_snapshot_ignored"] = True
            inputs["initial_account_snapshot_ignored_reason"] = (
                "official_team_paper_replay_forbids_external_initial_snapshot"
            )
        initial_snapshot_payload = None

    # The backtest engine seeds the venue from the accepted snapshot, so the
    # report input must use the same portfolio-value denominator. Keeping the
    # global backtest default here would mislabel snapshot-seeded diagnostics.
    if isinstance(initial_snapshot_payload, dict):
        snapshot_total = _safe_float_for_snapshot_seed(
            initial_snapshot_payload.get("current_portfolio_value")
        )
        snapshot_cash = _safe_float_for_snapshot_seed(initial_snapshot_payload.get("cash"))
        snapshot_initial_capital = snapshot_total if snapshot_total > 0.0 else snapshot_cash
        if snapshot_initial_capital > 0.0:
            inputs["initial_capital"] = float(snapshot_initial_capital)

    # Build signals_by_date and universe from recorded plan files.
    #
    # Important monitoring semantics:
    # - Missing plan file != "all cash" in reality. Most operators would keep holdings if no new plan is generated.
    # - For monitoring correctness, we carry-forward the most recent available plan signals on missing days.
    # - We still record missing_days as a *decision-chain gap* (needs operator action), and expose coverage stats.
    signals_by_date: dict[str, JsonRows] = {}
    raw_signals_by_date: dict[str, JsonRows] = {}
    execution_meta_by_date: dict[str, JsonDict] = {}
    valid_decision_days_by_date: dict[str, bool] = {}
    uni_syms: list[str] = []
    missing_days: list[str] = []
    carried_forward_days: list[str] = []
    # Track symbols across the effective window so we can express "dropped" targets as 0.0
    # and allow the replay engine to generate sell orders. Without this, holdings can only grow
    # because absent symbols would never be sold (signals are target positions, not buy-only hints).
    tracked_symbols: set[str] = set()
    last_known_signals: JsonRows | None = None
    last_known_raw_signals: JsonRows | None = None
    next_trading_day_by_plan_day: dict[str, str] = {}
    for idx, day_value in enumerate(days2[:-1]):
        next_trading_day_by_plan_day[str(day_value)] = str(days2[idx + 1])
    for d in days2:
        p = _svc_helper("_plan_path_for")(plan_root=plan_root_path, as_of=date.fromisoformat(d), trader_type=str(trader_type))
        payload = _svc_helper("_try_read_json_dict")(p)
        if payload is None:
            missing_days.append(d)
            # Carry-forward the last known plan signals (monitoring-friendly); if none, stay cash-only.
            if last_known_signals is not None:
                signals_by_date[d] = list(last_known_signals)
                raw_signals_by_date[d] = list(last_known_raw_signals or [])
                carried_forward_days.append(d)
                uni_syms.extend([str(x.get("symbol") or "") for x in last_known_signals])
            else:
                signals_by_date[d] = []
                raw_signals_by_date[d] = []
            continue
        sig_list = _svc_helper("_extract_signals_list")(payload)
        orders_list = _svc_helper("_extract_orders_list")(payload)
        valid_decision_days_by_date[d] = _has_complete_rl_serving_decision(payload)
        raw_signals_by_date[d] = list(sig_list)
        s_engine = _svc_helper("_signals_to_engine_format")(sig_list)
        full_signals, tracked_symbols = _svc_helper("_expand_replay_signals_with_zero_targets")(
            engine_signals=s_engine,
            tracked_symbols=tracked_symbols,
        )
        signals_by_date[d] = full_signals
        uni_syms.extend([str(x.get("symbol") or "") for x in full_signals])
        last_known_signals = list(full_signals)
        last_known_raw_signals = list(sig_list)
        execution_day = next_trading_day_by_plan_day.get(str(d))
        if execution_day:
            execution_meta_by_date[execution_day] = {
                "signals": list(sig_list),
                "orders": list(orders_list),
                "plan_day": str(d),
            }

    universe = _svc_helper("_dedup_keep_order")([s for s in uni_syms if s])
    if isinstance(initial_snapshot_payload, dict):
        positions = _dict_or_empty(initial_snapshot_payload.get("positions"))
        snapshot_symbols = [str(sym).strip() for sym in positions.keys() if str(sym).strip()]
        if snapshot_symbols:
            universe = _svc_helper("_dedup_keep_order")([*universe, *snapshot_symbols])
            inputs["initial_account_snapshot_position_symbols"] = list(snapshot_symbols)
    out["missing_days"] = list(missing_days)
    # Plan coverage (facts-only): missing_days here means missing *plan files*,
    # not missing market data. This is critical for interpreting metrics.
    expected_days = int(len(days2))
    missing_cnt = int(len(missing_days))
    present_days = int(max(0, expected_days - missing_cnt))
    out["plan_days_expected"] = expected_days
    out["plan_days_present"] = present_days
    out["plan_missing_days_count"] = missing_cnt
    out["plan_coverage_ratio"] = (
        float(present_days) / float(expected_days) if expected_days > 0 else 0.0
    )
    out["universe"] = universe
    out["universe_size"] = int(len(universe))
    is_official_order_ssot = _is_official_team_paper_replay(plan_root=plan_root_path, trader_type=str(trader_type))
    if not universe:
        # Cash-only report: still useful as an account SSOT (e.g., right after reset).
        cash_events_by_date = _svc_helper("_load_cash_events_by_date")(
            start_date=str(window_start),
            end_date=str(window_end2),
            include_formal_accounting=bool(is_official_order_ssot),
        )
        cash = _safe_float_for_snapshot_seed(inputs.get("initial_capital"))
        cash_only_portfolio_history: JsonRows = []
        prev_value: float | None = None
        daily_returns: list[float] = []
        for d in days2:
            for ev in cash_events_by_date.get(d, []) if cash_events_by_date else []:
                typ = str(ev.get("type") or "").strip().lower()
                amt = _safe_float_for_snapshot_seed(ev.get("amount"))
                if amt <= 0.0:
                    continue
                cash = cash + amt if typ == "deposit" else cash - amt
            value_dt = float(cash)
            if prev_value is not None and prev_value > 0.0:
                daily_returns.append((value_dt / prev_value) - 1.0)
            prev_value = value_dt
            cash_only_portfolio_history.append(
                {
                    "date": str(d),
                    "timestamp": f"{d}T15:00:00",
                    "portfolio_value": float(value_dt),
                    "cash": float(cash),
                    "positions": {},
                }
            )
        res = {
            "start_date": str(window_start),
            "end_date": str(window_end2),
            "daily_returns": daily_returns,
            "portfolio_history": cash_only_portfolio_history,
            "trade_history": [],
            "order_history": [],
            "cash_events_applied": [
                {"date": k, "events": v} for k, v in sorted(cash_events_by_date.items())
            ]
            if cash_events_by_date
            else [],
        }
        out["status"] = "ok"
        out["result"] = {
            "raw": {k: res.get(k) for k in ["start_date", "end_date", "daily_returns"]},
            "metrics_basic": compute_basic_metrics(res),
            "metrics_periodic": _svc_helper("_compute_periodic_return_summaries_from_portfolio_history")(
                cash_only_portfolio_history
            ),
            "portfolio_history": cash_only_portfolio_history,
            "trade_history": [],
            "order_history": [],
            "facts_only": True,
        }
        if write:
            _svc_helper("_cleanup_paper_history")(retention_days=int(retention_days))
            _svc_helper("_safe_write_json")(svc.PAPER_OUT_LAST, out)
            svc.PAPER_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
            hist_path = svc.PAPER_OUT_HIST_DIR / f"{window_end}_{run_id}_paper_trading.json"
            _svc_helper("_safe_write_json")(hist_path, out)
            out.setdefault("artifacts", {})
            if isinstance(out["artifacts"], dict):
                out["artifacts"]["last"] = str(svc.PAPER_OUT_LAST).replace("\\", "/")
                out["artifacts"]["history"] = str(hist_path).replace("\\", "/")
        return out

    # Optional pre-filter: drop symbols that do not fully cover the trading calendar
    # for the evaluation window. This keeps the report usable in the presence of
    # partial local data, while still being explicit (status=partial_data).
    #
    # Important: we do NOT silently fill gaps; dropped symbols are recorded in SSOT.
    dropped: JsonRows = []
    try:
        from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready

        ctx = {"engine": "paper_trading_replay", "universe_size": int(len(universe))}
        cal_days = ensure_trading_calendar_ready(
            start_date=str(window_start),
            end_date=str(window_end2),
            context=ctx,
        )
        cal_set = set(str(x) for x in cal_days)

        mgr = get_local_unified_data_manager()
        kept: set[str] = set(str(s) for s in universe)
        for sym in list(universe):
            try:
                df = mgr.get_stock_data(symbol=str(sym), start_date=str(window_start), end_date=str(window_end2))
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
                df = None
            if df is None or not isinstance(df, pd.DataFrame) or df.empty:
                kept.discard(str(sym))
                dropped.append({"symbol": str(sym), "reason": "market_data_missing"})
                continue

            market_df = df.copy()
            if "date" in market_df.columns:
                market_df["date"] = pd.to_datetime(market_df["date"], errors="coerce")
                market_df = market_df.dropna(subset=["date"]).set_index("date")
            elif "trade_date" in market_df.columns:
                market_df["trade_date"] = pd.to_datetime(market_df["trade_date"], errors="coerce")
                market_df = market_df.dropna(subset=["trade_date"]).set_index("trade_date")
            elif not isinstance(market_df.index, pd.DatetimeIndex):
                kept.discard(str(sym))
                dropped.append({"symbol": str(sym), "reason": "missing_date_index"})
                continue

            try:
                market_df.index = pd.to_datetime(market_df.index, errors="coerce").normalize()
                market_df = market_df.loc[market_df.index.notna()]
            except (TypeError, ValueError, AttributeError):
                pass

            available = {x.strftime("%Y-%m-%d") for x in market_df.index.to_list()}
            missing = sorted([x for x in cal_set if x not in available])
            if missing:
                kept.discard(str(sym))
                dropped.append(
                    {
                        "symbol": str(sym),
                        "reason": "market_data_missing_trading_days",
                        "missing_count": int(len(missing)),
                        "missing_sample": missing[:10],
                    }
                )

        if dropped:
            out["universe_dropped"] = list(dropped)
            out["universe_dropped_count"] = int(len(dropped))

            # Filter signals and universe.
            for k, sigs in list(signals_by_date.items()):
                if not isinstance(sigs, list) or not sigs:
                    continue
                signals_by_date[k] = [row for row in sigs if str(row.get("symbol") or "") in kept]

            universe = [s for s in universe if str(s) in kept]
            out["universe"] = universe
            out["universe_size"] = int(len(universe))
            if not universe:
                reasons.append("universe_empty_after_drop_missing_data")
                return out
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        # Best-effort: do not block report generation due to filter issues;
        # the engine will fail-fast later if needed.
        out["universe_filter_error"] = str(exc)

    portfolio_history: JsonRows
    trade_history: JsonRows
    order_history: JsonRows
    result_raw: JsonDict
    result_payload: JsonDict
    execution_diagnostics_source: JsonDict

    if is_official_order_ssot:
        replay = _svc_helper("_build_official_order_based_paper_replay")(
            execution_meta_by_date=execution_meta_by_date,
            days=list(days2),
            initial_capital=_safe_float_for_snapshot_seed(inputs.get("initial_capital")),
            commission=float(cost.commission),
            slippage=float(cost.slippage),
        )
        portfolio_history = _json_rows_or_empty(replay.get("portfolio_history"))
        trade_history = _json_rows_or_empty(replay.get("trade_history"))
        order_history = _json_rows_or_empty(replay.get("order_history"))
        result_raw = {
            "start_date": str(window_start),
            "end_date": str(window_end2),
            "daily_returns": replay.get("daily_returns") if isinstance(replay.get("daily_returns"), list) else [],
        }
        execution_diagnostics_source = {
            "portfolio_history": portfolio_history,
            "trade_history": trade_history,
            "order_history": order_history,
            "engine_facts": {},
        }
        out["status"] = "partial_data" if dropped else "ok"
        result_payload = {
            "raw": result_raw,
            "metrics_basic": compute_basic_metrics(execution_diagnostics_source),
            "portfolio_history": portfolio_history,
            "trade_history": trade_history,
            "order_history": order_history,
            "facts_only": True,
            "replay_mode": "official_order_based_v1",
            "execution_semantics": str(replay.get("execution_semantics") or ""),
            "buy_quantity_contract_version": str(replay.get("buy_quantity_contract_version") or ""),
            "blocked_order_count": _int_or_zero(replay.get("blocked_order_count")),
            "blocked_orders_preview": _list_or_empty(replay.get("blocked_orders"))[:10],
        }
        out["result"] = result_payload
    else:
        cfg = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.PAPER_TRADING,
            symbol=universe[0],
            start_date=window_start,
            end_date=window_end2,
            initial_capital=_safe_float_for_snapshot_seed(inputs.get("initial_capital")),
            commission=float(cost.commission),
            slippage=float(cost.slippage),
            evaluator_specific_config={
                "universe": universe,
                "cash_events_by_date": _svc_helper("_load_cash_events_by_date")(
                    start_date=str(window_start),
                    end_date=str(window_end2),
                    include_formal_accounting=bool(is_official_order_ssot),
                ),
                "market_data_min_bars": normalized_market_data_min_bars,
                "initial_account_snapshot": (
                    dict(initial_snapshot_payload)
                    if isinstance(initial_snapshot_payload, dict) and initial_snapshot_payload
                    else None
                ),
            },
            metadata={
                "source": "zservices.trading.trading_plan_offline_evaluation_service",
                "purpose": "paper_trading_monitoring_only",
                "trader_type": str(trader_type),
                "horizon": int(hz),
                "universe_size": int(len(universe)),
                "valuation": "close",
            },
        )

        try:
            from zinfra.utils.offline_mode import enforce_offline_env

            with enforce_offline_env(reason="paper_trading_replay", enabled=True):
                backtest_res = _svc_helper("_run_backtest_via_unified")(
                    ue,
                    config=cfg,
                    strategy_instance=_svc_helper("ReplaySignalsStrategy")(
                        signals_by_date=signals_by_date,
                        name="PaperTradingReplay",
                    ),
                )
        except OFFLINE_REPORT_BEST_EFFORT_EXCEPTIONS as exc:
            out["status"] = "error"
            try:
                from zservices.preflight.data_readiness_service import DataReadinessError

                if isinstance(exc, DataReadinessError):
                    reasons.append(f"data_readiness:{exc.issue.code}")
                    out["data_readiness_issue"] = {
                        "code": str(exc.issue.code),
                        "message": str(exc.issue.message),
                        "details": dict(exc.issue.details or {}),
                    }
                else:
                    reasons.append(f"paper_trading_error:{exc}")
            except (ImportError, AttributeError):
                reasons.append(f"paper_trading_error:{exc}")

            out["result"] = {"metrics": {"success": False, "reason": str(exc)}}
            if write:
                _svc_helper("_cleanup_paper_history")(retention_days=int(retention_days))
                _svc_helper("_safe_write_json")(svc.PAPER_OUT_LAST, out)
            return out

        portfolio_history = _json_rows_or_empty(getattr(backtest_res, "portfolio_history", None))
        trade_history = _json_rows_or_empty(getattr(backtest_res, "trade_history", None))
        ef = _svc_helper("_extract_engine_facts")(backtest_res)
        oh = ef.get("order_history")
        order_history = _json_rows_or_empty(oh)
        result_raw = {
            "start_date": getattr(backtest_res, "start_date", "") or ef.get("start_date") or str(window_start),
            "end_date": getattr(backtest_res, "end_date", "") or ef.get("end_date") or str(window_end2),
            "daily_returns": ef.get("daily_returns"),
        }
        execution_diagnostics_source = {
            "portfolio_history": portfolio_history,
            "trade_history": trade_history,
            "order_history": order_history,
            "engine_facts": dict(ef),
        }
        out["status"] = "partial_data" if dropped else "ok"
        result_payload = {
            "raw": result_raw,
            "metrics_basic": compute_basic_metrics(backtest_res),
            "portfolio_history": portfolio_history,
            "trade_history": trade_history,
            "order_history": order_history,
            "facts_only": True,
        }
        out["result"] = result_payload
    if not bool(lightweight):
        result_payload["metrics_periodic"] = _svc_helper("_compute_periodic_return_summaries_from_portfolio_history")(portfolio_history)

    try:
        diag = _svc_helper("_extract_execution_diagnostics")(
            result=execution_diagnostics_source,
            signals_by_date=signals_by_date,
            window_end=str(window_end2),
        )
        if isinstance(diag, dict) and bool(lightweight):
            result_payload["execution_diagnostics"] = dict(diag)
        elif isinstance(diag, dict):
            diag["plan_coverage"] = {
                "horizon_requested": int(hz),
                "window_start": str(window_start),
                "window_end": str(window_end2),
                "plan_days_expected": int(expected_days),
                "plan_days_present": int(present_days),
                "plan_missing_days_count": int(missing_cnt),
                "plan_coverage_ratio": _safe_float_for_snapshot_seed(out.get("plan_coverage_ratio")),
                "missing_days_sample": list(missing_days[:10]),
                "missing_days_handling": "carry_forward_last_plan",
                "carried_forward_days_count": int(len(carried_forward_days)),
                "carried_forward_days_sample": list(carried_forward_days[:10]),
                "window_mode": str(inputs.get("window_mode") or ""),
                "facts_only": True,
            }
            # Attach last-day market/policy context (facts-only) so UI can explain "why light/cash is ok".
            try:
                last_plan_path = _svc_helper("_plan_path_for")(
                    plan_root=plan_root_path,
                    as_of=date.fromisoformat(str(window_end2)),
                    trader_type=str(trader_type),
                )
                last_payload = _svc_helper("_try_read_json_dict")(last_plan_path)
                if isinstance(last_payload, dict):
                    last_diag = _dict_or_empty(last_payload.get("diagnostics"))
                    me = _dict_or_empty(last_diag.get("market_env"))
                    pol = _dict_or_empty(last_diag.get("trading_policy"))
                    budgets = _dict_or_empty(pol.get("budgets"))
                    diag["plan_context_last_day"] = {
                        "facts_only": True,
                        "as_of_date": str(window_end2),
                        "plan_path": str(last_plan_path).replace("\\", "/"),
                        "market_env": {
                            "status": str(me.get("status") or "").strip().lower(),
                            "environment": me.get("environment"),
                            "trend_direction": me.get("trend_direction"),
                            "volatility_state": me.get("volatility_state"),
                            "confidence": me.get("confidence"),
                            "risk_level": me.get("risk_level"),
                            "index_symbol": me.get("index_symbol"),
                        },
                        "trading_policy": {
                            "status": str(pol.get("status") or "").strip().lower(),
                            "policy_version": pol.get("policy_version"),
                            "risk_level": pol.get("risk_level"),
                            "target_cash_ratio": budgets.get("target_cash_ratio"),
                            "max_daily_turnover_buy": budgets.get("max_daily_turnover_buy"),
                            "max_daily_turnover_sell": budgets.get("max_daily_turnover_sell"),
                        },
                    }
            except (TypeError, ValueError, AttributeError):  # pragma: no cover
                pass
            # Make plan coverage actionable: filesystem buckets + scheduler history correlation.
            try:
                pc = diag.get("plan_coverage")
                if isinstance(pc, dict):
                    pc["fs_diagnostics"] = _svc_helper("_build_plan_fs_diagnostics")(
                        plan_root=plan_root_path,
                        expected_days=list(days2),
                        trader_type=str(trader_type),
                    )
                    try:
                        from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir

                        hist_dir = Path(resolve_history_dir())
                        pc["scheduler_history"] = _svc_helper("_build_trader_plan_export_history_diagnostics")(
                            history_dir=hist_dir,
                            expected_days=list(days2),
                        )
                    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):  # pragma: no cover
                        pass
            except (RuntimeError, OSError, TypeError, ValueError, AttributeError):  # pragma: no cover
                pass

            # Prepend a clear hint so operators don't misread "missing plan days" as "strategy is idle".
            hints = _list_or_empty(diag.get("hints"))
            if int(missing_cnt) > 0:
                hints = list(hints)
                hints.insert(
                    0,
                    (
                        f"计划缺失：{present_days}/{expected_days} 天有落盘计划（缺失 {missing_cnt} 天）。"
                        "为避免把指标稀释成“默认全现金”，回放在缺计划日会沿用上一交易日计划（如有）。"
                        "但缺计划本身仍是决策链路缺口：指标可能代表“沿用旧计划”而非最新计划。"
                        "建议：确保每个交易日都生成 current formal team plan；必要时回填缺失日期的正式 team 计划产物。"
                    ),
                )
                # If directories exist but the current-formal team artifact is missing, call it out explicitly.
                try:
                    pc2 = diag.get("plan_coverage")
                    fsd = pc2.get("fs_diagnostics") if isinstance(pc2, dict) else None
                    if isinstance(fsd, dict):
                        counts = _dict_or_empty(fsd.get("counts"))
                        missing_file = _int_or_zero(counts.get("missing_plan_file"))
                        if missing_file > 0:
                            samples = _dict_or_empty(fsd.get("samples"))
                            s = _list_or_empty(samples.get("missing_plan_file"))
                            s2 = "、".join([str(x) for x in s[:5] if str(x)])
                            hints.insert(
                                1,
                                (
                                    f"存在日期目录但缺少 current formal team plan：{missing_file} 天。"
                                    "canonical 主读口固定应为 trading_plan_final.json；若看到 trading_plan_default.json，只能按已退役历史物理文件事实理解，不再作为 official 运行时读回入口。"
                                    + (f"样例: {s2}。" if s2 else "")
                                    + "建议：对这些日期重新执行 TRADER_PLAN_EXPORT 回填正式 team 计划产物（不改变真实交易语义）。"
                                ),
                            )
                except (TypeError, ValueError, AttributeError):  # pragma: no cover
                    pass
            diag["hints"] = hints
        out_result = out.get("result")
        if isinstance(out_result, dict) and isinstance(diag, dict):
            out_result["execution_diagnostics"] = dict(diag)
    except (TypeError, ValueError, AttributeError):  # pragma: no cover
        pass

    if bool(lightweight):
        return out

    accounting_payload: JsonDict = {}
    out["accounting"] = accounting_payload
    accounting_payload["paper_fill_source"] = {
        "facts_only": True,
        "source_scope": "evidence_only_plan",
        "account_ledger_write": False,
        "block_reason": "paper_report_is_read_only",
    }

    if write:
        accounting_payload["paper_fill_ingest"] = {
            "status": "skipped",
            "reason": "paper_report_is_read_only",
            "facts_only": True,
        }
        _svc_helper("_cleanup_paper_history")(retention_days=int(retention_days))
        _svc_helper("_safe_write_json")(svc.PAPER_OUT_LAST, out)
        svc.PAPER_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        hist_path = svc.PAPER_OUT_HIST_DIR / f"{window_end}_{run_id}_paper_trading.json"
        _svc_helper("_safe_write_json")(hist_path, out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(svc.PAPER_OUT_LAST).replace("\\", "/")
            out["artifacts"]["history"] = str(hist_path).replace("\\", "/")

    return out


def generate_trading_plan_offline_evaluation_report(
    *,
    plan_root: str = "reports/trader_plans",
    window_end: str | None = None,
    trader_types: list[str] | None = None,
    horizons: list[int] | None = None,
    initial_capital: float = 200000.0,
    commission: float | None = None,
    slippage: float | None = None,
    equal_weight: svc.EqualWeightConfig | None = None,
    index_symbol: str | None = "000300.SH",
    retention_days: int = 90,
    write: bool = True,
    write_last: bool = False,
    write_history: bool = False,
    cleanup_history: bool = True,
    evidence_mode: str | None = None,
    alignment_mode: str | None = None,
    evaluation_target_source: str = "formal_current",
    pandera_enabled: bool | None = None,
    pandera_strictness: str = _PANDERA_WARNING_ONLY,
    trajectory_output_dir: str | None = None,
    frozen_execution_market_snapshots: Mapping[str, Mapping[str, object]] | None = None,
    frozen_execution_cost_model: _ResolvedCostModelLike | None = None,
) -> JsonDict:
    # A frozen execution snapshot is valid for either current lane.  The
    # target source determines which order replay semantics consume it; the
    # two lanes must remain distinct and all other combinations stay closed.
    if frozen_execution_market_snapshots is not None and (
        _resolve_order_ssot_replay_mode(
            evidence_mode=evidence_mode,
            alignment_mode=alignment_mode,
            evaluation_target_source=evaluation_target_source,
        )
        not in {POLICY_RAW_ORDER_REPLAY_MODE, FORMAL_CURRENT_ORDER_REPLAY_MODE}
    ):
        raise ValueError("frozen_execution_market_requires_policy_raw_order_replay")
    if write_last or write_history:
        raise ValueError(
            "legacy_offline_eval_artifact_write_retired:"
            "use_production_aligned_replay_research_snapshot"
        )
    plan_root_path = Path(plan_root)
    days_all = _svc_helper("_list_plan_days")(plan_root_path)
    if not days_all:
        raise RuntimeError(f"No plan day directories found under: {plan_root_path}")

    # Support backfill / deterministic replay by allowing callers to request a specific window_end.
    # NOTE: an explicit window_end is a strict trading-day request; missing plan dirs must fail
    # visibly instead of reusing older plans and producing stale evaluation facts.
    if window_end is not None:
        wed = _svc_helper("_try_parse_iso_date")(window_end)
        if wed is None:
            raise RuntimeError(f"Invalid window_end: {window_end}")
        if wed not in days_all:
            available_leq = [d for d in days_all if d <= wed]
            latest_leq = available_leq[-1].isoformat() if available_leq else ""
            raise RuntimeError(
                "requested window_end plan day missing: "
                f"plan_root={plan_root_path} window_end={window_end} latest_available_leq={latest_leq}"
            )
        else:
            days = [d for d in days_all if d <= wed]
            window_end_day = wed
            window_end_resolution: JsonDict = {
                "requested_window_end": str(window_end),
                "resolved_window_end_day": wed.isoformat(),
                "reason": "requested_day_exists",
            }
        window_end = window_end_day.isoformat()
    else:
        days = list(days_all)
        window_end_day, window_end_resolution = _svc_helper("_resolve_window_end_day_from_plan_dirs")(days=days)
        window_end = window_end_day.isoformat()

    tt = trader_types or ["default", "stable", "trend", "opportunistic", "explorer"]
    # keep deterministic
    trader_types_norm = _svc_helper("_dedup_keep_order")([str(x) for x in tt if str(x)]) or ["default"]

    hz = horizons or [25]
    horizons_norm = [int(x) for x in hz if int(x) > 0]
    if not horizons_norm:
        horizons_norm = [25]

    ew_cfg = equal_weight or svc.EqualWeightConfig()

    ue = UnifiedTrainingEvaluator()
    run_id = uuid.uuid4().hex[:12]
    generated_at = _svc_helper("_utc_now_iso")()
    cost = frozen_execution_cost_model
    if cost is None:
        cost = _svc_helper("_resolve_cost_model_for_report")(
            plan_root=plan_root_path,
            window_end_day=window_end_day,
            commission=commission,
            slippage=slippage,
        )

    inputs: JsonDict = {
        "plan_root": str(plan_root_path).replace("\\", "/"),
        "available_days": [d.isoformat() for d in days],
        "window_end_resolution": dict(window_end_resolution),
        "pandera_readonly_alerts_path": str(
            get_pandera_readonly_alerts_path(runtime_root=svc.RUNTIME_DIR)
        ).replace("\\", "/"),
        "pandera_validation_strictness": _normalize_pandera_strictness(pandera_strictness),
    }
    trajectory_dir_text = str(trajectory_output_dir or "").strip()
    trajectory_dir = Path(trajectory_dir_text) if trajectory_dir_text else None
    inputs["trajectory_capture"] = {
        "status": "requested" if trajectory_dir is not None else "not_requested",
        "output_dir": str(trajectory_dir).replace("\\", "/") if trajectory_dir is not None else "",
        "scope": "candidate_only",
        "facts_only": True,
    }
    config_payload: JsonDict = {
        "initial_capital": float(initial_capital),
        "commission": float(cost.commission),
        "slippage": float(cost.slippage),
        "cost_model_id": str(cost.model_id),
        "cost_model_source": str(cost.source),
        "execution_snapshot": _svc_helper("_build_execution_snapshot")(
            commission=float(cost.commission),
            slippage=float(cost.slippage),
        ),
        "equal_weight": {
            "enabled": bool(ew_cfg.enabled),
            "diagnostic_only": True,
            "target_gross_exposure": float(ew_cfg.target_gross_exposure),
            "max_position_size": float(ew_cfg.max_position_size),
        },
        "horizons": horizons_norm,
        "trader_types": trader_types_norm,
        "retention_days": int(retention_days),
    }
    results_payload: JsonDict = {}
    out: JsonDict = {
        "run_id": run_id,
        "generated_at": generated_at,
        "window_end": window_end,
        "inputs": inputs,
        "config": config_payload,
        "results": results_payload,
    }
    pandera_mode = _normalize_pandera_strictness(pandera_strictness)

    # --- Team/default arbitration weight policy snapshot (facts-only) ---
    #
    # Goal (A4): Make "off vs shadow/apply" decision non-interactive and reproducible without
    # inventing a new backtest tool/口径. We *only* read the already-generated plan SSOT.
    def _build_team_arbitration_weight_policy_compare(
        *,
        arbitration_weights_diag: Mapping[str, object],
        plan_path: str,
        as_of_date: str,
    ) -> TeamArbitrationWeightPolicyComparePayload:
        aw = dict(arbitration_weights_diag or {})
        me = _dict_or_empty(aw.get("market_env_bias"))
        weights_effective = _dict_or_empty(aw.get("weights"))
        weights_base = _dict_or_empty(me.get("weights_base"))
        weights_shadow = _dict_or_empty(me.get("weights_shadow"))

        # Best-effort: if weights_base is absent, use effective weights as "base" (safe for off/shadow).
        if not weights_base and weights_effective:
            weights_base = dict(weights_effective)

        delta: dict[str, float] = {}
        delta_abs_max = 0.0
        if weights_base and weights_shadow:
            for tr, w0 in weights_base.items():
                try:
                    d = _safe_float_for_snapshot_seed(weights_shadow.get(tr)) - _safe_float_for_snapshot_seed(w0)
                except (TypeError, ValueError, OverflowError):
                    d = 0.0
                delta[str(tr)] = float(d)
                try:
                    delta_abs_max = float(max(delta_abs_max, abs(float(d))))
                except (TypeError, ValueError, OverflowError):
                    pass

        return {
            "status": "ok",
            "as_of_date": str(as_of_date),
            "plan_path": str(plan_path).replace("\\", "/"),
            "weights_effective": dict(weights_effective),
            "market_env_bias": {
                "mode": str(me.get("mode") or ""),
                "status": str(me.get("status") or ""),
                "reason": me.get("reason"),
                "policy_path": me.get("policy_path"),
                "env_key": me.get("env_key"),
                "apply_candidate": bool(me.get("apply_candidate") is True),
                "apply_candidate_delta_max": me.get("apply_candidate_delta_max"),
                "apply_candidate_how_to_enable": me.get("apply_candidate_how_to_enable"),
            },
            # Compare segment: this is what downstream wants to see without re-running plan gen.
            "weights_base": dict(weights_base),
            "weights_shadow": dict(weights_shadow),
            "weights_apply": dict(weights_shadow),  # apply uses the same adjusted weights
            "delta_shadow_minus_base": dict(delta),
            "delta_shadow_minus_base_abs_max": float(delta_abs_max),
            "facts_only": True,
        }

    try:
        team_plan_path = _svc_helper("_plan_path_for")(
            plan_root=plan_root_path,
            as_of=window_end_day,
            trader_type="default",
        )
        team_payload = _svc_helper("_try_read_json_dict")(team_plan_path)
        diag = (
            (team_payload.get("diagnostics") if isinstance(team_payload, dict) else None)
            if isinstance(team_payload, dict)
            else None
        )
        aw = (diag.get("arbitration_weights") if isinstance(diag, dict) else None) if diag else None
        if isinstance(aw, dict) and aw:
            inputs["team_arbitration_weight_policy_compare"] = _build_team_arbitration_weight_policy_compare(
                arbitration_weights_diag=aw,
                plan_path=str(team_plan_path),
                as_of_date=str(window_end),
            )
        else:
            inputs["team_arbitration_weight_policy_compare"] = {
                "status": "missing",
                "as_of_date": str(window_end),
                "plan_path": str(team_plan_path).replace("\\", "/"),
                "reason": "missing_team_arbitration_weights_diagnostics",
                "facts_only": True,
            }
    except OFFLINE_REPORT_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover (best-effort)
        inputs["team_arbitration_weight_policy_compare"] = {
            "status": "error",
            "as_of_date": str(window_end),
            "error": str(exc),
            "facts_only": True,
        }

    # Trader evidence snapshot (facts-only): record window_end day's per-trader evidence
    # for governance and to prevent "invisible mainline" drift. Missing evidence is a
    # strong signal that offline metrics may not be replayable.
    missing_evidence: list[str] = []
    ev_by_trader: JsonDict = {}
    for tr in trader_types_norm:
        try:
            p = _svc_helper("_plan_path_for")(plan_root=plan_root_path, as_of=window_end_day, trader_type=str(tr))
            payload = _svc_helper("_try_read_json_dict")(p)
            if payload is None:
                missing_evidence.append(str(tr))
                continue
            ev = _svc_helper("_extract_trader_evidence")(payload)
            if not isinstance(ev, dict) or not ev:
                missing_evidence.append(str(tr))
                continue
            ev_by_trader[str(tr)] = ev
        except (OSError, TypeError, ValueError, AttributeError):
            missing_evidence.append(str(tr))

    inputs["trader_evidence_window_end"] = ev_by_trader
    inputs["trader_evidence_missing_traders"] = missing_evidence
    inputs["trader_evidence_complete"] = bool(not missing_evidence)
    if evidence_mode is not None:
        inputs["evidence_mode"] = str(evidence_mode)
    if alignment_mode is not None:
        inputs["alignment_mode"] = str(alignment_mode)

    # Plan diagnostics snapshot (facts-only): keep a compact, operator-readable evidence
    # of exclusions/executable conversion on window_end (helps interpret under-exposure).
    inputs["plan_diagnostics_window_end"] = _svc_helper("_build_window_end_plan_diagnostics_snapshot")(
        plan_root=plan_root_path,
        window_end_day=window_end_day,
        trader_types=trader_types_norm,
    )
    inputs["plan_input_consistency_window_end"] = _svc_helper("_build_window_end_plan_input_consistency_snapshot")(
        plan_root=plan_root_path,
        window_end_day=window_end_day,
        trader_types=trader_types_norm,
    )

    # Prefer calendar-trading-day windows when available, but fall back to plan-day windows
    # when calendar facts are unavailable so historical replay/reporting remains usable.
    trading_days: list[str] = []
    calendar_meta: JsonDict = {}
    try:
        cal = _svc_helper("get_calendar_service")()
        # ask for more than needed to guarantee coverage
        start_guess = (window_end_day - timedelta(days=400)).isoformat()
        cal_result = cal.get_trading_days(start_date=start_guess, end_date=window_end)
        calendar_meta = {
            "source": getattr(cal_result.source, "value", str(cal_result.source)),
            "cache_hit": bool(cal_result.cache_hit),
            "error_message": cal_result.error_message,
        }
        if isinstance(cal_result.trading_days, list) and cal_result.trading_days:
            trading_days = [str(x) for x in cal_result.trading_days if str(x)]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        calendar_meta = {"error": str(exc)}
        trading_days = []

    out["calendar"] = calendar_meta

    for horizon in horizons_norm:
        if trading_days:
            days2 = [d for d in trading_days if d <= window_end]
            if not days2:
                continue
            days2 = days2[-horizon:] if len(days2) > horizon else list(days2)
            window_mode = "calendar_trading_days"
        else:
            plan_days_iso = [d.isoformat() for d in days if d.isoformat() <= window_end]
            if not plan_days_iso:
                continue
            days2 = plan_days_iso[-horizon:] if len(plan_days_iso) > horizon else list(plan_days_iso)
            window_mode = "plan_days_fallback_calendar_unavailable"
        window_start = days2[0]
        window_end2 = days2[-1]
        plan_days_iso = [d.isoformat() for d in days if d.isoformat() <= window_end]
        if trading_days:
            window_start_index = trading_days.index(window_start)
            replay_preroll_day = (
                str(trading_days[window_start_index - 1]) if window_start_index > 0 else ""
            )
        else:
            window_start_index = plan_days_iso.index(window_start)
            replay_preroll_day = (
                str(plan_days_iso[window_start_index - 1]) if window_start_index > 0 else ""
            )

        for trader_type in trader_types_norm:
            key = f"{trader_type}__{horizon}"
            missing_days: list[str] = []
            baselines_payload: JsonDict = {}
            per: JsonDict = {
                "trader_type": trader_type,
                "horizon": int(horizon),
                "window_start": window_start,
                "window_end": window_end2,
                "window_mode": window_mode,
                "missing_days": missing_days,
                # Facts-only plan coverage: missing_days means missing *plan files*
                # under plan_root, not missing market data.
                "plan_days_expected": int(len(days2)),
                "plan_days_present": 0,
                "plan_missing_days_count": 0,
                "plan_coverage_ratio": 0.0,
                "universe": [],
                "universe_size": 0,
                "baselines": baselines_payload,
                "candidate": {},
                # Optional governed artifacts replay (cap_factor/position_sizing evidence).
                "candidate_governed": {},
                "governed_days_present": 0,
                # Optional explorer held_add experiment replay (C2 evidence-only lane).
                "candidate_held_add_experiment": {},
                "held_add_experiment_days_present": 0,
            }

            signals_by_date: dict[str, JsonRows] = {}
            raw_signals_by_date: dict[str, JsonRows] = {}
            equal_weight_universe_by_plan_day: dict[str, list[str]] = {}
            signals_by_date_governed: dict[str, JsonRows] = {}
            signals_by_date_held_add_experiment: dict[str, JsonRows] = {}
            orders_by_plan_day: dict[str, JsonRows] = {}
            execution_meta_by_date: dict[str, JsonDict] = {}
            valid_decision_days_by_date: dict[str, bool] = {}
            tracked_symbols_candidate: set[str] = set()
            tracked_symbols_governed: set[str] = set()
            tracked_symbols_held_add_experiment: set[str] = set()
            governed_days_present = 0
            held_add_experiment_days_present = 0
            held_add_compare_preview_latest: JsonRows = []
            uni_syms: list[str] = []
            order_replay_mode = _resolve_order_ssot_replay_mode(
                evidence_mode=evidence_mode,
                alignment_mode=alignment_mode,
                evaluation_target_source=evaluation_target_source,
            )
            if order_replay_mode is not None and replay_preroll_day:
                preroll_path = _svc_helper("_plan_path_for")(
                    plan_root=plan_root_path,
                    as_of=date.fromisoformat(replay_preroll_day),
                    trader_type=trader_type,
                )
                preroll_payload = _svc_helper("_try_read_json_dict")(preroll_path)
                if preroll_payload is not None:
                    preroll_signals = _svc_helper("_extract_signals_list")(preroll_payload)
                    equal_weight_universe_by_plan_day[str(replay_preroll_day)] = _svc_helper(
                        "_dedup_keep_order"
                    )(
                        [
                            str(row.get("symbol") or row.get("asset_id") or "")
                            for row in preroll_signals
                            if isinstance(row, dict)
                        ]
                    )
                    preroll_orders = _svc_helper("_extract_orders_list")(preroll_payload)
                    execution_meta_by_date[window_start] = {
                        "signals": list(preroll_signals),
                        "orders": list(preroll_orders),
                        "plan_day": str(replay_preroll_day),
                    }
                    uni_syms.extend(
                        [
                            str(row.get("symbol") or row.get("asset_id") or "")
                            for row in preroll_orders
                            if isinstance(row, dict)
                        ]
                    )
            next_trading_day_by_plan_day = {
                str(plan_day): str(days2[idx + 1]) for idx, plan_day in enumerate(days2[:-1])
            }
            for d in days2:
                p = _svc_helper("_plan_path_for")(plan_root=plan_root_path, as_of=date.fromisoformat(d), trader_type=trader_type)
                payload = _svc_helper("_try_read_json_dict")(p)
                if payload is None:
                    missing_days.append(d)
                    equal_weight_universe_by_plan_day[d] = []
                    signals_by_date[d] = []
                    raw_signals_by_date[d] = []
                    signals_by_date_governed[d] = []
                    signals_by_date_held_add_experiment[d] = []
                    continue
                sig_list = _svc_helper("_extract_signals_list")(payload)
                equal_weight_universe_by_plan_day[d] = _svc_helper("_dedup_keep_order")(
                    [
                        str(row.get("symbol") or row.get("asset_id") or "")
                        for row in sig_list
                        if isinstance(row, dict)
                    ]
                )
                raw_signals_by_date[d] = list(sig_list)
                orders_list = _svc_helper("_extract_orders_list")(payload)
                valid_decision_days_by_date[d] = _has_complete_rl_serving_decision(payload)
                orders_by_plan_day[d] = [dict(row) for row in orders_list]
                s_engine = _svc_helper("_signals_to_engine_format")(sig_list)
                full_signals, tracked_symbols_candidate = _svc_helper("_expand_replay_signals_with_zero_targets")(
                    engine_signals=s_engine,
                    tracked_symbols=tracked_symbols_candidate,
                )
                signals_by_date[d] = full_signals
                uni_syms.extend([str(x.get("symbol") or "") for x in full_signals])
                uni_syms.extend(
                    [str(row.get("symbol") or row.get("asset_id") or "") for row in orders_list if isinstance(row, dict)]
                )
                execution_day = next_trading_day_by_plan_day.get(str(d))
                if execution_day:
                    execution_meta_by_date[execution_day] = {
                        "signals": list(sig_list),
                        "orders": list(orders_list),
                        "plan_day": str(d),
                    }

                gov_payload = _svc_helper("_try_read_json_dict")(
                    _svc_helper("_governed_plan_path_for")(
                        plan_root=plan_root_path,
                        as_of=date.fromisoformat(d),
                        trader_type=trader_type,
                    )
                )
                if gov_payload is None:
                    signals_by_date_governed[d] = []
                else:
                    governed_days_present += 1
                    per["governed_days_present"] = int(governed_days_present)
                    gov_sig_list = _svc_helper("_extract_signals_list")(gov_payload)
                    gov_engine = _svc_helper("_signals_to_engine_format")(gov_sig_list)
                    full_gov_signals, tracked_symbols_governed = _svc_helper("_expand_replay_signals_with_zero_targets")(
                        engine_signals=gov_engine,
                        tracked_symbols=tracked_symbols_governed,
                    )
                    signals_by_date_governed[d] = full_gov_signals
                    uni_syms.extend([str(x.get("symbol") or "") for x in full_gov_signals])

                exp_payload = _svc_helper("_try_read_json_dict")(
                    _svc_helper("_held_add_experiment_plan_path_for")(
                        plan_root=plan_root_path,
                        as_of=date.fromisoformat(d),
                        trader_type=trader_type,
                    )
                )
                if exp_payload is None:
                    signals_by_date_held_add_experiment[d] = []
                else:
                    held_add_experiment_days_present += 1
                    per["held_add_experiment_days_present"] = int(held_add_experiment_days_present)
                    exp_sig_list = _svc_helper("_extract_signals_list")(exp_payload)
                    exp_engine = _svc_helper("_signals_to_engine_format")(exp_sig_list)
                    full_exp_signals, tracked_symbols_held_add_experiment = (
                        _svc_helper("_expand_replay_signals_with_zero_targets")(
                            engine_signals=exp_engine,
                            tracked_symbols=tracked_symbols_held_add_experiment,
                        )
                    )
                    signals_by_date_held_add_experiment[d] = full_exp_signals
                    exp_diag = _dict_or_empty(exp_payload.get("diagnostics"))
                    held_add_diag = _dict_or_empty(exp_diag.get("held_add_experiment"))
                    compare_preview = _list_or_empty(held_add_diag.get("target_position_compare_preview"))
                    if compare_preview:
                        held_add_compare_preview_latest = [dict(row) for row in compare_preview if isinstance(row, dict)]
                    uni_syms.extend([str(x.get("symbol") or "") for x in full_exp_signals])

            expected_days = int(len(days2))
            missing_cnt = int(len(missing_days))
            present_days = int(max(0, expected_days - missing_cnt))
            per["plan_days_present"] = present_days
            per["plan_missing_days_count"] = missing_cnt
            per["plan_coverage_ratio"] = (
                float(present_days) / float(expected_days) if expected_days > 0 else 0.0
            )

            universe = _svc_helper("_dedup_keep_order")([s for s in uni_syms if s])
            universe_original = list(universe)
            per["universe_original"] = universe_original

            # Filter non-tradable symbols for strict calendar alignment.
            # This avoids a single suspended/missing-bar symbol invalidating the whole window.
            filtered_universe, dropped = _svc_helper("_filter_universe_for_calendar_alignment")(
                universe=universe,
                window_start=str(window_start),
                window_end=str(window_end2),
                context={
                    "service": "trading_plan_offline_eval",
                    "trader_type": str(trader_type),
                    "horizon": int(horizon),
                },
            )
            kept = set(str(s) for s in filtered_universe)
            if dropped:
                per["universe_dropped"] = list(dropped)
                universe_dropped_count = int(len([x for x in dropped if isinstance(x, dict) and x.get("symbol")]))
                per["universe_dropped_count"] = int(universe_dropped_count)
            else:
                universe_dropped_count = 0
                per["universe_dropped"] = []
                per["universe_dropped_count"] = int(universe_dropped_count)
            base_n = int(len(universe))
            drop_n = int(universe_dropped_count)
            per["universe_drop_ratio"] = float(drop_n) / float(max(1, base_n))

            if kept and (signals_by_date or signals_by_date_governed):
                for k_day, sigs in list(signals_by_date.items()):
                    if not isinstance(sigs, list) or not sigs:
                        continue
                    signals_by_date[k_day] = [row for row in sigs if str(row.get("symbol") or "") in kept]
                for k_day, sigs in list(signals_by_date_governed.items()):
                    if not isinstance(sigs, list) or not sigs:
                        continue
                    signals_by_date_governed[k_day] = [row for row in sigs if str(row.get("symbol") or "") in kept]
                for k_day, sigs in list(signals_by_date_held_add_experiment.items()):
                    if not isinstance(sigs, list) or not sigs:
                        continue
                    signals_by_date_held_add_experiment[k_day] = [
                        row for row in sigs if str(row.get("symbol") or "") in kept
                    ]
                if order_replay_mode is None:
                    for execution_day, execution_meta in list(execution_meta_by_date.items()):
                        orders = _list_or_empty(execution_meta.get("orders"))
                        execution_meta_by_date[execution_day] = {
                            **dict(execution_meta),
                            "orders": [
                                dict(row)
                                for row in orders
                                if isinstance(row, dict)
                                and str(row.get("symbol") or row.get("asset_id") or "") in kept
                            ],
                        }
                    for plan_day, plan_orders in list(orders_by_plan_day.items()):
                        filtered_orders: list[dict[str, object]] = [
                            dict(row)
                            for row in plan_orders
                            if isinstance(row, dict)
                            and str(row.get("symbol") or row.get("asset_id") or "") in kept
                        ]
                        orders_by_plan_day[plan_day] = filtered_orders

            formal_action_days_by_date = {
                plan_day: any(
                    str(row.get("action") or row.get("side") or "").strip().lower() in {"buy", "sell"}
                    for row in orders_by_plan_day.get(plan_day, [])
                )
                for plan_day in days2
            }

            universe = list(filtered_universe)
            if not universe and universe_original:
                universe = list(universe_original)
                per["universe_filter_fallback"] = {
                    "applied": True,
                    "reason": "filtered_universe_empty_fallback_to_plan_universe",
                    "original_universe_size": int(len(universe_original)),
                    "dropped_count": int(universe_dropped_count),
                }
            per["universe"] = universe
            per["universe_size"] = int(len(universe))

            if not universe:
                baselines_payload = {"cash": {"metrics": {"success": False, "reason": "empty_universe"}}}
                per["baselines"] = baselines_payload
                if bool(ew_cfg.enabled):
                    baselines_payload["equal_weight"] = {
                        "diagnostic_only": True,
                        "metrics": {"success": False, "reason": "empty_universe"},
                    }
                else:
                    baselines_payload["equal_weight"] = {
                        "diagnostic_only": True,
                        "metrics": {"success": False, "reason": "equal_weight_diagnostic_disabled"},
                    }
                per["candidate"] = {"metrics": {"success": False, "reason": "empty_universe"}}
                results_payload[key] = per
                continue

            cfg = EvaluationConfig(
                evaluator_type=EvaluatorType.BACKTEST,
                evaluation_mode=EvaluationMode.BACKTEST,
                symbol=universe[0],
                start_date=window_start,
                end_date=window_end2,
                initial_capital=float(initial_capital),
                commission=float(cost.commission),
                slippage=float(cost.slippage),
                evaluator_specific_config={"universe": universe},
                metadata={
                    "source": "zservices.trading.trading_plan_offline_evaluation_service",
                    "trader_type": str(trader_type),
                    "horizon": int(horizon),
                    "universe_size": int(len(universe)),
                },
            )

            cash_by_date: dict[str, JsonRows] = {d: [] for d in days2}
            eq_by_date: dict[str, JsonRows] = {}
            if bool(ew_cfg.enabled):
                tracked_equal_weight_symbols: set[str] = set()
                eligible_equal_weight_symbols = set(universe)
                equal_weight_plan_days = (
                    [str(replay_preroll_day), *days2]
                    if order_replay_mode is not None and replay_preroll_day
                    else list(days2)
                )
                for equal_weight_plan_day in equal_weight_plan_days:
                    point_in_time_universe = [
                        symbol
                        for symbol in equal_weight_universe_by_plan_day.get(
                            equal_weight_plan_day,
                            [],
                        )
                        if symbol in eligible_equal_weight_symbols
                    ]
                    point_in_time_signals = _svc_helper("_build_equal_weight_signals")(
                        universe=point_in_time_universe,
                        cfg=ew_cfg,
                    )
                    expanded_equal_weight_signals, tracked_equal_weight_symbols = _svc_helper(
                        "_expand_replay_signals_with_zero_targets"
                    )(
                        engine_signals=point_in_time_signals,
                        tracked_symbols=tracked_equal_weight_symbols,
                    )
                    eq_by_date[equal_weight_plan_day] = expanded_equal_weight_signals

            def _write_candidate_trajectory(
                *,
                trajectory_label: str,
                trajectory_trader_type: str,
                trajectory_horizon: int,
                window_start_local: str,
                window_end_local: str,
                daily_returns: object,
                metrics: Mapping[str, object],
                portfolio_history: JsonRows,
                trade_history: JsonRows,
                order_history: JsonRows,
                execution_diagnostics: Mapping[str, object],
                replay_mode: str,
                trajectory_initial_capital: float = float(initial_capital),
                capital_scope: str = "team_account",
            ) -> JsonDict:
                if trajectory_dir is None or not trajectory_label:
                    return {"status": "not_requested", "facts_only": True}
                if not bool(write):
                    return {"status": "skipped", "reason": "report_write_disabled", "facts_only": True}
                trajectory_path = trajectory_dir / (
                    f"{str(trajectory_trader_type)}__{int(trajectory_horizon)}__{str(trajectory_label)}.json"
                )
                trajectory_payload: JsonDict = {
                    "schema_version": 1,
                    "source": "trading_plan_offline_eval_candidate_trajectory",
                    "run_id": str(run_id),
                    "generated_at": str(generated_at),
                    "trader_type": str(trajectory_trader_type),
                    "horizon": int(trajectory_horizon),
                    "lane": str(trajectory_label),
                    "window_start": str(window_start_local),
                    "window_end": str(window_end_local),
                    "plan_root": str(plan_root_path).replace("\\", "/"),
                    "initial_capital": float(trajectory_initial_capital),
                    "capital_scope": str(capital_scope),
                    "cost_model": {
                        "model_id": str(cost.model_id),
                        "commission": float(cost.commission),
                        "slippage": float(cost.slippage),
                    },
                    "raw": {"daily_returns": daily_returns if isinstance(daily_returns, list) else []},
                    "metrics": dict(metrics),
                    "portfolio_history": list(portfolio_history),
                    "trade_history": list(trade_history),
                    "order_history": list(order_history),
                    "execution_diagnostics": dict(execution_diagnostics),
                    "replay_mode": str(replay_mode),
                    "facts_only": True,
                }
                try:
                    _svc_helper("_safe_write_json")(trajectory_path, trajectory_payload)
                    return {
                        "status": "written",
                        "path": str(trajectory_path).replace("\\", "/"),
                        "portfolio_rows": int(len(portfolio_history)),
                        "trade_rows": int(len(trade_history)),
                        "order_rows": int(len(order_history)),
                        "facts_only": True,
                    }
                except (OSError, TypeError, ValueError, AttributeError) as exc:
                    return {"status": "error", "reason": str(exc), "facts_only": True}

            def _run_safe(
                name: str,
                sbd: dict[str, JsonRows],
                *,
                valid_decision_days: Mapping[str, object] | None = None,
                diagnostic_signals_by_date: Mapping[str, JsonRows] | None = None,
                diagnostic_seat_local_target_position_field: str = "rl_target_position_seat_local_after_budget",
                cfg_local: EvaluationConfig = cfg,
                window_start_local: str = window_start,
                window_end_local: str = window_end2,
                trajectory_label: str = "",
                trajectory_trader_type: str = str(trader_type),
                trajectory_horizon: int = int(horizon),
            ) -> JsonDict:
                try:
                    res = _svc_helper("_run_backtest_via_unified")(
                        ue,
                        config=cfg_local,
                        strategy_instance=_svc_helper("ReplaySignalsStrategy")(
                            signals_by_date=sbd,
                            name=name,
                        ),
                    )
                    ef = _svc_helper("_extract_engine_facts")(res)
                    metrics = compute_basic_metrics(res)
                    execution_diagnostics = _svc_helper("_extract_execution_diagnostics")(
                        result=res,
                        signals_by_date=sbd,
                        window_end=window_end_local,
                        valid_decision_days_by_date=valid_decision_days,
                        seat_local_signals_by_date=diagnostic_signals_by_date,
                        seat_local_target_position_field=diagnostic_seat_local_target_position_field,
                    )
                    trajectory_artifact = _write_candidate_trajectory(
                        trajectory_label=trajectory_label,
                        trajectory_trader_type=trajectory_trader_type,
                        trajectory_horizon=trajectory_horizon,
                        window_start_local=window_start_local,
                        window_end_local=window_end_local,
                        daily_returns=ef.get("daily_returns"),
                        metrics=metrics,
                        portfolio_history=_json_rows_or_empty(getattr(res, "portfolio_history", None)),
                        trade_history=_json_rows_or_empty(getattr(res, "trade_history", None)),
                        order_history=_json_rows_or_empty(ef.get("order_history")),
                        execution_diagnostics=execution_diagnostics,
                        replay_mode="signals_target_position_v1",
                    )
                    return {
                        "raw": {
                            "start_date": getattr(res, "start_date", "") or ef.get("start_date") or str(window_start_local),
                            "end_date": getattr(res, "end_date", "") or ef.get("end_date") or str(window_end_local),
                            "daily_returns": ef.get("daily_returns"),
                        },
                        "metrics": metrics,
                        "execution_diagnostics": execution_diagnostics,
                        "replay_mode": "signals_target_position_v1",
                        "trajectory_artifact": trajectory_artifact,
                    }
                except OFFLINE_REPORT_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover
                    return {
                        "raw": {},
                        "metrics": {"success": False, "reason": str(exc)},
                        "execution_diagnostics": {"success": False, "reason": str(exc), "facts_only": True},
                    }

            def _run_order_ssot_replay(
                *,
                sbd: dict[str, JsonRows],
                diagnostic_signals_by_date: Mapping[str, JsonRows] | None = None,
                diagnostic_seat_local_target_position_field: str = "rl_target_position_seat_local_after_budget",
                execution_meta: Mapping[str, Mapping[str, object]],
                formal_action_days: Mapping[str, object],
                valid_decision_days: Mapping[str, object],
                replay_mode: str,
                initial_account_snapshot_local: Mapping[str, object] | None = None,
                trajectory_label: str = "",
                days_local: tuple[str, ...] = tuple(days2),
                window_start_local: str = str(window_start),
                window_end_local: str = str(window_end2),
                trader_type_local: str = str(trader_type),
                horizon_local: int = int(horizon),
                replay_preroll_day_local: str = str(replay_preroll_day),
            ) -> JsonDict:
                try:
                    replay = _svc_helper("_build_official_order_based_paper_replay")(
                        execution_meta_by_date=execution_meta,
                        days=list(days_local),
                        initial_capital=float(initial_capital),
                        commission=float(cost.commission),
                        slippage=float(cost.slippage),
                        evaluation_seat_id=(
                            "" if trader_type_local == "default" else trader_type_local
                        ),
                        required_preroll_plan_day=str(replay_preroll_day_local),
                        initial_account_snapshot=initial_account_snapshot_local,
                        frozen_execution_market_snapshots=frozen_execution_market_snapshots,
                        allow_frozen_suspension_valuation=(replay_mode == POLICY_RAW_ORDER_REPLAY_MODE),
                    )
                    portfolio_history = _json_rows_or_empty(replay.get("portfolio_history"))
                    trade_history = _json_rows_or_empty(replay.get("trade_history"))
                    order_history = _json_rows_or_empty(replay.get("order_history"))
                    daily_returns = replay.get("daily_returns") if isinstance(replay.get("daily_returns"), list) else []
                    replay_result: JsonDict = {
                        "portfolio_history": portfolio_history,
                        "trade_history": trade_history,
                        "order_history": order_history,
                        "engine_facts": {"daily_returns": daily_returns},
                    }
                    metric_initial_capital = float(
                        _safe_float_for_snapshot_seed(
                            replay.get("evaluation_initial_capital")
                        )
                        or initial_capital
                    )
                    metric_replay_result = dict(replay_result)
                    metric_replay_result["portfolio_history"] = [
                        {"portfolio_value": metric_initial_capital},
                        *portfolio_history,
                    ]
                    metrics = compute_basic_metrics(metric_replay_result)
                    execution_diagnostics = _svc_helper("_extract_execution_diagnostics")(
                        result=replay_result,
                        signals_by_date=sbd,
                        window_end=window_end_local,
                        formal_action_days_by_date=formal_action_days,
                        valid_decision_days_by_date=valid_decision_days,
                        seat_local_signals_by_date=diagnostic_signals_by_date,
                        seat_local_target_position_field=diagnostic_seat_local_target_position_field,
                    )
                    trajectory_artifact = _write_candidate_trajectory(
                        trajectory_label=trajectory_label,
                        trajectory_trader_type=trader_type_local,
                        trajectory_horizon=horizon_local,
                        window_start_local=window_start_local,
                        window_end_local=window_end_local,
                        daily_returns=daily_returns,
                        metrics=metrics,
                        portfolio_history=portfolio_history,
                        trade_history=trade_history,
                        order_history=order_history,
                        execution_diagnostics=execution_diagnostics,
                        replay_mode=str(replay_mode),
                        trajectory_initial_capital=metric_initial_capital,
                        capital_scope=str(replay.get("capital_scope") or "team_account"),
                    )
                    return {
                        "raw": {
                            "start_date": window_start_local,
                            "end_date": window_end_local,
                            "daily_returns": daily_returns,
                        },
                        "metrics": metrics,
                        "execution_diagnostics": execution_diagnostics,
                        "trajectory_artifact": trajectory_artifact,
                        "replay_mode": str(replay_mode),
                        "execution_semantics": str(replay.get("execution_semantics") or ""),
                        "buy_quantity_contract_version": str(replay.get("buy_quantity_contract_version") or ""),
                        "capital_scope": str(replay.get("capital_scope") or "team_account"),
                        "evaluation_seat_id": replay.get("evaluation_seat_id"),
                        "evaluation_initial_capital": replay.get("evaluation_initial_capital"),
                        "replay_preroll_date": replay.get("replay_preroll_date"),
                        "initial_account_snapshot_used": replay.get("initial_account_snapshot_used"),
                        "initial_account_snapshot_as_of_date": replay.get(
                            "initial_account_snapshot_as_of_date"
                        ),
                        "blocked_order_count": _int_or_zero(replay.get("blocked_order_count")),
                        "blocked_orders_preview": _list_or_empty(replay.get("blocked_orders"))[:10],
                    }
                except OFFLINE_REPORT_BEST_EFFORT_EXCEPTIONS as exc:  # pragma: no cover
                    return {
                        "raw": {},
                        "metrics": {"success": False, "reason": str(exc)},
                        "execution_diagnostics": {"success": False, "reason": str(exc), "facts_only": True},
                        "replay_mode": str(replay_mode),
                    }

            baselines_payload["cash"] = _run_safe("CashBaseline", cash_by_date)
            if order_replay_mode is not None:
                research_account_root = plan_root_path / "research_accounting"
                initial_account_snapshot_local: JsonDict | None = (
                    {} if frozen_execution_market_snapshots is not None
                    or research_account_root.exists() else None
                )
                if replay_preroll_day:
                    initial_snapshot_path = (
                        research_account_root / "account_snapshot_history"
                        / f"{replay_preroll_day}_account_snapshot.json"
                    )
                    initial_snapshot_payload = _svc_helper("_try_read_json_dict")(initial_snapshot_path)
                    if isinstance(initial_snapshot_payload, dict):
                        initial_account_snapshot_local = dict(initial_snapshot_payload)
                candidate_payload = _run_order_ssot_replay(
                    sbd=signals_by_date,
                    diagnostic_signals_by_date=raw_signals_by_date,
                    diagnostic_seat_local_target_position_field=(
                        "rl_target_position_seat_local"
                        if str(evaluation_target_source or "").strip().lower() == "policy_raw_seat_local"
                        else "rl_target_position_seat_local_after_budget"
                    ),
                    execution_meta=execution_meta_by_date,
                    formal_action_days=formal_action_days_by_date,
                    valid_decision_days=valid_decision_days_by_date,
                    replay_mode=order_replay_mode,
                    initial_account_snapshot_local=initial_account_snapshot_local,
                    trajectory_label="candidate",
                )
            else:
                candidate_payload = _run_safe(
                    "TradingPlanSignals",
                    signals_by_date,
                    valid_decision_days=valid_decision_days_by_date,
                    diagnostic_signals_by_date=raw_signals_by_date,
                    diagnostic_seat_local_target_position_field=(
                        "rl_target_position_seat_local"
                        if str(evaluation_target_source or "").strip().lower() == "policy_raw_seat_local"
                        else "rl_target_position_seat_local_after_budget"
                    ),
                    trajectory_label="candidate",
                )
            per["candidate"] = candidate_payload

            if bool(ew_cfg.enabled):
                equal_weight_cfg = cfg
                equal_weight_capital: float | None = None
                if order_replay_mode is not None:
                    raw_candidate_capital = candidate_payload.get("evaluation_initial_capital")
                    parsed_candidate_capital = float(_float_or_none(raw_candidate_capital) or 0.0)
                    if abs(float(ew_cfg.target_gross_exposure) - 0.9) > 1e-12:
                        baselines_payload["equal_weight"] = {
                            "diagnostic_only": True,
                            "metrics": {
                                "success": False,
                                "reason": "named_seat_equal_weight_requires_0_9_target_gross_exposure",
                            },
                        }
                    elif parsed_candidate_capital > 0.0 and replay_preroll_day:
                        equal_weight_capital = parsed_candidate_capital
                        equal_weight_cfg = replace(
                            cfg,
                            initial_capital=float(parsed_candidate_capital),
                            start_date=str(replay_preroll_day),
                        )
                    else:
                        baselines_payload["equal_weight"] = {
                            "diagnostic_only": True,
                            "metrics": {
                                "success": False,
                                "reason": (
                                    "candidate_evaluation_initial_capital_missing_or_invalid"
                                    if parsed_candidate_capital <= 0.0
                                    else "equal_weight_replay_preroll_day_missing"
                                ),
                            },
                        }
                if "equal_weight" not in baselines_payload:
                    equal_weight_payload = _run_safe(
                        "EqualWeightBaseline",
                        eq_by_date,
                        cfg_local=equal_weight_cfg,
                    )
                    if equal_weight_capital is not None:
                        equal_weight_payload["capital_scope"] = str(
                            candidate_payload.get("capital_scope") or "named_seat"
                        )
                        equal_weight_payload["evaluation_initial_capital"] = float(
                            equal_weight_capital
                        )
                        equal_weight_payload[
                            "replay_mode"
                        ] = "point_in_time_equal_weight_target_position_v1"
                        equal_weight_payload[
                            "universe_semantics"
                        ] = "point_in_time_daily_plan_signal_universe_v1"
                        equal_weight_payload["replay_preroll_date"] = str(
                            replay_preroll_day
                        )
                    baselines_payload["equal_weight"] = {
                        **equal_weight_payload,
                        "diagnostic_only": True,
                    }
            else:
                baselines_payload["equal_weight"] = {
                    "diagnostic_only": True,
                    "metrics": {
                        "success": False,
                        "reason": "equal_weight_diagnostic_disabled",
                    },
                }
            _apply_effective_fair25d_evidence_gate(per=per, horizon=int(horizon))

            if governed_days_present > 0:
                candidate_governed = _run_safe(
                    "TradingPlanSignalsGoverned",
                    signals_by_date_governed,
                )
                per["candidate_governed"] = _block_25d_section_when_effective_evidence_insufficient(
                    section=candidate_governed,
                    gate=_dict_or_empty(per.get("effective_25d_evidence")),
                )
            else:
                per["candidate_governed"] = {
                    "raw": {},
                    "metrics": {"success": False, "reason": "governed_missing"},
                }

            min_ratio = 0.8  # keep conservative: avoid mixing empty-signal days into replay silently
            exp_present = int(held_add_experiment_days_present)
            exp_expected = int(expected_days)
            exp_ratio = float(exp_present) / float(exp_expected) if exp_expected > 0 else 0.0
            per["held_add_experiment_coverage_ratio"] = float(exp_ratio)
            if exp_present > 0 and exp_ratio >= float(min_ratio):
                held_add_name = f"TradingPlanSignals{str(trader_type).capitalize()}HeldAddExperiment"
                candidate_held_add_experiment = _run_safe(
                    held_add_name,
                    signals_by_date_held_add_experiment,
                )
                candidate_held_add_experiment = _block_25d_section_when_effective_evidence_insufficient(
                    section=candidate_held_add_experiment,
                    gate=_dict_or_empty(per.get("effective_25d_evidence")),
                )
                per["candidate_held_add_experiment"] = candidate_held_add_experiment
            else:
                candidate_held_add_experiment = {
                    "raw": {},
                    "metrics": {
                        "success": False,
                        "reason": "held_add_experiment_missing_or_insufficient_coverage",
                        "coverage_ratio": float(exp_ratio),
                        "days_present": int(exp_present),
                        "days_expected": int(exp_expected),
                        "min_ratio": float(min_ratio),
                    },
                }
                per["candidate_held_add_experiment"] = candidate_held_add_experiment
            if held_add_compare_preview_latest:
                candidate_held_add_experiment["target_position_compare_preview"] = list(held_add_compare_preview_latest)

            # optional index baseline (no cost model)
            if index_symbol:
                idx_path = Path("trad_data") / "unified" / "raw" / "index" / "daily" / f"{index_symbol}_daily.csv"
                baselines_payload["index"] = {
                    "path": str(idx_path).replace("\\", "/"),
                    "metrics": _svc_helper("_compute_index_baseline_metrics")(
                        index_daily_csv=idx_path,
                        window_start=window_start,
                        window_end=window_end2,
                    ),
                }

            results_payload[key] = per

    _emit_offline_eval_pandera_alert(
        window_end=str(window_end or ""),
        results=results_payload,
        enabled=pandera_enabled,
        strictness=pandera_mode,
    )
    out["summary"] = f"trading_plan_offline_eval: window_end={window_end}, results={len(results_payload)}"

    return out


def generate_trading_policy_tuning_report(
    *,
    plan_root: str = "reports/trader_plans",
    horizon_trading_days: int = 60,
    window_end: str | None = None,
    write: bool = True,
    tuning: _TradingPolicyTuningConfigLike | None = None,
) -> JsonDict:
    """Generate a facts-only TradingPolicy tuning report (composite score grid scan).

    The report does NOT automatically modify production parameters.
    """
    plan_root_path = Path(plan_root)
    days = _svc_helper("_list_plan_days")(plan_root_path)
    if not days:
        raise RuntimeError(f"No plan day directories found under: {plan_root_path}")

    tuning_config_ctor = _svc_helper("TradingPolicyTuningConfig")
    cfg_t = tuning or tuning_config_ctor(horizon_trading_days=int(horizon_trading_days))
    hz = int(cfg_t.horizon_trading_days)

    # Optional override for batch analysis (fix-RL-1 Phase 1.6):
    # - Allow picking an earlier window_end inside the same plan_root timeline,
    #   so we can run multi-window tuning without copying plan directories.
    # - Backward-compatible: if window_end is None, keep old behavior (use latest day).
    window_end_day = days[-1]
    if window_end:
        try:
            we = date.fromisoformat(str(window_end))
            cands = [d for d in days if d <= we]
            if cands:
                window_end_day = cands[-1]
            else:
                raise RuntimeError(f"window_end_too_early:{window_end}")
        except (RuntimeError, TypeError, ValueError) as exc:
            raise RuntimeError(f"invalid_window_end:{window_end}:{exc}") from exc

    window_end = window_end_day.isoformat()
    # Only use days up to window_end_day (inclusive).
    days2 = [d for d in days if d <= window_end_day]
    window_days = days2[-hz:] if len(days2) >= hz else list(days2)
    window_start = window_days[0].isoformat()

    run_id = uuid.uuid4().hex[:12]
    inputs: JsonDict = {
        "plan_root": str(plan_root),
        "window_start": str(window_start),
        "window_end": str(window_end),
        "horizon_trading_days": int(hz),
    }
    results: JsonRows = []
    out: JsonDict = {
        "run_id": run_id,
        "generated_at": _svc_helper("_utc_now_iso")(),
        "window_end": window_end,
        "inputs": inputs,
        "scoring": {
            "objective": "composite",
            "score_formula": "total_return - drawdown_penalty*abs(max_drawdown) - turnover_penalty*(turnover/avg_nav)",
            "drawdown_penalty": float(cfg_t.drawdown_penalty),
            "turnover_penalty": float(cfg_t.turnover_penalty),
        },
        "results": results,
        "best": None,
        "facts_only": True,
    }
    inputs["tuning_grid_options"] = {
        "cash_shift_options": [float(x) for x in (cfg_t.cash_shift_options or ())],
        "turnover_scale_options": [float(x) for x in (cfg_t.turnover_scale_options or ())],
        "entry_delta_shift_options": [float(x) for x in (cfg_t.entry_delta_shift_options or ())],
        "drawdown_penalty": float(cfg_t.drawdown_penalty),
        "turnover_penalty": float(cfg_t.turnover_penalty),
        "max_candidates": int(cfg_t.max_candidates),
    }

    # Load per-day raw signals and market_env evidence from plan SSOT.
    signals_by_date: dict[str, JsonRows] = {}
    market_env_by_date: dict[str, JsonDict] = {}
    universe_set: set[str] = set()

    for d in window_days:
        key = d.isoformat()
        p_plan = _svc_helper("_plan_path_for")(plan_root=plan_root_path, as_of=d, trader_type="default")
        payload = _svc_helper("_try_read_json_dict")(p_plan)
        if not isinstance(payload, dict):
            continue
        diag = _dict_or_empty(payload.get("diagnostics"))
        me = _dict_or_empty(diag.get("market_env"))
        market_env_by_date[key] = dict(me)

        tp_diag = _dict_or_empty(diag.get("trading_policy"))
        pre = _json_rows_or_empty(tp_diag.get("pre_policy_signals"))
        rows2 = pre or _svc_helper("_extract_signals_list")(payload)
        if not rows2:
            continue
        rows3: JsonRows = []
        for row in rows2:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").strip()
            if not sym:
                continue
            tp = _safe_float_for_snapshot_seed(row.get("target_position"))
            if tp < 0.0:
                tp = 0.0
            r = dict(row)
            r["symbol"] = sym
            r["target_position"] = float(tp)
            rows3.append(r)
            universe_set.add(sym)
        signals_by_date[key] = rows3

    universe = sorted(universe_set)
    inputs["universe_size_raw"] = int(len(universe))
    if not universe:
        out["status"] = "error"
        out["reason"] = "no_universe_from_plans"
        if write:
            _svc_helper("_safe_write_json")(svc.POLICY_TUNING_OUT_LAST, out)
        return out

    # Filter universe for calendar alignment & market data readiness (fail-fast if systematic missing).
    filtered_universe, dropped = _svc_helper("_filter_universe_for_calendar_alignment")(
        universe=universe,
        window_start=str(window_start),
        window_end=str(window_end),
        context={"service": "trading_policy_tuning"},
    )
    dropped_sym = [x for x in (dropped or []) if isinstance(x, dict) and x.get("symbol")]
    # NOTE: tuning report is a diagnostic artifact (facts-only). We allow a bounded
    # drop ratio so that a few suspended/newly-listed symbols won't block the whole
    # report, while still failing fast if data issues are systematic.
    base_n = int(len(universe))
    # Default threshold: max(2, ceil(25% of universe)).
    max_drop = max(2, (base_n + 3) // 4)
    universe_filter: JsonDict = {
        "universe_original_size": base_n,
        "universe_filtered_size": int(len(filtered_universe)),
        "dropped": list(dropped or []),
        "dropped_count": int(len(dropped_sym)),
        "max_dropped_symbols": int(max_drop),
    }
    out["universe_filter"] = universe_filter
    if any(str(x.get("reason") or "").startswith("universe_filter_error") for x in (dropped or []) if isinstance(x, dict)):
        out["status"] = "error"
        out["reason"] = "universe_filter_error"
        if write:
            _svc_helper("_safe_write_json")(svc.POLICY_TUNING_OUT_LAST, out)
        return out
    if _int_or_zero(universe_filter.get("dropped_count")) > _int_or_zero(universe_filter.get("max_dropped_symbols")):
        out["status"] = "error"
        out["reason"] = "universe_dropped_too_many"
        if write:
            _svc_helper("_safe_write_json")(svc.POLICY_TUNING_OUT_LAST, out)
        return out

    universe2 = list(filtered_universe)
    inputs["universe"] = universe2
    inputs["universe_size"] = int(len(universe2))
    if not universe2:
        out["status"] = "error"
        out["reason"] = "universe_empty_after_filter"
        if write:
            _svc_helper("_safe_write_json")(svc.POLICY_TUNING_OUT_LAST, out)
        return out

    # Keep signals aligned with filtered universe.
    kept = set(str(s) for s in universe2)
    if signals_by_date:
        for k_day, sigs in list(signals_by_date.items()):
            if not isinstance(sigs, list) or not sigs:
                continue
            signals_by_date[k_day] = [row for row in sigs if str(row.get("symbol") or "") in kept]
    # Use SSOT cost model defaults.
    cost = _svc_helper("_get_ssot_default_cost_model")()
    ue = UnifiedTrainingEvaluator()

    base_cfg = _svc_helper("_try_load_trading_policy_config_ssot")()
    candidates: list[tuple[float, float, float]] = []
    for cs in cfg_t.cash_shift_options:
        for ts in cfg_t.turnover_scale_options:
            for ds in cfg_t.entry_delta_shift_options:
                candidates.append((float(cs), float(ts), float(ds)))
    candidates = candidates[: int(max(1, cfg_t.max_candidates))]
    inputs["tuning_grid_n_candidates_effective"] = int(len(candidates))

    best_row: JsonDict | None = None
    best_score: float | None = None

    for cash_shift, turn_scale, delta_shift in candidates:
        override_cfg = _svc_helper("_build_policy_override_from_base")(
            base_cfg=base_cfg,
            cash_shift=float(cash_shift),
            turnover_scale=float(turn_scale),
            entry_delta_shift=float(delta_shift),
        )

        eval_cfg = EvaluationConfig(
            evaluator_type=EvaluatorType.BACKTEST,
            evaluation_mode=EvaluationMode.PAPER_TRADING,
            symbol=universe2[0],
            start_date=str(window_start),
            end_date=str(window_end),
            initial_capital=200000.0,
            commission=float(cost.commission),
            slippage=float(cost.slippage),
            evaluator_specific_config={
                "universe": list(universe2),
                "cash_events_by_date": _svc_helper("_load_cash_events_by_date")(start_date=str(window_start), end_date=str(window_end)),
            },
            metadata={
                "source": "zservices.trading.trading_plan_offline_evaluation_service",
                "purpose": "trading_policy_tuning_facts_only",
                "horizon": int(hz),
                "universe_size": int(len(universe2)),
            },
        )

        try:
            from zinfra.utils.offline_mode import enforce_offline_env

            with enforce_offline_env(reason="trading_policy_tuning", enabled=True):
                backtest_res = _svc_helper("_run_backtest_via_unified")(
                    ue,
                    config=eval_cfg,
                    strategy_instance=svc.ReplaySignalsWithTradingPolicyStrategy(
                        signals_by_date=signals_by_date,
                        market_env_by_date=market_env_by_date,
                        policy_cfg_override=override_cfg,
                        name="TradingPolicyTuningReplay",
                    ),
                )
        except OFFLINE_REPORT_BEST_EFFORT_EXCEPTIONS as exc:
            error_row: JsonDict = {
                "candidate": {"cash_shift": cash_shift, "turnover_scale": turn_scale, "entry_delta_shift": delta_shift},
                "status": "error",
                "reason": str(exc),
            }
            results.append(error_row)
            continue

        portfolio_history = _json_rows_or_empty(getattr(backtest_res, "portfolio_history", None))

        metrics = compute_basic_metrics(backtest_res)
        exec_diag = _svc_helper("_extract_execution_diagnostics")(
            result=backtest_res,
            signals_by_date=signals_by_date,
            window_end=window_end,
        )
        avg_nav = _svc_helper("_avg_nav")(portfolio_history) or 0.0
        turnover = 0.0
        try:
            cost_obj = _dict_or_empty(exec_diag.get("cost"))
            turnover = _safe_float_for_snapshot_seed(cost_obj.get("turnover"))
        except (AttributeError, TypeError, ValueError, OverflowError):
            turnover = 0.0
        turnover_ratio = float(turnover / avg_nav) if avg_nav > 0.0 else None

        score: float | None = None
        if bool(metrics.get("success")):
            try:
                total_return = _safe_float_for_snapshot_seed(metrics.get("total_return"))
                max_dd = _safe_float_for_snapshot_seed(metrics.get("max_drawdown"))
                dd_pen = float(cfg_t.drawdown_penalty)
                to_pen = float(cfg_t.turnover_penalty)
                tr = float(turnover_ratio) if turnover_ratio is not None else 0.0
                score = float(total_return) - dd_pen * abs(float(max_dd)) - to_pen * float(tr)
            except (TypeError, ValueError, OverflowError):
                score = None

        candidate_row: JsonDict = {
            "candidate": {"cash_shift": cash_shift, "turnover_scale": turn_scale, "entry_delta_shift": delta_shift},
            "status": "ok",
            "score": score,
            "metrics_basic": dict(metrics),
            "execution_diagnostics": dict(exec_diag),
            "avg_nav": float(avg_nav) if avg_nav > 0.0 else None,
            "turnover_ratio": float(turnover_ratio) if turnover_ratio is not None else None,
            "facts_only": True,
        }
        results.append(candidate_row)

        if score is not None and (best_score is None or score > best_score):
            best_score = float(score)
            best_row = candidate_row

    out["best"] = dict(best_row) if isinstance(best_row, dict) else None
    out["status"] = "ok"
    out["summary"] = f"trading_policy_tuning: window_end={window_end}, candidates={len(results)}"

    if write:
        svc.POLICY_TUNING_OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _svc_helper("_safe_write_json")(svc.POLICY_TUNING_OUT_LAST, out)
        hist_path = svc.POLICY_TUNING_OUT_HIST_DIR / f"{window_end}_{run_id}_trading_policy_tuning.json"
        _svc_helper("_safe_write_json")(hist_path, out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(svc.POLICY_TUNING_OUT_LAST).replace("\\\\", "/")
            out["artifacts"]["history"] = str(hist_path).replace("\\\\", "/")

    return out


