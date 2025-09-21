"""
策略评估器，负责对生成的策略进行多维度评估
"""

import logging
from typing import Any

import pandas as pd

from backtest.engine.backtest_engine import BacktestEngine
from core.enums import TraderType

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
        # 初始化回测引擎
        engine = BacktestEngine(strategy_config, initial_capital=self.initial_capital)

        # 运行回测
        backtest_results = engine.run(all_data)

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
        # 实现基础性能指标计算逻辑
        # 这里只是一个示例实现
        total_return = backtest_results.get("total_return", 0.0)
        max_drawdown = backtest_results.get("max_drawdown", 0.0)
        win_rate = backtest_results.get("win_rate", 0.0)
        annual_sharpe = backtest_results.get("annual_sharpe", 0.0)

        return {
            "return": total_return,
            "max_drawdown": max_drawdown,
            "win_rate": win_rate,
            "sharpe": annual_sharpe,
        }

    def _calculate_contextual_performance(
        self, backtest_results: dict[str, Any], market_env_history: pd.DataFrame
    ) -> dict[str, Any]:
        """
        计算情境性能指标

        :param backtest_results: 回测结果
        :param market_env_history: 市场环境历史数据
        :return: 情境性能指标字典
        """
        # 实现情境性能指标计算逻辑
        # 这里只是一个示例实现
        return {"bull_market_return": 0.0, "bear_market_return": 0.0, "sideways_market_return": 0.0}

    def _calculate_novelty_score(
        self, strategy_config: dict[str, Any], population_phenotypes: list[dict[str, Any]]
    ) -> float:
        """
        计算新颖性指标

        :param strategy_config: 策略配置
        :param population_phenotypes: 现有种群表型
        :return: 新颖性得分
        """
        # 实现新颖性指标计算逻辑
        # 这里只是一个示例实现，实际可能需要更复杂的距离计算
        return 0.0

    def _calculate_trader_fitness(
        self,
        general_performance: dict[str, float],
        contextual_performance: dict[str, Any],
        novelty_score: float,
    ) -> dict[str, float]:
        """
        综合计算交易者适应度

        :param general_performance: 基础性能指标
        :param contextual_performance: 情境性能指标
        :param novelty_score: 新颖性得分
        :return: 交易者适应度字典
        """
        # 实现适应度计算逻辑
        # 这里只是一个示例实现

        # 基础适应度计算
        base_fitness = (
            general_performance["return"] * self.fitness_weights["return"]
            - general_performance["max_drawdown"] * self.fitness_weights["max_drawdown"]
            + general_performance["sharpe"] * self.fitness_weights["sharpe"]
            + general_performance["win_rate"] * self.fitness_weights["win_rate"]
        )

        # 情境适应度计算（示例）
        contextual_fitness = (
            contextual_performance["bull_market_return"]
            + contextual_performance["bear_market_return"]
            + contextual_performance["sideways_market_return"]
        )

        # 综合适应度
        total_fitness = base_fitness * 0.7 + contextual_fitness * 0.2 + novelty_score * 0.1

        return {"base": base_fitness, "contextual": contextual_fitness, "total": total_fitness}
