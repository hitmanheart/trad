import unittest

from datetime import date, datetime
from unittest.mock import patch

import pandas as pd

from core.data.structures import OrderRequest
from core.execution.i_order import IOrder
from core.execution.i_portfolio import IPortfolio
from core.signal_to_order import SignalConverter
from strategies.double_layer_arbitration import DoubleLayerArbitrator
from strategies.planner import Planner
from strategies.rebalance_policy import RebalancePolicy


class MockStrategySelector:
    def __init__(self):
        self.selected_strategy = "momentum"
        self.selected_params = {"risk_level": 0.5, "position_size": 0.1}

    def select_best_strategy(self, market_data):
        return self.selected_strategy, self.selected_params, {}


class MockRiskManager:
    def __init__(self):
        self.risk_report = {"overall_risk": 0.4, "max_drawdown": 0.15}
        self.is_compliant = True
        self.breaches = []
        self.audits = []
        self.config = {}

    def get_risk_report(self, portfolio_assets=None):
        return self.risk_report

    def _check_portfolio_risk_limits(self, portfolio_assets):
        if self.is_compliant:
            return {"is_compliant": True, "message": "Compliant", "details": {"breaches": []}}
        else:
            return {
                "is_compliant": False,
                "message": "Not compliant",
                "details": {"breaches": self.breaches},
            }

    def update_with_evaluation_metrics(self, evaluation_results):
        pass

    def _log_governance_audit(self, audit_type, status, message, details=None):
        self.audits.append(
            {
                "audit_type": audit_type,
                "status": status,
                "message": message,
                "details": details or {},
            }
        )


class MockPortfolio(IPortfolio):
    def __init__(self, initial_cash=100000.0, initial_positions=None):
        self._cash = initial_cash
        self._positions = initial_positions if initial_positions is not None else {}
        self._frozen_cash = 0.0
        self._frozen_positions = {}

    def get_position(self, symbol: str) -> float:
        return self._positions.get(symbol, 0.0)

    def get_all_positions(self) -> dict[str, float]:
        return self._positions.copy()

    def get_cash(self) -> float:
        return self._cash

    def get_available_cash(self) -> float:
        return self._cash - self._frozen_cash

    def freeze_cash(self, amount: float):
        if amount > self.get_available_cash():
            raise ValueError("Not enough available cash to freeze.")
        self._frozen_cash += amount

    def unfreeze_cash(self, amount: float):
        self._frozen_cash -= amount

    def get_available_position(self, symbol: str, current_date: date) -> float:
        return self.get_position(symbol) - self._frozen_positions.get(symbol, 0.0)

    def freeze_position(self, symbol: str, quantity: float, current_date: date):
        if quantity > self.get_available_position(symbol, current_date):
            raise ValueError(f"Not enough available position for {symbol} to freeze.")
        self._frozen_positions[symbol] = self._frozen_positions.get(symbol, 0.0) + quantity

    def unfreeze_position(self, symbol: str, quantity: float):
        self._frozen_positions[symbol] -= quantity

    def update_on_fill(self, order: IOrder, execution_time: datetime, fill_quantity: float) -> None:
        # A simplified mock implementation
        if order.direction == "BUY":
            self._cash -= order.price * fill_quantity
            self._positions[order.symbol] = self.get_position(order.symbol) + fill_quantity
        elif order.direction == "SELL":
            self._cash += order.price * fill_quantity
            self._positions[order.symbol] = self.get_position(order.symbol) - fill_quantity

    def create_performance_report(self):
        return {}

    def get_decision_value(self) -> float:
        return self.get_cash() + sum(self.get_position(s) * 1 for s in self.get_all_positions())

    def to_dict(self):
        total_value = self._cash
        assets_dict = {}
        for symbol, quantity in self._positions.items():
            assets_dict[symbol] = {"quantity": quantity, "price": 1}
            total_value += quantity * 1
        return {"cash": self._cash, "assets": assets_dict, "total_value": total_value}


class TestDoubleLayerArbitrator(unittest.TestCase):
    def setUp(self):
        self.strategy_selector = MockStrategySelector()
        self.risk_manager = MockRiskManager()
        self.rebalance_policy = RebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
        self.signal_converter = SignalConverter()
        self.planner = Planner(
            rebalance_policy=self.rebalance_policy,
            risk_manager=self.risk_manager,
            signal_converter=self.signal_converter,
            transaction_cost_rate=0.001,
        )
        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.strategy_selector,
            risk_manager=self.risk_manager,
            rebalance_policy=self.rebalance_policy,
            planner=self.planner,
        )
        self.market_data = pd.DataFrame(
            {
                "symbol": ["000001.SH", "600036.SH", "300059.SZ", "000002.SH", "601318.SH"],
                "price": [35.2, 28.5, 42.8, 15.6, 60.3],
                "volume": [1000000, 800000, 500000, 1200000, 900000],
                "change": [0.02, 0.015, -0.01, 0.03, 0.005],
            }
        )
        self.portfolio = MockPortfolio(
            initial_cash=50000, initial_positions={"000001.SH": 1000, "600036.SH": 2000, "300059.SZ": 1500}
        )
        self.arbitrator._get_market_data = lambda: self.market_data
        self.arbitrator._get_current_portfolio = lambda: self.portfolio

    def test_select_and_validate_strategy(self):
        portfolio_dict = self.portfolio.to_dict()
        best_strategy, strategy_params, risk_validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, portfolio_dict
        )
        self.assertEqual(best_strategy, "momentum")
        self.assertEqual(strategy_params, {"risk_level": 0.5, "position_size": 0.1})
        self.assertTrue(risk_validation["is_valid"])
        self.assertEqual(len(self.arbitrator.arbitration_history), 1)

    def test_generate_trading_signals(self):
        self.strategy_selector.selected_params = {"risk_level": 0.8, "position_size": 0.2}
        self.market_data.loc[self.market_data["symbol"] == "000001.SH", "price"] = 10.0
        self.market_data.loc[self.market_data["symbol"] == "601318.SH", "price"] = 100.0

        orders = self.arbitrator.generate_trading_signals()

        self.assertIsInstance(orders, list)
        if orders:
            self.assertIsInstance(orders[0], OrderRequest)

    def test_validate_strategy_risk_invalid(self):
        self.risk_manager.is_compliant = False
        self.risk_manager.breaches = [{"type": "portfolio_risk_score", "score": 0.8}]
        portfolio_dict = self.portfolio.to_dict()
        best_strategy, strategy_params, risk_validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, portfolio_dict
        )
        self.assertTrue(risk_validation["is_valid"])
        self.assertIsNotNone(risk_validation["adjusted_params"])
        self.assertLess(risk_validation["adjusted_params"]["risk_level"], 0.5)

    def test_adjust_strategy_params(self):
        strategy_params = {"risk_level": 0.5, "position_size_multiplier": 1.0}
        risk_check_details = {
            "is_compliant": False,
            "details": {
                "breaches": [
                    {"type": "asset_position_size", "asset": "000001.SH"},
                    {"type": "portfolio_risk_score", "score": 0.8},
                ]
            },
        }
        adjusted_params = self.arbitrator._adjust_strategy_params("momentum", strategy_params, risk_check_details)
        self.assertIsNotNone(adjusted_params)
        self.assertLess(adjusted_params["risk_level"], 0.5)
        self.assertLess(adjusted_params["position_size_multiplier"], 1.0)

    def test_save_arbitration_history(self):
        import os
        import tempfile

        portfolio_dict = self.portfolio.to_dict()
        self.arbitrator.select_and_validate_strategy(self.market_data, portfolio_dict)
        with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
            self.arbitrator.save_arbitration_history(tmp_file.name)
        self.assertTrue(os.path.exists(tmp_file.name))
        self.assertGreater(os.path.getsize(tmp_file.name), 0)
        os.unlink(tmp_file.name)

    @patch("core.audit.audit_logger.log")
    def test_gate_block_when_invalid(self, mock_audit_log):
        class BadArb(DoubleLayerArbitrator):
            def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
                # 直接返回一个包含非法信号的字典，而不是调用super()
                return {"invalid_signal": {"target_position": -0.1}}

        bad_arbitrator = BadArb(self.strategy_selector, self.risk_manager, self.rebalance_policy, self.planner)
        bad_arbitrator._get_market_data = lambda: self.market_data
        bad_arbitrator._get_current_portfolio = lambda: self.portfolio

        with self.assertLogs("decision", level="INFO") as cm:
            result = bad_arbitrator.generate_trading_signals()
            self.assertIsInstance(result, list)
            self.assertEqual(len(result), 0)
            self.assertTrue(any("Gating decision: BLOCK" in message for message in cm.output))

    @patch("core.audit.audit_logger.log")
    def test_audit_trace_id_and_stages(self, mock_audit_log):
        if not hasattr(self.risk_manager, "config"):
            self.risk_manager.config = {}
        self.risk_manager.config["max_position_size"] = 0.15
        self.arbitrator.generate_trading_signals()
        trace_ids = set()
        events = set()
        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get("trace_id"):
                trace_ids.add(kwargs["trace_id"])
            if kwargs.get("stage") == "rebalance_signals":
                events.add(kwargs.get("event"))
        self.assertIn("before_rebalance", events)
        self.assertIn("after_rebalance", events)
        self.assertEqual(len(trace_ids), 1)

    def test_cap_helper_tolerance_and_counts(self):
        arbitrator = self.arbitrator
        signals = {
            "AAA": {"target_position": 0.12 + 5e-7},
            "BBB": {"target_position": 0.12 + 2e-3},
            "CCC": {"target_position": -0.05},
            "DDD": {"target_position": float("inf")},
        }
        res = arbitrator._cap_positions(signals, max_cap=0.12, tol=1e-6)
        self.assertTrue(res["changed"])
        self.assertEqual(res["count"], 1)
        self.assertAlmostEqual(signals["AAA"]["target_position"], 0.1200005, places=9)
        self.assertAlmostEqual(signals["BBB"]["target_position"], 0.12, places=9)
        self.assertAlmostEqual(signals["CCC"]["target_position"], -0.05, places=9)
        self.assertTrue(signals["DDD"]["target_position"] == float("inf"))

    def test_cap_helper_no_duplicate_shrink(self):
        arbitrator = self.arbitrator
        signals = {"AAA": {"target_position": 0.25}}
        first = arbitrator._cap_positions(signals, max_cap=0.12, tol=1e-6)
        self.assertEqual(first["count"], 1)
        self.assertAlmostEqual(signals["AAA"]["target_position"], 0.12, places=9)
        second = arbitrator._cap_positions(signals, max_cap=0.12, tol=1e-6)
        self.assertEqual(second["count"], 0)
        self.assertAlmostEqual(signals["AAA"]["target_position"], 0.12, places=9)

    @patch("core.audit.audit_logger.log")
    def test_post_cap_toggle_effect(self, mock_audit_log):
        class BoostRebalancePolicy(RebalancePolicy):
            def adjust_for_rebalance(self, portfolio, signals, market_data):
                for _sym, sig in signals.items():
                    if "target_position" in sig:
                        sig["target_position"] = float(sig.get("target_position", 0.0)) * 2.0
                return signals

        class FixedSignalArb(DoubleLayerArbitrator):
            def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
                return {
                    "AAA": {
                        "signal_type": "买入",
                        "confidence": 0.9,
                        "target_position": 0.12,
                        "generated_time": "t",
                    }
                }

        risk_manager = MockRiskManager()
        risk_manager.config = {"max_position_size": 0.10}
        boost_policy = BoostRebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
        planner = Planner(
            rebalance_policy=boost_policy, risk_manager=risk_manager, signal_converter=self.signal_converter
        )
        arb = FixedSignalArb(self.strategy_selector, risk_manager, boost_policy, planner)
        arb._get_market_data = lambda: self.market_data
        arb._get_current_portfolio = lambda: self.portfolio

        risk_manager.config["enable_post_rebalance_cap"] = True
        mock_audit_log.reset_mock()
        _ = arb.generate_trading_signals()

        before_call_case1 = None
        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get("stage") == "rebalance_signals" and kwargs.get("event") == "before_rebalance":
                before_call_case1 = kwargs
                break
        self.assertIsNotNone(before_call_case1, "Audit log for 'before_rebalance' not found in case 1")
        summary1 = before_call_case1["data"]["summary"]
        self.assertAlmostEqual(summary1["max_target"], 0.10, places=9)

        risk_manager.config["enable_post_rebalance_cap"] = False
        mock_audit_log.reset_mock()
        _ = arb.generate_trading_signals()

        before_call_case2 = None
        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get("stage") == "rebalance_signals" and kwargs.get("event") == "before_rebalance":
                before_call_case2 = kwargs
                break
        self.assertIsNotNone(before_call_case2, "Audit log for 'before_rebalance' not found in case 2")
        summary2 = before_call_case2["data"]["summary"]
        self.assertAlmostEqual(summary2["max_target"], 0.20, places=9)

    @patch("core.audit.audit_logger.log")
    def test_audit_cap_info_fallback(self, mock_audit_log):
        class FixedSignalArb(DoubleLayerArbitrator):
            def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
                return {
                    "AAA": {
                        "signal_type": "买入",
                        "confidence": 0.9,
                        "target_position": 0.5,
                        "generated_time": "t",
                    }
                }

        risk_manager = MockRiskManager()
        risk_manager.config = {"max_position_size": 2.0}
        planner = Planner(
            rebalance_policy=self.rebalance_policy, risk_manager=risk_manager, signal_converter=self.signal_converter
        )
        arb = FixedSignalArb(self.strategy_selector, risk_manager, self.rebalance_policy, planner)
        arb._get_market_data = lambda: self.market_data
        arb._get_current_portfolio = lambda: self.portfolio

        _ = arb.generate_trading_signals()

        before_rebalance_call = None
        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get("stage") == "rebalance_signals" and kwargs.get("event") == "before_rebalance":
                data = kwargs.get("data", {})
                if "cap_info" in data:
                    before_rebalance_call = kwargs
                    break
        self.assertIsNotNone(before_rebalance_call, "未找到包含cap_info的before_rebalance审计日志")
        cap_info = before_rebalance_call["data"].get("cap_info", {})
        self.assertTrue(
            cap_info.get("fallback_used"), f"fallback_used应为True，但实际为: {cap_info.get('fallback_used')}"
        )
        self.assertAlmostEqual(cap_info.get("max_cap"), 0.1, places=9)


if __name__ == "__main__":
    unittest.main()
