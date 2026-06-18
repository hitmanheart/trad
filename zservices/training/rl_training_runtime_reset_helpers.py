"""
文件路径：zservices/training/rl_training_runtime_reset_helpers.py
文件名：rl_training_runtime_reset_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 reset 状态重置与 runtime observation cache 清理逻辑。
"""

from __future__ import annotations

from typing import Any


def clear_runtime_observation_caches(
    *,
    market_state_cache: dict[Any, Any],
    step_price_cache: dict[Any, Any],
    step_date_cache: dict[Any, Any],
    step_symbol_views_cache: dict[Any, Any],
) -> None:
    market_state_cache.clear()
    step_price_cache.clear()
    step_date_cache.clear()
    step_symbol_views_cache.clear()


def reset_runtime_episode_state(
    *,
    env: Any,
    active_symbols: list[str],
    initial_balance: float,
    new_buy_execution_summary_fn: Any,
    new_bucket_action_summary_fn: Any,
    new_sell_execution_summary_fn: Any,
    new_risk_response_summary_fn: Any,
    new_cash_reserve_summary_fn: Any,
) -> None:
    active_symbols0 = list(active_symbols)
    env._balance = float(initial_balance)
    env._positions = {sym: 0.0 for sym in active_symbols0}
    env._avg_costs = {sym: 0.0 for sym in active_symbols0}
    env._purchase_dates = {sym: [] for sym in active_symbols0}
    env._current_step = 0
    env._performance_history = []
    env._episode_holding_periods_days = []
    env._episode_buy_diagnostics = dict(new_buy_execution_summary_fn())
    env._episode_bucket_diagnostics = dict(new_bucket_action_summary_fn())
    env._episode_sell_diagnostics = dict(new_sell_execution_summary_fn())
    env._episode_risk_response_diagnostics = dict(new_risk_response_summary_fn())
    env._episode_cash_reserve_diagnostics = dict(new_cash_reserve_summary_fn())
    env._last_holding_style_summary = {}
    env._last_risk_pressure_summary = {}
    env._last_risk_pressure_reward_adjustment_raw = 0.0
    env._last_risk_pressure_reward_adjustment = 0.0
