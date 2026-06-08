#!/usr/bin/env python3
"""
文件路径：tools/run_optuna_research_once.py
文件名：run_optuna_research_once.py
文件职责：
- 以 research-only 方式运行 Optuna 参数搜索，当前只接 `config/optuna_research_config.json::param_space.ppo_train_config`；
- 每个 trial 复用现有 RL smoke 训练入口，但把运行态隔离到 `runtime_data/experiments/optuna/...`；
- 产出 summary / trials / manifest / history / last，供新人或新 AI 复核，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import signal
import sqlite3
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from zservices.training.rl_training_runtime import run_scheduled_trader_rl_training_job

_MANIFEST_VERSION = "optuna_research_manifest_v1"
_DEFAULT_ALLOWED_KEYS = ("learning_rate", "batch_size", "n_epochs")
_DEFAULT_OBJECTIVE_MODE = "formal_delta_anchor_v1"
_DEFAULT_SECONDARY_ACCEPTANCE_MODE = "holding_drawdown_guard_v1"
_PARAM_TARGET_ALGO_OVERRIDES = "algo_overrides"
_PARAM_TARGET_SCHEDULE_OVERRIDES = "schedule_overrides"
_SUPPORTED_PARAM_TARGETS = {
    _PARAM_TARGET_ALGO_OVERRIDES,
    _PARAM_TARGET_SCHEDULE_OVERRIDES,
}
_SCHEDULE_OVERRIDE_ALLOWED_KEYS = (
    "turnover_penalty_coef",
    "invalid_action_penalty",
    "preferred_holding_count_min",
    "preferred_holding_count_max",
    "holding_count_penalty_coef",
    "risk_pressure_reward_scale",
)
_SECONDARY_HOLDING_GAP_PENALTY_PER_DAY = 0.001
_SECONDARY_DRAWDOWN_FAILED_PENALTY = 0.05
_SECONDARY_DRAWDOWN_MISSING_PENALTY = 0.10
_TRAINING_SCHEDULE_PATH = _REPO_ROOT / "config" / "training_schedule.json"
_RL_PRIMARY_STYLE_BAND_BY_TRADER = {
    "stable": "band_20d",
    "trend": "band_20d",
    "opportunistic": "band_10d",
    "explorer": "band_20d",
}
_RL_STYLE_BAND_RANGES = {
    "band_10d": (8, 12),
    "band_20d": (18, 22),
    "band_60d": (55, 65),
}
_ABORT_STATUS_DEFAULT = "aborted"


class _OptunaResearchAbort(RuntimeError):
    """内部用：把 SIGTERM/SIGINT 转成可收口的 research-only 中止。"""


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_abort_reason(raw: str | None) -> str:
    text = re.sub(r"[^a-z0-9_.-]+", "_", str(raw or "").strip().lower()).strip("._-")
    return text


def _derive_abort_status(abort_reason: str | None) -> str:
    normalized = _normalize_abort_reason(abort_reason)
    return f"aborted_{normalized}" if normalized else _ABORT_STATUS_DEFAULT


def _install_abort_signal_handlers(*, abort_reason: str) -> tuple[Any, Any]:
    status = _derive_abort_status(abort_reason)

    def _handler(signum: int, _frame: Any) -> None:
        signame = signal.Signals(signum).name if signum in signal.Signals._value2member_map_ else str(signum)
        raise _OptunaResearchAbort(f"{status}:{signame}")

    prev_term = signal.getsignal(signal.SIGTERM)
    prev_int = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)
    return prev_term, prev_int


def _restore_abort_signal_handlers(previous: tuple[Any, Any]) -> None:
    prev_term, prev_int = previous
    signal.signal(signal.SIGTERM, prev_term)
    signal.signal(signal.SIGINT, prev_int)


def _mark_running_trials_pruned(*, storage_path: Path, completed_at_utc: str) -> None:
    if not storage_path.exists():
        return
    conn = sqlite3.connect(str(storage_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "update trials set state='PRUNED', datetime_complete=? where state='RUNNING'",
            (completed_at_utc,),
        )
        conn.commit()
    finally:
        conn.close()


def _mark_latest_runtime_artifacts_aborted(
    *,
    experiment_root: Path,
    abort_status: str,
    abort_reason: str,
    stopped_at_utc: str,
) -> None:
    progress_files = sorted(experiment_root.glob("trial_runtime/trial_*/tmp/rl_training_progress/*.json"))
    if progress_files:
        latest_progress = max(progress_files, key=lambda path: path.stat().st_mtime)
        payload = _read_json(latest_progress)
        if isinstance(payload, dict):
            payload["status"] = abort_status
            payload["stop_reason"] = abort_reason
            payload["stopped_at_utc"] = stopped_at_utc
            _write_json(latest_progress, payload)
    manifest_files = sorted(experiment_root.glob("trial_runtime/trial_*/training_runs/*/manifest.json"))
    if manifest_files:
        latest_manifest = max(manifest_files, key=lambda path: path.stat().st_mtime)
        payload = _read_json(latest_manifest)
        if isinstance(payload, dict) and str(payload.get("status") or "").strip().lower() == "running":
            payload["status"] = abort_status
            payload["finished_at_utc"] = stopped_at_utc
            payload["stop_reason"] = abort_reason
            _write_json(latest_manifest, payload)


def _load_optuna_module() -> Any:
    try:
        return importlib.import_module("optuna")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "optuna_not_installed: 当前环境缺少 optuna；先安装 requirements.txt 中的 optuna>=3.0.0 再运行本工具。"
        ) from exc


def _load_optuna_config(config_path: Path) -> dict[str, Any]:
    payload = _read_json(config_path)
    if not isinstance(payload, dict):
        raise ValueError("hpo_config_must_be_json_object")
    return payload


def _load_trader_schedule_defaults(*, trader_type: str) -> dict[str, Any]:
    try:
        payload = _read_json(_TRAINING_SCHEDULE_PATH)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return {}
    trader_key = str(trader_type or "").strip()
    node = payload.get(trader_key) if isinstance(payload, dict) else None
    if not isinstance(node, dict):
        return {}
    return dict(node)


def _normalize_study_tag(raw: str | None) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return ""
    return re.sub(r"[^a-z0-9_.-]+", "_", text).strip("._")


def _normalize_allowed_keys(raw: str | None) -> list[str]:
    if not str(raw or "").strip():
        return list(_DEFAULT_ALLOWED_KEYS)
    out: list[str] = []
    for token in str(raw or "").split(","):
        key = str(token or "").strip()
        if key and key not in out:
            out.append(key)
    return out


def _resolve_param_specs(
    config_payload: dict[str, Any],
    *,
    section: str,
    allowed_keys: list[str],
    param_target: str = _PARAM_TARGET_ALGO_OVERRIDES,
) -> dict[str, dict[str, Any]]:
    param_space = config_payload.get("param_space") if isinstance(config_payload.get("param_space"), dict) else {}
    section_payload = param_space.get(section) if isinstance(param_space.get(section), dict) else {}
    if not section_payload:
        raise ValueError(f"missing_param_space_section:{section}")
    if str(param_target) == _PARAM_TARGET_SCHEDULE_OVERRIDES:
        invalid_schedule_keys = [key for key in allowed_keys if key not in _SCHEDULE_OVERRIDE_ALLOWED_KEYS]
        if invalid_schedule_keys:
            raise ValueError(f"unsupported_schedule_override_keys:{','.join(invalid_schedule_keys)}")
    specs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for key in allowed_keys:
        node = section_payload.get(key)
        if not isinstance(node, dict):
            missing.append(key)
            continue
        specs[str(key)] = dict(node)
    if missing:
        raise ValueError(f"missing_allowed_param_specs:{','.join(missing)}")
    return specs


def _resolve_param_target(config_payload: dict[str, Any], *, section: str) -> str:
    section_targets = config_payload.get("section_targets") if isinstance(config_payload.get("section_targets"), dict) else {}
    raw_target = str(section_targets.get(section) or _PARAM_TARGET_ALGO_OVERRIDES).strip().lower()
    if raw_target not in _SUPPORTED_PARAM_TARGETS:
        raise ValueError(f"unsupported_param_target:{section}:{raw_target}")
    return raw_target


def _suggest_value(trial: Any, name: str, spec: dict[str, Any]) -> Any:
    kind = str(spec.get("type") or "").strip().lower()
    if kind == "int":
        low = int(spec["low"])
        high = int(spec["high"])
        step = int(spec.get("step") or 1)
        return int(trial.suggest_int(name, low, high, step=step))
    if kind == "float":
        low = float(spec["low"])
        high = float(spec["high"])
        log = bool(spec.get("log", False))
        step = spec.get("step")
        if step is None:
            return float(trial.suggest_float(name, low, high, log=log))
        return float(trial.suggest_float(name, low, high, step=float(step), log=log))
    if kind == "categorical":
        values = list(spec.get("values") or [])
        if not values:
            raise ValueError(f"categorical_values_required:{name}")
        return trial.suggest_categorical(name, values)
    raise ValueError(f"unsupported_param_type:{name}:{kind}")


def _copy_base_candidate_file(*, base_runtime_root: Path, trial_runtime_root: Path) -> str | None:
    source = base_runtime_root / "candidate_symbols_by_trader.json"
    if not source.exists():
        return None
    dest = trial_runtime_root / "candidate_symbols_by_trader.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    return _normalize_path(dest)


def _write_candidate_symbols_file(
    *,
    trial_runtime_root: Path,
    trader_type: str,
    symbols: list[str],
) -> str:
    dest = trial_runtime_root / "candidate_symbols_by_trader.json"
    payload = {
        "candidate_symbols_by_trader": {
            str(trader_type): list(symbols),
        }
    }
    _write_json(dest, payload)
    return _normalize_path(dest)


def _seed_trial_runtime_registry_files(*, base_runtime_root: Path, trial_runtime_root: Path) -> dict[str, str]:
    copied: dict[str, str] = {}
    for filename in ("trader_rl_incumbent_registry.json", "trader_rl_bootstrap_incumbent_registry.json"):
        source = base_runtime_root / filename
        if not source.exists():
            continue
        dest = trial_runtime_root / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        copied[str(filename)] = _normalize_path(dest)
    return copied


def _build_trial_runtime_root(experiment_root: Path, trial_number: int) -> Path:
    return experiment_root / "trial_runtime" / f"trial_{int(trial_number):03d}"


def _resolve_rl_optuna_compare_summary(compare: dict[str, Any]) -> dict[str, Any]:
    promotion = compare.get("promotion_decision") if isinstance(compare.get("promotion_decision"), dict) else {}
    challenger_summary = (
        promotion.get("challenger_compare_summary")
        if isinstance(promotion.get("challenger_compare_summary"), dict)
        else {}
    )
    if challenger_summary:
        return dict(challenger_summary)
    legacy_summary = compare.get("challenger_summary") if isinstance(compare.get("challenger_summary"), dict) else {}
    return dict(legacy_summary)


def _resolve_rolling_20d_metric(summary: dict[str, Any], *, prefer_p50: bool) -> tuple[float | None, str]:
    if prefer_p50:
        p50 = summary.get("rolling_20d_profitability_after_fee_p50")
        if isinstance(p50, (int, float)):
            return float(p50), "rolling_20d_profitability_after_fee_p50"
    rolling_payload = (
        summary.get("rolling_20d_profitability_after_fee")
        if isinstance(summary.get("rolling_20d_profitability_after_fee"), dict)
        else {}
    )
    mean = rolling_payload.get("mean") if isinstance(rolling_payload, dict) else None
    if not isinstance(mean, (int, float)):
        mean = summary.get("rolling_20d_profitability_after_fee_mean")
    if isinstance(mean, (int, float)):
        return float(mean), "rolling_20d_profitability_after_fee_mean"
    if not prefer_p50:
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
    holding_days = compare_summary.get("position_holding_days") if isinstance(compare_summary.get("position_holding_days"), dict) else {}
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
    model_gate_breakdown = (
        promotion_decision.get("model_gate_metric_breakdown")
        if isinstance(promotion_decision.get("model_gate_metric_breakdown"), dict)
        else {}
    )
    model_gate = (
        model_gate_breakdown.get("max_drawdown_gate")
        if isinstance(model_gate_breakdown.get("max_drawdown_gate"), dict)
        else {}
    )
    if isinstance(model_gate, dict) and "passed" in model_gate:
        return {
            "available": True,
            "accepted": bool(model_gate.get("passed")),
            "status": "passed" if bool(model_gate.get("passed")) else "failed",
            "reason": str(model_gate.get("reason") or ("drawdown_gate_passed" if bool(model_gate.get("passed")) else "drawdown_gate_failed")),
            "source": "promotion_decision.model_gate_metric_breakdown.max_drawdown_gate",
            "details": dict(model_gate),
        }

    incumbent_summary = (
        promotion_decision.get("incumbent_compare_summary")
        if isinstance(promotion_decision.get("incumbent_compare_summary"), dict)
        else {}
    )
    challenger_drawdown = challenger_summary.get("max_drawdown_mean")
    incumbent_drawdown = incumbent_summary.get("max_drawdown_mean")
    if not isinstance(challenger_drawdown, (int, float)) or not isinstance(incumbent_drawdown, (int, float)):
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


def _extract_schedule_overrides_effective(meta: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in _SCHEDULE_OVERRIDE_ALLOWED_KEYS:
        value = meta.get(key)
        if value is None:
            continue
        out[str(key)] = value
    return out


def _secondary_acceptance_proxy_score(trial_record: dict[str, Any]) -> float:
    objective_value = float(trial_record.get("objective_value") or 0.0)
    secondary_acceptance = (
        trial_record.get("secondary_acceptance")
        if isinstance(trial_record.get("secondary_acceptance"), dict)
        else {}
    )
    if bool(secondary_acceptance.get("accepted")):
        return objective_value
    holding_alignment = (
        secondary_acceptance.get("holding_alignment")
        if isinstance(secondary_acceptance.get("holding_alignment"), dict)
        else {}
    )
    holding_gap_days = _holding_alignment_gap_days(dict(holding_alignment))
    holding_penalty = (
        float(holding_gap_days) * float(_SECONDARY_HOLDING_GAP_PENALTY_PER_DAY)
        if holding_gap_days != float("inf")
        else float(_SECONDARY_DRAWDOWN_MISSING_PENALTY)
    )
    drawdown_guard = (
        secondary_acceptance.get("drawdown_guard")
        if isinstance(secondary_acceptance.get("drawdown_guard"), dict)
        else {}
    )
    if bool(drawdown_guard.get("accepted")):
        drawdown_penalty = 0.0
    elif bool(drawdown_guard.get("available")):
        drawdown_penalty = float(_SECONDARY_DRAWDOWN_FAILED_PENALTY)
    else:
        drawdown_penalty = float(_SECONDARY_DRAWDOWN_MISSING_PENALTY)
    return float(objective_value) - holding_penalty - drawdown_penalty


def _extract_objective_snapshot(
    *,
    result: dict[str, Any],
    manifest_path: Path,
    trader_type: str,
    objective_mode: str,
    secondary_acceptance_mode: str,
) -> dict[str, Any]:
    manifest = _read_json(manifest_path)
    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    compare = metrics.get("compare") if isinstance(metrics.get("compare"), dict) else {}
    promotion_decision = (
        compare.get("promotion_decision") if isinstance(compare.get("promotion_decision"), dict) else {}
    )
    challenger_summary = _resolve_rl_optuna_compare_summary(compare)
    incumbent_summary = (
        promotion_decision.get("incumbent_compare_summary")
        if isinstance(promotion_decision.get("incumbent_compare_summary"), dict)
        else {}
    )
    eval_metrics = (result.get("metrics") or {}).get("eval") if isinstance((result.get("metrics") or {}).get("eval"), dict) else {}
    normalized_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    objective_value: Any = None
    objective_source = ""
    if normalized_mode == "formal_anchor_v1":
        objective_value = challenger_summary.get("rolling_20d_profitability_after_fee_p50")
        objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.rolling_20d_profitability_after_fee_p50"
        if not isinstance(objective_value, (int, float)):
            objective_value = challenger_summary.get("rolling_20d_profitability_after_fee_mean")
            objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.rolling_20d_profitability_after_fee_mean"
        band_summaries = (
            challenger_summary.get("trader_window_band_eval_summaries")
            if isinstance(challenger_summary.get("trader_window_band_eval_summaries"), dict)
            else {}
        )
        band_20d = band_summaries.get("band_20d") if isinstance(band_summaries, dict) and isinstance(band_summaries.get("band_20d"), dict) else {}
        if not isinstance(objective_value, (int, float)):
            objective_value = band_20d.get("profitability_after_fee")
            objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.trader_window_band_eval_summaries.band_20d.profitability_after_fee"
        if not isinstance(objective_value, (int, float)):
            rolling_20d_payload = (
                eval_metrics.get("rolling_20d_profitability_after_fee")
                if isinstance(eval_metrics.get("rolling_20d_profitability_after_fee"), dict)
                else {}
            )
            objective_value = rolling_20d_payload.get("p50")
            objective_source = "result.metrics.eval.rolling_20d_profitability_after_fee.p50"
        if not isinstance(objective_value, (int, float)):
            rolling_20d_payload = (
                eval_metrics.get("rolling_20d_profitability_after_fee")
                if isinstance(eval_metrics.get("rolling_20d_profitability_after_fee"), dict)
                else {}
            )
            objective_value = rolling_20d_payload.get("mean")
            objective_source = "result.metrics.eval.rolling_20d_profitability_after_fee.mean"
    elif normalized_mode == "formal_delta_anchor_v1":
        model_gate_breakdown = (
            promotion_decision.get("model_gate_metric_breakdown")
            if isinstance(promotion_decision.get("model_gate_metric_breakdown"), dict)
            else {}
        )
        model_gate_deltas = (
            model_gate_breakdown.get("deltas")
            if isinstance(model_gate_breakdown.get("deltas"), dict)
            else {}
        )
        objective_value = model_gate_deltas.get("rolling_20d_profitability_after_fee")
        objective_source = (
            "manifest.metrics.compare.promotion_decision.model_gate_metric_breakdown.deltas."
            "rolling_20d_profitability_after_fee"
        )
        if not isinstance(objective_value, (int, float)):
            challenger_roll20d, challenger_roll20d_source = _resolve_rolling_20d_metric(
                challenger_summary,
                prefer_p50=True,
            )
            incumbent_roll20d, incumbent_roll20d_source = _resolve_rolling_20d_metric(
                incumbent_summary,
                prefer_p50=True,
            )
            if isinstance(challenger_roll20d, (int, float)) and isinstance(incumbent_roll20d, (int, float)):
                objective_value = float(challenger_roll20d - incumbent_roll20d)
                objective_source = (
                    "fallback_delta:"
                    f"challenger_compare_summary.{challenger_roll20d_source}-"
                    f"incumbent_compare_summary.{incumbent_roll20d_source}"
                )
        if not isinstance(objective_value, (int, float)):
            objective_value = promotion_decision.get("model_gate_score_delta")
            objective_source = "manifest.metrics.compare.promotion_decision.model_gate_score_delta"
        if not isinstance(objective_value, (int, float)):
            objective_value = promotion_decision.get("release_gate_score_delta")
            objective_source = "manifest.metrics.compare.promotion_decision.release_gate_score_delta"
    elif normalized_mode == "legacy_compare_score_v1":
        objective_value = compare.get("challenger_score")
        objective_source = "manifest.metrics.compare.challenger_score"
    else:
        raise ValueError(f"unsupported_objective_mode:{objective_mode}")
    if not isinstance(objective_value, (int, float)):
        objective_value = compare.get("challenger_score")
        objective_source = "manifest.metrics.compare.challenger_score"
    if not isinstance(objective_value, (int, float)):
        objective_value = challenger_summary.get("profitability_after_fee")
        objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.profitability_after_fee"
    if not isinstance(objective_value, (int, float)):
        objective_value = challenger_summary.get("profitability_mean")
        objective_source = "manifest.metrics.compare.promotion_decision.challenger_compare_summary.profitability_mean"
    if not isinstance(objective_value, (int, float)):
        objective_value = eval_metrics.get("profitability_after_fee")
        objective_source = "result.metrics.eval.profitability_after_fee"
    if not isinstance(objective_value, (int, float)):
        objective_value = eval_metrics.get("profitability_mean")
        objective_source = "result.metrics.eval.profitability_mean"
    if not isinstance(objective_value, (int, float)):
        raise RuntimeError("objective_metric_missing")

    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    holding_alignment = _resolve_holding_alignment(challenger_summary, trader_type=str(trader_type))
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
    )
    return {
        "objective_value": float(objective_value),
        "objective_source": str(objective_source),
        "objective_mode": normalized_mode,
        "secondary_acceptance_mode": normalized_secondary_acceptance_mode,
        "param_target": str(meta.get("optuna_param_target") or _PARAM_TARGET_ALGO_OVERRIDES),
        "quality_gate_passed": bool(((metrics.get("quality_gate") or {}).get("passed")) if isinstance(metrics.get("quality_gate"), dict) else False),
        "evidence_gate_passed": bool(((metrics.get("evidence_gate") or {}).get("passed")) if isinstance(metrics.get("evidence_gate"), dict) else False),
        "algo_overrides_effective": dict(meta.get("algo_overrides_effective") or {}),
        "schedule_overrides_effective": _extract_schedule_overrides_effective(dict(meta or {})),
        "training_mode": str(meta.get("training_mode") or ""),
        "manifest_metrics_compare": dict(compare),
        "result_eval_metrics": dict(eval_metrics),
        "holding_alignment": holding_alignment,
        "drawdown_guard": drawdown_guard,
        "secondary_acceptance": secondary_acceptance,
    }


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
    window_days: int,
    window_size: int,
    initial_balance: float,
    max_broad_symbols: int,
    max_fine_symbols: int,
    base_seed: int,
    symbols: list[str],
    objective_mode: str = _DEFAULT_OBJECTIVE_MODE,
    secondary_acceptance_mode: str = _DEFAULT_SECONDARY_ACCEPTANCE_MODE,
    abort_reason: str = "",
    study_tag: str = "",
    write_last_pointer: bool = True,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config_payload = _load_optuna_config(config_path)
    param_target = _resolve_param_target(config_payload, section=section)
    param_specs = _resolve_param_specs(
        config_payload,
        section=section,
        allowed_keys=allowed_keys,
        param_target=param_target,
    )
    direction = str(((config_payload.get("hpo_settings") or {}).get("direction") or "maximize")).strip().lower()
    if direction not in {"maximize", "minimize"}:
        raise ValueError(f"unsupported_direction:{direction}")
    normalized_objective_mode = str(objective_mode or _DEFAULT_OBJECTIVE_MODE).strip().lower() or _DEFAULT_OBJECTIVE_MODE
    normalized_secondary_acceptance_mode = (
        str(secondary_acceptance_mode or _DEFAULT_SECONDARY_ACCEPTANCE_MODE).strip().lower()
        or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
    )

    study_ts = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    normalized_study_tag = _normalize_study_tag(study_tag)
    study_prefix = f"optuna_{str(trader_type).strip().lower()}"
    if normalized_study_tag:
        study_prefix = f"{study_prefix}_{normalized_study_tag}"
    study_id = f"{study_prefix}_{study_ts}"
    experiment_root = base_runtime_root / "experiments" / "optuna" / study_id
    report_root = _REPO_ROOT / "reports" / "research" / "optuna" / study_id
    storage_path = experiment_root / "study.sqlite3"
    trials_path = experiment_root / "trials.json"
    summary_path = experiment_root / "summary.json"
    manifest_path = experiment_root / "manifest.json"
    history_path = base_runtime_root / "experiments" / "optuna" / "history" / f"{study_id}.json"
    last_path = base_runtime_root / "experiments" / "optuna" / "optuna_research_last.json"
    report_summary_path = report_root / "summary.json"
    normalized_abort_reason = _normalize_abort_reason(abort_reason)
    abort_status = _derive_abort_status(normalized_abort_reason)

    # Optuna 的 sqlite storage 会在 create_study 时立刻打开文件；
    # 先建 experiment_root，避免首轮 smoke 因父目录不存在而直接失败。
    experiment_root.mkdir(parents=True, exist_ok=True)

    optuna = _load_optuna_module()
    storage_uri = f"sqlite:///{storage_path.resolve().as_posix()}"
    study = optuna.create_study(
        study_name=study_id,
        direction=direction,
        storage=storage_uri,
        load_if_exists=False,
    )

    trial_records: list[dict[str, Any]] = []

    def _objective(trial: Any) -> float:
        sampled_params = {
            key: _suggest_value(trial, key, spec)
            for key, spec in param_specs.items()
        }
        algo_overrides = dict(sampled_params) if param_target == _PARAM_TARGET_ALGO_OVERRIDES else {}
        schedule_overrides = dict(sampled_params) if param_target == _PARAM_TARGET_SCHEDULE_OVERRIDES else {}
        trial_runtime_root = _build_trial_runtime_root(experiment_root, int(getattr(trial, "number", 0) or 0))
        trial_runtime_root.mkdir(parents=True, exist_ok=True)

        copied_candidate_path = _copy_base_candidate_file(
            base_runtime_root=base_runtime_root,
            trial_runtime_root=trial_runtime_root,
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

        meta = _load_trader_schedule_defaults(trader_type=str(trader_type))
        meta.setdefault("schedule_source", "training_schedule.json")
        meta.setdefault("training_schedule_trigger_source", "optuna_research_runner")
        meta.update(dict(extra_metadata or {}))
        meta.update(dict(schedule_overrides))
        meta.update(
            {
                "runtime_dir": str(trial_runtime_root),
                "data_root": str(data_root),
                "schedule_mode": str(schedule_mode),
                "registry_write_enabled": False,
                "disable_incumbent_continue": True,
                "training_release_lane": "research_only",
                "optimization_lane": "algo_tune",
                "optimization_pack_id": f"optuna__{trader_type}__{section}_v1",
                "stage1_timesteps": int(stage1_timesteps),
                "stage2_timesteps": int(stage2_timesteps),
                "eval_episodes": int(eval_episodes),
                "window_size": int(window_size),
                "initial_balance": float(initial_balance),
                "max_broad_symbols": int(max_broad_symbols),
                "max_fine_symbols": int(max_fine_symbols),
                "seed": int(base_seed + int(getattr(trial, "number", 0) or 0)),
                "algo_overrides": dict(algo_overrides),
                "optuna_study_id": str(study_id),
                "optuna_trial_number": int(getattr(trial, "number", 0) or 0),
                "optuna_param_section": str(section),
                "optuna_param_target": str(param_target),
                "optuna_allowed_keys": list(param_specs.keys()),
                "optuna_schedule_overrides_requested": dict(schedule_overrides),
                "candidate_symbols_file_copied": str(copied_candidate_path or ""),
                "seeded_incumbent_registry_path": str(
                    seeded_registry_paths.get("trader_rl_incumbent_registry.json") or ""
                ),
                "seeded_bootstrap_incumbent_registry_path": str(
                    seeded_registry_paths.get("trader_rl_bootstrap_incumbent_registry.json") or ""
                ),
            }
        )
        if symbols:
            meta["universe_symbols"] = list(symbols)

        result = run_scheduled_trader_rl_training_job(
            trader_type=str(trader_type),
            window_days=int(window_days),
            trigger_source="optuna_research_runner",
            extra_metadata=meta,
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
                }
            )
            raise RuntimeError(str(result.get("error") or "training_failed"))

        training_manifest_path = Path(str(result.get("manifest_path") or ""))
        snapshot = _extract_objective_snapshot(
            result=result,
            manifest_path=training_manifest_path,
            trader_type=str(trader_type),
            objective_mode=str(normalized_objective_mode),
            secondary_acceptance_mode=str(normalized_secondary_acceptance_mode),
        )
        trial_record = {
            "trial_number": int(getattr(trial, "number", 0) or 0),
            "status": "completed",
            "param_target": str(snapshot.get("param_target") or param_target),
            "params_requested": dict(sampled_params),
            "params_effective": (
                dict(snapshot.get("schedule_overrides_effective") or {})
                if str(snapshot.get("param_target") or param_target) == _PARAM_TARGET_SCHEDULE_OVERRIDES
                else dict(snapshot.get("algo_overrides_effective") or {})
            ),
            "algo_overrides_requested": dict(algo_overrides),
            "algo_overrides_effective": dict(snapshot.get("algo_overrides_effective") or {}),
            "schedule_overrides_requested": dict(schedule_overrides),
            "schedule_overrides_effective": dict(snapshot.get("schedule_overrides_effective") or {}),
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
            "holding_alignment": dict(snapshot.get("holding_alignment") or {}),
            "secondary_acceptance": dict(snapshot.get("secondary_acceptance") or {}),
            "runtime_dir": _normalize_path(trial_runtime_root),
        }
        trial_records.append(trial_record)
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

    completed_trials = [item for item in trial_records if str(item.get("status") or "") == "completed"]
    failed_trials = [item for item in trial_records if str(item.get("status") or "") == "failed"]
    accepted_trials = [
        item
        for item in completed_trials
        if bool(((item.get("secondary_acceptance") or {}).get("accepted")))
    ]
    best_objective_trial_record = (
        max(completed_trials, key=lambda item: float(item.get("objective_value") or float("-inf")))
        if completed_trials else None
    )
    if accepted_trials:
        best_trial_record = max(accepted_trials, key=lambda item: float(item.get("objective_value") or float("-inf")))
        best_trial_selection_reason = "secondary_acceptance_preferred"
    else:
        best_trial_record = (
            max(
                completed_trials,
                key=lambda item: (
                    float(_secondary_acceptance_proxy_score(item)),
                    float(item.get("objective_value") or float("-inf")),
                    -int(item.get("trial_number") or 0),
                ),
            )
            if completed_trials
            else None
        )
        best_trial_selection_reason = (
            "secondary_proxy_preferred_no_full_pass"
            if best_trial_record and best_objective_trial_record and best_trial_record != best_objective_trial_record
            else "objective_only_no_secondary_acceptance_pass"
        )

    summary = {
        "schema_version": _MANIFEST_VERSION,
        "status": (
            abort_status
            if caught_abort is not None
            else ("completed" if completed_trials else "failed")
        ),
        "generated_at_utc": _utc_now_iso(),
        "study_id": str(study_id),
        "trader_type": str(trader_type),
        "direction": str(direction),
        "param_section": str(section),
        "param_target": str(param_target),
        "allowed_keys": list(param_specs.keys()),
        "objective_mode": str(normalized_objective_mode),
        "secondary_acceptance_mode": str(normalized_secondary_acceptance_mode),
        "study_tag": str(normalized_study_tag),
        "write_last_pointer": bool(write_last_pointer),
        "n_trials_requested": int(n_trials),
        "timeout_sec": int(timeout_sec) if timeout_sec is not None else None,
        "schedule_mode": str(schedule_mode),
        "window_days": int(window_days),
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "eval_episodes": int(eval_episodes),
        "base_runtime_root": _normalize_path(base_runtime_root),
        "data_root": _normalize_path(data_root),
        "symbols": list(symbols),
        "completed_trial_count": int(len(completed_trials)),
        "failed_trial_count": int(len(failed_trials)),
        "best_trial": dict(best_trial_record or {}),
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
        "best_value": float(best_trial_record.get("objective_value")) if best_trial_record else None,
        "caught_error": str(caught_error or ""),
        "abort_reason": str(normalized_abort_reason or ""),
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

    manifest_payload = {
        "schema_version": _MANIFEST_VERSION,
        "status": str(summary["status"]),
        "generated_at_utc": str(summary["generated_at_utc"]),
        "study_id": str(study_id),
        "trader_type": str(trader_type),
        "direction": str(direction),
        "param_section": str(section),
        "param_target": str(param_target),
        "allowed_keys": list(param_specs.keys()),
        "objective_mode": str(normalized_objective_mode),
        "secondary_acceptance_mode": str(normalized_secondary_acceptance_mode),
        "study_tag": str(normalized_study_tag),
        "write_last_pointer": bool(write_last_pointer),
        "best_trial": dict(best_trial_record or {}),
        "best_objective_trial": dict(best_objective_trial_record or {}),
        "best_trial_selection_reason": str(best_trial_selection_reason),
        "best_params": dict(summary["best_params"] or {}),
        "best_algo_overrides": dict(summary.get("best_algo_overrides") or {}),
        "best_schedule_overrides": dict(summary.get("best_schedule_overrides") or {}),
        "best_value": summary["best_value"],
        "abort_reason": str(normalized_abort_reason or ""),
        "trial_count": int(len(trial_records)),
        "completed_trial_count": int(len(completed_trials)),
        "failed_trial_count": int(len(failed_trials)),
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
    if caught_abort is not None:
        manifest_payload["notes"].append("aborted_by_signal")

    _write_json(trials_path, list(trial_records))
    _write_json(summary_path, summary)
    _write_json(manifest_path, manifest_payload)
    _write_json(report_summary_path, summary)
    _write_json(history_path, summary)
    if bool(write_last_pointer) and caught_abort is None:
        _write_json(last_path, summary)
    return summary


def _parse_extra_metadata(path_str: str) -> dict[str, Any]:
    raw = str(path_str or "").strip()
    if not raw:
        return {}
    payload = _read_json(Path(raw))
    if not isinstance(payload, dict):
        raise ValueError("extra_metadata_json_must_be_object")
    return payload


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
    parser.add_argument("--runtime-root", default=str((_REPO_ROOT / "runtime_data").as_posix()), help="基础 runtime root；research 产物写到其 experiments/optuna 下")
    parser.add_argument("--data-root", default=str((_REPO_ROOT / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol").as_posix()), help="默认读取本地 stock_daily/symbol SSOT")
    parser.add_argument("--window-days", type=int, default=90, help="训练窗口天数")
    parser.add_argument("--stage1-timesteps", type=int, default=24, help="smoke/research 默认 stage1 步数")
    parser.add_argument("--stage2-timesteps", type=int, default=12, help="smoke/research 默认 stage2 步数")
    parser.add_argument("--eval-episodes", type=int, default=1, help="smoke/research 默认 eval episodes")
    parser.add_argument("--window-size", type=int, default=20, help="训练窗口 size")
    parser.add_argument("--initial-balance", type=float, default=10000.0, help="默认研究态初始资金")
    parser.add_argument("--max-broad-symbols", type=int, default=2, help="默认 research smoke 只跑极小 broad 池")
    parser.add_argument("--max-fine-symbols", type=int, default=2, help="默认 research smoke 只跑极小 fine 池")
    parser.add_argument("--seed", type=int, default=123, help="trial 基础 seed")
    parser.add_argument("--schedule-mode", default="smoke", help="当前推荐 smoke")
    parser.add_argument(
        "--objective-mode",
        default=_DEFAULT_OBJECTIVE_MODE,
        help="research-only objective 口径；当前默认 formal_delta_anchor_v1，legacy_compare_score_v1 保持旧 compare_score 读法",
    )
    parser.add_argument(
        "--secondary-acceptance-mode",
        default=_DEFAULT_SECONDARY_ACCEPTANCE_MODE,
        help="research-only 二级验收口径；当前默认 holding_drawdown_guard_v1，也支持 holding_band_guard_v1 仅按风格 band 验收",
    )
    parser.add_argument("--abort-reason", default="", help="可选：收到 SIGTERM/SIGINT 时写入的中止原因，例如 wall_clock_redesign")
    parser.add_argument("--study-tag", default="", help="可选 study tag；会写入 study_id，方便隔离正式研究目录")
    parser.add_argument("--skip-last-pointer", action="store_true", help="只写本次 study 目录与 history，不覆盖 experiments/optuna/optuna_research_last.json")
    parser.add_argument("--symbols", default="", help="可选逗号分隔 symbols；会写入隔离 candidate_symbols_by_trader.json")
    parser.add_argument("--extra-metadata-json", default="", help="可选：额外 metadata JSON 文件，会 merge 到 trial metadata")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    symbols = [str(item).strip() for item in str(args.symbols or "").split(",") if str(item).strip()]
    summary = run_optuna_research_once(
        config_path=Path(str(args.optuna_config)).resolve(),
        base_runtime_root=Path(str(args.runtime_root)).resolve(),
        data_root=Path(str(args.data_root)).resolve(),
        trader_type=str(args.trader_type).strip().lower() or "stable",
        section=str(args.param_section).strip(),
        allowed_keys=_normalize_allowed_keys(args.allowed_keys),
        n_trials=max(1, int(args.n_trials)),
        timeout_sec=(int(args.timeout_sec) if int(args.timeout_sec) > 0 else None),
        schedule_mode=str(args.schedule_mode).strip().lower() or "smoke",
        stage1_timesteps=max(1, int(args.stage1_timesteps)),
        stage2_timesteps=max(1, int(args.stage2_timesteps)),
        eval_episodes=max(1, int(args.eval_episodes)),
        window_days=max(1, int(args.window_days)),
        window_size=max(2, int(args.window_size)),
        initial_balance=float(args.initial_balance),
        max_broad_symbols=max(1, int(args.max_broad_symbols)),
        max_fine_symbols=max(1, int(args.max_fine_symbols)),
        base_seed=int(args.seed),
        symbols=symbols,
        objective_mode=str(args.objective_mode).strip() or _DEFAULT_OBJECTIVE_MODE,
        secondary_acceptance_mode=(
            str(args.secondary_acceptance_mode).strip() or _DEFAULT_SECONDARY_ACCEPTANCE_MODE
        ),
        abort_reason=str(args.abort_reason or ""),
        study_tag=str(args.study_tag or ""),
        write_last_pointer=not bool(args.skip_last_pointer),
        extra_metadata=_parse_extra_metadata(str(args.extra_metadata_json)),
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"status: {summary.get('status')}")
        print(f"study_id: {summary.get('study_id')}")
        print(f"best_value: {summary.get('best_value')}")
        print(f"best_params: {json.dumps(summary.get('best_params') or {}, ensure_ascii=False)}")
        print(f"summary_path: {((summary.get('artifacts') or {}).get('summary_path') if isinstance(summary.get('artifacts'), dict) else '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
