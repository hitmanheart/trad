from typing import Any, Dict, Optional

import pandas as pd

from core.governance.canary_policy import BaseCanaryPolicy, ContextualCanaryPolicy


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

    def run_evaluation(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
        market_context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        运行完整的评估和决策流程。

        Args:
            champion_performance (pd.DataFrame): 冠军策略的历史表现数据。
            challenger_performance (pd.DataFrame): 挑战者策略的历史表现数据。
            market_context (str, optional): 当前的市场环境。默认为 None。

        Returns:
            Dict[str, Any]: 包含决策结果和原因的字典。
        """
        evaluation_result = self.policy.evaluate(champion_performance, challenger_performance)

        # 如果是上下文感知策略，则传递上下文
        if isinstance(self.policy, ContextualCanaryPolicy):
            decision = self.policy.decide(evaluation_result, current_context=market_context)
        else:
            decision = self.policy.decide(evaluation_result)

        # 统一决策格式
        if isinstance(decision, str):
            decision_details = {"action": decision, "reason": "Decision made by policy."}
        else:
            decision_details = decision  # 假设策略返回一个字典

        self.record_decision(decision_details, evaluation_result)
        return decision_details

    def get_current_market_context(self) -> str:
        """
        获取当前的市场环境。

        在真实实现中，这里会调用 MarketEnvJudge 或其他服务来判断。
        为了简化，我们暂时返回一个固定的值或随机值。
        """
        # TODO: 集成 MarketEnvJudge
        from strategies.market_env_judge import MarketEnvJudge

        return MarketEnvJudge.get_current_environment()

    def record_decision(self, decision: Dict[str, Any], evaluation_result: dict):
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
