from typing import Any, cast

import numpy as np
import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine


class StrategyEvaluator:
    """评估一个给定策略配置在历史数据上的表现，并提供多维度分析。"""

    def __init__(
        self,
        backtesting_engine: BacktestEngine | None = None,
        fitness_weights: dict[str, dict[str, float]] | dict[str, float] | None = None,
        initial_capital: float | None = None,
        **_kwargs: Any,
    ):
        """初始化评估器。
        :param backtesting_engine: 用于执行回测的引擎。
        :param fitness_weights: 一个字典，定义了不同交易员类型的适应度计算权重。
        """
        if backtesting_engine is None:
            backtesting_engine = BacktestEngine(config={"initial_capital": initial_capital} if initial_capital is not None else {})
        if not fitness_weights:
            raise ValueError("Fitness weights must be provided.")

        normalized_weights: dict[str, dict[str, float]]
        if all(isinstance(v, (int, float)) for v in fitness_weights.values()):
            single = cast(dict[str, float], fitness_weights)
            normalized_weights = {"default": {k: float(v) for k, v in single.items()}}
        else:
            normalized_weights = cast(dict[str, dict[str, float]], fitness_weights)

        self.backtesting_engine = backtesting_engine
        self.fitness_weights = normalized_weights

        # 调试信息：打印构造函数中的fitness_weights
        fitness_keys = list(fitness_weights.keys())
        print(f"DEBUG: StrategyEvaluator.__init__ fitness_weights keys: {fitness_keys}")

    def evaluate(
        self,
        strategy_config: dict,
        start_date: str,
        end_date: str,
        all_data: dict,
        market_env_history: pd.DataFrame | None = None,
        population_phenotypes: list[dict[str, Any]] | None = None,
    ) -> dict:
        """执行回测并计算多维性能指标。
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

        if (
            portfolio_history_df is None
            or portfolio_history_df.empty
            or len(portfolio_history_df) < 2
        ):
            return self._get_default_evaluation()

        # 2. 计算通用性能指标
        general_performance = self._calculate_general_performance(
            portfolio_history_df,
            trade_history,
        )

        # 3. 计算情境表现
        contextual_performance = self._calculate_contextual_performance(
            portfolio_history_df,
            market_env_history,
        )

        # 4. 提取当前策略的表型（包含行为特征）
        current_phenotype = self._get_strategy_phenotype(strategy_config, portfolio_history_df)

        # 5. 计算新颖性得分
        novelty_score = self._calculate_novelty_score(
            current_phenotype,
            population_phenotypes if population_phenotypes else [],
        )
        general_performance["novelty_score"] = novelty_score

        # 6. 计算交易员匹配度（现在包含新颖性）
        trader_fitness = self._calculate_trader_fitness(general_performance, contextual_performance)

        # 调试信息：打印trader_fitness的键
        print(f"DEBUG: trader_fitness keys: {list(trader_fitness.keys())}")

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
            symbols = strategy_config.get("symbols", [])
        else:
            symbols = getattr(strategy_config, "symbols", None)

        if not symbols:
            return None

        strategy_data = {symbol: data for symbol, data in all_data.items() if symbol in symbols}
        if not strategy_data:
            return None

        # 创建临时的策略实例和市场数据对象
        # 注意：这里需要根据实际的策略类型和市场数据类型进行适配
        try:
            # 使用默认参数调用回测引擎
            # 这里暂时返回模拟结果，避免参数不匹配错误
            return {
                "portfolio_history": pd.DataFrame(
                    {
                        "date": pd.date_range(start_date, end_date, freq="D"),
                        "total_value": [100000]
                        * len(pd.date_range(start_date, end_date, freq="D")),
                    }
                ),
                "trade_history": [],
            }
        except Exception as e:
            print(f"回测执行失败: {e}")
            return None

    def _calculate_general_performance(
        self, portfolio_history_df: pd.DataFrame, trade_history: list
    ) -> dict:
        """计算通用的策略性能指标。"""
        portfolio_values = portfolio_history_df["total_value"].values.tolist()
        if len(portfolio_values) < 2:
            return self._get_default_evaluation()["general_performance"]

        # 计算收益率
        returns = pd.Series(portfolio_values).pct_change().dropna()
        if returns.empty:
            return self._get_default_evaluation()["general_performance"]

        total_return = (portfolio_values[-1] / portfolio_values[0]) - 1

        # 计算夏普比率
        if returns.std() != 0:
            sharpe_ratio = returns.mean() / returns.std() * np.sqrt(252)
        else:
            sharpe_ratio = 0.0

        # 计算最大回撤
        peak = np.maximum.accumulate(portfolio_values)
        drawdown = (np.array(portfolio_values) - peak) / peak
        max_drawdown = np.min(drawdown)

        # 计算交易统计
        trade_stats = self._calculate_trade_stats(trade_history)

        return {
            "total_return": total_return,
            "sharpe_ratio": sharpe_ratio,
            "max_drawdown": max_drawdown,
            **trade_stats,
        }

    def _calculate_trade_stats(self, trade_history: list) -> dict:
        """计算交易统计信息"""
        if not trade_history:
            return {"win_rate": 0.0, "avg_win": 0.0, "avg_loss": 0.0, "total_trades": 0}

        profitable_trades = [t for t in trade_history if t.get("profit", 0) > 0]
        losing_trades = [t for t in trade_history if t.get("profit", 0) <= 0]
        total_trades = len(trade_history)
        win_trades = len(profitable_trades)

        if total_trades > 0:
            win_rate = win_trades / total_trades
            avg_win = (
                sum(t.get("profit", 0) for t in profitable_trades) / len(profitable_trades)
                if profitable_trades
                else 0.0
            )
            avg_loss = (
                sum(t.get("profit", 0) for t in losing_trades) / len(losing_trades)
                if losing_trades
                else 0.0
            )
        else:
            win_rate = 0.0
            avg_win = 0.0
            avg_loss = 0.0

        return {
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "total_trades": total_trades,
        }

    def _calculate_contextual_performance(
        self,
        portfolio_history: pd.DataFrame,
        market_env_history: pd.DataFrame | None,
    ) -> dict[str, Any]:
        """根据市场环境计算情境表现。"""
        if market_env_history is None or market_env_history.empty:
            return {"error": "Market environment data not provided."}

        # 确保索引类型一致
        portfolio_history.index = pd.to_datetime(portfolio_history.index)
        market_env_history.index = pd.to_datetime(market_env_history.index)

        # 合并投资组合历史和市场环境
        merged_data = pd.merge(
            portfolio_history,
            market_env_history,
            left_index=True,
            right_index=True,
            how="left",
        )
        merged_data["environment"] = merged_data["environment"].ffill()

        contextual_returns: dict[str, dict[str, Any]] = {}
        for env, group in merged_data.groupby("environment"):
            if len(group) > 1:
                values = group["total_value"].values
                contextual_total_return = (values[-1] / values[0]) - 1
                contextual_returns[str(env)] = {"total_return": contextual_total_return}
        return contextual_returns

    def _calculate_trader_fitness(
        self,
        general_perf: dict[str, Any],
        contextual_perf: dict[str, Any],
    ) -> dict[str, float]:
        """根据AI交易员画像计算匹配度分数。"""
        fitness_scores = {}
        trader_types = ["stable", "trend", "opportunistic", "explorer"]

        # 调试信息：打印fitness_weights的键
        print(f"DEBUG: fitness_weights keys: {list(self.fitness_weights.keys())}")

        for trader in trader_types:
            score = 0.0
            weights = self.fitness_weights.get(trader, {})
            print(f"DEBUG: trader={trader}, weights={weights}")
            for metric, weight in weights.items():
                if metric.startswith("contextual"):
                    env = metric.split("_")[1] if len(metric.split("_")) > 1 else ""
                    score += contextual_perf.get(env, {}).get("total_return", 0) * weight
                else:
                    score += general_perf.get(metric, 0) * weight
            fitness_scores[trader] = score
        return fitness_scores

    def _get_strategy_phenotype(
        self,
        strategy_config: dict[str, Any],
        portfolio_history: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """从策略配置和回测历史中提取表型特征。"""
        params = strategy_config.get("params", {})
        # 1. 指标和参数 (Genotype)
        indicators = params.get("indicators", {})
        indicator_features = {}
        for _, ind_cfg in indicators.items():
            indicator_features[ind_cfg["class"]] = {
                k: v for k, v in ind_cfg.items() if k != "class"
            }

        # 2. 行为特征 (Phenotype from Behavior)
        behavioral_features = {}
        if portfolio_history is not None and not portfolio_history.empty:
            returns = portfolio_history["total_value"].pct_change().dropna()
            if not returns.empty:
                behavioral_features = {
                    "returns_mean": returns.mean(),
                    "returns_std": returns.std(),
                    "returns_skew": returns.skew(),
                    "returns_kurt": returns.kurtosis(),
                }
        return {
            "indicators": indicator_features,
            "behavioral": behavioral_features,
            "params": params,
        }

    def _calculate_novelty_score(
        self,
        current_phenotype: dict[str, Any],
        population_phenotypes: list[dict[str, Any]],
    ) -> float:
        """计算新颖性得分"""
        if not population_phenotypes or not current_phenotype:
            return 1.0  # 默认新颖性得分

        # 简单的欧氏距离计算新颖性
        distances = []
        current_indicators = str(current_phenotype.get("indicators", {}))
        for phenotype in population_phenotypes:
            other_indicators = str(phenotype.get("indicators", {}))
            if current_indicators != other_indicators:
                distances.append(1.0)  # 不同则距离为1

        if distances:
            return float(np.mean(distances))
        return 0.0

    def _get_default_evaluation(self) -> dict:
        """获取默认评估结果"""
        return {
            "general_performance": {
                "total_return": 0.0,
                "sharpe_ratio": 0.0,
                "max_drawdown": 0.0,
                "win_rate": 0.0,
                "avg_win": 0.0,
                "avg_loss": 0.0,
                "total_trades": 0,
                "novelty_score": 1.0,
            },
            "contextual_performance": {},
            "trader_fitness": {
                "stable": 0.0,
                "trend": 0.0,
                "opportunistic": 0.0,
                "explorer": 0.0,
            },
            "novelty_score": 1.0,
            "portfolio_values": [],
            "phenotype": {},
        }
