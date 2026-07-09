"""文件路径：tests/unit/zcore/rules/test_canary_policy_type_boundaries.py
文件名：test_canary_policy_type_boundaries.py
文件职责：验证 canary policy 的 JSON-like payload 类型收窄不改变灰度决策口径。
"""

from __future__ import annotations

import pandas as pd

from zcore.rules.governance.canary_policy import (
    BayesianABPolicy,
    ContextualCanaryPolicy,
    MultiCriteriaPolicy,
    SharpeRatioPolicy,
)


def _performance(returns: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"returns": returns})


def test_sharpe_policy_evaluates_payload_and_decides_from_numeric_strings() -> None:
    policy = SharpeRatioPolicy({"promotion_threshold": "0.1", "rollback_threshold": "-0.05"})

    result = policy.evaluate(
        champion_performance=_performance([0.01, -0.01, 0.01, -0.01]),
        challenger_performance=_performance([0.03, 0.01, 0.02, 0.01]),
    )

    assert set(result) == {"champion_sharpe", "challenger_sharpe", "sharpe_diff"}
    assert policy.decide({"sharpe_diff": "0.2"}) == "PROMOTE"
    assert policy.decide({"sharpe_diff": "-0.2"}) == "ROLLBACK"
    assert policy.decide({"sharpe_diff": "0.0"}) == "MAINTAIN"


def test_multi_criteria_policy_ignores_malformed_rules_and_uses_weights() -> None:
    policy = MultiCriteriaPolicy(
        {
            "promotion_score_threshold": "2",
            "rollback_score_threshold": "1",
            "rules": [
                {"kpi": "sharpe", "promote_if_greater_than": "0.1", "weight": "2"},
                {"kpi": "max_drawdown", "rollback_if_less_than": "-0.1", "weight": 1},
                {"kpi": object(), "promote_if_greater_than": 0.0, "weight": 99},
            ],
        }
    )

    assert policy.decide({"diff_sharpe": "0.2"}) == "PROMOTE"
    assert policy.decide({"diff_max_drawdown": "-0.2"}) == "ROLLBACK"
    assert policy.decide({"diff_sharpe": "0.0", "diff_max_drawdown": "0.0"}) == "MAINTAIN"


def test_contextual_policy_stringifies_environment_keys_and_keeps_fallback() -> None:
    policy = ContextualCanaryPolicy({"promotion_threshold": 0.1, "rollback_threshold": -0.05})
    champion = _performance([0.0, 0.0, 0.0])
    challenger = _performance([0.01, 0.02, 0.03])
    market_env = pd.DataFrame({"environment": ["bull", "bull", "bear"]})

    result = policy.evaluate(champion, challenger, market_env=market_env)

    assert "bull" in result
    assert "overall" in result
    assert policy.decide({"bull": {"challenger_sharpe": 0.5, "champion_sharpe": 0.1}}, "bull") == "PROMOTE"
    assert policy.decide({"overall": {"overall_challenger_sharpe": 0.0, "overall_champion_sharpe": 0.2}}) == "ROLLBACK"


def test_bayesian_policy_decides_from_json_like_payload() -> None:
    policy = BayesianABPolicy({"promotion_threshold": "0.9", "rollback_threshold": "0.4"})

    assert policy.decide({"prob_challenger_is_better": "0.95"}) == "PROMOTE"
    assert policy.decide({"prob_challenger_is_better": "0.3"}) == "ROLLBACK"
    assert policy.decide({"prob_challenger_is_better": "0.5"}) == "MAINTAIN"
