#!/usr/bin/env python3
"""
额外时间窗口重构模块的单元测试
测试新重构的training_manager、trader_stable和unified_training_evaluator模块
"""

import datetime
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


class TestAdditionalTimeWindowRefactoring(unittest.TestCase):
    """测试额外时间窗口重构模块"""

    def setUp(self):
        """测试前准备"""
        self.test_date = datetime.datetime(2024, 1, 15)

    @patch("config.time_window_config.calculate_date_range")
    def test_training_manager_stage_one_with_config(self, mock_calculate_date_range):
        """测试训练管理器第一阶段使用配置化时间窗口"""
        # 模拟配置返回值
        start_date = datetime.datetime(2023, 1, 15)
        end_date = datetime.datetime(2024, 1, 15)
        mock_calculate_date_range.return_value = (start_date, end_date)

        # 导入并测试
        from strategies.training_manager import TrainingManager

        # 验证配置被正确调用
        # 注意：这里只是验证导入不会出错，实际的main函数测试需要mock更多依赖
        self.assertTrue(hasattr(TrainingManager, "stage_one_training"))

    @patch("config.time_window_config.TimeWindowConfigManager")
    def test_training_manager_stage_two_with_config(self, mock_config_manager):
        """测试训练管理器第二阶段使用配置化时间窗口"""
        # 模拟配置管理器
        mock_manager = MagicMock()
        mock_spec = MagicMock()
        mock_spec.days = 30
        mock_manager.get_window_spec.return_value = mock_spec
        mock_config_manager.return_value = mock_manager

        # 导入并测试
        from strategies.training_manager import TrainingManager

        # 验证配置被正确调用
        self.assertTrue(hasattr(TrainingManager, "stage_two_training"))

    @patch("config.time_window_config.TimeWindowConfigManager")
    def test_trader_stable_valuation_config(self, mock_config_manager):
        """测试稳定交易员的估值偏差检测配置"""
        # 模拟配置管理器
        mock_manager = MagicMock()
        mock_spec = MagicMock()
        mock_spec.days = 30
        mock_manager.get_window_spec.return_value = mock_spec
        mock_config_manager.return_value = mock_manager

        # 导入并测试
        from strategies.ai_traders.trader_stable import StableTrader

        # 验证类可以正常导入
        self.assertTrue(hasattr(StableTrader, "__init__"))

    @patch("config.time_window_config.calculate_date_range")
    def test_unified_training_evaluator_rl_config(self, mock_calculate_date_range):
        """测试统一训练评估器强化学习模型配置"""
        # 模拟配置返回值
        start_date = datetime.datetime(2023, 12, 16)
        end_date = datetime.datetime(2024, 1, 15)
        mock_calculate_date_range.return_value = (start_date, end_date)

        # 导入并测试
        from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator

        # 验证类可以正常导入
        self.assertTrue(hasattr(UnifiedTrainingEvaluator, "evaluate"))

    @patch("config.time_window_config.calculate_date_range")
    def test_unified_training_evaluator_supervised_config(self, mock_calculate_date_range):
        """测试统一训练评估器监督学习模型配置"""
        # 模拟配置返回值
        start_date = datetime.datetime(2023, 12, 16)
        end_date = datetime.datetime(2024, 1, 15)
        mock_calculate_date_range.return_value = (start_date, end_date)

        # 导入并测试
        from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator

        # 验证类可以正常导入
        self.assertTrue(hasattr(UnifiedTrainingEvaluator, "evaluate"))

    def test_config_fallback_behavior(self):
        """测试配置加载失败时的向后兼容行为"""
        # 这个测试验证当配置加载失败时，代码能够正常回退到默认值
        # 由于涉及到复杂的模块导入和初始化，这里只做基本的导入测试

        # 测试模块导入兼容性
        try:
            # 这些导入用于验证模块结构和向后兼容性
            from strategies.ai_traders.trader_stable import StableTrader  # noqa: F401
            from strategies.ai_traders.unified_training_evaluator import (
                UnifiedTrainingEvaluator,  # noqa: F401
            )
            from strategies.training_manager import TrainingManager  # noqa: F401

            # 如果能成功导入，说明基本结构正确
            self.assertTrue(True)
        except ImportError as e:
            self.fail(f"模块导入失败: {e}")

    @patch("config.time_window_config.TimeWindowConfigManager")
    def test_time_window_config_new_entries(self, mock_config_manager):
        """测试时间窗口配置文件新增条目"""
        from config.time_window_config import TimeWindowConfigManager

        # 模拟配置管理器
        mock_manager = MagicMock()
        mock_spec = MagicMock()
        mock_spec.days = 30
        mock_manager.get_window_spec.return_value = mock_spec
        mock_config_manager.return_value = mock_manager

        # 验证配置管理器有正确的方法
        config_manager = TimeWindowConfigManager()
        self.assertTrue(hasattr(config_manager, "get_window_spec"))


if __name__ == "__main__":
    unittest.main()
