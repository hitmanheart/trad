"""
文件路径：tests/tools/optuna_research_test_helpers.py
文件名：optuna_research_test_helpers.py
文件职责：测试脚手架 helper，提供 Optuna research test 用的 fake 类、repo 搭建和 JSON 写盘函数。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class _FakeTrial:
    def __init__(self, number: int, fixed_params: dict[str, Any] | None = None) -> None:
        self.number = int(number)
        self.fixed_params = dict(fixed_params or {})

    def suggest_int(self, name: str, low: int, high: int, step: int = 1) -> int:
        if name in self.fixed_params:
            return int(self.fixed_params[name])
        return int(low if self.number == 0 else min(high, low + step))

    def suggest_float(
        self,
        name: str,
        low: float,
        high: float,
        *,
        step: float | None = None,
        log: bool = False,
    ) -> float:
        del log
        if name in self.fixed_params:
            return float(self.fixed_params[name])
        if self.number == 0:
            return float(low)
        if step is not None:
            return float(min(high, low + float(step)))
        return float(high)

    def suggest_categorical(self, name: str, values: list[Any]) -> Any:
        if name in self.fixed_params:
            return self.fixed_params[name]
        return values[min(self.number, len(values) - 1)]


class _FakeTrialPruned(Exception):
    pass


class _FakeStudy:
    def __init__(self) -> None:
        self.trials: list[dict[str, Any]] = []
        self.enqueued_trials: list[dict[str, Any]] = []

    def enqueue_trial(self, params: dict[str, Any]) -> None:
        self.enqueued_trials.append(dict(params))

    def optimize(self, objective, n_trials: int, timeout: int | None = None) -> None:
        del timeout
        for idx in range(int(n_trials)):
            fixed_params = self.enqueued_trials[idx] if idx < len(self.enqueued_trials) else None
            trial = _FakeTrial(idx, fixed_params=fixed_params)
            try:
                value = float(objective(trial))
            except _FakeTrialPruned:
                self.trials.append({"number": idx, "state": "pruned"})
                continue
            self.trials.append({"number": idx, "value": value, "state": "complete"})


class _FakeOptunaModule:
    class exceptions:
        TrialPruned = _FakeTrialPruned

    def create_study(self, **kwargs: Any) -> _FakeStudy:
        return _FakeStudy()


class _AssertingStorageOptunaModule:
    def create_study(self, **kwargs: Any) -> _FakeStudy:
        storage = str(kwargs.get("storage") or "")
        assert storage.startswith("sqlite:///")
        storage_path = Path(storage.removeprefix("sqlite:///"))
        assert storage_path.parent.exists() is True
        return _FakeStudy()


def _setup_test_repo(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """创建测试用 repo 结构，返回 (repo_root, runtime_root, data_root, config_root)"""
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)
    return repo_root, runtime_root, data_root, config_root


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    """原子写 JSON 文件"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _ppo_train_param_space(
    *,
    learning_rate_low: float = 1e-5,
    learning_rate_high: float = 1e-4,
    learning_rate_log: bool = True,
    batch_sizes: list[int] | None = None,
    n_epochs_low: int = 5,
    n_epochs_high: int = 10,
    n_epochs_step: int = 5,
) -> dict[str, Any]:
    """生成测试常用的 ppo_train_config 参数空间。"""
    return {
        "ppo_train_config": {
            "learning_rate": {
                "type": "float",
                "low": learning_rate_low,
                "high": learning_rate_high,
                "log": learning_rate_log,
            },
            "batch_size": {
                "type": "categorical",
                "values": list(batch_sizes or [32, 64]),
            },
            "n_epochs": {
                "type": "int",
                "low": n_epochs_low,
                "high": n_epochs_high,
                "step": n_epochs_step,
            },
        }
    }


def _write_optuna_research_config(
    config_root: Path,
    *,
    param_space: dict[str, Any],
    hpo_settings: dict[str, Any] | None = None,
    section_targets: dict[str, Any] | None = None,
) -> Path:
    """写入测试用 Optuna research 配置。"""
    payload: dict[str, Any] = {
        "hpo_settings": dict(hpo_settings or {"direction": "maximize"}),
        "param_space": dict(param_space),
    }
    if isinstance(section_targets, dict) and section_targets:
        payload["section_targets"] = dict(section_targets)
    path = config_root / "optuna_research_config.json"
    _write_json(path, payload)
    return path


def _write_training_schedule_config(config_root: Path, payload: dict[str, Any]) -> Path:
    """写入测试用 training schedule。"""
    path = config_root / "training_schedule.json"
    _write_json(path, payload)
    return path


def _formal_training_schedule_entry(
    *,
    action_space_family: str = "continuous_target_position",
    observation_schema_version: str = "formal_obs_v1",
    env_family: str = "seat_portfolio_v1",
    reward_mode: str = "log_return_net_fee",
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """生成测试常用的正式 training schedule 条目。"""
    payload: dict[str, Any] = {
        "action_space_family": action_space_family,
        "observation_schema_version": observation_schema_version,
        "env_family": env_family,
        "reward_mode": reward_mode,
    }
    if isinstance(extra_fields, dict) and extra_fields:
        payload.update(extra_fields)
    return payload


def _write_training_run_artifacts(
    trial_runtime_root: Path,
    run_id: str,
    manifest_payload: dict[str, Any],
    *,
    eval_metrics: dict[str, Any],
) -> dict[str, Any]:
    """写入 fake training run 的 manifest/history，并返回 runner 结果。"""
    run_dir = trial_runtime_root / "training_runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    history_path = run_dir / "history.json"
    _write_json(manifest_path, manifest_payload)
    history_path.write_text("[]\n", encoding="utf-8")
    return {
        "success": True,
        "run_id": run_id,
        "manifest_path": manifest_path.as_posix(),
        "history_path": history_path.as_posix(),
        "metrics": {"eval": dict(eval_metrics)},
    }
