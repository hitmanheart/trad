"""
文件路径：strategies/capital/canary_manager.py
文件名：canary_manager.py
主要功能/职责：策略灰度/升降级（canary）决策引擎。

约束（强制）：
- 禁止在生产链路中使用 mock/模拟数据兜底；
- 依赖缺失时应显式失败或返回 UNKNOWN/no_data，避免"看起来像真的"结果污染决策与回放。
"""

from datetime import datetime
from typing import Protocol, TypedDict

import pandas as pd

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

JsonDict = dict[str, object]


class CanaryHistoryRecord(TypedDict):
    timestamp: datetime
    decision: JsonDict
    evaluation: JsonDict
    champion: str
    challenger: str
    policy: str


class _CanaryPolicyLike(Protocol):
    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> JsonDict: ...


class CanaryManager(UnifiedBaseManager):
    """The CanaryManager is a grayscale decision engine responsible for evaluating the
    performance of a challenger strategy (Canary) against a champion strategy.
    It decides whether to promote, roll back, or maintain the current strategy
    based on a defined policy.
    """

    def _get_default_config(self) -> JsonDict:
        """获取默认配置"""
        return {
            "evaluation_interval": "1d",
            "min_evaluation_period": 7,
            "max_history_records": 1000,
            "enable_market_context": True,
        }

    def _initialize(
        self,
        **kwargs: object,
    ) -> None:
        """初始化CanaryManager

        Args:
            champion_strategy_id: 冠军策略ID
            challenger_strategy_id: 挑战者策略ID
            policy: 评估策略对象
            **kwargs: 其他初始化参数

        """
        champion_strategy_id = kwargs.get("champion_strategy_id")
        challenger_strategy_id = kwargs.get("challenger_strategy_id")
        policy = kwargs.get("policy")
        if not isinstance(champion_strategy_id, str):
            raise ValueError("champion_strategy_id is required")
        if not isinstance(challenger_strategy_id, str):
            raise ValueError("challenger_strategy_id is required")
        if not hasattr(policy, "evaluate") or not callable(policy.evaluate):
            raise ValueError("policy must provide evaluate")
        self.champion_strategy_id = champion_strategy_id
        self.challenger_strategy_id = challenger_strategy_id
        self.policy: _CanaryPolicyLike = policy
        self.history: list[CanaryHistoryRecord] = []

        self.logger.info(
            "CanaryManager initialized for champion '%s' and challenger '%s'.",
            champion_strategy_id,
            challenger_strategy_id,
        )

    def get_current_market_context(self) -> str:
        """Retrieves the current market environment.
        In a real implementation, this would call a service like MarketEnvJudge.
        """
        # 当前未接入真实的 MarketEnvJudgeService（禁止用 mock 兜底）。
        # 返回 UNKNOWN 允许 policy 自行决定是否使用 market_context（不污染决策）。
        return "UNKNOWN"

    def run_evaluation(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> JsonDict:
        """Runs the complete evaluation and decision-making process.

        Args:
            champion_performance (pd.DataFrame): Historical performance data
                for the champion strategy.
            challenger_performance (pd.DataFrame): Historical performance data
                for the challenger strategy.

        Returns:
            dict[str, object]: A dictionary containing the decision and its rationale.

        """
        if not isinstance(champion_performance, pd.DataFrame) or not isinstance(
            challenger_performance,
            pd.DataFrame,
        ):
            raise ValueError("Performance data must be pandas DataFrames.")

        market_context = self.get_current_market_context()

        self.logger.info("Running canary evaluation...")
        evaluation_result = self.policy.evaluate(
            champion_performance,
            challenger_performance,
        )
        evaluation_result["market_context"] = market_context

        decision_details: JsonDict = {
            "decision": evaluation_result.get("decision", "MAINTAIN"),
            "reason": evaluation_result.get("reason", "No clear outcome from policy."),
            "details": evaluation_result,
        }

        self.record_decision(decision_details, evaluation_result)
        self.logger.info("Evaluation complete. Decision: %s.", decision_details["decision"])
        return decision_details

    def record_decision(self, decision: JsonDict, evaluation_result: JsonDict) -> None:
        """Records the history of a canary decision.

        Args:
            decision (dict[str, object]): The decision made (e.g., 'PROMOTE', 'ROLLBACK', 'MAINTAIN').
            evaluation_result (dict[str, object]): The results from the evaluation.

        """
        record: CanaryHistoryRecord = {
            "timestamp": datetime.now(),
            "decision": decision,
            "evaluation": evaluation_result,
            "champion": self.champion_strategy_id,
            "challenger": self.challenger_strategy_id,
            "policy": self.policy.__class__.__name__,
        }
        self.history.append(record)
        self.logger.info("Decision recorded: %s", decision["decision"])
