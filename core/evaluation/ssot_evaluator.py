import pandas as pd
from typing import Dict, Any, List

from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.performance_analyzer import PerformanceAnalyzer

class SSOTEvaluator:
    """
    Single Source of Truth (SSOT) Evaluator.

    This class integrates data from FeedbackAnalyzer (decision cycles) and
    PerformanceAnalyzer (performance metrics) to provide a holistic view of
    strategy performance, enabling causal analysis between decisions and outcomes.
    """

    def __init__(self, feedback_analyzer: FeedbackAnalyzer, performance_analyzer: PerformanceAnalyzer):
        """
        Initializes the SSOTEvaluator.

        Args:
            feedback_analyzer (FeedbackAnalyzer): An instance of FeedbackAnalyzer containing parsed audit logs.
            performance_analyzer (PerformanceAnalyzer): An instance of PerformanceAnalyzer containing performance metrics.
        """
        self.feedback_analyzer = feedback_analyzer
        self.performance_analyzer = performance_analyzer
        self.correlation_results = {}

    def correlate_decision_to_performance(self, trace_id: str) -> Dict[str, Any]:
        """
        Correlates a specific decision cycle (identified by trace_id) with
        the overall performance during the period following that decision.

        Args:
            trace_id (str): The unique identifier for a decision cycle.

        Returns:
            Dict[str, Any]: A dictionary containing the decision data and the correlated performance metrics.
        """
        # This is a placeholder for more sophisticated analysis.
        # For now, we'll just associate the full analysis with this trace_id.
        
        decision_cycle = {
            "rebalance": self.feedback_analyzer.get_rebalance_cycles(trace_id=trace_id),
            "gating": self.feedback_analyzer.get_gating_decisions(trace_id=trace_id),
            "fusion": self.feedback_analyzer.get_decision_fusion_cycles(trace_id=trace_id),
        }
        
        performance_metrics = self.performance_analyzer.run_analysis()

        correlation = {
            "decision_cycle": decision_cycle,
            "performance_metrics": performance_metrics,
        }
        
        self.correlation_results[trace_id] = correlation
        return correlation

    def generate_full_report(self) -> Dict[str, Any]:
        """
        Generates a full report by correlating all available decision cycles
        with performance metrics.

        Returns:
            Dict[str, Any]: A comprehensive report.
        """
        # In a real scenario, we would iterate through all unique trace_ids
        # from the feedback_analyzer and run the correlation.
        
        all_trace_ids = self.feedback_analyzer.get_all_trace_ids()
        
        for trace_id in all_trace_ids:
            self.correlate_decision_to_performance(trace_id)
            
        return self.correlation_results