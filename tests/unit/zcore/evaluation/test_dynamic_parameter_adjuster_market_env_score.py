from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from share.types.market_environment_types import (
    MarketEnvironment,
    MarketEnvironmentScore,
    TrendDirection,
    VolatilityState,
)
from zcore.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster


class _DummyMarketJudge:
    def __init__(self, score: MarketEnvironmentScore) -> None:
        self._score = score

    def judge_market_state(self, index_data: pd.DataFrame, *args, **kwargs) -> MarketEnvironmentScore:  # noqa: ANN001, D401
        _ = index_data, args, kwargs
        return self._score


class _DummyEvaluator:
    def get_latest_performance_summary(self) -> dict[str, object]:
        return {}


def test_dynamic_parameter_adjuster_accepts_market_env_score_and_applies_rule(tmp_path: Path) -> None:
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            {
                "trend_rule": {
                    "market_state": "trend_up",
                    "confidence_threshold": 0.7,
                    "adjustments": {"alpha": 0.1},
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    score = MarketEnvironmentScore(
        environment=MarketEnvironment.TREND_UP,
        confidence=0.8,
        probability_distribution={MarketEnvironment.TREND_UP: 0.8, MarketEnvironment.NEUTRAL: 0.2},
        volatility_state=VolatilityState.MEDIUM,
        trend_direction=TrendDirection.UPWARD,
        trend_strength=0.5,
        timestamp=datetime.utcnow(),
    )
    judge = _DummyMarketJudge(score)

    adj = DynamicParameterAdjuster(
        market_judge=judge,  # type: ignore[arg-type]
        evaluator=_DummyEvaluator(),  # type: ignore[arg-type]
        strategy_config={"alpha": 1.0},
        risk_manager=None,
        adjustment_rules_path=str(rules_path),
    )

    out = adj.suggest_parameters(pd.DataFrame({"close": [1.0, 2.0]}))
    assert float(out.get("alpha") or 0.0) > 1.0
