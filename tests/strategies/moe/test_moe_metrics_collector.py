"""
MoE指标采集器测试用�?
测试MoE性能指标的采集、存储和分析功能
"""

import json
import time
import unittest
from datetime import datetime
from unittest.mock import patch

import pandas as pd

from strategies.moe.moe_metrics_collector import (
    MoEMetrics,
    MoEMetricsCollector,
    get_moe_metrics_collector,
    reset_moe_metrics_collector,
)


class TestMoEMetricsCollector(unittest.TestCase):
    """MoE指标采集器测试类"""
    
    def setUp(self):
        """测试前准�?""
        # 重置全局采集�?        reset_moe_metrics_collector()
        
        # 测试配置
        self.test_config = {
            "buffer_size": 100,
            "flush_interval_seconds": 60,
            "enable_real_time_analysis": True
        }
        
        # 创建测试采集�?        self.collector = MoEMetricsCollector(self.test_config)
        
        # 测试数据
        self.test_trace_id = "test-trace-123"
        self.test_stocks = ["000001", "000002", "600000"]
        self.test_expert_predictions = {
            "stable": 0.7,
            "trend": 0.6,
            "opportunistic": 0.8
        }
    
    def tearDown(self):
        """测试后清�?""
        reset_moe_metrics_collector()
    
    def test_metrics_initialization(self):
        """测试指标数据结构初始�?""
        metrics = MoEMetrics(
            timestamp=datetime.now(),
            trace_id=self.test_trace_id,
            selected_stocks=self.test_stocks,
            response_time_ms=150.5,
            expert_predictions=self.test_expert_predictions,
            consensus_score=0.75,
            moe_mode_used="full_moe"
        )
        
        self.assertEqual(metrics.trace_id, self.test_trace_id)
        self.assertEqual(metrics.selected_stocks, self.test_stocks)
        self.assertEqual(metrics.response_time_ms, 150.5)
        self.assertEqual(metrics.consensus_score, 0.75)
        self.assertEqual(metrics.moe_mode_used, "full_moe")
        self.assertIsInstance(metrics.expert_predictions, dict)
        self.assertIsInstance(metrics.error_details, list)
    
    def test_collector_initialization(self):
        """测试采集器初始化"""
        collector = MoEMetricsCollector(self.test_config)
        
        self.assertEqual(collector.buffer_size, 100)
        self.assertEqual(collector.flush_interval_seconds, 60)
        self.assertTrue(collector.enable_real_time_analysis)
        self.assertEqual(len(collector._metrics_buffer), 0)
    
    def test_record_selection_lifecycle(self):
        """测试完整的选股记录生命周期"""
        # 开始记�?        context = self.collector.record_selection_start(self.test_trace_id)
        
        self.assertEqual(context["trace_id"], self.test_trace_id)
        self.assertIn("start_time", context)
        self.assertIn("start_timestamp", context)
        
        # 模拟一些处理时�?        time.sleep(0.01)
        
        # 完成记录
        self.collector.record_selection_complete(
            context=context,
            selected_stocks=self.test_stocks,
            expert_predictions=self.test_expert_predictions,
            moe_mode="full_moe",
            consensus_score=0.75,
            diversity_score=0.65,
            fallback_triggered=False
        )
        
        # 验证指标已记�?        self.assertEqual(len(self.collector._metrics_buffer), 1)
        
        metrics = self.collector._metrics_buffer[0]
        self.assertEqual(metrics.trace_id, self.test_trace_id)
        self.assertEqual(metrics.selected_stocks, self.test_stocks)
        self.assertEqual(metrics.expert_predictions, self.test_expert_predictions)
        self.assertEqual(metrics.moe_mode_used, "full_moe")
        self.assertEqual(metrics.consensus_score, 0.75)
        self.assertEqual(metrics.diversity_score, 0.65)
        self.assertFalse(metrics.fallback_triggered)
        self.assertGreater(metrics.response_time_ms, 0)
    
    def test_record_performance_feedback(self):
        """测试性能反馈记录"""
        # 先记录一个选股决策
        context = self.collector.record_selection_start(self.test_trace_id)
        self.collector.record_selection_complete(
            context=context,
            selected_stocks=self.test_stocks,
            expert_predictions=self.test_expert_predictions,
            moe_mode="full_moe"
        )
        
        # 记录性能反馈
        self.collector.record_performance_feedback(
            trace_id=self.test_trace_id,
            actual_performance=0.15,
            accuracy_score=0.85
        )
        
        # 验证反馈已更�?        metrics = self.collector._metrics_buffer[0]
        self.assertEqual(metrics.actual_performance, 0.15)
        self.assertEqual(metrics.accuracy_score, 0.85)
    
    def test_get_recent_metrics(self):
        """测试获取最近指标数�?""
        # 添加一些测试数�?        for i in range(5):
            context = self.collector.record_selection_start(f"trace-{i}")
            self.collector.record_selection_complete(
                context=context,
                selected_stocks=[f"00000{i}"],
                expert_predictions={"stable": 0.6 + i * 0.1},
                moe_mode="full_moe",
                consensus_score=0.7 + i * 0.05
            )
        
        # 获取最�?4小时的数�?        df = self.collector.get_recent_metrics(hours=24)
        
        self.assertEqual(len(df), 5)
        self.assertIn("trace_id", df.columns)
        self.assertIn("response_time_ms", df.columns)
        self.assertIn("consensus_score", df.columns)
        self.assertIn("moe_mode_used", df.columns)
    
    def test_get_performance_summary(self):
        """测试性能摘要统计"""
        # 添加测试数据
        for i in range(3):
            context = self.collector.record_selection_start(f"trace-{i}")
            self.collector.record_selection_complete(
                context=context,
                selected_stocks=[f"00000{i}"],
                expert_predictions={"stable": 0.6},
                moe_mode="full_moe",
                consensus_score=0.7,
                error_details=["error"] if i == 2 else []
            )
            
            # 添加性能反馈
            self.collector.record_performance_feedback(
                trace_id=f"trace-{i}",
                actual_performance=0.1 + i * 0.05,
                accuracy_score=0.8 + i * 0.05
            )
        
        # 获取性能摘要
        summary = self.collector.get_performance_summary(hours=24)
        
        self.assertEqual(summary["total_requests"], 3)
        self.assertGreater(summary["avg_response_time_ms"], 0)
        self.assertAlmostEqual(summary["avg_accuracy_score"], 0.85, places=2)
        self.assertAlmostEqual(summary["avg_consensus_score"], 0.7, places=2)
        self.assertAlmostEqual(summary["error_rate"], 1/3, places=2)
        self.assertEqual(summary["fallback_rate"], 0.0)
        self.assertIn("full_moe", summary["mode_distribution"])
    
    def test_compare_with_baseline(self):
        """测试与基线指标对�?""
        # 创建当前数据
        context = self.collector.record_selection_start("current-trace")
        self.collector.record_selection_complete(
            context=context,
            selected_stocks=["000001"],
            expert_predictions={"stable": 0.7},
            moe_mode="full_moe",
            consensus_score=0.8
        )
        self.collector.record_performance_feedback(
            trace_id="current-trace",
            actual_performance=0.12,
            accuracy_score=0.85
        )
        
        # 创建基线数据
        baseline_data = {
            "response_time_ms": [200.0, 180.0, 220.0],
            "accuracy": [0.75, 0.80, 0.78],
            "error_count": [0, 1, 0],
            "consensus_score": [0.65, 0.70, 0.68]
        }
        baseline_df = pd.DataFrame(baseline_data)
        
        # 进行对比
        comparison = self.collector.compare_with_baseline(baseline_df, current_hours=24)
        
        self.assertIn("response_time", comparison)
        self.assertIn("accuracy", comparison)
        self.assertIn("error_rate", comparison)
        self.assertIn("consensus_score", comparison)
        
        # 验证对比结果结构
        for metric in ["response_time", "accuracy", "error_rate", "consensus_score"]:
            self.assertIn("current", comparison[metric])
            self.assertIn("baseline", comparison[metric])
    
    def test_buffer_size_limit(self):
        """测试缓冲区大小限�?""
        # 设置小缓冲区
        small_collector = MoEMetricsCollector({"buffer_size": 3})
        
        # 添加超过缓冲区大小的数据
        for i in range(5):
            context = small_collector.record_selection_start(f"trace-{i}")
            small_collector.record_selection_complete(
                context=context,
                selected_stocks=[f"00000{i}"],
                expert_predictions={"stable": 0.6},
                moe_mode="full_moe"
            )
        
        # 验证缓冲区大小限�?        self.assertEqual(len(small_collector._metrics_buffer), 3)
        
        # 验证保留的是最新的数据
        trace_ids = [m.trace_id for m in small_collector._metrics_buffer]
        self.assertIn("trace-2", trace_ids)
        self.assertIn("trace-3", trace_ids)
        self.assertIn("trace-4", trace_ids)
        self.assertNotIn("trace-0", trace_ids)
        self.assertNotIn("trace-1", trace_ids)
    
    def test_export_metrics(self):
        """测试指标数据导出"""
        # 添加测试数据
        context = self.collector.record_selection_start(self.test_trace_id)
        self.collector.record_selection_complete(
            context=context,
            selected_stocks=self.test_stocks,
            expert_predictions=self.test_expert_predictions,
            moe_mode="full_moe",
            consensus_score=0.75
        )
        
        # 测试JSON导出
        json_export = self.collector.export_metrics(hours=24, format="json")
        self.assertIsInstance(json_export, str)
        
        # 验证JSON格式
        data = json.loads(json_export)
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["trace_id"], self.test_trace_id)
        
        # 测试CSV导出
        csv_export = self.collector.export_metrics(hours=24, format="csv")
        self.assertIsInstance(csv_export, str)
        self.assertIn("trace_id", csv_export)
        self.assertIn(self.test_trace_id, csv_export)
    
    def test_global_collector_singleton(self):
        """测试全局采集器单例模�?""
        collector1 = get_moe_metrics_collector()
        collector2 = get_moe_metrics_collector()
        
        # 验证是同一个实�?        self.assertIs(collector1, collector2)
        
        # 重置后应该是新实�?        reset_moe_metrics_collector()
        collector3 = get_moe_metrics_collector()
        self.assertIsNot(collector1, collector3)
    
    def test_error_handling(self):
        """测试错误处理"""
        # 测试记录错误详情
        context = self.collector.record_selection_start(self.test_trace_id)
        error_details = ["Connection timeout", "Model prediction failed"]
        
        self.collector.record_selection_complete(
            context=context,
            selected_stocks=[],
            expert_predictions={},
            moe_mode="error",
            fallback_triggered=True,
            error_details=error_details
        )
        
        metrics = self.collector._metrics_buffer[0]
        self.assertEqual(metrics.error_count, 2)
        self.assertEqual(metrics.error_details, error_details)
        self.assertTrue(metrics.fallback_triggered)
        self.assertEqual(metrics.moe_mode_used, "error")
    
    @patch('strategies.moe.moe_metrics_collector.logger')
    def test_logging(self, mock_logger):
        """测试日志记录"""
        # 创建采集器（应该记录初始化日志）
        MoEMetricsCollector(self.test_config)
        
        # 验证初始化日�?        mock_logger.info.assert_called()
        
        # 记录选股指标（应该记录调试日志）
        context = self.collector.record_selection_start(self.test_trace_id)
        self.collector.record_selection_complete(
            context=context,
            selected_stocks=self.test_stocks,
            expert_predictions=self.test_expert_predictions,
            moe_mode="full_moe"
        )
        
        # 验证调试日志
        mock_logger.debug.assert_called()


if __name__ == "__main__":
    unittest.main()
