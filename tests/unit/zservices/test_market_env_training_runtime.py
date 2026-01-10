from __future__ import annotations

import json
from pathlib import Path


def test_market_env_training_runtime_writes_artifacts(tmp_path: Path, monkeypatch) -> None:
    # Arrange: run in isolated cwd so we don't pollute repo runtime_data/models
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
    assert src.exists(), f"missing local SSOT sample: {src}"

    dest = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    from zservices.market_env.training_runtime import run_scheduled_market_env_training_job

    # Act
    res = run_scheduled_market_env_training_job(
        window_days=180,
        index_universe=["000300.SH"],
        trigger_source="pytest",
        extra_metadata={"num_epochs": 1, "early_stopping_patience": 1},
    )

    # Assert
    assert res["success"] is True
    version_id = res["version_id"]
    assert isinstance(version_id, str) and version_id

    manifest_path = Path(res["manifest_path"])
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["model_version_id"] == version_id
    assert "label_mapping" in manifest and isinstance(manifest["label_mapping"], dict)

    model_path = tmp_path / "models" / "registry" / "models" / f"{version_id}.pkl"
    assert model_path.exists()

    versions_path = tmp_path / "models" / "registry" / "versions.json"
    assert versions_path.exists()
    versions = json.loads(versions_path.read_text(encoding="utf-8"))
    assert version_id in versions
