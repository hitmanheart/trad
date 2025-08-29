from typing import Any, Dict, List

import numpy as np
import pandas as pd

# 定义AI交易员类型
TRADER_TYPES = ["Conservative", "Trend", "Opportunistic", "Explorer"]


class StrategyEvaluator:
    """
    评估一个给定策略配置在历史数据上的表现，并提供多维度分析。
    """

    def __init__(self, backtesting_engine):
        """
        初始化评估器。
        :param backtesting_engine: 用于执行回测的引擎。
        """
        self.backtesting_engine = backtesting_engine

    def evaluate(
        self,
        strategy_config: dict,
        start_date: str,
        end_date: str,
        all_data: dict,
        market_env_history: pd.DataFrame = None,
        population: List[Dict[str, Any]] = None,
    ) -> dict:
        """
        执行回测并计算多维性能指标。

        :param strategy_config: 要评估的策略配置。
        :param start_date: 回测开始日期。
        :param end_date: 回测结束日期。
        :param all_data: 预加载的所有股票数据。
        :param market_env_history: 包含市场环境标签的时间序列DataFrame。
        :param population: 当前策略所属的种群，用于计算新颖性。
        :return: 一个包含多维评估结果的字典。
        """
        # 1. 运行回测并获取基础结果
        results = self._run_backtest(strategy_config, start_date, end_date, all_data)

        if not results:
            return self._get_default_evaluation()

        portfolio_history_df = results.get("portfolio_history")
        trade_history = results.get("trade_history", [])

        if portfolio_history_df is None or portfolio_history_df.empty or len(portfolio_history_df) < 2:
            return self._get_default_evaluation()

        # 2. 计算通用性能指标
        general_performance = self._calculate_general_performance(portfolio_history_df, trade_history)

        # 3. 计算情境表现
        contextual_performance = self._calculate_contextual_performance(portfolio_history_df, market_env_history)

        # 4. 计算交易员匹配度
        trader_fitness = self._calculate_trader_fitness(general_performance, contextual_performance)

        # 5. 计算新颖性得分
        novelty_score = self._calculate_novelty_score(strategy_config, population)

        return {
            "general_performance": general_performance,
            "contextual_performance": contextual_performance,
            "trader_fitness": trader_fitness,
            "novelty_score": novelty_score,
            "portfolio_values": portfolio_history_df["total_value"].values.tolist(),
        }

    def _run_backtest(self, strategy_config, start_date, end_date, all_data):
        """封装回测执行逻辑。"""
        if isinstance(strategy_config, dict):
            symbols = strategy_config.get("symbols")
        else:
            symbols = getattr(strategy_config, "symbols", None)

        if not symbols:
            return None

        strategy_data = {symbol: data for symbol, data in all_data.items() if symbol in symbols}
        if not strategy_data:
            return None

        backtest_data = pd.concat(all_data.values(), keys=all_data.keys(), axis=1)
        backtest_data = backtest_data[~backtest_data.index.duplicated(keep="first")].sort_index()

        from core.data.structures import MarketData

        market_data = MarketData(data=backtest_data)

        return self.backtesting_engine.run_single_strategy_backtest(
            strategy_config=strategy_config, market_data=market_data, start_date=start_date, end_date=end_date
        )

    def _calculate_general_performance(self, portfolio_history_df: pd.DataFrame, trade_history: list) -> dict:
        """计算通用的策略性能指标。"""
        portfolio_values = portfolio_history_df["total_value"].values.tolist()
        returns = self._calculate_returns(portfolio_values)
        sharpe_ratio = self._calculate_sharpe_ratio(returns)
        sortino_ratio = self._calculate_sortino_ratio(returns)
        max_drawdown = self._calculate_max_drawdown(portfolio_values)
        total_return = (portfolio_values[-1] / portfolio_values[0]) - 1
        calmar_ratio = self._calculate_calmar_ratio(total_return, max_drawdown)
        trade_stats = self._calculate_trade_stats(trade_history)

        return {
            "total_return": total_return,
            "sharpe_ratio": sharpe_ratio,
            "sortino_ratio": sortino_ratio,
            "max_drawdown": max_drawdown,
            "calmar_ratio": calmar_ratio,
            **trade_stats,
        }

    def _calculate_contextual_performance(
        self, portfolio_history: pd.DataFrame, market_env: pd.DataFrame
    ) -> Dict[str, Any]:
        """根据市场环境计算情境表现。"""
        if market_env is None or market_env.empty:
            return {"error": "Market environment data not provided."}

        # 确保索引类型一致
        portfolio_history.index = pd.to_datetime(portfolio_history.index)
        market_env.index = pd.to_datetime(market_env.index)

        # 合并投资组合历史和市场环境
        merged_data = pd.merge(portfolio_history, market_env, left_index=True, right_index=True, how="left")
        merged_data["environment"] = merged_data["environment"].ffill()

        contextual_returns = {}
        for env, group in merged_data.groupby("environment"):
            if len(group) > 1:
                values = group["total_value"].values
                contextual_total_return = (values[-1] / values[0]) - 1
                contextual_returns[env] = {"total_return": contextual_total_return}

        return contextual_returns

    def _calculate_trader_fitness(
        self, general_perf: Dict[str, Any], contextual_perf: Dict[str, Any]
    ) -> Dict[str, float]:
        """根据AI交易员画像计算匹配度分数。"""
        fitness_scores = {}

        # 权重可以后续通过配置管理
        weights = {
            "Conservative": {"sharpe_ratio": 0.5, "max_drawdown": -0.3, "sortino_ratio": 0.2},
            "Trend": {"total_return": 0.4, "win_rate": 0.3, "calmar_ratio": 0.3},
            "Opportunistic": {"profit_factor": 0.5, "total_trades": 0.2, "contextual_volatile_return": 0.3},
            "Explorer": {"novelty_score": 0.6, "total_return": 0.4},  # 依赖外部传入novelty
        }

        for trader in TRADER_TYPES:
            score = 0
            for metric, weight in weights.get(trader, {}).items():
                if metric.startswith("contextual"):
                    env = metric.split("_")[1]
                    score += contextual_perf.get(env, {}).get("total_return", 0) * weight
                elif metric != "novelty_score":  # novelty 在此不处理
                    score += general_perf.get(metric, 0) * weight
            fitness_scores[trader] = score

        return fitness_scores

    def _calculate_novelty_score(self, strategy_config: Dict[str, Any], population: List[Dict[str, Any]]) -> float:
        """
        计算策略的新颖性得分（简化版）。
        真实实现会更复杂，这里仅作占位。
        """
        if not population or len(population) < 2:
            return 0.5  # 如果种群很少，给予一个中等分数

        # 简化逻辑：计算与种群中其他策略的参数差异性
        # 注意：这是一个非常粗略的模拟
        param_str = str(strategy_config.get("params", {}))
        distances = []
        for other_strategy in population:
            if other_strategy == strategy_config:
                continue
            other_param_str = str(other_strategy.get("params", {}))
            # 使用Jaccard距离的简化思想
            set1 = set(param_str)
            set2 = set(other_param_str)
            dist = 1 - len(set1.intersection(set2)) / len(set1.union(set2)) if len(set1.union(set2)) > 0 else 0
            distances.append(dist)

        return np.mean(distances) if distances else 0.5

    def _get_default_evaluation(self) -> dict:
        """返回一组代表评估失败的默认值。"""
        return {
            "general_performance": self._get_default_metrics(),
            "contextual_performance": {},
            "trader_fitness": {trader: -999 for trader in TRADER_TYPES},
            "novelty_score": 0.0,
            "portfolio_values": [],
        }

    def _calculate_returns(self, portfolio_values: list) -> np.ndarray:
        """计算每日收益率。"""
        values_array = np.array(portfolio_values)
        return (values_array[1:] / values_array[:-1]) - 1

    def _calculate_sharpe_ratio(self, returns: np.ndarray, risk_free_rate: float = 0.0) -> float:
        """计算夏普比率。"""
        if len(returns) == 0 or returns.std() == 0:
            return 0.0

        excess_returns = returns - risk_free_rate / 252
        sharpe = excess_returns.mean() / excess_returns.std()
        return sharpe * np.sqrt(252)

    def _calculate_sortino_ratio(self, returns: np.ndarray, risk_free_rate: float = 0.0) -> float:
        """计算索提诺比率。"""
        if len(returns) == 0:
            return 0.0

        target_return = risk_free_rate / 252
        downside_returns = returns[returns < target_return]

        if len(downside_returns) == 0:
            return np.inf

        downside_std = downside_returns.std()
        if downside_std == 0:
            return np.inf

        excess_returns = returns.mean() - target_return
        return (excess_returns / downside_std) * np.sqrt(252)

    def _calculate_max_drawdown(self, portfolio_values: list) -> float:
        """计算最大回撤。"""
        values_array = np.array(portfolio_values)
        peak = np.maximum.accumulate(values_array)
        drawdown = (values_array - peak) / peak
        return np.min(drawdown) if len(drawdown) > 0 else 0.0

    def _calculate_calmar_ratio(self, total_return: float, max_drawdown: float) -> float:
        """计算卡玛比率。"""
        if max_drawdown == 0:
            return np.inf
        return total_return / abs(max_drawdown)

    def _calculate_trade_stats(self, trades: list) -> dict:
        """计算交易统计数据。"""
        if not trades:
            return {
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "total_trades": 0,
                "winning_trades": 0,
                "losing_trades": 0,
            }

        pnl_list = [trade.pnl for trade in trades if trade.pnl is not None]

        winning_trades = [pnl for pnl in pnl_list if pnl > 0]
        losing_trades = [pnl for pnl in pnl_list if pnl < 0]

        total_trades = len(pnl_list)
        num_winning = len(winning_trades)
        num_losing = len(losing_trades)

        win_rate = num_winning / total_trades if total_trades > 0 else 0.0

        gross_profit = sum(winning_trades)
        gross_loss = abs(sum(losing_trades))

        profit_factor = gross_profit / gross_loss if gross_loss > 0 else np.inf

        return {
            "win_rate": win_rate,
            "profit_factor": profit_factor,
            "total_trades": total_trades,
            "winning_trades": num_winning,
            "losing_trades": num_losing,
        }

    def _get_default_metrics(self) -> dict:
        """返回一组默认的、代表表现不佳的指标。"""
        return {
            "total_return": -1.0,
            "sharpe_ratio": -np.inf,
            "sortino_ratio": -np.inf,
            "max_drawdown": -1.0,
            "calmar_ratio": -np.inf,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "total_trades": 0,
            "winning_trades": 0,
            "losing_trades": 0,
        }
