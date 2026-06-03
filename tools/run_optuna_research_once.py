#!/usr/bin/env python3
"""
文件路径：tools/run_optuna_research_once.py
文件名：run_optuna_research_once.py
文件职责：
- 以 research-only 方式运行 Optuna 参数搜索，当前只接 `config/hpo_config.json::param_space.ppo_train_config`；
- 每个 trial 复用现有 RL smoke 训练入口，但把运行态隔离到 `runtime_data/experiments/optuna/...`；
- 产出 summary / trials / manifest / history / last，供新人或新 AI 复核，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import argparse
import importlib
import json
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


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_optuna_module() -> Any:
    try:
        return importlib.import_module("optuna")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "optuna_not_installed: 当前环境缺少 optuna；先安装 requirements.txt 中的 optuna>=3.0.0 再运行本工具。"
        ) from exc


def _load_hpo_config(config_path: Path) -> dict[str, Any]:
    payload = _read_json(config_path)
    if not isinstance(payload, dict):
        raise ValueError("hpo_config_must_be_json_object")
    return payload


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
) -> dict[str, dict[str, Any]]:
    param_space = config_payload.get("param_space") if isinstance(config_payload.get("param_space"), dict) else {}
    section_payload = param_space.get(section) if isinstance(param_space.get(section), dict) else {}
    if not section_payload:
        raise ValueError(f"missing_param_space_section:{section}")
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


def _build_trial_runtime_root(experiment_root: Path, trial_number: int) -> Path:
    return experiment_root / "trial_runtime" / f"trial_{int(trial_number):03d}"


def _extract_objective_snapshot(
    *,
    result: dict[str, Any],
    manifest_path: Path,
) -> dict[str, Any]:
    manifest = _read_json(manifest_path)
    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    compare = metrics.get("compare") if isinstance(metrics.get("compare"), dict) else {}
    challenger_summary = compare.get("challenger_summary") if isinstance(compare.get("challenger_summary"), dict) else {}
    eval_metrics = (result.get("metrics") or {}).get("eval") if isinstance((result.get("metrics") or {}).get("eval"), dict) else {}
    objective_value = compare.get("challenger_score")
    objective_source = "manifest.metrics.compare.challenger_score"
    if not isinstance(objective_value, (int, float)):
        objective_value = challenger_summary.get("profitability_after_fee")
        objective_source = "manifest.metrics.compare.challenger_summary.profitability_after_fee"
    if not isinstance(objective_value, (int, float)):
        objective_value = challenger_summary.get("profitability_mean")
        objective_source = "manifest.metrics.compare.challenger_summary.profitability_mean"
    if not isinstance(objective_value, (int, float)):
        objective_value = eval_metrics.get("profitability_after_fee")
        objective_source = "result.metrics.eval.profitability_after_fee"
    if not isinstance(objective_value, (int, float)):
        objective_value = eval_metrics.get("profitability_mean")
        objective_source = "result.metrics.eval.profitability_mean"
    if not isinstance(objective_value, (int, float)):
        raise RuntimeError("objective_metric_missing")

    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    return {
        "objective_value": float(objective_value),
        "objective_source": str(objective_source),
        "quality_gate_passed": bool(((metrics.get("quality_gate") or {}).get("passed")) if isinstance(metrics.get("quality_gate"), dict) else False),
        "evidence_gate_passed": bool(((metrics.get("evidence_gate") or {}).get("passed")) if isinstance(metrics.get("evidence_gate"), dict) else False),
        "algo_overrides_effective": dict(meta.get("algo_overrides_effective") or {}),
        "training_mode": str(meta.get("training_mode") or ""),
        "manifest_metrics_compare": dict(compare),
        "result_eval_metrics": dict(eval_metrics),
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
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config_payload = _load_hpo_config(config_path)
    param_specs = _resolve_param_specs(config_payload, section=section, allowed_keys=allowed_keys)
    direction = str(((config_payload.get("hpo_settings") or {}).get("direction") or "maximize")).strip().lower()
    if direction not in {"maximize", "minimize"}:
        raise ValueError(f"unsupported_direction:{direction}")

    study_ts = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    study_id = f"optuna_{str(trader_type).strip().lower()}_{study_ts}"
    experiment_root = base_runtime_root / "experiments" / "optuna" / study_id
    report_root = _REPO_ROOT / "reports" / "research" / "optuna" / study_id
    storage_path = experiment_root / "study.sqlite3"
    trials_path = experiment_root / "trials.json"
    summary_path = experiment_root / "summary.json"
    manifest_path = experiment_root / "manifest.json"
    history_path = base_runtime_root / "experiments" / "optuna" / "history" / f"{study_id}.json"
    last_path = base_runtime_root / "experiments" / "optuna" / "optuna_research_last.json"
    report_summary_path = report_root / "summary.json"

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
        overrides = {
            key: _suggest_value(trial, key, spec)
            for key, spec in param_specs.items()
        }
        trial_runtime_root = _build_trial_runtime_root(experiment_root, int(getattr(trial, "number", 0) or 0))
        trial_runtime_root.mkdir(parents=True, exist_ok=True)

        copied_candidate_path = _copy_base_candidate_file(
            base_runtime_root=base_runtime_root,
            trial_runtime_root=trial_runtime_root,
        )
        if symbols:
            copied_candidate_path = _write_candidate_symbols_file(
                trial_runtime_root=trial_runtime_root,
                trader_type=trader_type,
                symbols=symbols,
            )

        meta = dict(extra_metadata or {})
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
                "algo_overrides": dict(overrides),
                "optuna_study_id": str(study_id),
                "optuna_trial_number": int(getattr(trial, "number", 0) or 0),
                "optuna_param_section": str(section),
                "optuna_allowed_keys": list(param_specs.keys()),
                "candidate_symbols_file_copied": str(copied_candidate_path or ""),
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
                    "params": dict(overrides),
                    "error": str(result.get("error") or "training_failed"),
                    "runtime_dir": _normalize_path(trial_runtime_root),
                }
            )
            raise RuntimeError(str(result.get("error") or "training_failed"))

        training_manifest_path = Path(str(result.get("manifest_path") or ""))
        snapshot = _extract_objective_snapshot(result=result, manifest_path=training_manifest_path)
        trial_record = {
            "trial_number": int(getattr(trial, "number", 0) or 0),
            "status": "completed",
            "params_requested": dict(overrides),
            "params_effective": dict(snapshot.get("algo_overrides_effective") or {}),
            "objective_value": float(snapshot["objective_value"]),
            "objective_source": str(snapshot["objective_source"]),
            "quality_gate_passed": bool(snapshot.get("quality_gate_passed")),
            "evidence_gate_passed": bool(snapshot.get("evidence_gate_passed")),
            "training_mode": str(snapshot.get("training_mode") or ""),
            "training_run_id": str(result.get("run_id") or ""),
            "training_manifest_path": str(result.get("manifest_path") or ""),
            "training_history_path": str(result.get("history_path") or ""),
            "runtime_dir": _normalize_path(trial_runtime_root),
        }
        trial_records.append(trial_record)
        return float(snapshot["objective_value"])

    optimize_kwargs: dict[str, Any] = {"n_trials": int(n_trials)}
    if timeout_sec is not None and int(timeout_sec) > 0:
        optimize_kwargs["timeout"] = int(timeout_sec)
    caught_error: str | None = None
    try:
        study.optimize(_objective, **optimize_kwargs)
    except Exception as exc:  # pragma: no cover - we still summarize partial results below
        caught_error = str(exc)

    completed_trials = [item for item in trial_records if str(item.get("status") or "") == "completed"]
    failed_trials = [item for item in trial_records if str(item.get("status") or "") == "failed"]
    best_trial_record = max(completed_trials, key=lambda item: float(item.get("objective_value") or float("-inf"))) if completed_trials else None

    summary = {
        "schema_version": _MANIFEST_VERSION,
        "status": "completed" if completed_trials else "failed",
        "generated_at_utc": _utc_now_iso(),
        "study_id": str(study_id),
        "trader_type": str(trader_type),
        "direction": str(direction),
        "param_section": str(section),
        "allowed_keys": list(param_specs.keys()),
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
        "best_params": dict((best_trial_record or {}).get("params_effective") or (best_trial_record or {}).get("params_requested") or {}),
        "best_value": float(best_trial_record.get("objective_value")) if best_trial_record else None,
        "caught_error": str(caught_error or ""),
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
        "allowed_keys": list(param_specs.keys()),
        "best_trial": dict(best_trial_record or {}),
        "best_params": dict(summary["best_params"] or {}),
        "best_value": summary["best_value"],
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

    _write_json(trials_path, list(trial_records))
    _write_json(summary_path, summary)
    _write_json(manifest_path, manifest_payload)
    _write_json(report_summary_path, summary)
    _write_json(history_path, summary)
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
    parser.add_argument("--hpo-config", default=str((_REPO_ROOT / "config" / "hpo_config.json").as_posix()), help="默认读取 config/hpo_config.json")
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
    parser.add_argument("--symbols", default="", help="可选逗号分隔 symbols；会写入隔离 candidate_symbols_by_trader.json")
    parser.add_argument("--extra-metadata-json", default="", help="可选：额外 metadata JSON 文件，会 merge 到 trial metadata")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    symbols = [str(item).strip() for item in str(args.symbols or "").split(",") if str(item).strip()]
    summary = run_optuna_research_once(
        config_path=Path(str(args.hpo_config)).resolve(),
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
