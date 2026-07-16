"""
文件路径：tests/unit/test_serving_model_snapshots.py
文件名：test_serving_model_snapshots.py
文件职责：验证 RL serving 模型快照只保留最近 2 代，并同步本地与 Git 导出目录。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.training import serving_model_snapshots as mod


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_candidate(runtime_dir: Path, *, artifact_id: str, updated_at: str, run_id: str) -> None:
    manifest_path = runtime_dir / "training_runs" / run_id / "manifest.json"
    _write_json(
        manifest_path,
        {
            "metadata": {
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                "feature_set_id": f"feature_{artifact_id}",
            }
        },
    )
    _write_json(
        manifest_path.parent / "selection_symbols.json",
        {"symbols": ["000001.SZ"], "artifact_id": artifact_id},
    )
    (manifest_path.parent / "formal_reference_eval" / "replay.txt").parent.mkdir(parents=True, exist_ok=True)
    (manifest_path.parent / "formal_reference_eval" / "replay.txt").write_text("not a recovery input", encoding="utf-8")
    _write_json(
        runtime_dir / "trader_rl_incumbent_registry.json",
        {
            "schema_version": 1,
            "updated_at_utc": updated_at,
            "incumbents": {
                "stable": {
                    "artifact_id": artifact_id,
                    "trader_type": "stable",
                    "manifest_path": str(manifest_path.as_posix()),
                    "updated_at_utc": updated_at,
                    "summary": {"score": artifact_id},
                }
            },
        },
    )


def test_sync_rl_serving_model_snapshots_keeps_latest_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    artifacts_dir = tmp_path / "artifacts"
    local_root = tmp_path / "runtime_data" / "model_snapshots" / "rl_trader"
    git_root = tmp_path / "serving_model_snapshots" / "rl_trader"

    artifact_paths: dict[str, tuple[Path, Path]] = {}
    for artifact_id in ("art1", "art2", "art3"):
        model_path = artifacts_dir / f"{artifact_id}.zip"
        metadata_path = artifacts_dir / f"{artifact_id}.json"
        model_path.parent.mkdir(parents=True, exist_ok=True)
        model_path.write_text(f"model-{artifact_id}", encoding="utf-8")
        metadata_path.write_text(f'{{"artifact_id":"{artifact_id}"}}\n', encoding="utf-8")
        artifact_paths[artifact_id] = (model_path, metadata_path)

    monkeypatch.setattr(mod, "_resolve_artifact_paths", lambda artifact_id: artifact_paths[str(artifact_id)])

    _write_candidate(runtime_dir, artifact_id="art1", updated_at="2026-03-20T00:00:00Z", run_id="run_art1")
    out1 = mod.sync_rl_serving_model_snapshots_for_trader(
        trader_type="stable",
        runtime_dir=runtime_dir,
        local_root=local_root,
        git_root=git_root,
        keep_last_n=2,
    )
    assert out1["kept"] == 1

    _write_candidate(runtime_dir, artifact_id="art2", updated_at="2026-03-21T00:00:00Z", run_id="run_art2")
    out2 = mod.sync_rl_serving_model_snapshots_for_trader(
        trader_type="stable",
        runtime_dir=runtime_dir,
        local_root=local_root,
        git_root=git_root,
        keep_last_n=2,
    )
    assert out2["kept"] == 2

    _write_candidate(runtime_dir, artifact_id="art3", updated_at="2026-03-22T00:00:00Z", run_id="run_art3")
    out3 = mod.sync_rl_serving_model_snapshots_for_trader(
        trader_type="stable",
        runtime_dir=runtime_dir,
        local_root=local_root,
        git_root=git_root,
        keep_last_n=2,
    )

    assert out3["status"] == "success"
    assert out3["kept"] == 2
    assert out3["dropped"] == 1

    local_index = json.loads((local_root / "index.json").read_text(encoding="utf-8"))
    git_index = json.loads((git_root / "index.json").read_text(encoding="utf-8"))
    local_rows = local_index["traders"]["stable"]
    git_rows = git_index["traders"]["stable"]
    assert [row["artifact_id"] for row in local_rows] == ["art3", "art2"]
    assert [row["artifact_id"] for row in git_rows] == ["art3", "art2"]

    for snapshot_root in (local_root, git_root):
        art3_snapshot = next(path for path in snapshot_root.rglob("*") if path.is_dir() and path.name.endswith("__art3"))
        bundle = json.loads((art3_snapshot / "recovery_bundle.json").read_text(encoding="utf-8"))
        assert (art3_snapshot / "artifact" / "art3.zip").exists()
        assert (art3_snapshot / "artifact" / "art3.json").exists()
        assert (art3_snapshot / "manifest.json").exists()
        assert (art3_snapshot / "selection_symbols.json").exists()
        assert bundle["schema_version"] == 1
        assert bundle["artifact_id"] == "art3"
        assert bundle["source_registry_entry"]["artifact_id"] == "art3"
        assert {file_row["relative_path"] for file_row in bundle["files"]} == {
            "artifact/art3.zip",
            "artifact/art3.json",
            "manifest.json",
            "selection_symbols.json",
        }
        assert not (art3_snapshot / "training_run").exists()
        assert not any(path.name == "formal_reference_eval" for path in art3_snapshot.rglob("*"))

    assert not any("art1" in str(p) for p in local_root.rglob("*"))
    assert not any("art1" in str(p) for p in git_root.rglob("*"))
