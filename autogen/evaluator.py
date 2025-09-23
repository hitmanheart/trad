"""
策略评估器，负责对生成的策略进行多维度评估
"""

import logging
from typing import Any

import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine
from core.enums import TraderType

from .evaluator_helpers import (
    calculate_categorical_similarity,
    calculate_composite_fitness,
    calculate_list_similarity,
    calculate_numeric_similarity,
)

logger = logging.getLogger(__name__)


class StrategyEvaluator:
    """
    策略评估器，负责对生成的策略进行多维度评估
    """

    def __init__(
        self, initial_capital: float = 1000000.0, fitness_weights: dict[str, float] = None
    ):
        """
        初始化策略评估器

        Args:
            initial_capital: 初始资金
            fitness_weights: 各项评估指标的权重
        """
        self.initial_capital = initial_capital
        if fitness_weights is None:
            # 默认权重配置
            self.fitness_weights = {
                "return": 0.3,
                "risk": 0.2,
                "sharpe": 0.2,
                "max_drawdown": 0.15,
                "win_rate": 0.1,
                "fitness": 0.05,
            }
        else:
            self.fitness_weights = fitness_weights

        # Debug info: print fitness_weights keys in constructor
        weights_keys = list(self.fitness_weights.keys())
        print(f"DEBUG: StrategyEvaluator.__init__ fitness_weights keys: {weights_keys}")

    def evaluate(
        self,
        strategy_config: dict[str, Any],
        trader_type: TraderType,
        all_data: dict[str, pd.DataFrame],
        market_env_history: pd.DataFrame,
        population_phenotypes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """
        评估给定策略配置在历史数据上的表现，并提供多维度分析。

        :param strategy_config: 策略配置字典。
        :param trader_type: 交易者类型。
        :param all_data: 预加载的股票数据。
        :param market_env_history: 带有市场环境标签的时间序列DataFrame。
        :param population_phenotypes: 用于新颖性计算的现有种群表型列表。
        :return: 包含多维度评估结果的字典。
        """
        try:
            # 初始化回测引擎 - 修复接口不匹配问题
            backtest_config = {
                "backtest": {
                    "initial_capital": self.initial_capital,
                    "commission": 0.001,
                    "slippage": 0.001,
                }
            }
            engine = BacktestEngine(config=backtest_config)

            # 转换数据格式：从 dict[str, pd.DataFrame] 转为 MarketData 对象
            from infra.persistence.structures import MarketData

            # 创建 MarketData 对象
            market_data = MarketData()
            for symbol, df in all_data.items():
                if not df.empty:
                    market_data.add_symbol_data(symbol, df)

            # 创建策略实例 - 使用 GeneratedStrategy
            from autogen.generated_strategy import GeneratedStrategy, GeneratedStrategyConfig

            strategy_config_obj = GeneratedStrategyConfig(
                id=f"eval_strategy_{hash(str(strategy_config))}",
                name=f"EvalStrategy_{trader_type.value}",
                version="1.0.0",
                description=f"Generated strategy for {trader_type.value} evaluation",
                parameters=strategy_config.get("parameters", {}),
                indicators=strategy_config.get("indicators", {}),
                decision_logic=strategy_config.get("decision_logic", {}),
                risk_management=strategy_config.get("risk_management", {}),
            )

            strategy = GeneratedStrategy(strategy_config_obj)

            # 运行回测 - 使用正确的接口
            backtest_results = engine.run_single_strategy_backtest(
                strategy=strategy,
                market_data=market_data,
                initial_cash=self.initial_capital,
                commission=backtest_config["backtest"]["commission"],
                slippage=backtest_config["backtest"]["slippage"],
            )

        except Exception as e:
            logger.error(f"回测执行失败: {e}")
            # 返回默认结果，避免进化过程中断
            backtest_results = {
                "portfolio": None,
                "portfolio_history": [],
                "trades": [],
                "total_return": 0.0,
                "max_drawdown": -1.0,  # 惩罚性的最大回撤
                "win_rate": 0.0,
                "annual_sharpe": -1.0,  # 惩罚性的夏普比率
            }

        # 计算基础性能指标
        general_performance = self._calculate_general_performance(backtest_results)

        # 计算情境性能指标
        contextual_performance = self._calculate_contextual_performance(
            backtest_results, market_env_history
        )

        # 计算新颖性指标
        novelty_score = self._calculate_novelty_score(strategy_config, population_phenotypes)

        # 综合计算交易者适应度
        trader_fitness = self._calculate_trader_fitness(
            general_performance, contextual_performance, novelty_score
        )

        # Debug info: print trader_fitness keys
        print(f"DEBUG: trader_fitness keys: {list(trader_fitness.keys())}")

        return {
            "general_performance": general_performance,
            "contextual_performance": contextual_performance,
            "novelty_score": novelty_score,
            "trader_fitness": trader_fitness,
            "phenotype": {},  # 留空，由进化过程填充
            "signals": [],  # 留空，由进化过程填充
            "fitness": 0.0,  # 留空，由进化过程填充
            "metadata": {},  # 留空，由进化过程填充
        }

    def _calculate_general_performance(self, backtest_results: dict[str, Any]) -> dict[str, float]:
        """
        计算基础性能指标

        :param backtest_results: 回测结果
        :return: 基础性能指标字典
        """
        try:
            # 从回测结果中提取性能指标
            portfolio = backtest_results.get("portfolio")
            portfolio_history = backtest_results.get("portfolio_history", [])
            trades = backtest_results.get("trades", [])

            # 计算总收益率
            if portfolio and hasattr(portfolio, "total_value"):
                total_return = (portfolio.total_value - self.initial_capital) / self.initial_capital
            else:
                total_return = backtest_results.get("total_return", 0.0)

            # 计算最大回撤
            max_drawdown = 0.0
            if portfolio_history:
                peak = self.initial_capital
                for record in portfolio_history:
                    value = record.get("total_value", self.initial_capital)
                    if value > peak:
                        peak = value
                    drawdown = (peak - value) / peak
                    if drawdown > max_drawdown:
                        max_drawdown = drawdown
            else:
                max_drawdown = abs(backtest_results.get("max_drawdown", 0.0))

            # 计算胜率
            win_rate = 0.0
            if trades:
                winning_trades = sum(1 for trade in trades if trade.get("pnl", 0) > 0)
                win_rate = winning_trades / len(trades) if len(trades) > 0 else 0.0
            else:
                win_rate = backtest_results.get("win_rate", 0.0)

            # 计算夏普比率
            annual_sharpe = 0.0
            if portfolio_history and len(portfolio_history) > 1:
                returns = []
                for i in range(1, len(portfolio_history)):
                    prev_value = portfolio_history[i - 1].get("total_value", self.initial_capital)
                    curr_value = portfolio_history[i].get("total_value", self.initial_capital)
                    if prev_value > 0:
                        returns.append((curr_value - prev_value) / prev_value)

                if returns:
                    import numpy as np

                    mean_return = np.mean(returns)
                    std_return = np.std(returns)
                    if std_return > 0:
                        annual_sharpe = (mean_return * 252) / (std_return * np.sqrt(252))
            else:
                annual_sharpe = backtest_results.get("annual_sharpe", 0.0)

            return {
                "return": total_return,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
                "sharpe": annual_sharpe,
            }

        except Exception as e:
            logger.error(f"计算基础性能指标失败: {e}")
            # 返回默认值，避免进化过程中断
            return {
                "return": 0.0,
                "max_drawdown": 1.0,  # 惩罚性的最大回撤
                "win_rate": 0.0,
                "sharpe": -1.0,  # 惩罚性的夏普比率
            }

    def _calculate_contextual_performance(
        self, backtest_results: dict[str, Any], market_env_history: pd.DataFrame
    ) -> dict[str, float]:
        """
        计算情境性能指标

        :param backtest_results: 回测结果
        :param market_env_history: 市场环境历史数据
        :return: 情境性能指标字典
        """
        try:
            # 从回测结果中提取交易记录
            trades = backtest_results.get("trades", [])
            portfolio_history = backtest_results.get("portfolio_history", [])

            # 计算市场基准收益率
            market_return = 0.0
            if not market_env_history.empty and len(market_env_history) > 1:
                first_price = market_env_history.iloc[0].get("close", 1.0)
                last_price = market_env_history.iloc[-1].get("close", 1.0)
                if first_price > 0:
                    market_return = (last_price - first_price) / first_price

            # 计算策略相对市场的超额收益
            strategy_return = backtest_results.get("total_return", 0.0)
            if "portfolio" in backtest_results and hasattr(
                backtest_results["portfolio"], "total_value"
            ):
                strategy_return = (
                    backtest_results["portfolio"].total_value - self.initial_capital
                ) / self.initial_capital

            alpha = strategy_return - market_return

            # 计算波动率适应性（在不同市场波动环境下的表现稳定性）
            volatility_adaptation = 0.0
            if portfolio_history and len(portfolio_history) > 10:
                # 将历史分为高波动和低波动期间
                returns = []
                for i in range(1, len(portfolio_history)):
                    prev_value = portfolio_history[i - 1].get("total_value", self.initial_capital)
                    curr_value = portfolio_history[i].get("total_value", self.initial_capital)
                    if prev_value > 0:
                        returns.append((curr_value - prev_value) / prev_value)

                if len(returns) > 10:
                    import numpy as np

                    # 计算滚动波动率
                    window_size = min(10, len(returns) // 3)
                    rolling_volatilities = []
                    for i in range(window_size, len(returns)):
                        window_returns = returns[i - window_size : i]
                        rolling_volatilities.append(np.std(window_returns))

                    if rolling_volatilities:
                        # 波动率适应性 = 1 - 不同波动环境下收益率的标准差
                        high_vol_periods = [
                            i
                            for i, vol in enumerate(rolling_volatilities)
                            if vol > np.median(rolling_volatilities)
                        ]
                        low_vol_periods = [
                            i
                            for i, vol in enumerate(rolling_volatilities)
                            if vol <= np.median(rolling_volatilities)
                        ]

                        if high_vol_periods and low_vol_periods:
                            high_vol_returns = [returns[i] for i in high_vol_periods]
                            low_vol_returns = [returns[i] for i in low_vol_periods]

                            high_vol_mean = np.mean(high_vol_returns)
                            low_vol_mean = np.mean(low_vol_returns)

                            # 适应性越好，不同环境下收益差异越小
                            volatility_adaptation = max(
                                0, 1 - abs(high_vol_mean - low_vol_mean) * 10
                            )

            # 计算交易效率（盈利交易的平均持仓时间 vs 亏损交易的平均持仓时间）
            trade_efficiency = 0.5  # 默认中性值
            if trades:
                profitable_trades = [t for t in trades if t.get("pnl", 0) > 0]
                losing_trades = [t for t in trades if t.get("pnl", 0) <= 0]

                if profitable_trades and losing_trades:
                    import numpy as np

                    # 假设交易记录中有持仓时间信息
                    profitable_duration = np.mean([t.get("duration", 1) for t in profitable_trades])
                    losing_duration = np.mean([t.get("duration", 1) for t in losing_trades])

                    # 效率 = 盈利交易持仓时间相对较短时得分更高
                    if losing_duration > 0:
                        trade_efficiency = min(1.0, losing_duration / (profitable_duration + 1e-6))

            return {
                "alpha": alpha,
                "volatility_adaptation": volatility_adaptation,
                "trade_efficiency": trade_efficiency,
            }

        except Exception as e:
            logger.error(f"计算情境性能指标失败: {e}")
            # 返回中性默认值
            return {
                "alpha": 0.0,
                "volatility_adaptation": 0.5,
                "trade_efficiency": 0.5,
            }

    def _calculate_novelty_score(
        self, strategy_config: dict[str, Any], population_phenotypes: list[dict[str, Any]]
    ) -> float:
        """
        计算新颖性指标

        :param strategy_config: 策略配置
        :param population_phenotypes: 现有种群表型
        :return: 新颖性得分
        """
        try:
            if not population_phenotypes:
                return 1.0  # 如果没有现有策略，新颖性最高

            # 提取当前策略的关键特征
            current_features = self._extract_strategy_features(strategy_config)

            # 计算与现有策略的相似度
            max_similarity = 0.0
            for existing_strategy in population_phenotypes:
                existing_features = self._extract_strategy_features(existing_strategy)
                similarity = self._calculate_feature_similarity(current_features, existing_features)
                max_similarity = max(max_similarity, similarity)

            # 新颖性 = 1 - 最大相似度
            novelty_score = 1.0 - max_similarity
            return max(0.0, min(1.0, novelty_score))

        except Exception as e:
            logger.error(f"计算新颖性得分失败: {e}")
            return 0.5  # 返回中性默认值

    def _extract_strategy_features(self, strategy_config: dict[str, Any]) -> dict[str, Any]:
        """
        从策略配置中提取关键特征

        :param strategy_config: 策略配置
        :return: 特征字典
        """
        features = {}

        # 提取策略类型
        features["strategy_type"] = strategy_config.get("strategy_type", "unknown")

        # 提取参数特征
        parameters = strategy_config.get("parameters", {})

        # 数值参数的归一化特征
        numeric_params = {}
        for key, value in parameters.items():
            if isinstance(value, int | float):
                numeric_params[key] = value
        features["numeric_params"] = numeric_params

        # 分类参数特征
        categorical_params = {}
        for key, value in parameters.items():
            if isinstance(value, str | bool):
                categorical_params[key] = str(value)
        features["categorical_params"] = categorical_params

        # 提取指标和信号特征
        features["indicators"] = strategy_config.get("indicators", [])
        features["signals"] = strategy_config.get("signals", [])

        return features

    def _calculate_feature_similarity(
        self, features1: dict[str, Any], features2: dict[str, Any]
    ) -> float:
        """
        计算两个特征集合的相似度

        :param features1: 特征集合1
        :param features2: 特征集合2
        :return: 相似度 (0-1)
        """
        try:
            similarities = []

            # 策略类型相似度
            if features1.get("strategy_type") == features2.get("strategy_type"):
                similarities.append(1.0)
            else:
                similarities.append(0.0)

            # 数值参数相似度
            numeric_sim = calculate_numeric_similarity(
                features1.get("numeric_params", {}), features2.get("numeric_params", {})
            )
            similarities.append(numeric_sim)

            # 分类参数相似度
            categorical_sim = calculate_categorical_similarity(
                features1.get("categorical_params", {}), features2.get("categorical_params", {})
            )
            similarities.append(categorical_sim)

            # 指标相似度
            indicators_sim = calculate_list_similarity(
                features1.get("indicators", []), features2.get("indicators", [])
            )
            similarities.append(indicators_sim)

            # 信号相似度
            signals_sim = calculate_list_similarity(
                features1.get("signals", []), features2.get("signals", [])
            )
            similarities.append(signals_sim)

            # 加权平均相似度
            weights = [0.3, 0.25, 0.2, 0.15, 0.1]  # 策略类型权重最高
            weighted_similarity = sum(s * w for s, w in zip(similarities, weights, strict=False))

            return weighted_similarity

        except Exception as e:
            logger.error(f"计算特征相似度失败: {e}")
            return 0.5

    def _calculate_trader_fitness(
        self,
        general_performance: dict[str, float],
        contextual_performance: dict[str, float],
        novelty_score: float,
    ) -> dict[str, float]:
        """
        综合计算交易者适应度

        :param general_performance: 基础性能指标
        :param contextual_performance: 情境性能指标
        :param novelty_score: 新颖性得分
        :return: 交易者适应度字典
        """
        try:
            # 合并所有性能指标
            all_metrics = {**general_performance, **contextual_performance}

            # 使用辅助函数计算综合适应度
            total_fitness = calculate_composite_fitness(
                performance_metrics=all_metrics,
                novelty_score=novelty_score,
                weights=self.fitness_weights,
            )

            # 计算基础适应度（仅使用基础性能指标）
            base_fitness = calculate_composite_fitness(
                performance_metrics=general_performance,
                novelty_score=0.0,  # 基础适应度不考虑新颖性
                weights={
                    "return": self.fitness_weights.get("return", 0.25),
                    "max_drawdown": self.fitness_weights.get("max_drawdown", 0.20),
                    "sharpe": self.fitness_weights.get("sharpe", 0.20),
                    "win_rate": self.fitness_weights.get("win_rate", 0.15),
                },
            )

            # 计算情境适应度（仅使用情境性能指标）
            contextual_fitness = calculate_composite_fitness(
                performance_metrics=contextual_performance,
                novelty_score=0.0,  # 情境适应度不考虑新颖性
                weights={
                    "alpha": 0.4,
                    "volatility_adaptation": 0.3,
                    "trade_efficiency": 0.3,
                },
            )

            return {"base": base_fitness, "contextual": contextual_fitness, "total": total_fitness}

        except Exception as e:
            logger.error(f"计算交易者适应度失败: {e}")
            # 返回默认低适应度值
            return {"base": 0.1, "contextual": 0.1, "total": 0.1}
