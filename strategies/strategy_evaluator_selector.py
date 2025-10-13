#!/usr/bin/env python3
"""策略评估器选择器模块
"""

from typing import Any

import numpy as np
import pandas as pd

# 导入UnifiedTrainingEvaluator
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zinfra.logging.log_config import get_logger
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework
from zservices.market_env.market_env_factory import MarketEnvJudge
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

logger = get_logger(__name__)


class StrategySelector:
    """策略选择器类"""

    def __init__(
        self,
        evaluator: UnifiedTrainingEvaluator,
        market_judge: MarketEnvJudgeService,
        evolutionary_framework: AIEvolutionaryFramework,
    ):
        """初始化策略评估器和选择器

        参数:
            evaluator: UnifiedTrainingEvaluator 实例，用于执行评估（统一评估器）
            market_judge: MarketEnvJudge 实例，用于判断市场环境
            evolutionary_framework: AIEvolutionaryFramework 实例，用于处理AI策略
        """
        self.evaluator = evaluator
        self.market_judge = market_judge
        self.evolutionary_framework = evolutionary_framework

        # 策略配置
        self.strategy_configs = {}
        self.performance_history = {}
        self.selection_criteria = {
            "sharpe_ratio_weight": 0.3,
            "max_drawdown_weight": 0.2,
            "win_rate_weight": 0.2,
            "profit_factor_weight": 0.15,
            "stability_weight": 0.15,
        }

        logger.info("策略选择器初始化完成")

    def evaluate_strategies(
        self, strategies: list[str], market_data: pd.DataFrame,
    ) -> dict[str, Any]:
        """评估多个策略的表现

        Args:
            strategies: 策略名称列表
            market_data: 市场数据

        Returns:
            策略评估结果

        """
        try:
            if not strategies:
                return {"status": "no_strategies", "results": {}}

            evaluation_results = {}

            for strategy_name in strategies:
                logger.info(f"开始评估策略: {strategy_name}")

                # 获取策略配置
                strategy_config = self.strategy_configs.get(strategy_name, {})

                # 执行策略评估
                result = self._evaluate_single_strategy(strategy_name, market_data, strategy_config)
                evaluation_results[strategy_name] = result

                # 更新历史记录
                self._update_performance_history(strategy_name, result)

            # 计算综合排名
            rankings = self._calculate_strategy_rankings(evaluation_results)

            return {
                "status": "success",
                "results": evaluation_results,
                "rankings": rankings,
                "timestamp": pd.Timestamp.now(),
            }

        except Exception as e:
            logger.error(f"评估策略时发生错误: {e}")
            return {"status": "error", "error": str(e)}

    def _evaluate_single_strategy(
        self, strategy_name: str, market_data: pd.DataFrame, config: dict[str, Any],
    ) -> dict[str, Any]:
        """评估单个策略"""
        try:
            # 判断市场环境
            market_env_result = self.market_judge.judge_market_state(
                index_data=market_data,
                concept_data=None,
                macro_data=None,
                industry_data=None,
                timestamp=pd.Timestamp.now(),
            )
            # 转换为旧版格式
            market_env = market_env_result.environment.value

            # 根据市场环境调整策略参数
            adjusted_config = self._adjust_strategy_for_market(strategy_name, config, market_env)

            # 执行回测评估
            backtest_result = self.evaluator.evaluate_strategy(
                strategy_name, market_data, adjusted_config,
            )

            # 计算性能指标
            performance_metrics = self._calculate_performance_metrics(backtest_result)

            # AI策略特殊处理
            if self._is_ai_strategy(strategy_name):
                ai_metrics = self.evolutionary_framework.evaluate_ai_strategy(
                    strategy_name, backtest_result,
                )
                performance_metrics.update(ai_metrics)

            return {
                "strategy_name": strategy_name,
                "market_environment": market_env,
                "performance_metrics": performance_metrics,
                "backtest_result": backtest_result,
                "config_used": adjusted_config,
            }

        except Exception as e:
            logger.error(f"评估策略 {strategy_name} 时发生错误: {e}")
            return {"strategy_name": strategy_name, "error": str(e), "performance_metrics": {}}

    def _adjust_strategy_for_market(
        self, strategy_name: str, config: dict[str, Any], market_env: str,
    ) -> dict[str, Any]:
        """根据市场环境调整策略参数"""
        adjusted_config = config.copy()

        try:
            # 根据市场环境调整参数
            if market_env == "bull_market":
                # 牛市：增加仓位，降低止损
                adjusted_config["position_size"] = config.get("position_size", 0.1) * 1.2
                adjusted_config["stop_loss"] = config.get("stop_loss", 0.05) * 0.8

            elif market_env == "bear_market":
                # 熊市：减少仓位，提高止损
                adjusted_config["position_size"] = config.get("position_size", 0.1) * 0.6
                adjusted_config["stop_loss"] = config.get("stop_loss", 0.05) * 1.5

            elif market_env == "volatile_sideways":
                # 震荡市：中等仓位，快速止盈止损
                adjusted_config["position_size"] = config.get("position_size", 0.1) * 0.8
                adjusted_config["take_profit"] = config.get("take_profit", 0.1) * 0.7
                adjusted_config["stop_loss"] = config.get("stop_loss", 0.05) * 1.2

            elif market_env == "high_volatility":
                # 高波动：降低仓位，扩大止损
                adjusted_config["position_size"] = config.get("position_size", 0.1) * 0.5
                adjusted_config["stop_loss"] = config.get("stop_loss", 0.05) * 2.0

            logger.info(f"策略 {strategy_name} 已根据市场环境 {market_env} 调整参数")

        except Exception as e:
            logger.error(f"调整策略参数时发生错误: {e}")

        return adjusted_config

    def _calculate_performance_metrics(self, backtest_result: dict[str, Any]) -> dict[str, Any]:
        """计算性能指标"""
        try:
            if "returns" not in backtest_result:
                return {}

            returns = pd.Series(backtest_result["returns"])

            # 基础指标
            total_return = (1 + returns).prod() - 1
            annualized_return = (1 + total_return) ** (252 / len(returns)) - 1
            volatility = returns.std() * np.sqrt(252)

            # 夏普比率
            sharpe_ratio = annualized_return / volatility if volatility > 0 else 0

            # 最大回撤
            cumulative_returns = (1 + returns).cumprod()
            running_max = cumulative_returns.expanding().max()
            drawdown = (cumulative_returns - running_max) / running_max
            max_drawdown = drawdown.min()

            # 胜率
            win_rate = (returns > 0).mean()

            # 盈亏比
            winning_trades = returns[returns > 0]
            losing_trades = returns[returns < 0]

            if len(losing_trades) > 0 and len(winning_trades) > 0:
                profit_factor = winning_trades.mean() / abs(losing_trades.mean())
            else:
                profit_factor = 0

            # 稳定性指标（收益率标准差的倒数）
            stability_score = 1 / (returns.std() + 1e-6)

            return {
                "total_return": total_return,
                "annualized_return": annualized_return,
                "volatility": volatility,
                "sharpe_ratio": sharpe_ratio,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
                "profit_factor": profit_factor,
                "stability_score": stability_score,
                "total_trades": len(returns),
                "winning_trades": len(winning_trades),
                "losing_trades": len(losing_trades),
            }

        except Exception as e:
            logger.error(f"计算性能指标时发生错误: {e}")
            return {}

    def _calculate_strategy_rankings(
        self, evaluation_results: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """计算策略排名"""
        try:
            rankings = []

            for strategy_name, result in evaluation_results.items():
                if "performance_metrics" not in result or not result["performance_metrics"]:
                    continue

                metrics = result["performance_metrics"]

                # 计算综合得分
                score = 0
                score += (
                    metrics.get("sharpe_ratio", 0) * self.selection_criteria["sharpe_ratio_weight"]
                )
                score += (1 - abs(metrics.get("max_drawdown", 0))) * self.selection_criteria[
                    "max_drawdown_weight"
                ]
                score += metrics.get("win_rate", 0) * self.selection_criteria["win_rate_weight"]
                score += (
                    min(metrics.get("profit_factor", 0), 5)
                    / 5
                    * self.selection_criteria["profit_factor_weight"]
                )
                score += (
                    min(metrics.get("stability_score", 0), 10)
                    / 10
                    * self.selection_criteria["stability_weight"]
                )

                rankings.append(
                    {"strategy_name": strategy_name, "score": score, "metrics": metrics},
                )

            # 按得分排序
            rankings.sort(key=lambda x: x["score"], reverse=True)

            # 添加排名
            for i, ranking in enumerate(rankings):
                ranking["rank"] = i + 1

            return rankings

        except Exception as e:
            logger.error(f"计算策略排名时发生错误: {e}")
            return []

    def _is_ai_strategy(self, strategy_name: str) -> bool:
        """判断是否为AI策略"""
        ai_keywords = ["ai", "ml", "neural", "deep", "lstm", "transformer"]
        return any(keyword in strategy_name.lower() for keyword in ai_keywords)

    def _update_performance_history(self, strategy_name: str, result: dict[str, Any]):
        """更新策略性能历史"""
        try:
            if strategy_name not in self.performance_history:
                self.performance_history[strategy_name] = []

            history_entry = {
                "timestamp": pd.Timestamp.now(),
                "performance_metrics": result.get("performance_metrics", {}),
                "market_environment": result.get("market_environment", "unknown"),
            }

            self.performance_history[strategy_name].append(history_entry)

            # 保持历史记录在合理范围内
            if len(self.performance_history[strategy_name]) > 100:
                self.performance_history[strategy_name] = self.performance_history[strategy_name][
                    -100:
                ]

        except Exception as e:
            logger.error(f"更新性能历史时发生错误: {e}")

    def select_best_strategy(
        self, strategies: list[str], market_data: pd.DataFrame,
    ) -> dict[str, Any]:
        """选择最佳策略"""
        try:
            # 评估所有策略
            evaluation_results = self.evaluate_strategies(strategies, market_data)

            if evaluation_results["status"] != "success":
                return evaluation_results

            rankings = evaluation_results["rankings"]

            if not rankings:
                return {"status": "no_valid_strategies", "selected_strategy": None}

            # 选择排名第一的策略
            best_strategy = rankings[0]

            return {
                "status": "success",
                "selected_strategy": best_strategy["strategy_name"],
                "selection_score": best_strategy["score"],
                "performance_metrics": best_strategy["metrics"],
                "all_rankings": rankings,
            }

        except Exception as e:
            logger.error(f"选择最佳策略时发生错误: {e}")
            return {"status": "error", "error": str(e)}

    def update_strategy_config(self, strategy_name: str, config: dict[str, Any]):
        """更新策略配置"""
        self.strategy_configs[strategy_name] = config
        logger.info(f"策略 {strategy_name} 配置已更新")

    def update_selection_criteria(self, criteria: dict[str, float]):
        """更新选择标准权重"""
        self.selection_criteria.update(criteria)

        # 确保权重总和为1
        total_weight = sum(self.selection_criteria.values())
        if total_weight > 0:
            for key in self.selection_criteria:
                self.selection_criteria[key] /= total_weight

        logger.info(f"选择标准已更新: {self.selection_criteria}")

    def get_performance_history(self, strategy_name: str) -> list[dict[str, Any]]:
        """获取策略性能历史"""
        return self.performance_history.get(strategy_name, [])

    def get_status(self) -> dict[str, Any]:
        """获取选择器状态"""
        return {
            "selector_name": "StrategySelector",
            "registered_strategies": list(self.strategy_configs.keys()),
            "selection_criteria": self.selection_criteria,
            "performance_history_count": {
                name: len(history) for name, history in self.performance_history.items()
            },
        }


def create_strategy_selector(
    evaluator: UnifiedTrainingEvaluator,
    market_judge: MarketEnvJudge,
    evolutionary_framework: AIEvolutionaryFramework,
) -> StrategySelector:
    """创建策略选择器实例

    Args:
        evaluator: UnifiedTrainingEvaluator统一评估器实例
        market_judge: 市场判断器实例
        evolutionary_framework: AI进化框架实例

    Returns:
        StrategySelector实例

    """
    return StrategySelector(evaluator, market_judge, evolutionary_framework)
