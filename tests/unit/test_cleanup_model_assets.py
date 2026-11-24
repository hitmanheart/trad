"""
文件路径：tests/unit/test_cleanup_model_assets.py
文件名：test_cleanup_model_assets.py
文件职责：验证模型资产删除器只执行保留索引候选，并对状态漂移整批拒绝。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from tools.build_model_asset_retention_index import build_index
from tools.cleanup_model_assets import _size_bytes, execute_cleanup


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _build_candidate_index(tmp_path: Path) -> tuple[Path, Path]:
    runs = [
        tmp_path / "runtime_data" / "training_runs" / f"rl_stable_2026010{idx}_010000_1"
        for idx in range(1, 6)
    ]
    for idx, run in enumerate(runs, start=1):
        run.mkdir(parents=True)
        (run / "manifest.json").write_text("{}", encoding="utf-8")
        os.utime(run, (1000 + idx, 1000 + idx))
    payload = build_index(tmp_path)
    index_path = tmp_path / "runtime_data" / "tmp" / "retention.json"
    _write_json(index_path, payload)
    return index_path, runs[0]


def test_cleanup_model_assets_applies_only_live_candidates(tmp_path: Path) -> None:
    index_path, oldest_run = _build_candidate_index(tmp_path)
    receipt_path = tmp_path / "runtime_data" / "tmp" / "cleanup.json"

    receipt = execute_cleanup(
        project_root=tmp_path,
        retention_index_path=index_path,
        receipt_path=receipt_path,
        apply=True,
    )

    assert receipt["status"] == "ok"
    assert not oldest_run.exists()
    assert receipt["deleted"]
    assert receipt["stale_or_reclassified_paths"] == []


def test_cleanup_model_assets_refuses_when_candidate_becomes_current(tmp_path: Path) -> None:
    index_path, oldest_run = _build_candidate_index(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "stable": {
                    "manifest_path": oldest_run.joinpath("manifest.json").as_posix(),
                }
            }
        },
    )
    receipt_path = tmp_path / "runtime_data" / "tmp" / "cleanup.json"

    receipt = execute_cleanup(
        project_root=tmp_path,
        retention_index_path=index_path,
        receipt_path=receipt_path,
        apply=True,
    )

    assert receipt["status"] == "refused_stale_index"
    assert oldest_run.exists()
    stale_paths = receipt["stale_or_reclassified_paths"]
    assert isinstance(stale_paths, list)
    assert oldest_run.relative_to(tmp_path).as_posix() in stale_paths


def test_cleanup_model_assets_refuses_when_research_manifest_references_candidate(tmp_path: Path) -> None:
    index_path, oldest_run = _build_candidate_index(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "research" / "rl_training_batches"
        / "batch_demo" / "stable" / "training_runs" / "rl_stable_demo" / "manifest.json",
        {"incumbent_manifest_path": oldest_run.joinpath("manifest.json").as_posix()},
    )

    receipt = execute_cleanup(
        project_root=tmp_path,
        retention_index_path=index_path,
        receipt_path=tmp_path / "runtime_data" / "tmp" / "cleanup.json",
        apply=True,
    )

    assert receipt["status"] == "refused_stale_index"
    assert receipt["deleted"] == []
    assert oldest_run.is_dir()
    stale_paths = receipt["stale_or_reclassified_paths"]
    assert isinstance(stale_paths, list)
    assert oldest_run.relative_to(tmp_path).as_posix() in stale_paths


def test_cleanup_model_assets_preserves_prequential_group_referenced_by_job(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    evidence_root = runtime / "stock_selector_prequential_oos"
    evidence = evidence_root / "study__prequential_oos__lookahead_6d"
    unrelated_group = evidence_root / "study__prequential_oos__lookahead_13d"
    newer_groups = [evidence_root / f"newer_{index}" for index in range(4)]
    for index, path in enumerate([evidence, unrelated_group, *newer_groups]):
        _write_json(path / "run_state__snapshot_demo.json", {"status": "completed"})
        os.utime(path, (1000 + index, 1000 + index))
    index_path = runtime / "tmp" / "retention.json"
    _write_json(index_path, build_index(tmp_path))
    _write_json(
        runtime / "research_runner" / "jobs" / "retryable-study.json",
        {
            "status": "failed",
            "task": {
                "task_type": "lgbm_weekly_training",
                "metadata": {
                    "research_only_oos": True,
                    "research_run_id": "study",
                    "trader_types": ["opportunistic"],
                    "label_lookahead_by_trader": {"opportunistic": 6, "stable": 13},
                },
            },
        },
    )

    receipt = execute_cleanup(
        project_root=tmp_path,
        retention_index_path=index_path,
        receipt_path=runtime / "tmp" / "cleanup.json",
        apply=False,
    )

    assert receipt["status"] == "refused_stale_index"
    assert receipt["stale_or_reclassified_paths"] == [evidence.relative_to(tmp_path).as_posix()]
    assert receipt["deleted"] == []


def test_cleanup_model_assets_refuses_when_replay_report_references_candidate(tmp_path: Path) -> None:
    index_path, oldest_run = _build_candidate_index(tmp_path)
    _write_json(
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_history__demo"
        / "offline_eval_reports"
        / "report.json",
        {"results": {"manifest_path": oldest_run.joinpath("manifest.json").as_posix()}},
    )

    receipt = execute_cleanup(
        project_root=tmp_path,
        retention_index_path=index_path,
        receipt_path=tmp_path / "runtime_data" / "tmp" / "cleanup.json",
        apply=True,
    )

    assert receipt["status"] == "refused_stale_index"
    assert receipt["deleted"] == []
    assert oldest_run.is_dir()
    stale_paths = receipt["stale_or_reclassified_paths"]
    assert isinstance(stale_paths, list)
    assert oldest_run.relative_to(tmp_path).as_posix() in stale_paths


def test_cleanup_model_assets_refuses_when_research_snapshot_references_candidate(
    tmp_path: Path,
) -> None:
    index_path, oldest_run = _build_candidate_index(tmp_path)
    snapshot = (
        tmp_path
        / "runtime_data"
        / "research"
        / "stylefit_demo"
        / "fold_01"
        / "snapshots"
        / "candidate_off"
        / "2026-07-08_stock_selection_by_trader.json"
    )
    _write_json(
        snapshot,
        {
            "replay": {
                "request_identity": {
                    "selector_manifest_path": oldest_run.joinpath("manifest.json").as_posix()
                }
            }
        },
    )

    receipt = execute_cleanup(
        project_root=tmp_path,
        retention_index_path=index_path,
        receipt_path=tmp_path / "runtime_data" / "tmp" / "cleanup.json",
        apply=True,
    )

    assert receipt["status"] == "refused_stale_index"
    assert receipt["deleted"] == []
    assert oldest_run.is_dir()
    stale_paths = receipt["stale_or_reclassified_paths"]
    assert isinstance(stale_paths, list)
    assert oldest_run.relative_to(tmp_path).as_posix() in stale_paths


def test_cleanup_size_read_tolerates_candidate_disappearing_during_walk(
    tmp_path: Path,
    monkeypatch,
) -> None:
    candidate = tmp_path / "runtime_data" / "training_runs" / "candidate"
    candidate.mkdir(parents=True)

    def _raise_disappeared(_self: Path, _pattern: str):
        raise FileNotFoundError(candidate)

    monkeypatch.setattr(Path, "rglob", _raise_disappeared)

    assert _size_bytes(candidate) == 0


def test_retention_index_treats_rl_serving_snapshot_as_atomic_directory(
    tmp_path: Path,
) -> None:
    snapshot_root = (
        tmp_path
        / "runtime_data"
        / "model_snapshots"
        / "rl_trader"
        / "opportunistic"
    )
    snapshots = [
        snapshot_root / f"2026072{idx}T010000Z__trader_rl_opportunistic_model_{idx}"
        for idx in range(1, 4)
    ]
    for idx, snapshot in enumerate(snapshots, start=1):
        _write_json(snapshot / "manifest.json", {"snapshot": idx})
        (snapshot / "artifact").mkdir()
        (snapshot / "artifact" / "model.zip").write_bytes(b"model")
        os.utime(snapshot, (1000 + idx, 1000 + idx))

    payload = build_index(tmp_path)
    family = payload["families"]["rl_serving_snapshots"]
    assets = family["assets"]

    assert family["asset_count"] == 3
    assert {row["asset_kind"] for row in assets} == {"directory"}
    assert {row["trader_type"] for row in assets} == {"opportunistic"}
    assert sum(row["status"] == "recent_candidate" for row in assets) == 2
    assert sum(row["status"] == "unreferenced_cleanup_candidate" for row in assets) == 1


def test_retention_index_protects_both_serving_snapshot_exports_from_index(
    tmp_path: Path,
) -> None:
    snapshot_id = "20260728T010000Z__trader_rl_stable_current"
    local_snapshot = (
        tmp_path / "runtime_data" / "model_snapshots" / "rl_trader" / "stable" / snapshot_id
    )
    git_snapshot = tmp_path / "serving_model_snapshots" / "rl_trader" / "stable" / snapshot_id
    for snapshot in (local_snapshot, git_snapshot):
        _write_json(snapshot / "recovery_bundle.json", {"artifact_id": "current"})

    row = {
        "artifact_id": "current",
        "local_snapshot_path": local_snapshot.as_posix(),
        "git_export_path": git_snapshot.as_posix(),
        "slot": "current",
    }
    payload = {"schema_version": 1, "traders": {"stable": [row]}}
    _write_json(
        tmp_path / "runtime_data" / "model_snapshots" / "rl_trader" / "index.json",
        payload,
    )
    _write_json(
        tmp_path / "serving_model_snapshots" / "rl_trader" / "index.json",
        payload,
    )

    assets = build_index(tmp_path)["families"]["rl_serving_snapshots"]["assets"]

    assert len(assets) == 2
    assert {row["status"] for row in assets} == {"current_protected_reference"}


def test_retention_index_protects_selector_bound_market_env_model_and_facts(
    tmp_path: Path,
) -> None:
    bound_version = "market_env_bound_old"
    models_dir = tmp_path / "models" / "registry" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(7):
        version_id = bound_version if idx == 0 else f"market_env_recent_{idx}"
        path = models_dir / f"{version_id}.pkl"
        path.write_bytes(b"model")
        os.utime(path, (1000 + idx, 1000 + idx))

    facts_dir = tmp_path / "runtime_data" / "market_env_daily_facts"
    facts_dir.mkdir(parents=True, exist_ok=True)
    bound_fact = (
        facts_dir
        / f"market_env_daily_facts__000001.SH__{bound_version}.csv"
    )
    bound_fact.write_text(
        "trade_date,market_env_model_version_id\n"
        f"2026-07-28,{bound_version}\n",
        encoding="utf-8",
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {
            "current": {
                "config": {
                    "lgbm_ranker_market_env_model_version_ids": {
                        "stable": bound_version,
                    }
                }
            }
        },
    )

    payload = build_index(tmp_path)
    model_assets = payload["families"]["market_env_registry_models"]["assets"]
    fact_assets = payload["families"]["market_env_daily_facts"]["assets"]

    bound_model_row = next(
        row for row in model_assets if row["path"].endswith(f"{bound_version}.pkl")
    )
    bound_fact_row = next(
        row for row in fact_assets if row["path"] == bound_fact.relative_to(tmp_path).as_posix()
    )
    assert bound_model_row["status"] == "current_protected_reference"
    assert bound_fact_row["status"] == "current_protected_reference"
    assert {
        ref["source_type"] for ref in bound_model_row["references"]
    } == {"selector_market_env_binding"}


def test_retention_index_classifies_prequential_oos_as_run_scoped_directories(
    tmp_path: Path,
) -> None:
    oos_root = tmp_path / "runtime_data" / "stock_selector_prequential_oos"
    evidence_dirs = [oos_root / f"weekly_batch_{idx}" for idx in range(6)]
    for idx, evidence_dir in enumerate(evidence_dirs):
        _write_json(evidence_dir / "prequential_oos_evidence.json", {"batch": idx})
        os.utime(evidence_dir, (1000 + idx, 1000 + idx))

    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {
            "current": {
                "metadata": {
                    "prequential_oos_evidence_path": evidence_dirs[0]
                    .joinpath("prequential_oos_evidence.json")
                    .as_posix(),
                }
            }
        },
    )

    assets = build_index(tmp_path)["families"]["stock_selector_prequential_oos"]["assets"]

    assert len(assets) == 6
    assert {row["asset_kind"] for row in assets} == {"directory"}
    statuses = {Path(str(row["path"])).name: row["status"] for row in assets}
    assert statuses["weekly_batch_0"] == "current_protected_reference"
    assert statuses["weekly_batch_1"] == "unreferenced_cleanup_candidate"
    assert {
        statuses[f"weekly_batch_{idx}"] for idx in range(2, 6)
    } == {"recent_candidate"}
