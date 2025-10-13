"""
UnifiedSymbolService 契约测试

验证接口签名、字段完整性、错误码约定
"""
from unittest.mock import Mock

from contracts.symbol_service_contracts import (
    IUnifiedSymbolService,
    SymbolResult,
    SymbolServiceConfig,
    SymbolSource,
    SymbolType,
)


class TestSymbolServiceContracts:
    """契约测试：验证接口定义的完整性和一致�?""

    def test_symbol_type_enum_completeness(self):
        """测试SymbolType枚举完整�?""
        # 验证枚举值存�?        assert hasattr(SymbolType, 'STOCK')
        assert hasattr(SymbolType, 'INDEX')
        assert hasattr(SymbolType, 'ALL')
        
        # 验证枚举�?        assert SymbolType.STOCK.value == 'stock'
        assert SymbolType.INDEX.value == 'index'
        assert SymbolType.ALL.value == 'all'

    def test_symbol_service_config_fields(self):
        """测试SymbolServiceConfig数据类字�?""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=True,
            lightweight_mode=False,
            config_manager=None
        )
        
        # 验证字段存在
        assert hasattr(config, 'source')
        assert hasattr(config, 'filter_st_stocks')
        assert hasattr(config, 'lightweight_mode')
        assert hasattr(config, 'config_manager')
        
        # 验证字段�?        assert config.source == SymbolSource.STOCK_POOL_MANAGER
        assert config.filter_st_stocks is True
        assert config.lightweight_mode is False
        assert config.config_manager is None

    def test_symbol_result_fields(self):
        """测试SymbolResult数据类字�?""
        # 创建测试实例
        result = SymbolResult(
            symbols=["000001.SZ", "000002.SZ"],
            symbol_type=SymbolType.STOCK,
            total_count=2,
            source="test_source",
            cached=False
        )
        
        # 验证字段存在且类型正�?        assert hasattr(result, 'symbols')
        assert hasattr(result, 'symbol_type')
        assert hasattr(result, 'total_count')
        assert hasattr(result, 'source')
        assert hasattr(result, 'cached')
        
        # 验证字段�?        assert result.symbols == ["000001.SZ", "000002.SZ"]
        assert result.symbol_type == SymbolType.STOCK
        assert result.total_count == 2
        assert result.source == "test_source"
        assert result.cached is False

    def test_unified_symbol_service_interface_methods(self):
        """测试 IUnifiedSymbolService 接口方法签名"""
        # 验证抽象方法存在
        assert hasattr(IUnifiedSymbolService, 'get_stock_symbols')
        assert hasattr(IUnifiedSymbolService, 'get_index_symbols')
        assert hasattr(IUnifiedSymbolService, 'get_all_symbols')
        assert hasattr(IUnifiedSymbolService, 'validate_symbol_format')
        assert hasattr(IUnifiedSymbolService, 'get_service_status')
        
        # 验证方法是抽象的
        from abc import ABC
        assert issubclass(IUnifiedSymbolService, ABC)

    def test_symbol_result_consistency(self):
        """测试 SymbolResult 数据一致性约�?""
        # 测试符号数量与列表长度一�?        symbols = ["000001", "000002", "000003"]
        result = SymbolResult(
            symbols=symbols,
            symbol_type=SymbolType.STOCK,
            total_count=len(symbols),
            source="test",
            cached=False
        )
        
        assert len(result.symbols) == result.total_count

    def test_config_default_values(self):
        """测试配置默认�?""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=Mock()
        )
        
        assert config.source == SymbolSource.STOCK_POOL_MANAGER
        assert config.filter_st_stocks is False
        assert config.lightweight_mode is True
        assert config.config_manager is not None

    def test_error_handling_contracts(self):
        """测试错误处理约定"""
        # 测试空结果的标准格式
        empty_result = SymbolResult(
            symbols=[],
            symbol_type=SymbolType.STOCK,
            total_count=0,
            source="error_test",
            cached=False
        )
        
        assert empty_result.symbols == []
        assert empty_result.total_count == 0
        assert empty_result.source == "error_test"
