"""文件路径：tests/strategies/test_risk_manager_hard_limits.py
文件名：test_risk_manager_hard_limits.py
主要功能/职责：验证 RiskManager 的风控硬线口径（peak vs daily）与 fail-fast(no_data) 行为。
"""

from __future__ import annotations

from strategies.risk.risk_manager import RiskManager


def test_risk_manager_hard_limits_fail_fast_when_missing_required_inputs() -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.1,
            "max_daily_drawdown": 0.05,
            "max_daily_loss": 0.05,
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits({})
    assert out.get("status") == "no_data"
    assert float(out.get("effective_position_limit") or 0.0) == 0.0


def test_risk_manager_hard_limits_blocks_on_peak_drawdown_breach() -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.1,
            "max_daily_drawdown": 0.5,
            "max_daily_loss": 0.5,
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits(
        {
            "peak_portfolio_value": 100.0,
            "current_portfolio_value": 80.0,  # 20% peak drawdown
            "day_start_portfolio_value": 100.0,
            "consecutive_losses": 0,
        }
    )
    assert out.get("status") == "risk_blocked"
    assert float(out.get("effective_position_limit") or 0.0) == 0.0


def test_risk_manager_hard_limits_blocks_on_daily_loss_breach() -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.5,
            "max_daily_drawdown": 0.5,
            "max_daily_loss": 0.05,
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits(
        {
            "peak_portfolio_value": 100.0,
            "current_portfolio_value": 94.0,  # daily loss 6% if day_start=100
            "day_start_portfolio_value": 100.0,
            "consecutive_losses": 0,
        }
    )
    assert out.get("status") == "risk_blocked"
    assert float(out.get("effective_position_limit") or 0.0) == 0.0


def test_risk_manager_hard_limits_ok_returns_positive_effective_limit() -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.5,
            "max_daily_drawdown": 0.5,
            "max_daily_loss": 0.5,
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits(
        {
            "peak_portfolio_value": 100.0,
            "current_portfolio_value": 99.0,
            "day_start_portfolio_value": 100.0,
            "consecutive_losses": 0,
        }
    )
    assert out.get("status") == "ok"
    assert float(out.get("effective_position_limit") or 0.0) > 0.0


def test_risk_manager_daily_drawdown_uses_intraday_peak_when_available() -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.5,
            "max_daily_drawdown": 0.2,
            "max_daily_loss": 0.5,
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits(
        {
            "peak_portfolio_value": 100.0,
            "current_portfolio_value": 95.0,
            "day_start_portfolio_value": 100.0,  # day loss = 5%
            "intraday_peak_portfolio_value": 120.0,  # intraday drawdown ~= 20.83%
            "consecutive_losses": 0,
        }
    )
    assert out.get("status") == "risk_blocked"
    reasons = list(out.get("reasons") or [])
    assert any(str(r).startswith("daily_drawdown_breached:") for r in reasons)
