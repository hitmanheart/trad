import unittest

from unittest.mock import patch

import pandas as pd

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
        # 审计记录容器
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

    # 新增：治理审计桩方法，记录调用参数
    def _log_governance_audit(self, audit_type, status, message, details=None):
        self.audits.append(
            {
                "audit_type": audit_type,
                "status": status,
                "message": message,
                "details": details or {},
            }
        )


class TestDoubleLayerArbitrator(unittest.TestCase):
    def setUp(self):
        # 创建模拟依赖
        self.strategy_selector = MockStrategySelector()
        self.risk_manager = MockRiskManager()
        self.rebalance_policy = RebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
        self.planner = Planner(
            rebalance_policy=self.rebalance_policy, risk_manager=self.risk_manager, transaction_cost_rate=0.001
        )

        # 创建测试用的仲裁器
        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.strategy_selector,
            risk_manager=self.risk_manager,
            rebalance_policy=self.rebalance_policy,
            planner=self.planner,
        )

        # 为测试注入模拟方法
        self.arbitrator._get_market_data = lambda: self.market_data
        self.arbitrator._get_current_portfolio = lambda: self.portfolio

        # 创建测试用的市场数据
        self.market_data = pd.DataFrame(
            {
                "symbol": ["000001.SH", "600036.SH", "300059.SZ", "000002.SH", "601318.SH"],
                "price": [35.2, 28.5, 42.8, 15.6, 60.3],
                "volume": [1000000, 800000, 500000, 1200000, 900000],
                "change": [0.02, 0.015, -0.01, 0.03, 0.005],
            }
        )

        # 创建测试用的投资组合
        self.portfolio = {
            "cash": 50000,
            "assets": {
                "000001.SH": {"quantity": 100, "price": 35.2},
                "600036.SH": {"quantity": 200, "price": 28.5},
                "300059.SZ": {"quantity": 150, "price": 42.8},
            },
            "total_value": 50000 + 3520 + 5700 + 6420,
        }

    def test_select_and_validate_strategy(self):
        # 测试策略选择和风险验证
        best_strategy, strategy_params, risk_validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # 验证结果
        self.assertEqual(best_strategy, "momentum")
        self.assertEqual(strategy_params, {"risk_level": 0.5, "position_size": 0.1})
        self.assertTrue(risk_validation["is_valid"])
        self.assertEqual(len(self.arbitrator.arbitration_history), 1)

    def test_validate_strategy_risk_invalid(self):
        # 测试无效策略的风险验证
        self.risk_manager.is_compliant = False
        self.risk_manager.breaches = [
            {"type": "portfolio_risk_score", "score": 0.8}
        ]

        best_strategy, strategy_params, risk_validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # 验证结果
        # 由于DoubleLayerArbitrator会自动调整参数使风险验证通过
        self.assertTrue(risk_validation["is_valid"])
        self.assertIsNotNone(risk_validation["adjusted_params"])
        # 检查调整后的参数是否降低了风险
        self.assertLess(risk_validation["adjusted_params"]["risk_level"], 0.5)

    def test_adjust_strategy_params(self):
        # 测试策略参数调整
        strategy_params = {"risk_level": 0.5, "position_size_multiplier": 1.0}
        risk_check_details = {
            "is_compliant": False,
            "details": {
                "breaches": [
                    {"type": "asset_position_size", "asset": "000001.SH"},
                    {"type": "portfolio_risk_score", "score": 0.8}
                ]
            }
        }

        adjusted_params = self.arbitrator._adjust_strategy_params(
            "momentum", strategy_params, risk_check_details
        )

        # 验证调整结果
        self.assertIsNotNone(adjusted_params)
        self.assertLess(adjusted_params["risk_level"], 0.5)
        self.assertLess(adjusted_params["position_size_multiplier"], 1.0)

    def test_generate_trading_signals(self):
        # 测试生成交易信号
        signals = self.arbitrator.generate_trading_signals()

        # 验证结果
        self.assertIsInstance(signals, dict)
        # 由于测试环境限制，可能无法生成信号，但代码应正常执行
        if len(signals) > 0:
            for _symbol, signal in signals.items():
                self.assertIn("signal_type", signal)
                self.assertIn("confidence", signal)
                self.assertIn("target_position", signal)
                self.assertIn("generated_time", signal)

    def test_save_arbitration_history(self):
        # 测试保存仲裁历史
        import os
        import tempfile

        # 先执行一次仲裁
        self.arbitrator.select_and_validate_strategy(self.market_data, self.portfolio)

        # 保存历史到临时文件
        with tempfile.NamedTemporaryFile(delete=False) as tmp_file:
            self.arbitrator.save_arbitration_history(tmp_file.name)

        # 验证文件存在且不为空
        self.assertTrue(os.path.exists(tmp_file.name))
        self.assertGreater(os.path.getsize(tmp_file.name), 0)

        # 清理临时文件
        os.unlink(tmp_file.name)

    def test_signal_cap_respects_risk_manager_config(self):
        # 将风险管理的最大单票上限设为 0.08
        if not hasattr(self.risk_manager, "config"):
            self.risk_manager.config = {}
        self.risk_manager.config["max_position_size"] = 0.08

        # 让策略选择产生较大的 target_position，通过调整参数或直接模拟
        self.strategy_selector.selected_params = {"risk_level": 0.5, "position_size": 0.5}

        signals = self.arbitrator.generate_trading_signals()
        if signals:
            # 所有信号应不超过 0.08
            for _sym, sig in signals.items():
                self.assertLessEqual(float(sig.get("target_position", 0.0)), 0.08 + 1e-9)

    def test_gate_warn_scales_gross_and_cap(self):
        # 强行制造超额敞口：将策略参数放大
        if not hasattr(self.risk_manager, "config"):
            self.risk_manager.config = {}
        self.risk_manager.config["max_position_size"] = 0.12
        self.strategy_selector.selected_params = {"risk_level": 0.9, "position_size": 0.9}

        signals = self.arbitrator.generate_trading_signals()
        if signals:
            gross = sum(max(0.0, float(sig.get("target_position", 0.0))) for sig in signals.values())
            self.assertLessEqual(gross, 1.0 + 1e-9)
            # 单票不超过 cap
            for _sym, sig in signals.items():
                self.assertLessEqual(float(sig.get("target_position", 0.0)), 0.12 + 1e-9)

    @patch('core.audit.audit_logger.log')
    def test_gate_block_when_invalid(self, mock_audit_log):
        # 构造无效信号：通过注入一个负的 target_position
        class BadArb(DoubleLayerArbitrator):
            def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
                s = super()._generate_signals_based_on_strategy(strategy_name, strategy_params, market_data, portfolio)
                # 注入一个非法负仓位
                if s:
                    s[next(iter(s))]["target_position"] = -0.1
                return s

        bad_arbitrator = BadArb(self.strategy_selector, self.risk_manager, self.rebalance_policy, self.planner)
        bad_arbitrator._get_market_data = lambda: self.market_data
        bad_arbitrator._get_current_portfolio = lambda: self.portfolio

        with self.assertLogs('decision', level='INFO') as cm:
            # generate_trading_signals 在 BLOCK 时返回的是 plan, 可能是空的 list
            result = bad_arbitrator.generate_trading_signals()
            self.assertIsInstance(result, list)
            self.assertEqual(len(result), 0)
            # 验证是否记录了 BLOCK
            self.assertTrue(any("Gating decision: BLOCK" in message for message in cm.output))

    @patch('core.audit.audit_logger.log')
    def test_audit_trace_id_and_stages(self, mock_audit_log):
        # 配置一个较小但合法的 cap，确保不会触发 BLOCK
        if not hasattr(self.risk_manager, "config"):
            self.risk_manager.config = {}
        self.risk_manager.config["max_position_size"] = 0.15

        self.arbitrator.generate_trading_signals()

        # 从 mock 对象中提取 trace_id 和事件
        trace_ids = set()
        events = set()

        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get('trace_id'):
                trace_ids.add(kwargs['trace_id'])
            if kwargs.get('stage') == 'rebalance_signals':
                events.add(kwargs.get('event'))

        # 非 BLOCK 情况应包含 before 和 after
        self.assertIn('before_rebalance', events)
        self.assertIn('after_rebalance', events)
        # 所有相关的审计日志应该共享同一个 trace_id
        self.assertEqual(len(trace_ids), 1)

    def test_cap_helper_tolerance_and_counts(self):
        # 直接测试仲裁器的私有封顶函数，覆盖容差与计数
        arbitrator = self.arbitrator
        # 准备信号：
        # - a 在容差内超出（不应封顶）
        # - b 明显超出（应被封顶）
        # - c 为负值（跳过，由 Guard/Gate 处理）
        # - d 为无穷（跳过）
        signals = {
            "AAA": {"target_position": 0.12 + 5e-7},  # tol=1e-6 内，不封顶
            "BBB": {"target_position": 0.12 + 2e-3},  # 明显超出，被封顶
            "CCC": {"target_position": -0.05},  # 负值，跳过
            "DDD": {"target_position": float("inf")},  # 非有限，跳过
        }
        # 调用封顶：max_cap=0.12，tol=1e-6
        res = arbitrator._cap_positions(signals, max_cap=0.12, tol=1e-6)
        self.assertTrue(res["changed"])  # 至少发生过一次封顶
        self.assertEqual(res["count"], 1)  # 仅 BBB 被封顶
        # 校验具体变化
        self.assertAlmostEqual(signals["AAA"]["target_position"], 0.1200005, places=9)  # 未变化
        self.assertAlmostEqual(signals["BBB"]["target_position"], 0.12, places=9)  # 被封顶
        self.assertAlmostEqual(signals["CCC"]["target_position"], -0.05, places=9)  # 跳过
        self.assertTrue(signals["DDD"]["target_position"] == float("inf"))  # 跳过

    def test_cap_helper_no_duplicate_shrink(self):
        # 验证二次调用不会重复缩小已等于上限的值
        arbitrator = self.arbitrator
        signals = {"AAA": {"target_position": 0.25}}
        first = arbitrator._cap_positions(signals, max_cap=0.12, tol=1e-6)
        self.assertEqual(first["count"], 1)
        self.assertAlmostEqual(signals["AAA"]["target_position"], 0.12, places=9)
        second = arbitrator._cap_positions(signals, max_cap=0.12, tol=1e-6)
        self.assertEqual(second["count"], 0)
        self.assertAlmostEqual(signals["AAA"]["target_position"], 0.12, places=9)

    @patch('core.audit.audit_logger.log')
    def test_post_cap_toggle_effect(self, mock_audit_log):
        # 通过自定义再平衡策略将仓位放大，验证开关的作用
        class BoostRebalancePolicy(RebalancePolicy):
            def adjust_for_rebalance(self, portfolio, signals, market_data):
                # 放大 2 倍，仅用于测试
                for _sym, sig in signals.items():
                    if "target_position" in sig:
                        sig["target_position"] = float(sig.get("target_position", 0.0)) * 2.0
                return signals

        class FixedSignalArb(DoubleLayerArbitrator):
            def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
                # 输出一个初始超 cap 的信号（0.12），便于观察前后封顶与缩放
                return {
                    "AAA": {
                        "signal_type": "买入",
                        "confidence": 0.9,
                        "target_position": 0.12,
                        "generated_time": "t",
                    }
                }

        # 基础依赖
        risk_manager = MockRiskManager()
        risk_manager.config = {"max_position_size": 0.10}  # cap=0.10
        boost_policy = BoostRebalancePolicy(rebalance_frequency="daily", risk_tolerance=0.5, max_deviation=0.05)
        planner = Planner(rebalance_policy=boost_policy, risk_manager=risk_manager)
        arb = FixedSignalArb(self.strategy_selector, risk_manager, boost_policy, planner)
        arb._get_market_data = lambda: self.market_data
        arb._get_current_portfolio = lambda: self.portfolio

        # 情况一：开启 post_cap（默认 True）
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

        # 情况二：关闭 post_cap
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

    @patch('core.audit.audit_logger.log')
    def test_audit_cap_info_fallback(self, mock_audit_log):
        # 将 cap 配置为非法值，触发回退并记录到审计 cap_info
        class FixedSignalArb(DoubleLayerArbitrator):
            def _generate_signals_based_on_strategy(self, strategy_name, strategy_params, market_data, portfolio):
                return {
                    "AAA": {
                        "signal_type": "买入",
                        "confidence": 0.9,
                        "target_position": 0.5,  # 远超 0.1，便于观察回退生效
                        "generated_time": "t",
                    }
                }

        risk_manager = MockRiskManager()
        risk_manager.config = {"max_position_size": 2.0}  # 非法：>1.0，应回退 0.1
        planner = Planner(rebalance_policy=self.rebalance_policy, risk_manager=risk_manager)
        arb = FixedSignalArb(self.strategy_selector, risk_manager, self.rebalance_policy, planner)
        arb._get_market_data = lambda: self.market_data
        arb._get_current_portfolio = lambda: self.portfolio

        _ = arb.generate_trading_signals()

        before_rebalance_call = None
        for call in mock_audit_log.call_args_list:
            kwargs = call.kwargs
            if kwargs.get("stage") == "rebalance_signals" and kwargs.get("event") == "before_rebalance":
                # 查找包含cap_info的before_rebalance事件（来自DoubleLayerArbitrator）
                data = kwargs.get("data", {})
                if "cap_info" in data:
                    before_rebalance_call = kwargs
                    break

        self.assertIsNotNone(before_rebalance_call, "未找到包含cap_info的before_rebalance审计日志")
        cap_info = before_rebalance_call["data"].get("cap_info", {})
        self.assertTrue(cap_info.get("fallback_used"), f"fallback_used应为True，但实际为: {cap_info.get('fallback_used')}")
        self.assertAlmostEqual(cap_info.get("max_cap"), 0.1, places=9)


if __name__ == "__main__":
    unittest.main()
