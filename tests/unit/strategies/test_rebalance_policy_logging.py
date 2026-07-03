"""
文件路径：tests/unit/strategies/test_rebalance_policy_logging.py
文件名：test_rebalance_policy_logging.py
文件职责：验证 RebalancePolicy 在本轮日志治理后的关键路径行为与日志输出保持稳定。
"""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from strategies.rebalance_policy import RebalancePolicy


def test_should_rebalance_logs_deviation_and_returns_true(
    caplog: pytest.LogCaptureFixture,
) -> None:
    policy = RebalancePolicy(max_deviation=0.05)
    policy.last_rebalance_date = pd.Timestamp("2026-01-01")
    portfolio = {"stock": 0.9, "bond": 0.05, "cash": 0.05}

    caplog.set_level(logging.INFO)

    out = policy.should_rebalance(pd.Timestamp("2026-01-02"), portfolio)

    assert out is True
    assert "资产类别 stock 偏离目标配置过多" in caplog.text


def test_check_rebalance_needed_logs_position_parse_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    policy = RebalancePolicy()
    policy.last_rebalance_date = pd.Timestamp("2026-01-01")
    portfolio: dict[str, object] = {"assets": {"AAA": []}}
    market_data = pd.DataFrame(index=pd.to_datetime(["2026-01-02"]))

    caplog.set_level(logging.WARNING)

    out = policy.check_rebalance_needed(portfolio, signals={}, market_data=market_data)

    assert out is False
    assert "Error processing position for AAA in check_rebalance_needed:" in caplog.text


def test_calculate_and_execute_rebalance_log_results(
    caplog: pytest.LogCaptureFixture,
) -> None:
    policy = RebalancePolicy()

    caplog.set_level(logging.INFO)
    adjustments = policy.calculate_rebalance({"stock": 70.0, "bond": 20.0, "cash": 10.0}, "bull")
    new_portfolio = policy.execute_rebalance(
        {"stock": 10.0},
        {"stock": -20.0, "cash": 5.0},
        pd.Timestamp("2026-01-03"),
    )

    assert "stock" in adjustments
    assert new_portfolio["stock"] == 0
    assert new_portfolio["cash"] == 5.0
    assert "根据市场环境 bull 调整目标配置:" in caplog.text
    assert "计算再平衡调整量结果:" in caplog.text
    assert "执行再平衡完成，新投资组合:" in caplog.text


def test_update_methods_log_success_and_validation_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    policy = RebalancePolicy()

    caplog.set_level(logging.INFO)
    policy.update_risk_tolerance(0.7)
    policy.update_risk_tolerance(1.5)
    policy.update_target_allocation({"stock": 0.7, "bond": 0.2, "cash": 0.1})
    policy.update_target_allocation({"stock": 0.8, "bond": 0.3})

    assert policy.risk_tolerance == 0.7
    assert policy.target_allocation == {"stock": 0.7, "bond": 0.2, "cash": 0.1}
    assert "更新风险容忍度为: 0.7" in caplog.text
    assert "无效的风险容忍度: 1.5，应在0-1之间" in caplog.text
    assert "更新目标资产配置为:" in caplog.text
    assert "无效的目标配置 总值为1.1，应为1.0" in caplog.text
