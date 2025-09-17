import json
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd

from core.evaluation import SSOTEvaluator
from core.logging.log_config import get_logger
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.market_env_judge import MarketEnvJudge

logger = get_logger(__name__)


class StrategySelector:
    """策略选择器：评估训练结果，并根据市场环境选择最优策略。"""

    def __init__(
        self,
        evaluator: SSOTEvaluator,
        market_judge: MarketEnvJudge,
        evolutionary_framework: AIEvolutionaryFramework,
    ):
        """
        初始化评估器和选择器。

        参数:
            evaluator: SSOTEvaluator 实例，用于执行评估。
            market_judge: MarketEnvJudge 实例，用于判断市场环境。
            evolutionary_framework: AIEvolutionaryFramework 实例，用于处理AI策略。
        """
        self.evaluator = evaluator
        self.market_judge = market_judge
        self.evolutionary_framework = evolutionary_framework
        self.strategy_environment_fitness: dict[str, dict[str, list]] = {}
        self.best_strategy_history: list = []
        self.default_reward_function = self._default_reward_function

    def set_default_reward_function(self, reward_function: Callable):
        """设置默认的奖励函数。"""
        self.default_reward_function = reward_function

    def update_strategy_fitness(self, strategy_name: str, market_env: str, performance: float):
        """更新策略在特定市场环境下的适应度。"""
        if strategy_name not in self.strategy_environment_fitness:
            self.strategy_environment_fitness[strategy_name] = {}
        if market_env not in self.strategy_environment_fitness[strategy_name]:
            self.strategy_environment_fitness[strategy_name][market_env] = []
        self.strategy_environment_fitness[strategy_name][market_env].append(performance)
        logger.debug(f"Updated fitness for {strategy_name} in {market_env}: {performance}")

    def evaluate_training_results(
        self,
        training_results: dict[str, Any],
        market_data: pd.DataFrame,
        reward_function: Callable | None = None,
    ) -> dict[str, float]:
        """
        评估训练结果，计算各策略的得分。

        参数:
            training_results: 训练产出的结果，包含各策略的性能指标。
            market_data: 市场数据。
            reward_function: 自定义奖励函数，可选。

        返回:
            一个字典，包含每个策略的最终得分。
        """
        if reward_function is None:
            reward_function = self.default_reward_function

        dominant_env = self.market_judge.analyze_market_regime(market_data)
        logger.info(f"Dominant market environment: {dominant_env}")

        scores = {}
        for strategy_name, results in training_results.items():
            score = reward_function(results, dominant_env)
            scores[strategy_name] = score
            self.update_strategy_fitness(strategy_name, dominant_env, score)
            logger.info(
                f"Strategy '{strategy_name}' scored {score:.4f} in '{dominant_env}' environment."
            )

        return scores

    def select_best_model(
        self, strategy_candidates: dict[str, Callable], data: pd.DataFrame, n_splits: int = 5
    ) -> dict[str, Any]:
        """
        从候选策略中选择最佳模型。

        参数:
            strategy_candidates: 候选策略字典 {策略名: 策略函数}。
            data: 用于评估的数据集。
            n_splits: 交叉验证的折数。

        返回:
            包含最佳策略名称和其详细评估结果的字典。
        """
        logger.info(
            f"Starting automated model selection from {len(strategy_candidates)} candidates."
        )
        try:
            best_name, best_result = self.evaluator.automated_model_selection(
                strategy_candidates, data, n_splits=n_splits
            )

            if not best_name:
                logger.warning("Automated model selection did not return a best strategy.")
                return {"best_strategy_name": None, "best_strategy_result": {}}

            logger.info(f"Best strategy selected by evaluator: {best_name}")

            # 对最佳策略进行鲁棒性分析
            robustness_report = self.evaluator.robustness_check(
                strategy_func=strategy_candidates[best_name], data=data, strategy_name=best_name
            )

            result = {
                "best_strategy_name": best_name,
                "best_strategy_result": best_result,
                "robustness_report": robustness_report,
            }
            logger.info(f"Strategy validation complete. Best strategy: {best_name}")
            return result

        except Exception as e:
            logger.error(f"An error occurred during model selection: {e}", exc_info=True)
            return {"best_strategy_name": None, "best_strategy_result": {}, "error": str(e)}

    def run_automated_evaluation_and_selection(
        self,
        training_results: dict[str, Any],
        market_data: pd.DataFrame,
        strategy_candidates: dict[str, Callable],
        reward_function: Callable | None = None,
    ) -> dict[str, Any]:
        """
        运行自动化的评估和选择流程。

        参数:
            training_results: 训练产出的结果。
            market_data: 市场数据。
            strategy_candidates: 候选策略字典。
            reward_function: 自定义奖励函数。

        返回:
            一个包含评估和选择全过程结果的字典。
        """
        logger.info("Starting automated evaluation and selection process.")

        # 1. 评估训练结果
        evaluated_scores = self.evaluate_training_results(
            training_results, market_data, reward_function
        )

        # 2. 从候选者中选择最佳模型
        validation_result = self.select_best_model(strategy_candidates, market_data)
        best_strategy = validation_result.get("best_strategy_name")

        if not best_strategy:
            logger.error("Failed to select a best strategy. Aborting.")
            return {"error": "Failed to select a best strategy."}

        # 3. 记录历史
        best_score = evaluated_scores.get(best_strategy, float("nan"))
        dominant_env = self.market_judge.analyze_market_regime(market_data)
        self.best_strategy_history.append((best_strategy, dominant_env, best_score))

        # 4. 组装最终结果
        final_result = {
            "evaluated_scores": evaluated_scores,
            "validation_result": validation_result,
            "selected_strategy": best_strategy,
            "dominant_environment": dominant_env,
            "final_score": best_score,
        }

        logger.info(
            f"Process complete. Selected strategy: {best_strategy} with score {best_score:.4f}"
        )
        return final_result

    def _default_reward_function(self, results: dict[str, Any], market_env: str) -> float:
        """
        一个默认的奖励函数，可以根据需要进行扩展。
        简单地将夏普比率作为主要评估指标。
        """
        sharpe = results.get("sharpe_ratio", 0.0)
        # 可以根据 market_env 调整权重
        if market_env == "趋势":
            return sharpe * 1.2
        elif market_env == "震荡":
            return sharpe * 0.8
        else:
            return sharpe

    def save_history(self, file_path: str):
        """保存策略选择历史到文件。"""
        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(self.best_strategy_history, f, indent=4)
            logger.info(f"Successfully saved selection history to {file_path}")
        except OSError as e:
            logger.error(f"Failed to save history to {file_path}: {e}")


# 示例用法
if __name__ == "__main__":
    # 假设我们有以下组件的模拟实例
    class MockEvaluator:
        def automated_model_selection(self, candidates, data, n_splits):
            # 模拟选择第一个策略为最佳
            best_name = list(candidates.keys())[0]
            best_result = {"sharpe_ratio": 2.5, "max_drawdown": 0.1}
            return best_name, best_result

        def robustness_check(self, strategy_func, data, strategy_name):
            return {"stability_score": 0.9, "notes": "Stable under various conditions."}

    class MockMarketJudge:
        def analyze_market_regime(self, data):
            # 模拟返回趋势市场
            return "趋势"

    class MockAIEvolutionaryFramework:
        pass

    # 模拟策略函数
    def strategy_alpha(data):
        signals = pd.Series(np.random.choice([0, 1, -1], size=len(data)), index=data.index)
        return signals

    def strategy_beta(data):
        signals = pd.Series(np.random.choice([0, 1, -1], size=len(data)), index=data.index)
        return signals

    # 模拟数据
    market_data = pd.DataFrame(np.random.randn(100, 4), columns=["open", "high", "low", "close"])

    # 模拟训练结果
    training_results = {
        "strategy_alpha": {"sharpe_ratio": 2.5, "max_drawdown": 0.1, "win_rate": 0.6},
        "strategy_beta": {"sharpe_ratio": 2.1, "max_drawdown": 0.15, "win_rate": 0.55},
    }

    # 候选策略
    strategy_candidates = {
        "strategy_alpha": strategy_alpha,
        "strategy_beta": strategy_beta,
    }

    # 初始化并运行
    selector = StrategySelector(
        evaluator=MockEvaluator(),
        market_judge=MockMarketJudge(),
        evolutionary_framework=MockAIEvolutionaryFramework(),
    )

    final_report = selector.run_automated_evaluation_and_selection(
        training_results=training_results,
        market_data=market_data,
        strategy_candidates=strategy_candidates,
    )

    print(json.dumps(final_report, indent=4))

    # 保存历史
    selector.save_history("selection_history.json")
