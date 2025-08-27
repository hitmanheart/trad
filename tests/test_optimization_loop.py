# g:\gp\trad\tests\test_optimization_loop.py

import unittest
import json
import os
import shutil
from unittest.mock import MagicMock, patch

from core.evaluation.feedback_analyzer import FeedbackAnalyzer
from core.evaluation.dynamic_parameter_adjuster import DynamicParameterAdjuster
from core.evaluation.optimization_loop import OptimizationLoop

class TestOptimizationLoop(unittest.TestCase):

    def setUp(self):
        """测试前的准备工作"""
        # 创建一个临时的测试目录
        self.test_dir = "temp_test_logs"
        os.makedirs(self.test_dir, exist_ok=True)
        self.log_file_path = os.path.join(self.test_dir, "audit_20230101.jsonl")

        self.create_mock_log_file()

        # 实例化核心组件
        self.feedback_analyzer = FeedbackAnalyzer(log_dir=self.test_dir)
        # Mock 依赖项
        mock_market_judge = MagicMock()
        mock_evaluator = MagicMock()
        mock_risk_manager = MagicMock()
        
        self.parameter_adjuster = DynamicParameterAdjuster(
            market_judge=mock_market_judge,
            evaluator=mock_evaluator,
            strategy_config={"initial_param": 1.0},
            risk_manager=mock_risk_manager
        )

        self.optimization_loop = OptimizationLoop(
            feedback_analyzer=self.feedback_analyzer,
            parameter_adjuster=self.parameter_adjuster
        )

    def tearDown(self):
        """测试后的清理工作"""
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir)

    def create_mock_log_file(self):
        """创建一个模拟的审计日志文件，其中包含过度反应的证据"""
        mock_logs = [
            {
                "timestamp": "2023-01-01T10:00:00Z",
                "trace_id": "trace-001",
                "stage": "rebalance_signals",
                "event": "after_rebalance",
                "data": {
                    "total_target_position": 150, 
                    "scaling_factor": 1.5
                }
            },
            {
                "timestamp": "2023-01-01T11:00:00Z",
                "trace_id": "trace-001",
                "stage": "gating_decision",
                "details": {"decision": "PASS", "source": "GatingNetwork"}
            },
            {
                "timestamp": "2023-01-02T10:00:00Z",
                "trace_id": "trace-002",
                "stage": "rebalance_signals",
                "event": "after_rebalance",
                "data": {
                    "total_target_position": 120, 
                    "scaling_factor": 1.5
                }
            },
            {
                "timestamp": "2023-01-02T11:00:00Z",
                "trace_id": "trace-002",
                "stage": "gating_decision",
                "details": {"decision": "PASS", "source": "GatingNetwork"}
            }
        ]
        # Create another log file for a different date to ensure the loader works correctly
        log_file_path_2 = os.path.join(self.test_dir, "audit_20230102.jsonl")
        with open(self.log_file_path, "w") as f:
            f.write(json.dumps(mock_logs[0]) + "\n")
            f.write(json.dumps(mock_logs[1]) + "\n")
        with open(log_file_path_2, "w") as f:
            f.write(json.dumps(mock_logs[2]) + "\n")
            f.write(json.dumps(mock_logs[3]) + "\n")

    def test_run_cycle_extracts_insights_and_updates_adjuster(self):
        """测试 optimization_loop 是否能成功运行、提取见解并调用参数调整器"""
        # 使用 patch 来监视 incorporate_feedback 方法是否被调用
        with patch.object(self.parameter_adjuster, 'incorporate_feedback', wraps=self.parameter_adjuster.incorporate_feedback) as mock_incorporate_feedback:
            # 执行优化循环
            self.optimization_loop.run_cycle()

            # 1. 验证 incorporate_feedback 是否被调用
            mock_incorporate_feedback.assert_called_once()

            # 2. 验证传递给它的见解是否正确
            # a. 从调用中获取参数
            args, _ = mock_incorporate_feedback.call_args
            insights = args[0]
            
            # b. 检查见解的内容
            self.assertIn("rebalance_feedback", insights)
            rebalance_feedback = insights["rebalance_feedback"]
            
            self.assertAlmostEqual(rebalance_feedback.get("average_scaling_factor"), 1.5)
            self.assertEqual(rebalance_feedback.get("trend"), "over_reacting")

if __name__ == '__main__':
    unittest.main()