"""数据目录服务适配器测试

测试适配器模式的实现：
- 统一数据访问服务适配器
- 传统CatalogService适配
- 接口兼容性验证
- 数据转换与映射
- 错误处理与回退
"""

import os
import sys
import unittest
from typing import Any, Protocol
from unittest.mock import Mock

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../../")))


class IDataCatalogService(Protocol):
    """数据目录服务统一接口"""

    def get_metadata(self, symbol: str) -> dict[str, Any]:
        """获取股票元数据"""
        ...

    def list_symbols(self) -> list[str]:
        """列出所有可用股票代码"""
        ...

    def check_data_availability(self, symbol: str, date_range: tuple = None) -> bool:
        """检查数据可用性"""
        ...


class IUnifiedDataAccessService(Protocol):
    """统一数据访问服务接口"""

    def get_symbol_info(self, symbol: str) -> dict[str, Any]:
        """获取股票信息"""
        ...

    def get_available_symbols(self) -> list[str]:
        """获取可用股票列表"""
        ...

    def validate_symbol(self, symbol: str) -> bool:
        """验证股票代码"""
        ...


class UnifiedDataAccessServiceAdapter:
    """统一数据访问服务适配器

    将统一数据访问服务适配为数据目录服务接口
    """

    def __init__(self, unified_service: IUnifiedDataAccessService):
        """初始化适配器

        Args:
            unified_service: 统一数据访问服务实例
        """
        self.unified_service = unified_service
        self._metadata_cache = {}

    def get_metadata(self, symbol: str) -> dict[str, Any]:
        """获取股票元数据（适配方法）

        Args:
            symbol: 股票代码

        Returns:
            元数据字典
        """
        try:
            # 检查缓存
            if symbol in self._metadata_cache:
                return self._metadata_cache[symbol]

            # 从统一服务获取信息
            symbol_info = self.unified_service.get_symbol_info(symbol)

            # 转换为标准元数据格式
            metadata = self._convert_to_metadata_format(symbol_info)

            # 缓存结果
            self._metadata_cache[symbol] = metadata

            return metadata

        except Exception as e:
            # 返回空元数据，表示获取失败
            return {"symbol": symbol, "error": str(e), "available": False}

    def list_symbols(self) -> list[str]:
        """列出所有可用股票代码（适配方法）

        Returns:
            股票代码列表
        """
        try:
            return self.unified_service.get_available_symbols()
        except Exception:
            return []

    def check_data_availability(self, symbol: str, date_range: tuple = None) -> bool:
        """检查数据可用性（适配方法）

        Args:
            symbol: 股票代码
            date_range: 日期范围（可选）

        Returns:
            数据是否可用
        """
        try:
            return self.unified_service.validate_symbol(symbol)
        except Exception:
            return False

    def _convert_to_metadata_format(self, symbol_info: dict[str, Any]) -> dict[str, Any]:
        """将统一服务的数据格式转换为元数据格式

        Args:
            symbol_info: 统一服务返回的股票信息

        Returns:
            标准元数据格式
        """
        return {
            "symbol": symbol_info.get("symbol", symbol_info.get("code", "")),
            "name": symbol_info.get("company_name", symbol_info.get("name", "")),
            "exchange": symbol_info.get("market", symbol_info.get("exchange", "")),
            "sector": symbol_info.get("sector", symbol_info.get("industry", "")),
            "currency": symbol_info.get("currency", "USD"),
            "last_updated": symbol_info.get("updated_at", symbol_info.get("last_update", "")),
            "data_source": "unified_adapter",
            "available": True,
        }

    def clear_cache(self):
        """清理元数据缓存"""
        self._metadata_cache.clear()

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return {
            "cache_size": len(self._metadata_cache),
            "cached_symbols": list(self._metadata_cache.keys()),
        }


class LegacyCatalogServiceAdapter:
    """传统目录服务适配器

    为传统CatalogService提供标准接口适配
    """

    def __init__(self, legacy_service):
        """初始化适配器

        Args:
            legacy_service: 传统目录服务实例
        """
        self.legacy_service = legacy_service

    def get_metadata(self, symbol: str) -> dict[str, Any]:
        """获取股票元数据（适配传统方法）"""
        try:
            # 尝试调用传统服务的不同方法名
            if hasattr(self.legacy_service, "get_stock_metadata"):
                return self.legacy_service.get_stock_metadata(symbol)
            elif hasattr(self.legacy_service, "get_symbol_data"):
                return self.legacy_service.get_symbol_data(symbol)
            elif hasattr(self.legacy_service, "fetch_metadata"):
                return self.legacy_service.fetch_metadata(symbol)
            else:
                # 默认方法
                return getattr(self.legacy_service, "get_metadata", lambda x: {})(symbol)
        except Exception as e:
            return {"symbol": symbol, "error": str(e), "available": False}

    def list_symbols(self) -> list[str]:
        """列出所有可用股票代码（适配传统方法）"""
        try:
            if hasattr(self.legacy_service, "get_all_symbols"):
                return self.legacy_service.get_all_symbols()
            elif hasattr(self.legacy_service, "list_available_symbols"):
                return self.legacy_service.list_available_symbols()
            else:
                return getattr(self.legacy_service, "list_symbols", lambda: [])()
        except Exception:
            return []

    def check_data_availability(self, symbol: str, date_range: tuple = None) -> bool:
        """检查数据可用性（适配传统方法）"""
        try:
            if hasattr(self.legacy_service, "is_symbol_available"):
                return self.legacy_service.is_symbol_available(symbol)
            elif hasattr(self.legacy_service, "check_symbol"):
                return self.legacy_service.check_symbol(symbol)
            else:
                # 通过获取元数据来检查可用性
                metadata = self.get_metadata(symbol)
                return metadata.get("available", False) or bool(metadata.get("symbol"))
        except Exception:
            return False


class TestCatalogAdapter(unittest.TestCase):
    """数据目录服务适配器测试类"""

    def setUp(self):
        """测试前准备"""
        # 创建模拟的统一数据访问服务
        self.mock_unified_service = Mock(spec=IUnifiedDataAccessService)

        # 创建模拟的传统目录服务
        self.mock_legacy_service = Mock()

    def test_unified_adapter_initialization(self):
        """测试统一适配器初始化"""
        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        self.assertIs(adapter.unified_service, self.mock_unified_service)
        self.assertEqual(len(adapter._metadata_cache), 0)

    def test_unified_adapter_get_metadata_success(self):
        """测试统一适配器成功获取元数据"""
        # 模拟统一服务返回数据
        mock_symbol_info = {
            "code": "AAPL",
            "name": "Apple Inc.",
            "exchange": "NASDAQ",
            "sector": "Technology",
            "currency": "USD",
            "updated_at": "2024-01-01",
        }
        self.mock_unified_service.get_symbol_info.return_value = mock_symbol_info

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 获取元数据
        metadata = adapter.get_metadata("AAPL")

        # 验证结果
        self.assertEqual(metadata["symbol"], "AAPL")
        self.assertEqual(metadata["name"], "Apple Inc.")
        self.assertEqual(metadata["exchange"], "NASDAQ")
        self.assertEqual(metadata["data_source"], "unified_adapter")
        self.assertTrue(metadata["available"])

        # 验证服务调用
        self.mock_unified_service.get_symbol_info.assert_called_once_with("AAPL")

    def test_unified_adapter_get_metadata_with_cache(self):
        """测试统一适配器元数据缓存"""
        mock_symbol_info = {"code": "AAPL", "name": "Apple Inc."}
        self.mock_unified_service.get_symbol_info.return_value = mock_symbol_info

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 第一次调用
        metadata1 = adapter.get_metadata("AAPL")

        # 第二次调用（应该使用缓存）
        metadata2 = adapter.get_metadata("AAPL")

        # 验证缓存行为
        self.assertEqual(metadata1, metadata2)
        self.mock_unified_service.get_symbol_info.assert_called_once()  # 只调用一次

        # 验证缓存统计
        cache_stats = adapter.get_cache_stats()
        self.assertEqual(cache_stats["cache_size"], 1)
        self.assertIn("AAPL", cache_stats["cached_symbols"])

    def test_unified_adapter_get_metadata_error_handling(self):
        """测试统一适配器错误处理"""
        # 模拟服务抛出异常
        self.mock_unified_service.get_symbol_info.side_effect = Exception("Service unavailable")

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 获取元数据
        metadata = adapter.get_metadata("INVALID")

        # 验证错误处理
        self.assertEqual(metadata["symbol"], "INVALID")
        self.assertIn("Service unavailable", metadata["error"])
        self.assertFalse(metadata["available"])

    def test_unified_adapter_list_symbols(self):
        """测试统一适配器列出股票代码"""
        mock_symbols = ["AAPL", "GOOGL", "MSFT"]
        self.mock_unified_service.get_available_symbols.return_value = mock_symbols

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 获取股票列表
        symbols = adapter.list_symbols()

        # 验证结果
        self.assertEqual(symbols, mock_symbols)
        self.mock_unified_service.get_available_symbols.assert_called_once()

    def test_unified_adapter_list_symbols_error(self):
        """测试统一适配器列出股票代码错误处理"""
        self.mock_unified_service.get_available_symbols.side_effect = Exception("Network error")

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 获取股票列表
        symbols = adapter.list_symbols()

        # 验证错误处理
        self.assertEqual(symbols, [])

    def test_unified_adapter_check_data_availability(self):
        """测试统一适配器数据可用性检查"""
        self.mock_unified_service.validate_symbol.return_value = True

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 检查数据可用性
        available = adapter.check_data_availability("AAPL")

        # 验证结果
        self.assertTrue(available)
        self.mock_unified_service.validate_symbol.assert_called_once_with("AAPL")

    def test_unified_adapter_data_format_conversion(self):
        """测试统一适配器数据格式转换"""
        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 测试用例1：使用symbol, company_name, market字段
        self.mock_unified_service.get_symbol_info.return_value = {
            "symbol": "AAPL",
            "company_name": "Apple",
            "market": "NASDAQ",
        }
        metadata = adapter.get_metadata("AAPL")
        self.assertEqual(metadata["symbol"], "AAPL")
        self.assertEqual(metadata["name"], "Apple")
        self.assertEqual(metadata["exchange"], "NASDAQ")

        # 测试用例2：使用code, name, exchange字段
        self.mock_unified_service.get_symbol_info.return_value = {
            "code": "GOOGL",
            "name": "Alphabet",
            "exchange": "NASDAQ",
        }
        metadata = adapter.get_metadata("GOOGL")
        self.assertEqual(metadata["symbol"], "GOOGL")
        self.assertEqual(metadata["name"], "Alphabet")
        self.assertEqual(metadata["exchange"], "NASDAQ")

    def test_legacy_adapter_initialization(self):
        """测试传统适配器初始化"""
        adapter = LegacyCatalogServiceAdapter(self.mock_legacy_service)

        self.assertIs(adapter.legacy_service, self.mock_legacy_service)

    def test_legacy_adapter_get_metadata_various_methods(self):
        """测试传统适配器适配不同的方法名"""
        expected_metadata = {"symbol": "AAPL", "name": "Apple Inc."}

        # 测试 get_stock_metadata 方法
        mock_service1 = Mock()
        mock_service1.get_stock_metadata.return_value = expected_metadata
        adapter1 = LegacyCatalogServiceAdapter(mock_service1)
        metadata1 = adapter1.get_metadata("AAPL")
        self.assertEqual(metadata1, expected_metadata)
        mock_service1.get_stock_metadata.assert_called_once_with("AAPL")

        # 测试 get_symbol_data 方法
        mock_service2 = Mock()
        # 确保没有 get_stock_metadata 方法
        del mock_service2.get_stock_metadata
        mock_service2.get_symbol_data.return_value = expected_metadata
        adapter2 = LegacyCatalogServiceAdapter(mock_service2)
        metadata2 = adapter2.get_metadata("AAPL")
        self.assertEqual(metadata2, expected_metadata)
        mock_service2.get_symbol_data.assert_called_once_with("AAPL")

        # 测试 fetch_metadata 方法
        mock_service3 = Mock()
        # 确保没有前两个方法
        del mock_service3.get_stock_metadata
        del mock_service3.get_symbol_data
        mock_service3.fetch_metadata.return_value = expected_metadata
        adapter3 = LegacyCatalogServiceAdapter(mock_service3)
        metadata3 = adapter3.get_metadata("AAPL")
        self.assertEqual(metadata3, expected_metadata)
        mock_service3.fetch_metadata.assert_called_once_with("AAPL")

        # 测试 get_metadata 方法（默认情况）
        mock_service4 = Mock()
        # 确保没有前三个方法
        del mock_service4.get_stock_metadata
        del mock_service4.get_symbol_data
        del mock_service4.fetch_metadata
        mock_service4.get_metadata.return_value = expected_metadata
        adapter4 = LegacyCatalogServiceAdapter(mock_service4)
        metadata4 = adapter4.get_metadata("AAPL")
        self.assertEqual(metadata4, expected_metadata)
        mock_service4.get_metadata.assert_called_once_with("AAPL")

    def test_legacy_adapter_list_symbols_various_methods(self):
        """测试传统适配器列出股票代码的不同方法"""
        expected_symbols = ["AAPL", "GOOGL"]

        # 测试 get_all_symbols 方法
        mock_service1 = Mock()
        mock_service1.get_all_symbols.return_value = expected_symbols
        adapter1 = LegacyCatalogServiceAdapter(mock_service1)
        symbols1 = adapter1.list_symbols()
        self.assertEqual(symbols1, expected_symbols)
        mock_service1.get_all_symbols.assert_called_once()

        # 测试 list_available_symbols 方法
        mock_service2 = Mock()
        # 确保没有 get_all_symbols 方法
        del mock_service2.get_all_symbols
        mock_service2.list_available_symbols.return_value = expected_symbols
        adapter2 = LegacyCatalogServiceAdapter(mock_service2)
        symbols2 = adapter2.list_symbols()
        self.assertEqual(symbols2, expected_symbols)
        mock_service2.list_available_symbols.assert_called_once()

        # 测试 list_symbols 方法（默认情况）
        mock_service3 = Mock()
        # 确保没有前两个方法
        del mock_service3.get_all_symbols
        del mock_service3.list_available_symbols
        mock_service3.list_symbols.return_value = expected_symbols
        adapter3 = LegacyCatalogServiceAdapter(mock_service3)
        symbols3 = adapter3.list_symbols()
        self.assertEqual(symbols3, expected_symbols)
        mock_service3.list_symbols.assert_called_once()

    def test_legacy_adapter_check_availability_various_methods(self):
        """测试传统适配器检查可用性的不同方法"""
        # 测试 is_symbol_available 方法
        mock_service1 = Mock()
        mock_service1.is_symbol_available.return_value = True

        adapter1 = LegacyCatalogServiceAdapter(mock_service1)
        available1 = adapter1.check_data_availability("AAPL")

        self.assertTrue(available1)
        mock_service1.is_symbol_available.assert_called_once_with("AAPL")

        # 测试 check_symbol 方法
        mock_service2 = Mock()
        # 确保没有 is_symbol_available 方法
        del mock_service2.is_symbol_available
        mock_service2.check_symbol.return_value = False

        adapter2 = LegacyCatalogServiceAdapter(mock_service2)
        available2 = adapter2.check_data_availability("INVALID")

        self.assertFalse(available2)
        mock_service2.check_symbol.assert_called_once_with("INVALID")

    def test_legacy_adapter_fallback_to_metadata_check(self):
        """测试传统适配器回退到元数据检查"""
        mock_service = Mock()
        # 确保没有专门的可用性检查方法
        del mock_service.is_symbol_available
        del mock_service.check_symbol
        # 确保没有前三个元数据方法，只有默认的get_metadata
        del mock_service.get_stock_metadata
        del mock_service.get_symbol_data
        del mock_service.fetch_metadata
        mock_service.get_metadata.return_value = {"symbol": "AAPL", "available": True}

        adapter = LegacyCatalogServiceAdapter(mock_service)

        # 检查可用性
        available = adapter.check_data_availability("AAPL")

        # 验证回退行为
        self.assertTrue(available)
        mock_service.get_metadata.assert_called_once_with("AAPL")

    def test_adapter_interface_compatibility(self):
        """测试适配器接口兼容性"""
        # 测试统一适配器
        unified_adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 测试传统适配器
        legacy_adapter = LegacyCatalogServiceAdapter(self.mock_legacy_service)

        # 验证两个适配器都实现了相同的接口
        for adapter in [unified_adapter, legacy_adapter]:
            self.assertTrue(hasattr(adapter, "get_metadata"))
            self.assertTrue(hasattr(adapter, "list_symbols"))
            self.assertTrue(hasattr(adapter, "check_data_availability"))

            self.assertTrue(callable(adapter.get_metadata))
            self.assertTrue(callable(adapter.list_symbols))
            self.assertTrue(callable(adapter.check_data_availability))

    def test_adapter_error_resilience(self):
        """测试适配器错误恢复能力"""
        # 测试统一适配器的错误恢复
        self.mock_unified_service.get_symbol_info.side_effect = [
            Exception("Error"),
            {"code": "AAPL"},
        ]

        unified_adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 第一次调用失败
        metadata1 = unified_adapter.get_metadata("AAPL")
        self.assertFalse(metadata1["available"])

        # 第二次调用成功
        metadata2 = unified_adapter.get_metadata("GOOGL")
        self.assertTrue(metadata2["available"])

    def test_cache_management(self):
        """测试缓存管理功能"""
        self.mock_unified_service.get_symbol_info.return_value = {"code": "AAPL"}

        adapter = UnifiedDataAccessServiceAdapter(self.mock_unified_service)

        # 添加缓存项
        adapter.get_metadata("AAPL")
        adapter.get_metadata("GOOGL")

        # 验证缓存状态
        cache_stats = adapter.get_cache_stats()
        self.assertEqual(cache_stats["cache_size"], 2)

        # 清理缓存
        adapter.clear_cache()

        # 验证缓存已清理
        cache_stats = adapter.get_cache_stats()
        self.assertEqual(cache_stats["cache_size"], 0)


if __name__ == "__main__":
    unittest.main()
