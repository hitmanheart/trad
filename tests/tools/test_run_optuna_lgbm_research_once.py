"""
文件路径：tests/tools/test_run_optuna_lgbm_research_once.py
文件名：test_run_optuna_lgbm_research_once.py
文件职责：
- 验证 LGBM Optuna research-only runner 会把 trial 运行态隔离到 runtime_data/experiments/optuna_lgbm；
- 验证 runner 会把 lgbm_ranker_overrides 传给现有 LGBM 训练入口；
- 验证 summary / trials / manifest / history / last 会正确落盘，且不写正式 selector registry/current。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.common import write_json_test_file
from tools import run_optuna_lgbm_research_once as m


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

    def suggest_categorical(self, name: str, values: list[object]) -> object:
        return values[min(self.number, len(values) - 1)]


class _FakeStudy:
    def __init__(self) -> None:
        self.trials: list[dict[str, object]] = []

    def optimize(self, objective, n_trials: int, timeout: int | None = None) -> None:
        del timeout
        for idx in range(int(n_trials)):
            trial = _FakeTrial(idx)
            value = float(objective(trial))
            self.trials.append({"number": idx, "value": value})


class _FakeOptunaModule:
    def create_study(self, **kwargs: object) -> _FakeStudy:
        return _FakeStudy()


def test_object_list_keeps_only_runtime_model_lists() -> None:
    assert m._object_list([{"trader_type": "stable"}]) == [{"trader_type": "stable"}]
    assert m._object_list({"trader_type": "stable"}) == []
    assert m._object_list("stable") == []


def test_run_optuna_lgbm_research_once_writes_isolated_artifacts(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_root = repo_root / "config"
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    write_json_test_file(
        config_root / "lgbm_optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ranker_train_config": {
                    "learning_rate": {"type": "float", "low": 0.01, "high": 0.1, "log": True},
                    "num_leaves": {"type": "int", "low": 15, "high": 47, "step": 16},
                    "max_depth": {"type": "categorical", "values": [-1, 6]},
                    "min_child_samples": {"type": "int", "low": 10, "high": 30, "step": 10},
                    "feature_fraction": {"type": "float", "low": 0.6, "high": 0.8, "step": 0.1},
                }
            },
        },
    )

    recorded_overrides: list[dict[str, object]] = []
    recorded_runtime_dirs: list[str] = []

    def _fake_training_runner(**kwargs: object) -> dict[str, object]:
        runtime_dir = Path(str(kwargs.get("runtime_dir")))
        recorded_runtime_dirs.append(runtime_dir.as_posix())
        overrides_raw = kwargs.get("lgbm_ranker_overrides")
        recorded_overrides.append(dict(overrides_raw) if isinstance(overrides_raw, dict) else {})
        trial_job_id = str(kwargs.get("job_id") or "")
        manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / f"{kwargs.get('as_of_date')}_lgbm_ranker_manifest__{trial_job_id}.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text("{}\n", encoding="utf-8")
        objective = 0.61 + float(len(recorded_overrides)) * 0.01
        return {
            "success": True,
            "training_profile_id": "optuna_lgbm_research_v1",
            "training_profile_source": "explicit",
            "manifest_path": manifest_path.as_posix(),
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "model_path": str((runtime_dir.parent / "models" / "stable.pkl").as_posix()),
                    "ranking_metrics": {"val_ndcg@10": objective},
                    "future_return_diagnostics": {
                        "val": {
                            "20d": {"future_excess_return_vs_equal_weight_mean": 0.03},
                            "10d": {"future_excess_return_vs_equal_weight_mean": 0.01},
                            "60d": {"future_excess_return_vs_equal_weight_mean": 0.02},
                        }
                    },
                }
            ],
            "stock_selection_quality_summary_by_trader": {"stable": {"status": "ready"}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "_train_lgbm_ranker_models_from_ssot_daily_snapshots", _fake_training_runner)

    summary = m.run_optuna_lgbm_research_once(
        config_path=config_root / "lgbm_optuna_research_config.json",
        base_runtime_root=runtime_root,
        trader_types=["stable"],
        as_of_date="2026-06-03",
        section="ranker_train_config",
        allowed_keys=["learning_rate", "num_leaves", "max_depth", "min_child_samples", "feature_fraction"],
        n_trials=2,
        timeout_sec=None,
        train_window_months=6,
        val_window_months=1,
        test_window_months=1,
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=42,
        sample_time_decay_weight_min=0.5,
        sample_time_decay_weight_max=1.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="soft_v1",
        new_feature_coverage_gate_mode="strict",
        excluded_feature_groups=[],
        excluded_features=[],
        smoke_profile="",
        study_tag="lgbm_band",
    )

    assert summary["status"] == "completed"
    assert summary["completed_trial_count"] == 2
    assert summary["best_value"] == 0.63
    assert summary["objective_mode"] == "val_ndcg10_primary_v1"
    assert summary["secondary_acceptance_mode"] == "bend_proxy_v1"
    assert summary["study_tag"] == "lgbm_band"
    assert recorded_overrides[0]["num_leaves"] == 15
    assert "learning_rate" in recorded_overrides[0]
    assert "lgbm_band" in summary["study_id"]
    assert recorded_runtime_dirs[0].endswith("/runtime_data/experiments/optuna_lgbm/" + summary["study_id"] + "/trial_runtime/trial_000/runtime_data")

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
    assert manifest["schema_version"] == "optuna_lgbm_research_manifest_v1"
    assert manifest["completed_trial_count"] == 2
    assert manifest["objective_mode"] == "val_ndcg10_primary_v1"
    assert manifest["secondary_acceptance_mode"] == "bend_proxy_v1"
    assert manifest["study_tag"] == "lgbm_band"
    assert manifest["write_last_pointer"] is True
    assert len(trials) == 2
    assert all("manifest_path" in row for row in trials)
    assert trials[0]["secondary_acceptance_mode"] == "bend_proxy_v1"
    assert trials[0]["secondary_acceptance"]["status"] == "primary_anchor_positive"


def test_run_optuna_lgbm_research_once_readonly_minimal_smoke_excludes_stock_behavior_group(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_root = repo_root / "config"
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    write_json_test_file(
        config_root / "lgbm_optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ranker_train_config": {
                    "learning_rate": {"type": "float", "low": 0.01, "high": 0.1},
                    "num_leaves": {"type": "int", "low": 31, "high": 31},
                    "max_depth": {"type": "categorical", "values": [6]},
                    "min_child_samples": {"type": "int", "low": 20, "high": 20},
                    "feature_fraction": {"type": "float", "low": 0.8, "high": 0.8},
                }
            },
        },
    )

    captured: dict[str, object] = {}

    def _fake_training_runner(**kwargs: object) -> dict[str, object]:
        excluded_feature_groups_raw = kwargs.get("excluded_feature_groups")
        excluded_features_raw = kwargs.get("excluded_features")
        train_window_months_raw = kwargs.get("train_window_months")
        val_window_months_raw = kwargs.get("val_window_months")
        test_window_months_raw = kwargs.get("test_window_months")
        captured["excluded_feature_groups"] = list(excluded_feature_groups_raw) if isinstance(excluded_feature_groups_raw, list) else []
        captured["excluded_features"] = list(excluded_features_raw) if isinstance(excluded_features_raw, list) else []
        captured["train_window_months"] = int(train_window_months_raw) if isinstance(train_window_months_raw, (int, float, str)) else 0
        captured["val_window_months"] = int(val_window_months_raw) if isinstance(val_window_months_raw, (int, float, str)) else 0
        captured["test_window_months"] = int(test_window_months_raw) if isinstance(test_window_months_raw, (int, float, str)) else 0
        manifest_path = Path(str(kwargs.get("runtime_dir"))) / "stock_selection_lgbm_ranker" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text("{}\n", encoding="utf-8")
        return {
            "success": True,
            "training_profile_id": "optuna_lgbm_research_v1",
            "training_profile_source": "explicit",
            "manifest_path": manifest_path.as_posix(),
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "model_path": str((manifest_path.parent / "stable.pkl").as_posix()),
                    "ranking_metrics": {"val_ndcg@10": 0.61},
                }
            ],
            "stock_selection_quality_summary_by_trader": {"stable": {"status": "ready"}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "_train_lgbm_ranker_models_from_ssot_daily_snapshots", _fake_training_runner)

    summary = m.run_optuna_lgbm_research_once(
        config_path=config_root / "lgbm_optuna_research_config.json",
        base_runtime_root=runtime_root,
        trader_types=["stable"],
        as_of_date="2026-06-03",
        section="ranker_train_config",
        allowed_keys=["learning_rate", "num_leaves", "max_depth", "min_child_samples", "feature_fraction"],
        n_trials=1,
        timeout_sec=None,
        train_window_months=6,
        val_window_months=1,
        test_window_months=1,
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=42,
        sample_time_decay_weight_min=0.5,
        sample_time_decay_weight_max=1.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="soft_v1",
        new_feature_coverage_gate_mode="strict",
        excluded_feature_groups=[],
        excluded_features=[],
        smoke_profile="readonly_minimal",
    )

    assert summary["status"] == "completed"
    assert summary["smoke_profile"] == "readonly_minimal"
    assert summary["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert summary["train_window_months"] == 6
    assert summary["val_window_months"] == 1
    assert summary["test_window_months"] == 1
    assert captured["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert captured["excluded_features"] == []
    assert captured["train_window_months"] == 6
    assert captured["val_window_months"] == 1
    assert captured["test_window_months"] == 1


def test_run_optuna_lgbm_research_once_rejects_retired_18m_recipe(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="formal_lgbm_recipe_locked:train_window_months=18:expected=6"):
        m.run_optuna_lgbm_research_once(
            config_path=tmp_path / "missing.json",
            base_runtime_root=tmp_path / "runtime_data",
            trader_types=["stable"],
            as_of_date="2026-06-03",
            section="ranker_train_config",
            allowed_keys=["learning_rate"],
            n_trials=1,
            timeout_sec=None,
            train_window_months=18,
            val_window_months=4,
            test_window_months=4,
            sample_time_decay_enabled=True,
            sample_time_decay_half_life_days=84,
            sample_time_decay_weight_min=0.5,
            sample_time_decay_weight_max=1.0,
            market_state_weight_enabled=True,
            market_state_weight_profile="soft_v1",
            new_feature_coverage_gate_mode="strict",
            excluded_feature_groups=[],
            excluded_features=[],
        )


def test_main_supports_json_output(monkeypatch, capsys) -> None:
    out_payload = {
        "status": "completed",
        "study_id": "optuna_lgbm_stable_demo",
        "best_value": 0.66,
        "best_params": {"learning_rate": 0.03},
        "artifacts": {"summary_path": "/tmp/demo/summary.json"},
        "smoke_profile": "readonly_minimal",
    }
    captured: dict[str, object] = {}

    def _fake_run_optuna_lgbm_research_once(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return out_payload

    monkeypatch.setattr(m, "run_optuna_lgbm_research_once", _fake_run_optuna_lgbm_research_once)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_optuna_lgbm_research_once.py",
            "--optuna-config",
            "/tmp/lgbm-optuna-config.json",
            "--json",
        ],
    )

    rc = m.main()
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["study_id"] == "optuna_lgbm_stable_demo"
    assert str(captured["config_path"]) == str(Path("/tmp/lgbm-optuna-config.json").resolve())


def test_run_optuna_lgbm_research_once_skip_last_pointer_does_not_overwrite_global_last(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    config_root = repo_root / "config"
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    write_json_test_file(
        config_root / "lgbm_optuna_research_config.json",
        {
            "hpo_settings": {"direction": "maximize"},
            "param_space": {
                "ranker_train_config": {
                    "learning_rate": {"type": "float", "low": 0.01, "high": 0.01},
                    "num_leaves": {"type": "int", "low": 31, "high": 31},
                    "max_depth": {"type": "categorical", "values": [6]},
                    "min_child_samples": {"type": "int", "low": 20, "high": 20},
                    "feature_fraction": {"type": "float", "low": 0.8, "high": 0.8},
                }
            },
        },
    )

    def _fake_training_runner(**kwargs: Any) -> dict[str, Any]:
        runtime_dir = Path(str(kwargs.get("runtime_dir")))
        manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text("{}\n", encoding="utf-8")
        return {
            "success": True,
            "training_profile_id": "optuna_lgbm_research_v1",
            "training_profile_source": "explicit",
            "manifest_path": manifest_path.as_posix(),
            "models": [
                {
                    "trader_type": "stable",
                    "success": True,
                    "model_path": str((runtime_dir.parent / "models" / "stable.pkl").as_posix()),
                    "ranking_metrics": {"val_ndcg@10": 0.61},
                    "future_return_diagnostics": {
                        "val": {
                            "20d": {"future_excess_return_vs_equal_weight_mean": 0.02},
                            "10d": {"future_excess_return_vs_equal_weight_mean": 0.01},
                            "60d": {"future_excess_return_vs_equal_weight_mean": 0.01},
                        }
                    },
                }
            ],
            "stock_selection_quality_summary_by_trader": {"stable": {"status": "ready"}},
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "_train_lgbm_ranker_models_from_ssot_daily_snapshots", _fake_training_runner)

    summary = m.run_optuna_lgbm_research_once(
        config_path=config_root / "lgbm_optuna_research_config.json",
        base_runtime_root=runtime_root,
        trader_types=["stable"],
        as_of_date="2026-06-03",
        section="ranker_train_config",
        allowed_keys=["learning_rate", "num_leaves", "max_depth", "min_child_samples", "feature_fraction"],
        n_trials=1,
        timeout_sec=None,
        train_window_months=6,
        val_window_months=1,
        test_window_months=1,
        sample_time_decay_enabled=True,
        sample_time_decay_half_life_days=42,
        sample_time_decay_weight_min=0.5,
        sample_time_decay_weight_max=1.0,
        market_state_weight_enabled=True,
        market_state_weight_profile="soft_v1",
        new_feature_coverage_gate_mode="strict",
        excluded_feature_groups=[],
        excluded_features=[],
        smoke_profile="",
        study_tag="isolated_only",
        write_last_pointer=False,
    )

    assert summary["write_last_pointer"] is False
    assert "isolated_only" in summary["study_id"]
    assert Path(str(summary["artifacts"]["history_path"])).exists() is True
    assert Path(str(summary["artifacts"]["last_path"])).exists() is False
