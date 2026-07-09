"""
文件路径：tests/unit/zcore/execution/test_execution_interface_type_boundaries.py
文件名：test_execution_interface_type_boundaries.py
文件职责：保护 zcore.execution 的订单、成交、费用、滑点、对账和持仓接口不退回开放类型边界。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast, get_type_hints

from zcore.execution.i_fee_model import IFeeModel
from zcore.execution.i_order import IOrder, JsonDict, Order
from zcore.execution.i_portfolio import IPortfolio
from zcore.execution.i_reconciler import IReconciler
from zcore.execution.i_slippage_model import ISlippageModel
from zcore.execution.i_trade import ITrade
from zcore.execution.paper_trading import (
    ConstantFeeModel,
    ConstantSlippageModel,
    PaperTradingOrder,
    PaperTradingTrade,
    PaperTradingVenue,
)
from zcore.execution.realistic_fee_model import RealisticFeeModel
from zcore.execution.realistic_slippage_model import VolumeBasedSlippageModel
from zcore.execution.simple_reconciler import SimpleReconciler


class _PortfolioStub:
    cash = 0.0

    def get_all_positions(self) -> dict[str, float]:
        return {"000001.SZ": 100.0}


def test_execution_interfaces_use_json_dict_payloads() -> None:
    assert get_type_hints(IOrder.to_dict)["return"] == JsonDict
    assert get_type_hints(Order)["tags"] == JsonDict | None
    assert get_type_hints(Order.to_dict)["return"] == JsonDict
    assert get_type_hints(ITrade.__init__)["tags"] == JsonDict | None
    assert get_type_hints(ITrade.to_dict)["return"] == JsonDict
    assert get_type_hints(IFeeModel.__init__)["config"] == JsonDict | None
    assert get_type_hints(IFeeModel.to_dict)["return"] == JsonDict
    assert get_type_hints(ISlippageModel.__init__)["config"] == JsonDict | None
    assert get_type_hints(ISlippageModel.calculate_slippage)["market_data"] == JsonDict
    assert get_type_hints(ISlippageModel.to_dict)["return"] == JsonDict
    assert get_type_hints(IReconciler.__init__)["config"] == JsonDict | None
    assert get_type_hints(IReconciler.reconcile)["return"] == JsonDict
    assert get_type_hints(IReconciler.generate_reconciliation_report)["return"] == JsonDict
    assert get_type_hints(IPortfolio.create_performance_report)["return"] == JsonDict
    assert get_type_hints(IPortfolio.to_dict)["return"] == JsonDict


def test_realistic_execution_models_match_interface_payloads() -> None:
    assert get_type_hints(RealisticFeeModel.__init__)["config"] == JsonDict | None
    assert get_type_hints(RealisticFeeModel.to_dict)["return"] == JsonDict
    assert get_type_hints(VolumeBasedSlippageModel.__init__)["config"] == JsonDict | None
    assert (
        get_type_hints(VolumeBasedSlippageModel.calculate_slippage)["market_data"]
        == JsonDict
    )
    assert get_type_hints(VolumeBasedSlippageModel.to_dict)["return"] == JsonDict


def test_realistic_execution_models_keep_config_readouts() -> None:
    fee_model = RealisticFeeModel(
        {
            "commission": 0.0002,
            "min_commission": 3.0,
            "stamp_duty_rate": 0.0005,
            "transfer_fee_rate": 0.00001,
        }
    )
    assert fee_model.to_dict() == {
        "model_name": "RealisticFeeModel",
        "commission": 0.0002,
        "min_commission": 3.0,
        "stamp_duty_rate": 0.0005,
        "transfer_fee_rate": 0.00001,
    }

    slippage_model = VolumeBasedSlippageModel({"price_impact_factor": 0.002})
    assert slippage_model.to_dict() == {
        "model_name": "VolumeBasedSlippageModel",
        "price_impact_factor": 0.002,
    }


def test_simple_reconciler_uses_json_dict_payloads() -> None:
    assert get_type_hints(SimpleReconciler.__init__)["config"] == JsonDict | None
    assert get_type_hints(SimpleReconciler.reconcile)["return"] == JsonDict
    assert get_type_hints(SimpleReconciler.generate_reconciliation_report)["return"] == JsonDict


def test_simple_reconciler_report_payload_shape() -> None:
    reconciler = SimpleReconciler({"tolerance": 0.001})
    assert reconciler.generate_reconciliation_report() == {
        "status": "no_reconciliation_history",
        "message": "No reconciliation has been performed yet",
    }

    result = reconciler.reconcile(
        portfolio=cast(IPortfolio, _PortfolioStub()),
        expected_positions={"000001.SZ": 50.0},
        executed_trades=cast(list[ITrade], []),
    )
    assert result["has_discrepancies"] is True
    assert result["trades_count"] == 0

    report = reconciler.generate_reconciliation_report()
    assert report["has_discrepancies"] is True
    assert report["discrepancies_count"] == 1
    assert report["total_reconciliations"] == 1
    assert report["discrepancies_summary"] == {
        "positions": [{"symbol": "000001.SZ", "difference": 50.0}],
        "cash_difference": 0.0,
    }


def test_paper_trading_entities_and_constant_models_use_json_payloads() -> None:
    assert get_type_hints(PaperTradingOrder.__init__)["tags"] == JsonDict | None
    assert get_type_hints(PaperTradingOrder.to_dict)["return"] == JsonDict
    assert get_type_hints(PaperTradingTrade.__init__)["tags"] == JsonDict | None
    assert get_type_hints(PaperTradingTrade.to_dict)["return"] == JsonDict
    assert get_type_hints(ConstantFeeModel.__init__)["config"] == JsonDict | None
    assert get_type_hints(ConstantFeeModel.to_dict)["return"] == JsonDict
    assert get_type_hints(ConstantSlippageModel.__init__)["config"] == JsonDict | None
    assert get_type_hints(ConstantSlippageModel.calculate_slippage)["market_data"] == JsonDict
    assert get_type_hints(ConstantSlippageModel.to_dict)["return"] == JsonDict
    assert get_type_hints(PaperTradingVenue.__init__)["config"] == Mapping[str, object] | None
    assert (
        get_type_hints(PaperTradingVenue.update_market_data)["market_data"]
        == Mapping[str, object] | None
    )


def test_paper_trading_constant_model_readouts_are_stable() -> None:
    fee_model = ConstantFeeModel({"fee_rate": 0.001})
    slippage_model = ConstantSlippageModel({"slippage_bps": 3.0})

    assert fee_model.to_dict() == {
        "model_name": "ConstantFeeModel",
        "fee_rate": 0.001,
    }
    assert slippage_model.to_dict() == {
        "model_name": "ConstantSlippageModel",
        "slippage_bps": 3.0,
    }


def test_paper_trading_venue_keeps_config_and_market_data_behavior() -> None:
    venue = PaperTradingVenue(
        name="t",
        config={
            "initial_capital": 123_456.0,
            "fee": {
                "model": "RealisticFeeModel",
                "params": {"commission": 0.0002},
            },
            "slippage": {
                "model": "VolumeBasedSlippageModel",
                "params": {"price_impact_factor": 0.002},
            },
        },
    )

    assert isinstance(venue.fee_model, RealisticFeeModel)
    assert isinstance(venue.slippage_model, VolumeBasedSlippageModel)
    assert venue.portfolio.get_cash() == 123_456.0

    market_data: dict[str, object] = {"high": 10.5, "low": 9.5}
    venue.update_market_data(market_data)
    market_data["high"] = 99.0

    assert venue.market_data == {"high": 10.5, "low": 9.5}
