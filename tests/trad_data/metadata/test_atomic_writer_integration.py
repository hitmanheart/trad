#!/usr/bin/env python3
"""
原子写入防护集成测试

测试元数据管理器使用AtomicFileWriter进行文件写入的功能
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.utils.atomic_file_writer import AtomicFileWriter
from trad_data.metadata.fund_data_meta_manager import FundDataMetaManager
from trad_data.metadata.stock_daily_data_meta_manager import StockDailyDataMetaManager


class TestAtomicWriterIntegration(unittest.TestCase):
    """测试原子写入防护集成"""

    def setUp(self):
        """设置测试环境"""
        self.temp_dir = tempfile.mkdtemp()
        self.data_dir = Path(self.temp_dir) / "data"
        self.data_dir.mkdir(exist_ok=True)

    def tearDown(self):
        """清理测试环境"""
        import shutil

        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    @patch("core.utils.atomic_file_writer.AtomicFileWriter.write_text")
    def test_fund_manager_uses_atomic_writer_for_cache_update(self, mock_write_text):
        """测试资金数据管理器在缓存更新时使用原子写入"""
        # 创建管理器
        manager = FundDataMetaManager(str(self.data_dir))

        # 创建测试元数据
        test_metadata = {
            "data_type": "fund",
            "total_files": 5,
            "total_size": 1024,
            "last_updated": "2024-01-01 12:00:00",
        }

        # 调用_update_cache方法
        manager._update_cache(test_metadata)

        # 验证AtomicFileWriter.write_text被正确调用
        mock_write_text.assert_called_once()

        # 验证写入的内容包含元数据信息
        call_args = mock_write_text.call_args
        written_content = call_args[0][1]  # 第二个位置参数是content
        self.assertIn("fund", written_content)
        self.assertIn("total_files", written_content)

    @patch("core.utils.atomic_file_writer.AtomicFileWriter.write_text")
    def test_stock_manager_uses_atomic_writer_for_cache_update(self, mock_write_text):
        """测试股票数据管理器在缓存更新时使用原子写入"""
        # 创建管理器
        manager = StockDailyDataMetaManager(str(self.data_dir))

        # 创建测试元数据
        test_metadata = {
            "data_type": "stock_daily",
            "total_files": 10,
            "total_size": 2048,
            "last_updated": "2024-01-01 12:00:00",
        }

        # 调用_update_cache方法
        manager._update_cache(test_metadata)

        # 验证AtomicFileWriter.write_text被正确调用
        mock_write_text.assert_called_once()

        # 验证写入的内容包含元数据信息
        call_args = mock_write_text.call_args
        written_content = call_args[0][1]  # 第二个位置参数是content
        self.assertIn("stock_daily", written_content)
        self.assertIn("total_files", written_content)

    @patch("core.utils.atomic_file_writer.AtomicFileWriter.write_text")
    @patch("trad_data.metadata.fund_data_meta_manager.FundDataMetaManager.get_metadata")
    def test_export_metadata_uses_atomic_writer(self, mock_get_metadata, mock_write_text):
        """测试导出元数据时使用原子写入"""
        # 创建管理器
        manager = FundDataMetaManager(str(self.data_dir))

        # Mock get_metadata方法返回简单的测试数据
        mock_get_metadata.return_value = {
            "data_type": "fund",
            "total_files": 5,
            "total_size": 1024,
            "last_updated": "2024-01-01T12:00:00",
        }

        # 调用export_metadata方法
        export_path = str(Path(self.temp_dir) / "export.json")
        manager.export_metadata(export_path)

        # 验证AtomicFileWriter.write_text被正确调用
        mock_write_text.assert_called_once()

        # 验证调用参数包含正确的文件路径
        call_args = mock_write_text.call_args
        self.assertEqual(call_args[0][0], export_path)  # 第一个参数是文件路径

        # 验证写入的内容是JSON格式
        written_content = call_args[0][1]  # 第二个位置参数是content
        import json

        try:
            json.loads(written_content)
        except json.JSONDecodeError:
            self.fail("导出的内容不是有效的JSON格式")

    def test_atomic_writer_file_operations(self):
        """测试AtomicFileWriter的实际文件操作"""
        test_file = Path(self.temp_dir) / "test_atomic.txt"
        test_content = "这是测试内容\n包含多行文本"

        # 使用AtomicFileWriter写入文件
        AtomicFileWriter.write_text(str(test_file), test_content)

        # 验证文件存在且内容正确
        self.assertTrue(test_file.exists())
        with open(test_file, encoding="utf-8") as f:
            actual_content = f.read()
        self.assertEqual(actual_content, test_content)

        # 验证没有临时文件残留
        temp_files = list(Path(self.temp_dir).glob("*.tmp"))
        self.assertEqual(len(temp_files), 0, "不应该有临时文件残留")

    @patch("builtins.open", side_effect=PermissionError("模拟写入权限错误"))
    def test_atomic_writer_handles_write_failure(self, mock_open):
        """测试AtomicFileWriter处理写入失败的情况"""
        test_path = Path(self.temp_dir) / "test.txt"

        # 写入应该失败，但不应该留下临时文件
        with self.assertRaises(PermissionError):
            AtomicFileWriter.write_text(str(test_path), "test content")

        # 验证没有临时文件残留
        temp_files = list(Path(self.temp_dir).rglob("*.tmp"))
        self.assertEqual(len(temp_files), 0, "写入失败时不应该有临时文件残留")


if __name__ == "__main__":
    unittest.main()
