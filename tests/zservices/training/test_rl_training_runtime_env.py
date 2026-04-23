"""
Path: tests/zservices/training/test_rl_training_runtime_env.py
File: test_rl_training_runtime_env.py
Role: environment, action-space, and execution-summary coverage for trader RL training runtime
"""

from __future__ import annotations

# ruff: noqa: F403,F405
from tests.zservices.rl_training_runtime_test_support import *


def test_seat_portfolio_env_net_fee_reward_subtracts_rate_only_fee() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
    )

    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    assert list(info.get("symbols") or []) == ["000001.SZ"]
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([1], dtype=int))

    trades = [t for t in list(step_info.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert len(trades) == 1
    executed_value = float(trades[0].get("value") or 0.0)
    expected_fee = max(executed_value * 0.00018, 5.0)
    assert str(step_info.get("fee_reward_model") or "") == "broker_min5_v1"
    assert abs(float(step_info.get("estimated_fee_value") or 0.0) - expected_fee) < 1e-9
    assert abs(float(step_info.get("estimated_fee_ratio") or 0.0) - (expected_fee / 10_000.0)) < 1e-12
    assert abs(float(reward) - (-(expected_fee / 10_000.0))) < 1e-12


def test_seat_portfolio_env_applies_light_holding_count_penalty_and_records_summary() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        reward_mode="log_return",
        preferred_holding_count_min=1,
        preferred_holding_count_max=1,
        holding_count_penalty_coef=0.01,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    _obs2, reward, _terminated, _truncated, step_info = env.step(np.asarray([0], dtype=int))

    summary = dict(step_info.get("holding_style_summary") or {})
    assert summary["band_status"] == "below_min"
    assert summary["current_holding_count"] == 0
    assert summary["holding_count_distance"] == 1
    assert abs(float(step_info.get("holding_count_penalty") or 0.0) - 0.01) < 1e-9
    assert float(reward) < 0.0


def test_seat_portfolio_env_reuses_market_state_cache_within_same_step(monkeypatch) -> None:
    import numpy as np
    from strategies.ai_traders import trader_stable as trader_stable_mod

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    call_counter = {"count": 0}
    original_get_state = trader_stable_mod.TradingEnv._get_state

    def _wrapped_get_state(self, *args, **kwargs):
        call_counter["count"] += 1
        return original_get_state(self, *args, **kwargs)

    monkeypatch.setattr(trader_stable_mod.TradingEnv, "_get_state", _wrapped_get_state)

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._clear_runtime_observation_caches()
    call_counter["count"] = 0

    env._build_state()
    env._build_state()
    assert call_counter["count"] == 1

    env._current_step = 1
    env._build_state()
    assert call_counter["count"] == 2


def test_seat_portfolio_env_build_state_reuses_symbol_runtime_view_within_single_call(monkeypatch) -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions["000001.SZ"] = 100.0
    env._avg_costs["000001.SZ"] = 10.0
    env._purchase_dates["000001.SZ"] = [(pd.Timestamp("2025-01-10"), 100.0)]

    sellable_counter = {"count": 0}
    risk_counter = {"count": 0}
    original_get_sellable_shares = env._get_sellable_shares
    original_risk_check = env._risk_manager.check_stop_loss_take_profit

    def _wrapped_get_sellable_shares(*args, **kwargs):
        sellable_counter["count"] += 1
        return original_get_sellable_shares(*args, **kwargs)

    def _wrapped_risk_check(*args, **kwargs):
        risk_counter["count"] += 1
        return original_risk_check(*args, **kwargs)

    monkeypatch.setattr(env, "_get_sellable_shares", _wrapped_get_sellable_shares)
    monkeypatch.setattr(env._risk_manager, "check_stop_loss_take_profit", _wrapped_risk_check)

    env._build_state()

    assert sellable_counter["count"] == 1
    assert risk_counter["count"] == 1


def test_multi_symbol_trading_env_reuses_cached_symbol_envs(monkeypatch) -> None:
    import numpy as np
    import pandas as pd
    from gymnasium import spaces

    init_calls: list[str] = []

    class StubTradingEnv:
        def __init__(
            self,
            *,
            data: pd.DataFrame,
            window_size: int,
            initial_balance: float,
            trader_id: str,
            risk_manager=None,
            enable_dynamic_risk_scaling: bool = True,
            enable_fundamental: bool = False,
            enable_sector_features: bool = False,
            enable_cyq_features: bool = False,
            enable_market_env_features: bool = False,
            fundamental_analyzer=None,
            reward_mode: str = "log_return",
            turnover_penalty_coef: float = 0.0,
            invalid_action_penalty: float = 0.0,
            state_standardization_mode: str = "window",
        ) -> None:
            _ = (
                window_size,
                initial_balance,
                trader_id,
                risk_manager,
                enable_dynamic_risk_scaling,
                enable_fundamental,
                enable_sector_features,
                enable_cyq_features,
                enable_market_env_features,
                fundamental_analyzer,
                reward_mode,
                turnover_penalty_coef,
                invalid_action_penalty,
                state_standardization_mode,
            )
            init_calls.append(str(data["symbol"].iloc[-1]))
            self.observation_space = spaces.Box(low=-np.inf, high=np.inf, shape=(3,), dtype=np.float32)
            self.action_space = spaces.Discrete(3)
            self.risk_manager = risk_manager
            self.risk_params = {"max_position_size": 0.8}

        def reset(self, seed=None):
            _ = seed
            return np.zeros(3, dtype=np.float32), {}

        def step(self, action):
            _ = action
            return np.zeros(3, dtype=np.float32), 0.0, True, False, {}

        def get_performance_metrics(self):
            return {}

    monkeypatch.setattr("strategies.ai_traders.trader_stable_legacy_env.TradingEnv", StubTradingEnv)

    dates = pd.date_range("2025-01-01", periods=40, freq="D")
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": np.linspace(10.0, 20.0, len(dates)),
            "high": np.linspace(10.5, 20.5, len(dates)),
            "low": np.linspace(9.5, 19.5, len(dates)),
            "close": np.linspace(10.0, 20.0, len(dates)),
            "volume": np.full(len(dates), 1000.0),
            "ma5": np.linspace(10.0, 20.0, len(dates)),
            "ma10": np.linspace(10.0, 20.0, len(dates)),
            "ma20": np.linspace(10.0, 20.0, len(dates)),
            "ma60": np.linspace(10.0, 20.0, len(dates)),
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": np.linspace(10.0, 20.0, len(dates)),
            "middleband": np.linspace(10.0, 20.0, len(dates)),
            "lowerband": np.linspace(10.0, 20.0, len(dates)),
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _MultiSymbolTradingEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    env.reset(seed=1)
    env.reset(seed=1)
    env.reset(seed=1)

    assert init_calls == ["000001.SZ"]


def test_seat_portfolio_env_supports_multi_asset_observation_and_actions() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str, base: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": np.linspace(base, base + 10.0, len(dates)),
                "high": np.linspace(base + 0.5, base + 10.5, len(dates)),
                "low": np.linspace(base - 0.5, base + 9.5, len(dates)),
                "close": np.linspace(base, base + 10.0, len(dates)),
                "volume": np.full(len(dates), 1000.0),
                "ma5": np.linspace(base, base + 10.0, len(dates)),
                "ma10": np.linspace(base, base + 10.0, len(dates)),
                "ma20": np.linspace(base, base + 10.0, len(dates)),
                "ma60": np.linspace(base, base + 10.0, len(dates)),
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": np.linspace(base, base + 10.0, len(dates)),
                "middleband": np.linspace(base, base + 10.0, len(dates)),
                "lowerband": np.linspace(base, base + 10.0, len(dates)),
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", 10.0),
            "000002.SZ": _df("000002.SZ", 20.0),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )

    obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert tuple(env.action_space.nvec.tolist()) == (5, 5)
    assert list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]
    assert obs.shape == env.observation_space.shape

    obs2, reward, terminated, truncated, step_info = env.step(np.asarray([1, 0], dtype=int))
    assert obs2.shape == env.observation_space.shape
    assert isinstance(float(reward), float)
    assert terminated is False
    assert truncated is False
    trades = step_info.get("trades") if isinstance(step_info, dict) else None
    assert isinstance(trades, list)
    assert any(str((t or {}).get("action") or "") == "buy" for t in trades if isinstance(t, dict))


def test_seat_portfolio_env_supports_configurable_target_buckets() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str, base: float) -> pd.DataFrame:
        close = np.linspace(base, base + 5.0, len(dates))
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", 10.0),
            "000002.SZ": _df("000002.SZ", 20.0),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        target_position_buckets=[0.0, 0.1, 0.3, 0.6, 0.85, 1.0],
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    _obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert tuple(env.action_space.nvec.tolist()) == (6, 6)
    assert list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]


def test_seat_portfolio_env_allocates_cash_proportionally_across_buy_requests() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")

    def _df(symbol: str) -> pd.DataFrame:
        close = np.full(len(dates), 10.0)
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    obs, info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    assert obs.shape == env.observation_space.shape
    assert list(info.get("symbols") or []) == ["000001.SZ", "000002.SZ"]

    _obs2, _reward, _terminated, _truncated, step_info = env.step(np.asarray([4, 4], dtype=int))
    trades = [t for t in list(step_info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))]
    assert len(trades) == 2
    values = sorted(float(t.get("value") or 0.0) for t in trades)
    assert abs(float(step_info.get("buy_allocation_scale") or 0.0) - 0.625) < 1e-6
    assert abs(values[0] - 5000.0) < 1e-6
    assert abs(values[1] - 5000.0) < 1e-6
    buy_summary = step_info.get("buy_execution_summary") if isinstance(step_info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 10000.0) < 1e-6
    assert abs(float(buy_summary.get("fill_ratio_total") or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_tracks_avg_cost_and_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs1, _reward1, _terminated1, _truncated1, info1 = env.step(np.asarray([4], dtype=int))
    trades1 = [t for t in list(info1.get("trades") or []) if isinstance(t, dict) and bool(t.get("executed"))]
    assert trades1
    assert abs(float(env._avg_costs.get("000001.SZ") or 0.0) - 10.0) < 1e-6

    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_pressure = info2.get("risk_pressure_summary") if isinstance(info2, dict) else {}
    runtime_state = info2.get("risk_manager_runtime_state") if isinstance(info2, dict) else {}
    per_symbol = (risk_pressure or {}).get("per_symbol") if isinstance(risk_pressure, dict) else {}
    row = (per_symbol or {}).get("000001.SZ") if isinstance(per_symbol, dict) else {}
    assert isinstance(row, dict)
    assert bool((runtime_state or {}).get("has_error")) is False
    assert str(row.get("signal") or "") == "stop_loss"
    assert 0.0 < float(row.get("avg_cost") or 0.0) <= 10.0
    assert float(info2.get("risk_pressure_reward_adjustment") or 0.0) < 0.0
    assert float(reward2) < 0.0
    env._current_step += 1
    obs3 = env._build_state()
    seat_summary_count = 13
    seat_summary = obs3[-seat_summary_count:]
    assert float(seat_summary[4] or 0.0) > 0.0
    assert float(seat_summary[10] or 0.0) > 0.0
    slot_context = obs3[-(seat_summary_count + 7):-seat_summary_count]
    assert len(slot_context) == 7
    assert float(slot_context[0] or 0.0) > 0.0
    assert float(slot_context[2] or 0.0) < 0.0
    assert float(slot_context[3] or 0.0) == 1.0
    assert float(slot_context[4] or 0.0) == 0.0
    assert float(slot_context[5] or 0.0) > 1.0
    assert float(slot_context[6] or 0.0) == 0.0


def test_multi_symbol_env_records_runtime_risk_manager_state_error() -> None:
    import numpy as np

    class _BrokenRiskManager:
        asset_specific_risk = {}
        config = {}
        def __init__(self) -> None:
            self.calls = 0

        def get_trader_risk_params(self, _trader_id: str) -> dict:
            self.calls += 1
            if self.calls >= 2:
                raise RuntimeError("runtime_risk_params_failed")
            return {"max_position_size": 0.2}

        def check_stop_loss_take_profit(self, *, asset_id: str, entry_price: float, current_price: float):
            _ = (asset_id, entry_price, current_price)
            return "hold", current_price

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * len(dates), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _MultiSymbolTradingEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_manager=_BrokenRiskManager(),
    )

    env.reset(seed=1)

    assert str(getattr(env._env, "risk_manager_runtime_state_status", "") or "") == "error"
    assert "runtime_risk_params_failed" in str(
        getattr(env._env, "risk_manager_runtime_state_error", "") or ""
    )


def test_build_latest_seat_shadow_observation_returns_runtime_risk_status() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * len(dates), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    obs, risk_meta, active_symbols = _build_latest_seat_shadow_observation(
        symbol_to_df={"000001.SZ": df},
        target_symbol="000001.SZ",
        seat_symbol_count=1,
        action_space_family="bucketed_target_position",
        target_position_buckets=[0.0, 0.5, 1.0],
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        risk_params_override={"max_position_size": 0.2},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        enable_market_env_features=False,
        enable_market_env_probe_features=False,
        enable_stock_behavior_features=False,
        fundamental_analyzer=None,
        fundamental_config=None,
        state_standardization_mode="window",
    )

    assert obs is not None
    assert active_symbols == ["000001.SZ"]
    assert str(risk_meta.get("runtime_state_status") or "") == "updated"


def test_seat_portfolio_env_summarizes_sellable_and_locked_position_ratios() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    current_date = env._get_step_date(
        env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=int(env._current_step),
        for_trade=False,
    )
    assert current_date is not None
    env._balance = 0.0
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2024-12-31"), 100.0)],
        "000002.SZ": [(pd.Timestamp(current_date), 100.0)],
    }

    obs = env._build_state()
    seat_summary = obs[-13:]
    assert abs(float(seat_summary[4] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary[5] or 0.0) - 0.5) < 1e-6


def test_seat_portfolio_env_summarizes_position_concentration() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._balance = 0.0
    env._positions = {"000001.SZ": 150.0, "000002.SZ": 50.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2024-12-31"), 150.0)],
        "000002.SZ": [(pd.Timestamp("2024-12-31"), 50.0)],
    }

    obs = env._build_state()
    seat_summary = obs[-13:]
    assert abs(float(seat_summary[6] or 0.0) - 0.75) < 1e-6
    assert abs(float(seat_summary[7] or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_summarizes_cash_reserve_surplus_and_gap() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close_stop,
                "high": close_stop,
                "low": close_stop,
                "close": close_stop,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close_stop,
                "ma10": close_stop,
                "ma20": close_stop,
                "ma60": close_stop,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close_stop,
                "middleband": close_stop,
                "lowerband": close_stop,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": _df("000001.SZ")},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-31"), 100.0)]}
    env._balance = 0.0
    env._current_step = 4

    obs_gap = env._build_state()
    seat_summary_gap = obs_gap[-13:]
    assert abs(float(seat_summary_gap[10] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary_gap[11] or 0.0) - 0.0) < 1e-6
    assert abs(float(seat_summary_gap[12] or 0.0) - 0.5) < 1e-6

    env._balance = 1000.0
    obs_surplus = env._build_state()
    seat_summary_surplus = obs_surplus[-13:]
    expected_cash_ratio = float(1000.0 / (1000.0 + 800.0))
    expected_surplus = float(max(0.0, expected_cash_ratio - 0.5))
    assert abs(float(seat_summary_surplus[10] or 0.0) - 0.5) < 1e-6
    assert abs(float(seat_summary_surplus[11] or 0.0) - expected_surplus) < 1e-6
    assert abs(float(seat_summary_surplus[12] or 0.0) - 0.0) < 1e-6


def test_seat_portfolio_env_rewards_de_risking_under_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=1.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    env.step(np.asarray([4], dtype=int))
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), float(env._positions.get("000001.SZ") or 0.0))]}
    _obs2, reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([1], dtype=int))
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("de_risking_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("holding_risk_count") or 0) == 0
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 0
    assert float((stop_loss_summary or {}).get("avg_de_risk_ratio") or 0.0) >= 0.70
    assert float(info2.get("risk_pressure_reward_adjustment") or 0.0) > 0.0
    assert float(reward2) > -1.0


def test_seat_portfolio_env_prioritizes_stop_loss_sell_before_take_profit_sell() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 8.0)
    close_tp = np.full(len(dates), 12.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_tp),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    sell_trades = [t for t in list(info.get("trades") or []) if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))]
    assert len(sell_trades) == 2
    assert str(sell_trades[0].get("symbol") or "") == "000001.SZ"
    assert str(sell_trades[0].get("sell_priority_signal") or "") == "stop_loss"
    summary = info.get("sell_priority_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    assert list(summary.get("ordered_symbols") or [])[:2] == ["000001.SZ", "000002.SZ"]
    assert list(summary.get("ordered_signals") or [])[:2] == ["stop_loss", "take_profit"]


def test_seat_portfolio_env_reports_sell_execution_summary_and_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.full(len(dates), 8.0)
    close_tp = np.full(len(dates), 12.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_tp),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 10.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
        "000002.SZ": [(pd.Timestamp("2025-01-01"), 100.0)],
    }

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0, 0], dtype=int))
    assert terminated is True

    summary = info.get("sell_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    assert int(summary.get("sell_trade_count") or 0) == 2
    by_signal = summary.get("by_signal") if isinstance(summary.get("by_signal"), dict) else {}
    assert int(by_signal.get("stop_loss") or 0) == 1
    assert int(by_signal.get("take_profit") or 0) == 1
    assert int(by_signal.get("rebalance") or 0) == 0
    assert float(summary.get("stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert float(summary.get("take_profit_realized_pnl_ratio_mean") or 0.0) > 0.0

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("sell_trade_count") or 0) == 2
    assert int(episode_metrics.get("sell_stop_loss_count") or 0) == 1
    assert int(episode_metrics.get("sell_take_profit_count") or 0) == 1
    assert int(episode_metrics.get("sell_rebalance_count") or 0) == 0
    assert float(episode_metrics.get("sell_stop_loss_realized_pnl_ratio_mean") or 0.0) < 0.0
    assert float(episode_metrics.get("sell_take_profit_realized_pnl_ratio_mean") or 0.0) > 0.0
    risk_response = info.get("risk_response_summary") if isinstance(info, dict) else {}
    by_signal_response = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_response = by_signal_response.get("stop_loss") if isinstance(by_signal_response, dict) else {}
    take_profit_response = by_signal_response.get("take_profit") if isinstance(by_signal_response, dict) else {}
    assert int((stop_loss_response or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_response or {}).get("de_risking_count") or 0) == 1
    assert int((take_profit_response or {}).get("seen_count") or 0) == 1
    assert int((take_profit_response or {}).get("de_risking_count") or 0) == 1
    episode_risk_response = episode_metrics.get("risk_response_summary") if isinstance(episode_metrics, dict) else {}
    episode_by_signal_response = episode_risk_response.get("by_signal") if isinstance(episode_risk_response, dict) else {}
    assert int((((episode_by_signal_response.get("stop_loss") if isinstance(episode_by_signal_response, dict) else {}) or {}).get("seen_count") or 0)) == 1
    assert int((((episode_by_signal_response.get("take_profit") if isinstance(episode_by_signal_response, dict) else {}) or {}).get("seen_count") or 0)) == 1


def test_seat_portfolio_env_reports_adding_risk_when_buying_under_stop_loss_pressure() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
        risk_pressure_reward_scale=0.0,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env.step(np.asarray([4], dtype=int))
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2024-12-20"), float(env._positions.get("000001.SZ") or 0.0))]}
    _obs2, _reward2, _terminated2, _truncated2, info2 = env.step(np.asarray([4], dtype=int))
    risk_response = info2.get("risk_response_summary") if isinstance(info2, dict) else {}
    by_signal = risk_response.get("by_signal") if isinstance(risk_response, dict) else {}
    stop_loss_summary = by_signal.get("stop_loss") if isinstance(by_signal, dict) else {}
    assert int((stop_loss_summary or {}).get("seen_count") or 0) == 1
    assert int((stop_loss_summary or {}).get("adding_risk_count") or 0) == 1
    assert float((stop_loss_summary or {}).get("adding_risk_rate") or 0.0) == 1.0


def test_seat_portfolio_env_reports_buy_execution_summary_in_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([4, 4], dtype=int))
    assert terminated is True

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert int(episode_metrics.get("buy_request_count") or 0) == 2
    assert int(episode_metrics.get("buy_trade_count") or 0) == 2
    assert int(episode_metrics.get("buy_partial_fill_count") or 0) == 2
    assert int(episode_metrics.get("buy_zero_fill_count") or 0) == 0
    assert int(episode_metrics.get("buy_lot_size_adjusted_count") or 0) == 0
    assert int(episode_metrics.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(episode_metrics.get("buy_requested_value_total") or 0.0) - 16000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_executed_value_total") or 0.0) - 10000.0) < 1e-6
    assert abs(float(episode_metrics.get("buy_fill_ratio_total") or 0.0) - 0.625) < 1e-6


def test_seat_portfolio_env_reports_bucket_action_summary_in_info_and_episode_metrics() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    assert terminated is True
    assert list(info.get("slot_target_bucket_ids") or []) == [0, 4]

    summary = info.get("bucket_action_summary") if isinstance(info, dict) else {}
    assert isinstance(summary, dict)
    counts = summary.get("bucket_action_counts") if isinstance(summary.get("bucket_action_counts"), dict) else {}
    rates = summary.get("bucket_action_rates") if isinstance(summary.get("bucket_action_rates"), dict) else {}
    assert int(summary.get("configured_bucket_count") or 0) == 5
    assert list(summary.get("configured_target_position_buckets") or []) == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert int(summary.get("bucket_action_total") or 0) == 2
    assert int((counts or {}).get("bucket_0") or 0) == 1
    assert int((counts or {}).get("bucket_4") or 0) == 1
    assert abs(float((rates or {}).get("bucket_0") or 0.0) - 0.5) < 1e-6
    assert abs(float((rates or {}).get("bucket_4") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("zero_bucket_rate") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("top_bucket_rate") or 0.0) - 0.5) < 1e-6
    assert abs(float(summary.get("edge_bucket_rate") or 0.0) - 1.0) < 1e-6
    assert abs(float(summary.get("non_edge_bucket_rate") or 0.0) - 0.0) < 1e-6
    assert int(summary.get("distinct_bucket_count") or 0) == 2
    assert abs(float(summary.get("avg_target_bucket_id") or 0.0) - 2.0) < 1e-6
    assert abs(float(summary.get("avg_target_position_ratio") or 0.0) - 0.4) < 1e-6
    assert bool(summary.get("bucket_saturation_suspected")) is False

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    episode_summary = (
        episode_metrics.get("bucket_action_summary")
        if isinstance(episode_metrics.get("bucket_action_summary"), dict)
        else {}
    )
    assert isinstance(episode_summary, dict)
    assert int(episode_summary.get("bucket_action_total") or 0) == 2
    assert abs(float(episode_summary.get("avg_target_position_ratio") or 0.0) - 0.4) < 1e-6


def test_seat_portfolio_env_supports_continuous_target_position_actions() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        action_space_family="continuous_target_position",
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    _obs0, reset_info = env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._episode_max_steps = 1

    assert tuple(env.action_space.shape) == (2,)
    assert str(reset_info.get("action_space_family") or "") == "continuous_target_position"

    _obs, _reward, terminated, _truncated, info = env.step(np.asarray([0.5, 1.0], dtype=np.float32))
    assert terminated is True
    assert str(info.get("action_space_family") or "") == "continuous_target_position"
    assert list(info.get("slot_target_bucket_ids") or []) == []
    assert "bucket_action_summary" not in info
    raw_ratios = list(info.get("slot_target_position_ratio_raws") or [])
    target_ratios = list(info.get("slot_target_position_ratios") or [])
    assert len(raw_ratios) == 2
    assert len(target_ratios) == 2
    assert abs(float(raw_ratios[0]) - 0.5) < 1e-6
    assert abs(float(raw_ratios[1]) - 1.0) < 1e-6
    assert abs(float(target_ratios[0]) - 0.4) < 1e-6
    assert abs(float(target_ratios[1]) - 0.8) < 1e-6

    episode_metrics = info.get("episode_metrics") if isinstance(info, dict) else {}
    assert isinstance(episode_metrics, dict)
    assert "bucket_action_summary" not in episode_metrics


def test_build_action_space_identity_surfaces_continuous_edge_breakdown() -> None:
    out = _build_action_space_identity(
        env_family="seat_portfolio_v1",
        action_space_family="continuous_target_position",
        continuous_action_usage={
            "boundary_hit_rate": 0.7,
            "lower_boundary_hit_rate": 0.3,
            "upper_boundary_hit_rate": 0.4,
            "non_boundary_rate": 0.3,
            "avg_target_position_ratio": 0.42,
            "avg_target_position_delta_abs": 0.18,
        },
    )

    assert isinstance(out, dict)
    assert str(out.get("family") or "") == "continuous_target_position"
    assert abs(float(out.get("boundary_hit_rate") or 0.0) - 0.7) < 1e-6
    assert abs(float(out.get("lower_boundary_hit_rate") or 0.0) - 0.3) < 1e-6
    assert abs(float(out.get("upper_boundary_hit_rate") or 0.0) - 0.4) < 1e-6
    assert abs(float(out.get("non_boundary_rate") or 0.0) - 0.3) < 1e-6
    summary_line = str(out.get("summary_line") or "")
    assert "贴0边占比=30.0%" in summary_line
    assert "贴1边占比=40.0%" in summary_line
    assert "中间仓位占比=30.0%" in summary_line


def test_seat_portfolio_env_buy_rounds_down_to_a_share_lot_size() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=1_500.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == 120.0
    assert float(buy_trades[0].get("shares") or 0.0) == 100.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 500.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 1000.0) < 1e-6


def test_seat_portfolio_env_blocks_buy_when_less_than_one_a_share_lot() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=900.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "lot_size_blocked"
    assert float(buy_trades[0].get("requested_buy_shares") or 0.0) == 72.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6
    assert abs(float(env._balance) - 900.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_trade_count") or 0) == 0
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 1
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 1


def test_seat_portfolio_env_reallocates_leftover_cash_after_lot_rounding() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 1.0)

    def _df(symbol: str) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ"),
            "000002.SZ": _df("000002.SZ"),
        },
        window_size=20,
        initial_balance=350.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4, 4], dtype=int))
    trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(trades) == 3
    reallocated = [t for t in trades if bool(t.get("buy_reallocation_fill"))]
    assert len(reallocated) == 1
    assert str(reallocated[0].get("symbol") or "") == "000001.SZ"
    assert float(reallocated[0].get("value") or 0.0) == 100.0
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 200.0) < 1e-6
    assert abs(float(env._positions.get("000002.SZ") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._balance) - 50.0) < 1e-6

    buy_summary = info.get("buy_execution_summary") if isinstance(info, dict) else {}
    assert isinstance(buy_summary, dict)
    assert int(buy_summary.get("buy_request_count") or 0) == 2
    assert int(buy_summary.get("buy_trade_count") or 0) == 2
    assert int(buy_summary.get("buy_partial_fill_count") or 0) == 2
    assert int(buy_summary.get("buy_zero_fill_count") or 0) == 0
    assert int(buy_summary.get("buy_lot_size_adjusted_count") or 0) == 2
    assert int(buy_summary.get("buy_lot_size_blocked_count") or 0) == 0
    assert int(buy_summary.get("buy_reallocation_fill_count") or 0) == 1
    assert abs(float(buy_summary.get("buy_reallocated_value_total") or 0.0) - 100.0) < 1e-6
    assert abs(float(buy_summary.get("requested_value_total") or 0.0) - 560.0) < 1e-6
    assert abs(float(buy_summary.get("executed_value_total") or 0.0) - 300.0) < 1e-6


def test_seat_portfolio_env_blocks_buy_when_limit_up(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    monkeypatch.setattr(mod, "load_suspend_snapshot", lambda _trade_date: set())
    monkeypatch.setattr(
        mod,
        "load_stk_limit_snapshot",
        lambda _trade_date: {"000001.SZ": {"up_limit": 10.0, "down_limit": 9.0}},
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([4], dtype=int))
    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy"
    ]
    assert len(buy_trades) == 1
    assert bool(buy_trades[0].get("executed")) is False
    assert str(buy_trades[0].get("reason") or "") == "limit_up_block_buy"
    assert abs(float(env._positions.get("000001.SZ") or 0.0)) < 1e-6


def test_seat_portfolio_env_blocks_sell_when_suspended(monkeypatch) -> None:
    import numpy as np

    import zservices.training.rl_training_runtime as mod

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )
    monkeypatch.setattr(mod, "load_suspend_snapshot", lambda _trade_date: {"000001.SZ"})
    monkeypatch.setattr(mod, "load_stk_limit_snapshot", lambda _trade_date: {})

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 100.0}
    env._avg_costs = {"000001.SZ": 10.0}
    env._purchase_dates = {"000001.SZ": [(pd.Timestamp("2025-01-01"), 100.0)]}

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))
    sell_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell"
    ]
    assert len(sell_trades) == 1
    assert bool(sell_trades[0].get("executed")) is False
    assert str(sell_trades[0].get("reason") or "") == "suspended_snapshot"
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6


def test_seat_portfolio_env_only_sells_preexisting_lot_under_t_plus_1() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close = np.full(len(dates), 10.0)
    df = pd.DataFrame(
        {
            "symbol": ["000001.SZ"] * len(dates),
            "date": dates,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": np.full(len(dates), 1000.0),
            "ma5": close,
            "ma10": close,
            "ma20": close,
            "ma60": close,
            "macd": np.zeros(len(dates)),
            "macdsignal": np.zeros(len(dates)),
            "macdhist": np.zeros(len(dates)),
            "rsi14": np.full(len(dates), 50.0),
            "slowk": np.full(len(dates), 50.0),
            "slowd": np.full(len(dates), 50.0),
            "fastj": np.full(len(dates), 50.0),
            "upperband": close,
            "middleband": close,
            "lowerband": close,
            "volume_ma5": np.full(len(dates), 1000.0),
            "volume_ma10": np.full(len(dates), 1000.0),
        }
    )

    env = _SeatPortfolioEnv(
        symbol_to_df={"000001.SZ": df},
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=1,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ"]})
    env._positions = {"000001.SZ": 200.0}
    env._avg_costs = {"000001.SZ": 10.0}
    next_trade_date = env._get_step_date(
        env=env._get_or_create_symbol_env("000001.SZ"),
        current_step=1,
        for_trade=True,
    )
    assert next_trade_date is not None
    env._purchase_dates = {
        "000001.SZ": [
            (pd.Timestamp("2025-01-05"), 100.0),
            (pd.Timestamp(next_trade_date), 100.0),
        ]
    }

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0], dtype=int))
    sell_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "sell" and bool(t.get("executed"))
    ]
    assert len(sell_trades) == 1
    assert abs(float(sell_trades[0].get("shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(sell_trades[0].get("sellable_shares") or 0.0) - 100.0) < 1e-6
    assert abs(float(env._positions.get("000001.SZ") or 0.0) - 100.0) < 1e-6
    remaining_lots = list(env._purchase_dates.get("000001.SZ") or [])
    assert len(remaining_lots) == 1
    assert pd.Timestamp(remaining_lots[0][0]) == pd.Timestamp(next_trade_date)
    assert abs(float(remaining_lots[0][1] or 0.0) - 100.0) < 1e-6


def test_seat_portfolio_env_reports_cash_reserve_hint_when_stop_loss_pressure_blocks_exit() -> None:
    import numpy as np

    dates = pd.date_range("2025-01-01", periods=60, freq="D")
    close_stop = np.asarray([10.0] * 22 + [8.0] * (len(dates) - 22), dtype=float)
    close_buy = np.full(len(dates), 10.0)

    def _df(symbol: str, close: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": np.full(len(dates), 1000.0),
                "ma5": close,
                "ma10": close,
                "ma20": close,
                "ma60": close,
                "macd": np.zeros(len(dates)),
                "macdsignal": np.zeros(len(dates)),
                "macdhist": np.zeros(len(dates)),
                "rsi14": np.full(len(dates), 50.0),
                "slowk": np.full(len(dates), 50.0),
                "slowd": np.full(len(dates), 50.0),
                "fastj": np.full(len(dates), 50.0),
                "upperband": close,
                "middleband": close,
                "lowerband": close,
                "volume_ma5": np.full(len(dates), 1000.0),
                "volume_ma10": np.full(len(dates), 1000.0),
            }
        )

    env = _SeatPortfolioEnv(
        symbol_to_df={
            "000001.SZ": _df("000001.SZ", close_stop),
            "000002.SZ": _df("000002.SZ", close_buy),
        },
        window_size=20,
        initial_balance=10_000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        seat_symbol_count=2,
        risk_params_override={"max_position_size": 0.8},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=False,
        enable_cyq_features=False,
    )
    env.reset(seed=1, options={"fixed_active_symbols": ["000001.SZ", "000002.SZ"]})
    env._positions = {"000001.SZ": 100.0, "000002.SZ": 0.0}
    env._avg_costs = {"000001.SZ": 10.0, "000002.SZ": 0.0}
    env._purchase_dates = {
        "000001.SZ": [(pd.Timestamp("2025-01-23"), 100.0)],
        "000002.SZ": [],
    }
    env._current_step = 1

    _obs, _reward, _terminated, _truncated, info = env.step(np.asarray([0, 4], dtype=int))
    controls = info.get("buy_side_risk_controls") if isinstance(info, dict) else {}
    assert isinstance(controls, dict)
    assert str(controls.get("mode") or "") == "diagnostic_only"
    assert float(controls.get("cash_reserve_ratio") or 0.0) >= 0.20
    assert float(info.get("buy_allocation_scale") or 0.0) == float(info.get("buy_base_allocation_scale") or 0.0)
    episode_metrics = env.get_performance_metrics()
    cash_reserve_summary = episode_metrics.get("cash_reserve_summary") if isinstance(episode_metrics, dict) else {}
    assert isinstance(cash_reserve_summary, dict)
    assert int(cash_reserve_summary.get("pressured_step_count") or 0) >= 1
    assert float(cash_reserve_summary.get("cash_reserve_ratio_mean") or 0.0) >= 0.20
    assert float(cash_reserve_summary.get("reserved_cash_target_mean") or 0.0) >= 0.0
    assert float(cash_reserve_summary.get("deployable_cash_target_hint_mean") or 0.0) >= 0.0

    buy_trades = [
        t for t in list(info.get("trades") or [])
        if isinstance(t, dict) and str(t.get("action") or "") == "buy" and bool(t.get("executed"))
    ]
    assert len(buy_trades) == 1
    assert float(buy_trades[0].get("value") or 0.0) <= float(buy_trades[0].get("requested_buy_value") or 0.0)
    assert float(buy_trades[0].get("shares") or 0.0) % 100.0 == 0.0
    assert int(buy_trades[0].get("buy_lot_size") or 0) == 100
