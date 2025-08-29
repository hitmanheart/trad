import os
import sys

# 将项目根目录添加到 sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

import json
import shutil
import tempfile
import unittest

from unittest.mock import MagicMock

from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster
from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.evaluation.optimization_loop import OptimizationLoop


class TestOptimizationIntegration(unittest.TestCase):
    def setUp(self):
        # 创建临时目录
        self.temp_dir = tempfile.mkdtemp()
        self.logs_dir = os.path.join(self.temp_dir, "logs")
        self.config_dir = os.path.join(self.temp_dir, "config")
        os.makedirs(self.logs_dir)
        os.makedirs(self.config_dir)

        # 创建模拟的调整规则文件
        self.rules_file_path = os.path.join(self.config_dir, "adjustment_rules.json")
        self.gating_rules_path = os.path.join(self.config_dir, "gating_rules.json")

        self._setup_rebalance_test_files()
        self._setup_default_gating_rules()

        # 初始化组件
        self.feedback_analyzer = FeedbackAnalyzer(log_dir=self.logs_dir)

        # Mock 依赖项
        mock_market_judge = MagicMock()
        mock_evaluator = MagicMock()
        mock_risk_manager = MagicMock()

        self.parameter_adjuster = DynamicParameterAdjuster(
            market_judge=mock_market_judge,
            evaluator=mock_evaluator,
            strategy_config={},
            risk_manager=mock_risk_manager,
            adjustment_rules_path=self.rules_file_path,
            gating_rules_path=self.gating_rules_path,
        )

        self.optimization_loop = OptimizationLoop(
            feedback_analyzer=self.feedback_analyzer,
            parameter_adjuster=self.parameter_adjuster,
        )

    def tearDown(self):
        # 清理临时目录
        shutil.rmtree(self.temp_dir)

    def _setup_rebalance_test_files(self):
        # 创建模拟的审计日志文件 (for rebalance)
        log_file_path = os.path.join(self.logs_dir, "audit_rebalance_20240101.jsonl")
        log_content = {
            "trace_id": "trace_rebalance",
            "stage": "rebalance_signals",
            "event": "after_rebalance",
            "data": {
                "scaling_factor": 1.5,  # > 1, 表示 "over_reacting"
                "portfolio_value_before": 100000,
                "portfolio_value_after": 100500,
            },
        }
        with open(log_file_path, "w") as f:
            f.write(json.dumps(log_content) + "\n")

        # 创建模拟的调整规则文件
        rules_content = {
            "trend_up_aggressive": {
                "market_state": "trend_up",
                "confidence_threshold": 0.75,
                "parameter_adjustments": {"short_window": 10, "long_window": 20},
            }
        }
        with open(self.rules_file_path, "w") as f:
            json.dump(rules_content, f, indent=4)

    def _setup_default_gating_rules(self):
        """创建默认的门控规则文件"""
        gating_rules_content = [
            {"id": "GATE_GROSS_EXPOSURE_LIMIT", "value": 1.0, "description": "总风险敞口上限", "adjustable": True},
            {
                "id": "GATE_WARN_FREQUENCY_THRESHOLD",
                "value": 0.3,
                "description": "警告频率阈值，超过此值将触发调整",
                "adjustable": False,
            },
        ]
        with open(self.gating_rules_path, "w") as f:
            json.dump(gating_rules_content, f, indent=4)

    def _setup_gating_test_files(self, warn_frequency):
        # 清理旧日志
        for f in os.listdir(self.logs_dir):
            os.remove(os.path.join(self.logs_dir, f))

        # 创建模拟的审计日志文件 (for gating)
        log_file_path = os.path.join(self.logs_dir, "audit_gating_20240102.jsonl")

        # 生成10个决策，根据 warn_frequency 决定 WARN 的数量
        warn_count = int(10 * warn_frequency)
        pass_count = 10 - warn_count

        logs = []
        for i in range(warn_count):
            logs.append(
                {
                    "trace_id": f"trace_gating_{i}",
                    "stage": "gate_decision",
                    "event": "decision",
                    "data": {"decision": "WARN"},
                }
            )
        for i in range(pass_count):
            logs.append(
                {
                    "trace_id": f"trace_gating_warn_{i}",
                    "stage": "gate_decision",
                    "event": "decision",
                    "data": {"decision": "PASS"},
                }
            )

        with open(log_file_path, "w") as f:
            for log in logs:
                f.write(json.dumps(log) + "\n")

        # 创建模拟的门控规则文件
        gating_rules_content = [
            {"id": "GATE_GROSS_EXPOSURE_LIMIT", "value": 1.0, "description": "总风险敞口上限", "adjustable": True},
            {
                "id": "GATE_WARN_FREQUENCY_THRESHOLD",
                "value": 0.3,
                "description": "警告频率阈值，超过此值将触发调整",
                "adjustable": False,
            },
        ]
        with open(self.gating_rules_path, "w") as f:
            json.dump(gating_rules_content, f, indent=4)

    def test_rebalance_feedback_adjusts_rules(self):
        # 运行优化循环
        self.optimization_loop.run_cycle()

        # 验证规则文件是否被修改
        with open(self.rules_file_path) as f:
            updated_rules = json.load(f)

        # 根据日志中的 scaling_factor > 1，趋势应为 'over_reacting'
        # 这会导致窗口大小增加 10%
        expected_short_window = 11  # 10 * 1.1
        expected_long_window = 22  # 20 * 1.1

        actual_adjustments = updated_rules["trend_up_aggressive"]["parameter_adjustments"]

        self.assertEqual(actual_adjustments["short_window"], expected_short_window)
        self.assertEqual(actual_adjustments["long_window"], expected_long_window)

    def test_gating_feedback_adjusts_rules_when_warn_is_high(self):
        # 场景：WARN 频率很高 (50%)，超过阈值 (30%)
        self._setup_gating_test_files(warn_frequency=0.5)

        # 运行优化循环
        self.optimization_loop.run_cycle()

        # 验证门控规则文件是否被修改
        with open(self.gating_rules_path) as f:
            updated_rules_list = json.load(f)

        updated_rules = {rule["id"]: rule for rule in updated_rules_list}

        # 检查 GATE_GROSS_EXPOSURE_LIMIT 是否被收紧
        original_value = 1.0
        expected_value = original_value * 0.98  # 收紧 2%

        self.assertAlmostEqual(updated_rules["GATE_GROSS_EXPOSURE_LIMIT"]["value"], expected_value, places=4)

    def test_gating_feedback_does_not_adjust_when_warn_is_low(self):
        # 场景：WARN 频率很低 (10%)，未超过阈值 (30%)
        self._setup_gating_test_files(warn_frequency=0.1)

        # 运行优化循环
        self.optimization_loop.run_cycle()

        # 验证门控规则文件是否被修改
        with open(self.gating_rules_path) as f:
            updated_rules_list = json.load(f)

        updated_rules = {rule["id"]: rule for rule in updated_rules_list}

        # 检查 GATE_GROSS_EXPOSURE_LIMIT 是否保持不变
        original_value = 1.0
        self.assertAlmostEqual(updated_rules["GATE_GROSS_EXPOSURE_LIMIT"]["value"], original_value, places=4)


if __name__ == "__main__":
    unittest.main()
