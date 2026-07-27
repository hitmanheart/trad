#!/usr/bin/env python3
"""
文件路径：tools/run_optuna_research_once.py
文件名：run_optuna_research_once.py
文件职责：
- 以 research-only 方式运行 Optuna 参数搜索，支持 `config/optuna_research_config.json::param_space.*` 下的 algo / schedule 搜索 section；
- 每个 trial 复用现有 RL smoke 训练入口，但把运行态隔离到 `runtime_data/research/optuna/s_<study_hash>/tNNN/...`；
- 产出 summary / trials / manifest / history / last，供新人或新 AI 复核，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from collections.abc import Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tools.optuna_research_runtime_helpers import (
    OptunaResearchAbort as _OptunaResearchAbort,
    build_curriculum_alignment as _build_curriculum_alignment,
    build_optuna_research_root as _build_optuna_research_root,
    build_optuna_study_root as _build_optuna_study_root,
    build_trial_runtime_root as _build_trial_runtime_root,
    copy_base_candidate_file as _copy_base_candidate_file,
    copy_explicit_candidate_file as _copy_explicit_candidate_file,
    derive_abort_status as _derive_abort_status,
    install_abort_signal_handlers as _install_abort_signal_handlers,
    load_optuna_config as _load_optuna_config,
    load_trader_schedule_defaults as _load_trader_schedule_defaults,
    mark_latest_runtime_artifacts_aborted as _mark_latest_runtime_artifacts_aborted,
    mark_running_trials_pruned as _mark_running_trials_pruned,
    materialize_candidate_order_selection_artifact as _materialize_candidate_order_selection_artifact,
    normalize_abort_reason as _normalize_abort_reason,
    normalize_allowed_keys as _normalize_allowed_keys,
    normalize_path as _normalize_path,
    normalize_schedule_override_sampled_params as _normalize_schedule_override_sampled_params,
    normalize_study_tag as _normalize_study_tag,
    parse_extra_metadata as _parse_extra_metadata,
    read_json as _read_json,
    resolve_allowed_keys_for_section as _resolve_allowed_keys_for_section,
    resolve_param_specs as _resolve_param_specs,
    resolve_param_target as _resolve_param_target,
    restore_abort_signal_handlers as _restore_abort_signal_handlers,
    seed_trial_runtime_registry_files as _seed_trial_runtime_registry_files,
    suggest_value as _suggest_value,
    write_candidate_symbols_file as _write_candidate_symbols_file,
    write_json as _write_json,
)
from zservices.training.rl_training_runtime import run_scheduled_trader_rl_training_job

_MANIFEST_VERSION = "optuna_research_manifest_v1"
_DEFAULT_ALLOWED_KEYS = ("learning_rate", "batch_size", "n_epochs")
_DEFAULT_OBJECTIVE_MODE = "formal_money_primary_v1"
_DEFAULT_SECONDARY_ACCEPTANCE_MODE = "formal_quality_guard_v2_wide_v1"
_PARAM_TARGET_ALGO_OVERRIDES = "algo_overrides"
_PARAM_TARGET_SCHEDULE_OVERRIDES = "schedule_overrides"
_SUPPORTED_PARAM_TARGETS = {
    _PARAM_TARGET_ALGO_OVERRIDES,
    _PARAM_TARGET_SCHEDULE_OVERRIDES,
}
_CURRENT_CG_FIXED_POOL_MODE = "top24top48_holdout4_currentcg_v1"
_CURRENT_CG_FIXED_POOL_BROAD_SYMBOLS = 24
_CURRENT_CG_FIXED_POOL_FINE_SYMBOLS = 48
_SCHEDULE_OVERRIDE_ALLOWED_KEYS = (
    "turnover_penalty_coef",
    "invalid_action_penalty",
    "preferred_holding_count_min",
    "preferred_holding_count_max",
    "holding_count_penalty_coef",
    "risk_pressure_reward_scale",
    "fine_selection_priority_mode",
    "fine_selection_priority_ratio",
    "fine_selection_min_ordered_count",
    "fine_selection_backfill_shuffle",
    "continue_stage1_scale",
    "continue_stage2_scale",
    "continue_lr_scale",
    "buy_step_ratio",
    "max_position_size",
    "action_space_family",
    "seat_target_position_buckets",
)
_INERT_SCHEDULE_OVERRIDE_KEYS_WHEN_CONTINUE_DISABLED = (
    "continue_stage1_scale",
    "continue_stage2_scale",
    "continue_lr_scale",
)
_INERT_SCHEDULE_OVERRIDE_KEYS_WHEN_FIXED_CONTINUOUS_ACTION_SPACE = (
    "buy_step_ratio",
    "seat_target_position_buckets",
)
_SECONDARY_HOLDING_GAP_PENALTY_PER_DAY = 0.001
_SECONDARY_DRAWDOWN_FAILED_PENALTY = 0.05
_SECONDARY_DRAWDOWN_MISSING_PENALTY = 0.10
_SECONDARY_QUALITY_GUARD_FAILED_CHECK_PENALTY = 5.0
_FORMAL_GATE_MARGIN_MODEL_WEIGHT = 0.40
_FORMAL_GATE_MARGIN_RELEASE_WEIGHT = 0.60
_FORMAL_GATE_MARGIN_MODEL_DELTA_WEIGHT = 0.25
_FORMAL_GATE_MARGIN_RELEASE_DELTA_WEIGHT = 0.15
_FORMAL_GATE_MARGIN_HARD_FAILURE_PENALTY = 25.0
_FORMAL_MODEL_GATE_MARGIN_SCORE_WEIGHT = 1.0
_FORMAL_MODEL_GATE_MARGIN_DELTA_WEIGHT = 0.25
_FORMAL_GATE_MARGIN_FILL_RATIO_FLOOR = 0.55
_FORMAL_GATE_MARGIN_FILL_RATIO_PENALTY_SCALE = 20.0
_FORMAL_GATE_MARGIN_BLOCKED_RATIO_PENALTY_SCALE = 10.0
_FORMAL_GATE_MARGIN_HOLDING_GAP_PENALTY_PER_DAY = 0.75
_FORMAL_GATE_MARGIN_HOLDING_UNKNOWN_PENALTY = 6.0
_FORMAL_GATE_MARGIN_V2_FILL_RATIO_FLOOR = 0.60
_FORMAL_GATE_MARGIN_V2_FILL_RATIO_PENALTY_SCALE = 35.0
_FORMAL_GATE_MARGIN_V2_BLOCKED_RATIO_PENALTY_SCALE = 18.0
_FORMAL_GATE_MARGIN_V2_RECENT_PROFITABILITY_FLOOR = 0.01
_FORMAL_GATE_MARGIN_V2_RECENT_SHORTFALL_PENALTY_SCALE = 700.0
_FORMAL_GATE_MARGIN_V2_AFTER_FEE_FLOOR = -0.05
_FORMAL_GATE_MARGIN_V2_AFTER_FEE_PENALTY_SCALE = 70.0
_FORMAL_GATE_MARGIN_V2_NEGATIVE_RAR_PENALTY_SCALE = 4.0
_FORMAL_GATE_MARGIN_V3_FILL_RATIO_FLOOR = 0.62
_FORMAL_GATE_MARGIN_V3_FILL_RATIO_PENALTY_SCALE = 42.0
_FORMAL_GATE_MARGIN_V3_BLOCKED_RATIO_PENALTY_SCALE = 20.0
_FORMAL_GATE_MARGIN_V3_PARTIAL_FILL_RATIO_PENALTY_SCALE = 4.0
_FORMAL_GATE_MARGIN_V3_LOT_BLOCKED_RATIO_PENALTY_SCALE = 12.0
_FORMAL_GATE_MARGIN_V3_RECENT_PROFITABILITY_FLOOR = 0.01
_FORMAL_GATE_MARGIN_V3_RECENT_SHORTFALL_PENALTY_SCALE = 700.0
_FORMAL_GATE_MARGIN_V3_AFTER_FEE_FLOOR = -0.02
_FORMAL_GATE_MARGIN_V3_AFTER_FEE_PENALTY_SCALE = 90.0
_FORMAL_GATE_MARGIN_V3_NEGATIVE_RAR_PENALTY_SCALE = 5.0
_FORMAL_MONEY_PRIMARY_AFTER_FEE_WEIGHT = 100.0
_FORMAL_MONEY_PRIMARY_RECENT_AFTER_FEE_WEIGHT = 30.0
_FORMAL_MONEY_PRIMARY_ROLL20_WEIGHT = 20.0
_FORMAL_MONEY_PRIMARY_RAR_WEIGHT = 2.0
_FORMAL_MONEY_PRIMARY_DRAWDOWN_WEIGHT = 15.0
_FORMAL_QUALITY_GUARD_ROLL20_FLOOR = 0.005
_FORMAL_QUALITY_GUARD_V2_WIDE_V1_ROLL20_FLOOR = 0.003
_FORMAL_QUALITY_GUARD_FILL_RATIO_FLOOR = 0.35
_FORMAL_QUALITY_GUARD_BLOCKED_RATIO_CEILING = 0.70
_FORMAL_QUALITY_GUARD_AFTER_FEE_FLOOR = -0.10
_FORMAL_QUALITY_GUARD_V2_FILL_RATIO_FLOOR = 0.45
_FORMAL_QUALITY_GUARD_V2_BLOCKED_RATIO_CEILING = 0.60
_FORMAL_QUALITY_GUARD_V2_LOT_BLOCKED_RATIO_CEILING = 0.60
_FORMAL_QUALITY_GUARD_V2_AFTER_FEE_FLOOR = -0.05
_FORMAL_MONEY_PRIMARY_SEVERE_AFTER_FEE_PRUNE_FLOOR = -0.20
_FORMAL_MONEY_PRIMARY_SEVERE_FILL_RATIO_PRUNE_FLOOR = 0.45
_FORMAL_MONEY_PRIMARY_PERSISTENT_AFTER_FEE_PRUNE_FLOOR = -0.10
_FORMAL_MONEY_PRIMARY_PERSISTENT_ROLL20_PRUNE_FLOOR = -0.03
_FORMAL_MONEY_PRIMARY_PERSISTENT_FILL_RATIO_PRUNE_FLOOR = 0.35


def _validate_formal_currentcg_pool_size(
    *,
    schedule_mode: str,
    selection_artifact_from_candidate_order: str,
    max_broad_symbols: int,
    max_fine_symbols: int,
) -> None:
    if str(schedule_mode).strip().lower() != "formal":
        return
    if str(selection_artifact_from_candidate_order).strip() != _CURRENT_CG_FIXED_POOL_MODE:
        return
    if (
        int(max_broad_symbols) < _CURRENT_CG_FIXED_POOL_BROAD_SYMBOLS
        or int(max_fine_symbols) < _CURRENT_CG_FIXED_POOL_FINE_SYMBOLS
    ):
        raise ValueError(
            "formal_currentcg_pool_requires_full_24_48:"
            f"max_broad_symbols={max_broad_symbols},max_fine_symbols={max_fine_symbols}"
        )


def _build_formal_current_selector_snapshot_binding(
    *,
    schedule_mode: str,
    candidate_file: Path | None,
    as_of_date: str,
    source_snapshot_root: Path | None = None,
) -> dict[str, str]:
    """Bind an explicit current-selector export to the formal replay sidecar."""
    if str(schedule_mode).strip().lower() != "formal" or candidate_file is None:
        return {}
    payload = _read_json(candidate_file)
    if not isinstance(payload, dict):
        return {}
    selection_by_trader = payload.get("stock_selection_by_trader")
    if isinstance(selection_by_trader, dict):
        selector_version = str(payload.get("stock_selector_version_id") or "").strip()
        snapshot_as_of_date = str(payload.get("as_of_date") or "").strip()
        if not selector_version:
            raise ValueError("formal_current_selector_snapshot_missing_selector_version")
        if snapshot_as_of_date != str(as_of_date):
            raise ValueError("formal_current_selector_snapshot_as_of_date_mismatch")
        snapshot_root = source_snapshot_root if source_snapshot_root is not None else candidate_file.parent
        return {
            "status": "required",
            "source": "explicit_readonly_current_selector_snapshot",
            "candidate_snapshot_path": str(candidate_file.as_posix()),
            "source_snapshot_root": str(snapshot_root.as_posix()),
            "expected_as_of_date": str(as_of_date),
            "expected_stock_selector_version_id": selector_version,
        }
    diagnostics = payload.get("diagnostics")
    diagnostics_map = diagnostics if isinstance(diagnostics, dict) else {}
    source_snapshot_path = str(diagnostics_map.get("source_snapshot_path") or "").strip()
    if not source_snapshot_path:
        return {}
    request = payload.get("request")
    request_map = request if isinstance(request, dict) else {}
    selector_version = str(
        payload.get("stock_selector_version_id")
        or request_map.get("stock_selector_version_id")
        or ""
    ).strip()
    if not selector_version:
        raise ValueError("formal_current_selector_candidate_missing_selector_version")
    return {
        "status": "required",
        "source": "explicit_readonly_current_selector_snapshot",
        "candidate_snapshot_path": str(candidate_file.as_posix()),
        "expected_as_of_date": str(as_of_date),
        "expected_stock_selector_version_id": selector_version,
    }
_TRAINING_SCHEDULE_PATH = _REPO_ROOT / "config" / "training_schedule.json"
_RL_PRIMARY_STYLE_BAND_BY_TRADER = {
    "stable": "band_20d",
    "trend": "band_20d",
    "opportunistic": "band_10d",
    "explorer": "band_20d",
}
_RESEARCH_COMPARE_ALIGNMENT_MODE = "formal-current"
_RESEARCH_COMPARE_FAIRNESS_WINDOW_DAYS = 25
_RESEARCH_COMPARE_WINDOW_SAMPLING = "latest_only"
_RESEARCH_COMPARE_REPLAY_MODE = "rebuild_all_with_current_incumbents"
_RESEARCH_COMPARE_ROLLING_RECENT_WINDOW_DAYS = 40
_RESEARCH_COMPARE_ROLLING_WINDOW_DAYS = 20
_RESEARCH_COMPARE_PLAN_COVERAGE_REQUIRED = 1.0
_RL_STYLE_BAND_RANGES = {
    "band_10d": (8, 12),
    "band_20d": (18, 22),
    "band_60d": (55, 65),
}


def _bootstrap_research_runtime_dependencies() -> object:
    """Resolve the existing MarketEnv dependency at the standalone CLI boundary."""
    from bootstrap_app_services import (
        register_di_lifecycle_services,
        register_market_env_judge,
    )
    from share.interfaces import IMarketEnvJudge
    from zinfra.di.bootstrap import get_container

    container = get_container()
    register_di_lifecycle_services(container)
    register_market_env_judge(container)
    return container.resolve(IMarketEnvJudge)


class _OptunaTrialLike(Protocol):
    number: int

    def suggest_int(self, name: str, low: int, high: int, *, step: int = 1) -> int: ...

    def suggest_float(
        self,
        name: str,
        low: float,
        high: float,
        *,
        step: float | None = None,
        log: bool = False,
    ) -> float: ...

    def suggest_categorical(self, name: str, choices: Sequence[object]) -> object: ...


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _resolve_research_as_of_date(*, requested_as_of_date: str, base_runtime_root: Path) -> str:
    explicit = str(requested_as_of_date or "").strip()
    if explicit:
        return explicit
    snapshot_root = Path(base_runtime_root) / "stock_selection_history"
    latest_snapshot_date = ""
    try:
        for path in snapshot_root.glob("*_stock_selection_by_trader.json"):
            name = str(path.name)
            candidate = name[:10]
            if len(candidate) == 10 and candidate[4] == "-" and candidate[7] == "-":
                latest_snapshot_date = max(latest_snapshot_date, candidate)
    except OSError:
        latest_snapshot_date = ""
    return latest_snapshot_date or date.today().isoformat()


def _as_dict(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return dict(value)


def _as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return list(value)


def _resolve_fixed_schedule_action_space_family(
    *,
    param_specs: dict[str, dict[str, Any]],
    schedule_defaults: dict[str, Any],
) -> str:
    spec = param_specs.get("action_space_family")
    if isinstance(spec, dict):
        if str(spec.get("type") or "").strip().lower() != "categorical":
            return ""
        values = spec.get("values")
        if not isinstance(values, list):
            return ""
        normalized_values = [str(item or "").strip().lower() for item in values if str(item or "").strip()]
        if len(normalized_values) == 1:
            return str(normalized_values[0])
        return ""
    return str(schedule_defaults.get("action_space_family") or "").strip().lower()


def _resolve_inert_schedule_override_keys(
    *,
    param_specs: dict[str, dict[str, Any]],
    schedule_defaults: dict[str, Any],
) -> set[str]:
    inert_keys = set(_INERT_SCHEDULE_OVERRIDE_KEYS_WHEN_CONTINUE_DISABLED)
    action_space_family = _resolve_fixed_schedule_action_space_family(
        param_specs=param_specs,
        schedule_defaults=schedule_defaults,
    )
    if action_space_family == "continuous_target_position":
        inert_keys.update(_INERT_SCHEDULE_OVERRIDE_KEYS_WHEN_FIXED_CONTINUOUS_ACTION_SPACE)
    return inert_keys


def _load_optuna_module() -> ModuleType:
    try:
        return importlib.import_module("optuna")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "optuna_not_installed: 当前环境缺少 optuna；先安装 requirements.txt 中的 optuna>=3.0.0 再运行本工具。"
        ) from exc


def _resolve_rl_optuna_compare_summary(compare: dict[str, Any]) -> dict[str, Any]:
    promotion = _as_dict(compare.get("promotion_decision"))
    challenger_summary = _as_dict(promotion.get("challenger_compare_summary"))
    if challenger_summary:
        return dict(challenger_summary)
    legacy_summary = _as_dict(compare.get("challenger_summary"))
    return dict(legacy_summary)


def _resolve_section_seed_trials(
    *,
    config_payload: dict[str, Any],
    section: str,
    param_specs: dict[str, dict[str, Any]],
    param_target: str,
) -> list[dict[str, Any]]:
    seed_trials_payload = _as_dict(config_payload.get("section_seed_trials"))
    raw_trials = seed_trials_payload.get(section)
    if not raw_trials:
        return []
    if not isinstance(raw_trials, list):
        raise ValueError(f"invalid_section_seed_trials:{section}")
    allowed_keys = set(param_specs.keys())
    out: list[dict[str, Any]] = []
    for idx, raw_item in enumerate(raw_trials):
        if not isinstance(raw_item, dict):
            raise ValueError(f"invalid_section_seed_trial_item:{section}:{idx}")
        unknown_keys = sorted(set(raw_item.keys()) - allowed_keys)
        if unknown_keys:
            raise ValueError(f"unknown_section_seed_trial_keys:{section}:{idx}:{','.join(unknown_keys)}")
        normalized_item = {str(key): raw_item[key] for key in raw_item.keys()}
        if param_target == _PARAM_TARGET_SCHEDULE_OVERRIDES:
            normalized_item = _normalize_schedule_override_sampled_params(normalized_item)
        out.append(normalized_item)
    return out


def _resolve_rolling_20d_metric(summary: dict[str, Any], *, prefer_p50: bool) -> tuple[float | None, str]:
    p50 = summary.get("rolling_20d_profitability_after_fee_p50")
    if isinstance(p50, (int, float)):
        return float(p50), "rolling_20d_profitability_after_fee_p50"
    return None, ""


def _resolve_holding_alignment(compare_summary: dict[str, Any], trader_type: str) -> dict[str, Any]:
    band_key = str(_RL_PRIMARY_STYLE_BAND_BY_TRADER.get(str(trader_type or "").strip().lower()) or "band_20d")
    band_ranges = compare_summary.get("trader_window_band_eval_summaries")
    if isinstance(band_ranges, dict) and isinstance(band_ranges.get(band_key), dict):
        band_payload = dict(band_ranges.get(band_key) or {})
        min_days = int(band_payload.get("min_window_days") or _RL_STYLE_BAND_RANGES.get(band_key, (0, 0))[0])
        max_days = int(band_payload.get("max_window_days") or _RL_STYLE_BAND_RANGES.get(band_key, (0, 0))[1])
    else:
        min_days, max_days = _RL_STYLE_BAND_RANGES.get(band_key, (0, 0))
    holding_days = _as_dict(compare_summary.get("position_holding_days"))
    p50 = holding_days.get("p50")
    mean = holding_days.get("mean")
    observed = p50 if isinstance(p50, (int, float)) else mean
    status = "unknown"
    if isinstance(observed, (int, float)) and min_days > 0 and max_days >= min_days:
        if float(observed) < float(min_days):
            status = "shorter_than_style_band"
        elif float(observed) > float(max_days):
            status = "longer_than_style_band"
        else:
            status = "aligned"
    return {
        "primary_style_band": band_key,
        "band_min_days": int(min_days),
        "band_max_days": int(max_days),
        "position_holding_days_p50": float(p50) if isinstance(p50, (int, float)) else None,
        "position_holding_days_mean": float(mean) if isinstance(mean, (int, float)) else None,
        "status": status,
    }


def _resolve_drawdown_guard(
    *,
    promotion_decision: dict[str, Any],
    challenger_summary: dict[str, Any],
    meta: dict[str, Any],
) -> dict[str, Any]:
    model_gate_breakdown = _as_dict(promotion_decision.get("model_gate_metric_breakdown"))
    model_gate = _as_dict(model_gate_breakdown.get("max_drawdown_gate"))
    if isinstance(model_gate, dict) and "passed" in model_gate:
        return {
            "available": True,
            "accepted": bool(model_gate.get("passed")),
            "status": "passed" if bool(model_gate.get("passed")) else "failed",
            "reason": str(model_gate.get("reason") or ("drawdown_gate_passed" if bool(model_gate.get("passed")) else "drawdown_gate_failed")),
            "source": "promotion_decision.model_gate_metric_breakdown.max_drawdown_gate",
            "details": dict(model_gate),
        }

    incumbent_summary = _as_dict(promotion_decision.get("incumbent_compare_summary"))
    promotion_decision_name = str(promotion_decision.get("decision") or "").strip().lower()
    promotion_reason = str(promotion_decision.get("reason") or "").strip().lower()
    challenger_drawdown = challenger_summary.get("max_drawdown_mean")
    incumbent_drawdown = incumbent_summary.get("max_drawdown_mean")
    if not isinstance(challenger_drawdown, (int, float)) or not isinstance(incumbent_drawdown, (int, float)):
        if isinstance(challenger_drawdown, (int, float)) and (
            promotion_decision_name == "promote_initial_incumbent" or promotion_reason == "no_incumbent_available"
        ):
            return {
                "available": False,
                "accepted": False,
                "status": "not_applicable_no_incumbent",
                "reason": "drawdown_guard_not_applicable_without_incumbent",
                "source": "promotion_decision.no_incumbent_available",
                "details": {
                    "challenger_max_drawdown_mean": float(challenger_drawdown),
                },
            }
        return {
            "available": False,
            "accepted": False,
            "status": "missing",
            "reason": "drawdown_summary_missing",
            "source": "promotion_decision.incumbent_compare_summary.max_drawdown_mean",
            "details": {},
        }
    soft_tol = float(meta.get("optuna_drawdown_soft_tol") or 0.0)
    degradation = max(0.0, float(incumbent_drawdown) - float(challenger_drawdown))
    accepted = bool(degradation <= soft_tol)
    return {
        "available": True,
        "accepted": bool(accepted),
        "status": "passed" if accepted else "failed",
        "reason": "drawdown_not_worse_than_incumbent" if accepted else "drawdown_degraded_vs_incumbent",
        "source": "promotion_decision.incumbent_compare_summary.max_drawdown_mean",
        "details": {
            "challenger_max_drawdown_mean": float(challenger_drawdown),
            "incumbent_max_drawdown_mean": float(incumbent_drawdown),
            "degradation": float(degradation),
            "soft_tol": float(soft_tol),
        },
    }


def _resolve_secondary_acceptance(
    *,
    secondary_acceptance_mode: str,
    holding_alignment: dict[str, Any],
    drawdown_guard: dict[str, Any],
    quality_metrics: dict[str, Any],
) -> dict[str, Any]:
    holding_status = str(holding_alignment.get("status") or "")
    holding_aligned = bool(holding_status == "aligned")
    normalized_mode = str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower()
    if normalized_mode == "holding_band_guard_v1":
        return {
            "mode": normalized_mode,
            "accepted": bool(holding_aligned),
            "status": (
                "aligned"
                if holding_aligned
                else ("holding_alignment_missing" if holding_status in {"", "unknown"} else "holding_alignment_mismatch")
            ),
            "selection_reason": (
                "holding_within_primary_style_band"
                if holding_aligned
                else (
                    "holding_alignment_missing_or_unknown"
                    if holding_status in {"", "unknown"}
                    else "holding_outside_primary_style_band"
                )
            ),
            "holding_alignment": dict(holding_alignment),
            "drawdown_guard": dict(drawdown_guard),
        }
    if normalized_mode == "holding_drawdown_guard_v1":
        drawdown_available = bool(drawdown_guard.get("available"))
        drawdown_passed = bool(drawdown_guard.get("accepted"))
        accepted = bool(holding_aligned and drawdown_available and drawdown_passed)
        if not holding_aligned:
            status = "holding_alignment_missing" if holding_status in {"", "unknown"} else "holding_alignment_mismatch"
            reason = (
                "holding_alignment_missing_or_unknown"
                if holding_status in {"", "unknown"}
                else "holding_outside_primary_style_band"
            )
        elif not drawdown_available:
            status = "drawdown_guard_missing"
            reason = "drawdown_guard_missing"
        elif not drawdown_passed:
            status = "drawdown_guard_failed"
            reason = str(drawdown_guard.get("reason") or "drawdown_guard_failed")
        else:
            status = "aligned_and_drawdown_passed"
            reason = "holding_and_drawdown_guard_passed"
        return {
            "mode": normalized_mode,
            "accepted": bool(accepted),
            "status": str(status),
            "selection_reason": str(reason),
            "holding_alignment": dict(holding_alignment),
            "drawdown_guard": dict(drawdown_guard),
        }
    if normalized_mode in {"formal_quality_guard_v1", "formal_quality_guard_v2", "formal_quality_guard_v2_wide_v1"}:
        quality_guard = _resolve_formal_quality_guard(
            dict(quality_metrics or {}),
            mode=normalized_mode,
        )
        drawdown_not_applicable = str(drawdown_guard.get("status") or "") == "not_applicable_no_incumbent"
        drawdown_available = bool(drawdown_guard.get("available"))
        drawdown_passed = bool(drawdown_guard.get("accepted"))
        quality_passed = bool(quality_guard.get("accepted"))
        accepted = bool((drawdown_not_applicable or (drawdown_available and drawdown_passed)) and quality_passed)
        if not quality_passed:
            status = str(quality_guard.get("status") or "formal_quality_guard_failed")
            reason = str(quality_guard.get("reason") or "formal_quality_guard_failed")
        elif not drawdown_available and not drawdown_not_applicable:
            status = "drawdown_guard_missing"
            reason = "drawdown_guard_missing"
        elif not drawdown_not_applicable and not drawdown_passed:
            status = "drawdown_guard_failed"
            reason = str(drawdown_guard.get("reason") or "drawdown_guard_failed")
        elif not holding_aligned:
            status = "accepted_with_holding_alignment_warning"
            reason = (
                "formal_quality_guard_passed_but_holding_alignment_missing"
                if holding_status in {"", "unknown"}
                else "formal_quality_guard_passed_but_holding_outside_primary_style_band"
            )
        elif drawdown_not_applicable:
            status = "quality_guard_passed_without_incumbent_drawdown_compare"
            reason = "formal_quality_guard_passed_without_incumbent_drawdown_compare"
        else:
            status = "aligned_drawdown_quality_passed"
            reason = "holding_drawdown_and_formal_quality_guard_passed"
        return {
            "mode": normalized_mode,
            "accepted": bool(accepted),
            "status": str(status),
            "selection_reason": str(reason),
            "holding_alignment": dict(holding_alignment),
            "holding_alignment_soft_warning": bool(not holding_aligned),
            "drawdown_guard": dict(drawdown_guard),
            "quality_guard": dict(quality_guard),
        }
    raise ValueError(f"unsupported_secondary_acceptance_mode:{secondary_acceptance_mode}")


def _holding_alignment_gap_days(holding_alignment: dict[str, Any]) -> float:
    min_days = holding_alignment.get("band_min_days")
    max_days = holding_alignment.get("band_max_days")
    if not isinstance(min_days, (int, float)) or not isinstance(max_days, (int, float)):
        return float("inf")
    observed = holding_alignment.get("position_holding_days_p50")
    if not isinstance(observed, (int, float)):
        observed = holding_alignment.get("position_holding_days_mean")
    if not isinstance(observed, (int, float)):
        return float("inf")
    if float(observed) < float(min_days):
        return float(min_days) - float(observed)
    if float(observed) > float(max_days):
        return float(observed) - float(max_days)
    return 0.0


def _resolve_holding_alignment_penalty(holding_alignment: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    holding_status = str(holding_alignment.get("status") or "")
    holding_gap_days = _holding_alignment_gap_days(dict(holding_alignment))
    if holding_status == "aligned":
        penalty = 0.0
    elif holding_gap_days != float("inf"):
        penalty = float(holding_gap_days) * _FORMAL_GATE_MARGIN_HOLDING_GAP_PENALTY_PER_DAY
    else:
        penalty = float(_FORMAL_GATE_MARGIN_HOLDING_UNKNOWN_PENALTY)
    return float(penalty), {
        "status": holding_status,
        "gap_days": None if holding_gap_days == float("inf") else float(holding_gap_days),
        "penalty": float(penalty),
    }


def _extract_schedule_overrides_effective(meta: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    allowed_keys_raw = meta.get("optuna_allowed_keys")
    if isinstance(allowed_keys_raw, list) and allowed_keys_raw:
        effective_keys = [
            str(key)
            for key in allowed_keys_raw
            if str(key) in _SCHEDULE_OVERRIDE_ALLOWED_KEYS
        ]
    else:
        effective_keys = list(_SCHEDULE_OVERRIDE_ALLOWED_KEYS)
    for key in effective_keys:
        value = meta.get(key)
        if value is None:
            continue
        out[str(key)] = value
    return out


def _safe_float_or_none(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _dedupe_reason_tags(values: Sequence[object]) -> list[str]:
    out: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in out:
            out.append(text)
    return out


def _pick_top_count_entry(counts: dict[str, int]) -> dict[str, Any]:
    normalized: dict[str, int] = {}
    for key, value in dict(counts or {}).items():
        text = str(key or "").strip()
        if not text:
            continue
        normalized[text] = int(value or 0)
    if not normalized:
        return {
            "key": "",
            "count": 0,
            "share": 0.0,
        }
    sorted_items = sorted(normalized.items(), key=lambda item: (-int(item[1]), str(item[0])))
    total = int(sum(max(int(value), 0) for value in normalized.values()))
    top_key, top_count = sorted_items[0]
    share = float(top_count / total) if total > 0 else 0.0
    return {
        "key": str(top_key),
        "count": int(top_count),
        "share": share,
    }


def _safe_ratio(numerator: object, denominator: object) -> float | None:
    num = _safe_float_or_none(numerator)
    den = _safe_float_or_none(denominator)
    if num is None or den is None or den <= 0.0:
        return None
    return float(num / den)


def _merge_eval_metrics_prefer_manifest(
    manifest_eval_metrics: dict[str, Any],
    result_eval_metrics: dict[str, Any],
) -> dict[str, Any]:
    out: dict[str, Any] = dict(manifest_eval_metrics or {})
    for key, value in dict(result_eval_metrics or {}).items():
        existing = out.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            out[str(key)] = _merge_eval_metrics_prefer_manifest(dict(existing), dict(value))
            continue
        if key not in out or existing is None:
            out[str(key)] = value
    return out


def _resolve_formal_quality_metrics(
    challenger_summary: dict[str, Any],
    eval_metrics: dict[str, Any],
) -> dict[str, Any]:
    # RL research and formal promotion now share one main profitability read:
    # recent 40 trading days -> rolling 20d after-fee distribution -> p50.
    rolling_20d, rolling_20d_source = _resolve_rolling_20d_metric(
        dict(challenger_summary or {}),
        prefer_p50=False,
    )
    rolling_20d_recent_horizon_window_days = None
    if rolling_20d is None:
        rolling_payload = _as_dict(eval_metrics.get("rolling_20d_profitability_after_fee"))
        p50 = rolling_payload.get("p50")
        recent_horizon_window_days = rolling_payload.get("recent_horizon_window_days")
        if isinstance(recent_horizon_window_days, (int, float)):
            rolling_20d_recent_horizon_window_days = int(recent_horizon_window_days)
        if isinstance(p50, (int, float)):
            rolling_20d = float(p50)
            rolling_20d_source = "result.metrics.eval.rolling_20d_profitability_after_fee.p50"
    profitability_after_fee = _safe_float_or_none(challenger_summary.get("profitability_after_fee"))
    profitability_after_fee_source = "challenger_compare_summary.profitability_after_fee"
    if profitability_after_fee is None:
        profitability_after_fee = _safe_float_or_none(eval_metrics.get("profitability_after_fee"))
        profitability_after_fee_source = "result.metrics.eval.profitability_after_fee"
    if profitability_after_fee is None:
        fee_estimate = _as_dict(eval_metrics.get("profitability_after_fee_estimate"))
        profitability_after_fee = _safe_float_or_none(fee_estimate.get("realistic_with_min_commission"))
        profitability_after_fee_source = (
            "result.metrics.eval.profitability_after_fee_estimate.realistic_with_min_commission"
        )
    risk_adjusted_return = _safe_float_or_none(challenger_summary.get("risk_adjusted_return"))
    risk_adjusted_return_source = "challenger_compare_summary.risk_adjusted_return"
    if risk_adjusted_return is None:
        risk_adjusted_return = _safe_float_or_none(eval_metrics.get("risk_adjusted_return_mean"))
        risk_adjusted_return_source = "result.metrics.eval.risk_adjusted_return_mean"
    buy_diag = _as_dict(eval_metrics.get("buy_execution_diagnostics"))
    request_count = _safe_float_or_none(buy_diag.get("buy_request_count_mean"))
    blocked_count = _safe_float_or_none(buy_diag.get("buy_zero_fill_count_mean"))
    partial_fill_count = _safe_float_or_none(buy_diag.get("buy_partial_fill_count_mean"))
    lot_blocked_count = _safe_float_or_none(buy_diag.get("buy_lot_size_blocked_count_mean"))
    fill_ratio = _safe_float_or_none(buy_diag.get("buy_fill_ratio_total_mean"))
    blocked_ratio = _safe_ratio(blocked_count, request_count)
    partial_fill_ratio = _safe_ratio(partial_fill_count, request_count)
    lot_blocked_ratio = _safe_ratio(lot_blocked_count, request_count)
    return {
        "rolling_20d_profitability_after_fee": rolling_20d,
        "rolling_20d_source": str(rolling_20d_source or ""),
        "rolling_20d_metric_semantics": "recent_40d_rolling_20d_after_fee_p50",
        "rolling_20d_recent_horizon_window_days": (
            int(rolling_20d_recent_horizon_window_days)
            if isinstance(rolling_20d_recent_horizon_window_days, int)
            else None
        ),
        "profitability_after_fee": profitability_after_fee,
        "profitability_after_fee_source": str(profitability_after_fee_source or ""),
        "risk_adjusted_return": risk_adjusted_return,
        "risk_adjusted_return_source": str(risk_adjusted_return_source or ""),
        "buy_fill_ratio_total_mean": fill_ratio,
        "buy_blocked_ratio": blocked_ratio,
        "buy_request_count_mean": request_count,
        "buy_zero_fill_count_mean": blocked_count,
        "buy_partial_fill_count_mean": partial_fill_count,
        "buy_partial_fill_ratio": partial_fill_ratio,
        "buy_lot_size_blocked_count_mean": lot_blocked_count,
        "buy_lot_size_blocked_ratio": lot_blocked_ratio,
    }


def _build_compare_contract(
    *,
    as_of_date: str,
    compare_baseline_run_id: str,
    compare_baseline_manifest_path: str,
    compare_baseline_as_of_date: str,
    compare_baseline_source: str,
) -> dict[str, Any]:
    return {
        "alignment_mode": _RESEARCH_COMPARE_ALIGNMENT_MODE,
        "same_window_required": True,
        "same_account_snapshot_required": True,
        "fairness_window_days": int(_RESEARCH_COMPARE_FAIRNESS_WINDOW_DAYS),
        "fairness_window_sampling": _RESEARCH_COMPARE_WINDOW_SAMPLING,
        "fairness_replay_mode": _RESEARCH_COMPARE_REPLAY_MODE,
        "plan_coverage_ratio_required": float(_RESEARCH_COMPARE_PLAN_COVERAGE_REQUIRED),
        "money_primary_metric": "rolling_20d_profitability_after_fee_p50",
        "money_primary_metric_semantics": "recent_40d_rolling_20d_after_fee_p50",
        "money_primary_recent_window_days": int(_RESEARCH_COMPARE_ROLLING_RECENT_WINDOW_DAYS),
        "money_primary_rolling_window_days": int(_RESEARCH_COMPARE_ROLLING_WINDOW_DAYS),
        "money_secondary_metric": "25d_total_return",
        "money_secondary_window_days": int(_RESEARCH_COMPARE_FAIRNESS_WINDOW_DAYS),
        "window_end": str(as_of_date or ""),
        "compare_baseline_run_id": str(compare_baseline_run_id or ""),
        "compare_baseline_manifest_path": str(compare_baseline_manifest_path or ""),
        "compare_baseline_as_of_date": str(compare_baseline_as_of_date or ""),
        "compare_baseline_source": str(compare_baseline_source or ""),
    }


def _build_research_artifact_namespace(
    *,
    scope: str,
    experiment_root: Path,
    trader_type: str,
    study_id: str = "",
    trial_number: int | None = None,
    runtime_dir: str = "",
    training_run_id: str = "",
    as_of_date: str = "",
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "scope": str(scope),
        "experiment_root": _normalize_path(experiment_root),
        "study_id": str(study_id or ""),
        "trader_type": str(trader_type or ""),
        "as_of_date": str(as_of_date or ""),
    }
    if trial_number is not None:
        out["trial_number"] = int(trial_number)
    if runtime_dir:
        out["runtime_dir"] = str(runtime_dir)
    if training_run_id:
        out["training_run_id"] = str(training_run_id)
    return out


def _classify_failure_bucket(reason: str) -> str:
    normalized = str(reason or "").strip().lower()
    if not normalized or normalized == "accepted":
        return "accepted"
    if "compare_summary" in normalized or "compare_" in normalized:
        return "compare_contract"
    if "fill" in normalized or "blocked" in normalized or "lot_size" in normalized or "execution" in normalized:
        return "execution_friction"
    if "holding" in normalized or "style_band" in normalized:
        return "style_alignment"
    if "drawdown" in normalized:
        return "risk_guard"
    if "quality_gate" in normalized or "evidence_gate" in normalized:
        return "evidence_or_quality_gate"
    if (
        "profitability" in normalized
        or "after_fee" in normalized
        or "rolling_20d" in normalized
        or "risk_adjusted_return" in normalized
    ):
        return "money_quality"
    if "runtime" in normalized or "training_failed" in normalized or "exception" in normalized:
        return "runtime_failure"
    return "other"


def _build_runtime_failure_breakdown(*, error: str, stage: str) -> dict[str, Any]:
    primary_reason = str(stage or "runtime_failure")
    reason_tags = _dedupe_reason_tags([primary_reason, str(error or "runtime_failure")])
    return {
        "status": "runtime_failed",
        "primary_reason": primary_reason,
        "business_bucket": "runtime_failure",
        "reason_tags": reason_tags,
        "stage": str(stage or ""),
        "error": str(error or ""),
    }


def _build_trial_failure_breakdown(
    *,
    hard_prune: dict[str, Any],
    secondary_acceptance: dict[str, Any],
    holding_alignment: dict[str, Any],
    drawdown_guard: dict[str, Any],
    quality_metrics: dict[str, Any],
    quality_gate_passed: bool,
    evidence_gate_passed: bool,
) -> dict[str, Any]:
    # Optuna research uses ``secondary_acceptance`` as its screening gate.
    # The training runtime's formal quality gate can be false solely because
    # this isolated run has no paired incumbent promotion context.  Do not
    # label an otherwise accepted research trial as a quality failure.
    if bool(secondary_acceptance.get("accepted")):
        primary_reason = "accepted"
        reason_tags = [primary_reason]
        status = "accepted"
    elif not quality_gate_passed:
        primary_reason = "quality_gate_failed"
        reason_tags = [primary_reason]
        status = "blocked"
    elif not evidence_gate_passed:
        primary_reason = "evidence_gate_failed"
        reason_tags = [primary_reason]
        status = "blocked"
    elif hard_prune:
        primary_reason = str(hard_prune.get("reason") or hard_prune.get("status") or "hard_pruned")
        reason_tags = [primary_reason]
        status = "hard_pruned"
    else:
        quality_guard = _as_dict(secondary_acceptance.get("quality_guard"))
        failed_checks = _as_list(quality_guard.get("failed_checks"))
        holding_status = str(holding_alignment.get("status") or "").strip()
        drawdown_reason = (
            str(drawdown_guard.get("reason") or "").strip()
            if isinstance(drawdown_guard, dict) and not bool(drawdown_guard.get("accepted"))
            else ""
        )
        reason_tags = [str(item or "") for item in failed_checks]
        if holding_status and holding_status != "aligned":
            reason_tags.append(f"holding_alignment_{holding_status}")
        if drawdown_reason:
            reason_tags.append(drawdown_reason)
        fill_ratio = _safe_float_or_none(quality_metrics.get("buy_fill_ratio_total_mean"))
        blocked_ratio = _safe_float_or_none(quality_metrics.get("buy_blocked_ratio"))
        profitability_after_fee = _safe_float_or_none(quality_metrics.get("profitability_after_fee"))
        rolling_20d = _safe_float_or_none(quality_metrics.get("rolling_20d_profitability_after_fee"))
        if fill_ratio is not None and fill_ratio < _FORMAL_GATE_MARGIN_V3_FILL_RATIO_FLOOR:
            reason_tags.append("low_fill_ratio")
        if blocked_ratio is not None and blocked_ratio > _FORMAL_QUALITY_GUARD_V2_BLOCKED_RATIO_CEILING:
            reason_tags.append("high_blocked_ratio")
        if profitability_after_fee is not None and profitability_after_fee < 0.0:
            reason_tags.append("after_fee_negative")
        if rolling_20d is not None and rolling_20d < 0.0:
            reason_tags.append("rolling20_negative")
        reason_tags = _dedupe_reason_tags(reason_tags)
        primary_reason = reason_tags[0] if reason_tags else "secondary_acceptance_not_passed"
        status = "blocked"
    reason_tags = _dedupe_reason_tags(reason_tags)
    return {
        "status": status,
        "primary_reason": primary_reason,
        "business_bucket": _classify_failure_bucket(primary_reason),
        "reason_tags": reason_tags,
        "observed": {
            "profitability_after_fee": _safe_float_or_none(quality_metrics.get("profitability_after_fee")),
            "rolling_20d_profitability_after_fee": _safe_float_or_none(
                quality_metrics.get("rolling_20d_profitability_after_fee")
            ),
            "buy_fill_ratio_total_mean": _safe_float_or_none(quality_metrics.get("buy_fill_ratio_total_mean")),
            "buy_blocked_ratio": _safe_float_or_none(quality_metrics.get("buy_blocked_ratio")),
        },
    }


def _summarize_trial_failure_breakdown(trial_records: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts: dict[str, int] = {}
    primary_reason_counts: dict[str, int] = {}
    business_bucket_counts: dict[str, int] = {}
    reason_tag_counts: dict[str, int] = {}
    for record in list(trial_records or []):
        status = str(record.get("status") or "").strip() or "unknown"
        status_counts[status] = int(status_counts.get(status) or 0) + 1
        breakdown = _as_dict(record.get("failure_breakdown"))
        primary_reason = str(breakdown.get("primary_reason") or "").strip()
        business_bucket = str(breakdown.get("business_bucket") or "").strip()
        reason_tags = _as_list(breakdown.get("reason_tags"))
        if primary_reason:
            primary_reason_counts[primary_reason] = int(primary_reason_counts.get(primary_reason) or 0) + 1
        if business_bucket:
            business_bucket_counts[business_bucket] = int(business_bucket_counts.get(business_bucket) or 0) + 1
        for tag in reason_tags:
            text = str(tag or "").strip()
            if not text:
                continue
            reason_tag_counts[text] = int(reason_tag_counts.get(text) or 0) + 1
    top_primary_reason = _pick_top_count_entry(primary_reason_counts)
    top_business_bucket = _pick_top_count_entry(business_bucket_counts)
    top_reason_tag = _pick_top_count_entry(reason_tag_counts)
    return {
        "status_counts": status_counts,
        "primary_reason_counts": primary_reason_counts,
        "business_bucket_counts": business_bucket_counts,
        "reason_tag_counts": reason_tag_counts,
        "dominant_primary_reason": str(top_primary_reason.get("key") or ""),
        "dominant_primary_reason_count": int(top_primary_reason.get("count") or 0),
        "dominant_primary_reason_share": float(top_primary_reason.get("share") or 0.0),
        "dominant_business_bucket": str(top_business_bucket.get("key") or ""),
        "dominant_business_bucket_count": int(top_business_bucket.get("count") or 0),
        "dominant_business_bucket_share": float(top_business_bucket.get("share") or 0.0),
        "dominant_reason_tag": str(top_reason_tag.get("key") or ""),
        "dominant_reason_tag_count": int(top_reason_tag.get("count") or 0),
        "dominant_reason_tag_share": float(top_reason_tag.get("share") or 0.0),
    }


def _resolve_formal_quality_guard(
    quality_metrics: dict[str, Any],
    *,
    mode: str = "formal_quality_guard_v1",
) -> dict[str, Any]:
    normalized_mode = str(mode or "formal_quality_guard_v1").strip().lower() or "formal_quality_guard_v1"
    roll20 = _safe_float_or_none(quality_metrics.get("rolling_20d_profitability_after_fee"))
    profitability_after_fee = _safe_float_or_none(quality_metrics.get("profitability_after_fee"))
    fill_ratio = _safe_float_or_none(quality_metrics.get("buy_fill_ratio_total_mean"))
    blocked_ratio = _safe_float_or_none(quality_metrics.get("buy_blocked_ratio"))
    lot_blocked_ratio = _safe_float_or_none(quality_metrics.get("buy_lot_size_blocked_ratio"))
    v2_like_mode = normalized_mode in {"formal_quality_guard_v2", "formal_quality_guard_v2_wide_v1"}
    roll20_floor = (
        _FORMAL_QUALITY_GUARD_V2_WIDE_V1_ROLL20_FLOOR
        if normalized_mode == "formal_quality_guard_v2_wide_v1"
        else _FORMAL_QUALITY_GUARD_ROLL20_FLOOR
    )
    after_fee_floor = (
        _FORMAL_QUALITY_GUARD_V2_AFTER_FEE_FLOOR
        if v2_like_mode
        else _FORMAL_QUALITY_GUARD_AFTER_FEE_FLOOR
    )
    fill_ratio_floor = _FORMAL_QUALITY_GUARD_V2_FILL_RATIO_FLOOR if v2_like_mode else _FORMAL_QUALITY_GUARD_FILL_RATIO_FLOOR
    blocked_ratio_ceiling = (
        _FORMAL_QUALITY_GUARD_V2_BLOCKED_RATIO_CEILING if v2_like_mode else _FORMAL_QUALITY_GUARD_BLOCKED_RATIO_CEILING
    )
    failed_checks: list[str] = []
    if roll20 is None:
        failed_checks.append("rolling_20d_profitability_after_fee_missing")
    elif roll20 < roll20_floor:
        failed_checks.append("rolling_20d_profitability_after_fee_too_low")
    if profitability_after_fee is None:
        failed_checks.append("profitability_after_fee_missing")
    elif profitability_after_fee < after_fee_floor:
        failed_checks.append("profitability_after_fee_too_low")
    if fill_ratio is None:
        failed_checks.append("buy_fill_ratio_missing")
    elif fill_ratio < fill_ratio_floor:
        failed_checks.append("buy_fill_ratio_too_low")
    if blocked_ratio is None:
        failed_checks.append("buy_blocked_ratio_missing")
    elif blocked_ratio > blocked_ratio_ceiling:
        failed_checks.append("buy_blocked_ratio_too_high")
    if v2_like_mode:
        if lot_blocked_ratio is None:
            failed_checks.append("buy_lot_size_blocked_ratio_missing")
        elif lot_blocked_ratio > _FORMAL_QUALITY_GUARD_V2_LOT_BLOCKED_RATIO_CEILING:
            failed_checks.append("buy_lot_size_blocked_ratio_too_high")
    accepted = not failed_checks
    return {
        "accepted": bool(accepted),
        "status": "formal_quality_guard_passed" if accepted else str(failed_checks[0]),
        "reason": "formal_quality_guard_passed" if accepted else str(failed_checks[0]),
        "failed_checks": list(failed_checks),
        "thresholds": {
            "rolling_20d_profitability_after_fee_min": float(roll20_floor),
            "profitability_after_fee_min": float(after_fee_floor),
            "buy_fill_ratio_total_mean_min": float(fill_ratio_floor),
            "buy_blocked_ratio_max": float(blocked_ratio_ceiling),
            "buy_lot_size_blocked_ratio_max": (
                float(_FORMAL_QUALITY_GUARD_V2_LOT_BLOCKED_RATIO_CEILING)
                if v2_like_mode
                else None
            ),
        },
        "observed": {
            "rolling_20d_profitability_after_fee": roll20,
            "profitability_after_fee": profitability_after_fee,
            "buy_fill_ratio_total_mean": fill_ratio,
            "buy_blocked_ratio": blocked_ratio,
            "buy_lot_size_blocked_ratio": lot_blocked_ratio,
        },
    }


def _resolve_formal_after_fee_hard_prune(
    quality_metrics: dict[str, Any],
    *,
    objective_mode: str,
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    normalized_objective_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    normalized_secondary_mode = (
        str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower()
        or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    )
    if (
        normalized_objective_mode not in {"formal_money_primary_v1", "formal_money_hold_primary_v1"}
        or normalized_secondary_mode not in {"formal_quality_guard_v2", "formal_quality_guard_v2_wide_v1"}
    ):
        return {}
    profitability_after_fee = _safe_float_or_none(quality_metrics.get("profitability_after_fee"))
    fill_ratio = _safe_float_or_none(quality_metrics.get("buy_fill_ratio_total_mean"))
    if profitability_after_fee is None or fill_ratio is None:
        return {}
    if (
        profitability_after_fee > _FORMAL_MONEY_PRIMARY_SEVERE_AFTER_FEE_PRUNE_FLOOR
        or fill_ratio >= _FORMAL_MONEY_PRIMARY_SEVERE_FILL_RATIO_PRUNE_FLOOR
    ):
        rolling_20d = _safe_float_or_none(quality_metrics.get("rolling_20d_profitability_after_fee"))
        if (
            rolling_20d is None
            or profitability_after_fee > _FORMAL_MONEY_PRIMARY_PERSISTENT_AFTER_FEE_PRUNE_FLOOR
            or rolling_20d > _FORMAL_MONEY_PRIMARY_PERSISTENT_ROLL20_PRUNE_FLOOR
            or fill_ratio >= _FORMAL_MONEY_PRIMARY_PERSISTENT_FILL_RATIO_PRUNE_FLOOR
        ):
            return {}
        return {
            "status": "persistent_after_fee_roll20_fill_collapse_hard_pruned",
            "reason": "persistent_after_fee_roll20_fill_collapse_hard_pruned",
            "observed": {
                "profitability_after_fee": profitability_after_fee,
                "rolling_20d_profitability_after_fee": rolling_20d,
                "buy_fill_ratio_total_mean": fill_ratio,
            },
            "thresholds": {
                "profitability_after_fee_max": float(_FORMAL_MONEY_PRIMARY_PERSISTENT_AFTER_FEE_PRUNE_FLOOR),
                "rolling_20d_profitability_after_fee_max": float(_FORMAL_MONEY_PRIMARY_PERSISTENT_ROLL20_PRUNE_FLOOR),
                "buy_fill_ratio_total_mean_max_for_prune": float(
                    _FORMAL_MONEY_PRIMARY_PERSISTENT_FILL_RATIO_PRUNE_FLOOR
                ),
            },
        }
    return {
        "status": "severe_after_fee_fill_collapse_hard_pruned",
        "reason": "severe_after_fee_fill_collapse_hard_pruned",
        "observed": {
            "profitability_after_fee": profitability_after_fee,
            "buy_fill_ratio_total_mean": fill_ratio,
        },
        "thresholds": {
            "profitability_after_fee_max": float(_FORMAL_MONEY_PRIMARY_SEVERE_AFTER_FEE_PRUNE_FLOOR),
            "buy_fill_ratio_total_mean_max_for_prune": float(_FORMAL_MONEY_PRIMARY_SEVERE_FILL_RATIO_PRUNE_FLOOR),
        },
    }


def _resolve_compare_ready_precheck_hard_prune(
    compare: dict[str, Any],
    *,
    quality_metrics: dict[str, Any],
    holding_alignment: dict[str, Any],
    eval_metrics: dict[str, Any],
    objective_mode: str,
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    normalized_objective_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    normalized_secondary_mode = (
        str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower()
        or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    )
    if (
        normalized_objective_mode != "formal_gate_margin_hold_quality_v3"
        or normalized_secondary_mode not in {"formal_quality_guard_v2", "formal_quality_guard_v2_wide_v1"}
    ):
        return {}
    promotion_decision = _as_dict(compare.get("promotion_decision"))
    challenger_summary = _resolve_rl_optuna_compare_summary(compare)
    compare_status = str(challenger_summary.get("status") or "ready").strip().lower() or "ready"
    promotion_reason = str(promotion_decision.get("reason") or "").strip().lower()
    action_diagnostics = _as_dict(eval_metrics.get("action_diagnostics"))
    symbol_diagnostics = _as_dict(action_diagnostics.get("symbol_diagnostics"))
    continuous_action_usage = _as_dict(action_diagnostics.get("continuous_action_usage"))
    episodes_with_executed_trade = _safe_float_or_none(symbol_diagnostics.get("episodes_with_executed_trade"))
    fill_ratio = _safe_float_or_none(quality_metrics.get("buy_fill_ratio_total_mean"))
    holding_days = _safe_float_or_none(holding_alignment.get("position_holding_days_p50"))
    if holding_days is None:
        holding_days = _safe_float_or_none(holding_alignment.get("position_holding_days_mean"))
    hold_collapse_suspected = bool(action_diagnostics.get("hold_collapse_suspected"))
    action_collapse_suspected = bool(action_diagnostics.get("action_collapse_suspected"))
    boundary_hit_rate = _safe_float_or_none(continuous_action_usage.get("boundary_hit_rate"))
    if compare_status != "ready" or promotion_reason == "challenger_compare_summary_not_ready":
        return {
            "accepted": False,
            "status": "compare_summary_not_ready_hard_pruned",
            "reason": "compare_summary_not_ready_hard_pruned",
            "trigger_metric": "challenger_compare_summary.status",
            "objective_mode": normalized_objective_mode,
            "secondary_acceptance_mode": normalized_secondary_mode,
            "observed": {
                "compare_summary_status": compare_status,
                "promotion_reason": promotion_reason,
                "buy_fill_ratio_total_mean": fill_ratio,
                "position_holding_days": holding_days,
                "episodes_with_executed_trade": episodes_with_executed_trade,
                "hold_collapse_suspected": hold_collapse_suspected,
                "action_collapse_suspected": action_collapse_suspected,
                "boundary_hit_rate": boundary_hit_rate,
            },
            "thresholds": {
                "compare_summary_status": "ready",
            },
        }
    collapse_detected = (
        (hold_collapse_suspected or action_collapse_suspected)
        and episodes_with_executed_trade is not None
        and episodes_with_executed_trade <= 0.0
        and fill_ratio is not None
        and fill_ratio <= 0.0
        and holding_days is not None
        and holding_days <= 0.0
    )
    if not collapse_detected:
        return {}
    return {
        "accepted": False,
        "status": "zero_fill_holding_collapse_hard_pruned",
        "reason": "zero_fill_holding_collapse_hard_pruned",
        "trigger_metric": "action_diagnostics.collapse",
        "objective_mode": normalized_objective_mode,
        "secondary_acceptance_mode": normalized_secondary_mode,
        "observed": {
            "compare_summary_status": compare_status,
            "promotion_reason": promotion_reason,
            "buy_fill_ratio_total_mean": fill_ratio,
            "position_holding_days": holding_days,
            "episodes_with_executed_trade": episodes_with_executed_trade,
            "hold_collapse_suspected": hold_collapse_suspected,
            "action_collapse_suspected": action_collapse_suspected,
            "boundary_hit_rate": boundary_hit_rate,
        },
        "thresholds": {
            "episodes_with_executed_trade_min": 1.0,
            "buy_fill_ratio_total_mean_min": 0.0,
            "position_holding_days_min": 0.0,
        },
    }


def _compute_execution_friction_penalty(
    eval_metrics: dict[str, Any],
    *,
    fill_ratio_floor: float = _FORMAL_GATE_MARGIN_FILL_RATIO_FLOOR,
    fill_ratio_penalty_scale: float = _FORMAL_GATE_MARGIN_FILL_RATIO_PENALTY_SCALE,
    blocked_ratio_penalty_scale: float = _FORMAL_GATE_MARGIN_BLOCKED_RATIO_PENALTY_SCALE,
    partial_fill_ratio_penalty_scale: float = 0.0,
    lot_blocked_ratio_penalty_scale: float = 0.0,
) -> tuple[float, dict[str, Any]]:
    buy_diag = _as_dict(eval_metrics.get("buy_execution_diagnostics"))
    request_count = _safe_float_or_none(buy_diag.get("buy_request_count_mean"))
    blocked_count = _safe_float_or_none(buy_diag.get("buy_zero_fill_count_mean"))
    partial_fill_count = _safe_float_or_none(buy_diag.get("buy_partial_fill_count_mean"))
    lot_blocked_count = _safe_float_or_none(buy_diag.get("buy_lot_size_blocked_count_mean"))
    fill_ratio = _safe_float_or_none(buy_diag.get("buy_fill_ratio_total_mean"))
    blocked_ratio = _safe_ratio(blocked_count, request_count)
    partial_fill_ratio = _safe_ratio(partial_fill_count, request_count)
    lot_blocked_ratio = _safe_ratio(lot_blocked_count, request_count)
    low_fill_penalty = (
        float((fill_ratio_floor - fill_ratio) * fill_ratio_penalty_scale)
        if fill_ratio is not None and fill_ratio < fill_ratio_floor
        else 0.0
    )
    blocked_penalty = (
        float(blocked_ratio * blocked_ratio_penalty_scale)
        if blocked_ratio is not None
        else 0.0
    )
    partial_fill_penalty = (
        float(partial_fill_ratio * partial_fill_ratio_penalty_scale)
        if partial_fill_ratio is not None and partial_fill_ratio_penalty_scale > 0.0
        else 0.0
    )
    lot_blocked_penalty = (
        float(lot_blocked_ratio * lot_blocked_ratio_penalty_scale)
        if lot_blocked_ratio is not None and lot_blocked_ratio_penalty_scale > 0.0
        else 0.0
    )
    penalty = float(low_fill_penalty + blocked_penalty + partial_fill_penalty + lot_blocked_penalty)
    return penalty, {
        "buy_request_count_mean": request_count,
        "buy_zero_fill_count_mean": blocked_count,
        "buy_partial_fill_count_mean": partial_fill_count,
        "buy_lot_size_blocked_count_mean": lot_blocked_count,
        "buy_fill_ratio_total_mean": fill_ratio,
        "blocked_ratio": blocked_ratio,
        "partial_fill_ratio": partial_fill_ratio,
        "lot_blocked_ratio": lot_blocked_ratio,
        "fill_ratio_floor": float(fill_ratio_floor),
        "fill_ratio_penalty_scale": float(fill_ratio_penalty_scale),
        "blocked_ratio_penalty_scale": float(blocked_ratio_penalty_scale),
        "partial_fill_ratio_penalty_scale": float(partial_fill_ratio_penalty_scale),
        "lot_blocked_ratio_penalty_scale": float(lot_blocked_ratio_penalty_scale),
        "low_fill_penalty": float(low_fill_penalty),
        "blocked_penalty": float(blocked_penalty),
        "partial_fill_penalty": float(partial_fill_penalty),
        "lot_blocked_penalty": float(lot_blocked_penalty),
        "total_penalty": penalty,
    }


def _secondary_acceptance_proxy_score(trial_record: dict[str, Any]) -> float:
    objective_value = float(trial_record.get("objective_value") or 0.0)
    secondary_acceptance = _as_dict(trial_record.get("secondary_acceptance"))
    if bool(secondary_acceptance.get("accepted")):
        return objective_value
    holding_alignment = _as_dict(secondary_acceptance.get("holding_alignment"))
    holding_gap_days = _holding_alignment_gap_days(dict(holding_alignment))
    holding_penalty = (
        float(holding_gap_days) * float(_SECONDARY_HOLDING_GAP_PENALTY_PER_DAY)
        if holding_gap_days != float("inf")
        else float(_SECONDARY_DRAWDOWN_MISSING_PENALTY)
    )
    drawdown_guard = _as_dict(secondary_acceptance.get("drawdown_guard"))
    if bool(drawdown_guard.get("accepted")):
        drawdown_penalty = 0.0
    elif bool(drawdown_guard.get("available")):
        drawdown_penalty = float(_SECONDARY_DRAWDOWN_FAILED_PENALTY)
    else:
        drawdown_penalty = float(_SECONDARY_DRAWDOWN_MISSING_PENALTY)
    quality_guard = _as_dict(secondary_acceptance.get("quality_guard"))
    failed_checks = _as_list(quality_guard.get("failed_checks"))
    quality_penalty = float(len(failed_checks)) * float(_SECONDARY_QUALITY_GUARD_FAILED_CHECK_PENALTY)
    return float(objective_value) - holding_penalty - drawdown_penalty - quality_penalty


def _select_best_trials(
    *,
    trial_records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None, str]:
    completed_trials = [item for item in trial_records if str(item.get("status") or "") == "completed"]
    failed_trials = [item for item in trial_records if str(item.get("status") or "") == "failed"]
    pruned_trials = [item for item in trial_records if str(item.get("status") or "") == "pruned"]
    accepted_trials = [
        item
        for item in completed_trials
        if bool((item.get("secondary_acceptance") or {}).get("accepted"))
    ]
    best_objective_trial_record = (
        max(completed_trials, key=lambda item: float(item.get("objective_value") or float("-inf")))
        if completed_trials else None
    )
    if accepted_trials:
        best_trial_record = max(accepted_trials, key=lambda item: float(item.get("objective_value") or float("-inf")))
        best_trial_selection_reason = "secondary_acceptance_preferred"
    else:
        if completed_trials:
            best_trial_record = max(
                completed_trials,
                key=lambda item: (
                    float(_secondary_acceptance_proxy_score(item)),
                    float(item.get("objective_value") or float("-inf")),
                    -int(item.get("trial_number") or 0),
                ),
            )
            best_trial_selection_reason = (
                "secondary_proxy_preferred_no_full_pass"
                if best_trial_record and best_objective_trial_record and best_trial_record != best_objective_trial_record
                else "objective_only_no_secondary_acceptance_pass"
            )
        else:
            best_trial_record = None
            best_trial_selection_reason = "no_completed_trials"
    return (
        completed_trials,
        failed_trials,
        pruned_trials,
        best_objective_trial_record,
        best_trial_record,
        best_trial_selection_reason,
    )


def _backfill_terminal_optuna_trials(
    *,
    trial_records: list[dict[str, Any]],
    study: Any,
    param_target: str,
    experiment_root: Path,
    trader_type: str,
    study_id: str,
    as_of_date: str,
) -> list[dict[str, Any]]:
    records = list(trial_records)
    recorded_numbers = {
        int(item.get("trial_number") or 0)
        for item in records
        if isinstance(item, dict) and "trial_number" in item
    }
    for optuna_trial in list(getattr(study, "trials", []) or []):
        number_raw = (
            optuna_trial.get("number")
            if isinstance(optuna_trial, dict)
            else getattr(optuna_trial, "number", None)
        )
        if number_raw is None:
            continue
        try:
            trial_number = int(number_raw)
        except (TypeError, ValueError):
            continue
        if trial_number in recorded_numbers:
            continue
        state_raw = (
            optuna_trial.get("state")
            if isinstance(optuna_trial, dict)
            else getattr(optuna_trial, "state", "")
        )
        state_name = str(getattr(state_raw, "name", state_raw) or "").strip().upper()
        if state_name not in {"FAIL", "FAILED", "PRUNED"}:
            continue
        status = "pruned" if state_name == "PRUNED" else "failed"
        error = f"optuna_trial_{state_name.lower()}_without_runtime_record"
        trial_runtime_root = _build_trial_runtime_root(experiment_root, trial_number)
        records.append(
            {
                "trial_number": int(trial_number),
                "status": status,
                "param_target": str(param_target),
                "error": error,
                "runtime_dir": _normalize_path(trial_runtime_root),
                "artifact_namespace": _build_research_artifact_namespace(
                    scope="optuna_trial",
                    experiment_root=experiment_root,
                    trader_type=str(trader_type),
                    study_id=str(study_id),
                    trial_number=int(trial_number),
                    runtime_dir=_normalize_path(trial_runtime_root),
                    as_of_date=str(as_of_date or ""),
                ),
                "compare_contract": _build_compare_contract(
                    as_of_date=str(as_of_date or ""),
                    compare_baseline_run_id="",
                    compare_baseline_manifest_path="",
                    compare_baseline_as_of_date="",
                    compare_baseline_source="",
                ),
                "failure_breakdown": _build_runtime_failure_breakdown(
                    error=error,
                    stage="optuna_terminal_trial_backfill",
                ),
            }
        )
        recorded_numbers.add(trial_number)
    return sorted(records, key=lambda item: int(item.get("trial_number") or 0))


def _build_running_summary_payload(
    *,
    study_id: str,
    trader_type: str,
    direction: str,
    section: str,
    param_target: str,
    allowed_keys: list[str],
    objective_mode: str,
    secondary_acceptance_mode: str,
    normalized_study_tag: str,
    write_last_pointer: bool,
    section_seed_trials: list[dict[str, Any]],
    n_trials: int,
    timeout_sec: int | None,
    schedule_mode: str,
    as_of_date: str,
    window_days: int,
    window_size: int,
    curriculum_alignment: dict[str, Any],
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    base_runtime_root: Path,
    data_root: Path,
    symbols: list[str],
    normalized_candidate_file: Path | None,
    normalized_selection_artifact_path: Path | None,
    selection_artifact_from_candidate_order: str,
    compare_baseline_run_id: str,
    compare_baseline_manifest_path: str,
    compare_baseline_as_of_date: str,
    compare_baseline_source: str,
    experiment_root: Path,
    storage_path: Path,
    manifest_path: Path,
    summary_path: Path,
    trials_path: Path,
    history_path: Path,
    last_path: Path,
    report_summary_path: Path,
    trial_records: list[dict[str, Any]],
    status: str,
    caught_error: str = "",
    abort_reason: str = "",
) -> dict[str, Any]:
    (
        completed_trials,
        failed_trials,
        pruned_trials,
        best_objective_trial_record,
        best_trial_record,
        best_trial_selection_reason,
    ) = _select_best_trials(trial_records=list(trial_records))
    compare_contract = _build_compare_contract(
        as_of_date=str(as_of_date or ""),
        compare_baseline_run_id=str(compare_baseline_run_id or ""),
        compare_baseline_manifest_path=str(compare_baseline_manifest_path or ""),
        compare_baseline_as_of_date=str(compare_baseline_as_of_date or ""),
        compare_baseline_source=str(compare_baseline_source or ""),
    )
    return {
        "schema_version": _MANIFEST_VERSION,
        "status": str(status),
        "generated_at_utc": _utc_now_iso(),
        "study_id": str(study_id),
        "trader_type": str(trader_type),
        "as_of_date": str(as_of_date or ""),
        "direction": str(direction),
        "param_section": str(section),
        "param_target": str(param_target),
        "allowed_keys": list(allowed_keys),
        "objective_mode": str(objective_mode),
        "secondary_acceptance_mode": str(secondary_acceptance_mode),
        "study_tag": str(normalized_study_tag),
        "write_last_pointer": bool(write_last_pointer),
        "section_seed_trials": list(section_seed_trials),
        "n_trials_requested": int(n_trials),
        "timeout_sec": int(timeout_sec) if timeout_sec is not None else None,
        "schedule_mode": str(schedule_mode),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "curriculum_alignment": dict(curriculum_alignment),
        "compare_contract": compare_contract,
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "base_runtime_root": _normalize_path(base_runtime_root),
        "data_root": _normalize_path(data_root),
        "symbols": list(symbols),
        "candidate_file": _normalize_path(normalized_candidate_file) if normalized_candidate_file is not None else "",
        "selection_artifact_path": (
            _normalize_path(normalized_selection_artifact_path)
            if normalized_selection_artifact_path is not None
            else ""
        ),
        "selection_artifact_from_candidate_order": str(selection_artifact_from_candidate_order or ""),
        "compare_baseline_run_id": str(compare_baseline_run_id or ""),
        "compare_baseline_manifest_path": str(compare_baseline_manifest_path or ""),
        "compare_baseline_as_of_date": str(compare_baseline_as_of_date or ""),
        "compare_baseline_source": str(compare_baseline_source or ""),
        "completed_trial_count": int(len(completed_trials)),
        "failed_trial_count": int(len(failed_trials)),
        "pruned_trial_count": int(len(pruned_trials)),
        "best_trial": dict(best_trial_record or {}),
        "best_trial_failure_breakdown": dict((best_trial_record or {}).get("failure_breakdown") or {}),
        "best_objective_trial": dict(best_objective_trial_record or {}),
        "best_trial_selection_reason": str(best_trial_selection_reason),
        "best_params": dict((best_trial_record or {}).get("params_effective") or (best_trial_record or {}).get("params_requested") or {}),
        "best_algo_overrides": dict(
            (best_trial_record or {}).get("algo_overrides_effective")
            or (best_trial_record or {}).get("algo_overrides_requested")
            or {}
        ),
        "best_schedule_overrides": dict(
            (best_trial_record or {}).get("schedule_overrides_effective")
            or (best_trial_record or {}).get("schedule_overrides_requested")
            or {}
        ),
        "best_value": (
            float(best_trial_record["objective_value"])
            if best_trial_record and isinstance(best_trial_record.get("objective_value"), (int, float))
            else None
        ),
        "caught_error": str(caught_error or ""),
        "abort_reason": str(abort_reason or ""),
        "artifact_namespace": _build_research_artifact_namespace(
            scope="optuna_study",
            experiment_root=experiment_root,
            trader_type=str(trader_type),
            study_id=str(study_id),
            as_of_date=str(as_of_date or ""),
        ),
        "trial_failure_breakdown_summary": _summarize_trial_failure_breakdown(list(trial_records)),
        "artifacts": {
            "experiment_root": _normalize_path(experiment_root),
            "study_storage_path": _normalize_path(storage_path),
            "manifest_path": _normalize_path(manifest_path),
            "summary_path": _normalize_path(summary_path),
            "trials_path": _normalize_path(trials_path),
            "history_path": _normalize_path(history_path),
            "last_path": _normalize_path(last_path),
            "report_summary_path": _normalize_path(report_summary_path),
        },
        "trials": list(trial_records),
    }


def _build_manifest_payload_from_summary(
    *,
    summary: dict[str, Any],
    study_id: str,
    trader_type: str,
    direction: str,
    section: str,
    param_target: str,
    allowed_keys: list[str],
    objective_mode: str,
    secondary_acceptance_mode: str,
    normalized_study_tag: str,
    write_last_pointer: bool,
    as_of_date: str,
    window_days: int,
    window_size: int,
    curriculum_alignment: dict[str, Any],
    normalized_candidate_file: Path | None,
    normalized_selection_artifact_path: Path | None,
    selection_artifact_from_candidate_order: str,
    compare_baseline_run_id: str,
    compare_baseline_manifest_path: str,
    compare_baseline_as_of_date: str,
    compare_baseline_source: str,
    storage_path: Path,
    summary_path: Path,
    trials_path: Path,
    history_path: Path,
    last_path: Path,
    report_summary_path: Path,
    caught_abort: str | None,
) -> dict[str, Any]:
    manifest_payload: dict[str, Any] = {
        "schema_version": _MANIFEST_VERSION,
        "status": str(summary["status"]),
        "generated_at_utc": str(summary["generated_at_utc"]),
        "study_id": str(study_id),
        "trader_type": str(trader_type),
        "as_of_date": str(as_of_date or ""),
        "direction": str(direction),
        "param_section": str(section),
        "param_target": str(param_target),
        "allowed_keys": list(allowed_keys),
        "objective_mode": str(objective_mode),
        "secondary_acceptance_mode": str(secondary_acceptance_mode),
        "study_tag": str(normalized_study_tag),
        "write_last_pointer": bool(write_last_pointer),
        "section_seed_trials": list(summary.get("section_seed_trials") or []),
        "optuna_sampler": dict(summary.get("optuna_sampler") or {}),
        "window_days": int(window_days),
        "window_size": int(window_size),
        "curriculum_alignment": dict(curriculum_alignment),
        "compare_contract": dict(summary.get("compare_contract") or {}),
        "candidate_file": _normalize_path(normalized_candidate_file) if normalized_candidate_file is not None else "",
        "selection_artifact_path": (
            _normalize_path(normalized_selection_artifact_path)
            if normalized_selection_artifact_path is not None
            else ""
        ),
        "selection_artifact_from_candidate_order": str(selection_artifact_from_candidate_order or ""),
        "compare_baseline_run_id": str(compare_baseline_run_id or ""),
        "compare_baseline_manifest_path": str(compare_baseline_manifest_path or ""),
        "compare_baseline_as_of_date": str(compare_baseline_as_of_date or ""),
        "compare_baseline_source": str(compare_baseline_source or ""),
        "best_trial": dict(summary.get("best_trial") or {}),
        "best_trial_failure_breakdown": dict(summary.get("best_trial_failure_breakdown") or {}),
        "best_objective_trial": dict(summary.get("best_objective_trial") or {}),
        "best_trial_selection_reason": str(summary.get("best_trial_selection_reason") or ""),
        "best_params": dict(summary.get("best_params") or {}),
        "best_algo_overrides": dict(summary.get("best_algo_overrides") or {}),
        "best_schedule_overrides": dict(summary.get("best_schedule_overrides") or {}),
        "best_value": summary.get("best_value"),
        "abort_reason": str(summary.get("abort_reason") or ""),
        "trial_count": int(len(summary.get("trials") or [])),
        "completed_trial_count": int(summary.get("completed_trial_count") or 0),
        "failed_trial_count": int(summary.get("failed_trial_count") or 0),
        "pruned_trial_count": int(summary.get("pruned_trial_count") or 0),
        "artifact_namespace": dict(summary.get("artifact_namespace") or {}),
        "trial_failure_breakdown_summary": dict(summary.get("trial_failure_breakdown_summary") or {}),
        "study_storage_path": _normalize_path(storage_path),
        "summary_path": _normalize_path(summary_path),
        "trials_path": _normalize_path(trials_path),
        "history_path": _normalize_path(history_path),
        "last_path": _normalize_path(last_path),
        "report_summary_path": _normalize_path(report_summary_path),
        "notes": [
            "research_only",
            "isolated_runtime_root_per_trial",
            "must_not_read_as_formal_training_current",
        ],
    }
    notes = _as_list(manifest_payload.get("notes"))
    if caught_abort is not None:
        notes.append("aborted_by_signal")
    if str(curriculum_alignment.get("status") or "") != "aligned":
        notes.append("curriculum_diverged_from_base_schedule")
    manifest_payload["notes"] = notes
    return manifest_payload


def _extract_objective_snapshot(
    *,
    result: dict[str, Any],
    manifest_path: Path,
    trader_type: str,
    objective_mode: str,
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    manifest = _read_json(manifest_path)
    metrics = _as_dict(manifest.get("metrics"))
    compare = _as_dict(metrics.get("compare"))
    manifest_eval_metrics = _as_dict(metrics.get("eval"))
    promotion_decision = _as_dict(compare.get("promotion_decision"))
    challenger_summary = _resolve_rl_optuna_compare_summary(compare)
    holding_alignment = _resolve_holding_alignment(challenger_summary, trader_type=str(trader_type))
    result_metrics = _as_dict(result.get("metrics"))
    result_eval_metrics = _as_dict(result_metrics.get("eval"))
    eval_metrics = _merge_eval_metrics_prefer_manifest(
        dict(manifest_eval_metrics or {}),
        dict(result_eval_metrics or {}),
    )
    quality_metrics = _resolve_formal_quality_metrics(
        dict(challenger_summary or {}),
        dict(eval_metrics or {}),
    )
    normalized_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    objective_value: Any = None
    objective_source = ""
    objective_components: dict[str, Any] = {}
    if normalized_mode == "formal_anchor_v1":
        objective_value = challenger_summary.get("rolling_20d_profitability_after_fee_p50")
        objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.rolling_20d_profitability_after_fee_p50"
        band_summaries = _as_dict(challenger_summary.get("trader_window_band_eval_summaries"))
        band_20d = _as_dict(band_summaries.get("band_20d"))
        if not isinstance(objective_value, (int, float)):
            objective_value = band_20d.get("profitability_after_fee")
            objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.trader_window_band_eval_summaries.band_20d.profitability_after_fee"
        if not isinstance(objective_value, (int, float)):
            rolling_20d_payload = _as_dict(eval_metrics.get("rolling_20d_profitability_after_fee"))
            objective_value = rolling_20d_payload.get("p50")
            objective_source = "result.metrics.eval.rolling_20d_profitability_after_fee.p50"
        if not isinstance(objective_value, (int, float)):
            rolling_20d_payload = _as_dict(eval_metrics.get("rolling_20d_profitability_after_fee"))
            objective_value = rolling_20d_payload.get("p50")
            objective_source = "result.metrics.eval.rolling_20d_profitability_after_fee.p50"
    elif normalized_mode == "formal_delta_anchor_v1":
        model_gate_breakdown = _as_dict(promotion_decision.get("model_gate_metric_breakdown"))
        model_gate_deltas = _as_dict(model_gate_breakdown.get("deltas"))
        objective_value = model_gate_deltas.get("rolling_20d_profitability_after_fee")
        objective_source = (
            "manifest.metrics.compare.promotion_decision.model_gate_metric_breakdown.deltas."
            "rolling_20d_profitability_after_fee"
        )
        if not isinstance(objective_value, (int, float)):
            raise RuntimeError("formal_delta_anchor_missing")
    elif normalized_mode in {"formal_money_primary_v1", "formal_money_hold_primary_v1"}:
        profitability_after_fee = _safe_float_or_none(quality_metrics.get("profitability_after_fee"))
        recent_profitability_after_fee = _safe_float_or_none(
            challenger_summary.get("recent_profitability_after_fee")
        )
        rolling_20d_profitability_after_fee = _safe_float_or_none(
            quality_metrics.get("rolling_20d_profitability_after_fee")
        )
        risk_adjusted_return = _safe_float_or_none(quality_metrics.get("risk_adjusted_return"))
        max_drawdown = _safe_float_or_none(challenger_summary.get("max_drawdown_mean"))
        friction_penalty, friction_components = _compute_execution_friction_penalty(
            dict(eval_metrics),
            fill_ratio_floor=float(_FORMAL_GATE_MARGIN_V3_FILL_RATIO_FLOOR),
            fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_FILL_RATIO_PENALTY_SCALE),
            blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_BLOCKED_RATIO_PENALTY_SCALE),
            partial_fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_PARTIAL_FILL_RATIO_PENALTY_SCALE),
            lot_blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_LOT_BLOCKED_RATIO_PENALTY_SCALE),
        )
        if profitability_after_fee is None:
            raise RuntimeError("formal_money_primary_after_fee_missing")
        objective_value = float(profitability_after_fee) * _FORMAL_MONEY_PRIMARY_AFTER_FEE_WEIGHT
        recent_component = (
            float(recent_profitability_after_fee) * _FORMAL_MONEY_PRIMARY_RECENT_AFTER_FEE_WEIGHT
            if recent_profitability_after_fee is not None
            else 0.0
        )
        roll20_component = (
            float(rolling_20d_profitability_after_fee) * _FORMAL_MONEY_PRIMARY_ROLL20_WEIGHT
            if rolling_20d_profitability_after_fee is not None
            else 0.0
        )
        rar_component = (
            min(float(risk_adjusted_return), 3.0) * _FORMAL_MONEY_PRIMARY_RAR_WEIGHT
            if risk_adjusted_return is not None
            else 0.0
        )
        drawdown_component = (
            float(max_drawdown) * _FORMAL_MONEY_PRIMARY_DRAWDOWN_WEIGHT
            if max_drawdown is not None
            else 0.0
        )
        holding_penalty = 0.0
        money_holding_penalty_components: dict[str, Any] = {}
        if normalized_mode == "formal_money_hold_primary_v1":
            holding_penalty, money_holding_penalty_components = _resolve_holding_alignment_penalty(
                dict(holding_alignment)
            )
        objective_value += recent_component
        objective_value += roll20_component
        objective_value += rar_component
        objective_value += drawdown_component
        objective_value -= float(friction_penalty)
        objective_value -= float(holding_penalty)
        objective_source = (
            "profitability_after_fee_primary_with_recent_roll20_rar_drawdown_and_execution_penalty"
            + (
                "_with_holding_penalty"
                if normalized_mode == "formal_money_hold_primary_v1"
                else ""
            )
        )
        objective_components = {
            "profitability_after_fee": profitability_after_fee,
            "profitability_after_fee_component": float(profitability_after_fee)
            * _FORMAL_MONEY_PRIMARY_AFTER_FEE_WEIGHT,
            "recent_profitability_after_fee": recent_profitability_after_fee,
            "recent_component": float(recent_component),
            "rolling_20d_profitability_after_fee": rolling_20d_profitability_after_fee,
            "rolling_20d_metric_semantics": str(
                quality_metrics.get("rolling_20d_metric_semantics") or "recent_40d_rolling_20d_after_fee_p50"
            ),
            "rolling_20d_recent_horizon_window_days": quality_metrics.get(
                "rolling_20d_recent_horizon_window_days"
            ),
            "roll20_component": float(roll20_component),
            "risk_adjusted_return": risk_adjusted_return,
            "rar_component": float(rar_component),
            "max_drawdown": max_drawdown,
            "drawdown_component": float(drawdown_component),
            "execution_friction": dict(friction_components),
            "execution_friction_penalty": float(friction_penalty),
        }
        if money_holding_penalty_components:
            objective_components["holding_alignment"] = dict(money_holding_penalty_components)
    elif normalized_mode == "formal_model_gate_margin_v1":
        model_gate_breakdown = _as_dict(promotion_decision.get("model_gate_metric_breakdown"))
        model_thresholds = _as_dict(model_gate_breakdown.get("thresholds"))
        model_score = _safe_float_or_none(promotion_decision.get("model_gate_score"))
        model_threshold = float(model_thresholds.get("challenger_total_score_min") or 60.0)
        model_margin = float(model_score - model_threshold) if model_score is not None else None
        model_delta = _safe_float_or_none(promotion_decision.get("model_gate_score_delta"))
        hard_failures = _as_list(model_gate_breakdown.get("hard_failures"))
        friction_penalty, friction_components = _compute_execution_friction_penalty(
            dict(eval_metrics),
            fill_ratio_floor=float(_FORMAL_GATE_MARGIN_V3_FILL_RATIO_FLOOR),
            fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_FILL_RATIO_PENALTY_SCALE),
            blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_BLOCKED_RATIO_PENALTY_SCALE),
            partial_fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_PARTIAL_FILL_RATIO_PENALTY_SCALE),
            lot_blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_LOT_BLOCKED_RATIO_PENALTY_SCALE),
        )
        holding_penalty = 0.0
        holding_status = str(holding_alignment.get("status") or "")
        holding_gap_days = _holding_alignment_gap_days(dict(holding_alignment))
        if holding_status != "aligned":
            if holding_gap_days != float("inf"):
                holding_penalty = float(holding_gap_days) * _FORMAL_GATE_MARGIN_HOLDING_GAP_PENALTY_PER_DAY
            else:
                holding_penalty = float(_FORMAL_GATE_MARGIN_HOLDING_UNKNOWN_PENALTY)
        model_holding_penalty_components = {
            "status": holding_status,
            "gap_days": None if holding_gap_days == float("inf") else float(holding_gap_days),
            "penalty": float(holding_penalty),
        }
        if model_margin is not None:
            objective_value = float(model_margin) * _FORMAL_MODEL_GATE_MARGIN_SCORE_WEIGHT
            if model_delta is not None:
                objective_value += float(model_delta) * _FORMAL_MODEL_GATE_MARGIN_DELTA_WEIGHT
            if hard_failures:
                objective_value -= float(len(hard_failures)) * _FORMAL_GATE_MARGIN_HARD_FAILURE_PENALTY
            objective_value -= float(friction_penalty)
            objective_value -= float(holding_penalty)
            objective_source = "promotion_decision.model_gate_score_only_with_execution_and_holding_penalty"
            objective_components = {
                "model_margin": model_margin,
                "model_gate_score": model_score,
                "model_threshold": model_threshold,
                "model_gate_score_delta": model_delta,
                "hard_failures": list(hard_failures),
                "execution_friction": dict(friction_components),
                "quality_metrics": dict(quality_metrics),
                "holding_alignment": dict(model_holding_penalty_components),
            }
    elif normalized_mode in {
        "formal_gate_margin_v1",
        "formal_gate_margin_hold_v1",
        "formal_gate_margin_hold_quality_v2",
        "formal_gate_margin_hold_quality_v3",
    }:
        model_gate_breakdown = _as_dict(promotion_decision.get("model_gate_metric_breakdown"))
        model_thresholds = _as_dict(model_gate_breakdown.get("thresholds"))
        model_score = _safe_float_or_none(promotion_decision.get("model_gate_score"))
        model_threshold = float(model_thresholds.get("challenger_total_score_min") or 60.0)
        model_margin = (
            float(model_score - model_threshold)
            if model_score is not None
            else None
        )
        model_delta = _safe_float_or_none(promotion_decision.get("model_gate_score_delta"))
        hard_failures = _as_list(model_gate_breakdown.get("hard_failures"))
        if normalized_mode == "formal_gate_margin_hold_quality_v2":
            friction_penalty, friction_components = _compute_execution_friction_penalty(
                dict(eval_metrics),
                fill_ratio_floor=float(_FORMAL_GATE_MARGIN_V2_FILL_RATIO_FLOOR),
                fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V2_FILL_RATIO_PENALTY_SCALE),
                blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V2_BLOCKED_RATIO_PENALTY_SCALE),
            )
        elif normalized_mode == "formal_gate_margin_hold_quality_v3":
            friction_penalty, friction_components = _compute_execution_friction_penalty(
                dict(eval_metrics),
                fill_ratio_floor=float(_FORMAL_GATE_MARGIN_V3_FILL_RATIO_FLOOR),
                fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_FILL_RATIO_PENALTY_SCALE),
                blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_BLOCKED_RATIO_PENALTY_SCALE),
                partial_fill_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_PARTIAL_FILL_RATIO_PENALTY_SCALE),
                lot_blocked_ratio_penalty_scale=float(_FORMAL_GATE_MARGIN_V3_LOT_BLOCKED_RATIO_PENALTY_SCALE),
            )
        else:
            friction_penalty, friction_components = _compute_execution_friction_penalty(dict(eval_metrics))
        holding_penalty = 0.0
        gate_holding_penalty_components: dict[str, Any] = {}
        if normalized_mode in {
            "formal_gate_margin_hold_v1",
            "formal_gate_margin_hold_quality_v2",
            "formal_gate_margin_hold_quality_v3",
        }:
            holding_status = str(holding_alignment.get("status") or "")
            holding_gap_days = _holding_alignment_gap_days(dict(holding_alignment))
            if holding_status != "aligned":
                if holding_gap_days != float("inf"):
                    holding_penalty = (
                        float(holding_gap_days) * _FORMAL_GATE_MARGIN_HOLDING_GAP_PENALTY_PER_DAY
                    )
                else:
                    holding_penalty = float(_FORMAL_GATE_MARGIN_HOLDING_UNKNOWN_PENALTY)
            gate_holding_penalty_components = {
                "status": holding_status,
                "gap_days": None if holding_gap_days == float("inf") else float(holding_gap_days),
                "penalty": float(holding_penalty),
            }
        quality_penalty = 0.0
        quality_penalty_components: dict[str, Any] = {}
        if normalized_mode in {"formal_gate_margin_hold_quality_v2", "formal_gate_margin_hold_quality_v3"}:
            recent_profitability = _safe_float_or_none(quality_metrics.get("rolling_20d_profitability_after_fee"))
            profitability_after_fee = _safe_float_or_none(quality_metrics.get("profitability_after_fee"))
            risk_adjusted_return = _safe_float_or_none(quality_metrics.get("risk_adjusted_return"))
            recent_profitability_floor = (
                _FORMAL_GATE_MARGIN_V3_RECENT_PROFITABILITY_FLOOR
                if normalized_mode == "formal_gate_margin_hold_quality_v3"
                else _FORMAL_GATE_MARGIN_V2_RECENT_PROFITABILITY_FLOOR
            )
            recent_penalty_scale = (
                _FORMAL_GATE_MARGIN_V3_RECENT_SHORTFALL_PENALTY_SCALE
                if normalized_mode == "formal_gate_margin_hold_quality_v3"
                else _FORMAL_GATE_MARGIN_V2_RECENT_SHORTFALL_PENALTY_SCALE
            )
            after_fee_floor = (
                _FORMAL_GATE_MARGIN_V3_AFTER_FEE_FLOOR
                if normalized_mode == "formal_gate_margin_hold_quality_v3"
                else _FORMAL_GATE_MARGIN_V2_AFTER_FEE_FLOOR
            )
            after_fee_penalty_scale = (
                _FORMAL_GATE_MARGIN_V3_AFTER_FEE_PENALTY_SCALE
                if normalized_mode == "formal_gate_margin_hold_quality_v3"
                else _FORMAL_GATE_MARGIN_V2_AFTER_FEE_PENALTY_SCALE
            )
            negative_rar_penalty_scale = (
                _FORMAL_GATE_MARGIN_V3_NEGATIVE_RAR_PENALTY_SCALE
                if normalized_mode == "formal_gate_margin_hold_quality_v3"
                else _FORMAL_GATE_MARGIN_V2_NEGATIVE_RAR_PENALTY_SCALE
            )
            recent_shortfall_penalty = (
                float((recent_profitability_floor - recent_profitability) * recent_penalty_scale)
                if recent_profitability is not None and recent_profitability < recent_profitability_floor
                else 0.0
            )
            after_fee_penalty = (
                float((after_fee_floor - profitability_after_fee) * after_fee_penalty_scale)
                if profitability_after_fee is not None and profitability_after_fee < after_fee_floor
                else 0.0
            )
            negative_rar_penalty = (
                float(abs(risk_adjusted_return) * negative_rar_penalty_scale)
                if risk_adjusted_return is not None and risk_adjusted_return < 0.0
                else 0.0
            )
            quality_penalty = float(recent_shortfall_penalty + after_fee_penalty + negative_rar_penalty)
            quality_penalty_components = {
                "rolling_20d_profitability_after_fee": recent_profitability,
                "profitability_after_fee": profitability_after_fee,
                "risk_adjusted_return": risk_adjusted_return,
                "rolling_20d_shortfall_penalty": float(recent_shortfall_penalty),
                "profitability_after_fee_penalty": float(after_fee_penalty),
                "negative_risk_adjusted_return_penalty": float(negative_rar_penalty),
                "total_penalty": float(quality_penalty),
                "recent_profitability_floor": float(recent_profitability_floor),
                "profitability_after_fee_floor": float(after_fee_floor),
            }
        if model_margin is not None:
            objective_value = float(model_margin) * _FORMAL_GATE_MARGIN_MODEL_WEIGHT
            if model_delta is not None:
                objective_value += float(model_delta) * _FORMAL_GATE_MARGIN_MODEL_DELTA_WEIGHT
            if hard_failures:
                objective_value -= float(len(hard_failures)) * _FORMAL_GATE_MARGIN_HARD_FAILURE_PENALTY
            objective_value -= float(friction_penalty)
            objective_value -= float(holding_penalty)
            objective_value -= float(quality_penalty)
            objective_source = (
                "promotion_decision.model_gate_score_only"
                + {
                    "formal_gate_margin_v1": "_with_friction_penalty",
                    "formal_gate_margin_hold_v1": "_with_friction_and_holding_penalty",
                    "formal_gate_margin_hold_quality_v2": "_with_friction_holding_and_absolute_quality_penalty",
                    "formal_gate_margin_hold_quality_v3": "_with_execution_holding_and_absolute_quality_penalty",
                }[normalized_mode]
            )
            objective_components = {
                "model_margin": model_margin,
                "model_gate_score": model_score,
                "model_threshold": model_threshold,
                "model_gate_score_delta": model_delta,
                "hard_failures": list(hard_failures),
                "execution_friction": dict(friction_components),
                "quality_metrics": dict(quality_metrics),
            }
            if gate_holding_penalty_components:
                objective_components["holding_alignment"] = dict(gate_holding_penalty_components)
            if quality_penalty_components:
                objective_components["formal_quality"] = dict(quality_penalty_components)
        if not isinstance(objective_value, (int, float)):
            objective_value = promotion_decision.get("model_gate_score_delta")
            objective_source = "manifest.metrics.compare.promotion_decision.model_gate_score_delta"
    elif normalized_mode == "legacy_compare_score_v1":
        objective_value = compare.get("challenger_score")
        objective_source = "manifest.metrics.compare.challenger_score"
    else:
        raise ValueError(f"unsupported_objective_mode:{objective_mode}")
    if normalized_mode == "formal_delta_anchor_v1" and not isinstance(objective_value, (int, float)):
        raise RuntimeError("formal_delta_anchor_missing")
    if normalized_mode == "formal_model_gate_margin_v1" and not isinstance(objective_value, (int, float)):
        raise RuntimeError("formal_model_gate_margin_missing")
    if not isinstance(objective_value, (int, float)):
        objective_value = compare.get("challenger_score")
        objective_source = "manifest.metrics.compare.challenger_score"
    if not isinstance(objective_value, (int, float)):
        objective_value = challenger_summary.get("profitability_mean")
        objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.profitability_mean"
    if not isinstance(objective_value, (int, float)):
        objective_value = eval_metrics.get("profitability_mean")
        objective_source = "result.metrics.eval.profitability_mean"
    if not isinstance(objective_value, (int, float)):
        raise RuntimeError("objective_metric_missing")

    meta = _as_dict(manifest.get("metadata"))
    quality_gate = _as_dict(metrics.get("quality_gate"))
    evidence_gate = _as_dict(metrics.get("evidence_gate"))
    algo_overrides_effective = _as_dict(meta.get("algo_overrides_effective"))
    drawdown_guard = _resolve_drawdown_guard(
        promotion_decision=dict(promotion_decision or {}),
        challenger_summary=dict(challenger_summary or {}),
        meta=dict(meta or {}),
    )
    normalized_secondary_acceptance_mode = (
        str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower()
        or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    )
    secondary_acceptance = _resolve_secondary_acceptance(
        secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
        holding_alignment=dict(holding_alignment),
        drawdown_guard=dict(drawdown_guard),
        quality_metrics=dict(quality_metrics),
    )
    hard_prune = _resolve_compare_ready_precheck_hard_prune(
        dict(compare),
        quality_metrics=dict(quality_metrics),
        holding_alignment=dict(holding_alignment),
        eval_metrics=dict(eval_metrics or {}),
        objective_mode=str(normalized_mode),
        secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
    )
    if not hard_prune:
        hard_prune = _resolve_formal_after_fee_hard_prune(
        dict(quality_metrics),
        objective_mode=str(normalized_mode),
        secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
        )
    return {
        "objective_value": float(objective_value),
        "objective_source": str(objective_source),
        "objective_mode": normalized_mode,
        "secondary_acceptance_mode": normalized_secondary_acceptance_mode,
        "param_target": str(meta.get("optuna_param_target") or _PARAM_TARGET_ALGO_OVERRIDES),
        "quality_gate_passed": bool(quality_gate.get("passed")),
        "evidence_gate_passed": bool(evidence_gate.get("passed")),
        "algo_overrides_effective": dict(algo_overrides_effective),
        "schedule_overrides_effective": _extract_schedule_overrides_effective(dict(meta or {})),
        "training_mode": str(meta.get("training_mode") or ""),
        "manifest_metrics_compare": dict(compare),
        "result_eval_metrics": dict(eval_metrics),
        "quality_metrics": dict(quality_metrics),
        "holding_alignment": holding_alignment,
        "drawdown_guard": drawdown_guard,
        "secondary_acceptance": secondary_acceptance,
        "hard_prune": hard_prune,
        "objective_components": dict(objective_components),
    }


def _resolve_completed_selection_artifact_path(
    *,
    result: dict[str, Any],
    manifest_path: Path,
) -> Path | None:
    """Return the selection artifact the completed runtime actually consumed."""
    try:
        manifest = _read_json(manifest_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        manifest = {}
    metadata = _as_dict(manifest.get("metadata"))
    selection = _as_dict(manifest.get("selection"))
    raw_paths = (
        result.get("selection_artifact_path"),
        metadata.get("selection_artifact_path"),
        selection.get("selection_artifact_path"),
    )
    for raw_path in raw_paths:
        text = str(raw_path or "").strip()
        if text.startswith("/app/"):
            text = text[len("/app/") :]
        path = Path(text)
        if not path.is_absolute():
            path = _REPO_ROOT / path
        if path.is_file():
            return path.resolve()
    return None


def run_optuna_research_once(
    *,
    config_path: Path,
    base_runtime_root: Path,
    data_root: Path,
    trader_type: str,
    section: str,
    allowed_keys: list[str],
    n_trials: int,
    timeout_sec: int | None,
    schedule_mode: str,
    stage1_timesteps: int,
    stage2_timesteps: int,
    eval_episodes: int,
    as_of_date: str,
    window_days: int,
    window_size: int,
    initial_balance: float,
    max_broad_symbols: int,
    max_fine_symbols: int,
    base_seed: int,
    symbols: list[str],
    candidate_file: Path | None = None,
    selection_artifact_path: Path | None = None,
    selection_artifact_from_candidate_order: str = "",
    compare_baseline_run_id: str = "",
    compare_baseline_manifest_path: str = "",
    compare_baseline_as_of_date: str = "",
    compare_baseline_source: str = "",
    objective_mode: str = _DEFAULT_OBJECTIVE_MODE,
    secondary_acceptance_mode: str = _DEFAULT_SECONDARY_ACCEPTANCE_MODE,
    abort_reason: str = "",
    study_tag: str = "",
    write_last_pointer: bool = True,
    extra_metadata: dict[str, Any] | None = None,
    market_env_judge: object | None = None,
) -> dict[str, Any]:
    config_payload = _load_optuna_config(config_path)
    param_target = _resolve_param_target(
        config_payload=config_payload,
        section=section,
        param_target_algo_overrides=_PARAM_TARGET_ALGO_OVERRIDES,
        supported_param_targets=_SUPPORTED_PARAM_TARGETS,
    )
    allowed_keys = _resolve_allowed_keys_for_section(
        config_payload=config_payload,
        section=section,
        allowed_keys=allowed_keys,
        param_target=param_target,
        param_target_schedule_overrides=_PARAM_TARGET_SCHEDULE_OVERRIDES,
        default_allowed_keys=_DEFAULT_ALLOWED_KEYS,
        schedule_override_allowed_keys=_SCHEDULE_OVERRIDE_ALLOWED_KEYS,
    )
    param_specs = _resolve_param_specs(
        config_payload=config_payload,
        section=section,
        allowed_keys=allowed_keys,
        param_target=param_target,
        param_target_schedule_overrides=_PARAM_TARGET_SCHEDULE_OVERRIDES,
        schedule_override_allowed_keys=_SCHEDULE_OVERRIDE_ALLOWED_KEYS,
    )
    section_seed_trials = _resolve_section_seed_trials(
        config_payload=config_payload,
        section=section,
        param_specs=param_specs,
        param_target=param_target,
    )
    direction = str((config_payload.get("hpo_settings") or {}).get("direction") or "maximize").strip().lower()
    if direction not in {"maximize", "minimize"}:
        raise ValueError(f"unsupported_direction:{direction}")
    normalized_objective_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    normalized_secondary_acceptance_mode = (
        str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower()
        or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    )
    normalized_candidate_file = candidate_file.resolve() if candidate_file is not None else None
    normalized_selection_artifact_path = (
        selection_artifact_path.resolve() if selection_artifact_path is not None else None
    )
    normalized_selection_artifact_from_candidate_order = str(selection_artifact_from_candidate_order or "").strip()
    _validate_formal_currentcg_pool_size(
        schedule_mode=str(schedule_mode),
        selection_artifact_from_candidate_order=normalized_selection_artifact_from_candidate_order,
        max_broad_symbols=int(max_broad_symbols),
        max_fine_symbols=int(max_fine_symbols),
    )
    normalized_compare_baseline_run_id = str(compare_baseline_run_id or "").strip()
    normalized_compare_baseline_manifest_path = str(compare_baseline_manifest_path or "").strip()
    normalized_compare_baseline_as_of_date = str(compare_baseline_as_of_date or "").strip()
    normalized_compare_baseline_source = str(compare_baseline_source or "").strip()
    normalized_as_of_date = _resolve_research_as_of_date(
        requested_as_of_date=str(as_of_date or "").strip(),
        base_runtime_root=base_runtime_root,
    )
    if normalized_candidate_file is not None and not normalized_candidate_file.exists():
        raise FileNotFoundError(f"candidate_file_not_found:{normalized_candidate_file.as_posix()}")
    if normalized_selection_artifact_path is not None and not normalized_selection_artifact_path.exists():
        raise FileNotFoundError(
            f"selection_artifact_path_not_found:{normalized_selection_artifact_path.as_posix()}"
        )
    if normalized_compare_baseline_manifest_path and not Path(normalized_compare_baseline_manifest_path).exists():
        raise FileNotFoundError(
            f"compare_baseline_manifest_path_not_found:{normalized_compare_baseline_manifest_path}"
        )
    schedule_defaults = _load_trader_schedule_defaults(
        training_schedule_path=_TRAINING_SCHEDULE_PATH,
        trader_type=str(trader_type),
    )
    if param_target == _PARAM_TARGET_SCHEDULE_OVERRIDES:
        # This research runner always forces scratch-only training by setting
        # disable_incumbent_continue=True in per-trial metadata below, so the
        # continue_* knobs do not change runtime behavior here. Also, when the
        # action space is fixed to continuous_target_position, buy_step_ratio
        # and seat_target_position_buckets are metadata only and should not be
        # treated as search axes.
        inert_keys = _resolve_inert_schedule_override_keys(
            param_specs=param_specs,
            schedule_defaults=schedule_defaults,
        )
        allowed_keys = [key for key in allowed_keys if str(key) not in inert_keys]
        param_specs = {
            str(key): value
            for key, value in param_specs.items()
            if str(key) not in inert_keys
        }
    curriculum_alignment = _build_curriculum_alignment(
        trader_type=str(trader_type),
        schedule_defaults=dict(schedule_defaults),
        requested_window_days=int(window_days),
        requested_window_size=int(window_size),
        schedule_mode=str(schedule_mode),
    )

    study_ts = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    normalized_study_tag = _normalize_study_tag(study_tag)
    study_prefix = f"optuna_{str(trader_type).strip().lower()}"
    if normalized_study_tag:
        study_prefix = f"{study_prefix}_{normalized_study_tag}"
    study_id = f"{study_prefix}_{study_ts}"
    optuna_root = _build_optuna_research_root(base_runtime_root)
    experiment_root = _build_optuna_study_root(base_runtime_root=base_runtime_root, study_id=study_id)
    report_root = _REPO_ROOT / "reports" / "research" / "optuna" / study_id
    storage_path = experiment_root / "study.sqlite3"
    trials_path = experiment_root / "trials.json"
    summary_path = experiment_root / "summary.json"
    manifest_path = experiment_root / "manifest.json"
    study_key = experiment_root.name
    history_path = optuna_root / "history" / f"{study_key}.json"
    last_path = optuna_root / "optuna_research_last.json"
    report_summary_path = report_root / "summary.json"
    normalized_abort_reason = _normalize_abort_reason(abort_reason)
    abort_status = _derive_abort_status(normalized_abort_reason)

    # Optuna 的 sqlite storage 会在 create_study 时立刻打开文件；
    # 先建 experiment_root，避免首轮 smoke 因父目录不存在而直接失败。
    experiment_root.mkdir(parents=True, exist_ok=True)

    optuna = _load_optuna_module()
    sampler_seed = int(base_seed)
    sampler_namespace = getattr(optuna, "samplers", None)
    tpe_sampler_factory = getattr(sampler_namespace, "TPESampler", None)
    sampler = tpe_sampler_factory(seed=sampler_seed) if callable(tpe_sampler_factory) else None
    sampler_metadata = {
        "name": "TPESampler" if sampler is not None else "default_sampler",
        "seed": sampler_seed if sampler is not None else None,
    }
    storage_uri = f"sqlite:///{storage_path.resolve().as_posix()}"
    create_study_kwargs: dict[str, object] = {
        "study_name": study_id,
        "direction": direction,
        "storage": storage_uri,
        "load_if_exists": False,
    }
    if sampler is not None:
        create_study_kwargs["sampler"] = sampler
    study = optuna.create_study(
        **create_study_kwargs,
    )
    set_user_attr = getattr(study, "set_user_attr", None)
    if callable(set_user_attr):
        set_user_attr("optuna_sampler", str(sampler_metadata["name"]))
        if sampler_metadata["seed"] is not None:
            set_user_attr("optuna_sampler_seed", sampler_seed)
    enqueue_trial = getattr(study, "enqueue_trial", None)
    if callable(enqueue_trial):
        for seed_params in section_seed_trials:
            enqueue_trial(dict(seed_params))

    trial_records: list[dict[str, Any]] = []

    def _write_running_artifacts(*, status: str, caught_error: str = "") -> None:
        summary = _build_running_summary_payload(
            study_id=str(study_id),
            trader_type=str(trader_type),
            direction=str(direction),
            section=str(section),
            param_target=str(param_target),
            allowed_keys=list(param_specs.keys()),
            objective_mode=str(normalized_objective_mode),
            secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
            normalized_study_tag=str(normalized_study_tag),
            write_last_pointer=bool(write_last_pointer),
            section_seed_trials=list(section_seed_trials),
            n_trials=int(n_trials),
            timeout_sec=timeout_sec,
            schedule_mode=str(schedule_mode),
            as_of_date=str(normalized_as_of_date),
            window_days=int(window_days),
            window_size=int(window_size),
            curriculum_alignment=dict(curriculum_alignment),
            stage1_timesteps=int(stage1_timesteps),
            stage2_timesteps=int(stage2_timesteps),
            eval_episodes=int(eval_episodes),
            base_runtime_root=base_runtime_root,
            data_root=data_root,
            symbols=list(symbols),
            normalized_candidate_file=normalized_candidate_file,
            normalized_selection_artifact_path=normalized_selection_artifact_path,
            selection_artifact_from_candidate_order=normalized_selection_artifact_from_candidate_order,
            compare_baseline_run_id=normalized_compare_baseline_run_id,
            compare_baseline_manifest_path=normalized_compare_baseline_manifest_path,
            compare_baseline_as_of_date=normalized_compare_baseline_as_of_date,
            compare_baseline_source=normalized_compare_baseline_source,
            experiment_root=experiment_root,
            storage_path=storage_path,
            manifest_path=manifest_path,
            summary_path=summary_path,
            trials_path=trials_path,
            history_path=history_path,
            last_path=last_path,
            report_summary_path=report_summary_path,
            trial_records=list(trial_records),
            status=str(status),
            caught_error=str(caught_error or ""),
            abort_reason=str(normalized_abort_reason or ""),
        )
        summary["optuna_sampler"] = dict(sampler_metadata)
        manifest_payload = _build_manifest_payload_from_summary(
            summary=summary,
            study_id=str(study_id),
            trader_type=str(trader_type),
            direction=str(direction),
            section=str(section),
            param_target=str(param_target),
            allowed_keys=list(param_specs.keys()),
            objective_mode=str(normalized_objective_mode),
            secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
            normalized_study_tag=str(normalized_study_tag),
            write_last_pointer=bool(write_last_pointer),
            as_of_date=str(normalized_as_of_date),
            window_days=int(window_days),
            window_size=int(window_size),
            curriculum_alignment=dict(curriculum_alignment),
            normalized_candidate_file=normalized_candidate_file,
            normalized_selection_artifact_path=normalized_selection_artifact_path,
            selection_artifact_from_candidate_order=normalized_selection_artifact_from_candidate_order,
            compare_baseline_run_id=normalized_compare_baseline_run_id,
            compare_baseline_manifest_path=normalized_compare_baseline_manifest_path,
            compare_baseline_as_of_date=normalized_compare_baseline_as_of_date,
            compare_baseline_source=normalized_compare_baseline_source,
            storage_path=storage_path,
            summary_path=summary_path,
            trials_path=trials_path,
            history_path=history_path,
            last_path=last_path,
            report_summary_path=report_summary_path,
            caught_abort=None,
        )
        _write_json(trials_path, list(trial_records))
        _write_json(summary_path, summary)
        _write_json(manifest_path, manifest_payload)
        _write_json(report_summary_path, summary)

    def _objective(trial: _OptunaTrialLike) -> float:
        sampled_params = {
            key: _suggest_value(trial, key, spec)
            for key, spec in param_specs.items()
        }
        if param_target == _PARAM_TARGET_SCHEDULE_OVERRIDES:
            sampled_params = _normalize_schedule_override_sampled_params(sampled_params)
        algo_overrides = dict(sampled_params) if param_target == _PARAM_TARGET_ALGO_OVERRIDES else {}
        schedule_overrides = dict(sampled_params) if param_target == _PARAM_TARGET_SCHEDULE_OVERRIDES else {}
        trial_runtime_root = _build_trial_runtime_root(experiment_root, int(getattr(trial, "number", 0) or 0))
        trial_runtime_root.mkdir(parents=True, exist_ok=True)

        copied_candidate_path: str | None
        candidate_source_path: str | None = ""
        candidate_source_kind = ""
        if normalized_candidate_file is not None:
            copied_candidate_path = _copy_explicit_candidate_file(
                candidate_file=normalized_candidate_file,
                trial_runtime_root=trial_runtime_root,
            )
            candidate_source_path = str(normalized_candidate_file.resolve().as_posix())
            candidate_source_kind = "explicit"
        else:
            (
                copied_candidate_path,
                candidate_source_path,
                candidate_source_kind,
            ) = _copy_base_candidate_file(
                base_runtime_root=base_runtime_root,
                trial_runtime_root=trial_runtime_root,
                as_of_date=str(normalized_as_of_date),
            )
        seeded_registry_paths = _seed_trial_runtime_registry_files(
            base_runtime_root=base_runtime_root,
            trial_runtime_root=trial_runtime_root,
        )
        if symbols:
            copied_candidate_path = _write_candidate_symbols_file(
                trial_runtime_root=trial_runtime_root,
                trader_type=trader_type,
                symbols=symbols,
            )
            candidate_source_path = str(Path(str(copied_candidate_path)).resolve().as_posix())
            candidate_source_kind = "symbols_override"
        effective_selection_artifact_path = normalized_selection_artifact_path
        if (
            effective_selection_artifact_path is None
            and normalized_selection_artifact_from_candidate_order
            and copied_candidate_path
        ):
            effective_selection_artifact_path = _materialize_candidate_order_selection_artifact(
                candidate_file=Path(str(copied_candidate_path)),
                trader_type=str(trader_type),
                experiment_root=trial_runtime_root,
                mode=str(normalized_selection_artifact_from_candidate_order),
            ).resolve()

        meta = dict(schedule_defaults)
        meta.setdefault("schedule_source", "training_schedule.json")
        meta.setdefault("training_schedule_trigger_source", "optuna_research_runner")
        meta.update(dict(extra_metadata or {}))
        meta.update(dict(schedule_overrides))
        meta.update(
            {
                "runtime_dir": str(trial_runtime_root),
                "model_artifact_store_base_dir": str((trial_runtime_root / "model_artifacts").as_posix()),
                "model_artifact_store_instance_name": (
                    f"optuna_research:{str(study_id)}:t{int(getattr(trial, 'number', 0) or 0):03d}"
                ),
                "data_root": str(data_root),
                "schedule_mode": str(schedule_mode),
                # A formal-current trial must preserve its requested observation
                # contract even though Optuna artifacts remain research-only.
                "formal_observation_contract_required": (
                    str(schedule_mode).strip().lower() == "formal"
                ),
                "registry_write_enabled": False,
                "disable_incumbent_resolution": True,
                "disable_incumbent_continue": True,
                "training_release_lane": "research_only",
                "optimization_lane": "algo_tune",
                "optimization_pack_id": f"optuna__{trader_type}__{section}_v1",
                "stage1_timesteps": int(stage1_timesteps),
                "stage2_timesteps": int(stage2_timesteps),
                "eval_episodes": int(eval_episodes),
                "as_of_date": str(normalized_as_of_date),
                "window_size": int(window_size),
                "initial_balance": float(initial_balance),
                "max_broad_symbols": int(max_broad_symbols),
                "max_fine_symbols": int(max_fine_symbols),
                # Discovery compares parameter choices, so every trial must
                # hold the training seed constant. Independent seeds belong
                # to the later formal two-seed challenger confirmation.
                "seed": int(base_seed),
                "algo_overrides": dict(algo_overrides),
                "optuna_study_id": str(study_id),
                "optuna_trial_number": int(getattr(trial, "number", 0) or 0),
                "optuna_param_section": str(section),
                "optuna_param_target": str(param_target),
                "optuna_allowed_keys": list(param_specs.keys()),
                "optuna_schedule_overrides_requested": dict(schedule_overrides),
                "candidate_symbols_file_copied": str(copied_candidate_path or ""),
                "candidate_symbols_file_source": str(candidate_source_path or ""),
                "candidate_symbols_file_source_kind": str(candidate_source_kind or ""),
                "selection_artifact_path": (
                    str(effective_selection_artifact_path.as_posix())
                    if effective_selection_artifact_path is not None
                    else ""
                ),
                "selection_artifact_from_candidate_order": str(normalized_selection_artifact_from_candidate_order),
                "compare_baseline_run_id": str(normalized_compare_baseline_run_id),
                "compare_baseline_manifest_path": str(normalized_compare_baseline_manifest_path),
                "compare_baseline_as_of_date": str(normalized_compare_baseline_as_of_date),
                "compare_baseline_source": str(normalized_compare_baseline_source),
                "seeded_incumbent_registry_path": str(
                    seeded_registry_paths.get("trader_rl_incumbent_registry.json") or ""
                ),
                "seeded_bootstrap_incumbent_registry_path": str(
                    seeded_registry_paths.get("trader_rl_bootstrap_incumbent_registry.json") or ""
                ),
            }
        )
        formal_snapshot_binding = _build_formal_current_selector_snapshot_binding(
            schedule_mode=str(schedule_mode),
            candidate_file=(Path(str(copied_candidate_path)) if copied_candidate_path else None),
            as_of_date=str(normalized_as_of_date),
            source_snapshot_root=(
                Path(str(candidate_source_path)).parent
                if candidate_source_path and normalized_candidate_file is not None
                else None
            ),
        )
        if formal_snapshot_binding:
            meta["candidate_snapshot_path"] = str(
                formal_snapshot_binding["candidate_snapshot_path"]
            )
            meta["candidate_snapshot_as_of_date"] = str(normalized_as_of_date)
            meta["expected_candidate_stock_selector_version_id"] = str(
                formal_snapshot_binding["expected_stock_selector_version_id"]
            )
            meta["formal_candidate_snapshot_binding"] = dict(formal_snapshot_binding)
        if symbols:
            meta["universe_symbols"] = list(symbols)

        training_job_kwargs: dict[str, object] = {
            "trader_type": str(trader_type),
            "window_days": int(window_days),
            "as_of_date": (str(normalized_as_of_date) or None),
            "trigger_source": "optuna_research_runner",
            "extra_metadata": meta,
        }
        if market_env_judge is not None:
            training_job_kwargs["market_env_judge"] = market_env_judge
        result = run_scheduled_trader_rl_training_job(
            **training_job_kwargs,
        )
        if not bool(result.get("success")):
            trial_records.append(
                {
                    "trial_number": int(getattr(trial, "number", 0) or 0),
                    "status": "failed",
                    "param_target": str(param_target),
                    "params": dict(sampled_params),
                    "algo_overrides_requested": dict(algo_overrides),
                    "schedule_overrides_requested": dict(schedule_overrides),
                    "error": str(result.get("error") or "training_failed"),
                    "runtime_dir": _normalize_path(trial_runtime_root),
                    "artifact_namespace": _build_research_artifact_namespace(
                        scope="optuna_trial",
                        experiment_root=experiment_root,
                        trader_type=str(trader_type),
                        study_id=str(study_id),
                        trial_number=int(getattr(trial, "number", 0) or 0),
                        runtime_dir=_normalize_path(trial_runtime_root),
                        as_of_date=str(normalized_as_of_date),
                    ),
                    "compare_contract": _build_compare_contract(
                        as_of_date=str(normalized_as_of_date),
                        compare_baseline_run_id=str(normalized_compare_baseline_run_id),
                        compare_baseline_manifest_path=str(normalized_compare_baseline_manifest_path),
                        compare_baseline_as_of_date=str(normalized_compare_baseline_as_of_date),
                        compare_baseline_source=str(normalized_compare_baseline_source),
                    ),
                    "failure_breakdown": _build_runtime_failure_breakdown(
                        error=str(result.get("error") or "training_failed"),
                        stage="training_job_failed",
                    ),
                }
            )
            _write_running_artifacts(status="running", caught_error=str(result.get("error") or "training_failed"))
            raise RuntimeError(str(result.get("error") or "training_failed"))

        training_manifest_path = Path(str(result.get("manifest_path") or ""))
        try:
            snapshot = _extract_objective_snapshot(
                result=result,
                manifest_path=training_manifest_path,
                trader_type=str(trader_type),
                objective_mode=str(normalized_objective_mode),
                secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
            )
        except Exception as exc:
            trial_records.append(
                {
                    "trial_number": int(getattr(trial, "number", 0) or 0),
                    "status": "failed",
                    "param_target": str(param_target),
                    "params": dict(sampled_params),
                    "algo_overrides_requested": dict(algo_overrides),
                    "schedule_overrides_requested": dict(schedule_overrides),
                    "error": str(exc),
                    "training_run_id": str(result.get("run_id") or ""),
                    "training_manifest_path": str(result.get("manifest_path") or ""),
                    "training_history_path": str(result.get("history_path") or ""),
                    "runtime_dir": _normalize_path(trial_runtime_root),
                    "artifact_namespace": _build_research_artifact_namespace(
                        scope="optuna_trial",
                        experiment_root=experiment_root,
                        trader_type=str(trader_type),
                        study_id=str(study_id),
                        trial_number=int(getattr(trial, "number", 0) or 0),
                        runtime_dir=_normalize_path(trial_runtime_root),
                        training_run_id=str(result.get("run_id") or ""),
                        as_of_date=str(normalized_as_of_date),
                    ),
                    "compare_contract": _build_compare_contract(
                        as_of_date=str(normalized_as_of_date),
                        compare_baseline_run_id=str(normalized_compare_baseline_run_id),
                        compare_baseline_manifest_path=str(normalized_compare_baseline_manifest_path),
                        compare_baseline_as_of_date=str(normalized_compare_baseline_as_of_date),
                        compare_baseline_source=str(normalized_compare_baseline_source),
                    ),
                    "failure_breakdown": _build_runtime_failure_breakdown(
                        error=str(exc),
                        stage="objective_snapshot_extract_failed",
                    ),
                }
            )
            _write_running_artifacts(status="running", caught_error=str(exc))
            raise
        completed_selection_artifact_path = _resolve_completed_selection_artifact_path(
            result=result,
            manifest_path=training_manifest_path,
        )
        selection_artifact_for_record = (
            completed_selection_artifact_path
            if completed_selection_artifact_path is not None
            else effective_selection_artifact_path
        )
        quality_metrics = _as_dict(snapshot.get("quality_metrics"))
        hard_prune_snapshot = _as_dict(snapshot.get("hard_prune"))
        secondary_acceptance_snapshot = _as_dict(snapshot.get("secondary_acceptance"))
        holding_alignment_snapshot = _as_dict(snapshot.get("holding_alignment"))
        drawdown_guard_snapshot = _as_dict(snapshot.get("drawdown_guard"))
        schedule_overrides_effective = _as_dict(snapshot.get("schedule_overrides_effective"))
        algo_overrides_effective = _as_dict(snapshot.get("algo_overrides_effective"))
        objective_components = _as_dict(snapshot.get("objective_components"))
        failure_breakdown = _build_trial_failure_breakdown(
            hard_prune=hard_prune_snapshot,
            secondary_acceptance=secondary_acceptance_snapshot,
            holding_alignment=holding_alignment_snapshot,
            drawdown_guard=drawdown_guard_snapshot,
            quality_metrics=dict(quality_metrics),
            quality_gate_passed=bool(snapshot.get("quality_gate_passed")),
            evidence_gate_passed=bool(snapshot.get("evidence_gate_passed")),
        )
        trial_record = {
            "trial_number": int(getattr(trial, "number", 0) or 0),
            "status": "completed",
            "param_target": str(snapshot.get("param_target") or param_target),
            "params_requested": dict(sampled_params),
            "params_effective": (
                dict(schedule_overrides_effective)
                if str(snapshot.get("param_target") or param_target) == _PARAM_TARGET_SCHEDULE_OVERRIDES
                else dict(algo_overrides_effective)
            ),
            "algo_overrides_requested": dict(algo_overrides),
            "algo_overrides_effective": dict(algo_overrides_effective),
            "schedule_overrides_requested": dict(schedule_overrides),
            "schedule_overrides_effective": dict(schedule_overrides_effective),
            "objective_value": float(snapshot["objective_value"]),
            "objective_source": str(snapshot["objective_source"]),
            "objective_mode": str(snapshot.get("objective_mode") or normalized_objective_mode),
            "secondary_acceptance_mode": str(snapshot.get("secondary_acceptance_mode") or normalized_secondary_acceptance_mode),
            "quality_gate_passed": bool(snapshot.get("quality_gate_passed")),
            "evidence_gate_passed": bool(snapshot.get("evidence_gate_passed")),
            "training_mode": str(snapshot.get("training_mode") or ""),
            "training_run_id": str(result.get("run_id") or ""),
            "training_manifest_path": str(result.get("manifest_path") or ""),
            "training_history_path": str(result.get("history_path") or ""),
            "selection_artifact_path": (
                str(selection_artifact_for_record.as_posix())
                if selection_artifact_for_record is not None
                else ""
            ),
            "quality_metrics": dict(quality_metrics),
            "holding_alignment": dict(holding_alignment_snapshot),
            "drawdown_guard": dict(drawdown_guard_snapshot),
            "secondary_acceptance": dict(secondary_acceptance_snapshot),
            "objective_components": dict(objective_components),
            "runtime_dir": _normalize_path(trial_runtime_root),
            "artifact_namespace": _build_research_artifact_namespace(
                scope="optuna_trial",
                experiment_root=experiment_root,
                trader_type=str(trader_type),
                study_id=str(study_id),
                trial_number=int(getattr(trial, "number", 0) or 0),
                runtime_dir=_normalize_path(trial_runtime_root),
                training_run_id=str(result.get("run_id") or ""),
                as_of_date=str(normalized_as_of_date),
            ),
            "compare_contract": _build_compare_contract(
                as_of_date=str(normalized_as_of_date),
                compare_baseline_run_id=str(normalized_compare_baseline_run_id),
                compare_baseline_manifest_path=str(normalized_compare_baseline_manifest_path),
                compare_baseline_as_of_date=str(normalized_compare_baseline_as_of_date),
                compare_baseline_source=str(normalized_compare_baseline_source),
            ),
            "failure_breakdown": failure_breakdown,
        }
        hard_prune = snapshot.get("hard_prune") if isinstance(snapshot.get("hard_prune"), dict) else {}
        if hard_prune:
            trial_record["status"] = "pruned"
            trial_record["hard_prune"] = dict(hard_prune)
            trial_record["prune_reason"] = str(hard_prune.get("reason") or "formal_quality_hard_pruned")
            trial_records.append(trial_record)
            _write_running_artifacts(status="running")
            trial_pruned_exc = getattr(getattr(optuna, "exceptions", None), "TrialPruned", None)
            if trial_pruned_exc is None:
                raise RuntimeError("optuna_trial_pruned_unavailable")
            raise trial_pruned_exc(str(trial_record["prune_reason"]))
        trial_records.append(trial_record)
        _write_running_artifacts(status="running")
        return float(snapshot["objective_value"])

    optimize_kwargs: dict[str, Any] = {"n_trials": int(n_trials)}
    if timeout_sec is not None and int(timeout_sec) > 0:
        optimize_kwargs["timeout"] = int(timeout_sec)
    caught_error: str | None = None
    caught_abort: str | None = None
    previous_handlers = _install_abort_signal_handlers(abort_reason=normalized_abort_reason)
    try:
        study.optimize(_objective, **optimize_kwargs)
    except _OptunaResearchAbort as exc:  # pragma: no cover - signal-driven stop still needs summary artifacts
        caught_abort = str(exc)
        caught_error = str(exc)
        stopped_at_utc = _utc_now_iso()
        _mark_running_trials_pruned(storage_path=storage_path, completed_at_utc=stopped_at_utc)
        _mark_latest_runtime_artifacts_aborted(
            experiment_root=experiment_root,
            abort_status=abort_status,
            abort_reason=normalized_abort_reason or "signal_stop",
            stopped_at_utc=stopped_at_utc,
        )
    except Exception as exc:  # pragma: no cover - we still summarize partial results below
        caught_error = str(exc)
    finally:
        _restore_abort_signal_handlers(previous_handlers)

    trial_records = _backfill_terminal_optuna_trials(
        trial_records=list(trial_records),
        study=study,
        param_target=str(param_target),
        experiment_root=experiment_root,
        trader_type=str(trader_type),
        study_id=str(study_id),
        as_of_date=str(normalized_as_of_date),
    )

    summary = _build_running_summary_payload(
        study_id=str(study_id),
        trader_type=str(trader_type),
        direction=str(direction),
        section=str(section),
        param_target=str(param_target),
        allowed_keys=list(param_specs.keys()),
        objective_mode=str(normalized_objective_mode),
        secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
        normalized_study_tag=str(normalized_study_tag),
        write_last_pointer=bool(write_last_pointer),
        section_seed_trials=list(section_seed_trials),
        n_trials=int(n_trials),
        timeout_sec=timeout_sec,
        schedule_mode=str(schedule_mode),
        as_of_date=str(normalized_as_of_date),
        window_days=int(window_days),
        window_size=int(window_size),
        curriculum_alignment=dict(curriculum_alignment),
        stage1_timesteps=int(stage1_timesteps),
        stage2_timesteps=int(stage2_timesteps),
        eval_episodes=int(eval_episodes),
        base_runtime_root=base_runtime_root,
        data_root=data_root,
        symbols=list(symbols),
        normalized_candidate_file=normalized_candidate_file,
        normalized_selection_artifact_path=normalized_selection_artifact_path,
        selection_artifact_from_candidate_order=normalized_selection_artifact_from_candidate_order,
        compare_baseline_run_id=normalized_compare_baseline_run_id,
        compare_baseline_manifest_path=normalized_compare_baseline_manifest_path,
        compare_baseline_as_of_date=normalized_compare_baseline_as_of_date,
        compare_baseline_source=normalized_compare_baseline_source,
        experiment_root=experiment_root,
        storage_path=storage_path,
        manifest_path=manifest_path,
        summary_path=summary_path,
        trials_path=trials_path,
        history_path=history_path,
        last_path=last_path,
        report_summary_path=report_summary_path,
        trial_records=list(trial_records),
        status=(
            abort_status
            if caught_abort is not None
            else ("completed" if trial_records else "failed")
        ),
        caught_error=str(caught_error or ""),
        abort_reason=str(normalized_abort_reason or ""),
    )
    summary["optuna_sampler"] = dict(sampler_metadata)

    manifest_payload = _build_manifest_payload_from_summary(
        summary=summary,
        study_id=str(study_id),
        trader_type=str(trader_type),
        direction=str(direction),
        section=str(section),
        param_target=str(param_target),
        allowed_keys=list(param_specs.keys()),
        objective_mode=str(normalized_objective_mode),
        secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
        normalized_study_tag=str(normalized_study_tag),
        write_last_pointer=bool(write_last_pointer),
        as_of_date=str(normalized_as_of_date),
        window_days=int(window_days),
        window_size=int(window_size),
        curriculum_alignment=dict(curriculum_alignment),
        normalized_candidate_file=normalized_candidate_file,
        normalized_selection_artifact_path=normalized_selection_artifact_path,
        selection_artifact_from_candidate_order=normalized_selection_artifact_from_candidate_order,
        compare_baseline_run_id=normalized_compare_baseline_run_id,
        compare_baseline_manifest_path=normalized_compare_baseline_manifest_path,
        compare_baseline_as_of_date=normalized_compare_baseline_as_of_date,
        compare_baseline_source=normalized_compare_baseline_source,
        storage_path=storage_path,
        summary_path=summary_path,
        trials_path=trials_path,
        history_path=history_path,
        last_path=last_path,
        report_summary_path=report_summary_path,
        caught_abort=caught_abort,
    )

    _write_json(trials_path, list(trial_records))
    _write_json(summary_path, summary)
    _write_json(manifest_path, manifest_payload)
    _write_json(report_summary_path, summary)
    _write_json(history_path, summary)
    if bool(write_last_pointer) and caught_abort is None:
        _write_json(last_path, summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="运行 Optuna research-only 参数搜索（当前只接 PPO 训练域参数）")
    parser.add_argument("--trader-type", default="stable", help="目标 trader，默认 stable")
    parser.add_argument(
        "--optuna-config",
        default=str((_REPO_ROOT / "config" / "optuna_research_config.json").as_posix()),
        help="默认读取 config/optuna_research_config.json",
    )
    parser.add_argument("--param-section", default="ppo_train_config", help="当前默认 ppo_train_config")
    parser.add_argument("--allowed-keys", default="learning_rate,batch_size,n_epochs", help="默认只开放训练域 learning_rate,batch_size,n_epochs")
    parser.add_argument("--n-trials", type=int, default=3, help="默认跑 3 个 research-only trial")
    parser.add_argument("--timeout-sec", type=int, default=0, help="可选 study timeout，0 表示不限制")
    parser.add_argument("--runtime-root", default=str((_REPO_ROOT / "runtime_data").as_posix()), help="基础 runtime root；research 产物写到其 research/optuna/s_<study_hash> 下")
    parser.add_argument("--data-root", default=str((_REPO_ROOT / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol").as_posix()), help="默认读取本地 stock_daily/symbol SSOT")
    parser.add_argument("--window-days", type=int, default=80, help="训练窗口天数；默认贴近当前正式课程 base window")
    parser.add_argument("--stage1-timesteps", type=int, default=24, help="smoke/research 默认 stage1 步数")
    parser.add_argument("--stage2-timesteps", type=int, default=12, help="smoke/research 默认 stage2 步数")
    parser.add_argument("--eval-episodes", type=int, default=1, help="smoke/research 默认 eval episodes")
    parser.add_argument("--as-of-date", default="", help="可选：显式训练窗口 as_of_date")
    parser.add_argument("--window-size", type=int, default=20, help="训练窗口 size")
    parser.add_argument("--initial-balance", type=float, default=200000.0, help="默认隔离研究态初始资金")
    parser.add_argument("--max-broad-symbols", type=int, default=2, help="默认 research smoke 只跑极小 broad 池")
    parser.add_argument("--max-fine-symbols", type=int, default=2, help="默认 research smoke 只跑极小 fine 池")
    parser.add_argument("--seed", type=int, default=123, help="trial 基础 seed")
    parser.add_argument("--schedule-mode", default="smoke", help="当前推荐 smoke")
    parser.add_argument(
        "--objective-mode",
        default=_DEFAULT_OBJECTIVE_MODE,
        help=(
            "research-only objective 口径；默认 formal_money_primary_v1，先按真钱 after-fee "
            "排序，再用 recent/rolling20/RAR/drawdown/execution 做辅助；formal_model_gate_margin_v1 "
            "可显式用于贴近正式 model gate score margin 的研究排序；formal_gate_margin_v1 已收口为 "
            "legacy 别名，同样只按 model gate margin 排序并叠加执行摩擦；formal_gate_margin_hold_v1 会进一步把 "
            "holding gap 计入排序；formal_gate_margin_hold_quality_v2 会再把 recent/after-fee/RAR 的"
            "绝对质量短板前置扣分；formal_gate_margin_hold_quality_v3 会继续把 partial_fill / "
            "lot_size_blocked 前置进执行摩擦排序；"
            "formal_money_hold_primary_v1 会在同样口径上继续把 holding mismatch 前置进排序"
        ),
    )
    parser.add_argument(
        "--secondary-acceptance-mode",
        default=_DEFAULT_SECONDARY_ACCEPTANCE_MODE,
        help=(
            "research-only 二级验收口径；当前默认 formal_quality_guard_v2_wide_v1，也支持 "
            "holding_drawdown_guard_v1 / holding_band_guard_v1 作为 legacy 风格验收，或 "
            "formal_quality_guard_v1 / "
            "formal_quality_guard_v2 / formal_quality_guard_v2_wide_v1 把 recent/after-fee/fill_ratio/lot_blocked "
            "前置为研究预筛，holding 仅保留软警告"
        ),
    )
    parser.add_argument("--abort-reason", default="", help="可选：收到 SIGTERM/SIGINT 时写入的中止原因，例如 wall_clock_redesign")
    parser.add_argument("--study-tag", default="", help="可选 study tag；会写入 study_id，方便隔离正式研究目录")
    parser.add_argument("--skip-last-pointer", action="store_true", help="只写本次 study 目录与 history，不覆盖 research/optuna/optuna_research_last.json")
    parser.add_argument("--symbols", default="", help="可选逗号分隔 symbols；会写入隔离 candidate_symbols_by_trader.json")
    parser.add_argument("--candidate-file", default="", help="可选：显式指定 candidate_symbols_by_trader.json；用于复用 candidate_history / candidate_shadow 快照")
    parser.add_argument("--selection-artifact-path", default="", help="可选：显式指定 selection_symbols.json；用于复用完整 broad/holdout/fine 选择结果")
    parser.add_argument(
        "--selection-artifact-from-candidate-order",
        default="",
        help="可选：按 candidate 顺序自动物化 fixed selection artifact；当前支持 top24top48_holdout4_currentcg_v1",
    )
    parser.add_argument("--compare-baseline-run-id", default="", help="可选：显式 compare baseline run_id；用于 same-window incumbent 公平对照")
    parser.add_argument("--compare-baseline-manifest-path", default="", help="可选：显式 compare baseline manifest 路径")
    parser.add_argument("--compare-baseline-as-of-date", default="", help="可选：显式 compare baseline as_of_date")
    parser.add_argument("--compare-baseline-source", default="", help="可选：显式 compare baseline source，例如 selection_reuse_control")
    parser.add_argument("--extra-metadata-json", default="", help="可选：额外 metadata JSON 文件，会 merge 到 trial metadata")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    if int(args.n_trials) < 1:
        parser.error("--n-trials must be >= 1; use JSON parsing or config validation commands for no-train checks")

    market_env_judge = _bootstrap_research_runtime_dependencies()

    symbols = [str(item).strip() for item in str(args.symbols or "").split(",") if str(item).strip()]
    summary = run_optuna_research_once(
        config_path=Path(str(args.optuna_config)).resolve(),
        base_runtime_root=Path(str(args.runtime_root)).resolve(),
        data_root=Path(str(args.data_root)).resolve(),
        trader_type=str(args.trader_type).strip().lower() or "stable",
        section=str(args.param_section).strip(),
        allowed_keys=_normalize_allowed_keys(_DEFAULT_ALLOWED_KEYS, args.allowed_keys),
        n_trials=int(args.n_trials),
        timeout_sec=(int(args.timeout_sec) if int(args.timeout_sec) > 0 else None),
        schedule_mode=str(args.schedule_mode).strip().lower() or "smoke",
        stage1_timesteps=max(1, int(args.stage1_timesteps)),
        stage2_timesteps=max(1, int(args.stage2_timesteps)),
        eval_episodes=max(1, int(args.eval_episodes)),
        as_of_date=str(args.as_of_date or "").strip(),
        window_days=max(1, int(args.window_days)),
        window_size=max(2, int(args.window_size)),
        initial_balance=float(args.initial_balance),
        max_broad_symbols=max(1, int(args.max_broad_symbols)),
        max_fine_symbols=max(1, int(args.max_fine_symbols)),
        base_seed=int(args.seed),
        symbols=symbols,
        candidate_file=(Path(str(args.candidate_file)).resolve() if str(args.candidate_file or "").strip() else None),
        selection_artifact_path=(
            Path(str(args.selection_artifact_path)).resolve()
            if str(args.selection_artifact_path or "").strip()
            else None
        ),
        selection_artifact_from_candidate_order=str(args.selection_artifact_from_candidate_order or "").strip(),
        compare_baseline_run_id=str(args.compare_baseline_run_id or "").strip(),
        compare_baseline_manifest_path=str(args.compare_baseline_manifest_path or "").strip(),
        compare_baseline_as_of_date=str(args.compare_baseline_as_of_date or "").strip(),
        compare_baseline_source=str(args.compare_baseline_source or "").strip(),
        objective_mode=str(args.objective_mode).strip() or _DEFAULT_OBJECTIVE_MODE,
        secondary_acceptance_mode=(
            str(args.secondary_acceptance_mode).strip() or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
        ),
        abort_reason=str(args.abort_reason or ""),
        study_tag=str(args.study_tag or ""),
        write_last_pointer=not bool(args.skip_last_pointer),
        extra_metadata=_parse_extra_metadata(str(args.extra_metadata_json)),
        market_env_judge=market_env_judge,
    )
    if args.json:
        sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(f"status: {summary.get('status')}\n")
        sys.stdout.write(f"study_id: {summary.get('study_id')}\n")
        sys.stdout.write(f"best_value: {summary.get('best_value')}\n")
        sys.stdout.write(f"best_params: {json.dumps(summary.get('best_params') or {}, ensure_ascii=False)}\n")
        sys.stdout.write(
            "summary_path: "
            f"{((summary.get('artifacts') or {}).get('summary_path') if isinstance(summary.get('artifacts'), dict) else '')}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
