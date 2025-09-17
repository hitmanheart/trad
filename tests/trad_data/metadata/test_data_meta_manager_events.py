#!/usr/bin/env python3
"""测试元数据管理器的事件系统集成

测试DataMetaManager基类的事件触发功能，包括：
- MetadataUpdateEvent的触发
- 与UnifiedQueueProcessor的集成
- 事件参数的正确性
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.events import MetadataUpdateEvent
from trad_data.metadata.fund_data_meta_manager import FundDataMetaManager


class TestDataMetaManagerEvents(unittest.TestCase):
    """测试元数据管理器事件系统集成"""

    def setUp(self):
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.manager = FundDataMetaManager()
        # 设置测试数据目录
        self.manager.data_root = Path(self.temp_dir)

    def tearDown(self):
        """测试后清理"""
        import shutil

        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    @patch("core.events.UnifiedQueueProcessor.get_instance")
    def test_trigger_metadata_update_event_success(self, mock_get_instance):
        """测试成功触发元数据更新事件"""
        # 模拟统一队列处理器
        mock_processor = MagicMock()
        mock_get_instance.return_value = mock_processor

        # 触发事件
        self.manager._trigger_metadata_update_event()

        # 验证事件被提交
        mock_processor.submit_event.assert_called_once()

        # 获取提交的事件
        call_args = mock_processor.submit_event.call_args
        event = call_args[0][0]  # 第一个位置参数

        # 验证事件类型和内容
        self.assertIsInstance(event, MetadataUpdateEvent)
        self.assertEqual(event.update_type, "incremental")
        self.assertIn(str(self.manager.cache_file), event.target_paths)
        self.assertIn("data_type", event.metadata)
        self.assertEqual(event.metadata["data_type"], "fund")
        self.assertIsNotNone(event.timestamp)

    @patch("core.events.UnifiedQueueProcessor.get_instance")
    def test_trigger_metadata_update_event_no_processor(self, mock_get_instance):
        """测试统一队列处理器不可用时的处理"""
        # 模拟获取处理器失败
        mock_get_instance.return_value = None

        # 触发事件应该不会抛出异常
        try:
            self.manager._trigger_metadata_update_event()
        except Exception as e:
            self.fail(f"触发事件时不应该抛出异常: {e}")

    @patch("core.events.UnifiedQueueProcessor.get_instance")
    def test_trigger_metadata_update_event_exception_handling(self, mock_get_instance):
        """测试事件触发时的异常处理"""
        # 模拟处理器提交事件时抛出异常
        mock_processor = MagicMock()
        mock_processor.submit_event.side_effect = Exception("提交事件失败")
        mock_get_instance.return_value = mock_processor

        # 触发事件应该不会抛出异常（异常被捕获并记录）
        try:
            self.manager._trigger_metadata_update_event()
        except Exception as e:
            self.fail(f"异常应该被捕获而不是抛出: {e}")

    @patch("core.events.UnifiedQueueProcessor.get_instance")
    def test_update_cache_triggers_event(self, mock_get_instance):
        """测试_update_cache方法会触发事件"""
        # 模拟统一队列处理器
        mock_processor = MagicMock()
        mock_get_instance.return_value = mock_processor

        # 创建测试元数据
        test_metadata = {
            "data_type": "fund",
            "file_count": 1,
            "total_size_mb": 1.0,
            "status": "healthy",
        }

        # 调用_update_cache方法
        self.manager._update_cache(test_metadata)

        # 验证事件被触发
        mock_processor.submit_event.assert_called_once()

        # 验证事件内容
        call_args = mock_processor.submit_event.call_args
        event = call_args[0][0]
        self.assertIsInstance(event, MetadataUpdateEvent)
        self.assertEqual(event.metadata["data_type"], "fund")

    def test_event_integration_with_real_cache_update(self):
        """测试与真实缓存更新的集成"""
        # 创建测试数据文件
        test_file = Path(self.temp_dir) / "test_fund_data.csv"
        test_file.write_text("date,amount\n2023-01-01,1000\n2023-01-02,2000\n")

        with patch("core.events.UnifiedQueueProcessor.get_instance") as mock_get_instance:
            # 模拟统一队列处理器
            mock_processor = MagicMock()
            mock_get_instance.return_value = mock_processor

            # 执行完整的元数据计算和缓存更新
            metadata = self.manager.get_metadata()

            # 验证事件被触发
            self.assertTrue(mock_processor.submit_event.called)

            # 验证事件内容包含实际的元数据信息
            call_args = mock_processor.submit_event.call_args
            event = call_args[0][0]
            self.assertIsInstance(event, MetadataUpdateEvent)
            self.assertEqual(event.metadata["data_type"], "fund")
            self.assertIsNotNone(event.timestamp)


if __name__ == "__main__":
    unittest.main()
