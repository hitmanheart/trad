#!/usr/bin/env python3
"""
快速验证门控反馈修复效果
"""

import os
import sys

sys.path.insert(0, os.path.abspath("."))

import json
import tempfile

from unittest.mock import MagicMock

from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster
from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.evaluation.optimization_loop import OptimizationLoop


def test_gating_feedback_fix():
    """验证门控反馈修复是否有效"""

    print("开始测试门控反馈修复...")

    # 创建临时目录
    temp_dir = tempfile.mkdtemp()
    logs_dir = os.path.join(temp_dir, "logs")
    config_dir = os.path.join(temp_dir, "config")
    os.makedirs(logs_dir)
    os.makedirs(config_dir)

    try:
        # 创建门控规则文件
        gating_rules_path = os.path.join(config_dir, "gating_rules.json")
        gating_rules_content = [
            {"id": "GATE_GROSS_EXPOSURE_LIMIT", "value": 1.0, "description": "总风险敞口上限", "adjustable": True},
            {
                "id": "GATE_WARN_FREQUENCY_THRESHOLD",
                "value": 0.3,
                "description": "警告频率阈值，超过此值将触发调整",
                "adjustable": False,
            },
        ]
        with open(gating_rules_path, "w") as f:
            json.dump(gating_rules_content, f, indent=4)

        # 创建门控日志文件（50% WARN频率）
        log_file_path = os.path.join(logs_dir, "audit_gating_20240102.jsonl")
        logs = []
        # 5个WARN，5个PASS = 50% WARN频率
        for i in range(5):
            logs.append(
                {
                    "trace_id": f"trace_gating_{i}",
                    "stage": "gate_decision",
                    "event": "decision",
                    "data": {"decision": "WARN"},
                }
            )
        for i in range(5):
            logs.append(
                {
                    "trace_id": f"trace_gating_pass_{i}",
                    "stage": "gate_decision",
                    "event": "decision",
                    "data": {"decision": "PASS"},
                }
            )

        with open(log_file_path, "w") as f:
            for log in logs:
                f.write(json.dumps(log) + "\n")

        # 创建组件
        feedback_analyzer = FeedbackAnalyzer(log_dir=logs_dir)

        # Mock依赖项
        mock_market_judge = MagicMock()
        mock_evaluator = MagicMock()
        mock_risk_manager = MagicMock()

        parameter_adjuster = DynamicParameterAdjuster(
            market_judge=mock_market_judge,
            evaluator=mock_evaluator,
            strategy_config={},
            risk_manager=mock_risk_manager,
            adjustment_rules_path=None,
            gating_rules_path=gating_rules_path,
        )

        optimization_loop = OptimizationLoop(
            feedback_analyzer=feedback_analyzer,
            parameter_adjuster=parameter_adjuster,
        )

        print("运行优化循环...")
        optimization_loop.run_cycle()

        # 验证门控规则是否被修改
        with open(gating_rules_path) as f:
            updated_rules_list = json.load(f)

        updated_rules = {rule["id"]: rule for rule in updated_rules_list}

        # 检查GATE_GROSS_EXPOSURE_LIMIT是否被收紧
        original_value = 1.0
        expected_value = original_value * 0.98  # 收紧2%
        actual_value = updated_rules["GATE_GROSS_EXPOSURE_LIMIT"]["value"]

        print(f"原始值: {original_value}")
        print(f"期望值: {expected_value}")
        print(f"实际值: {actual_value}")

        if abs(actual_value - expected_value) < 0.0001:
            print("✅ 测试通过：门控反馈修复成功！")
            return True
        else:
            print("❌ 测试失败：门控规则没有被正确调整")
            return False

    finally:
        # 清理临时目录
        import shutil

        shutil.rmtree(temp_dir)


if __name__ == "__main__":
    success = test_gating_feedback_fix()
    if success:
        print("🎉 门控反馈问题已修复！")
    else:
        print("⚠️  门控反馈仍有问题需要进一步调试")
