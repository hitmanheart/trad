#!/usr/bin/env python3
"""
边界注入点改造测试

测试统一数据类型管理器在关键边界点的类型转换功能
"""

import unittest
from unittest.mock import Mock, patch

import pytest

from core.config.unified_data_type_manager import unified_data_type_manager
from services.data_download_adapter import DataDownloadAdapter
from trad_data.data_type_definitions import DataType


class TestBoundaryInjection(unittest.TestCase):
    """边界注入点改造测试类"""

    def test_unified_type_manager_initialization(self):
        """测试统一数据类型管理器初始化"""
        # 验证管理器正常初始化
        assert unified_data_type_manager is not None

        # 验证核心类型集合
        core_types = unified_data_type_manager.get_all_core_types()
        assert len(core_types) > 0

        # 验证主要类型
        primary_types = unified_data_type_manager.get_primary_types()
        assert DataType.STOCK in primary_types
        assert DataType.FUND_DATA in primary_types
        assert DataType.NEWS in primary_types

    def test_type_normalization(self):
        """测试类型标准化功能"""
        # 测试DataType枚举输入
        result = unified_data_type_manager.normalize_type(DataType.STOCK)
        assert result == DataType.STOCK

        # 测试字符串输入
        result = unified_data_type_manager.normalize_type("stock")
        assert result is not None

        # 测试无效输入
        result = unified_data_type_manager.normalize_type("invalid_type")
        assert result is None

    def test_storage_key_conversion(self):
        """测试存储键转换"""
        # 测试主要类型的存储键
        stock_key = unified_data_type_manager.get_storage_key(DataType.STOCK)
        assert stock_key == "stock"

        fund_key = unified_data_type_manager.get_storage_key(DataType.FUND_DATA)
        assert fund_key == "fund_data"

        news_key = unified_data_type_manager.get_storage_key(DataType.NEWS)
        assert news_key == "news"

    def test_display_name_conversion(self):
        """测试显示名称转换"""
        # 测试显示名称获取
        stock_name = unified_data_type_manager.get_display_name(DataType.STOCK)
        assert "股票" in stock_name

        fund_name = unified_data_type_manager.get_display_name(DataType.FUND_DATA)
        assert "基金" in fund_name

    def test_data_download_adapter_boundary_injection(self):
        """测试数据下载适配器的边界注入点"""
        # 创建适配器实例
        adapter = DataDownloadAdapter()

        # 模拟统一服务
        mock_service = Mock()
        adapter.unified_service = mock_service

        # 测试trigger_unified_download的类型转换
        with patch.object(adapter, "logger"):
            # 测试DataType枚举输入
            adapter.trigger_unified_download(dry_run=True, data_type=DataType.STOCK)

            # 测试字符串输入
            adapter.trigger_unified_download(dry_run=True, data_type="fund")

    def test_path_management_integration(self):
        """测试路径管理集成"""
        # 测试获取数据路径
        stock_path = unified_data_type_manager.get_data_path(DataType.STOCK_DAILY)
        self.assertIsNotNone(stock_path)
        self.assertTrue(str(stock_path).endswith("stock/daily"))

        fund_path = unified_data_type_manager.get_data_path(DataType.FUND_DATA)
        self.assertIsNotNone(fund_path)
        self.assertTrue(str(fund_path).endswith("fund"))

        # 测试获取处理后数据路径
        processed_stock_path = unified_data_type_manager.get_processed_data_path(
            DataType.STOCK_DAILY
        )
        self.assertIsNotNone(processed_stock_path)

        # 测试路径一致性验证
        issues = unified_data_type_manager.validate_path_consistency()
        self.assertIsInstance(issues, list)

        # 测试路径映射摘要
        summary = unified_data_type_manager.get_path_mapping_summary()
        self.assertIsInstance(summary, dict)
        self.assertIn("primary_type_paths", summary)
        self.assertIn("path_consistency_issues", summary)

    def test_category_classification(self):
        """测试数据类型分类"""
        # 测试按类别获取类型
        stock_types = unified_data_type_manager.get_types_by_category("stock")
        assert len(stock_types) > 0
        assert DataType.STOCK in stock_types

        fund_types = unified_data_type_manager.get_types_by_category("fund")
        assert len(fund_types) > 0
        assert DataType.FUND_DATA in fund_types

    def test_catalog_string_conversion(self):
        """测试catalog字符串转换"""
        # 测试获取catalog字符串
        catalog_string = unified_data_type_manager.get_catalog_string(DataType.STOCK)
        assert catalog_string is not None
        assert catalog_string == DataType.STOCK.value

        # 测试从catalog字符串转换
        converted_type = unified_data_type_manager.from_catalog_string(catalog_string)
        assert converted_type == DataType.STOCK

    def test_type_consistency_validation(self):
        """测试类型一致性验证"""
        # 验证类型一致性
        issues = unified_data_type_manager.validate_type_consistency()

        # 应该没有严重的一致性问题
        critical_issues = [issue for issue in issues if "冲突" in issue or "未知类型" in issue]
        assert len(critical_issues) == 0, f"发现严重的类型一致性问题: {critical_issues}"

    def test_mapping_summary(self):
        """测试类型映射摘要"""
        summary = unified_data_type_manager.get_type_mapping_summary()

        # 验证摘要结构
        assert "total_types" in summary
        assert "primary_types" in summary
        assert "categories" in summary
        assert "legacy_mappings" in summary

        # 验证数据合理性
        assert summary["total_types"] > 0
        assert summary["primary_types"] > 0
        assert len(summary["categories"]) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
