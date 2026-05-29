"""
文件路径：tests/unit/backtest/test_real_daily_backtest_local_ssot.py
文件名：test_real_daily_backtest_local_ssot.py
主要功能/职责：验证 RealDailyBacktestEngine 仅使用本地 SSOT 行情（LocalLoader），不触发隐式下载。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest


def test_real_daily_backtest_uses_local_ssot_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Force a temp trad_data root so this test is hermetic and does not touch repo data.
    trad_root = tmp_path / "trad_data_root"
    monkeypatch.setenv("TRAD_DATA_DIR", str(trad_root))

    # Guardrail: if someone regresses to the default UnifiedDataManager construction path
    # (DataLoaderFactory + remote providers), we should fail fast.
    import zinfra.persistence.data_loader_factory as dlf

    def _boom() -> None:
        raise RuntimeError("DataLoaderFactory must not be used in local-SSOT backtest engine")

    monkeypatch.setattr(dlf, "get_data_loader_factory", _boom)

    from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
    from config.path_manager import PathManager
    from share.contracts.evaluation_contracts import EvaluationConfig
    from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType

    pm = cast(Any, PathManager)()
    raw = pm.get_data_dir("raw")
    symbol_dir = raw / "stock" / "stock_daily" / "symbol"
    symbol_dir.mkdir(parents=True, exist_ok=True)

    # Minimal daily OHLCV (>2 bars) for a single symbol.
    #
    # Rationale:
    # - Engine contract requires >=2 bars.
    # - Using a few bars reduces sensitivity to any upstream row-dropping transforms
    #   (without changing the semantic goal of this unit test: local SSOT only).
    df = pd.DataFrame(
        [
            {
                "trade_date": "2026-01-02",
                "symbol": "000001.SZ",
                "open": 10.0,
                "high": 10.5,
                "low": 9.8,
                "close": 10.2,
                "volume": 1000.0,
                "amount": 10000.0,
            },
            {
                "trade_date": "2026-01-03",
                "symbol": "000001.SZ",
                "open": 10.2,
                "high": 10.6,
                "low": 10.0,
                "close": 10.4,
                "volume": 1200.0,
                "amount": 12000.0,
            },
            {
                "trade_date": "2026-01-04",
                "symbol": "000001.SZ",
                "open": 10.4,
                "high": 10.7,
                "low": 10.1,
                "close": 10.3,
                "volume": 900.0,
                "amount": 9000.0,
            },
            {
                "trade_date": "2026-01-05",
                "symbol": "000001.SZ",
                "open": 10.3,
                "high": 10.8,
                "low": 10.2,
                "close": 10.6,
                "volume": 1300.0,
                "amount": 13000.0,
            },
        ]
    )
    # Atomic write to avoid any partial-read edge cases under heavy test load.
    from zinfra.utils.atomic_file_writer import AtomicFileWriter

    AtomicFileWriter.write_csv(df, symbol_dir / "000001.SZ_stock_daily.csv", index=False)

    engine = RealDailyBacktestEngine()
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.TESTING,
        symbol="000001.SZ",
        # Keep date window empty to avoid calendar-alignment requirements in this unit test.
        start_date=None,
        end_date=None,
        initial_capital=100_000.0,
    )
    out = engine.run_backtest(cfg)

    assert out["symbol"] == "000001.SZ"
    assert isinstance(out["portfolio_history"], list)
    assert len(out["portfolio_history"]) >= 2
