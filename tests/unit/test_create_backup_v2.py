"""
文件路径：tests/unit/test_create_backup_v2.py
文件名：test_create_backup_v2.py
文件职责：
- 验证 `tools/create_backup_v2.py` 的关键模型备份能力；
- 确保默认 code-only 语义扩展后仍可控。
"""

from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path

from tools.create_backup_v2 import ProjectBackupV2, build_arg_parser


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_collect_key_model_files_reads_current_incumbents_and_env_models(tmp_path: Path) -> None:
    _write_json(
        tmp_path / "runtime_data/trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "stable": {
                    "artifact_id": "trader_rl_stable_demo",
                    "manifest_path": "/app/runtime_data/training_runs/rl_stable_demo/manifest.json",
                },
                "trend": {
                    "artifact_id": "trader_rl_trend_demo",
                    "manifest_path": "/app/runtime_data/training_runs/rl_trend_demo/manifest.json",
                },
            }
        },
    )
    _write_json(tmp_path / "runtime_data/market_env_daily_facts_last.json", {"model_version_id": "market_env_demo"})
    _write_json(
        tmp_path / "runtime_data/sector_env_model_last.json",
        {
            "model_version_id": "sector_env_demo",
            "artifact_path": "runtime_data/sector_env_training_runs/sector_env_demo/manifest.json",
        },
    )
    for artifact_id in ("trader_rl_stable_demo", "trader_rl_trend_demo"):
        (tmp_path / "models/models" / f"{artifact_id}.zip").parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "models/models" / f"{artifact_id}.zip").write_bytes(b"PK\x03\x04demo")
        _write_json(tmp_path / "models/metadata" / f"{artifact_id}.json", {"artifact_id": artifact_id})
    _write_json(tmp_path / "runtime_data/training_runs/rl_stable_demo/manifest.json", {"run_id": "rl_stable_demo"})
    _write_json(tmp_path / "runtime_data/training_runs/rl_trend_demo/manifest.json", {"run_id": "rl_trend_demo"})
    (tmp_path / "models/registry/models/market_env_demo.pkl").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "models/registry/models/market_env_demo.pkl").write_bytes(b"demo-model")
    _write_json(
        tmp_path / "runtime_data/sector_env_training_runs/sector_env_demo/manifest.json",
        {"job_id": "sector_env_demo"},
    )
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        (tmp_path / "models/stock_selection_lgbm_ranker" / f"{trader_type}__demo.pkl").parent.mkdir(
            parents=True, exist_ok=True
        )
        (tmp_path / "models/stock_selection_lgbm_ranker" / f"{trader_type}__demo.pkl").write_bytes(b"demo-lgbm")
    _write_json(
        tmp_path / "runtime_data/stock_selection_lgbm_ranker/2026-03-22_lgbm_ranker_manifest__demo.json",
        {
            "models": [
                {
                    "trader_type": trader_type,
                    "model_path": f"/app/models/stock_selection_lgbm_ranker/{trader_type}__demo.pkl",
                }
                for trader_type in ("stable", "trend", "opportunistic", "explorer")
            ]
        },
    )
    _write_json(
        tmp_path / "runtime_data/stock_selector_registry__global.json",
        {
            "current": {
                "metadata": {
                    "selector_model_matrix_by_trader": {
                        trader_type: {
                            "model_path": f"/app/models/stock_selection_lgbm_ranker/{trader_type}__demo.pkl",
                            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/2026-03-22_lgbm_ranker_manifest__demo.json",
                        }
                        for trader_type in ("stable", "trend", "opportunistic", "explorer")
                    }
                }
            }
        },
    )

    tool = ProjectBackupV2(str(tmp_path), include_key_models=True)

    files, groups = tool.collect_key_model_files()
    rels = {str(p.relative_to(tmp_path)) for p in files}

    assert "runtime_data/trader_rl_incumbent_registry.json" in rels
    assert "models/models/trader_rl_stable_demo.zip" in rels
    assert "models/metadata/trader_rl_stable_demo.json" in rels
    assert "runtime_data/training_runs/rl_stable_demo/manifest.json" in rels
    assert "models/registry/models/market_env_demo.pkl" in rels
    assert "runtime_data/market_env_daily_facts_last.json" in rels
    assert "runtime_data/market_env_trader_weight_policy_last.json" not in rels
    assert "runtime_data/sector_env_model_last.json" in rels
    assert "runtime_data/sector_env_training_runs/sector_env_demo/manifest.json" in rels
    assert "models/stock_selection_lgbm_ranker/stable__demo.pkl" in rels
    assert "models/stock_selection_lgbm_ranker/trend__demo.pkl" in rels
    assert "runtime_data/stock_selection_lgbm_ranker/2026-03-22_lgbm_ranker_manifest__demo.json" in rels
    assert "runtime_data/moe_training_history.json" not in rels
    assert groups["rl_incumbents"]["traders"]["stable"]["artifact_id"] == "trader_rl_stable_demo"
    assert groups["market_env"]["model_version_id"] == "market_env_demo"
    assert groups["sector_env"]["model_version_id"] == "sector_env_demo"
    assert groups["stock_selection_lgbm_ranker"]["traders"]["stable"]["model_path"] == (
        "models/stock_selection_lgbm_ranker/stable__demo.pkl"
    )


def test_collect_formal_state_includes_accounting_current_and_referenced_plans(tmp_path: Path) -> None:
    accounting = tmp_path / "runtime_data/accounting"
    accounting.mkdir(parents=True)
    plan = tmp_path / "reports/trader_plans/2026-03-22/trading_plan_final.json"
    _write_json(plan, {"plan": "current"})
    import hashlib

    digest = hashlib.sha256(plan.read_bytes()).hexdigest()
    (accounting / "account_events.jsonl").write_text(
        json.dumps(
            {
                "payload": {
                    "source_plan_path": "reports/trader_plans/2026-03-22/trading_plan_final.json",
                    "source_plan_sha256": digest,
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (accounting / "account_epoch.json").write_text("{}\n", encoding="utf-8")

    tool = ProjectBackupV2(str(tmp_path), include_key_models=True)
    files, groups = tool._collect_formal_state_files()
    rels = {str(p.relative_to(tmp_path)).replace("\\", "/") for p in files}

    assert "runtime_data/accounting/account_events.jsonl" in rels
    assert "runtime_data/accounting/account_epoch.json" in rels
    assert "reports/trader_plans/2026-03-22/trading_plan_final.json" in rels
    assert groups["missing_referenced_plans"] == []


def test_create_backup_can_optionally_include_key_models(tmp_path: Path, monkeypatch) -> None:
    tracked = tmp_path / "README.md"
    tracked.write_text("demo\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET_TOKEN=demo\n", encoding="utf-8")

    _write_json(
        tmp_path / "runtime_data/trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "opportunistic": {
                    "artifact_id": "trader_rl_opportunistic_demo",
                    "manifest_path": "/app/runtime_data/training_runs/rl_opportunistic_demo/manifest.json",
                }
            }
        },
    )
    (tmp_path / "models/models/trader_rl_opportunistic_demo.zip").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "models/models/trader_rl_opportunistic_demo.zip").write_bytes(b"PK\x03\x04demo")
    _write_json(
        tmp_path / "models/metadata/trader_rl_opportunistic_demo.json",
        {"artifact_id": "trader_rl_opportunistic_demo"},
    )
    _write_json(
        tmp_path / "runtime_data/training_runs/rl_opportunistic_demo/manifest.json",
        {"run_id": "rl_opportunistic_demo"},
    )
    (tmp_path / "models/stock_selection_lgbm_ranker/stable__demo.pkl").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "models/stock_selection_lgbm_ranker/stable__demo.pkl").write_bytes(b"demo-lgbm")
    _write_json(
        tmp_path / "runtime_data/stock_selection_lgbm_ranker/2026-03-22_lgbm_ranker_manifest__demo.json",
        {
            "models": [
                {
                    "trader_type": "stable",
                    "model_path": "/app/models/stock_selection_lgbm_ranker/stable__demo.pkl",
                }
            ]
        },
    )
    _write_json(
        tmp_path / "runtime_data/stock_selector_registry__global.json",
        {
            "current": {
                "metadata": {
                    "selector_model_matrix_by_trader": {
                        "stable": {
                            "model_path": "/app/models/stock_selection_lgbm_ranker/stable__demo.pkl",
                            "manifest_path": "/app/runtime_data/stock_selection_lgbm_ranker/2026-03-22_lgbm_ranker_manifest__demo.json",
                        }
                    }
                }
            }
        },
    )
    tool = ProjectBackupV2(str(tmp_path), include_key_models=True)
    monkeypatch.setattr(tool, "_get_git_tracked_files", lambda: [tracked])

    backup_path = Path(tool.create_backup())
    assert backup_path.exists()

    with zipfile.ZipFile(backup_path) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("BACKUP_MANIFEST.json").decode("utf-8"))

    assert "README.md" in names
    assert ".env" in names
    assert "models/models/trader_rl_opportunistic_demo.zip" in names
    assert "models/metadata/trader_rl_opportunistic_demo.json" in names
    assert "runtime_data/training_runs/rl_opportunistic_demo/manifest.json" in names
    assert "models/stock_selection_lgbm_ranker/stable__demo.pkl" in names
    assert "runtime_data/stock_selection_lgbm_ranker/2026-03-22_lgbm_ranker_manifest__demo.json" in names
    assert manifest["include_key_models"] is True
    assert manifest["include_dotenv"] is True
    assert manifest["key_model_files_count"] >= 5
    assert "file_checksums" in manifest


def test_include_key_models_enables_dotenv_implicitly(tmp_path: Path) -> None:
    tool = ProjectBackupV2(str(tmp_path), include_key_models=True)
    assert tool.include_key_models is True
    assert tool.include_dotenv is True


def test_get_git_tracked_files_skips_paths_marked_deleted_in_git_status(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    tracked = tmp_path / "README.md"
    tracked.write_text("demo\n", encoding="utf-8")
    tool = ProjectBackupV2(str(tmp_path))

    def _fake_run(cmd, cwd=None, capture_output=False, check=False):
        assert cwd == tmp_path
        if cmd[:2] == ["git", "ls-files"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=b"README.md\x00strategies/moe/__init__.py\x00", stderr=b"")
        if cmd[:3] == ["git", "status", "--porcelain=v1"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=b" D strategies/moe/__init__.py\n", stderr=b"")
        raise AssertionError(cmd)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    files = tool._get_git_tracked_files()
    captured = capsys.readouterr().out

    assert [str(p.relative_to(tmp_path)) for p in files] == ["README.md"]
    assert tool.skipped_deleted_tracked_files == ["strategies/moe/__init__.py"]
    assert "跳过已被 Git 标记删除的跟踪文件" in captured


def test_get_git_tracked_files_still_fails_for_missing_unmarked_paths(tmp_path: Path, monkeypatch) -> None:
    tracked = tmp_path / "README.md"
    tracked.write_text("demo\n", encoding="utf-8")
    tool = ProjectBackupV2(str(tmp_path))

    def _fake_run(cmd, cwd=None, capture_output=False, check=False):
        assert cwd == tmp_path
        if cmd[:2] == ["git", "ls-files"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=b"README.md\x00missing.txt\x00", stderr=b"")
        if cmd[:3] == ["git", "status", "--porcelain=v1"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=b"", stderr=b"")
        raise AssertionError(cmd)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    try:
        tool._get_git_tracked_files()
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected RuntimeError")

    assert "missing=1 (missing.txt)" in message


def test_backup_cli_defaults_to_full_backup_mode() -> None:
    args = build_arg_parser().parse_args([])

    assert args.mode == "code"
    assert args.auto is True
    assert args.include_key_models is True


def test_backup_cli_can_switch_to_code_only_and_confirm() -> None:
    args = build_arg_parser().parse_args(["--code-only", "--confirm"])

    assert args.mode == "code"
    assert args.auto is False
    assert args.include_key_models is False
