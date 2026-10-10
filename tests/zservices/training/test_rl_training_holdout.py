"""
Path: tests/zservices/training/test_rl_training_holdout.py
Role: Test holdout validation set split in RL training runtime -
      selection_fact must contain holdout_count > 0 and broad_train_count < broad_symbol_count.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from zservices.training.rl_training_runtime import _split_broad_symbols_for_training, run_scheduled_trader_rl_training_job

RL_TRAINING_HOLDOUT_CALLBACK_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)


class _FastFakeAlgo:
    def __init__(self, _policy, env, **_kwargs) -> None:
        self.env = env
        self.num_timesteps = 0

    def learn(self, total_timesteps: int, callback=None, reset_num_timesteps: bool = True):
        total_timesteps = int(total_timesteps or 0)
        if reset_num_timesteps:
            self.num_timesteps = 0
        if callback is not None:
            try:
                callback.num_timesteps = int(self.num_timesteps)
                callback._on_training_start()
                callback.num_timesteps = int(self.num_timesteps) + int(total_timesteps)
                callback._on_step()
                callback._on_training_end()
            except RL_TRAINING_HOLDOUT_CALLBACK_EXCEPTIONS:
                pass
        self.num_timesteps = int(self.num_timesteps) + int(total_timesteps)
        return self

    def set_env(self, env) -> None:
        self.env = env

    def get_env(self):
        return self

    def seed(self, seed: int) -> list[int]:
        self.bound_environment_seed = int(seed)
        return [int(seed)]

    def predict(self, _observation, state=None, episode_start=None, deterministic: bool = True):
        import numpy as np

        _ = episode_start, deterministic
        action_space = getattr(self.env, "action_space", None)
        num_envs = int(getattr(self.env, "num_envs", 1) or 1)
        if hasattr(action_space, "n"):
            action = np.zeros((num_envs,), dtype=int) if num_envs > 1 else 0
            return action, state
        shape = tuple(getattr(action_space, "shape", ()) or ())
        base = np.zeros(shape, dtype=np.float32)
        action = np.repeat(base[None, ...], num_envs, axis=0) if num_envs > 1 else base
        return action, state


def _install_fast_training_stub(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._select_algo",
        lambda *_args, **_kwargs: (_FastFakeAlgo, {}),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.save_model",
        lambda self, *, model_key, model_obj, metadata=None: f"{model_key}__fake_artifact",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        lambda self, *, artifact_id, metadata: None,
    )


def _install_fast_eval_flow_stub(monkeypatch, tmp_path: Path) -> None:
    def _fake_eval_flow(*, runtime_context: dict) -> dict:
        meta = dict(runtime_context["meta"])
        artifact_id = "fake_eval_artifact"
        return {
            "meta": meta,
            "optimization_context": {},
            "eval_metrics": {"success": True, "stubbed": True},
            "quality_passed": True,
            "quality_gate_payload": {"passed": True, "stubbed": True},
            "evidence_gate": {"status": "stubbed"},
            "challenger_compare_summary": {"status": "stubbed"},
            "challenger_compare_score": 0.0,
            "compare_incumbent_candidate": None,
            "promotion_decision": {"decision": "test_stub", "promoted": False},
            "bootstrap_incumbent_decision": {"decision": "test_stub"},
            "artifact_id": artifact_id,
            "final_artifact_metadata": {
                "manifest_path": str(tmp_path / "manifest.json"),
                "metadata_state": "final",
            },
            "learning_fields_shadow_path": str(tmp_path / "learning_fields_shadow.json"),
            "learning_fields_shadow_summary": {"status": "stubbed"},
            "completed_manifest_stages": {
                "stage1": {"timesteps": 0, "broad_stats": {}},
                "stage2": {"timesteps": 0, "fine_stats": {}},
                "artifact": {"model_key": "fake_model", "artifact_id": artifact_id},
            },
            "completed_manifest_metrics": {
                "eval": {"success": True, "stubbed": True},
                "quality_gate": {"passed": True, "stubbed": True},
                "evidence_gate": {"status": "stubbed"},
                "compare": {
                    "challenger_summary": {"status": "stubbed"},
                    "challenger_score": 0.0,
                    "incumbent_candidate": None,
                    "optimization_context": {},
                    "promotion_decision": {"decision": "test_stub", "promoted": False},
                },
            },
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._helper_run_post_training_eval_flow_from_runtime_context",
        _fake_eval_flow,
    )


def test_split_broad_symbols_for_training_keeps_semantics_but_centralizes_logic() -> None:
    symbols = [f"{i:06d}.SZ" for i in range(1, 11)]
    out = _split_broad_symbols_for_training(
        broad_symbols=symbols,
        broad_map={sym: pd.DataFrame({"close": [1.0]}) for sym in symbols},
        seed=42,
        holdout_ratio=0.2,
    )

    assert out["holdout_strategy"] == "seeded_ratio_split_v1"
    assert out["holdout_ratio"] == 0.2
    assert len(out["holdout_symbols"]) == 2
    assert len(out["broad_train_symbols"]) == 8
    assert set(out["holdout_symbols"]).isdisjoint(set(out["broad_train_symbols"]))


def _write_stock_daily_csv(path: Path, symbol: str, *, n: int = 220) -> None:
    dates = pd.date_range("2025-01-01", periods=int(n), freq="D")
    close = pd.Series(range(10, 10 + int(n)), index=dates, dtype=float)
    df = pd.DataFrame(
        {
            "symbol": symbol,
            "date": dates.date.astype(str),
            "open": close * 1.0,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1000.0,
            "amount": 1000.0,
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_holdout_split_recorded_in_manifest(tmp_path: Path, monkeypatch) -> None:
    """Manifest selection must record holdout_count and broad_train_count."""
    _install_fast_training_stub(monkeypatch)
    _install_fast_eval_flow_stub(monkeypatch, tmp_path)
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setenv("RL_TRAINING_PREPARED_CACHE_ROOT", str(tmp_path / "rl_training_prepared_cache"))

    # Need enough symbols for a meaningful holdout split (20% of 10 = 2)
    symbols = [f"{i:06d}.SZ" for i in range(1, 11)]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    cand = {
        "request": {
            "as_of_date": "2025-08-01",
            "trader_types": ["stable"],
        },
        "candidate_symbols_by_trader": {"stable": symbols},
    }
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        json.dumps(cand) + "\n", encoding="utf-8"
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "as_of_date": "2025-08-01",
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "enable_market_env_features": False,
            "enable_stock_behavior_features": False,
            "max_broad_symbols": 10,
            "max_fine_symbols": 10,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 50_000.0,
            "seed": 42,
            "disable_incumbent_resolution": True,
            "registry_write_enabled": False,
        },
    )

    assert res.get("success") is True

    manifest_path = Path(str(res.get("manifest_path")))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    selection = manifest.get("selection", {})

    assert "holdout_count" in selection, "selection must contain holdout_count"
    assert "broad_train_count" in selection, "selection must contain broad_train_count"

    broad_total = selection["broad_symbol_count"]
    holdout = selection["holdout_count"]
    train = selection["broad_train_count"]

    assert holdout > 0, "holdout_count must be > 0"
    assert train > 0, "broad_train_count must be > 0"
    assert train + holdout == broad_total, "train + holdout must equal total broad symbols"
