"""
Path: tests/zservices/training/test_rl_training_runtime.py
Role: minimal contract test for trader RL training runtime (facts-only, local inputs)
"""

from __future__ import annotations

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


def test_rl_training_runtime_writes_manifest_and_history(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    # Candidate SSOT snapshot (fine stage)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()
    history_path = Path(str(res.get("history_path")))
    assert history_path.exists()
    assert res.get("artifact_id")
