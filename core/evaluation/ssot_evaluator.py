from typing import Any

from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.performance_analyzer import PerformanceAnalyzer
from strategies.evolutionary_optimizer import RewardMechanism


class SSOTEvaluator:
    """
    Single Source of Truth (SSOT) Evaluator.

    This class integrates data from FeedbackAnalyzer (decision cycles) and
    PerformanceAnalyzer (performance metrics) to provide a holistic view of
    strategy performance, enabling causal analysis between decisions and outcomes.
    """

    def __init__(
        self,
        reward_mechanism: RewardMechanism,
        feedback_analyzer: FeedbackAnalyzer | None = None,
        performance_analyzer: PerformanceAnalyzer | None = None,
    ):
        """
        Initializes the SSOTEvaluator.

        Args:
            reward_mechanism (RewardMechanism): The reward mechanism to use for evaluation.
            feedback_analyzer (Optional[FeedbackAnalyzer]): An instance of
                FeedbackAnalyzer.
            performance_analyzer (Optional[PerformanceAnalyzer]): An instance of
                PerformanceAnalyzer.
        """
        self.reward_mechanism = reward_mechanism
        self.feedback_analyzer = feedback_analyzer
        self.performance_analyzer = performance_analyzer
        self.correlation_results: dict[str, Any] = {}

    def correlate_decision_to_performance(self, trace_id: str) -> dict[str, Any]:
        """
        Correlates a specific decision cycle (identified by trace_id) with
        the overall performance during the period following that decision.

        Args:
            trace_id (str): The unique identifier for a decision cycle.

        Returns:
            Dict[str, Any]: A dictionary containing the decision data and the
            correlated performance metrics.
        """
        if not self.feedback_analyzer or not self.performance_analyzer:
            return {"error": "FeedbackAnalyzer or PerformanceAnalyzer not initialized."}

        # This is a placeholder for more sophisticated analysis.
        # For now, we'll just associate the full analysis with this trace_id.
        correlation = {
            "trace_id": trace_id,
            "decision_data": {
                "rebalance": self.feedback_analyzer.get_rebalance_cycles(trace_id=trace_id),
                "gating": self.feedback_analyzer.get_gating_decisions(trace_id=trace_id),
                "fusion": self.feedback_analyzer.get_decision_fusion_cycles(trace_id=trace_id),
            },
            "performance_metrics": self.performance_analyzer.get_analysis_results(),
        }

        self.correlation_results[trace_id] = correlation
        return correlation

    def generate_full_report(self) -> dict[str, Any]:
        """
        Generates a full report by correlating all available decision cycles
        with performance metrics.

        Returns:
            Dict[str, Any]: A comprehensive report.
        """
        if not self.feedback_analyzer:
            return {"error": "FeedbackAnalyzer not initialized."}

        all_trace_ids = self.feedback_analyzer.get_all_trace_ids()
        for trace_id in all_trace_ids:
            # In a real scenario, we would iterate through all unique trace_ids
            # from the feedback_analyzer and run the correlation.
            self.correlate_decision_to_performance(trace_id)

        return self.correlation_results
