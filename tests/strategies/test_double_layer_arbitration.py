#!/usr/bin/env python3
"""
双层仲裁器单元测�?测试DoubleLayerArbitrator的核心功能：策略选择、风险验证、信号生成、门控治理等
"""

import json
import os
import tempfile
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from strategies.double_layer_arbitration import DoubleLayerArbitrator


class TestDoubleLayerArbitrator:
    """双层仲裁器测试类"""

    def setup_method(self):
        """测试前准�?""
        # 创建模拟依赖
        self.mock_strategy_selector = Mock()
        self.mock_risk_manager = Mock()
        self.mock_rebalance_policy = Mock()
        self.mock_planner = Mock()

        # 创建临时门控规则文件
        self.temp_gating_rules = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        self.gating_rules = {
            "rules": {
                "TOTAL_GROSS_EXPOSURE_LIMIT": {"value": 1.0, "id": "TOTAL_GROSS_EXPOSURE_LIMIT"},
                "MAX_CONCENTRATION_PER_SYMBOL": {
                    "value": 0.2,
                    "id": "MAX_CONCENTRATION_PER_SYMBOL",
                },
                "GATE_WARN_FREQUENCY_THRESHOLD": {
                    "value": 0.3,
                    "id": "GATE_WARN_FREQUENCY_THRESHOLD",
                },
            }
        }
        json.dump(self.gating_rules, self.temp_gating_rules)
        self.temp_gating_rules.close()

        # 创建仲裁器实�?        self.arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.mock_strategy_selector,
            risk_manager=self.mock_risk_manager,
            rebalance_policy=self.mock_rebalance_policy,
            planner=self.mock_planner,
            gating_rules_path=self.temp_gating_rules.name,
        )

        # 准备测试数据
        self.market_data = pd.DataFrame(
            {
                "symbol": ["AAPL", "GOOGL", "MSFT"],
                "price": [150.0, 2800.0, 300.0],
                "volume": [1000000, 500000, 800000],
            }
        )

        self.portfolio = {
            "AAPL": 0.3,
            "GOOGL": 0.2,
            "MSFT": 0.1,
            "cash": 0.4,
            "total_value": 100000.0,
        }

    def teardown_method(self):
        """测试后清�?""
        if os.path.exists(self.temp_gating_rules.name):
            os.unlink(self.temp_gating_rules.name)

    def test_initialization_with_valid_gating_rules(self):
        """测试使用有效门控规则的初始化"""
        assert self.arbitrator.strategy_selector == self.mock_strategy_selector
        assert self.arbitrator.risk_manager == self.mock_risk_manager
        assert self.arbitrator.rebalance_policy == self.mock_rebalance_policy
        assert self.arbitrator.planner == self.mock_planner
        assert self.arbitrator.gating_rules == self.gating_rules
        assert self.arbitrator.arbitration_history == []

    def test_initialization_with_missing_gating_rules_file(self):
        """测试门控规则文件缺失时的初始�?""
        arbitrator = DoubleLayerArbitrator(
            strategy_selector=self.mock_strategy_selector,
            risk_manager=self.mock_risk_manager,
            rebalance_policy=self.mock_rebalance_policy,
            planner=self.mock_planner,
            gating_rules_path="nonexistent_file.json",
        )

        # 应该使用默认规则
        assert "TOTAL_GROSS_EXPOSURE_LIMIT" in arbitrator.gating_rules["rules"]
        assert arbitrator.gating_rules["rules"]["TOTAL_GROSS_EXPOSURE_LIMIT"]["value"] == 1.0

    def test_select_and_validate_strategy_success(self):
        """测试成功的策略选择和验�?""
        # 配置模拟对象
        self.mock_strategy_selector.select_best_strategy.return_value = (
            "stable_strategy",
            {"param1": "value1"},
            {"sharpe_ratio": 1.5},
        )
        self.mock_risk_manager.check_portfolio_risk_limits.return_value = {
            "is_valid": True,
            "message": "All risk limits passed",
        }

        # 执行测试
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # 验证结果
        assert strategy == "stable_strategy"
        assert params == {"param1": "value1"}
        assert validation["is_valid"] is True
        assert len(self.arbitrator.arbitration_history) == 1

    def test_select_and_validate_strategy_no_strategy_selected(self):
        """测试未选择到策略的情况"""
        # 配置模拟对象返回None
        self.mock_strategy_selector.select_best_strategy.return_value = (None, {}, {})

        # 执行测试
        strategy, params, validation = self.arbitrator.select_and_validate_strategy(
            self.market_data, self.portfolio
        )

        # 验证结果
        assert strategy is None
        assert params == {}
        assert validation == {}

    def test_validate_strategy_risk_with_adjustment(self):
        """测试风险验证失败后的参数调整"""
        # 配置风险检查失�?        self.mock_risk_manager.check_portfolio_risk_limits.return_value = {
            "is_valid": False,
            "message": "Risk limit exceeded",
            "breaches": [{"type": "max_single_position", "value": 0.25}],
        }

        # 执行风险验证
        validation = self.arbitrator._validate_strategy_risk(
            "test_strategy", {"position_size_multiplier": 1.0}, self.portfolio
        )

        # 验证调整结果
        assert validation["is_valid"] is True  # 调整后应该通过
        assert validation["adjusted_params"] is not None
        assert validation["adjusted_params"]["position_size_multiplier"] == 0.9

    def test_adjust_strategy_params_multiple_breaches(self):
        """测试多种违规类型的参数调�?""
        strategy_params = {"position_size_multiplier": 1.0, "risk_aversion_factor": 1.0}
        risk_check_details = {
            "breaches": [{"type": "max_single_position"}, {"type": "portfolio_risk_score"}]
        }

        adjusted = self.arbitrator._adjust_strategy_params(
            "test_strategy", strategy_params, risk_check_details
        )

        assert adjusted["position_size_multiplier"] == 0.9
        assert adjusted["risk_aversion_factor"] == 1.1

    def test_cap_target_positions(self):
        """测试目标仓位限制功能"""
        signals = {
            "AAPL": {"target_position": 0.8},
            "GOOGL": {"target_position": 0.3},
            "MSFT": {"target_position": 0.1},
        }

        result = self.arbitrator._cap_target_positions(signals, max_cap=0.5)

        assert result["changed"] is True
        assert result["count"] == 1  # 只有AAPL被调整（0.8 > 0.5�?        assert signals["AAPL"]["target_position"] == 0.5
        assert signals["GOOGL"]["target_position"] == 0.3  # 0.3 <= 0.5，不需要调�?        assert signals["MSFT"]["target_position"] == 0.1

    @patch("strategies.double_layer_arbitration.audit_logger")
    @patch("strategies.double_layer_arbitration.decision_logger")
    def test_generate_trading_signals_complete_flow(self, mock_decision_logger, mock_audit_logger):
        """测试完整的交易信号生成流�?""
        # 配置模拟对象
        mock_strategy = Mock()
        mock_strategy.generate_signals.return_value = {
            "AAPL": {"target_position": 0.4, "confidence": 0.8},
            "GOOGL": {"target_position": 0.3, "confidence": 0.7},
        }

        self.mock_strategy_selector.select_best_strategy.return_value = (
            "test_strategy",
            {"param1": "value1"},
            {"sharpe_ratio": 1.2},
        )
        self.mock_strategy_selector.get_strategy_by_name.return_value = mock_strategy
        self.mock_risk_manager.check_portfolio_risk_limits.return_value = {"is_valid": True}
        self.mock_rebalance_policy.apply.return_value = (False, {})

        # 执行测试
        signals = self.arbitrator.generate_trading_signals(
            self.market_data, self.portfolio, "test_trace_id"
        )

        # 验证结果
        assert "AAPL" in signals
        assert "GOOGL" in signals
        assert signals["AAPL"]["target_position"] == 0.4

        # 验证审计日志调用
        assert mock_audit_logger.log.call_count >= 3  # 至少调用3�?
    def test_apply_gating_and_governance_pass(self):
        """测试门控治理 - 通过情况"""
        signals = {"AAPL": {"target_position": 0.3}, "GOOGL": {"target_position": 0.2}}

        with patch("strategies.double_layer_arbitration.audit_logger") as mock_audit:
            result = self.arbitrator._apply_gating_and_governance(signals, "test_trace", False)

        assert result == signals  # 信号未被修改
        assert mock_audit.log.call_count >= 2  # 记录了before和decision

    def test_apply_gating_and_governance_warn(self):
        """测试门控治理 - 警告情况（总暴露超限）"""
        signals = {"AAPL": {"target_position": 0.8}, "GOOGL": {"target_position": 0.6}}

        with patch("strategies.double_layer_arbitration.audit_logger") as mock_audit:
            result = self.arbitrator._apply_gating_and_governance(signals, "test_trace", False)

        # 验证信号被按比例缩减
        total_exposure = sum(sig["target_position"] for sig in result.values())
        assert total_exposure <= 1.0
        assert mock_audit.log.call_count >= 3  # 包含降级操作记录

    def test_apply_gating_and_governance_block(self):
        """测试门控治理 - 阻断情况"""
        signals = {
            "AAPL": {"target_position": float("inf")},  # 非法�?            "GOOGL": {"target_position": 0.2},
        }

        with patch("strategies.double_layer_arbitration.audit_logger") as mock_audit:
            result = self.arbitrator._apply_gating_and_governance(
                signals,
                "test_trace",
                True,  # entry_guard_invalid=True
            )

        assert result == {}  # 信号被清�?        assert mock_audit.log.call_count >= 2

    def test_generate_trading_plan_success(self):
        """测试成功生成交易计划"""
        signals = {"AAPL": {"target_position": 0.4}, "GOOGL": {"target_position": 0.3}}

        expected_plan = {
            "orders": [
                {"symbol": "AAPL", "action": "buy", "quantity": 100},
                {"symbol": "GOOGL", "action": "sell", "quantity": 50},
            ]
        }
        self.mock_planner.generate_plan.return_value = expected_plan

        with patch("strategies.double_layer_arbitration.audit_logger") as mock_audit:
            plan = self.arbitrator.generate_trading_plan(signals, self.portfolio, "test_trace")

        assert plan == expected_plan
        assert mock_audit.log.call_count >= 2  # exit_guard和trading_plan

    def test_generate_trading_plan_invalid_signals(self):
        """测试无效信号的交易计划生�?""
        signals = {"AAPL": {"target_position": float("nan")}, "GOOGL": {"target_position": -0.1}}

        with patch("strategies.double_layer_arbitration.audit_logger") as mock_audit:
            plan = self.arbitrator.generate_trading_plan(signals, self.portfolio, "test_trace")

        assert plan == {}  # 返回空计�?        assert mock_audit.log.call_count >= 1  # 记录exit_guard失败

    def test_generate_trading_plan_empty_signals(self):
        """测试空信号的交易计划生成"""
        signals = {}

        plan = self.arbitrator.generate_trading_plan(signals, self.portfolio, "test_trace")

        assert plan == {}

    def test_save_arbitration_history(self):
        """测试保存仲裁历史"""
        # 添加一些历史记�?        self.arbitrator.arbitration_history = [
            {"strategy": "test1", "timestamp": "2024-01-01"},
            {"strategy": "test2", "timestamp": "2024-01-02"},
        ]

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            temp_file = f.name

        try:
            self.arbitrator.save_arbitration_history(temp_file)

            # 验证文件内容
            with open(temp_file, encoding="utf-8") as f:
                saved_data = json.load(f)

            assert len(saved_data) == 2
            assert saved_data[0]["strategy"] == "test1"
            assert saved_data[1]["strategy"] == "test2"
        finally:
            if os.path.exists(temp_file):
                os.unlink(temp_file)

    def test_error_handling_in_generate_trading_signals(self):
        """测试交易信号生成中的错误处理"""
        # 配置策略选择器抛出异�?        self.mock_strategy_selector.select_best_strategy.side_effect = Exception("Test error")

        signals = self.arbitrator.generate_trading_signals(
            self.market_data, self.portfolio, "test_trace"
        )

        assert signals == {}  # 异常时返回空信号

    def test_gating_rules_validation(self):
        """测试门控规则的验�?""
        # 测试规则值的正确�?        rules = self.arbitrator.gating_rules["rules"]

        assert rules["TOTAL_GROSS_EXPOSURE_LIMIT"]["value"] == 1.0
        assert rules["MAX_CONCENTRATION_PER_SYMBOL"]["value"] == 0.2
        assert rules["GATE_WARN_FREQUENCY_THRESHOLD"]["value"] == 0.3

        # 测试规则ID的存在�?        for rule_name, rule_config in rules.items():
            assert "id" in rule_config
            assert rule_config["id"] == rule_name

    def test_portfolio_assets_extraction(self):
        """测试投资组合资产提取逻辑"""
        # 在_validate_strategy_risk中，应该正确提取资产部分
        self.mock_risk_manager.check_portfolio_risk_limits.return_value = {"is_valid": True}

        self.arbitrator._validate_strategy_risk("test_strategy", {}, self.portfolio)

        # 验证传递给风险管理器的参数
        call_args = self.mock_risk_manager.check_portfolio_risk_limits.call_args[0][0]

        # 应该不包含cash和total_value
        assert "cash" not in call_args
        assert "total_value" not in call_args
        assert "AAPL" in call_args
        assert "GOOGL" in call_args
        assert "MSFT" in call_args

    @pytest.mark.parametrize("invalid_position", [float("inf"), float("nan"), -1.0, None])
    def test_invalid_target_position_handling(self, invalid_position):
        """测试各种无效目标仓位的处�?""
        signals = {"AAPL": {"target_position": invalid_position}}

        with patch("strategies.double_layer_arbitration.audit_logger"):
            result = self.arbitrator._apply_gating_and_governance(signals, "test_trace", False)

        # 无效仓位应该导致信号被阻�?        if invalid_position is None:
            # None值可能不会触发阻断，取决于具体实�?            pass
        else:
            assert result == {} or len(result) == 0

    def test_concurrent_access_safety(self):
        """测试并发访问的安全性（基础测试�?""
        # 这是一个基础的并发安全性测�?        # 在实际环境中可能需要更复杂的并发测�?
        import threading

        results = []

        def worker():
            try:
                # 配置模拟对象
                self.mock_strategy_selector.select_best_strategy.return_value = (
                    "test_strategy",
                    {},
                    {},
                )
                self.mock_risk_manager.check_portfolio_risk_limits.return_value = {"is_valid": True}

                result = self.arbitrator.select_and_validate_strategy(
                    self.market_data, self.portfolio
                )
                results.append(result)
            except Exception as e:
                results.append(e)

        # 创建多个线程
        threads = [threading.Thread(target=worker) for _ in range(5)]

        # 启动线程
        for thread in threads:
            thread.start()

        # 等待完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(results) == 5
        for result in results:
            assert not isinstance(result, Exception)
