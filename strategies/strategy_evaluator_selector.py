import json
import warnings

# 配置日志
import logging
import time

from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from scipy.stats import ttest_ind, wilcoxon

from core.evaluation import SSOTEvaluator
from strategies.evolutionary_optimizer import AIEvolutionaryFramework, RewardMechanism
from strategies.market_env_judge import MarketEnvJudge

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler("strategy_evaluation.log"), logging.StreamHandler()],
)
logger = logging.getLogger("StrategySelector")








class StrategySelector:
    """策略选择器：根据市场环境和策略性能选择最优策略"""

    def __init__(
        self,
        evaluator: SSOTEvaluator,
        market_judge: MarketEnvJudge,
        evolutionary_framework: AIEvolutionaryFramework,
    ):
        self.evaluator = evaluator
        self.market_judge = market_judge
        self.evolutionary_framework = evolutionary_framework
        self.strategy_environment_fitness = {}
        self.best_strategy_history = []

    def update_strategy_fitness(self, strategy_name: str, market_env: str, performance: float):
        """更新策略在特定市场环境下的适应度"""
        if strategy_name not in self.strategy_environment_fitness:
            self.strategy_environment_fitness[strategy_name] = {}

        if market_env not in self.strategy_environment_fitness[strategy_name]:
            self.strategy_environment_fitness[strategy_name][market_env] = []

        self.strategy_environment_fitness[strategy_name][market_env].append(performance)

    def select_best_strategy(self, market_data: pd.DataFrame) -> Tuple[Optional[str], Dict[str, Any], Dict[str, Any]]:
        """选择当前市场环境下的最优策略

        参数:
            market_data: 当前市场数据

        返回:
            (最佳策略名称, 策略参数, 详细性能指标字典)
        """
        # 分析市场环境
        market_env_prob = self.market_judge.analyze_market_environment(market_data)
        dominant_env = max(market_env_prob.items(), key=lambda x: x[1])[0]

        # 获取策略排名
        strategy_ranking = self.evaluator.get_strategy_ranking()

        # 结合市场环境和策略排名选择最佳策略
        best_strategy = None
        best_score = -np.inf

        for strategy_name, avg_reward in strategy_ranking:
            # 计算策略在当前市场环境下的适应度
            if (
                strategy_name in self.strategy_environment_fitness
                and dominant_env in self.strategy_environment_fitness[strategy_name]
            ):
                env_fitness = np.mean(self.strategy_environment_fitness[strategy_name][dominant_env])
            else:
                env_fitness = 0.5  # 默认适应度

            # 综合得分 = 平均奖励 * 市场环境概率 + 环境适应度 * 市场环境概率
            combined_score = avg_reward * market_env_prob[dominant_env] + env_fitness * market_env_prob[dominant_env]

            if combined_score > best_score:
                best_score = combined_score
                best_strategy = strategy_name

        # 如果没有最佳策略，选择排名第一的策略
        if best_strategy is None and strategy_ranking:
            best_strategy = strategy_ranking[0][0]

        # 获取最佳策略的性能指标和参数
        if best_strategy:
            self.best_strategy_history.append((best_strategy, dominant_env, best_score))

            # 获取最新性能指标
            latest_metrics = {}
            if (
                best_strategy in self.evaluator.metrics_history
                and self.evaluator.metrics_history[best_strategy]
            ):
                latest_metrics = self.evaluator.metrics_history[best_strategy][-1]

            # 获取策略参数
            strategy_params = self.evolutionary_framework.get_best_parameters(best_strategy)

            return best_strategy, strategy_params, latest_metrics
        else:
            return None, {}, {}

    def save_selection_history(self, file_path: str):
        """保存策略选择历史"""
        with open(file_path, "w") as f:
            json.dump(self.best_strategy_history, f)

    def validate_strategies(
        self, strategy_candidates: Dict[str, Callable], data: pd.DataFrame, n_splits: int = 5
    ) -> Dict[str, Any]:
        """
        验证多个候选策略的性能

        参数:
            strategy_candidates: 候选策略字典
            data: 数据集
            n_splits: 交叉验证折数

        返回:
            验证结果
        """
        logger.info(f"开始验证{len(strategy_candidates)}个候选策略")

        # 使用自动化模型选择
        best_name, best_result = self.evaluator.automated_model_selection(strategy_candidates, data, n_splits=n_splits)

        # 对最佳策略进行鲁棒性分析
        if best_name:
            logger.info(f"对最佳策略{best_name}进行鲁棒性分析")
            robustness_result = self.evaluator.robustness_analysis(
                best_name, strategy_candidates[best_name], data, market_judge=self.market_judge
            )
        else:
            robustness_result = {}

        result = {
            "best_strategy": best_name,
            "best_strategy_result": best_result,
            "robustness_analysis": robustness_result,
        }

        logger.info(f"策略验证完成，最佳策略: {best_name}")
        return result

    def compare_strategies(
        self,
        strategy_name1: str,
        strategy_name2: str,
        strategy_func1: Callable,
        strategy_func2: Callable,
        data: pd.DataFrame,
    ) -> Dict[str, Any]:
        """
        比较两个策略的性能

        参数:
            strategy_name1: 第一个策略名称
            strategy_name2: 第二个策略名称
            strategy_func1: 第一个策略函数
            strategy_func2: 第二个策略函数
            data: 数据集

        返回:
            比较结果
        """
        logger.info(f"开始比较{strategy_name1}和{strategy_name2}策略")

        # 对两个策略进行交叉验证
        cv_result1 = self.evaluator.purged_walk_forward(strategy_name1, strategy_func1, data)
        cv_result2 = self.evaluator.purged_walk_forward(strategy_name2, strategy_func2, data)

        # 如果交叉验证失败，尝试使用完整数据回测
        if not cv_result1 or not cv_result2:
            logger.warning("交叉验证失败，使用完整数据回测")
            try:
                # 回测两个策略
                strategy1 = strategy_func1(data)
                strategy2 = strategy_func2(data)
                backtest1 = strategy1.backtest(data)
                backtest2 = strategy2.backtest(data)

                # 获取收益率序列
                returns1 = np.array(backtest1["daily_returns"])
                returns2 = np.array(backtest2["daily_returns"])
            except Exception as e:
                logger.error(f"回测失败: {e}")
                return {}
        else:
            # 从交叉验证结果中提取平均收益率序列
            # 这里简化处理，实际应该更复杂
            returns1 = np.array([r["total_return"] for r in cv_result1["all_fold_results"]])
            returns2 = np.array([r["total_return"] for r in cv_result2["all_fold_results"]])

        # 执行统计验证
        stat_result = self.evaluator.statistical_validation(strategy_name1, strategy_name2, returns1, returns2)

        result = {
            "cv_result1": cv_result1,
            "cv_result2": cv_result2,
            "statistical_validation": stat_result,
            "better_strategy": strategy_name1 if stat_result["mean_diff"] > 0 else strategy_name2,
        }

        logger.info(f"策略比较完成，{result['better_strategy']}表现更优")
        return result

    def adapt_to_market_changes(
        self, strategy_candidates: Dict[str, Callable], data: pd.DataFrame, lookback_period: int = 60
    ) -> Dict[str, Any]:
        """
        适应市场变化，动态调整策略

        参数:
            strategy_candidates: 候选策略字典
            data: 最新市场数据
            lookback_period: 回溯期长度

        返回:
            适应结果
        """
        logger.info("开始适应市场变化")

        # 分析当前市场环境
        market_env_prob = self.market_judge.analyze_market_environment(data)
        dominant_env = max(market_env_prob.items(), key=lambda x: x[1])[0]
        logger.info(f"当前市场环境: {dominant_env}")

        # 使用最近数据进行策略验证
        recent_data = data.tail(lookback_period)

        # 验证候选策略
        validation_result = self.validate_strategies(strategy_candidates, recent_data)

        # 选择最佳策略
        best_strategy = validation_result.get("best_strategy")

        # 更新策略适应度
        if best_strategy and validation_result["best_strategy_result"]:
            best_score = validation_result["best_strategy_result"]["mean_sharpe_ratio"]
            self.update_strategy_fitness(best_strategy, dominant_env, best_score)

        result = {
            "current_market_env": dominant_env,
            "validation_result": validation_result,
            "selected_strategy": best_strategy,
        }

        logger.info(f"适应市场变化完成，选择策略: {best_strategy}")
        return result
