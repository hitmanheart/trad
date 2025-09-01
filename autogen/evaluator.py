from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

# 定义AI交易员类型
TRADER_TYPES = ["conservative", "trend", "opportunistic", "explorer"]

# ruff: noqa: E402
from backtest.engine.backtest_engine import BacktestEngine


class StrategyEvaluator:
    """
    评估一个给定策略配置在历史数据上的表现，并提供多维度分析。
    """

    def __init__(self, backtesting_engine: BacktestEngine, fitness_weights: Dict[str, Dict[str, float]]):
        """
        初始化评估器。
        :param backtesting_engine: 用于执行回测的引擎。
        :param fitness_weights: 一个字典，定义了不同交易员类型的适应度计算权重。
        """
        if not backtesting_engine:
            raise ValueError("Backtesting engine must be provided.")
        if not fitness_weights:
            raise ValueError("Fitness weights must be provided.")
        self.backtesting_engine = backtesting_engine
        self.fitness_weights = fitness_weights

    def evaluate(
        self,
        strategy_config: dict,
        start_date: str,
        end_date: str,
        all_data: dict,
        market_env_history: pd.DataFrame = None,
        population_phenotypes: Optional[List[Dict[str, Any]]] = None,
    ) -> dict:
        """
        执行回测并计算多维性能指标。

        :param strategy_config: 要评估的策略配置。
        :param start_date: 回测开始日期。
        :param end_date: 回测结束日期。
        :param all_data: 预加载的所有股票数据。
        :param market_env_history: 包含市场环境标签的时间序列DataFrame。
        :param population_phenotypes: 现有种群的表型列表，用于计算新颖性。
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

        # 4. 提取当前策略的表型（包含行为特征）
        current_phenotype = self._get_strategy_phenotype(strategy_config, portfolio_history_df)

        # 5. 计算新颖性得分
        novelty_score = self._calculate_novelty_score(
            current_phenotype, population_phenotypes if population_phenotypes else []
        )
        general_performance["novelty_score"] = novelty_score

        # 6. 计算交易员匹配度（现在包含新颖性）
        trader_fitness = self._calculate_trader_fitness(general_performance, contextual_performance)

        return {
            "general_performance": general_performance,
            "contextual_performance": contextual_performance,
            "trader_fitness": trader_fitness,
            "novelty_score": novelty_score,
            "portfolio_values": portfolio_history_df["total_value"].values.tolist(),
            "phenotype": current_phenotype,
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

        for trader in TRADER_TYPES:
            score = 0
            for metric, weight in self.fitness_weights.get(trader, {}).items():
                if metric.startswith("contextual"):
                    env = metric.split("_")[1]
                    score += contextual_perf.get(env, {}).get("total_return", 0) * weight
                else:
                    score += general_perf.get(metric, 0) * weight
            fitness_scores[trader] = score

        return fitness_scores

    def _get_strategy_phenotype(
        self, strategy_config: Dict[str, Any], portfolio_history: pd.DataFrame = None
    ) -> Dict[str, Any]:
        """
        从策略配置和回测历史中提取表型特征。
        """
        params = strategy_config.get("params", {})

        # 1. 指标和参数 (Genotype)
        indicators = params.get("indicators", {})
        indicator_features = {}
        for _name, ind_cfg in indicators.items():
            indicator_features[ind_cfg["class"]] = {k: v for k, v in ind_cfg.items() if k != "class"}

        # 2. 逻辑复杂度 (Genotype)
        buy_logic = params.get("buy_logic", "")
        sell_logic = params.get("sell_logic", "")
        buy_complexity = buy_logic.count(" and ") + buy_logic.count(" or ") + 1
        sell_complexity = sell_logic.count(" and ") + sell_logic.count(" or ") + 1

        # 3. 环境亲和度 (Genotype)
        env_affinity = params.get("env_affinity", {})

        # 4. 行为特征 (Phenotype from Behavior)
        behavioral_features = {}
        if portfolio_history is not None and not portfolio_history.empty:
            returns = portfolio_history["total_value"].pct_change().dropna()
            if not returns.empty:
                behavioral_features = {
                    "returns_mean": returns.mean(),
                    "returns_std": returns.std(),
                    "returns_skew": returns.skew(),
                    "returns_kurt": returns.kurtosis(),
                    # Downsample portfolio values to a fixed length (e.g., 20 points)
                    "downsampled_equity_curve": np.interp(
                        np.linspace(0, len(portfolio_history) - 1, 20),
                        np.arange(len(portfolio_history)),
                        portfolio_history["total_value"].values,
                    ).tolist(),
                }

        return {
            "indicators": indicator_features,
            "buy_complexity": buy_complexity,
            "sell_complexity": sell_complexity,
            "env_affinity": env_affinity,
            "behavioral": behavioral_features,
        }

    def _calculate_phenotype_distance(self, phenotype1: Dict[str, Any], phenotype2: Dict[str, Any]) -> float:
        """
        计算两个策略表型之间的距离。
        """
        total_distance = 0

        # 1. 指标距离 (Jaccard + Param distance)
        indicators1 = phenotype1.get("indicators", {})
        indicators2 = phenotype2.get("indicators", {})
        ind_set1 = set(indicators1.keys())
        ind_set2 = set(indicators2.keys())

        union_len = len(ind_set1.union(ind_set2))
        jaccard_dist = 1 - len(ind_set1.intersection(ind_set2)) / union_len if union_len > 0 else 0
        total_distance += jaccard_dist

        # 参数距离 (for common indicators)
        param_dist = 0
        common_inds = ind_set1.intersection(ind_set2)
        if common_inds:
            param_dists = []
            for ind in common_inds:
                params1 = indicators1[ind]
                params2 = indicators2[ind]
                all_param_keys = set(params1.keys()).union(set(params2.keys()))
                if not all_param_keys:
                    continue

                p_dist = 0
                for key in all_param_keys:
                    val1 = params1.get(key, 0)
                    val2 = params2.get(key, 0)
                    # Normalize by dividing by the sum, prevent division by zero
                    if isinstance(val1, (int, float)) and isinstance(val2, (int, float)):
                        denominator = abs(val1) + abs(val2)
                        p_dist += abs(val1 - val2) / denominator if denominator > 0 else 0
                param_dists.append(p_dist / len(all_param_keys) if all_param_keys else 0)
            param_dist = np.mean(param_dists) if param_dists else 0
        total_distance += param_dist

        # 2. 逻辑复杂度距离
        buy_c1, buy_c2 = phenotype1.get("buy_complexity", 1), phenotype2.get("buy_complexity", 1)
        sell_c1, sell_c2 = phenotype1.get("sell_complexity", 1), phenotype2.get("sell_complexity", 1)
        buy_denom = float(buy_c1 + buy_c2)
        sell_denom = float(sell_c1 + sell_c2)
        buy_dist = abs(buy_c1 - buy_c2) / buy_denom if buy_denom > 0 else 0
        sell_dist = abs(sell_c1 - sell_c2) / sell_denom if sell_denom > 0 else 0
        logic_dist = (buy_dist + sell_dist) / 2.0
        total_distance += logic_dist

        # 3. 环境亲和度距离
        env1 = phenotype1.get("env_affinity", {})
        env2 = phenotype2.get("env_affinity", {})
        all_env_keys = set(env1.keys()).union(set(env2.keys()))
        if all_env_keys:
            env_dist = 0
            for key in all_env_keys:
                val1 = env1.get(key, 0)
                val2 = env2.get(key, 0)
                env_dist += abs(val1 - val2)
            total_distance += env_dist / len(all_env_keys)

        # 4. 行为距离 (Euclidean distance for normalized features)
        behavior1 = phenotype1.get("behavioral", {})
        behavior2 = phenotype2.get("behavioral", {})
        if behavior1 and behavior2:
            b_dist = 0
            # a. Returns stats distance
            stats_keys = ["returns_mean", "returns_std", "returns_skew", "returns_kurt"]
            for key in stats_keys:
                val1 = behavior1.get(key, 0)
                val2 = behavior2.get(key, 0)
                denominator = max(abs(val1), abs(val2), 1e-6)  # Avoid division by zero
                b_dist += ((val1 - val2) / denominator) ** 2

            # b. Equity curve distance (Euclidean)
            curve1 = np.array(behavior1.get("downsampled_equity_curve", []))
            curve2 = np.array(behavior2.get("downsampled_equity_curve", []))
            if len(curve1) == len(curve2) and len(curve1) > 0:
                # Normalize curves to start at 1
                curve1 /= curve1[0]
                curve2 /= curve2[0]
                curve_dist = np.linalg.norm(curve1 - curve2) / np.sqrt(len(curve1))
                b_dist += curve_dist**2

            total_distance += np.sqrt(b_dist)

        return total_distance

    def _calculate_novelty_score(
        self, current_phenotype: Dict[str, Any], population_phenotypes: List[Dict[str, Any]], k: int = 10
    ) -> float:
        """
        计算策略的新颖性得分。
        分数是该策略与种群中k个最近邻居的平均表型距离。
        """
        if not population_phenotypes or len(population_phenotypes) < 2:
            return 0.5

        distances = []
        for other_phenotype in population_phenotypes:
            dist = self._calculate_phenotype_distance(current_phenotype, other_phenotype)
            distances.append(dist)

        if not distances:
            return 0.5

        # Sort distances and take the average of the k-nearest
        distances.sort()
        k = min(k, len(distances))

        return np.mean(distances[:k]) if k > 0 else 0.0

    def _get_default_evaluation(self) -> dict:
        """返回一组代表评估失败的默认值。"""
        return {
            "general_performance": self._get_default_metrics(),
            "contextual_performance": {},
            "trader_fitness": dict.fromkeys(TRADER_TYPES, -999),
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
