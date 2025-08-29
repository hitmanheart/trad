from typing import Any, Dict

import pandas as pd

from core.governance.canary_policy import BaseCanaryPolicy  # Updated import


class CanaryManager:
    """
    灰度决策引擎，负责评估挑战者策略（Canary）相对于冠军策略（Champion）的表现，
    并决定是否要推广、回滚或维持现状。
    """

    def __init__(
        self, champion_strategy_id: str, challenger_strategy_id: str, policy: BaseCanaryPolicy, config: Dict[str, Any]
    ):
        """
        初始化灰度管理器。

        Args:
            champion_strategy_id (str): 冠军策略的ID。
            challenger_strategy_id (str): 挑战者策略的ID。
            policy (BaseCanaryPolicy): 用于评估和决策的策略对象。
            config (dict): 灰度评估的相关配置。
        """
        self.champion_strategy_id = champion_strategy_id
        self.challenger_strategy_id = challenger_strategy_id
        self.policy = policy
        self.config = config
        self.history = []

    def run_evaluation(self, champion_performance: pd.DataFrame, challenger_performance: pd.DataFrame) -> str:
        """
        运行完整的评估和决策流程。

        Args:
            champion_performance (pd.DataFrame): 冠军策略的历史表现数据。
            challenger_performance (pd.DataFrame): 挑战者策略的历史表现数据。

        Returns:
            str: 决策结果（'PROMOTE', 'ROLLBACK', 'MAINTAIN'）。
        """
        evaluation_result = self.policy.evaluate(champion_performance, challenger_performance)
        decision = self.policy.decide(evaluation_result)
        self.record_decision(decision, evaluation_result)
        return decision

    def record_decision(self, decision: str, evaluation_result: dict):
        """
        记录灰度决策历史。

        Args:
            decision (str): 决策结果（e.g., 'PROMOTE', 'ROLLBACK', 'MAINTAIN'）。
            evaluation_result (dict): 评估结果。
        """
        self.history.append(
            {
                "timestamp": pd.Timestamp.now(),
                "decision": decision,
                "evaluation": evaluation_result,
                "champion": self.champion_strategy_id,
                "challenger": self.challenger_strategy_id,
                "policy": self.policy.__class__.__name__,
            }
        )
