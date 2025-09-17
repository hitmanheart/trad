#!/usr/bin/env python3
"""
测试StockPoolManager的备用方案功能
"""

import sys
import unittest
from unittest.mock import Mock, patch

import pandas as pd

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from trad_data.stock_pool_manager import StockPoolManager


class TestStockPoolManagerFallback(unittest.TestCase):
    """测试StockPoolManager的备用方案功能"""

    def setUp(self):
        """测试前准备"""
        self.spm = StockPoolManager()

    def test_get_all_stocks_with_valid_data_loader(self):
        """测试DataLoader正常工作时的情况"""
        # 模拟正常的DataLoader
        mock_data_loader = Mock()
        mock_stock_data = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "000002.SZ"],
                "name": ["平安银行", "万科A"],
                "market": ["主板", "主板"],
            }
        )
        mock_data_loader.get_stock_basic.return_value = mock_stock_data

        self.spm.data_loader = mock_data_loader

        result = self.spm.get_all_stocks()

        self.assertFalse(result.empty)
        self.assertEqual(len(result), 2)
        mock_data_loader.get_stock_basic.assert_called_once()

    def test_get_all_stocks_with_empty_data_loader_result(self):
        """测试DataLoader返回空数据时使用备用方案"""
        # 模拟DataLoader返回空DataFrame
        mock_data_loader = Mock()
        mock_data_loader.get_stock_basic.return_value = pd.DataFrame()

        self.spm.data_loader = mock_data_loader

        # 模拟LocalLoader备用方案
        mock_local_data = pd.DataFrame(
            {"symbol": ["000001.SZ", "000002.SZ"], "name": ["平安银行", "万科A"]}
        )

        with patch("trad_data.sources.local.local_loader.LocalLoader") as mock_local_loader_class:
            mock_local_loader = Mock()
            mock_local_loader.get_stock_basic.return_value = mock_local_data
            mock_local_loader_class.return_value = mock_local_loader

            result = self.spm.get_all_stocks()

            self.assertFalse(result.empty)
            self.assertEqual(len(result), 2)
            mock_local_loader_class.assert_called_once()
            mock_local_loader.get_stock_basic.assert_called_once()

    def test_get_all_stocks_with_data_loader_exception(self):
        """测试DataLoader抛出异常时使用备用方案"""
        # 模拟DataLoader抛出异常
        mock_data_loader = Mock()
        mock_data_loader.get_stock_basic.side_effect = Exception("网络连接失败")

        self.spm.data_loader = mock_data_loader

        # 模拟LocalLoader备用方案
        mock_local_data = pd.DataFrame({"symbol": ["000001.SZ"], "name": ["平安银行"]})

        with patch("trad_data.sources.local.local_loader.LocalLoader") as mock_local_loader_class:
            mock_local_loader = Mock()
            mock_local_loader.get_stock_basic.return_value = mock_local_data
            mock_local_loader_class.return_value = mock_local_loader

            result = self.spm.get_all_stocks()

            self.assertFalse(result.empty)
            self.assertEqual(len(result), 1)
            mock_local_loader_class.assert_called_once()

    def test_get_all_stocks_no_data_loader(self):
        """测试没有DataLoader时直接使用备用方案"""
        self.spm.data_loader = None

        # 模拟LocalLoader备用方案
        mock_local_data = pd.DataFrame({"symbol": ["000001.SZ"], "name": ["平安银行"]})

        with patch("trad_data.sources.local.local_loader.LocalLoader") as mock_local_loader_class:
            mock_local_loader = Mock()
            mock_local_loader.get_stock_basic.return_value = mock_local_data
            mock_local_loader_class.return_value = mock_local_loader

            result = self.spm.get_all_stocks()

            self.assertFalse(result.empty)
            self.assertEqual(len(result), 1)
            mock_local_loader_class.assert_called_once()

    def test_local_fallback_with_empty_result(self):
        """测试LocalLoader也返回空数据的情况"""
        self.spm.data_loader = None

        with patch("trad_data.sources.local.local_loader.LocalLoader") as mock_local_loader_class:
            mock_local_loader = Mock()
            mock_local_loader.get_stock_basic.return_value = pd.DataFrame()
            mock_local_loader_class.return_value = mock_local_loader

            result = self.spm.get_all_stocks()

            self.assertTrue(result.empty)
            mock_local_loader_class.assert_called_once()

    def test_local_fallback_with_exception(self):
        """测试LocalLoader抛出异常的情况"""
        self.spm.data_loader = None

        with patch("trad_data.sources.local.local_loader.LocalLoader") as mock_local_loader_class:
            mock_local_loader_class.side_effect = Exception("LocalLoader初始化失败")

            result = self.spm.get_all_stocks()

            self.assertTrue(result.empty)
            mock_local_loader_class.assert_called_once()


if __name__ == "__main__":
    unittest.main()
