import numpy as np
import pandas as pd
import pytest

from core.governance.canary_policy import (
    BayesianABPolicy,
    ContextualCanaryPolicy,
)


@pytest.fixture
def mock_performance_data():
    """生成模拟的策略表现数据"""
    np.random.seed(42)
    dates = pd.to_datetime(pd.date_range(start="2023-01-01", periods=100))
    # 确保收益率序列有足够的波动性，避免标准差为零
    champ_returns = pd.Series(np.random.normal(0.0005, 0.01, 100), index=dates, name="returns")
    chall_returns_better = pd.Series(np.random.normal(0.001, 0.01, 100), index=dates, name="returns")
    chall_returns_worse = pd.Series(np.random.normal(-0.0005, 0.01, 100), index=dates, name="returns")
    # 添加微小噪声，并确保噪声均值为零，使挑战者表现与冠军高度相似
    noise = np.random.normal(0, 1e-6, 100)
    chall_returns_similar = champ_returns + noise - noise.mean()
    return {
        "champion": pd.DataFrame({"returns": champ_returns}),
        "challenger_better": pd.DataFrame({"returns": chall_returns_better}),
        "challenger_worse": pd.DataFrame({"returns": chall_returns_worse}),
        "challenger_similar": pd.DataFrame({"returns": pd.Series(chall_returns_similar, name="returns")}),
    }


@pytest.fixture
def mock_market_data():
    """生成模拟的市场环境数据"""
    np.random.seed(42)
    dates = pd.to_datetime(pd.date_range(start="2023-01-01", periods=100))
    environments = np.random.choice(["BULL", "BEAR", "SIDEWAYS"], 100)
    return pd.DataFrame({"environment": environments}, index=dates)


class TestContextualCanaryPolicy:
    def test_evaluate_with_market_data(self, mock_performance_data, mock_market_data):
        policy = ContextualCanaryPolicy(config={})
        result = policy.evaluate(
            mock_performance_data["champion"],
            mock_performance_data["challenger_better"],
            mock_market_data,
        )

        assert "contextual" in result
        assert "overall" in result
        assert "BULL" in result["contextual"] or "BEAR" in result["contextual"] or "SIDEWAYS" in result["contextual"]

    def test_decide_promote_in_context(self, mock_performance_data, mock_market_data):
        # 构造一个在特定环境下表现优异的数据
        challenger_returns = mock_performance_data["challenger_better"]["returns"].copy()
        market_env = mock_market_data["environment"].copy()
        # 在BULL市场让挑战者表现更好
        challenger_returns[market_env == "BULL"] *= 2
        challenger_perf = pd.DataFrame({"returns": challenger_returns})

        policy = ContextualCanaryPolicy(
            config={
                "contextual_rules": {"BULL": {"promotion_threshold": 0.1, "rollback_threshold": -0.1}},
                "default_rules": {"promotion_threshold": 10.0, "rollback_threshold": -10.0},  # 默认规则很难触发
            }
        )
        evaluation_result = policy.evaluate(mock_performance_data["champion"], challenger_perf, mock_market_data)
        decision = policy.decide(evaluation_result, current_context="BULL")
        assert decision == "PROMOTE"

    def test_decide_rollback_in_context(self, mock_performance_data, mock_market_data):
        # 构造一个在特定环境下表现糟糕的数据
        challenger_returns = mock_performance_data["challenger_worse"]["returns"].copy()
        market_env = mock_market_data["environment"].copy()
        # 在BEAR市场让挑战者表现更差
        challenger_returns[market_env == "BEAR"] *= 2
        challenger_perf = pd.DataFrame({"returns": challenger_returns})

        policy = ContextualCanaryPolicy(
            config={
                "contextual_rules": {"BEAR": {"promotion_threshold": 0.1, "rollback_threshold": -0.05}},
                "default_rules": {"promotion_threshold": 10.0, "rollback_threshold": -10.0},
            }
        )
        evaluation_result = policy.evaluate(mock_performance_data["champion"], challenger_perf, mock_market_data)
        decision = policy.decide(evaluation_result, current_context="BEAR")
        assert decision == "ROLLBACK"

    def test_decide_maintain_with_no_context_data(self, mock_performance_data, mock_market_data):
        policy = ContextualCanaryPolicy(config={})
        evaluation_result = policy.evaluate(
            mock_performance_data["champion"],
            mock_performance_data["challenger_similar"],  # 使用表现相似的数据
            mock_market_data,
        )
        # 提供一个评估结果中不存在的context
        decision = policy.decide(evaluation_result, current_context="UNKNOWN_MARKET")
        # 此时应根据overall表现决策，这里我们预期是MAINTAIN
        assert decision == "MAINTAIN"


class TestBayesianABPolicy:
    def test_evaluate_calculates_probability(self, mock_performance_data):
        policy = BayesianABPolicy(config={})
        result = policy.evaluate(mock_performance_data["champion"], mock_performance_data["challenger_better"])
        assert "prob_challenger_is_better" in result
        assert 0 <= result["prob_challenger_is_better"] <= 1
        assert "expected_lift" in result

    def test_decide_promote(self, mock_performance_data):
        policy = BayesianABPolicy(config={"promotion_threshold": 0.90})
        # 模拟一个高概率胜出的场景
        evaluation_result = {"prob_challenger_is_better": 0.95, "expected_lift": 0.001}
        decision = policy.decide(evaluation_result)
        assert decision == "PROMOTE"

    def test_decide_rollback(self, mock_performance_data):
        policy = BayesianABPolicy(config={"rollback_threshold": 0.10})
        # 模拟一个低概率胜出的场景
        evaluation_result = {"prob_challenger_is_better": 0.05, "expected_lift": -0.001}
        decision = policy.decide(evaluation_result)
        assert decision == "ROLLBACK"

    def test_decide_maintain(self, mock_performance_data):
        policy = BayesianABPolicy(config={"promotion_threshold": 0.95, "rollback_threshold": 0.05})
        evaluation_result = {"prob_challenger_is_better": 0.5, "expected_lift": 0.0}
        decision = policy.decide(evaluation_result)
        assert decision == "MAINTAIN"

    def test_evaluate_with_empty_data(self):
        policy = BayesianABPolicy(config={})
        empty_df = pd.DataFrame({"returns": []})
        result = policy.evaluate(empty_df, empty_df)
        assert result["prob_challenger_is_better"] == 0.5
        assert result["expected_lift"] == 0
