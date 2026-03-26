"""
Path: tests/zservices/training/test_rl_training_holdout.py
Role: Test holdout validation set split in RL training runtime —
      selection_fact must contain holdout_count > 0 and broad_train_count < broad_symbol_count.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from zservices.training.rl_training_runtime import run_scheduled_trader_rl_training_job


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


def test_holdout_split_recorded_in_manifest(tmp_path: Path) -> None:
    """Manifest selection must record holdout_count and broad_train_count."""
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    # Need enough symbols for a meaningful holdout split (20% of 10 = 2)
    symbols = [f"00000{i}.SZ" for i in range(10)]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    cand = {"candidate_symbols_by_trader": {"stable": symbols}}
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
            "max_broad_symbols": 10,
            "max_fine_symbols": 10,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 42,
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
