"""
Path: tests/zinfra/persistence/test_filesystem_model_persistence_sb3_compat.py
Role: Regression tests for SB3 model persistence compatibility.

Why:
- 历史版本的 FileSystemModelPersistence 会把 SB3 原生 zip 伪装成 .pkl 再二次压缩，
  导致加载阶段 pickle 崩溃（persistent id）。
- 现在需要同时兼容：
  1) legacy: zip( inner_file="*.tmp.pkl" but bytes are actually an SB3 zip )
  2) new: model file is directly the SB3 zip
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence


@pytest.mark.slow
def test_load_legacy_wrapped_sb3_zip(tmp_path: Path) -> None:
    """Legacy wrapper (zip -> *.tmp.pkl containing SB3 zip bytes) should be loadable."""
    gym = pytest.importorskip("gymnasium")
    sb3 = pytest.importorskip("stable_baselines3")

    env = gym.make("CartPole-v1")
    model = sb3.PPO("MlpPolicy", env, n_steps=8, batch_size=8, n_epochs=1, learning_rate=1e-3, seed=0)

    # Build an SB3 zip bytes payload
    sb3_base = tmp_path / "sb3_model"
    model.save(sb3_base)
    sb3_zip_bytes = sb3_base.with_suffix(".zip").read_bytes()

    # Create persistence structure
    persistence = FileSystemModelPersistence(base_dir=tmp_path / "persist", compress_models=True, auto_backup=False)
    model_id = "trader_rl_stable_2026-01-18_test_legacy"
    model_zip_path = Path(persistence.base_dir) / "models" / f"{model_id}.zip"
    meta_path = Path(persistence.base_dir) / "metadata" / f"{model_id}.json"

    # Legacy wrapper: outer zip contains one "*.tmp.pkl" entry whose bytes are an SB3 zip
    with zipfile.ZipFile(model_zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{model_id}.tmp.pkl", sb3_zip_bytes)

    meta_path.write_text(
        json.dumps({"algo": "PPO", "as_of_date": "2026-01-18", "trader_type": "stable"}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )

    loaded = persistence.load_model(model_id)
    assert loaded is not None
    assert hasattr(loaded, "predict")


@pytest.mark.slow
def test_save_and_load_sb3_direct_zip(tmp_path: Path) -> None:
    """New format: saving an SB3 model should store the SB3 zip directly and be loadable."""
    gym = pytest.importorskip("gymnasium")
    sb3 = pytest.importorskip("stable_baselines3")

    env = gym.make("CartPole-v1")
    model = sb3.PPO("MlpPolicy", env, n_steps=8, batch_size=8, n_epochs=1, learning_rate=1e-3, seed=0)

    persistence = FileSystemModelPersistence(base_dir=tmp_path / "persist2", compress_models=True, auto_backup=False)
    model_id = "trader_rl_stable_2026-02-11_test_new"
    persistence.save_model(model=model, model_id=model_id, metadata={"algo": "PPO", "as_of_date": "2026-02-11"})

    loaded = persistence.load_model(model_id)
    assert loaded is not None
    assert hasattr(loaded, "predict")
