"""
文件路径：tests/tools/test_show_capability_status.py
文件名：test_show_capability_status.py
文件职责：
- 验证能力状态工具能输出 Pandera / RL Optuna / LGBM Optuna / QuantStats 的固定入口；
- 验证旧 HPO 审计能识别断链导入面；
- 验证状态摘要可写入 runtime_data/tmp，不污染正式 latest/history/manifest。
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.fixtures.common import JsonFileWriter
from tools.diagnostics import show_capability_status as m


def _build_min_repo(tmp_path: Path, write_json: JsonFileWriter) -> Path:
    (tmp_path / "zinfra" / "interfaces").mkdir(parents=True, exist_ok=True)
    (tmp_path / "zcore" / "interfaces").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "tests" / "unit" / "zservices").mkdir(parents=True, exist_ok=True)

    (tmp_path / "requirements.txt").write_text(
        "optuna>=3.0.0\nlightgbm>=4.0.0\npandas>=2.0.0\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "\n".join(
            [
                "from zinfra.interfaces import IStrategyService",
                "container.resolve(IStrategyService)",
                'HELP = "--generate-strategy --hpo-config default"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "zinfra" / "interfaces" / "__init__.py").write_text(
        '__all__ = ["IDataManager"]\n',
        encoding="utf-8",
    )
    (tmp_path / "zcore" / "interfaces" / "i_strategy_service.py").write_text(
        "class IStrategyService:\n    def run_generation_cycle(self):\n        raise NotImplementedError\n",
        encoding="utf-8",
    )
    (tmp_path / "zcore" / "interfaces" / "__init__.py").write_text(
        "from zcore.interfaces.i_strategy_service import IStrategyService\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "unified_config_v2.py").write_text(
        'config_data["hpo"] = hpo_data\n',
        encoding="utf-8",
    )
    write_json(
        tmp_path / "config" / "optuna_research_config.json",
        {
            "hpo_settings": {
                "study_name": "demo",
                "storage": "sqlite:///demo.db",
                "direction": "maximize",
                "n_trials": 10,
                "timeout": None,
                "n_jobs": 1,
                "load_if_exists": True,
                "results_path": "hpo_results/demo",
            },
            "strategy_to_optimize": "trader_opportunistic",
            "param_space": {
                "env_config": {"window_size": {"type": "int", "low": 5, "high": 30}},
                "ppo_train_config": {
                    "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-3},
                    "batch_size": {"type": "categorical", "values": [32, 64]},
                    "n_epochs": {"type": "int", "low": 5, "high": 20},
                    "n_steps": {"type": "int", "low": 1024, "high": 4096},
                },
                "action_discretization": {"buy_threshold": {"type": "float", "low": 0.1, "high": 0.5}},
            },
        },
    )
    (tmp_path / "tests" / "unit" / "zservices" / "test_production_import_surface_guard.py").write_text(
        'forbidden = ["optuna", "quantstats"]\n',
        encoding="utf-8",
    )
    return tmp_path


def test_build_capability_status_reports_legacy_hpo_and_fixed_entries(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = _build_min_repo(tmp_path, json_file_writer)
    runtime_root = repo_root / "runtime_data"
    monkeypatch.setattr(
        m,
        "_module_available",
        lambda name: name == "optuna",
    )

    out = m.build_capability_status(repo_root=repo_root, runtime_root=runtime_root)

    assert out["status"] == "ok"
    assert out["capability_count"] == 4
    assert out["legacy_hpo_audit"]["status"] == "broken_surface_detected"
    assert out["legacy_hpo_audit"]["facts"]["zinfra_exports_istrategyservice"] is False
    assert out["legacy_hpo_audit"]["facts"]["optuna_declared_in_requirements"] is True
    assert out["legacy_hpo_audit"]["facts"]["guard_mentions_hyperparameter_optimizer"] is False
    assert out["legacy_hpo_audit"]["classification"]["retained_for_research_reuse"] == [
        "config/optuna_research_config.json 当前只保留给 Optuna research-only runner 直接读取",
    ]
    assert "config/unified_config_v2.py 仍会合并 config/optuna_research_config.json" in "\n".join(
        out["legacy_hpo_audit"]["classification"]["still_referenced"]
    )
    delete_candidates = out["legacy_hpo_audit"]["physical_delete_candidates"]
    assert any("hpo_settings.direction" in item for item in delete_candidates["keep_for_research_reuse"])
    assert any("ppo_train_config.n_steps" in item for item in delete_candidates["keep_for_research_reuse"])
    assert any("param_space.env_config" in item for item in delete_candidates["candidate_config_field_cleanup"])
    assert any("--generate-strategy / --hpo-config" in item for item in delete_candidates["candidate_cli_cleanup_after_confirmation"])

    by_id = {item["capability_id"]: item for item in out["capabilities"]}
    assert by_id["pandera_dataframe_validation"]["default_enabled"] is True
    assert by_id["optuna_research_hpo"]["default_enabled"] is False
    assert by_id["optuna_research_hpo"]["status"] == "available_research_only"
    assert by_id["optuna_research_hpo"]["dependency_available"] is True
    assert "check_rl_optuna_batch_readiness.py" in "\n".join(by_id["optuna_research_hpo"]["view_commands"])
    assert "run_optuna_research_once.py" in "\n".join(by_id["optuna_research_hpo"]["view_commands"])
    assert "run_optuna_research_batch.py" in "\n".join(by_id["optuna_research_hpo"]["view_commands"])
    assert by_id["optuna_lgbm_research_hpo"]["default_enabled"] is False
    assert by_id["optuna_lgbm_research_hpo"]["status"] == "available_research_only"
    assert by_id["optuna_lgbm_research_hpo"]["dependency_declared"] is True
    assert by_id["optuna_lgbm_research_hpo"]["dependency_available"] is False
    lgbm_commands = "\n".join(by_id["optuna_lgbm_research_hpo"]["view_commands"])
    assert "run_optuna_lgbm_research_once.py" in lgbm_commands
    assert "--train-window-months 4" not in lgbm_commands
    assert "6/1/1/42d" in str(by_id["optuna_lgbm_research_hpo"]["newcomer_hint"])
    assert by_id["quantstats_readonly_report"]["status"] == "available_readonly_only"
    assert by_id["quantstats_readonly_report"]["dependency_declared"] is False


def test_write_capability_status_artifact_writes_runtime_tmp_json(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    summary = {
        "status": "ok",
        "capabilities": [{"capability_id": "pandera_dataframe_validation"}],
    }

    out_path = m.write_capability_status_artifact(summary, runtime_root=runtime_root)

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert out_path == runtime_root / "tmp" / "capability_status_overview.json"
    assert payload["status"] == "ok"
    assert payload["capabilities"][0]["capability_id"] == "pandera_dataframe_validation"


def test_main_json_output_supports_repo_root_and_write_json(
    tmp_path: Path,
    monkeypatch,
    capsys,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = _build_min_repo(tmp_path / "repo", json_file_writer)
    runtime_root = repo_root / "runtime_data"
    monkeypatch.setattr(m, "_module_available", lambda _name: False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "show_capability_status.py",
            "--json",
            "--write-json",
            "--repo-root",
            str(repo_root),
            "--runtime-root",
            str(runtime_root),
            "--capability",
            "optuna_research_hpo",
        ],
    )

    rc = m.main()
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert rc == 0
    assert payload["capability_count"] == 1
    assert payload["capabilities"][0]["capability_id"] == "optuna_research_hpo"
    assert payload["capabilities"][0]["status"] == "available_research_only"
    assert (runtime_root / "tmp" / "capability_status_overview.json").exists()


def test_build_capability_status_marks_retired_legacy_entrypoint_when_marker_present(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = _build_min_repo(tmp_path / "repo_retired", json_file_writer)
    runtime_root = repo_root / "runtime_data"
    (repo_root / "app.py").write_text(
        "\n".join(
            [
                'HELP = "--generate-strategy --hpo-config default"',
                'MESSAGE = "legacy_hpo_entrypoint_retired"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(m, "_module_available", lambda _name: False)

    out = m.build_capability_status(repo_root=repo_root, runtime_root=runtime_root)

    assert out["legacy_hpo_audit"]["status"] == "retired_entrypoint"
    assert out["legacy_hpo_audit"]["facts"]["retired_marker_detected"] is True
    assert "已退役历史入口" in out["legacy_hpo_audit"]["guidance"]
    assert "physical_delete_candidates" in out["legacy_hpo_audit"]
