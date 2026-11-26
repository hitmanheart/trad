"""
文件路径：tests/unit/test_create_backup_v2.py
文件名：test_create_backup_v2.py
文件职责：
- 验证 `tools/create_backup_v2.py` 的关键模型备份能力；
- 确保默认 code-only 语义扩展后仍可控。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from tools import create_backup_v2
from tools.create_backup_v2 import ProjectBackupV2, build_arg_parser


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_backup_does_not_publish_when_source_changes_after_manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "README.md"
    source.write_bytes(b"original")
    tool = ProjectBackupV2(str(tmp_path))
    monkeypatch.setattr(tool, "_get_git_tracked_files", lambda: [source])
    create_manifest = tool.create_backup_manifest

    def manifest_then_change_source(files: list[Path], **_kwargs: object) -> dict:
        manifest = create_manifest(files)
        source.write_bytes(b"changed!")
        return manifest

    monkeypatch.setattr(tool, "create_backup_manifest", manifest_then_change_source)
    assert tool.create_backup() == ""
    assert list(tool.backup_dir.iterdir()) == []

    monkeypatch.setattr(tool, "create_backup_manifest", create_manifest)
    retry_path = tool.create_backup()
    assert retry_path
    with zipfile.ZipFile(retry_path) as archive:
        manifest = json.loads(archive.read("BACKUP_MANIFEST.json"))
        assert archive.read("README.md") == b"changed!"
        assert manifest["file_checksums"]["README.md"] == hashlib.sha256(b"changed!").hexdigest()


def test_a_backup_follows_zero_order_receipts_and_sealed_selection_inputs(tmp_path: Path) -> None:
    root = tmp_path / "ai_trading/runtime"
    account = root / "accounts/A"
    _write_json(account / "account_epoch.json", {"epoch_id": "a-epoch", "lane_id": "A", "research_only": True})
    _write_json(account / "account_snapshot_last.json", {})
    _write_json(account / "account_snapshot_history/2026-11-20_account_snapshot.json", {})
    historical = root / "plans/A/validated/2026-11-19/atd_historical/trading_plan_final.json"
    _write_json(historical, {"trading_plan": {"orders": []}})
    _write_json(root / "execution_market_snapshots/2026-11-20.json", {})
    receipt = {"type": "execution_receipt", "payload": {
        "source_plan_path": "/app/" + historical.relative_to(tmp_path).as_posix(),
        "source_plan_sha256": hashlib.sha256(historical.read_bytes()).hexdigest(),
        "source_execution_date": "2026-11-20",
    }}
    (account / "account_events.jsonl").write_text(json.dumps(receipt) + "\n", encoding="utf-8")
    chosen = "plans/A/validated/2026-11-20/atd_pending"
    _write_json(root / "execution_selections/A/2026-11-23.json", {
        "account_epoch_id": "a-epoch", "selection_source": "validated", "request_id": "atd_pending",
        "plan_date": "2026-11-20", "execution_date": "2026-11-23", "selected_plan_path": chosen,
    })
    for name in ("stable", "trend", "opportunistic", "explorer", "final"):
        _write_json(root / chosen / f"trading_plan_{name}.json", {})
        _write_json(root / "plans/A/fallback/2026-11-20" / f"trading_plan_{name}.json", {})
    history = root / "history/2026-11-20/atd_pending"
    for name in ("manifest.json", "response.validated.json", "target_portfolio.json"):
        _write_json(history / name, {})
    outbox = root / "outbox/atd_pending.json"
    _write_json(outbox, {})
    raw = root / "inbox/atd_pending/response.raw.json"
    _write_json(raw, {})
    tool = ProjectBackupV2(str(tmp_path), include_key_models=True)
    files, groups = tool.collect_key_model_files()
    assert historical in files
    assert raw not in files
    assert {outbox, history / "response.validated.json", history / "target_portfolio.json"} <= set(files)
    assert root / "plans/A/fallback/2026-11-20/trading_plan_final.json" in files
    assert groups["ai_a_recovery"]["missing"] == ["ai_trading/runtime/inbox/atd_pending/validator_receipt.json"]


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


@pytest.mark.parametrize(
    (
        "missing_rl_model", "missing_rl_incumbent", "missing_market_env_facts",
        "missing_calendar", "missing_selector_facts", "missing_selector_artifact",
    ),
    [
        (False, False, False, False, False, ""),
        (True, False, False, False, False, ""),
        (False, True, False, False, False, ""),
        (False, False, True, False, False, ""),
        (False, False, False, True, False, ""),
        (False, False, False, False, True, ""),
        (False, False, False, False, False, "model"),
        (False, False, False, False, False, "manifest"),
    ],
    ids=[
        "complete", "missing-model", "missing-incumbent", "missing-market-env-facts",
        "missing-calendar", "missing-selector-facts", "missing-selector-model", "missing-selector-manifest",
    ],
)
def test_create_backup_can_optionally_include_key_models(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing_rl_model: bool,
    missing_rl_incumbent: bool,
    missing_market_env_facts: bool,
    missing_calendar: bool,
    missing_selector_facts: bool,
    missing_selector_artifact: str,
) -> None:
    tracked = tmp_path / "README.md"
    tracked.write_text("demo\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET_TOKEN=demo\n", encoding="utf-8")
    bound_model = "models/registry/models/bound_rl_model.pkl"
    bound_facts = "runtime_data/market_env_daily_facts/market_env_daily_facts__000001.SH__bound_rl_model.csv"
    (tmp_path / bound_model).parent.mkdir(parents=True)
    (tmp_path / bound_model).write_bytes(b"bound-model")
    if not missing_market_env_facts:
        (tmp_path / bound_facts).parent.mkdir(parents=True)
        (tmp_path / bound_facts).write_text("trade_date\n2026-03-20\n", encoding="utf-8")
    selector_facts = "runtime_data/market_env_daily_facts/market_env_daily_facts__000001.SH__bound_selector_model.csv"
    (tmp_path / "models/registry/models/bound_selector_model.pkl").write_bytes(b"bound-selector-model")
    if not missing_selector_facts:
        (tmp_path / selector_facts).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / selector_facts).write_text("trade_date\n2026-03-20\n", encoding="utf-8")

    incumbents = {}
    for seat in ("stable", "trend", "opportunistic", "explorer"):
        if seat == "trend" and missing_rl_incumbent:
            continue
        artifact = f"trader_rl_{seat}_demo"
        run_manifest = f"runtime_data/training_runs/rl_{seat}_demo/manifest.json"
        incumbents[seat] = {"artifact_id": artifact, "manifest_path": f"/app/{run_manifest}"}
        if seat != "opportunistic" or not missing_rl_model:
            model = tmp_path / f"models/models/{artifact}.zip"
            model.parent.mkdir(parents=True, exist_ok=True)
            model.write_bytes(b"PK\x03\x04demo")
        _write_json(tmp_path / f"models/metadata/{artifact}.json", {"artifact_id": artifact})
        manifest = {"run_id": f"rl_{seat}_demo"}
        if seat in ("stable", "explorer"):
            manifest["metadata"] = {
                "observation_contract": {"feature_group_counts": {"market_env": 1}},
                "market_env_model_version_id": "bound_rl_model",
                "market_env_features": {"index_symbol": "000001.SH"},
            }
        _write_json(tmp_path / run_manifest, manifest)
    _write_json(tmp_path / "runtime_data/trader_rl_incumbent_registry.json", {"incumbents": incumbents})
    model_path = "models/models/trader_rl_opportunistic_demo.zip"
    selector_matrix = {}
    for seat in ("stable", "trend", "opportunistic", "explorer"):
        selector_model = f"models/stock_selection_lgbm_ranker/{seat}__demo.pkl"
        selector_manifest = f"runtime_data/stock_selection_lgbm_ranker/{seat}_manifest.json"
        selector_matrix[seat] = {
            "model_path": f"/app/{selector_model}",
            "manifest_path": f"/app/{selector_manifest}",
        }
        if seat != "trend" or missing_selector_artifact != "model":
            model = tmp_path / selector_model
            model.parent.mkdir(parents=True, exist_ok=True)
            model.write_bytes(b"demo-lgbm")
        if seat != "trend" or missing_selector_artifact != "manifest":
            _write_json(
                tmp_path / selector_manifest,
                {"models": [{"trader_type": seat, "model_path": f"/app/{selector_model}"}]},
            )
    _write_json(
        tmp_path / "runtime_data/stock_selector_registry__global.json",
        {
            "current": {
                "config": {
                    "lgbm_ranker_market_env_model_version_ids": {
                        "stable": "bound_selector_model", "trend": "bound_selector_model",
                    },
                },
                "metadata": {
                    "selector_model_matrix_by_trader": selector_matrix,
                }
            }
        },
    )
    accounting_dir = tmp_path / "runtime_data/accounting"
    _write_json(accounting_dir / "account_epoch.json", {})
    _write_json(accounting_dir / "account_snapshot_last.json", {})
    (accounting_dir / "account_events.jsonl").touch()
    calendar_rel = "trad_data/unified/trading_calendar.csv"
    calendar_bytes = b"cal_date,is_open\n20260320,1\n"
    if not missing_calendar:
        calendar = tmp_path / calendar_rel
        calendar.parent.mkdir(parents=True)
        calendar.write_bytes(calendar_bytes)
    monkeypatch.setattr(create_backup_v2, "__file__", str(tmp_path / "tools" / "create_backup_v2.py"))
    monkeypatch.setattr(sys, "argv", ["create_backup_v2.py", "--auto"])
    monkeypatch.setattr(ProjectBackupV2, "_get_git_tracked_files", lambda _tool: [tracked])
    cli_exit = create_backup_v2.main()
    (backup_path,) = (tmp_path / "backups").glob("*.zip")

    with zipfile.ZipFile(backup_path) as archive:
        names = set(archive.namelist())
        assert archive.namelist().count(bound_model) == 1
        assert archive.namelist().count(bound_facts) == int(not missing_market_env_facts)
        assert archive.namelist().count(selector_facts) == int(not missing_selector_facts)
        manifest = json.loads(archive.read("BACKUP_MANIFEST.json").decode("utf-8"))
        assert archive.namelist().count(calendar_rel) == int(not missing_calendar)
        if not missing_calendar:
            assert archive.read(calendar_rel) == calendar_bytes
            assert manifest["file_checksums"][calendar_rel] == hashlib.sha256(calendar_bytes).hexdigest()

    assert "README.md" in names
    assert ".env" in names
    assert (model_path in names) is not missing_rl_model
    assert "models/metadata/trader_rl_opportunistic_demo.json" in names
    assert "runtime_data/training_runs/rl_opportunistic_demo/manifest.json" in names
    assert "models/stock_selection_lgbm_ranker/stable__demo.pkl" in names
    assert "runtime_data/stock_selection_lgbm_ranker/stable_manifest.json" in names
    assert manifest["include_key_models"] is True
    assert manifest["include_dotenv"] is True
    assert ("models/models/trader_rl_trend_demo.zip" in names) is not missing_rl_incumbent
    assert manifest["key_model_groups"]["rl_incumbents"]["traders"]["stable"]["missing_market_env"] == (
        [bound_facts] if missing_market_env_facts else []
    )
    formal_state = manifest["key_model_groups"]["formal_state"]
    assert formal_state["trading_calendar"] == ([] if missing_calendar else [calendar_rel])
    assert formal_state["missing_required_files"] == ([calendar_rel] if missing_calendar else [])
    assert manifest["key_model_groups"]["market_env"]["missing_selector_bound_files"] == (
        [selector_facts] if missing_selector_facts else []
    )
    missing_selector_paths = {
        "model": "models/stock_selection_lgbm_ranker/trend__demo.pkl",
        "manifest": "runtime_data/stock_selection_lgbm_ranker/trend_manifest.json",
    }
    lgbm_group = manifest["key_model_groups"]["stock_selection_lgbm_ranker"]
    expected_selector_gaps = [missing_selector_paths[missing_selector_artifact]] if missing_selector_artifact else []
    assert lgbm_group["missing_required_files"] == expected_selector_gaps
    assert names.isdisjoint(expected_selector_gaps)
    incomplete = any((
        missing_rl_model, missing_rl_incumbent, missing_market_env_facts, missing_calendar, missing_selector_facts,
        missing_selector_artifact,
    ))
    assert manifest["backup_status"] == ("incomplete" if incomplete else "complete")
    assert cli_exit == (2 if incomplete else 0)
    assert ("备份材料不完整" in capsys.readouterr().out) is incomplete
    assert "file_checksums" in manifest


def test_include_key_models_enables_dotenv_implicitly(tmp_path: Path) -> None:
    tool = ProjectBackupV2(str(tmp_path), include_key_models=True)
    assert tool.include_key_models is True
    assert tool.include_dotenv is True


@pytest.mark.parametrize(
    ("uses_constraint", "tracks_constraint"), [(True, False), (True, True), (False, False)],
)
def test_code_backup_reports_missing_docker_constraint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, uses_constraint: bool, tracks_constraint: bool,
) -> None:
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(
        "FROM python:3.11\n"
        + ("COPY constraints-reference.txt /tmp/constraints-reference.txt\n" if uses_constraint else ""),
        encoding="utf-8",
    )
    constraint = tmp_path / "constraints-reference.txt"
    constraint.write_bytes(b"numpy==1.26.4\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    tracked = [dockerfile.name, constraint.name] if tracks_constraint else [dockerfile.name]
    subprocess.run(["git", "add", "--", *tracked], cwd=tmp_path, check=True)
    monkeypatch.setattr(create_backup_v2, "__file__", str(tmp_path / "tools" / "create_backup_v2.py"))
    monkeypatch.setattr(sys, "argv", ["create_backup_v2.py", "--code-only", "--auto"])

    missing = uses_constraint and not tracks_constraint
    assert create_backup_v2.main() == (2 if missing else 0)
    (backup,) = (tmp_path / "backups").glob("*.zip")
    with zipfile.ZipFile(backup) as archive:
        manifest = json.loads(archive.read("BACKUP_MANIFEST.json"))
        assert manifest["backup_status"] == ("incomplete" if missing else "complete")
        assert manifest["missing_code_rebuild_files"] == ([constraint.name] if missing else [])
        assert archive.read(dockerfile.name) == dockerfile.read_bytes()
        if tracks_constraint:
            archived = archive.read(constraint.name)
            assert archived == constraint.read_bytes()
            assert manifest["file_checksums"][constraint.name] == hashlib.sha256(archived).hexdigest()
        else:
            assert constraint.name not in archive.namelist()


def test_get_git_tracked_files_does_not_scan_status_when_all_paths_exist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tracked = tmp_path / "README.md"
    tracked.write_text("demo\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "--", tracked.name], cwd=tmp_path, check=True)
    tool = ProjectBackupV2(str(tmp_path))

    def _unexpected_status() -> dict[str, str]:
        pytest.fail("Git status is needed only to explain a missing tracked file")

    monkeypatch.setattr(tool, "_get_porcelain_status", _unexpected_status)

    assert tool._get_git_tracked_files() == [tracked]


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
