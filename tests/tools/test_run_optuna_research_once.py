"""
文件路径：tests/tools/test_run_optuna_research_once.py
文件名：test_run_optuna_research_once.py
文件职责：
- 验证 Optuna research-only runner 会把 trial 运行态隔离到 runtime_data/experiments/optuna；
- 验证 runner 会把 algo_overrides 传给现有 RL smoke 训练入口；
- 验证 summary / trials / manifest / history / last 会正确落盘，且不写正式 latest/history/manifest。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools import run_optuna_research_once as m


class _FakeTrial:
    def __init__(self, number: int) -> None:
        self.number = int(number)

    def suggest_int(self, name: str, low: int, high: int, step: int = 1) -> int:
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
        if self.number == 0:
            return float(low)
        if step is not None:
            return float(min(high, low + float(step)))
        return float(high)

    def suggest_categorical(self, name: str, values: list[Any]) -> Any:
        return values[min(self.number, len(values) - 1)]


class _FakeStudy:
    def __init__(self) -> None:
        self.trials: list[dict[str, Any]] = []

    def optimize(self, objective, n_trials: int, timeout: int | None = None) -> None:
        del timeout
        for idx in range(int(n_trials)):
            trial = _FakeTrial(idx)
            value = float(objective(trial))
            self.trials.append({"number": idx, "value": value})


class _FakeOptunaModule:
    def create_study(self, **kwargs: Any) -> _FakeStudy:
        return _FakeStudy()


class _AssertingStorageOptunaModule:
    def create_study(self, **kwargs: Any) -> _FakeStudy:
        storage = str(kwargs.get("storage") or "")
        assert storage.startswith("sqlite:///")
        storage_path = Path(storage.removeprefix("sqlite:///"))
        assert storage_path.parent.exists() is True
        return _FakeStudy()


def test_run_optuna_research_once_writes_isolated_artifacts(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "hpo_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-4, "log": True},
                        "batch_size": {"type": "categorical", "values": [32, 64]},
                        "n_epochs": {"type": "int", "low": 5, "high": 10, "step": 5},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (runtime_root / "candidate_symbols_by_trader.json").write_text(
        json.dumps({"candidate_symbols_by_trader": {"stable": ["000001.SZ", "000002.SZ"]}}, ensure_ascii=False),
        encoding="utf-8",
    )

    recorded_runtime_dirs: list[str] = []
    recorded_overrides: list[dict[str, Any]] = []

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        recorded_runtime_dirs.append(trial_runtime_root.as_posix())
        recorded_overrides.append(dict(meta.get("algo_overrides") or {}))
        run_id = f"rl_{trader_type}_{len(recorded_runtime_dirs)}"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "challenger_score": float(1.0 + len(recorded_runtime_dirs)),
                            "challenger_summary": {"profitability_mean": 0.1},
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {"eval": {"profitability_mean": 0.1}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "hpo_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=2,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=16,
        stage2_timesteps=8,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=["000001.SZ", "000002.SZ"],
        extra_metadata={"enable_sector_features": False, "enable_cyq_features": False},
    )

    assert summary["status"] == "completed"
    assert summary["completed_trial_count"] == 2
    assert summary["best_value"] == 3.0
    assert recorded_overrides[0]["n_epochs"] == 5
    assert "learning_rate" in recorded_overrides[0]
    assert recorded_runtime_dirs[0].endswith("/runtime_data/experiments/optuna/" + summary["study_id"] + "/trial_runtime/trial_000")

    artifacts = dict(summary["artifacts"] or {})
    summary_path = Path(str(artifacts["summary_path"]))
    manifest_path = Path(str(artifacts["manifest_path"]))
    trials_path = Path(str(artifacts["trials_path"]))
    history_path = Path(str(artifacts["history_path"]))
    last_path = Path(str(artifacts["last_path"]))
    report_summary_path = Path(str(artifacts["report_summary_path"]))

    assert summary_path.exists() is True
    assert manifest_path.exists() is True
    assert trials_path.exists() is True
    assert history_path.exists() is True
    assert last_path.exists() is True
    assert report_summary_path.exists() is True

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    trials = json.loads(trials_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "optuna_research_manifest_v1"
    assert manifest["completed_trial_count"] == 2
    assert len(trials) == 2
    assert all("training_manifest_path" in row for row in trials)


def test_run_optuna_research_once_creates_storage_parent_before_create_study(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "hpo_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-4, "log": True},
                        "batch_size": {"type": "categorical", "values": [32, 64]},
                        "n_epochs": {"type": "int", "low": 5, "high": 10, "step": 5},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(*, trader_type: str, window_days: int | None = None, trigger_source: str | None = None, extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        del trader_type, window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_dir = trial_runtime_root / "training_runs" / "rl_demo"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": "rl_demo",
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {"challenger_score": 1.0},
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": "rl_demo",
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {"eval": {"profitability_mean": 0.1}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _AssertingStorageOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "hpo_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate", "batch_size", "n_epochs"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=["000001.SZ", "000002.SZ"],
        extra_metadata=None,
    )

    assert summary["status"] == "completed"


def test_main_supports_json_output(tmp_path: Path, monkeypatch, capsys) -> None:
    out_payload = {
        "status": "completed",
        "study_id": "optuna_stable_demo",
        "best_value": 1.23,
        "best_params": {"learning_rate": 0.0003},
        "artifacts": {"summary_path": "/tmp/demo/summary.json"},
    }
    monkeypatch.setattr(m, "run_optuna_research_once", lambda **kwargs: out_payload)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_optuna_research_once.py",
            "--json",
        ],
    )

    rc = m.main()
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["study_id"] == "optuna_stable_demo"
