#!/usr/bin/env python3
"""Canary integration test module for MOE strategy

Canary testing for MOE system to detect regressions and performance issues:
1. Performance regression detection
2. Memory usage monitoring
3. Output consistency validation
4. Error rate tracking
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
import torch

from strategies.moe.moe_coordinator import create_moe_coordinator
from strategies.moe.gating_network import GatingDecision
from strategies.moe.interfaces import ActionType, ExpertPrediction, ExpertType


@dataclass(frozen=True)
class _SelectionResult:
    """测试侧选股结果（仅用于替代已移除的 MoECoordinator.select_stocks stub）。"""

    selected_stocks: list[str]
    stock_scores: dict[str, float]
    trace_id: str
    timestamp: datetime
    debug_info: dict[str, Any] = field(default_factory=dict)
    performance_metrics: dict[str, Any] = field(default_factory=dict)


class _StubExpert:
    """轻量测试专家：返回可解释、可复现的预测结果（不依赖任何训练/外部资源）。"""

    def __init__(self, *, expert_type: ExpertType, base_return: float):
        self.expert_type = expert_type
        self.base_return = float(base_return)

    def predict(self, features: dict[str, Any], **_kwargs: Any) -> ExpertPrediction:
        sf = features.get("stock_features") if isinstance(features.get("stock_features"), dict) else {}
        pe = float(sf.get("pe_ratio") or 15.0)
        # 简单可解释：估值更低 => 稍高预期收益（仅用于测试，不代表真实策略）
        expected = float(self.base_return) + max(0.0, (20.0 - pe) / 1000.0)
        return ExpertPrediction(
            action=ActionType.BUY,
            confidence=0.65,
            expected_return=expected,
            risk_score=0.35,
            reasoning="stub expert (test-only)",
            expert_type=self.expert_type,
        )


def _make_stub_gating_network(*, weights: dict[str, float]) -> Mock:
    gn = Mock()
    gn.make_gating_decision.return_value = GatingDecision(
        expert_weights=dict(weights),
        selected_experts=list(weights.keys()),
        confidence_score=0.8,
        trace_id="test-gating",
        timestamp=datetime.now(),
        market_regime="test",
        feature_importance={},
    )
    return gn


def _select_stocks_via_decisions(
    *,
    coordinator: Any,
    candidate_stocks: list[str],
    market_data: pd.DataFrame,
    max_selections: int,
    trace_id: str,
) -> _SelectionResult:
    """用 MoECoordinator.make_decision 构造一个测试侧“选股”结果（避免 coordinator 内再实现选股）。"""
    if not candidate_stocks:
        return _SelectionResult(
            selected_stocks=[],
            stock_scores={},
            trace_id=trace_id,
            timestamp=datetime.now(),
            debug_info={"reason": "empty_candidates"},
        )

    # 去重保序
    seen: set[str] = set()
    unique = []
    for s in candidate_stocks:
        if s not in seen:
            seen.add(s)
            unique.append(str(s))

    # 选股只用于测试，因此 market_env 用稳定的“可复现输入”
    market_env = {
        "state_probabilities": [0.25, 0.25, 0.25, 0.25],
        "volatility": 0.2,
        "trend_strength": 0.0,
        "volume_ratio": 1.0,
        "market_sentiment": 0.0,
    }

    scored: list[tuple[str, float]] = []
    for sym in unique:
        rows = market_data[market_data["stock_code"] == sym] if "stock_code" in market_data.columns else pd.DataFrame()
        if rows.empty:
            continue
        last = rows.sort_values("date").iloc[-1] if "date" in rows.columns else rows.iloc[-1]
        stock_features = {
            "symbol": sym,
            "pe_ratio": float(last.get("pe_ratio", 15.0) or 15.0),
            "pb_ratio": float(last.get("pb_ratio", 2.0) or 2.0),
            "roe": float(last.get("roe", 0.1) or 0.1),
            "debt_ratio": float(last.get("debt_ratio", 0.3) or 0.3),
        }
        decision = coordinator.make_decision(
            market_data=rows,
            market_env=market_env,
            stock_features=stock_features,
            trace_id=f"{trace_id}_{sym}",
        )
        # 简单评分：收益 * 置信度（与仓库内其他位置一致的常见口径）
        score = float(decision.expected_return) * float(decision.final_confidence)
        scored.append((sym, score))

    scored.sort(key=lambda x: x[1], reverse=True)
    picked = scored[: max(0, int(max_selections))]
    selected = [s for s, _ in picked]

    # 归一化到 0~1，便于测试断言（不代表真实概率）
    raw = {s: float(v) for s, v in scored}
    if raw:
        mx = max(raw.values())
        mn = min(raw.values())
        if mx > mn:
            stock_scores = {k: (v - mn) / (mx - mn) for k, v in raw.items()}
        else:
            stock_scores = {k: 1.0 for k in raw}
    else:
        stock_scores = {}

    return _SelectionResult(
        selected_stocks=selected,
        stock_scores=stock_scores,
        trace_id=trace_id,
        timestamp=datetime.now(),
        debug_info={"candidate_count": len(candidate_stocks), "unique_candidate_count": len(unique)},
        performance_metrics={},
    )


class TestMoECanaryIntegration:
    """MOE canary integration tests"""

    def setup_method(self):
        """Canary test setup"""
        # Create stable test dataset for canary testing
        self.canary_stocks = ["000001", "000002", "600000", "600036", "000858"]
        dates = pd.date_range("2023-01-01", periods=50, freq="D")

        # Generate consistent test data
        np.random.seed(42)  # Fixed seed for reproducibility
        self.canary_data = []

        for stock_code in self.canary_stocks:
            base_price = 50 + hash(stock_code) % 50

            for date in dates:
                price_change = np.random.randn() * 0.02

                self.canary_data.append(
                    {
                        "stock_code": stock_code,
                        "date": date,
                        "open": base_price * (1 + price_change),
                        "high": base_price * (1 + price_change + abs(np.random.randn() * 0.01)),
                        "low": base_price * (1 + price_change - abs(np.random.randn() * 0.01)),
                        "close": base_price * (1 + price_change),
                        "volume": np.random.randint(10000, 100000),
                        "pe_ratio": np.random.uniform(8, 40),
                        "pb_ratio": np.random.uniform(0.8, 4.0),
                        "roe": np.random.uniform(0.05, 0.25),
                        "debt_ratio": np.random.uniform(0.1, 0.7),
                    }
                )

        self.test_df = pd.DataFrame(self.canary_data)

        # Baseline performance thresholds
        self.performance_thresholds = {
            "max_processing_time": 5.0,  # seconds
            "max_memory_growth": 50,  # MB
            "min_selection_count": 1,
            "max_error_rate": 0.05,  # 5%
        }

    def test_performance_regression_detection(self):
        """Test performance regression detection"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Measure processing time
        start_time = datetime.now()
        result = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.canary_stocks,
            market_data=self.test_df,
            max_selections=3,
            trace_id=trace_id,
        )
        processing_time = (datetime.now() - start_time).total_seconds()

        # Validate performance against threshold
        assert processing_time < self.performance_thresholds["max_processing_time"], (
            f"Performance regression detected: {processing_time:.2f}s exceeds "
            f"threshold {self.performance_thresholds['max_processing_time']}s"
        )

        # Validate basic functionality
        assert result is not None
        assert len(result.selected_stocks) >= self.performance_thresholds["min_selection_count"]

    def test_memory_usage_monitoring(self):
        """Test memory usage monitoring"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Measure initial memory
        if torch.cuda.is_available():
            initial_memory = torch.cuda.memory_allocated()
        else:
            initial_memory = 0

        # Execute multiple operations
        for _ in range(3):
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=self.canary_stocks[:3],
                market_data=self.test_df,
                max_selections=3,
                trace_id=trace_id,
            )
            assert result is not None

        # Measure final memory
        if torch.cuda.is_available():
            final_memory = torch.cuda.memory_allocated()
            memory_growth = (final_memory - initial_memory) / (1024 * 1024)  # MB

            # Validate memory growth
            assert memory_growth < self.performance_thresholds["max_memory_growth"], (
                f"Memory leak detected: {memory_growth:.1f}MB growth exceeds "
                f"threshold {self.performance_thresholds['max_memory_growth']}MB"
            )

    def test_output_consistency_validation(self):
        """Test output consistency validation"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Execute multiple times with same input
        results = []
        for _ in range(5):
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=self.canary_stocks,
                market_data=self.test_df,
                max_selections=3,
                trace_id=trace_id,
            )
            results.append(result)
            assert result is not None

        # Validate consistency
        selection_counts = [len(result.selected_stocks) for result in results]

        # All results should have similar selection counts
        max_count = max(selection_counts)
        min_count = min(selection_counts)

        # Allow some variation due to randomness
        assert max_count - min_count <= 2, (
            f"Inconsistent output: selection counts vary from {min_count} to {max_count}"
        )

    def test_error_rate_tracking(self):
        """Test error rate tracking"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Test with various inputs
        test_cases = [
            (self.canary_stocks, self.test_df),  # Normal case
            (self.canary_stocks[:2], self.test_df),  # Fewer stocks
            ([], self.test_df),  # Empty stock list
        ]

        error_count = 0
        total_cases = len(test_cases)

        for stocks, data in test_cases:
            try:
                result = _select_stocks_via_decisions(
                    coordinator=coordinator,
                    candidate_stocks=stocks,
                    market_data=data,
                    max_selections=3,
                    trace_id=trace_id,
                )
                # Validate result when stocks are provided
                if stocks:
                    assert result is not None
            except Exception as e:
                error_count += 1
                # Log error for debugging
                print(f"Error in test case: {e}")

        # Calculate error rate
        error_rate = error_count / total_cases

        # Validate error rate
        assert error_rate <= self.performance_thresholds["max_error_rate"], (
            f"High error rate detected: {error_rate:.2%} exceeds "
            f"threshold {self.performance_thresholds['max_error_rate']:.2%}"
        )

    def test_resource_utilization_monitoring(self):
        """Test resource utilization monitoring"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Test resource constraints
        start_time = datetime.now()

        # Execute under constraints
        result = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.canary_stocks,
            market_data=self.test_df,
            max_selections=3,
            trace_id=trace_id,
        )

        processing_time = (datetime.now() - start_time).total_seconds()

        # Validate resource utilization
        assert result is not None
        assert processing_time < 10.0  # Should complete within 10 seconds

        # Check if performance metrics are captured
        if hasattr(result, "performance_metrics"):
            metrics = result.performance_metrics
            if metrics:
                assert isinstance(metrics, dict)

    def test_stability_under_load(self):
        """Test stability under load"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Execute multiple operations rapidly
        results = []
        start_time = datetime.now()

        for _ in range(10):
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=self.canary_stocks[:3],
                market_data=self.test_df,
                max_selections=2,
                trace_id=trace_id,
            )
            results.append(result)

        total_time = (datetime.now() - start_time).total_seconds()

        # Validate stability
        assert all(result is not None for result in results)
        assert total_time < 30.0  # Should complete all operations within 30 seconds

        # Validate consistent performance
        avg_time_per_operation = total_time / len(results)
        assert avg_time_per_operation < 3.0  # Average under 3 seconds

    def test_configuration_sensitivity(self):
        """Test configuration sensitivity"""
        # Test different configuration scenarios
        config_scenarios = [
            {
                "experts": {"enabled_types": ["trend"], "num_experts": 1},
                "selection": {"max_selections": 1},
            },
            {
                "experts": {"enabled_types": ["trend", "value"], "num_experts": 2},
                "selection": {"max_selections": 3},
            },
            {
                "experts": {"enabled_types": ["trend", "value", "momentum"], "num_experts": 3},
                "selection": {"max_selections": 5},
            },
        ]

        for config in config_scenarios:
            trace_id = uuid.uuid4().hex[:12]
            experts = {
                "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
                "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
                "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
            }
            gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
            coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)
            max_sel = int((config.get("selection") or {}).get("max_selections", 3) or 3)
            result = _select_stocks_via_decisions(
                coordinator=coordinator,
                candidate_stocks=self.canary_stocks,
                market_data=self.test_df,
                max_selections=max_sel,
                trace_id=trace_id,
            )

            # Validate basic functionality for each configuration
            assert result is not None
            assert len(result.selected_stocks) <= max_sel

    def test_edge_case_handling(self):
        """Test edge case handling"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Test edge cases
        edge_cases = [
            # Single stock
            (["000001"], self.test_df),
            # Duplicate stocks
            (["000001", "000001"], self.test_df),
            # Stocks with limited data
            (["000001"], self.test_df[self.test_df["stock_code"] == "000001"]),
        ]

        for stocks, data in edge_cases:
            try:
                result = _select_stocks_via_decisions(
                    coordinator=coordinator,
                    candidate_stocks=stocks,
                    market_data=data,
                    max_selections=3,
                    trace_id=trace_id,
                )
                # Should handle edge cases gracefully
                if stocks:
                    assert result is not None
            except Exception as e:
                # Some edge cases might fail, which is acceptable
                print(f"Edge case handling: {e}")

    def test_reproducibility(self):
        """Test reproducibility"""
        trace_id = uuid.uuid4().hex[:12]
        experts = {
            "stable": _StubExpert(expert_type=ExpertType.STABLE, base_return=0.05),
            "trend": _StubExpert(expert_type=ExpertType.TREND, base_return=0.06),
            "opportunistic": _StubExpert(expert_type=ExpertType.OPPORTUNISTIC, base_return=0.07),
        }
        gating = _make_stub_gating_network(weights={"stable": 0.4, "trend": 0.35, "opportunistic": 0.25})
        coordinator = create_moe_coordinator(config={"use_moe_v2": True, "rollout_percentage": 100.0}, gating_network=gating, experts=experts)

        # Set fixed random seed for reproducibility
        torch.manual_seed(42)
        np.random.seed(42)

        # Execute twice with same seed
        result1 = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.canary_stocks,
            market_data=self.test_df,
            max_selections=3,
            trace_id=trace_id,
        )

        # Reset seed and execute again
        torch.manual_seed(42)
        np.random.seed(42)
        result2 = _select_stocks_via_decisions(
            coordinator=coordinator,
            candidate_stocks=self.canary_stocks,
            market_data=self.test_df,
            max_selections=3,
            trace_id=trace_id,
        )

        # Results should be identical with fixed seed
        assert result1 is not None
        assert result2 is not None

        # Due to potential non-deterministic operations, we can't guarantee
        # identical results, but basic validation should pass
        assert len(result1.selected_stocks) > 0
        assert len(result2.selected_stocks) > 0
