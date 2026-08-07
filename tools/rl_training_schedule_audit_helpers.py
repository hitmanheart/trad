# 文件路径：tools/rl_training_schedule_audit_helpers.py
# 文件名：rl_training_schedule_audit_helpers.py
# 文件职责：承接 run_rl_training_from_schedule 中训练审计、风格差异、reward candidate、quickcheck 与 cloud review 的只读 helper，缩小正式训练外壳体积。

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol, SupportsFloat, SupportsIndex

from share.utils.utc_time import utc_now
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

__all__ = [
    '_role_contract_fields_for_trader',
    '_build_role_observation_fit_audit',
    '_build_reward_candidate_pack_summary',
    '_build_execution_friction_summary',
    '_normalize_compare_score_weights',
    '_build_compare_score_weight_audit',
    '_extract_schedule_profile_for_audit',
    '_build_training_schedule_profile_audit',
    '_build_research_divergence_gate',
    '_extract_schedule_meta',
    '_schedule_requires_explicit_allow',
    '_split_csv',
    '_normalized_trader_list',
    '_build_active_task_payload_from_parallel_event',
    '_active_traders_for_parallel_event',
    '_normalize_optimization_lane',
    '_selected_reward_candidate_traders_requiring_regression',
    '_selected_shadow_reset_enabled_traders',
    '_selected_observation_schema_overrides',
    '_schedule_allows_shadow_reset_diagnostic',
    '_validate_selected_schedule_entries_for_mode',
    '_regression_baseline_file_name',
    '_baseline_trader_types_match',
    '_resolve_regression_baseline_path',
    '_parse_reuse_selection_mapping',
    '_parse_run_id_mapping',
    '_build_selection_reuse_summary_line',
    '_latest_snapshot_trade_date_ymd_from_receipts',
    '_ymd_to_iso',
    '_safe_float',
    '_as_dict',
    '_select_stock_selection_quality_weekly_row',
    '_build_stock_selection_quality_quickcheck_trader_row',
    '_build_stock_selection_quality_quickcheck',
    '_collect_local_index_daily_coverage',
    '_build_index_daily_preflight',
    '_collect_market_env_cache_targets',
    '_build_training_preflight_summary',
    '_build_curriculum_window_design_preflight',
    '_build_training_preflight_bundle',
    '_build_plan_input_consistency_summary_fields',
    '_build_plan_input_consistency_missing_window_payload',
    '_build_plan_input_consistency_diag_base',
    '_apply_plan_input_consistency_refresh_outcome',
    '_dedupe_keep_order',
    '_sample_symbols_for_prewarm',
    '_build_prewarm_symbol_plan',
    '_count_loaded_vs_missing_symbols',
    '_build_prewarm_trader_result',
    '_build_prewarm_trader_symbol_inputs',
    '_build_selector_quality_quickcheck_summary_fields',
    '_build_ohlcv_prewarm_summary_fields',
    '_build_curriculum_window_design_summary_fields',
    '_try_read_json_dict',
    '_training_plan_path_for',
    '_clone_jsonable_dict',
    '_load_plan_inputs_for_refresh',
    '_normalize_refresh_trader_order',
    '_build_backfill_refresh_diag',
    '_trigger_training_post_eval_cloud_review_for_batch',
    '_cosine_sim_3',
    '_jaccard',
    '_topn_jaccard',
    '_abs_diff',
    '_host_path_from_container_path',
    '_load_selection_artifact_fine_symbols',
    '_extract_style_divergence_metrics_from_result',
    '_build_behavior_profile_from_style_metrics',
    '_build_behavior_profile_summary_line',
    '_build_style_divergence_pair_row',
    '_build_style_divergence_summary_block',
    '_build_style_divergence_report_base',
    '_build_style_divergence_report',
    '_apply_style_divergence_manifest_metadata',
]


# Placeholder bindings for static analysis; configure_main_module() overwrites them at runtime.
RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS: tuple[type[BaseException], ...] = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
)
RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS: tuple[type[BaseException], ...] = (
    TypeError,
    ValueError,
    OverflowError,
)
RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS: tuple[type[BaseException], ...] = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)
RL_OBSERVATION_SCHEMA_VERSION_FORMAL = ""


def get_formal_rl_observation_schema_version(trader_type: str | None) -> str:
    _ = trader_type
    return str(RL_OBSERVATION_SCHEMA_VERSION_FORMAL)


_CLOUD_REVIEW_ACCEPTED_STATUSES: set[str] = set()
_FORMALIZED_REWARD_CANDIDATE_PACK_IDS: set[str] = set()
_OPTIMIZATION_LANES: set[str] = set()
_REWARD_CANDIDATE_PACK_PRESETS: dict[str, dict[str, Any]] = {}
_ROLE_CONTRACT_FIELDS: dict[str, dict[str, Any]] = {}
_ROLE_CONTRACT_SOURCE_DOC = ""
_ROLE_OBSERVATION_FIT_RULES: dict[str, dict[str, Any]] = {}
_STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST_PATH = Path("runtime_data/stock_selection_quality_weekly_rollup_last.json")
_STYLE_DIVERGENCE_SUMMARY_KEYS: tuple[str, ...] = ()


class _ResolveSymbolDailyDir(Protocol):
    def __call__(self, raw_or_symbol_dir: Path) -> Path: ...


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_object_required:{path}")
    return payload


def _safe_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        if isinstance(v, str | bytes | bytearray | SupportsFloat | SupportsIndex):
            return float(v)
        return None
    except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
        return None


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_exception_tuple(value: object) -> tuple[type[BaseException], ...]:
    if not isinstance(value, tuple):
        return ()
    return tuple(item for item in value if isinstance(item, type) and issubclass(item, BaseException))


def _coerce_main_module_bindings() -> None:
    global RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS
    global RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS
    global RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS
    RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS = _as_exception_tuple(
        RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS
    )
    RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS = _as_exception_tuple(
        RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS
    )
    RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS = _as_exception_tuple(
        RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS
    )


def _safe_len(value: object) -> int:
    if isinstance(value, list | tuple | set | dict):
        return len(value)
    return 0


def _safe_float_list(values: list[object]) -> list[float]:
    out: list[float] = []
    for value in values:
        numeric = _safe_float(value)
        out.append(float(numeric or 0.0))
    return out


def _safe_dict_float(value: object, key: str) -> float:
    node = _as_dict(value)
    numeric = _safe_float(node.get(key))
    return float(numeric or 0.0)


def _summary_block_value(summary: dict[str, Any], key: str, metric: str) -> object:
    block = _as_dict(summary.get(key))
    return block.get(metric)


def _risk_response_rate(metrics: dict[str, Any], key: str) -> float:
    risk_response = _as_dict(metrics.get("risk_response"))
    return float(_safe_float(risk_response.get(key)) or 0.0)


def configure_main_module(main_module: object) -> None:
    for name in [
        'RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS',
        'RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS',
        'RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS',
        'RL_OBSERVATION_SCHEMA_VERSION_FORMAL',
        'get_formal_rl_observation_schema_version',
        '_CLOUD_REVIEW_ACCEPTED_STATUSES',
        '_FORMALIZED_REWARD_CANDIDATE_PACK_IDS',
        '_OPTIMIZATION_LANES',
        '_REWARD_CANDIDATE_PACK_PRESETS',
        '_ROLE_CONTRACT_FIELDS',
        '_ROLE_CONTRACT_SOURCE_DOC',
        '_ROLE_OBSERVATION_FIT_RULES',
        '_STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST_PATH',
        '_STYLE_DIVERGENCE_SUMMARY_KEYS',
        '_read_json',
        '_safe_float',
    ]:
        globals()[name] = getattr(main_module, name)
    _coerce_main_module_bindings()


def _collect_local_index_daily_coverage(*, dataset_dir: Path) -> dict[str, Any]:
    pat = re.compile(r"^(\d{8})_index_daily\.csv$")
    dates: list[str] = []
    if dataset_dir.exists():
        for item in dataset_dir.glob("*.csv"):
            m = pat.match(item.name)
            if m:
                dates.append(m.group(1))
    dates = sorted(set(dates))
    latest = dates[-1] if dates else ""
    oldest = dates[0] if dates else ""
    return {
        "dataset_dir": str(dataset_dir.as_posix()),
        "exists": bool(dataset_dir.exists()),
        "snapshot_file_count": int(len(dates)),
        "oldest_trade_date": oldest,
        "latest_trade_date": latest,
    }


def _build_index_daily_preflight(*, coverage: dict[str, Any], as_of_date: str) -> dict[str, Any]:
    latest = str(coverage.get("latest_trade_date") or "").strip()
    gap_days: int | None = None
    if latest and str(as_of_date or "").strip():
        try:
            latest_dt = datetime.strptime(latest, "%Y%m%d").date()
            target_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
            gap_days = int((target_dt - latest_dt).days)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            gap_days = None
    ready = bool(latest)
    if gap_days is not None:
        ready = ready and gap_days <= 7
    return {
        "status": "ready" if ready else "attention",
        "local_index_daily": dict(coverage),
        "requested_as_of_date": str(as_of_date or ""),
        "calendar_gap_days_vs_as_of_date": gap_days,
        "note": "facts-only：训练前先看本地 index_daily 是否足够新，减少拿旧指数数据白跑长训。",
    }


def _collect_market_env_cache_targets(*, schedule: dict[str, Any], traders: list[str]) -> dict[str, Any]:
    index_symbols: list[str] = []
    lookback_days = 120
    for trader in list(traders or []):
        node = _as_dict(schedule.get(str(trader)))
        index_symbol = str(node.get("market_env_index_symbol") or "000001.SH").strip() or "000001.SH"
        if index_symbol not in index_symbols:
            index_symbols.append(index_symbol)
        try:
            lookback_days = max(int(lookback_days), int(node.get("market_env_lookback_days") or 120))
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            lookback_days = max(int(lookback_days), 120)
    return {
        "index_symbols": list(index_symbols or ["000001.SH"]),
        "lookback_days": int(max(20, lookback_days)),
    }


def _build_training_preflight_summary(preflight: dict[str, Any]) -> dict[str, Any]:
    raw = preflight if isinstance(preflight, dict) else {}
    index_daily = _as_dict(raw.get("index_daily"))
    market_env = _as_dict(raw.get("market_env_daily_facts"))
    targets = _as_dict(raw.get("market_env_cache_targets"))
    ohlcv_prewarm = _as_dict(raw.get("ohlcv_prewarm"))
    compare_baseline_advisory = _as_dict(raw.get("compare_baseline_advisory"))
    market_env_status = str(market_env.get("status") or "").strip()
    market_env_ready = bool(market_env.get("ready"))
    if "ready" not in market_env:
        market_env_ready = bool(market_env.get("success")) or market_env_status == "ready"
    market_env_effective_source = str(
        market_env.get("effective_source") or market_env.get("source") or ""
    ).strip()
    return {
        "index_daily_status": str(index_daily.get("status") or ""),
        "index_daily_gap_days": index_daily.get("calendar_gap_days_vs_as_of_date"),
        "market_env_ready": bool(market_env_ready),
        "market_env_status": market_env_status,
        "market_env_effective_source": market_env_effective_source,
        "market_env_index_symbols": list(targets.get("index_symbols") or []),
        "market_env_lookback_days": int(targets.get("lookback_days") or 0),
        **_build_plan_input_consistency_summary_fields(raw.get("plan_input_consistency")),
        **_build_selector_quality_quickcheck_summary_fields(raw.get("stock_selection_quality_quickcheck")),
        **_build_ohlcv_prewarm_summary_fields(ohlcv_prewarm),
        **_build_curriculum_window_design_summary_fields(raw.get("curriculum_window_design")),
        "compare_baseline_advisory_status": str(compare_baseline_advisory.get("status") or ""),
        "compare_baseline_advisory_reason": str(compare_baseline_advisory.get("reason") or ""),
        "compare_baseline_advisory_trader_count": int(len(compare_baseline_advisory.get("traders") or [])),
        "compare_baseline_advisory_summary_line": str(compare_baseline_advisory.get("summary_line") or ""),
    }


def _build_training_preflight_bundle(
    *,
    index_daily_preflight: dict[str, Any],
    market_env_cache_targets: dict[str, Any],
    market_env_daily_facts_preflight: dict[str, Any],
    curriculum_window_design_preflight: dict[str, Any],
    plan_input_consistency_preflight: dict[str, Any],
    stock_selection_quality_quickcheck: dict[str, Any],
    ohlcv_prewarm: dict[str, Any],
    compare_baseline_advisory: dict[str, Any] | None,
    sched_path: Path,
    traders: list[str],
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    summary_source = {
        "index_daily": dict(index_daily_preflight),
        "market_env_cache_targets": dict(market_env_cache_targets),
        "market_env_daily_facts": dict(market_env_daily_facts_preflight),
        "curriculum_window_design": dict(curriculum_window_design_preflight),
        "plan_input_consistency": dict(plan_input_consistency_preflight),
        "stock_selection_quality_quickcheck": dict(stock_selection_quality_quickcheck),
        "ohlcv_prewarm": dict(ohlcv_prewarm),
        "compare_baseline_advisory": dict(compare_baseline_advisory or {}),
    }
    training_preflight: dict[str, Any] = {
        "facts_only": True,
        **summary_source,
        "summary": _build_training_preflight_summary(summary_source),
        "note": "训练前默认只做留痕和预热；但若最新 trader plan 与当前主链仍存在 stale_plan_inputs 且自动刷新失败，则正式训练会 fail-fast 阻断。",
    }
    if bool(plan_input_consistency_preflight.get("blocked")):
        return training_preflight, {
            "status": "blocked",
            "reason": str(plan_input_consistency_preflight.get("reason") or "stale_plan_inputs_after_refresh"),
            "message": str(plan_input_consistency_preflight.get("summary_line") or ""),
            "schedule_path": str(sched_path.as_posix()),
            "trader_types": list(traders),
            "training_preflight": dict(training_preflight),
        }
    if bool(curriculum_window_design_preflight.get("blocked")):
        return training_preflight, {
            "status": "blocked",
            "reason": str(curriculum_window_design_preflight.get("reason") or "curriculum_window_design_invalid"),
            "message": str(curriculum_window_design_preflight.get("summary_line") or ""),
            "schedule_path": str(sched_path.as_posix()),
            "trader_types": list(traders),
            "training_preflight": dict(training_preflight),
        }
    return training_preflight, None


def _build_plan_input_consistency_summary_fields(payload: object) -> dict[str, Any]:
    plan_input_consistency = payload if isinstance(payload, dict) else {}
    return {
        "plan_input_consistency_status": str(plan_input_consistency.get("status") or ""),
        "plan_input_consistency_window_end": str(plan_input_consistency.get("latest_plan_window_end") or ""),
        "plan_input_consistency_stale": bool(plan_input_consistency.get("stale_plan_inputs")),
        "plan_input_consistency_refresh_status": str(plan_input_consistency.get("refresh_status") or ""),
        "plan_input_consistency_stale_trader_count": int(
            len(plan_input_consistency.get("stale_traders") or [])
        ),
    }


def _build_selector_quality_quickcheck_summary_fields(payload: object) -> dict[str, Any]:
    selector_quality_quickcheck = payload if isinstance(payload, dict) else {}
    return {
        "selector_quality_quickcheck_status": str(selector_quality_quickcheck.get("status") or ""),
        "selector_quality_quickcheck_recommended_action": str(
            selector_quality_quickcheck.get("recommended_action") or ""
        ),
        "selector_quality_quickcheck_stop_training_recommended": bool(
            selector_quality_quickcheck.get("stop_training_recommended")
        ),
        "selector_quality_quickcheck_severe_trader_count": int(
            len(selector_quality_quickcheck.get("severe_traders") or [])
        ),
        "selector_quality_quickcheck_warning_trader_count": int(
            len(selector_quality_quickcheck.get("warning_traders") or [])
        ),
        "selector_quality_quickcheck_insufficient_trader_count": int(
            len(selector_quality_quickcheck.get("insufficient_traders") or [])
        ),
        "selector_quality_quickcheck_summary_line": str(selector_quality_quickcheck.get("summary_line") or ""),
    }


def _build_ohlcv_prewarm_summary_fields(payload: object) -> dict[str, Any]:
    ohlcv_prewarm = payload if isinstance(payload, dict) else {}
    return {
        "ohlcv_prewarm_status": str(ohlcv_prewarm.get("status") or ""),
        "ohlcv_prewarm_requested_symbols": int(ohlcv_prewarm.get("requested_symbols") or 0),
        "ohlcv_prewarm_loaded_symbols": int(ohlcv_prewarm.get("loaded_symbols") or 0),
        "ohlcv_prewarm_wall_seconds": float(ohlcv_prewarm.get("wall_seconds") or 0.0),
    }


def _extract_positive_reward_horizon_weights(
    reward_shaping_config: object,
) -> dict[int, float]:
    cfg = reward_shaping_config if isinstance(reward_shaping_config, dict) else {}
    raw_weights = _as_dict(cfg.get("multi_horizon_return_weights"))
    out: dict[int, float] = {}
    for key, raw_val in raw_weights.items():
        key_text = str(key or "").strip().lower()
        if not key_text.startswith("h"):
            continue
        try:
            horizon = int(key_text[1:])
            weight = float(raw_val or 0.0)
        except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
            continue
        if horizon > 0 and weight > 0.0:
            out[int(horizon)] = float(weight)
    return dict(sorted(out.items()))


def _build_reward_horizon_maturity_profile(
    *,
    action_steps: int,
    horizon_weights: dict[int, float],
) -> dict[str, Any]:
    steps = max(0, int(action_steps))
    total_weight = float(sum(max(0.0, float(weight)) for weight in horizon_weights.values()))
    by_horizon: dict[str, Any] = {}
    weighted_mature_ratio = 0.0
    for horizon, weight in sorted(horizon_weights.items()):
        mature_steps = max(0, int(steps) - int(horizon))
        mature_ratio = float(mature_steps / steps) if steps > 0 else 0.0
        if total_weight > 0.0:
            weighted_mature_ratio += float(weight / total_weight) * mature_ratio
        by_horizon[f"h{int(horizon)}"] = {
            "weight": float(weight),
            "mature_steps": int(mature_steps),
            "action_steps": int(steps),
            "mature_ratio": float(mature_ratio),
        }
    return {
        "action_steps": int(steps),
        "weighted_mature_ratio": float(weighted_mature_ratio),
        "by_horizon": by_horizon,
    }


def _build_curriculum_window_design_preflight(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    blocked_traders: list[str] = []
    warning_traders: list[str] = []
    normalized_traders = [str(x).strip() for x in (traders or []) if str(x).strip()]
    for trader in normalized_traders:
        cfg = sched.get(str(trader)) if isinstance(sched.get(str(trader)), dict) else {}
        if not cfg:
            continue
        window_size = int(cfg.get("window_size") or 20)
        min_rows_required = int(cfg.get("min_rows_required") or max(window_size + 2, 30))
        configured_total_window = int(cfg.get("window_days") or 80)
        effective_total_window = max(int(min_rows_required), int(configured_total_window))
        configured_recent_window = int(cfg.get("recent_adaptation_window_days") or min(effective_total_window, 30))
        configured_current_window = int(cfg.get("current_market_window_days") or min(effective_total_window, 30))
        effective_recent_window = max(
            int(min_rows_required),
            min(int(effective_total_window), int(configured_recent_window)),
        )
        effective_current_window = max(
            int(min_rows_required),
            min(int(effective_recent_window), int(configured_current_window)),
        )
        effective_recent_steps = max(0, int(effective_recent_window) - int(window_size))
        effective_current_steps = max(0, int(effective_current_window) - int(window_size))
        effective_total_steps = max(0, int(effective_total_window) - int(window_size))
        reward_horizon_weights = _extract_positive_reward_horizon_weights(
            cfg.get("reward_shaping_config")
        )
        reward_horizons = sorted(reward_horizon_weights)
        reward_horizon_maturity = {
            "stage1": _build_reward_horizon_maturity_profile(
                action_steps=int(effective_total_steps),
                horizon_weights=reward_horizon_weights,
            ),
            "stage2": _build_reward_horizon_maturity_profile(
                action_steps=int(effective_recent_steps),
                horizon_weights=reward_horizon_weights,
            ),
            "current_eval": _build_reward_horizon_maturity_profile(
                action_steps=int(effective_current_steps),
                horizon_weights=reward_horizon_weights,
            ),
        }

        blocking_reasons: list[str] = []
        warning_reasons: list[str] = []
        if int(configured_recent_window) <= int(window_size):
            blocking_reasons.append(
                f"configured_recent_window_{int(configured_recent_window)}d_not_larger_than_window_size_{int(window_size)}d"
            )
        if int(configured_current_window) <= int(window_size):
            blocking_reasons.append(
                f"configured_current_window_{int(configured_current_window)}d_not_larger_than_window_size_{int(window_size)}d"
            )
        if int(configured_recent_window) < int(min_rows_required):
            warning_reasons.append(
                f"configured_recent_window_{int(configured_recent_window)}d_below_min_rows_required_{int(min_rows_required)}d_effective_{int(effective_recent_window)}d"
            )
        if int(configured_current_window) < int(min_rows_required):
            warning_reasons.append(
                f"configured_current_window_{int(configured_current_window)}d_below_min_rows_required_{int(min_rows_required)}d_effective_{int(effective_current_window)}d"
            )
        if int(configured_current_window) > int(configured_recent_window):
            warning_reasons.append(
                f"configured_current_window_{int(configured_current_window)}d_exceeds_recent_window_{int(configured_recent_window)}d_effective_clamped_to_{int(effective_current_window)}d"
            )
        if int(configured_recent_window) > int(configured_total_window):
            warning_reasons.append(
                f"configured_recent_window_{int(configured_recent_window)}d_exceeds_total_window_{int(configured_total_window)}d_effective_clamped_to_{int(effective_recent_window)}d"
            )
        if int(effective_recent_steps) < 10:
            warning_reasons.append(f"effective_recent_steps_only_{int(effective_recent_steps)}")
        if int(effective_current_steps) < 10:
            warning_reasons.append(f"effective_current_steps_only_{int(effective_current_steps)}")
        for stage_name, action_steps in (
            ("stage1", effective_total_steps),
            ("stage2", effective_recent_steps),
            ("current_eval", effective_current_steps),
        ):
            zero_maturity_horizons = [
                horizon
                for horizon in reward_horizons
                if int(action_steps) <= int(horizon)
            ]
            if zero_maturity_horizons:
                horizon_text = "_".join(f"h{int(horizon)}" for horizon in zero_maturity_horizons)
                warning_reasons.append(
                    f"reward_horizons_{horizon_text}_have_zero_mature_steps_in_{stage_name}_{int(action_steps)}_steps"
                )

        status = "ready"
        if blocking_reasons:
            status = "blocked"
            blocked_traders.append(str(trader))
        elif warning_reasons:
            status = "attention"
            warning_traders.append(str(trader))
        by_trader[str(trader)] = {
            "status": status,
            "configured_window_days": int(configured_total_window),
            "configured_recent_adaptation_window_days": int(configured_recent_window),
            "configured_current_market_window_days": int(configured_current_window),
            "window_size": int(window_size),
            "min_rows_required": int(min_rows_required),
            "effective_window_days": int(effective_total_window),
            "effective_total_steps": int(effective_total_steps),
            "effective_recent_adaptation_window_days": int(effective_recent_window),
            "effective_current_market_window_days": int(effective_current_window),
            "effective_recent_steps": int(effective_recent_steps),
            "effective_current_steps": int(effective_current_steps),
            "reward_horizons": list(reward_horizons),
            "reward_horizon_maturity": reward_horizon_maturity,
            "blocking_reasons": list(blocking_reasons),
            "warning_reasons": list(warning_reasons),
        }

    status = "ready"
    summary_line = "课程窗口设计通过：当前未发现会把训练训空或隐式改宽的明显配置冲突。"
    if blocked_traders:
        status = "blocked"
        summary_line = (
            f"课程窗口设计阻断：{','.join(blocked_traders)} 的 configured recent/current 窗口不大于 observation window，"
            "会导致 second stage/current market 语义失真。"
        )
    elif warning_traders:
        status = "attention"
        summary_line = (
            f"课程窗口设计提示：{','.join(warning_traders)} 存在窗口被 min_rows_required 放大、"
            "动作步不足或 reward horizon 没有真实足期标签，建议先收口课程与 reward 时域再开长跑。"
        )
    return {
        "facts_only": True,
        "status": status,
        "blocked": bool(blocked_traders),
        "reason": "curriculum_window_design_invalid" if blocked_traders else "",
        "summary_line": summary_line,
        "blocked_traders": list(blocked_traders),
        "warning_traders": list(warning_traders),
        "by_trader": by_trader,
    }


def _build_curriculum_window_design_summary_fields(payload: object) -> dict[str, Any]:
    curriculum_window_design = payload if isinstance(payload, dict) else {}
    return {
        "curriculum_window_design_status": str(curriculum_window_design.get("status") or ""),
        "curriculum_window_design_blocked_trader_count": int(
            len(curriculum_window_design.get("blocked_traders") or [])
        ),
        "curriculum_window_design_warning_trader_count": int(
            len(curriculum_window_design.get("warning_traders") or [])
        ),
        "curriculum_window_design_summary_line": str(curriculum_window_design.get("summary_line") or ""),
    }


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return None
    return payload if isinstance(payload, dict) else None


def _training_plan_path_for(*, plan_root: Path, as_of_date: str, trader_type: str) -> Path:
    day_dir = Path(plan_root) / str(as_of_date)
    if str(trader_type or "").strip() == "default":
        resolved = resolve_current_formal_team_plan_path(day_dir)
        return resolved if resolved is not None else (day_dir / "trading_plan_final.json")
    return day_dir / f"trading_plan_{str(trader_type).strip()}.json"


def _is_formal_trading_plan_root(plan_root: Path) -> bool:
    """Training audit must never regenerate the scheduler-owned plan SSOT."""
    try:
        return plan_root.resolve() == (Path("reports") / "trader_plans").resolve()
    except OSError:
        return str(plan_root).replace("\\", "/").rstrip("/") == "reports/trader_plans"


def _clone_jsonable_dict(payload: dict[str, Any] | None) -> dict[str, Any]:
    node = payload if isinstance(payload, dict) else {}
    return json.loads(json.dumps(node, ensure_ascii=False)) if node else {}


def _load_plan_inputs_for_refresh(
    *,
    plan_root: Path,
    as_of_date: str,
    trader_type: str,
) -> dict[str, Any]:
    plan_path = _training_plan_path_for(plan_root=plan_root, as_of_date=as_of_date, trader_type=trader_type)
    payload = _try_read_json_dict(plan_path) or {}
    raw_inputs = _as_dict(payload.get("plan_inputs"))
    default_inputs = _as_dict(raw_inputs.get("default"))
    trader_inputs = _as_dict(raw_inputs.get(str(trader_type)))

    if str(trader_type) == "default":
        return {"default": _clone_jsonable_dict(default_inputs)} if default_inputs else {}

    out: dict[str, Any] = {}
    if default_inputs:
        out["default"] = _clone_jsonable_dict(default_inputs)
    if trader_inputs:
        out[str(trader_type)] = _clone_jsonable_dict(trader_inputs)
    return out


def _normalize_refresh_trader_order(stale_traders: list[str]) -> list[str]:
    normalized_traders = [
        str(item).strip()
        for item in list(stale_traders or [])
        if str(item).strip()
    ]
    ordered_traders: list[str] = []
    for trader in ["default", *normalized_traders]:
        if trader in normalized_traders and trader not in ordered_traders:
            ordered_traders.append(trader)
    return ordered_traders


def _build_backfill_refresh_diag(*, result: Any, missing_traders: list[str]) -> dict[str, Any]:
    return {
        "status": "ok" if int(getattr(result, "errors", 0) or 0) == 0 else "error",
        "missing_traders_requested": list(missing_traders),
        "files_written": int(getattr(result, "files_written", 0) or 0),
        "errors": int(getattr(result, "errors", 0) or 0),
        "missing_files_total": int(getattr(result, "missing_files_total", 0) or 0),
    }


def _refresh_training_plan_inputs_for_window_end(
    *,
    plan_root: Path,
    snapshot_root: Path,
    as_of_date: str,
    stale_traders: list[str],
) -> dict[str, Any]:
    from zservices.trading.replay.index_service import backfill_missing_trader_plans
    from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date

    if _is_formal_trading_plan_root(plan_root):
        return {
            "status": "blocked",
            "reason": "formal_plan_refresh_requires_scheduler_export",
            "refreshed_traders": [],
            "failed_traders": [],
            "skipped_trader_reasons": {},
            "missing_traders_before_refresh": [],
            "backfill": {},
        }

    ordered_traders = _normalize_refresh_trader_order(stale_traders)
    if not ordered_traders:
        return {
            "status": "skipped",
            "reason": "no_stale_traders",
            "refreshed_traders": [],
            "failed_traders": [],
            "missing_traders_before_refresh": [],
            "backfill": {},
        }

    missing_traders = [
        trader
        for trader in ordered_traders
        if not _training_plan_path_for(plan_root=plan_root, as_of_date=as_of_date, trader_type=trader).exists()
    ]
    backfill_diag: dict[str, Any] = {}
    if missing_traders:
        result = backfill_missing_trader_plans(
            plan_root=str(plan_root).replace("\\", "/"),
            snapshot_root=str(snapshot_root).replace("\\", "/"),
            account_snapshot_root=None,
            start_date=None,
            end_date=str(as_of_date),
            horizon_trading_days=1,
            trader_types=list(missing_traders),
            dry_run=False,
        )
        backfill_diag = _build_backfill_refresh_diag(result=result, missing_traders=missing_traders)

    refreshed_traders: list[str] = []
    failed_traders: list[str] = []
    skipped_traders: dict[str, str] = {}
    for trader in ordered_traders:
        plan_path = _training_plan_path_for(plan_root=plan_root, as_of_date=as_of_date, trader_type=trader)
        if not plan_path.exists():
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = "plan_missing_after_backfill"
            continue
        refresh_inputs = _load_plan_inputs_for_refresh(
            plan_root=plan_root,
            as_of_date=str(as_of_date),
            trader_type=str(trader),
        )
        if not refresh_inputs:
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = "missing_plan_inputs_for_refresh"
            continue
        try:
            generate_trading_plan_for_date(
                as_of_date=str(as_of_date),
                trader_types=None if str(trader) == "default" else [str(trader)],
                account_config=None,
                output_dir=str(plan_path.parent).replace("\\", "/"),
                plan_inputs=refresh_inputs,
                prefer_governed_output=False,
            )
        except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS as exc:
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = f"refresh_failed:{exc}"
            continue
        if plan_path.exists():
            refreshed_traders.append(str(trader))
        else:
            failed_traders.append(str(trader))
            skipped_traders[str(trader)] = "plan_missing_after_refresh"

    status = "ok" if not failed_traders else ("partial" if refreshed_traders else "error")
    return {
        "status": status,
        "reason": "" if status == "ok" else "refresh_failed_for_some_traders",
        "refreshed_traders": list(refreshed_traders),
        "failed_traders": list(failed_traders),
        "skipped_trader_reasons": dict(skipped_traders),
        "missing_traders_before_refresh": list(missing_traders),
        "backfill": dict(backfill_diag),
    }


def _ensure_latest_trading_plan_input_consistency(
    *,
    trader_types: list[str],
    allow_refresh: bool,
    as_of_date: str | None = None,
    plan_root: Path | None = None,
    snapshot_root: Path | None = None,
) -> dict[str, Any]:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_input_consistency_snapshot,
        _list_plan_days,
        get_latest_plan_window_end,
    )

    resolved_plan_root = Path(plan_root) if plan_root is not None else (Path("reports") / "trader_plans")
    resolved_snapshot_root = (
        Path(snapshot_root) if snapshot_root is not None else (Path("runtime_data") / "stock_selection_history")
    )
    effective_traders: list[str] = []
    for trader in ["default", *list(trader_types or [])]:
        trader_key = str(trader).strip()
        if trader_key and trader_key not in effective_traders:
            effective_traders.append(trader_key)

    requested_as_of_date = str(as_of_date or "").strip()
    latest_window_end = ""
    requested_day: date | None = None
    if requested_as_of_date:
        try:
            requested_day = date.fromisoformat(requested_as_of_date)
        except ValueError:
            requested_day = None
    if requested_day is not None:
        eligible_days = [day for day in _list_plan_days(resolved_plan_root) if day <= requested_day]
        if eligible_days:
            latest_window_end = eligible_days[-1].isoformat()
    elif not latest_window_end:
        latest_window_end = str(
            get_latest_plan_window_end(plan_root=str(resolved_plan_root).replace("\\", "/")) or ""
        ).strip()
    if not latest_window_end:
        return _build_plan_input_consistency_missing_window_payload()

    before = _build_window_end_plan_input_consistency_snapshot(
        plan_root=resolved_plan_root,
        window_end_day=date.fromisoformat(latest_window_end),
        trader_types=list(effective_traders),
    )
    stale_before = bool(before.get("stale_plan_inputs"))
    diag: dict[str, Any] = _build_plan_input_consistency_diag_base(
        latest_window_end=str(latest_window_end),
        before=before,
    )
    if not stale_before:
        diag["summary_line"] = f"最新 trader plan({latest_window_end}) 与当前主链一致，无需刷新。"
        return diag

    if not bool(allow_refresh):
        diag["refresh_status"] = "skipped_refresh_disabled"
        diag["summary_line"] = (
            f"最新 trader plan({latest_window_end}) 存在 stale_plan_inputs，但当前不允许自动刷新。"
        )
        return diag

    raw_stale_traders = before.get("stale_traders")
    stale_traders = [str(trader) for trader in raw_stale_traders] if isinstance(raw_stale_traders, list) else []
    refresh_diag = _refresh_training_plan_inputs_for_window_end(
        plan_root=resolved_plan_root,
        snapshot_root=resolved_snapshot_root,
        as_of_date=str(latest_window_end),
        stale_traders=stale_traders,
    )
    if str(refresh_diag.get("status") or "") == "blocked":
        diag.update(
            {
                "status": "blocked",
                "reason": str(
                    refresh_diag.get("reason") or "formal_plan_refresh_requires_scheduler_export"
                ),
                "refresh_attempted": True,
                "refresh_status": "blocked_formal_plan_refresh",
                "blocked": True,
                "refresh": dict(refresh_diag),
                "summary_line": (
                    f"最新 trader plan({latest_window_end}) 输入已过期；训练审计不得覆盖正式计划，"
                    "请先通过 scheduler 导出正式计划。"
                ),
            }
        )
        return diag
    after = _build_window_end_plan_input_consistency_snapshot(
        plan_root=resolved_plan_root,
        window_end_day=date.fromisoformat(latest_window_end),
        trader_types=list(effective_traders),
    )
    return _apply_plan_input_consistency_refresh_outcome(
        diag=diag,
        latest_window_end=str(latest_window_end),
        refresh_diag=refresh_diag,
        after=after,
    )


def _build_plan_input_consistency_missing_window_payload() -> dict[str, Any]:
    return {
        "facts_only": True,
        "status": "missing_plan_window",
        "latest_plan_window_end": "",
        "stale_plan_inputs": False,
        "stale_traders": [],
        "refresh_attempted": False,
        "refresh_status": "not_needed",
        "blocked": False,
        "summary_line": "当前没有可检查的最新 trader plan 窗口，暂不做 plan_input_consistency 预检。",
    }


def _build_plan_input_consistency_diag_base(
    *,
    latest_window_end: str,
    before: dict[str, Any],
) -> dict[str, Any]:
    stale_before = bool(before.get("stale_plan_inputs"))
    return {
        "facts_only": True,
        "status": "ready" if not stale_before else "attention",
        "latest_plan_window_end": str(latest_window_end),
        "stale_plan_inputs": bool(stale_before),
        "stale_traders": list(before.get("stale_traders") or []),
        "refresh_attempted": False,
        "refresh_status": "not_needed",
        "blocked": False,
        "before": dict(before),
    }


def _apply_plan_input_consistency_refresh_outcome(
    *,
    diag: dict[str, Any],
    latest_window_end: str,
    refresh_diag: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    stale_after = bool(after.get("stale_plan_inputs"))
    updated = dict(diag)
    updated.update(
        {
            "status": "ready" if not stale_after else "blocked",
            "stale_plan_inputs": bool(stale_after),
            "stale_traders": list(after.get("stale_traders") or []),
            "refresh_attempted": True,
            "refresh_status": "refreshed_ok" if not stale_after else str(refresh_diag.get("status") or "error"),
            "blocked": bool(stale_after),
            "refresh": dict(refresh_diag),
            "after": dict(after),
        }
    )
    if stale_after:
        updated["summary_line"] = (
            f"最新 trader plan({latest_window_end}) 已尝试自动刷新，但仍存在 stale_plan_inputs，正式训练需 fail-fast。"
        )
        updated["reason"] = "stale_plan_inputs_after_refresh"
    else:
        updated["summary_line"] = (
            f"最新 trader plan({latest_window_end}) 原先 stale，现已自动刷新并与当前主链一致。"
        )
    return updated


def _dedupe_keep_order(symbols: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in list(symbols or []):
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


def _sample_symbols_for_prewarm(*, symbols: list[str], limit: int, seed: int, preserve_order: bool) -> list[str]:
    ordered = _dedupe_keep_order(symbols)
    if limit <= 0 or len(ordered) <= int(limit):
        return ordered
    if preserve_order:
        return ordered[: int(limit)]
    import numpy as _np

    rng = _np.random.default_rng(int(seed))
    perm = list(rng.permutation(len(ordered)))
    picked = [ordered[int(i)] for i in perm[: int(limit)]]
    return _dedupe_keep_order(picked)


def _build_prewarm_symbol_plan(
    *,
    universe_symbols: list[str],
    candidate_symbols: list[str],
    max_broad: int,
    max_fine: int,
    seed: int,
) -> dict[str, Any]:
    broad_target = min(len(universe_symbols), max(int(max_broad), min(int(max_broad) * 2, 400)))
    fine_target = min(len(candidate_symbols), max(int(max_fine), min(int(max_fine) * 2, 600)))
    broad_symbols = _sample_symbols_for_prewarm(
        symbols=universe_symbols,
        limit=int(broad_target),
        seed=int(seed),
        preserve_order=False,
    )
    fine_symbols = _sample_symbols_for_prewarm(
        symbols=candidate_symbols,
        limit=int(fine_target),
        seed=int(seed) + 1,
        preserve_order=True,
    )
    requested_symbols = _dedupe_keep_order(list(broad_symbols) + list(fine_symbols))
    return {
        "broad_target": int(broad_target),
        "fine_target": int(fine_target),
        "broad_symbols": list(broad_symbols),
        "fine_symbols": list(fine_symbols),
        "requested_symbols": list(requested_symbols),
    }


def _count_loaded_vs_missing_symbols(
    *,
    requested_symbols: list[str],
    load_symbol_window: Callable[[str], object],
) -> tuple[int, int]:
    loaded_count = 0
    missing_count = 0
    for sym in list(requested_symbols or []):
        df = load_symbol_window(str(sym))
        if df is None or getattr(df, "empty", True):
            missing_count += 1
        else:
            loaded_count += 1
    return int(loaded_count), int(missing_count)


def _build_prewarm_trader_result(
    *,
    window_days: int,
    min_rows_required: int,
    requested_symbols: list[str],
    broad_symbols: list[str],
    fine_symbols: list[str],
    loaded_count: int,
    missing_count: int,
    enable_cyq_features: bool,
    started_at: float,
) -> dict[str, Any]:
    return {
        "window_days": int(window_days),
        "min_rows_required": int(min_rows_required),
        "requested_symbols": int(len(requested_symbols)),
        "loaded_symbols": int(loaded_count),
        "missing_symbols": int(missing_count),
        "broad_symbols_sampled": int(len(broad_symbols)),
        "candidate_symbols_sampled": int(len(fine_symbols)),
        "enable_cyq_features": bool(enable_cyq_features),
        "wall_seconds": round(max(time.perf_counter() - started_at, 0.0), 3),
    }


def _build_prewarm_trader_symbol_inputs(
    *,
    meta: dict[str, Any],
    trader: str,
    args_seed: int,
    default_symbol_dir: Path,
    raw_root: Path,
    stock_pool_symbols: list[str],
    runtime_dir_default: Path,
    resolve_observation_profile: Callable[[dict[str, Any]], dict[str, Any]],
    resolve_symbol_daily_dir: _ResolveSymbolDailyDir,
    load_universe_symbols_from_local_daily_dir: Callable[[Path], list[str]],
    load_candidate_pool: Callable[..., list[str]],
    restrict_symbols_to_formal_universe: Callable[..., tuple[list[str], object]],
    filter_symbols_for_local_d1_features: Callable[..., tuple[list[str], object]],
) -> dict[str, Any]:
    observation_profile_diag = resolve_observation_profile(meta)
    enable_cyq_features = bool(
        (observation_profile_diag.get("requested_switches") or {}).get("enable_cyq_features", True)
    )
    runtime_dir = Path(str(meta.get("runtime_dir") or runtime_dir_default))
    data_root = Path(str(meta.get("data_root") or default_symbol_dir))
    data_root = resolve_symbol_daily_dir(raw_or_symbol_dir=data_root)
    seed = int(meta.get("seed") or args_seed)
    window_days = int(meta.get("window_days") or 80)
    window_size = int(meta.get("window_size") or 20)
    min_rows_required = int(meta.get("min_rows_required") or max(window_size + 2, 30))
    max_broad = int(meta.get("max_broad_symbols") or 200)
    max_fine = int(meta.get("max_fine_symbols") or 300)

    universe_symbols: list[str] = []
    if isinstance(meta.get("universe_symbols"), list):
        universe_symbols = [str(s).strip() for s in meta["universe_symbols"] if str(s).strip()]
    if not universe_symbols and stock_pool_symbols:
        universe_symbols = list(stock_pool_symbols)
    if not universe_symbols:
        universe_symbols = load_universe_symbols_from_local_daily_dir(data_root)

    candidate_symbols = load_candidate_pool(
        runtime_dir=runtime_dir,
        trader_type=str(trader),
        explicit_path=meta.get("candidate_snapshot_path"),
    )

    if stock_pool_symbols:
        universe_symbols, _ = restrict_symbols_to_formal_universe(
            symbols=universe_symbols,
            allowed_symbols=stock_pool_symbols,
            label="prewarm_universe_formal_stock_pool",
        )
        candidate_symbols, _ = restrict_symbols_to_formal_universe(
            symbols=candidate_symbols,
            allowed_symbols=stock_pool_symbols,
            label="prewarm_candidate_formal_stock_pool",
        )

    universe_symbols, _ = filter_symbols_for_local_d1_features(
        symbols=universe_symbols,
        raw_root=raw_root,
        enable_cyq_features=bool(enable_cyq_features),
        label="prewarm_universe",
    )
    candidate_symbols, _ = filter_symbols_for_local_d1_features(
        symbols=candidate_symbols,
        raw_root=raw_root,
        enable_cyq_features=bool(enable_cyq_features),
        label="prewarm_candidate",
    )

    return {
        "enable_cyq_features": bool(enable_cyq_features),
        "runtime_dir": runtime_dir,
        "data_root": data_root,
        "seed": int(seed),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "min_rows_required": int(min_rows_required),
        "max_broad": int(max_broad),
        "max_fine": int(max_fine),
        "universe_symbols": list(universe_symbols),
        "candidate_symbols": list(candidate_symbols),
    }


def _role_contract_fields_for_trader(trader_type: str) -> dict[str, Any]:
    tt = str(trader_type or "").strip().lower()
    node = _ROLE_CONTRACT_FIELDS.get(tt)
    if isinstance(node, dict):
        return dict(node)
    return {
        "role_contract_version": "unknown_role_contract_v1",
        "role_identity": f"{tt or 'unknown'} trader role contract not explicitly registered",
        "role_source": _ROLE_CONTRACT_SOURCE_DOC,
        "role_profit_style_card": {},
        "role_profit_style_summary_line": "",
    }


def _build_role_observation_fit_audit(*, trader_type: str, manifest_meta: dict[str, Any]) -> dict[str, Any]:
    tt = str(trader_type or "").strip().lower()
    rule = dict(_ROLE_OBSERVATION_FIT_RULES.get(tt) or {})
    schema = str(manifest_meta.get("observation_schema_version") or manifest_meta.get("observation_profile") or "").strip()
    feature_set_id = str(manifest_meta.get("feature_set_id") or "").strip()
    latest_trade_date = str(manifest_meta.get("latest_complete_trade_date") or "").strip()
    if not rule:
        return {
            "status": "unknown",
            "trader_type": tt,
            "observation_schema_version": schema,
            "feature_set_id": feature_set_id,
            "latest_complete_trade_date": latest_trade_date,
            "summary_line": f"未注册 {tt or 'unknown'} 的 observation 适配规则，暂不能判断。",
        }
    return {
        "status": str(rule.get("status") or "unknown"),
        "trader_type": tt,
        "role_positioning": str(rule.get("positioning") or ""),
        "observation_schema_version": schema,
        "feature_set_id": feature_set_id,
        "latest_complete_trade_date": latest_trade_date,
        "supported_edges": list(rule.get("supported_edges") or []),
        "missing_edges": list(rule.get("missing_edges") or []),
        "next_step": str(rule.get("next_step") or ""),
        "summary_line": str(rule.get("summary_line") or ""),
    }


def _build_reward_candidate_pack_summary(*, manifest_meta: dict[str, Any], trader_type: str) -> dict[str, Any] | None:
    lane = _normalize_optimization_lane(manifest_meta.get("optimization_lane"))
    if str(lane) != "reward_candidate":
        return None
    pack_id = str(manifest_meta.get("optimization_pack_id") or "").strip()
    preset = dict(_REWARD_CANDIDATE_PACK_PRESETS.get(pack_id) or {})
    compare_baseline_run_id = str(manifest_meta.get("compare_baseline_run_id") or "").strip()
    if pack_id in _FORMALIZED_REWARD_CANDIDATE_PACK_IDS:
        return {
            "status": "formalized_default_pack",
            "target_trader": str(trader_type or "").strip().lower(),
            "pack_id": pack_id,
            "compare_baseline_run_id": compare_baseline_run_id,
            "summary_line": (
                f"reward_candidate 已批准并并入正式默认训练入口 pack={pack_id or '-'}；"
                "当前应回到统一 formal/challenger 证据链，重点看 promotion gate 与多窗口真钱表现。"
            ),
        }
    pack_application = _as_dict(manifest_meta.get("reward_candidate_pack_application"))
    applied_pack_id = str(pack_application.get("pack_id") or "").strip()
    if str(pack_application.get("status") or "").strip().lower() == "applied" and applied_pack_id == pack_id:
        primary_knobs = [
            str(item)
            for item in list(pack_application.get("applied_reward_shaping_keys") or [])
            if str(item).strip()
        ]
        return {
            "status": "preset_registered",
            "target_trader": str(pack_application.get("target_trader") or trader_type).strip().lower(),
            "pack_id": pack_id,
            "compare_baseline_run_id": compare_baseline_run_id,
            "goal": str(preset.get("goal") or ""),
            "primary_knobs": primary_knobs,
            "acceptance_focus": list(preset.get("acceptance_focus") or []),
            "summary_line": (
                f"reward_candidate 已由训练执行 registry 应用 pack={pack_id or '-'}；"
                "manifest 中的实际应用回执是注册状态的权威证据。"
            ),
        }
    if not preset:
        return {
            "status": "custom_or_unknown_pack",
            "target_trader": str(trader_type or "").strip().lower(),
            "pack_id": pack_id,
            "compare_baseline_run_id": compare_baseline_run_id,
            "summary_line": (
                f"reward_candidate 未注册预设 pack={pack_id or '-'}；"
                "当前仍应先看 smoke+formal regression 与 20d/60d 真钱证据。"
            ),
        }
    return {
        "status": "preset_registered",
        "target_trader": str(preset.get("target_trader") or str(trader_type or "").strip().lower()),
        "pack_id": pack_id,
        "compare_baseline_run_id": compare_baseline_run_id,
        "goal": str(preset.get("goal") or ""),
        "primary_knobs": list(preset.get("primary_knobs") or []),
        "acceptance_focus": list(preset.get("acceptance_focus") or []),
        "summary_line": str(preset.get("summary_line") or ""),
    }


def _build_execution_friction_summary(*, result_node: dict[str, Any]) -> dict[str, Any]:
    result = result_node if isinstance(result_node, dict) else {}
    evalm = _as_dict(_as_dict(result.get("metrics")).get("eval"))
    action_diag = _as_dict(evalm.get("action_diagnostics"))
    trade_exec = _as_dict(action_diag.get("trade_execution"))
    buy_exec = _as_dict(trade_exec.get("buy"))
    sell_exec = _as_dict(trade_exec.get("sell"))
    buy_diag = _as_dict(evalm.get("buy_execution_diagnostics"))
    partial_fill = _safe_float(buy_diag.get("buy_partial_fill_count_mean"))
    lot_blocked = _safe_float(buy_diag.get("buy_lot_size_blocked_count_mean"))
    fill_ratio = _safe_float(buy_diag.get("buy_fill_ratio_total_mean"))
    buy_blocked = int(buy_exec.get("blocked") or 0)
    sell_blocked = int(sell_exec.get("blocked") or 0)
    sell_block_reasons = _as_dict(sell_exec.get("block_reasons"))
    buy_block_reasons = _as_dict(buy_exec.get("block_reasons"))
    sell_no_position = int(sell_block_reasons.get("no_position") or 0)
    buy_cash_blocked = int(buy_block_reasons.get("insufficient_cash") or 0)
    blocked_total = int(buy_blocked + sell_blocked)
    top_reasons: list[str] = []
    for side, node in (("buy", buy_exec), ("sell", sell_exec)):
        reasons = _as_dict(node.get("block_reasons"))
        for key, raw_val in sorted(reasons.items(), key=lambda item: int(item[1] or 0), reverse=True):
            try:
                val = int(raw_val or 0)
            except RECOVERABLE_TRAINING_SCHEDULE_NUMERIC_EXCEPTIONS:
                val = 0
            if val <= 0:
                continue
            top_reasons.append(f"{side}:{key}={val}")
    if blocked_total <= 0 and (partial_fill or 0.0) <= 0.0 and (lot_blocked or 0.0) <= 0.0:
        summary_line = "执行摩擦较轻：当前训练结果里未见明显拒单/部分成交拖累。"
        status = "light"
    else:
        parts = [f"blocked={blocked_total}"]
        if partial_fill is not None:
            parts.append(f"partial_fill_mean={partial_fill:.2f}")
        if lot_blocked is not None:
            parts.append(f"lot_blocked_mean={lot_blocked:.2f}")
        if fill_ratio is not None:
            parts.append(f"fill_ratio_mean={fill_ratio:.3f}")
        if top_reasons:
            parts.append("top_reasons=" + ",".join(top_reasons[:3]))
        summary_line = "执行摩擦可见：" + "｜".join(parts)
        status = "friction_visible"
    return {
        "status": status,
        "blocked_total": blocked_total,
        "buy_blocked": buy_blocked,
        "sell_blocked": sell_blocked,
        "sell_no_position_count": sell_no_position,
        "buy_insufficient_cash_count": buy_cash_blocked,
        "buy_partial_fill_count_mean": partial_fill,
        "buy_lot_size_blocked_count_mean": lot_blocked,
        "buy_fill_ratio_total_mean": fill_ratio,
        "top_block_reasons": top_reasons[:5],
        "summary_line": summary_line,
    }


def _normalize_compare_score_weights(weights: object) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(weights, dict):
        return out
    for key in sorted(weights.keys(), key=lambda x: str(x)):
        val = _safe_float(weights.get(key))
        if val is None:
            continue
        out[str(key)] = float(round(float(val), 8))
    return out


def _build_compare_score_weight_audit(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    by_trader: dict[str, Any] = {}
    groups: dict[str, dict[str, Any]] = {}
    for tt in [str(x).strip() for x in (traders or []) if str(x).strip()]:
        cfg = sched.get(str(tt)) if isinstance(sched.get(str(tt)), dict) else {}
        weights = _normalize_compare_score_weights((cfg or {}).get("compare_score_weights"))
        if not weights:
            continue
        signature = json.dumps(weights, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        by_trader[str(tt)] = {
            "weights": dict(weights),
            "signature": signature,
        }
        bucket = groups.setdefault(
            signature,
            {
                "weights": dict(weights),
                "traders": [],
            },
        )
        bucket["traders"].append(str(tt))

    identical_groups: list[dict[str, Any]] = []
    for signature, node in groups.items():
        traders_in_group = sorted([str(x) for x in (node.get("traders") or []) if str(x).strip()])
        if len(traders_in_group) <= 1:
            continue
        identical_groups.append(
            {
                "signature": str(signature),
                "weights": dict(node.get("weights") or {}),
                "traders": traders_in_group,
            }
        )

    return {
        "by_trader": by_trader,
        "distinct_signature_count": int(len(groups)),
        "configured_trader_count": int(len(by_trader)),
        "all_distinct": bool(by_trader) and len(groups) == len(by_trader),
        "identical_groups": identical_groups,
        "status": "all_distinct" if by_trader and len(groups) == len(by_trader) else "shared_weights_detected",
    }


def _extract_schedule_profile_for_audit(cfg: dict[str, Any]) -> dict[str, Any]:
    algo_overrides = _as_dict(cfg.get("algo_overrides"))
    ent_coef = _safe_float(algo_overrides.get("ent_coef"))
    if ent_coef is None:
        ent_coef = _safe_float(cfg.get("ent_coef"))
    profile = {
        "ent_coef": float(round(float(ent_coef), 8)) if ent_coef is not None else None,
        "turnover_penalty_coef": _safe_float(cfg.get("turnover_penalty_coef")),
        "holding_count_penalty_coef": _safe_float(cfg.get("holding_count_penalty_coef")),
        "risk_pressure_reward_scale": _safe_float(cfg.get("risk_pressure_reward_scale")),
        "formal_repeat_runs": int(cfg.get("formal_repeat_runs") or 0),
        "formal_repeat_selection_mode": str(cfg.get("formal_repeat_selection_mode") or "").strip(),
        "repeat_seed_stride": int(cfg.get("repeat_seed_stride") or 0),
        "fine_selection_priority_ratio": _safe_float(cfg.get("fine_selection_priority_ratio")),
    }
    return {
        str(key): (float(round(float(value), 8)) if isinstance(value, float) else value)
        for key, value in profile.items()
    }


def _build_training_schedule_profile_audit(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> dict[str, Any]:
    field_value_sets: dict[str, set[str]] = {}
    by_trader: dict[str, Any] = {}
    groups: dict[str, dict[str, Any]] = {}
    normalized_traders = [str(x).strip() for x in (traders or []) if str(x).strip()]
    for tt in normalized_traders:
        cfg = sched.get(str(tt)) if isinstance(sched.get(str(tt)), dict) else {}
        if not cfg:
            continue
        profile = _extract_schedule_profile_for_audit(cfg)
        signature = json.dumps(profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        by_trader[str(tt)] = {
            "profile": dict(profile),
            "signature": signature,
        }
        for key, value in profile.items():
            field_value_sets.setdefault(str(key), set()).add(json.dumps(value, ensure_ascii=False, sort_keys=True))
        bucket = groups.setdefault(
            signature,
            {
                "profile": dict(profile),
                "traders": [],
            },
        )
        bucket["traders"].append(str(tt))

    identical_groups: list[dict[str, Any]] = []
    for signature, node in groups.items():
        traders_in_group = sorted([str(x) for x in (node.get("traders") or []) if str(x).strip()])
        if len(traders_in_group) <= 1:
            continue
        identical_groups.append(
            {
                "signature": str(signature),
                "profile": dict(node.get("profile") or {}),
                "traders": traders_in_group,
            }
        )
    differing_fields = sorted(
        [str(key) for key, values in field_value_sets.items() if len(values) > 1],
    )
    shared_fields = sorted(
        [str(key) for key, values in field_value_sets.items() if len(values) == 1],
    )
    all_distinct = bool(by_trader) and len(groups) == len(by_trader)
    return {
        "by_trader": by_trader,
        "distinct_signature_count": int(len(groups)),
        "configured_trader_count": int(len(by_trader)),
        "differing_fields": differing_fields,
        "shared_fields": shared_fields,
        "all_distinct": all_distinct,
        "identical_groups": identical_groups,
        "status": "all_distinct" if all_distinct else "shared_profiles_detected",
    }


def _build_research_divergence_gate(
    *,
    divergence_alert_level: str,
    divergence_alert_reasons: list[str],
) -> dict[str, Any]:
    alert_level = str(divergence_alert_level or "ok").strip() or "ok"
    reasons = [str(x).strip() for x in (divergence_alert_reasons or []) if str(x).strip()]
    if alert_level == "insufficient":
        return {
            "status": "insufficient_sample",
            "can_claim_independent_alpha_leg": False,
            "blocking_scope": "research_only",
            "summary_line": "样本不足：当前不能据此宣称 trader 已完成有效分化",
            "reasons": reasons,
        }
    if alert_level == "critical":
        return {
            "status": "restricted_independent_alpha_claim",
            "can_claim_independent_alpha_leg": False,
            "blocking_scope": "research_only",
            "summary_line": "行为重叠过高：本轮不得宣称新增独立赚钱腿",
            "reasons": reasons,
        }
    if alert_level == "warning":
        return {
            "status": "review_required",
            "can_claim_independent_alpha_leg": False,
            "blocking_scope": "research_only",
            "summary_line": "行为分化不足：本轮需人工复核后才能宣称新增独立赚钱腿",
            "reasons": reasons,
        }
    return {
        "status": "pass",
        "can_claim_independent_alpha_leg": True,
        "blocking_scope": "research_only",
        "summary_line": "行为分化达标：本轮允许继续按独立赚钱腿研究",
        "reasons": reasons,
    }


def _extract_schedule_meta(sched: dict[str, Any]) -> dict[str, Any]:
    node = sched.get("__schedule_meta__") if isinstance(sched, dict) else {}
    return dict(node) if isinstance(node, dict) else {}


def _schedule_requires_explicit_allow(*, sched_path: Path, sched: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    path_s = str(sched_path.as_posix())
    meta = _extract_schedule_meta(sched)
    is_tmp_schedule = path_s.startswith("runtime_data/tmp/")
    diagnostic_only = bool(meta.get("diagnostic_only"))
    warning_flags = {
        "tmp_runtime_schedule": bool(is_tmp_schedule),
        "diagnostic_only": bool(diagnostic_only),
        "diagnostic_kind": str(meta.get("diagnostic_kind") or ""),
        "do_not_use_for_regular_weekly_training": bool(meta.get("do_not_use_for_regular_weekly_training")),
    }
    return bool(is_tmp_schedule or diagnostic_only), warning_flags


def _split_csv(s: str) -> list[str]:
    out: list[str] = []
    for x in str(s or "").split(","):
        v = x.strip()
        if v:
            out.append(v)
    return out


def _normalized_trader_list(traders: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in traders:
        tt = str(item or "").strip()
        if not tt or tt in seen:
            continue
        seen.add(tt)
        out.append(tt)
    return out


def _build_active_task_payload_from_parallel_event(
    *,
    event: dict[str, Any],
    total_traders: list[str],
) -> dict[str, Any]:
    evt = dict(event or {})
    wave_traders = _normalized_trader_list([str(x) for x in (evt.get("wave_traders") or [])])
    completed_traders = _normalized_trader_list([str(x) for x in (evt.get("completed_traders") or [])])
    remaining_traders = _normalized_trader_list([str(x) for x in (evt.get("remaining_traders") or [])])
    total_units = max(len(_normalized_trader_list(total_traders)), 1)
    completed_units = max(0, min(len(completed_traders), total_units))
    active_traders = _active_traders_for_parallel_event(
        event_name=str(evt.get("event") or ""),
        wave_traders=wave_traders,
        completed_traders=completed_traders,
    )
    return {
        "completed_units": int(completed_units),
        "active_traders": list(active_traders),
        "last_event": str(evt.get("event") or ""),
        "last_event_detail": {
            "wave_index": evt.get("wave_index"),
            "wave_traders": list(wave_traders),
            "completed_traders": list(completed_traders),
            "remaining_traders": list(remaining_traders),
            "trader": str(evt.get("trader") or ""),
            "returncode": evt.get("returncode"),
            "wall_seconds": evt.get("wall_seconds"),
        },
        "effective_max_parallel_traders": int(evt.get("effective_max_parallel_traders") or 1),
    }


def _active_traders_for_parallel_event(
    *,
    event_name: str,
    wave_traders: list[str],
    completed_traders: list[str],
) -> list[str]:
    normalized_event = str(event_name or "").strip().lower()
    if normalized_event == "wave_completed":
        return []
    if normalized_event == "trader_completed":
        completed = set(completed_traders)
        return [trader for trader in wave_traders if trader not in completed]
    return list(wave_traders)


def _normalize_optimization_lane(raw: object) -> str:
    lane = str(raw or "").strip().lower()
    if lane in _OPTIMIZATION_LANES:
        return lane
    return "baseline"


def _selected_reward_candidate_traders_requiring_regression(
    *,
    sched: dict[str, Any],
    traders: list[str],
) -> list[str]:
    out: list[str] = []
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        lane = _normalize_optimization_lane(cfg.get("optimization_lane"))
        if str(lane) != "reward_candidate":
            continue
        pack_id = str(cfg.get("optimization_pack_id") or "").strip()
        if pack_id in _FORMALIZED_REWARD_CANDIDATE_PACK_IDS:
            continue
        out.append(str(tt))
    return sorted(out)


def _selected_shadow_reset_enabled_traders(*, sched: dict[str, Any], traders: list[str]) -> list[str]:
    out: list[str] = []
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        if bool(cfg.get("shadow_reset_enabled", False)):
            out.append(str(tt))
    return out


def _selected_observation_schema_overrides(*, sched: dict[str, Any], traders: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for tt in _normalized_trader_list(traders):
        cfg = sched.get(tt, {})
        cfg = cfg if isinstance(cfg, dict) else {}
        raw = str(cfg.get("observation_schema_version") or "").strip()
        if raw:
            out[str(tt)] = raw
    return out


def _schedule_allows_shadow_reset_diagnostic(*, sched: dict[str, Any]) -> bool:
    meta = _extract_schedule_meta(sched)
    return bool(meta.get("diagnostic_only")) and bool(meta.get("shadow_reset_diagnostic_allowed")) and str(
        meta.get("diagnostic_kind") or ""
    ) == "shadow_reset_diagnostic"


def _schedule_allows_nonformal_observation_diagnostic(*, sched: dict[str, Any]) -> bool:
    """Permit candidate schemas only in an explicitly isolated research schedule."""
    meta = _extract_schedule_meta(sched)
    return bool(meta.get("diagnostic_only")) and bool(meta.get("research_only"))


def _validate_selected_schedule_entries_for_mode(
    *,
    sched: dict[str, Any],
    traders: list[str],
    mode: str,
    dry_run: bool,
    inner_child_run: bool = False,
) -> None:
    shadow_reset_enabled_traders = _selected_shadow_reset_enabled_traders(sched=sched, traders=traders)
    schema_overrides = _selected_observation_schema_overrides(sched=sched, traders=traders)
    reward_candidate_traders = _selected_reward_candidate_traders_requiring_regression(
        sched=sched,
        traders=traders,
    )
    mismatched_schema_traders = sorted(
        (str(tt), str(schema), get_formal_rl_observation_schema_version(str(tt)))
        for tt, schema in schema_overrides.items()
        if str(schema) != get_formal_rl_observation_schema_version(str(tt))
    )
    if mismatched_schema_traders and not _schedule_allows_nonformal_observation_diagnostic(sched=sched):
        details = ",".join(f"{tt}={schema}:expected={expected}" for tt, schema, expected in mismatched_schema_traders)
        raise ValueError(
            "formal_observation_schema_mismatch:"
            f" traders={details}; formal_compat_default={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}; "
            "fix=config/training_schedule.json 中对应 trader 的 observation_schema_version 改成正式默认值；"
            f"若要做显式候选/诊断，请改用临时 schedule 并加 --allow-diagnostic-schedule。"
        )
    if shadow_reset_enabled_traders and not _schedule_allows_shadow_reset_diagnostic(sched=sched):
        joined = ",".join(shadow_reset_enabled_traders)
        raise ValueError(
            "shadow_reset_requires_explicit_diagnostic_tool:"
            f" traders={joined}; regular formal/high_budget lanes must not auto-enter shadow reset; "
            "use tools/run_rl_shadow_reset_diagnostic.py to run observation-only reset diagnostics"
        )
    if (
        reward_candidate_traders
        and str(mode) not in {"smoke", "regression"}
        and not bool(dry_run)
        and not bool(inner_child_run)
    ):
        joined = ",".join(reward_candidate_traders)
        raise ValueError(
            "reward_candidate_requires_regression_mode:"
            f" traders={joined}; use --mode smoke for the required research-only precheck "
            "or --mode regression for smoke+formal evidence; direct formal is forbidden"
        )


def _regression_baseline_file_name(traders: list[str]) -> str:
    normalized = _normalized_trader_list(traders)
    suffix = "__".join(normalized) if normalized else "all"
    return f"baseline__{suffix}.json"


def _baseline_trader_types_match(payload: dict[str, Any] | None, traders: list[str]) -> bool:
    if not isinstance(payload, dict):
        return False
    baseline_traders = _as_list(payload.get("trader_types"))
    return set(str(x).strip() for x in baseline_traders if str(x).strip()) == set(_normalized_trader_list(traders))


def _resolve_regression_baseline_path(*, requested_path: str, reg_dir: Path, traders: list[str]) -> Path:
    raw = str(requested_path or "").strip()
    if raw:
        return Path(raw)
    legacy = reg_dir / "baseline.json"
    if legacy.exists():
        try:
            if _baseline_trader_types_match(_read_json(legacy), traders):
                return legacy
        except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
            pass
    return reg_dir / _regression_baseline_file_name(traders)


def _parse_reuse_selection_mapping(raw: str, traders: list[str]) -> dict[str, str]:
    s = str(raw or "").strip()
    if not s:
        return {}
    items = [x.strip() for x in s.split(",") if x.strip()]
    if not items:
        return {}
    out: dict[str, str] = {}
    if all("=" in item for item in items):
        for item in items:
            left, right = item.split("=", 1)
            tt = str(left).strip()
            run_id = str(right).strip()
            if tt and run_id:
                out[tt] = run_id
        return out
    if len(traders) != 1:
        raise ValueError("reuse_selection_from_run_id_requires_single_trader_or_mapping")
    return {str(traders[0]): items[0]}


def _parse_run_id_mapping(raw: str, traders: list[str], *, arg_name: str) -> dict[str, str]:
    s = str(raw or "").strip()
    if not s:
        return {}
    items = [x.strip() for x in s.split(",") if x.strip()]
    if not items:
        return {}
    out: dict[str, str] = {}
    if all("=" in item for item in items):
        for item in items:
            left, right = item.split("=", 1)
            tt = str(left).strip()
            run_id = str(right).strip()
            if tt and run_id:
                out[tt] = run_id
        return out
    if len(traders) != 1:
        raise ValueError(f"{arg_name}_requires_single_trader_or_mapping")
    return {str(traders[0]): items[0]}


def _build_selection_reuse_summary_line(*, run_id: str) -> str:
    rid = str(run_id or "").strip()
    if not rid:
        return "选股池=独立采样"
    return f"选股池=复用 run_id={rid}"


def _latest_snapshot_trade_date_ymd_from_receipts(*, receipts_dir: Path) -> str | None:
    """Best-effort: infer latest_trade_date from snapshot refresh receipts (facts-only)."""
    try:
        if not receipts_dir.exists():
            return None
        cands = sorted(receipts_dir.glob("*__trad_data_unified_snapshot_refresh__*__finish__*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in cands[:10]:
            obj = json.loads(p.read_text(encoding="utf-8"))
            payload = obj.get("payload") if isinstance(obj, dict) else None
            if not isinstance(payload, dict):
                continue
            receipt_source_values = (
                payload.get("refresh_reason"),
                payload.get("source"),
                payload.get("dest"),
            )
            if any(
                marker in str(value or "").strip().lower()
                for value in receipt_source_values
                for marker in ("unit_test", "pytest")
            ):
                continue
            ymd = payload.get("latest_stock_daily_ymd")
            if isinstance(ymd, int):
                return f"{ymd:08d}"
            if isinstance(ymd, str) and ymd.isdigit() and len(ymd) == 8:
                return ymd
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return None
    return None


def _ymd_to_iso(ymd: str) -> str | None:
    s = str(ymd or "").strip()
    if not (len(s) == 8 and s.isdigit()):
        return None
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"


def _select_stock_selection_quality_weekly_row(
    *,
    rows: list[dict[str, Any]],
    lane_order: list[str],
    trader: str,
    weeks: int,
    horizon: str,
) -> dict[str, Any]:
    candidates = [
        row
        for row in rows
        if str(row.get("trader_type") or "").strip() == str(trader)
        and str(row.get("horizon") or "").strip() == str(horizon)
        and int(row.get("weeks_requested") or 0) == int(weeks)
    ]
    if not candidates:
        return {}

    def _is_valid(node: dict[str, Any]) -> bool:
        weeks_used = int(node.get("weeks_used") or 0)
        total_sample_days = int(node.get("total_sample_days") or 0)
        avg_coverage = _safe_float(node.get("avg_coverage"))
        return weeks_used > 0 and (total_sample_days > 0 or (avg_coverage is not None and avg_coverage > 0))

    for lane in lane_order:
        for node in candidates:
            if str(node.get("lane") or "").strip() == lane and _is_valid(node):
                return dict(node)
    for lane in lane_order:
        for node in candidates:
            if str(node.get("lane") or "").strip() == lane:
                return dict(node)
    return dict(candidates[0])


def _build_stock_selection_quality_quickcheck_trader_row(
    *,
    trader: str,
    rows: list[dict[str, Any]],
    lane_order: list[str],
    windows_requested: tuple[int, ...],
    horizons: tuple[str, ...],
    requested_as_of_date: date | None,
) -> tuple[dict[str, Any], str]:
    windows_out: dict[str, Any] = {}
    valid_20_windows: list[int] = []
    negative_20_windows: list[int] = []
    insufficient_20_windows: list[int] = []
    valid_60_windows: list[int] = []
    negative_60_windows: list[int] = []
    chosen_lanes: list[str] = []
    latest_20d_week_end: date | None = None
    for weeks in windows_requested:
        week_key = f"{int(weeks)}w"
        horizon_map: dict[str, Any] = {}
        for horizon in horizons:
            row = _select_stock_selection_quality_weekly_row(
                rows=rows,
                lane_order=lane_order,
                trader=str(trader),
                weeks=int(weeks),
                horizon=str(horizon),
            )
            avg_return = _safe_float(row.get("avg_topk_avg_return"))
            weeks_used = int(row.get("weeks_used") or 0)
            total_sample_days = int(row.get("total_sample_days") or 0)
            avg_coverage = _safe_float(row.get("avg_coverage"))
            valid = bool(row) and weeks_used > 0 and (
                total_sample_days > 0 or (avg_coverage is not None and avg_coverage > 0)
            )
            min_weeks_required = min(4, max(1, int(weeks)))
            sufficient = bool(valid) and weeks_used >= min_weeks_required
            lane = str(row.get("lane") or "").strip()
            if lane and lane not in chosen_lanes:
                chosen_lanes.append(lane)
            horizon_map[str(horizon)] = {
                "lane": lane,
                "weeks_used": weeks_used,
                "min_weeks_required": min_weeks_required,
                "sufficient": bool(sufficient),
                "latest_week_end": str(row.get("latest_week_end") or ""),
                "avg_topk_avg_return": avg_return,
                "worst_topk_max_loss": _safe_float(row.get("worst_topk_max_loss")),
                "avg_rank_ic_mean": _safe_float(row.get("avg_rank_ic_mean")),
                "avg_decile_spread": _safe_float(row.get("avg_decile_spread")),
                "avg_coverage": avg_coverage,
                "valid": bool(valid),
            }
            if not valid or avg_return is None:
                continue
            if str(horizon) == "20d":
                valid_20_windows.append(int(weeks))
                if avg_return < 0:
                    negative_20_windows.append(int(weeks))
                if not sufficient:
                    insufficient_20_windows.append(int(weeks))
                try:
                    week_end = date.fromisoformat(str(row.get("latest_week_end") or ""))
                except ValueError:
                    week_end = None
                if week_end is not None and (latest_20d_week_end is None or week_end > latest_20d_week_end):
                    latest_20d_week_end = week_end
            if str(horizon) == "60d":
                valid_60_windows.append(int(weeks))
                if avg_return < 0:
                    negative_60_windows.append(int(weeks))
        windows_out[week_key] = horizon_map

    if not valid_20_windows:
        trader_status = "insufficient"
        summary_line = "缺少可用的 20d 周度选股质量窗口，当前只做留痕。"
    elif len(valid_20_windows) >= min(2, len(windows_requested)) and len(negative_20_windows) == len(valid_20_windows) and (
        not valid_60_windows or len(negative_60_windows) == len(valid_60_windows)
    ):
        trader_status = "severe"
        summary_line = f"20d 在 {','.join(str(x) for x in negative_20_windows)} 周窗口持续为负，建议先修 selector。"
    elif insufficient_20_windows:
        trader_status = "insufficient"
        summary_line = (
            f"20d 仅覆盖 {','.join(str(x) for x in insufficient_20_windows)} 周窗口的部分周样本，"
            "不得据此得出 selector 正常或继续高预算训练的结论。"
        )
    elif negative_20_windows or negative_60_windows:
        trader_status = "warning"
        summary_line = (
            f"20d负窗口={negative_20_windows or '无'}；60d负窗口={negative_60_windows or '无'}，继续训练前先人工复核。"
        )
    else:
        trader_status = "pass"
        summary_line = "最近 4/12 周未见持续性负向 topk 收益，当前不提示 selector 止损。"

    return {
        "status": trader_status,
        "chosen_lanes": chosen_lanes,
        "negative_20d_windows": negative_20_windows,
        "negative_60d_windows": negative_60_windows,
        "insufficient_20d_windows": insufficient_20_windows,
        "latest_20d_week_end": latest_20d_week_end.isoformat() if latest_20d_week_end else "",
        "latest_20d_week_end_gap_calendar_days": (
            int((requested_as_of_date - latest_20d_week_end).days)
            if requested_as_of_date is not None and latest_20d_week_end is not None
            else None
        ),
        "windows": windows_out,
        "summary_line": summary_line,
    }, trader_status


def _build_stock_selection_quality_quickcheck(
    *,
    trader_types: list[str],
    as_of_date: str | None = None,
    weekly_rollup_path: Path | None = None,
    windows_requested: tuple[int, ...] = (4, 12),
    horizons: tuple[str, ...] = ("20d", "60d"),
) -> dict[str, Any]:
    normalized_traders = [str(x).strip() for x in (trader_types or []) if str(x).strip()]
    if weekly_rollup_path is None:
        weekly_rollup_path = Path(_STOCK_SELECTION_QUALITY_WEEKLY_ROLLUP_LAST_PATH)
    if not weekly_rollup_path.exists():
        return {
            "status": "missing",
            "source_path": str(weekly_rollup_path.as_posix()),
            "summary_line": "未找到 selector 周度质量总表，当前只跳过快检，不阻断训练。",
            "stop_training_recommended": False,
            "recommended_action": "continue_without_selector_quickcheck",
            "by_trader": {},
            "severe_traders": [],
            "warning_traders": [],
        }
    try:
        payload = _read_json(weekly_rollup_path)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS as exc:
        return {
            "status": "error",
            "source_path": str(weekly_rollup_path.as_posix()),
            "summary_line": f"selector 周度质量总表读取失败：{exc}",
            "stop_training_recommended": False,
            "recommended_action": "continue_without_selector_quickcheck",
            "by_trader": {},
            "severe_traders": [],
            "warning_traders": [],
        }

    lane_order = [str(x).strip() for x in (payload.get("lane_order") or []) if str(x).strip()]
    if not lane_order:
        lane_order = ["real_weekly", "replay_weekly"]
    rows = [dict(item) for item in (payload.get("window_summaries") or []) if isinstance(item, dict)]
    try:
        cutoff_day = date.fromisoformat(str(as_of_date or "")) if as_of_date else None
    except ValueError:
        cutoff_day = None
    future_rows: list[dict[str, Any]] = []
    if cutoff_day is not None:
        eligible_rows: list[dict[str, Any]] = []
        for row in rows:
            try:
                latest_week_end = date.fromisoformat(str(row.get("latest_week_end") or ""))
            except ValueError:
                latest_week_end = None
            if latest_week_end is not None and latest_week_end > cutoff_day:
                future_rows.append(row)
                continue
            eligible_rows.append(row)
        rows = eligible_rows

    by_trader: dict[str, Any] = {}
    severe_traders: list[str] = []
    warning_traders: list[str] = []
    insufficient_traders: list[str] = []
    for trader in normalized_traders:
        row, trader_status = _build_stock_selection_quality_quickcheck_trader_row(
            trader=str(trader),
            rows=rows,
            lane_order=lane_order,
            windows_requested=windows_requested,
            horizons=horizons,
            requested_as_of_date=cutoff_day,
        )
        if trader_status == "severe":
            severe_traders.append(str(trader))
        elif trader_status == "warning":
            warning_traders.append(str(trader))
        elif trader_status == "insufficient":
            insufficient_traders.append(str(trader))
        by_trader[str(trader)] = row

    stop_training_recommended = len(severe_traders) >= 2
    if stop_training_recommended:
        summary_line = (
            f"selector 快检提示 {len(severe_traders)} 个 trader 最近 4/12 周持续偏弱，建议先暂停高预算并修选股。"
        )
        status = "pause_recommended"
        recommended_action = "pause_high_budget_and_repair_selector"
    elif severe_traders or warning_traders:
        summary_line = (
            f"selector 快检发现 severe={severe_traders or []} warning={warning_traders or []}，建议先人工复核再加大训练预算。"
        )
        status = "warning"
        recommended_action = "manual_review_before_extra_budget"
    elif insufficient_traders:
        summary_line = (
            f"selector 快检缺少 {insufficient_traders} 的充分近期周度样本，"
            "当前不据此判断 selector 正常；补齐成熟后验或做针对性诊断后再追加高预算训练。"
        )
        status = "insufficient"
        recommended_action = "collect_selector_evidence_before_high_budget"
    else:
        summary_line = "selector 快检未见持续性偏弱证据，当前不建议因股票池质量暂停训练。"
        status = "pass"
        recommended_action = "continue"
    return {
        "status": status,
        "source_path": str(weekly_rollup_path.as_posix()),
        "generated_at": str(payload.get("generated_at") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "requested_as_of_date": str(as_of_date or ""),
        "future_window_rows_excluded": int(len(future_rows)),
        "weekly_windows": [int(x) for x in windows_requested],
        "horizons": [str(x) for x in horizons],
        "preferred_lane_order": lane_order,
        "stop_training_recommended": bool(stop_training_recommended),
        "recommended_action": recommended_action,
        "severe_traders": severe_traders,
        "warning_traders": warning_traders,
        "insufficient_traders": insufficient_traders,
        "by_trader": by_trader,
        "summary_line": summary_line,
    }


def _trigger_training_post_eval_cloud_review_for_batch(
    *,
    as_of_date: str,
    batch_results: dict[str, Any],
    trigger_source: str,
) -> dict[str, Any]:
    from zservices.review.cloud_review_auto_service import run_cloud_review_auto_if_source_fresh

    results_by_trader = _as_dict(batch_results.get("results_by_trader_type"))
    completed_traders = sorted(
        str(tt)
        for tt, node in results_by_trader.items()
        if isinstance(node, dict) and str(node.get("status") or "") == "done"
    )
    source_signature = "|".join(
        [
            str(as_of_date or ""),
            str(batch_results.get("batch_id") or ""),
            ",".join(completed_traders),
        ]
    )
    review = run_cloud_review_auto_if_source_fresh(
        as_of_date=str(as_of_date or "").strip() or None,
        review_scene="training_post_eval",
        producer_task_type="training_post_eval",
        source_signature=source_signature,
        source_meta={
            "batch_id": str(batch_results.get("batch_id") or ""),
            "result_path": str(batch_results.get("result_path") or ""),
            "completed_traders": list(completed_traders),
            "trigger_source": str(trigger_source),
        },
    )
    return {
        "generated": str(review.get("status") or "") in _CLOUD_REVIEW_ACCEPTED_STATUSES,
        "status": str(review.get("status") or ""),
        "review_scene": str(review.get("review_scene") or ""),
        "completed_traders": list(completed_traders),
    }


def _cosine_sim_3(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    """Cosine similarity for action_rates vectors (hold/buy/sell)."""
    va = _safe_float_list([a.get("hold"), a.get("buy"), a.get("sell")])
    vb = _safe_float_list([b.get("hold"), b.get("buy"), b.get("sell")])
    da = math.sqrt(sum(x * x for x in va))
    db = math.sqrt(sum(x * x for x in vb))
    if da <= 0.0 or db <= 0.0:
        return None
    return float(sum(x * y for x, y in zip(va, vb, strict=True))) / float(da * db)


def _jaccard(sa: set[str], sb: set[str]) -> float | None:
    if not sa and not sb:
        return None
    inter = len(sa & sb)
    uni = len(sa | sb)
    return float(inter) / float(uni) if uni > 0 else None


def _topn_jaccard(symbols_a: list[str], symbols_b: list[str], topn: int) -> float | None:
    limit = max(int(topn), 0)
    sa = {str(s).strip() for s in list(symbols_a or [])[:limit] if str(s).strip()}
    sb = {str(s).strip() for s in list(symbols_b or [])[:limit] if str(s).strip()}
    return _jaccard(sa, sb)


def _abs_diff(a: object, b: object) -> float | None:
    fa = _safe_float(a)
    fb = _safe_float(b)
    if fa is None or fb is None:
        return None
    return abs(float(fa) - float(fb))


def _host_path_from_container_path(p: str) -> Path:
    s = str(p or "").strip()
    if s.startswith("/app/"):
        s = s[len("/app/") :]
    return Path(s)


def _load_selection_artifact_fine_symbols(manifest_path: str) -> list[str]:
    mp = _host_path_from_container_path(manifest_path)
    if not mp.exists():
        return []
    try:
        manifest = _read_json(mp)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return []
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    meta = meta if isinstance(meta, dict) else {}
    art_path_raw = str(meta.get("selection_artifact_path") or "").strip()
    if not art_path_raw:
        return []
    art_path = _host_path_from_container_path(art_path_raw)
    if not art_path.exists():
        return []
    try:
        art = _read_json(art_path)
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return []
    fine_symbols = _as_list(art.get("fine_symbols"))
    return [str(s).strip() for s in fine_symbols if str(s).strip()]


def _extract_style_divergence_metrics_from_result(res: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "profitability_mean": None,
        "risk_adjusted_return_mean": None,
        "max_drawdown_mean": None,
        "win_rate_mean": None,
        "trade_win_rate_mean": None,
        "turnover_cost_ratio": None,
        "avg_target_position_ratio": None,
        "avg_target_position_delta_abs": None,
        "boundary_hit_rate": None,
        "upper_boundary_hit_rate": None,
        "lower_boundary_hit_rate": None,
        "action_rates": {},
        "symbols_traded": [],
        "fine_symbols": [],
        "manifest_path": str(res.get("manifest_path") or ""),
        "behavior_profile": {},
        "behavior_profile_summary_line": "",
        "risk_response": {
            "stop_loss_seen_count_total": None,
            "stop_loss_de_risk_rate": None,
            "stop_loss_adding_risk_rate": None,
            "take_profit_seen_count_total": None,
            "take_profit_de_risk_rate": None,
            "take_profit_adding_risk_rate": None,
        },
    }
    m = _as_dict(res.get("metrics"))
    evalm = _as_dict(m.get("eval"))
    out["profitability_mean"] = _safe_float(evalm.get("profitability_mean"))
    out["risk_adjusted_return_mean"] = _safe_float(evalm.get("risk_adjusted_return_mean"))
    out["max_drawdown_mean"] = _safe_float(evalm.get("max_drawdown_mean"))
    out["win_rate_mean"] = _safe_float(evalm.get("win_rate_mean"))
    out["trade_win_rate_mean"] = _safe_float(evalm.get("trade_win_rate_mean"))
    out["turnover_cost_ratio"] = _safe_float(evalm.get("turnover_cost_ratio"))
    ad = _as_dict(evalm.get("action_diagnostics"))
    ar = _as_dict(ad.get("action_rates"))
    out["action_rates"] = dict(ar)
    symd = _as_dict(ad.get("symbol_diagnostics"))
    syms_traded = _as_list(symd.get("symbols_traded"))
    out["symbols_traded"] = sorted({str(s).strip() for s in syms_traded if str(s).strip()})
    action_space_summary = _as_dict(ad.get("action_space_summary"))
    continuous_usage = _as_dict(action_space_summary.get("continuous_action_usage"))
    out["avg_target_position_ratio"] = _safe_float(
        continuous_usage.get("avg_target_position_ratio")
        if continuous_usage
        else evalm.get("avg_target_position_ratio")
    )
    out["avg_target_position_delta_abs"] = _safe_float(action_space_summary.get("avg_target_position_delta_abs"))
    out["boundary_hit_rate"] = _safe_float(action_space_summary.get("boundary_hit_rate"))
    out["upper_boundary_hit_rate"] = _safe_float(action_space_summary.get("upper_boundary_hit_rate"))
    out["lower_boundary_hit_rate"] = _safe_float(action_space_summary.get("lower_boundary_hit_rate"))
    risk_response = _as_dict(evalm.get("risk_response_diagnostics"))
    by_signal = _as_dict(risk_response.get("by_signal"))
    stop_loss = _as_dict(by_signal.get("stop_loss"))
    take_profit = _as_dict(by_signal.get("take_profit"))
    out["risk_response"] = {
        "stop_loss_seen_count_total": stop_loss.get("seen_count_total"),
        "stop_loss_de_risk_rate": _safe_float(stop_loss.get("de_risk_rate")),
        "stop_loss_adding_risk_rate": _safe_float(stop_loss.get("adding_risk_rate")),
        "take_profit_seen_count_total": take_profit.get("seen_count_total"),
        "take_profit_de_risk_rate": _safe_float(take_profit.get("de_risk_rate")),
        "take_profit_adding_risk_rate": _safe_float(take_profit.get("adding_risk_rate")),
    }
    out["fine_symbols"] = _load_selection_artifact_fine_symbols(str(out["manifest_path"]))
    out["behavior_profile"] = _build_behavior_profile_from_style_metrics(out)
    out["behavior_profile_summary_line"] = _build_behavior_profile_summary_line(out["behavior_profile"])
    return out


def _build_behavior_profile_from_style_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    action_rates = _as_dict(metrics.get("action_rates"))
    hold_rate = _safe_float(action_rates.get("hold")) or 0.0
    buy_rate = _safe_float(action_rates.get("buy")) or 0.0
    sell_rate = _safe_float(action_rates.get("sell")) or 0.0
    avg_pos = _safe_float(metrics.get("avg_target_position_ratio")) or 0.0
    avg_delta = _safe_float(metrics.get("avg_target_position_delta_abs")) or 0.0
    upper_hit = _safe_float(metrics.get("upper_boundary_hit_rate")) or 0.0
    stop_loss_derisk = _risk_response_rate(metrics, "stop_loss_de_risk_rate")
    take_profit_derisk = _risk_response_rate(metrics, "take_profit_de_risk_rate")
    take_profit_add = _risk_response_rate(metrics, "take_profit_adding_risk_rate")

    if buy_rate >= 0.42 and avg_delta >= 0.09:
        entry_mode = "主动进攻"
    elif hold_rate >= 0.48 and buy_rate <= 0.28:
        entry_mode = "耐心等待"
    else:
        entry_mode = "均衡出手"

    if hold_rate >= 0.45:
        holding_mode = "耐心持有"
    elif hold_rate <= 0.32 and sell_rate >= 0.18:
        holding_mode = "主动轮动"
    else:
        holding_mode = "均衡持有"

    if upper_hit >= 0.35 or avg_pos >= 0.17:
        sizing_mode = "高仓位冲击"
    elif avg_pos <= 0.12:
        sizing_mode = "轻仓试探"
    else:
        sizing_mode = "中性仓位"

    if stop_loss_derisk >= 0.60:
        stop_loss_mode = "止损快降风险"
    elif stop_loss_derisk <= 0.30:
        stop_loss_mode = "止损降风险偏慢"
    else:
        stop_loss_mode = "止损降风险中性"

    if take_profit_add >= 0.15:
        take_profit_mode = "顺风敢加风险"
    elif take_profit_derisk >= 0.50:
        take_profit_mode = "顺风先锁利润"
    else:
        take_profit_mode = "顺风持平推进"

    return {
        "entry_mode": entry_mode,
        "holding_mode": holding_mode,
        "sizing_mode": sizing_mode,
        "stop_loss_mode": stop_loss_mode,
        "take_profit_mode": take_profit_mode,
    }


def _build_behavior_profile_summary_line(profile: dict[str, Any]) -> str:
    if not isinstance(profile, dict) or not profile:
        return ""
    parts = [
        str(profile.get("entry_mode") or "").strip(),
        str(profile.get("holding_mode") or "").strip(),
        str(profile.get("sizing_mode") or "").strip(),
        str(profile.get("stop_loss_mode") or "").strip(),
        str(profile.get("take_profit_mode") or "").strip(),
    ]
    parts = [p for p in parts if p]
    return "｜".join(parts)


def _build_style_divergence_pair_row(
    *,
    trader_a: str,
    trader_b: str,
    by_trader: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    metrics_a = by_trader.get(str(trader_a)) or {}
    metrics_b = by_trader.get(str(trader_b)) or {}
    ar_a = metrics_a.get("action_rates") or {}
    ar_b = metrics_b.get("action_rates") or {}
    sa = set(metrics_a.get("symbols_traded") or [])
    sb = set(metrics_b.get("symbols_traded") or [])
    fa = set(metrics_a.get("fine_symbols") or [])
    fb = set(metrics_b.get("fine_symbols") or [])
    risk_a = metrics_a.get("risk_response") or {}
    risk_b = metrics_b.get("risk_response") or {}
    return {
        "trader_a": str(trader_a),
        "trader_b": str(trader_b),
        "a": str(trader_a),
        "b": str(trader_b),
        "action_rates_cosine": _cosine_sim_3(ar_a, ar_b),
        "symbols_traded_jaccard": _jaccard(sa, sb),
        "fine_symbols_jaccard": _jaccard(fa, fb),
        "fine_top20_jaccard": _topn_jaccard(metrics_a.get("fine_symbols") or [], metrics_b.get("fine_symbols") or [], 20),
        "fine_top50_jaccard": _topn_jaccard(metrics_a.get("fine_symbols") or [], metrics_b.get("fine_symbols") or [], 50),
        "fine_top100_jaccard": _topn_jaccard(metrics_a.get("fine_symbols") or [], metrics_b.get("fine_symbols") or [], 100),
        "profitability_diff": _abs_diff(metrics_a.get("profitability_mean"), metrics_b.get("profitability_mean")),
        "max_drawdown_diff": _abs_diff(metrics_a.get("max_drawdown_mean"), metrics_b.get("max_drawdown_mean")),
        "turnover_cost_ratio_diff": _abs_diff(metrics_a.get("turnover_cost_ratio"), metrics_b.get("turnover_cost_ratio")),
        "trade_win_rate_diff": _abs_diff(metrics_a.get("trade_win_rate_mean"), metrics_b.get("trade_win_rate_mean")),
        "avg_target_position_ratio_diff": _abs_diff(
            metrics_a.get("avg_target_position_ratio"),
            metrics_b.get("avg_target_position_ratio"),
        ),
        "stop_loss_de_risk_rate_diff": _abs_diff(
            risk_a.get("stop_loss_de_risk_rate"),
            risk_b.get("stop_loss_de_risk_rate"),
        ),
        "stop_loss_adding_risk_rate_diff": _abs_diff(
            risk_a.get("stop_loss_adding_risk_rate"),
            risk_b.get("stop_loss_adding_risk_rate"),
        ),
        "take_profit_de_risk_rate_diff": _abs_diff(
            risk_a.get("take_profit_de_risk_rate"),
            risk_b.get("take_profit_de_risk_rate"),
        ),
        "take_profit_adding_risk_rate_diff": _abs_diff(
            risk_a.get("take_profit_adding_risk_rate"),
            risk_b.get("take_profit_adding_risk_rate"),
        ),
    }


def _build_style_divergence_summary_block(
    *,
    pairs: list[dict[str, Any]],
    key: str,
) -> dict[str, Any] | None:
    vals = [
        float(numeric)
        for p in pairs
        if isinstance(p, dict)
        for numeric in [_safe_float(p.get(key))]
        if numeric is not None
    ]
    if not vals:
        return None
    return {
        "n_pairs": int(len(vals)),
        "avg": float(sum(vals) / float(len(vals))),
        "min": float(min(vals)),
        "max": float(max(vals)),
    }


def _build_style_divergence_report_base(
    *,
    batch_id: str,
    mode: str,
    as_of_date: str,
    traders: list[str],
    by_trader: dict[str, Any],
    pairwise: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "report_kind": "rl_trader_style_divergence",
        "facts_only": True,
        "computed_at_utc": None,
        "batch_id": str(batch_id),
        "mode": str(mode),
        "as_of_date": str(as_of_date),
        "traders": list(traders),
        "by_trader": dict(by_trader),
        "pairwise": list(pairwise),
        "summary": {},
        "limits": {
            "note": "facts-only：风格分化报告只复用现有训练结果，不额外发明买卖规则。",
        },
    }


def _build_style_divergence_report(
    *,
    batch_id: str,
    mode: str,
    as_of_date: str,
    results_by_trader_type: dict[str, Any],
    compare_score_weight_audit: dict[str, Any] | None = None,
    training_schedule_profile_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    by_tt: dict[str, dict[str, Any]] = {}
    compare_by_trader = _as_dict(_as_dict(compare_score_weight_audit).get("by_trader"))
    schedule_profile_by_trader = _as_dict(_as_dict(training_schedule_profile_audit).get("by_trader"))
    for tt, node in (results_by_trader_type or {}).items():
        if not isinstance(node, dict) or node.get("status") != "done":
            continue
        result = _as_dict(node.get("result"))
        role_fields = _role_contract_fields_for_trader(str(tt))
        metrics = _extract_style_divergence_metrics_from_result(result if isinstance(result, dict) else {})
        metrics.update(role_fields)
        compare_meta = _as_dict(compare_by_trader.get(str(tt)))
        if compare_meta:
            metrics["compare_score_weights"] = dict(_as_dict(compare_meta.get("weights")))
            metrics["compare_score_weight_signature"] = str(compare_meta.get("signature") or "")
        schedule_meta = _as_dict(schedule_profile_by_trader.get(str(tt)))
        if schedule_meta:
            metrics["training_schedule_profile"] = dict(_as_dict(schedule_meta.get("profile")))
            metrics["training_schedule_profile_signature"] = str(schedule_meta.get("signature") or "")
        by_tt[str(tt)] = metrics

    pairs: list[dict[str, Any]] = []
    tts = sorted(by_tt.keys())
    for i, a in enumerate(tts):
        for b in tts[i + 1 :]:
            pairs.append(
                _build_style_divergence_pair_row(
                    trader_a=str(a),
                    trader_b=str(b),
                    by_trader=by_tt,
                )
            )

    report = _build_style_divergence_report_base(
        batch_id=batch_id,
        mode=mode,
        as_of_date=as_of_date,
        traders=tts,
        by_trader=by_tt,
        pairwise=pairs,
    )
    try:
        for key in _STYLE_DIVERGENCE_SUMMARY_KEYS:
            block = _build_style_divergence_summary_block(pairs=pairs, key=key)
            if block is not None:
                report["summary"][str(key)] = block
        avg_cos = None
        avg_symbol_jaccard = None
        if "action_rates_cosine" in report["summary"]:
            report["avg_cosine_similarity"] = _summary_block_value(report["summary"], "action_rates_cosine", "avg")
            report["min_cosine_similarity"] = _summary_block_value(report["summary"], "action_rates_cosine", "min")
            report["max_cosine_similarity"] = _summary_block_value(report["summary"], "action_rates_cosine", "max")
            avg_cos = _safe_float(_summary_block_value(report["summary"], "action_rates_cosine", "avg"))
        if "symbols_traded_jaccard" in report["summary"]:
            avg_symbol_jaccard = _safe_float(_summary_block_value(report["summary"], "symbols_traded_jaccard", "avg"))

        critical_reasons: list[str] = []
        warning_reasons: list[str] = []
        if isinstance(avg_cos, (int, float)) and float(avg_cos) >= 0.97:
            critical_reasons.append(f"avg_action_rates_cosine_high:{float(avg_cos):.4f}")
        elif isinstance(avg_cos, (int, float)) and float(avg_cos) >= 0.94:
            warning_reasons.append(f"avg_action_rates_cosine_elevated:{float(avg_cos):.4f}")

        if isinstance(avg_symbol_jaccard, (int, float)) and float(avg_symbol_jaccard) >= 0.95:
            critical_reasons.append(f"avg_symbols_traded_overlap_high:{float(avg_symbol_jaccard):.4f}")
        elif isinstance(avg_symbol_jaccard, (int, float)) and float(avg_symbol_jaccard) >= 0.85:
            warning_reasons.append(f"avg_symbols_traded_overlap_elevated:{float(avg_symbol_jaccard):.4f}")

        for pair in pairs:
            if not isinstance(pair, dict):
                continue
            pair_name = f"{pair.get('a')}-{pair.get('b')}"
            pair_cos = _safe_float(pair.get("action_rates_cosine"))
            pair_symbol_overlap = _safe_float(pair.get("symbols_traded_jaccard"))
            if (
                isinstance(pair_cos, (int, float))
                and isinstance(pair_symbol_overlap, (int, float))
                and float(pair_cos) >= 0.995
                and float(pair_symbol_overlap) >= 0.95
            ):
                critical_reasons.append(
                    f"pairwise_behavior_overlap_critical:{pair_name}:{float(pair_cos):.4f}/{float(pair_symbol_overlap):.4f}"
                )
            elif (
                isinstance(pair_cos, (int, float))
                and isinstance(pair_symbol_overlap, (int, float))
                and float(pair_cos) >= 0.98
                and float(pair_symbol_overlap) >= 0.85
            ):
                warning_reasons.append(
                    f"pairwise_behavior_overlap_warning:{pair_name}:{float(pair_cos):.4f}/{float(pair_symbol_overlap):.4f}"
                )

        alert_level = "ok"
        alert_reasons: list[str] = []
        if len(tts) < 2 or not pairs:
            alert_level = "insufficient"
            alert_reasons = [f"insufficient_trader_sample:{len(tts)}"]
        elif critical_reasons:
            alert_level = "critical"
            alert_reasons = critical_reasons
        elif warning_reasons:
            alert_level = "warning"
            alert_reasons = warning_reasons
        research_gate = _build_research_divergence_gate(
            divergence_alert_level=alert_level,
            divergence_alert_reasons=alert_reasons,
        )
        report["summary"]["divergence_alert_level"] = alert_level
        report["summary"]["divergence_alert_reasons"] = alert_reasons
        report["summary"]["research_gate_status"] = str(research_gate.get("status") or "")
        report["summary"]["can_claim_independent_alpha_leg"] = bool(
            research_gate.get("can_claim_independent_alpha_leg")
        )
        report["summary"]["research_gate_summary_line"] = str(research_gate.get("summary_line") or "")
        if isinstance(compare_score_weight_audit, dict) and compare_score_weight_audit:
            report["summary"]["compare_score_weight_audit"] = dict(compare_score_weight_audit)
            report["compare_score_weight_audit"] = dict(compare_score_weight_audit)
        if isinstance(training_schedule_profile_audit, dict) and training_schedule_profile_audit:
            report["summary"]["training_schedule_profile_audit"] = dict(training_schedule_profile_audit)
            report["training_schedule_profile_audit"] = dict(training_schedule_profile_audit)
        report["research_divergence_gate"] = dict(research_gate)
    except RECOVERABLE_TRAINING_SCHEDULE_RUNTIME_EXCEPTIONS:
        pass
    try:
        report["computed_at_utc"] = utc_now().isoformat().replace("+00:00", "Z")
    except (ImportError, ModuleNotFoundError, AttributeError, TypeError, ValueError):
        pass
    return report


def _apply_style_divergence_manifest_metadata(
    *,
    manifest_path: Path,
    trader_type: str,
    batch_id: str,
    as_of_date: str,
    mode: str,
    homo_path: Path,
    own_metrics: dict[str, Any],
    pairs: list[dict[str, Any]],
    research_gate: dict[str, Any] | None = None,
    training_schedule_profile: dict[str, Any] | None = None,
    result_node: dict[str, Any] | None = None,
) -> bool:
    if not manifest_path.exists():
        return False
    try:
        mobj = json.loads(manifest_path.read_text(encoding="utf-8"))
    except RECOVERABLE_TRAINING_SCHEDULE_JSON_EXCEPTIONS:
        return False
    if not isinstance(mobj, dict):
        return False
    meta0 = mobj.get("metadata")
    if not isinstance(meta0, dict):
        meta0 = {}
        mobj["metadata"] = meta0

    role_fields = _role_contract_fields_for_trader(str(trader_type))
    meta0.update(role_fields)
    pairwise_vs = [p for p in pairs if p.get("a") == trader_type or p.get("b") == trader_type]
    training_schedule_profile = (
        dict(training_schedule_profile or {})
        if isinstance(training_schedule_profile, dict)
        else {}
    )
    if training_schedule_profile:
        meta0["training_schedule_profile"] = dict(training_schedule_profile)
    meta0["homogeneity_report"] = {
        "facts_only": True,
        "batch_id": str(batch_id),
        "as_of_date": str(as_of_date),
        "mode": str(mode),
        "homogeneity_report_path": str(homo_path.as_posix()),
        "own_metrics": dict(own_metrics or {}),
        "pairwise_vs": pairwise_vs,
        "research_gate": dict(research_gate or {}),
        "training_schedule_profile": training_schedule_profile,
        **role_fields,
    }
    meta0["style_divergence_report"] = {
        "facts_only": True,
        "batch_id": str(batch_id),
        "as_of_date": str(as_of_date),
        "mode": str(mode),
        "report_path": str(homo_path.as_posix()),
        "own_metrics": dict(own_metrics or {}),
        "pairwise_vs": pairwise_vs,
        "research_gate": dict(research_gate or {}),
        "training_schedule_profile": training_schedule_profile,
        **role_fields,
    }
    meta0["role_observation_fit_audit"] = _build_role_observation_fit_audit(
        trader_type=str(trader_type),
        manifest_meta=meta0,
    )
    reward_pack_summary = _build_reward_candidate_pack_summary(
        manifest_meta=meta0,
        trader_type=str(trader_type),
    )
    if isinstance(reward_pack_summary, dict):
        meta0["reward_candidate_pack_summary"] = reward_pack_summary
    execution_friction_summary = _build_execution_friction_summary(
        result_node=dict(result_node or {}) if isinstance(result_node, dict) else {},
    )
    meta0["execution_friction_summary"] = execution_friction_summary
    meta0["research_divergence_gate"] = dict(research_gate or {})
    manifest_path.write_text(
        json.dumps(mobj, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return True


