"""文件路径：tests/strategies/test_risk_manager.py
文件名：test_risk_manager.py
主要功能/职责：验证 RiskManager 在异常或脏输入下的最小降级语义，避免风控结果被空字典或假价格误导。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, cast

import pytest

from share.exceptions import StrategyError as RiskException
from strategies.risk.risk_manager import RiskManager


def _mapping_value(payload: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = payload.get(key)
    assert isinstance(value, Mapping)
    return value


def _asset_risk(rm: RiskManager, symbol: str) -> Mapping[str, object]:
    value = rm.asset_specific_risk[symbol]
    assert isinstance(value, Mapping)
    return value


def _float_value(payload: Mapping[str, object], key: str) -> float:
    value = payload[key]
    assert isinstance(value, int | float)
    return float(value)


def test_optimize_risk_params_invalid_input_falls_back_to_config_snapshot() -> None:
    rm = RiskManager(config={"max_position_size": 0.2, "stop_loss_threshold": 0.05})

    out = rm.optimize_risk_params(cast(Any, None))

    assert out == {"max_position_size": 0.2, "stop_loss_threshold": 0.05}


def test_optimize_risk_params_invalid_market_volatility_falls_back_to_config_snapshot() -> None:
    rm = RiskManager(config={"max_position_size": 0.2, "stop_loss_threshold": 0.05})

    out = rm.optimize_risk_params({"market_volatility": "bad"})

    assert out == {"max_position_size": 0.2, "stop_loss_threshold": 0.05}


def test_check_stop_loss_take_profit_api_is_retired() -> None:
    rm = RiskManager(config={"stop_loss_threshold": 0.05, "take_profit_threshold": 0.1})

    assert not hasattr(rm, "check_stop_loss_take_profit")


def test_size_positions_falls_back_to_normalized_original_targets_when_adjustment_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(rm, "_calculate_adjusted_position", boom)

    targets: dict[str, object] = {"000001.SZ": "0.1", "600000.SH": 0.2}
    out = rm.size_positions(targets, available_cash=100000.0)

    assert out == {"000001.SZ": 0.1, "600000.SH": 0.2}


def test_size_positions_zero_cash_returns_zeroed_normalized_positions() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    targets: dict[str, object] = {"000001.SZ": "0.1", "bad": object()}
    out = rm.size_positions(targets, available_cash=0.0)

    assert out == {"000001.SZ": 0.0, "bad": 0.0}


def test_size_positions_invalid_cash_returns_zeroed_normalized_positions() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    targets: dict[str, object] = {"000001.SZ": "0.1", "bad": object()}
    out = rm.size_positions(targets, available_cash=cast(Any, "bad"))

    assert out == {"000001.SZ": 0.0, "bad": 0.0}


def test_size_positions_nonfinite_target_is_normalized_to_zero() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    out = rm.size_positions({"000001.SZ": math.nan, "600000.SH": 0.2}, available_cash=1.0)

    assert out["000001.SZ"] == 0.0
    assert out["600000.SH"] == 0.2


def test_calculate_adjusted_position_zero_total_returns_zero() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    out = rm._calculate_adjusted_position(
        asset_id="000001.SZ",
        target_position=0.5,
        available_cash=1.0,
        total_target_position=0.0,
    )

    assert out == 0.0


def test_calculate_adjusted_position_preserves_short_direction_when_capped() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    out = rm._calculate_adjusted_position(
        asset_id="000001.SZ",
        target_position=-0.5,
        available_cash=1.0,
        total_target_position=1.0,
    )

    assert out == -0.2


def test_get_max_position_size_for_asset_ignores_invalid_asset_specific_limit() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})
    rm.asset_specific_risk["000001.SZ"] = {"max_position_size": "bad"}

    assert rm._get_max_position_size_for_asset("000001.SZ") == 0.2


def test_get_max_position_size_for_asset_clamps_negative_limit_to_zero() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})
    rm.asset_specific_risk["000001.SZ"] = {"max_position_size": -0.1}

    assert rm._get_max_position_size_for_asset("000001.SZ") == 0.0


def test_update_portfolio_risk_score_rejects_invalid_asset_payload() -> None:
    rm = RiskManager(config={"portfolio_risk_limit": 0.15})

    try:
        rm._update_portfolio_risk_score({"000001.SZ": object()})
    except ValueError as exc:
        assert "asset_data 非法" in str(exc)
    else:
        raise AssertionError("预期应显式拒绝非法 portfolio，而不是静默降级")


def test_check_portfolio_risk_limits_fail_closed_on_invalid_asset_payload() -> None:
    rm = RiskManager(config={"portfolio_risk_limit": 0.15, "max_position_size": 0.2})

    out = rm._check_portfolio_risk_limits({"000001.SZ": object()})

    assert out["is_compliant"] is False
    details = _mapping_value(out, "details")
    assert details["error"] == "invalid_portfolio_input"
    assert "asset_data 非法" in str(details["error_message"])


def test_check_portfolio_risk_limits_fail_closed_on_nonfinite_asset_value() -> None:
    rm = RiskManager(config={"portfolio_risk_limit": 0.15, "max_position_size": 0.2})

    out = rm._check_portfolio_risk_limits({"000001.SZ": {"value": math.inf, "volatility": 0.2}})

    assert out["is_compliant"] is False
    details = _mapping_value(out, "details")
    assert details["error"] == "invalid_portfolio_input"
    assert "asset_value 非法" in str(details["error_message"])


def test_check_risk_limits_fail_closed_on_invalid_position_input() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    ok, message = rm._check_risk_limits("000001.SZ", cast(Any, object()))

    assert ok is False
    assert "非法仓位输入" in message


def test_check_risk_limits_fail_closed_on_invalid_asset_specific_config() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})
    rm.asset_specific_risk["000001.SZ"] = object()

    ok, message = rm._check_risk_limits("000001.SZ", 0.1)

    assert ok is False
    assert "风控配置非法" in message


def test_check_portfolio_risk_limits_fail_closed_on_invalid_risk_limit_config() -> None:
    rm = RiskManager(config={"portfolio_risk_limit": "bad", "max_position_size": 0.2})

    out = rm._check_portfolio_risk_limits({"000001.SZ": {"value": 100.0, "volatility": 0.2}})

    assert out["is_compliant"] is False
    details = _mapping_value(out, "details")
    assert details["error"] == "invalid_portfolio_risk_limit_config"


def test_update_risk_parameters_raises_on_invalid_payload() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    with pytest.raises(RiskException):
        rm.update_risk_parameters(cast(Any, "bad"))


def test_update_trader_performance_raises_on_missing_required_fields() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    with pytest.raises(RiskException):
        rm.update_trader_performance("stable", {"sharpe_ratio": 1.2})


def test_adjust_risk_params_based_on_volatility_updates_nested_limit_without_type_error() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})
    rm.asset_specific_risk["000001.SZ"] = {"max_position_size": 0.1, "stop_loss_threshold": 0.05}

    rm._adjust_risk_params_based_on_volatility("000001.SZ", 0.2)

    asset_risk = _asset_risk(rm, "000001.SZ")
    assert abs(_float_value(asset_risk, "max_position_size") - 0.08) < 1e-12
    assert abs(_float_value(asset_risk, "stop_loss_threshold") - 0.05) < 1e-12


def test_adjust_risk_params_based_on_low_volatility_relaxes_limit() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})
    rm.asset_specific_risk["000001.SZ"] = {"max_position_size": 0.1}

    rm._adjust_risk_params_based_on_volatility("000001.SZ", 0.04)

    asset_risk = _asset_risk(rm, "000001.SZ")
    assert abs(_float_value(asset_risk, "max_position_size") - 0.11) < 1e-12


def test_set_asset_specific_risk_raises_on_invalid_payload() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    with pytest.raises(RiskException):
        rm.set_asset_specific_risk("000001.SZ", cast(Any, "bad"))


def test_set_expected_return_raises_on_invalid_payload() -> None:
    rm = RiskManager(config={"max_position_size": 0.2})

    with pytest.raises(RiskException):
        rm.set_expected_return("000001.SZ", cast(Any, "bad"))
