from __future__ import annotations

from datetime import datetime
from typing import Protocol

from zcore.evaluation.enhanced_reward_mechanism import EnhancedRewardMechanism
from zcore.evaluation.feedback_analyzer import FeedbackAnalyzer


class _PerformanceAnalyzerLike(Protocol):
    """Minimal interface required by SSOTEvaluator.

    The analyzer implementation must be injected by callers (DI). This module
    must stay within zcore and must not string-import zservices modules.
    """

    def run_analysis(self) -> dict[str, object]: ...


class SSOTEvaluator:
    """Single Source of Truth (SSOT) Evaluator.

    This class integrates data from FeedbackAnalyzer (decision cycles) and an
    injected PerformanceAnalyzer (performance metrics) to enable causal analysis
    between decisions and outcomes.
    """

    def __init__(
        self,
        reward_mechanism: EnhancedRewardMechanism,
        feedback_analyzer: FeedbackAnalyzer | None = None,
        performance_analyzer: object | None = None,
    ) -> None:
        self.reward_mechanism = reward_mechanism
        self.feedback_analyzer = feedback_analyzer
        self.performance_analyzer = performance_analyzer
        self.correlation_results: dict[str, object] = {}

    def _get_performance_metrics(self) -> dict[str, object]:
        """Fetch performance metrics from the injected analyzer.

        Compatibility:
        - Preferred: analyzer.run_analysis() -> dict
        - Legacy: analyzer.get_analysis_results() / analyzer.get_analysis_results()
        """

        analyzer = self.performance_analyzer
        if analyzer is None:
            return {}

        run = getattr(analyzer, "run_analysis", None)
        if callable(run):
            return run()

        get_results = getattr(analyzer, "get_analysis_results", None)
        if callable(get_results):
            return get_results()

        # Historical placeholders used a different name.
        get_analysis = getattr(analyzer, "get_analysis_results", None)
        if callable(get_analysis):
            return get_analysis()

        return {}

    def correlate_decision_to_performance(self, trace_id: str) -> dict[str, object]:
        if not self.feedback_analyzer or not self.performance_analyzer:
            return {"error": "FeedbackAnalyzer or PerformanceAnalyzer not initialized."}

        correlation: dict[str, object] = {
            "trace_id": trace_id,
            "decision_data": {
                "rebalance": self.feedback_analyzer.get_rebalance_cycles(trace_id=trace_id),
                "gating": self.feedback_analyzer.get_gating_decisions(trace_id=trace_id),
                "fusion": self.feedback_analyzer.get_decision_fusion_cycles(trace_id=trace_id),
            },
            "performance_metrics": self._get_performance_metrics(),
        }

        self.correlation_results[trace_id] = correlation
        return correlation

    def generate_full_report(self) -> dict[str, object]:
        if not self.feedback_analyzer:
            return {"error": "FeedbackAnalyzer not initialized."}

        # Canonical analyzer exposes get_all_trace_ids(); keep a fallback for older ones.
        get_all = getattr(self.feedback_analyzer, "get_all_trace_ids", None)
        if callable(get_all):
            all_trace_ids = get_all()
        else:
            logs = self.feedback_analyzer.load_logs()
            all_trace_ids = sorted({log.get("trace_id") for log in logs if log.get("trace_id")})

        for trace_id in all_trace_ids:
            self.correlate_decision_to_performance(trace_id)

        return self.correlation_results

    def get_latest_performance_summary(self) -> dict[str, object]:
        if not self.performance_analyzer:
            return {"error": "PerformanceAnalyzer not initialized."}

        analysis_results = self._get_performance_metrics()
        summary = {
            "timestamp": datetime.now().isoformat(),
            "total_return": analysis_results.get("total_return", 0.0),
            "sharpe_ratio": analysis_results.get("sharpe_ratio", 0.0),
            "max_drawdown": analysis_results.get("max_drawdown", 0.0),
            "volatility": analysis_results.get("volatility", 0.0),
            "win_rate": analysis_results.get("win_rate", 0.0),
        }

        return summary
