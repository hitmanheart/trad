"""
文件路径：tests/unit/strategies/test_stock_selector_moe_selection_scoring.py
文件名：test_stock_selector_moe_selection_scoring.py
主要功能/职责：验证 StockSelector 的 MoE 选股排序分数策略（SSOT：StockSelector；不在 MoECoordinator 里做 TopK）。
"""

from __future__ import annotations

from datetime import datetime

import strategies.stock_selector_moe as stock_selector_moe_module
from strategies.moe.expert_models_factory import ExpertModelFactory
from strategies.stock_selector_moe import StockSelector
from strategies.moe.gating_network import GatingDecision
from strategies.moe.interfaces import ActionType, ExpertPrediction, ExpertType
from strategies.moe.moe_coordinator import MoEDecision, MoEMode


def _make_decision(
    *,
    expected_return: float,
    final_confidence: float,
    preds: dict[str, ExpertPrediction],
) -> MoEDecision:
    gd = GatingDecision(
        expert_weights={k: 1.0 / max(1, len(preds)) for k in preds},
        selected_experts=list(preds.keys()),
        confidence_score=0.8,
        trace_id="t",
        timestamp=datetime.now(),
        market_regime="test",
        feature_importance={},
    )
    return MoEDecision(
        final_action=1,
        final_confidence=float(final_confidence),
        expected_return=float(expected_return),
        risk_score=0.3,
        gating_decision=gd,
        expert_predictions=dict(preds),
        final_weights={k: 1.0 / max(1, len(preds)) for k in preds},
        decision_process="test-only",
        mode_used=MoEMode.FULL_MOE,
        trace_id="t",
        timestamp=datetime.now(),
        diversity_score=0.0,
        consensus_score=1.0,
    )


def test_weighted_average_score_matches_expected_return_times_confidence() -> None:
    selector = StockSelector({"use_moe": False})
    d = _make_decision(
        expected_return=0.05,
        final_confidence=0.6,
        preds={
            "stable": ExpertPrediction(
                action=ActionType.BUY,
                confidence=0.8,
                expected_return=0.03,
                risk_score=0.2,
                expert_type=ExpertType.STABLE,
            )
        },
    )
    got = selector._score_moe_decision_for_selection(d, "weighted_average")
    assert abs(got - (0.05 * 0.6)) < 1e-12


def test_max_confidence_uses_best_expert_expected_return_times_confidence() -> None:
    selector = StockSelector({"use_moe": False})
    d = _make_decision(
        expected_return=0.01,  # base_score deliberately small
        final_confidence=0.5,
        preds={
            "stable": ExpertPrediction(
                action=ActionType.BUY,
                confidence=0.3,
                expected_return=0.10,
                risk_score=0.2,
                expert_type=ExpertType.STABLE,
            ),
            "trend": ExpertPrediction(
                action=ActionType.BUY,
                confidence=0.9,
                expected_return=0.02,
                risk_score=0.2,
                expert_type=ExpertType.TREND,
            ),
        },
    )
    # max(expected_return*confidence) = max(0.10*0.3=0.03, 0.02*0.9=0.018) => 0.03
    got = selector._score_moe_decision_for_selection(d, "max_confidence")
    assert abs(got - 0.03) < 1e-12


def test_majority_vote_scores_by_majority_bucket_mean_times_majority_fraction() -> None:
    selector = StockSelector({"use_moe": False})
    d = _make_decision(
        expected_return=0.01,
        final_confidence=0.5,
        preds={
            "stable": ExpertPrediction(
                action=ActionType.BUY,
                confidence=0.7,
                expected_return=0.04,
                risk_score=0.2,
                expert_type=ExpertType.STABLE,
            ),
            "trend": ExpertPrediction(
                action=ActionType.BUY,
                confidence=0.5,
                expected_return=0.06,
                risk_score=0.2,
                expert_type=ExpertType.TREND,
            ),
            "opportunistic": ExpertPrediction(
                action=ActionType.SELL,
                confidence=0.9,
                expected_return=-0.02,
                risk_score=0.2,
                expert_type=ExpertType.OPPORTUNISTIC,
            ),
        },
    )
    # Majority bucket = BUY (2/3). avg(buy expected_return*confidence) = (0.04*0.7 + 0.06*0.5)/2 = 0.029
    # score = avg * (2/3)
    expected = 0.029 * (2.0 / 3.0)
    got = selector._score_moe_decision_for_selection(d, "majority_vote")
    assert abs(got - expected) < 1e-12


def test_create_all_experts_honors_explicit_expert_types() -> None:
    experts = ExpertModelFactory.create_all_experts(
        {"expert_types": ["stable", "trend", "opportunistic"]}
    )

    assert set(experts.keys()) == {"stable", "trend", "opportunistic"}


def test_stock_selector_initializes_moe_with_only_formal_three_experts(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _DummyCoordinator:
        def __init__(self, config):
            captured["config"] = dict(config)

    monkeypatch.setattr(stock_selector_moe_module, "MOE_AVAILABLE", True)
    monkeypatch.setattr(stock_selector_moe_module, "MoECoordinator", _DummyCoordinator)

    selector = StockSelector({"use_moe": True, "moe_config": {}})

    assert selector.use_moe is True
    assert isinstance(selector.moe_coordinator, _DummyCoordinator)
    assert captured["config"]["experts"] == {
        "expert_types": ["stable", "trend", "opportunistic"]
    }
