import logging
from datetime import datetime
from typing import Any

import pandas as pd

from core.base.unified_base_manager import UnifiedBaseManager


# Mock objects for standalone execution and testing
class MockBaseCanaryPolicy:
    """Mocks the BaseCanaryPolicy for testing purposes."""

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
        market_context: str | None = None,
    ) -> dict[str, Any]:
        # Simplified evaluation logic for mock
        if challenger_performance["returns"].mean() > champion_performance["returns"].mean():
            return {"decision": "PROMOTE", "reason": "Challenger outperforms champion."}
        else:
            return {"decision": "MAINTAIN", "reason": "Champion performance is stable."}


class MockMarketEnvJudge:
    """Mocks the MarketEnvJudge for testing purposes."""

    @staticmethod
    def get_current_environment() -> str:
        return "BULL"


# Conditional import for actual implementation
try:
    from core.governance.canary_policy import BaseCanaryPolicy
    from core.market_state.market_env_judge import MarketEnvJudge
except ImportError:
    logging.warning("Could not import actual policy or market judge. Using mock objects.")
    BaseCanaryPolicy = MockBaseCanaryPolicy
    MarketEnvJudge = MockMarketEnvJudge


class CanaryManager(UnifiedBaseManager):
    """
    The CanaryManager is a grayscale decision engine responsible for evaluating the
    performance of a challenger strategy (Canary) against a champion strategy.
    It decides whether to promote, roll back, or maintain the current strategy
    based on a defined policy.
    """

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "evaluation_interval": "1d",
            "min_evaluation_period": 7,
            "max_history_records": 1000,
            "enable_market_context": True,
        }

    def _initialize(
        self,
        champion_strategy_id: str,
        challenger_strategy_id: str,
        policy: BaseCanaryPolicy,
        **kwargs,
    ) -> None:
        """
        初始化CanaryManager

        Args:
            champion_strategy_id: 冠军策略ID
            challenger_strategy_id: 挑战者策略ID
            policy: 评估策略对象
            **kwargs: 其他初始化参数
        """
        self.champion_strategy_id = champion_strategy_id
        self.challenger_strategy_id = challenger_strategy_id
        self.policy = policy
        self.history: list[dict[str, Any]] = []

        self.logger.info(
            f"CanaryManager initialized for champion '{champion_strategy_id}' "
            f"and challenger '{challenger_strategy_id}'."
        )

    def get_current_market_context(self) -> str:
        """
        Retrieves the current market environment.
        In a real implementation, this would call a service like MarketEnvJudge.
        """
        try:
            context = MarketEnvJudge.get_current_environment()
            self.logger.info(f"Current market context: {context}")
            return context
        except Exception as e:
            self.logger.error(f"Failed to get market context: {e}")
            return "UNKNOWN"

    def run_evaluation(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
    ) -> dict[str, Any]:
        """
        Runs the complete evaluation and decision-making process.

        Args:
            champion_performance (pd.DataFrame): Historical performance data
                for the champion strategy.
            challenger_performance (pd.DataFrame): Historical performance data
                for the challenger strategy.

        Returns:
            Dict[str, Any]: A dictionary containing the decision and its rationale.
        """
        if not isinstance(champion_performance, pd.DataFrame) or not isinstance(
            challenger_performance, pd.DataFrame
        ):
            raise ValueError("Performance data must be pandas DataFrames.")

        market_context = self.get_current_market_context()

        self.logger.info("Running canary evaluation...")
        evaluation_result = self.policy.evaluate(
            champion_performance, challenger_performance, market_context=market_context
        )

        decision_details = {
            "decision": evaluation_result.get("decision", "MAINTAIN"),
            "reason": evaluation_result.get("reason", "No clear outcome from policy."),
            "details": evaluation_result,
        }

        self.record_decision(decision_details, evaluation_result)
        self.logger.info(f"Evaluation complete. Decision: {decision_details['decision']}.")
        return decision_details

    def record_decision(self, decision: dict[str, Any], evaluation_result: dict[str, Any]):
        """
        Records the history of a canary decision.

        Args:
            decision (Dict[str, Any]): The decision made (e.g., 'PROMOTE', 'ROLLBACK', 'MAINTAIN').
            evaluation_result (Dict[str, Any]): The results from the evaluation.
        """
        record = {
            "timestamp": datetime.now(),
            "decision": decision,
            "evaluation": evaluation_result,
            "champion": self.champion_strategy_id,
            "challenger": self.challenger_strategy_id,
            "policy": self.policy.__class__.__name__,
        }
        self.history.append(record)
        self.logger.info(f"Decision recorded: {decision['decision']}")


if __name__ == "__main__":
    # Example usage and unit test for CanaryManager

    # 1. Mock Data
    champion_data = {
        "timestamp": pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"]),
        "returns": [0.01, -0.005, 0.012],
        "sharpe_ratio": [1.5, 1.4, 1.6],
    }
    champion_perf = pd.DataFrame(champion_data)

    challenger_data = {
        "timestamp": pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"]),
        "returns": [0.015, 0.002, 0.011],
        "sharpe_ratio": [1.8, 1.9, 1.7],
    }
    challenger_perf = pd.DataFrame(challenger_data)

    # 2. Initialize components
    canary_policy = MockBaseCanaryPolicy()
    canary_manager = CanaryManager(
        champion_strategy_id="ChampionV1",
        challenger_strategy_id="ChallengerV2",
        policy=canary_policy,
        config={"thresholds": {"min_sharpe_diff": 0.1}},
    )

    # 3. Run evaluation
    print("--- Running First Evaluation (Challenger Expected to Win) ---")
    decision_result = canary_manager.run_evaluation(champion_perf, challenger_perf)
    print(f"Decision: {decision_result['decision']}")
    print(f"Reason: {decision_result['reason']}")
    assert decision_result["decision"] == "PROMOTE"
    assert len(canary_manager.history) == 1
    print("First evaluation successful.\n")

    # 4. Test another scenario (Challenger underperforms)
    challenger_perf_inferior = challenger_perf.copy()
    challenger_perf_inferior["returns"] = [-0.01, -0.008, -0.005]

    print("--- Running Second Evaluation (Challenger Expected to Lose) ---")
    decision_result_2 = canary_manager.run_evaluation(champion_perf, challenger_perf_inferior)
    print(f"Decision: {decision_result_2['decision']}")
    print(f"Reason: {decision_result_2['reason']}")
    assert decision_result_2["decision"] == "MAINTAIN"
    assert len(canary_manager.history) == 2
    print("Second evaluation successful.\n")

    # 5. Verify history
    print("--- Verifying Decision History ---")
    print(f"Total decisions recorded: {len(canary_manager.history)}")
    print("Last decision details:")
    print(canary_manager.history[-1])
    assert canary_manager.history[0]["decision"]["decision"] == "PROMOTE"
    assert canary_manager.history[1]["decision"]["decision"] == "MAINTAIN"
    print("History verification successful.")

    print("\nAll tests passed!")
