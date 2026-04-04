"""文件路径：tests/core/strategies/test_planner_portfolio_defaults.py
文件名：test_planner_portfolio_defaults.py
主要功能/职责：验证 Planner 不使用隐含默认资金；portfolio 缺失时应 fail-safe 不生成订单。
"""

from __future__ import annotations

import pytest

from strategies.planner import Planner


def test_planner_skips_order_generation_when_portfolio_value_missing() -> None:
    planner = Planner(enable_enhanced_features=False)
    signals = {"000001.SZ": {"target_position": 0.1, "confidence": 0.9}}

    plan = planner.generate_plan(signals, portfolio={})
    assert plan.get("orders") == []


def test_planner_uses_cash_as_total_value_fallback_when_total_value_missing() -> None:
    planner = Planner(enable_enhanced_features=False)
    signals = {"000001.SZ": {"target_position": 0.1, "confidence": 0.9}}

    plan = planner.generate_plan(signals, portfolio={"cash": 1000.0, "positions": {}})
    orders = plan.get("orders") or []
    assert len(orders) == 1
    assert float(orders[0].get("value") or 0.0) == pytest.approx(100.0)


def test_planner_returns_error_when_risk_manager_size_positions_raises() -> None:
    class _BrokenRiskManager:
        def get_hard_risk_limits(self, _market_data):
            return {"status": "ok", "effective_position_limit": 0.1}

        def size_positions(self, _target_positions, _available_cash):
            raise RuntimeError("risk_manager_size_positions_failed")

    planner = Planner(
        enable_enhanced_features=False,
        risk_manager=_BrokenRiskManager(),
    )
    signals = {"000001.SZ": {"target_position": 0.1, "confidence": 0.9}}

    plan = planner.generate_plan(signals, portfolio={"cash": 1000.0, "positions": {}})

    assert plan.get("status") == "error"
    assert "risk_manager_size_positions_failed" in str(plan.get("error") or "")
