from __future__ import annotations

import numpy as np
import pandas as pd


def _make_ohlcv_df(n: int = 240) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=int(n), freq="D")
    base = np.linspace(100.0, 120.0, int(n), dtype=float)
    df = pd.DataFrame(
        {
            "open": base,
            "high": base * 1.01,
            "low": base * 0.99,
            "close": base * 1.001,
            "volume": np.full(int(n), 1_000_000.0, dtype=float),
        },
        index=idx,
    )
    df.index.name = "date"
    return df


def test_trading_env_get_state_is_not_affected_by_future_data_window_mode() -> None:
    """Anti-peek（防偷窥，人话：不能偷看未来数据作弊）：

    只修改“未来部分”的 OHLCV，不应影响同一 current_step 下的 _get_state() 输出。

    失败后果（贴近赚钱）：训练会“回测看起来很赚钱”，但因为用到了未来信息，实盘必然失效。
    """

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df1 = _make_ohlcv_df(n=260)
    df2 = df1.copy(deep=True)

    window_size = 30
    current_step = 60
    future_start = int(current_step + window_size + 5)

    # Drastically change only the "future" tail.
    df2.iloc[future_start:, df2.columns.get_loc("close")] = df2["close"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, df2.columns.get_loc("open")] = df2["open"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, df2.columns.get_loc("high")] = df2["high"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, df2.columns.get_loc("low")] = df2["low"].iloc[future_start:] * 10.0
    df2.iloc[future_start:, df2.columns.get_loc("volume")] = df2["volume"].iloc[future_start:] * 0.1

    env1 = TradingEnv(
        data=df1,
        window_size=window_size,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        state_standardization_mode="window",
    )
    env2 = TradingEnv(
        data=df2,
        window_size=window_size,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        state_standardization_mode="window",
    )

    _obs, _info = env1.reset(seed=42)
    _obs, _info = env2.reset(seed=42)

    env1.current_step = int(current_step)
    env2.current_step = int(current_step)

    s1 = np.asarray(env1._get_state(), dtype=float)
    s2 = np.asarray(env2._get_state(), dtype=float)
    assert s1.shape == s2.shape
    assert np.allclose(s1, s2, atol=1e-10, rtol=0.0)


def test_trading_env_get_state_window_cache_keeps_same_observation_semantics() -> None:
    """窗口缓存加速不能改变 observation 语义。

    人话：我们只是让训练更快，不能把模型“看到的盘面信息”偷偷改掉；
    否则虽然跑得快了，但训练结果可能变味，影响后面判断谁更会赚钱。
    """

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_ohlcv_df(n=260)
    df["sector_pct_change"] = np.linspace(-0.03, 0.05, len(df), dtype=float)
    df["sector_turnover_rate"] = np.linspace(1.0, 3.0, len(df), dtype=float)
    df["sector_count"] = np.full(len(df), 2.0, dtype=float)
    df["industry_net_amount"] = np.linspace(1_000.0, 2_000.0, len(df), dtype=float)
    df["industry_net_amount_rate"] = np.linspace(-0.01, 0.02, len(df), dtype=float)
    df["concept_net_amount"] = np.linspace(500.0, 800.0, len(df), dtype=float)
    df["concept_net_amount_rate"] = np.linspace(-0.02, 0.01, len(df), dtype=float)
    df["cyq_winner_rate"] = np.linspace(0.2, 0.8, len(df), dtype=float)
    df["cyq_cost_50pct"] = np.linspace(95.0, 105.0, len(df), dtype=float)
    df["cyq_cost_band_width"] = np.linspace(3.0, 6.0, len(df), dtype=float)
    df["cyq_price_to_cost50"] = np.linspace(-0.1, 0.1, len(df), dtype=float)
    df["market_environment_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    df["market_env_confidence"] = np.linspace(0.4, 0.9, len(df), dtype=float)
    df["market_risk_level_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    df["market_trend_direction_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    df["market_trend_strength"] = np.linspace(-0.5, 0.8, len(df), dtype=float)
    df["market_volatility_state_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)

    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        fundamental_analyzer=None,
        state_standardization_mode="window",
    )

    _obs, _info = env.reset(seed=7)
    env.current_step = 40

    start = env.current_step
    end = start + env.window_size
    window_data = env.data.iloc[start:end]

    technical_cols = env.technical_features
    technical_state = window_data[technical_cols].iloc[-1].values.astype(float)
    tech_mean = window_data[technical_cols].astype(float).mean(axis=0).values.astype(float)
    tech_std = window_data[technical_cols].astype(float).std(axis=0, ddof=0).values.astype(float)
    technical_state = (technical_state - tech_mean) / (tech_std + 1e-6)

    sector_cols = env.sector_features
    sector_state = window_data[sector_cols].iloc[-1].values.astype(float)
    sector_mean = window_data[sector_cols].astype(float).mean(axis=0).values.astype(float)
    sector_std = window_data[sector_cols].astype(float).std(axis=0, ddof=0).values.astype(float)
    sector_state = (sector_state - sector_mean) / (sector_std + 1e-6)

    cyq_cols = env.cyq_features
    cyq_state = window_data[cyq_cols].iloc[-1].values.astype(float)
    cyq_mean = window_data[cyq_cols].astype(float).mean(axis=0).values.astype(float)
    cyq_std = window_data[cyq_cols].astype(float).std(axis=0, ddof=0).values.astype(float)
    cyq_state = (cyq_state - cyq_mean) / (cyq_std + 1e-6)

    market_env_cols = env.market_env_features
    market_env_state = window_data[market_env_cols].iloc[-1].values.astype(float)

    fundamental_state = env._get_fundamental_features()
    portfolio_state = env._get_portfolio_features(window_data=window_data)
    expected = np.concatenate(
        [
            technical_state,
            fundamental_state,
            sector_state,
            cyq_state,
            market_env_state,
            portfolio_state,
        ]
    )
    expected = np.nan_to_num(expected, nan=0.0, posinf=0.0, neginf=0.0)

    actual = np.asarray(env._get_state(), dtype=float)
    assert actual.shape == expected.shape
    assert np.allclose(actual, expected, atol=1e-8, rtol=0.0)


def test_trading_env_get_state_keeps_market_env_probe_semantics() -> None:
    """market12 probe 加速不能改 observation 语义。

    人话：哪怕我们把 market_env 的读取从 DataFrame 切片改成缓存数组，
    模型看到的 4 个 probe 因子也必须和旧口径完全一致。
    """

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv
    from strategies.ai_traders.trader_stable_observation import D1_MARKET_ENV_PROBE_FEATURE_NAMES

    df = _make_ohlcv_df(n=260)
    for idx, col in enumerate(D1_MARKET_ENV_PROBE_FEATURE_NAMES):
        df[col] = np.linspace(-0.2 + idx * 0.1, 0.3 + idx * 0.1, len(df), dtype=float)

    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        enable_market_env_probe_features=True,
        fundamental_analyzer=None,
        state_standardization_mode="window",
    )

    _obs, _info = env.reset(seed=11)
    env.current_step = 35

    start = env.current_step
    end = start + env.window_size
    window_data = env.data.iloc[start:end]

    technical_cols = env.technical_features
    technical_state = window_data[technical_cols].iloc[-1].values.astype(float)
    tech_mean = window_data[technical_cols].astype(float).mean(axis=0).values.astype(float)
    tech_std = window_data[technical_cols].astype(float).std(axis=0, ddof=0).values.astype(float)
    technical_state = (technical_state - tech_mean) / (tech_std + 1e-6)

    probe_cols = env.market_env_probe_features
    probe_state = window_data[probe_cols].iloc[-1].values.astype(float)

    fundamental_state = env._get_fundamental_features()
    portfolio_state = env._get_portfolio_features(window_data=window_data)
    expected = np.concatenate([technical_state, fundamental_state, probe_state, portfolio_state])
    expected = np.nan_to_num(expected, nan=0.0, posinf=0.0, neginf=0.0)

    actual = np.asarray(env._get_state(), dtype=float)
    assert actual.shape == expected.shape
    assert np.allclose(actual, expected, atol=1e-8, rtol=0.0)
