"""
文件路径：tests/unit/strategies/test_daily_basic_fundamental_service.py
文件名：test_daily_basic_fundamental_service.py
文件职责：保护本地 daily_basic 基本面共享服务契约，并验证 StableTrader 历史训练增强已切到这套正式口径。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from share.utils.daily_basic_fundamental_service import LocalDailyBasicFundamentalService
from strategies.ai_traders.trader_stable import StableTrader, TradingEnv


def _write_daily_basic_snapshot(
    base: Path,
    *,
    as_of_yyyymmdd: str,
    rows: list[dict[str, object]],
) -> None:
    daily_dir = base / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(
        daily_dir / f"{as_of_yyyymmdd}_fundamental.csv",
        index=False,
        encoding="utf-8",
    )


def test_local_daily_basic_fundamental_service_returns_stable_contract(tmp_path: Path) -> None:
    _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20240105",
        rows=[
            {
                "ts_code": "000001.SZ",
                "trade_date": "20240105",
                "pe": 12.0,
                "pb": 1.2,
                "ps": 2.0,
                "dv_ttm": 3.0,
            }
        ],
    )

    service = LocalDailyBasicFundamentalService(
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    )
    analysis = service.get_analysis(symbol="000001.SZ", as_of_yyyymmdd="20240105")

    assert isinstance(analysis, dict)
    assert analysis["data_mode"] == "daily_basic"
    assert float(analysis["comprehensive_score"]) > 0.0
    assert analysis["rating"] in {"A+", "A", "B", "C", "D"}
    assert analysis["advanced_valuation"]["dividend_yield"] == 0.03
    assert analysis["raw_daily_basic"] == {
        "pe": 12.0,
        "pb": 1.2,
        "ps": 2.0,
        "dv_ttm": 3.0,
    }


def test_stable_trader_integrates_daily_basic_service_without_fundamental_analyzer(tmp_path: Path) -> None:
    _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20240105",
        rows=[
            {
                "ts_code": "000001.SZ",
                "trade_date": "20240105",
                "pe": 10.0,
                "pb": 1.0,
                "ps": 2.0,
                "dv_ttm": 2.5,
            }
        ],
    )

    trader = StableTrader({"enable_fundamental": True, "enable_news_policy_features": False})
    trader._local_daily_basic_fundamental_service = LocalDailyBasicFundamentalService(
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    )
    df = pd.DataFrame(
        {
            "open": np.linspace(10.0, 11.0, 3),
            "high": np.linspace(10.2, 11.2, 3),
            "low": np.linspace(9.8, 10.8, 3),
            "close": np.linspace(10.1, 11.1, 3),
            "volume": np.linspace(1000.0, 1100.0, 3),
        },
        index=pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-05"]),
    )

    out = trader._integrate_fundamental_analysis(df, "000001.SZ")

    assert trader.fundamental_analyzer is None
    assert "overall_score" in out.columns
    assert float(out.iloc[-1]["overall_score"]) > 0.0
    assert float(out.iloc[-1]["pe_ratio"]) == 10.0
    assert float(out.iloc[-1]["pb_ratio"]) == 1.0


def test_trading_env_global_scaler_accepts_daily_basic_service_without_analyzer(
    tmp_path: Path,
) -> None:
    _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20240105",
        rows=[
            {
                "ts_code": "000001.SZ",
                "trade_date": "20240105",
                "pe": 9.5,
                "pb": 1.1,
                "ps": 1.8,
                "dv_ttm": 2.2,
            }
        ],
    )

    service = LocalDailyBasicFundamentalService(
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    )
    df = pd.DataFrame(
        {
            "open": np.linspace(10.0, 14.0, 90),
            "high": np.linspace(10.2, 14.2, 90),
            "low": np.linspace(9.8, 13.8, 90),
            "close": np.linspace(10.1, 14.1, 90),
            "volume": np.linspace(1000.0, 5000.0, 90),
            "symbol": ["000001.SZ"] * 90,
        },
        index=pd.date_range("2024-01-01", periods=90, freq="D"),
    )

    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=True,
        fundamental_service=service,
        fundamental_analyzer=None,
        state_standardization_mode="global",
    )

    state, _ = env.reset()

    assert env.fundamental_analyzer is None
    assert env.fundamental_service is service
    assert env.scaler.n_features_in_ == len(env.feature_names) - len(env.portfolio_features)
    assert len(state) == len(env.feature_names)
    assert np.isfinite(state).all()
    assert not np.allclose(state, 0.0)
