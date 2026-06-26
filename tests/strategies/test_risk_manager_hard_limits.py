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
    thresholds = ((out.get("evidence") or {}).get("thresholds") or {})
    assert thresholds["max_peak_drawdown"] == 0.1
    assert thresholds["max_daily_drawdown"] == 0.05
    assert thresholds["max_daily_loss"] == 0.05
    assert thresholds["max_position_size"] == 0.3
    assert thresholds["max_consecutive_losses"] == 3


def test_risk_manager_hard_limits_fail_fast_when_portfolio_values_are_nonfinite() -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.1,
            "max_daily_drawdown": 0.05,
            "max_daily_loss": 0.05,
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits(
        {
            "peak_portfolio_value": float("inf"),
            "current_portfolio_value": 100.0,
            "day_start_portfolio_value": 100.0,
        }
    )

    assert out.get("status") == "no_data"
    assert "missing:peak_portfolio_value" in list(out.get("reasons") or [])
    assert float(out.get("effective_position_limit") or 0.0) == 0.0


def test_risk_manager_hard_limits_error_keeps_thresholds(monkeypatch) -> None:
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.2,
            "max_daily_drawdown": 0.07,
            "max_daily_loss": 0.06,
            "max_position_size": 0.25,
            "max_consecutive_losses": 4,
        }
    )

    def _raise_error(_market_data):
        raise ValueError("forced_error")

    monkeypatch.setattr(rm, "_calc_drawdown_bundle", _raise_error)

    out = rm.get_hard_risk_limits({"current_portfolio_value": 100.0})

    assert out.get("status") == "error"
    thresholds = ((out.get("evidence") or {}).get("thresholds") or {})
    assert thresholds["max_peak_drawdown"] == 0.2
    assert thresholds["max_daily_drawdown"] == 0.07
    assert thresholds["max_daily_loss"] == 0.06
    assert thresholds["max_position_size"] == 0.25
    assert thresholds["max_consecutive_losses"] == 4


def test_risk_manager_hard_limits_caps_reentry_on_peak_drawdown_breach() -> None:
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
    assert out.get("status") == "risk_capped"
    assert float(out.get("effective_position_limit") or 0.0) > 0.0
    permissions = out.get("trade_permissions") or {}
    assert permissions.get("allow_new_buy") is True
    assert permissions.get("allow_reduce_sell") is True
    assert permissions.get("permission_mode") == "capped_reentry"
    thresholds = ((out.get("evidence") or {}).get("thresholds") or {})
    assert thresholds["max_peak_drawdown"] == 0.1
    assert thresholds["max_position_size"] == 0.3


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
    permissions = out.get("trade_permissions") or {}
    assert permissions.get("allow_new_buy") is False
    assert permissions.get("allow_reduce_sell") is True
    assert permissions.get("permission_mode") == "sell_only"
    thresholds = ((out.get("evidence") or {}).get("thresholds") or {})
    assert thresholds["max_daily_loss"] == 0.05
    assert thresholds["max_position_size"] == 0.3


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
    thresholds = ((out.get("evidence") or {}).get("thresholds") or {})
    assert thresholds["max_peak_drawdown"] == 0.5
    assert thresholds["max_position_size"] == 0.3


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
    permissions = out.get("trade_permissions") or {}
    assert permissions.get("allow_new_buy") is False
    assert permissions.get("allow_reduce_sell") is True
    assert permissions.get("permission_mode") == "sell_only"


def test_risk_manager_daily_drawdown_does_not_fallback_to_day_start_when_intraday_peak_missing() -> None:
    """缺失 intraday_peak 时：

    - daily_drawdown 口径不可用，不应回退为 day_start（否则会与 daily_loss 混为一谈）。
    - max_daily_drawdown 的硬线不应触发。
    """
    rm = RiskManager(
        config={
            "max_peak_drawdown": 0.9,
            "max_daily_drawdown": 0.01,  # very strict, but should not apply without intraday_peak
            "max_daily_loss": 0.9,  # keep permissive to isolate daily_drawdown behavior
            "max_position_size": 0.3,
            "max_consecutive_losses": 3,
        }
    )
    out = rm.get_hard_risk_limits(
        {
            "peak_portfolio_value": 1000.0,
            "current_portfolio_value": 500.0,
            "day_start_portfolio_value": 1000.0,
            # intentionally missing intraday_peak_portfolio_value
            "consecutive_losses": 0,
        }
    )
    assert out.get("status") == "ok"
    assert not any(str(r).startswith("daily_drawdown_breached:") for r in (out.get("reasons") or []))
    assert (out.get("evidence") or {}).get("daily_drawdown_source") == "no_data"
