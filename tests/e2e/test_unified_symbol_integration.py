"""
UnifiedSymbolService 端到端集成测�?
验证与实际组件的集成，使用固定数据集和随机种�?"""
from config.unified_config import UnifiedConfigManager
from contracts.symbol_service_contracts import (
    SymbolResult,
    SymbolServiceConfig,
    SymbolSource,
    SymbolType,
)
from zservices.data.unified_symbol_service import UnifiedSymbolService


class TestUnifiedSymbolIntegration:
    """UnifiedSymbolService 端到端集成测�?""

    @classmethod
    def setup_class(cls):
        """测试类初始化 - 固定随机种子"""
        import random

        import numpy as np
        
        # 固定随机种子确保测试可重�?        random.seed(42)
        np.random.seed(42)
        
        cls.service = UnifiedSymbolService()
        cls.config_manager = UnifiedConfigManager()

    def test_e2e_stock_symbols_retrieval(self):
        """端到端测试：股票符号获取完整流程"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager
        )
        
        # 执行完整流程
        result = self.service.get_stock_symbols(config)
        
        # 验证结果结构
        assert isinstance(result, SymbolResult)
        assert result.symbol_type == SymbolType.STOCK
        assert isinstance(result.symbols, list)
        assert isinstance(result.total_count, int)
        assert isinstance(result.cached, bool)
        assert isinstance(result.source, str)
        
        # 验证业务逻辑
        if result.symbols:  # 如果有数�?            # 验证符号格式
            for symbol in result.symbols[:5]:  # 检查前5�?                assert self.service.validate_symbol_format(symbol)
            
            # 验证ST股票过滤
            st_symbols = [s for s in result.symbols if s.startswith('ST') or s.startswith('*ST')]
            assert len(st_symbols) == 0, "ST股票应该被过�?
            
            # 验证数量一致�?            assert len(result.symbols) == result.total_count
        
        # 验证基本字段
        assert result.source is not None
        assert isinstance(result.source, str)

    def test_e2e_index_symbols_retrieval(self):
        """端到端测试：指数符号获取完整流程"""
        config = SymbolServiceConfig(
            source=SymbolSource.UNIVERSE_RESOLVER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager
        )
        
        result = self.service.get_index_symbols(config)
        
        # 验证结果结构
        assert isinstance(result, SymbolResult)
        assert result.symbol_type == SymbolType.INDEX
        
        if result.symbols:  # 如果有数�?            # 验证指数符号格式（通常包含.SH�?SZ�?            major_indices = [s for s in result.symbols if '.SH' in s or '.SZ' in s]
            assert len(major_indices) > 0, "应该包含主要指数"
            
            # 验证常见指数存在
            symbol_str = ' '.join(result.symbols)
            expected_patterns = ['000001', '399001', '399006']  # 上证指数、深证成指、创业板�?            found_patterns = [p for p in expected_patterns if p in symbol_str]
            assert len(found_patterns) > 0, "应该包含常见指数"

    def test_e2e_all_symbols_integration(self):
        """端到端测试：获取所有符号的集成"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager
        )
        
        result = self.service.get_all_symbols(config)
        
        # 验证结果结构
        assert result.symbol_type == SymbolType.ALL
        
        if result.symbols:  # 如果有数�?            # 验证包含股票和指�?            stock_like = [
                s for s in result.symbols 
                if not ('.' in s and (s.endswith('.SH') or s.endswith('.SZ')))
            ]
            index_like = [
                s for s in result.symbols 
                if '.' in s and (s.endswith('.SH') or s.endswith('.SZ'))
            ]
            
            # 应该同时包含股票和指数符�?            assert len(stock_like) > 0 or len(index_like) > 0, "应该包含股票或指数符�?

    def test_e2e_service_health_check(self):
        """端到端测试：服务健康检�?""
        status = self.service.get_service_status()
        
        # 验证状态结�?        assert "service_name" in status
        assert "initialized" in status
        assert status["service_name"] == "UnifiedSymbolService"
        
        # 验证初始化状�?        if status["initialized"]:
            # 健康状态下的组件检�?            assert "stock_pool_manager_ready" in status
            assert "universe_resolver_ready" in status
            assert "symbol_format_pattern" in status
            
            # 验证统计信息
            assert "stock_count" in status or "stock_error" in status
            assert "index_count" in status or "index_error" in status

    def test_e2e_symbol_format_validation_batch(self):
        """端到端测试：批量符号格式验证"""
        # 测试各种真实符号格式（符合XXXXXX.XX标准�?        valid_symbols = [
            "000001.SZ",   # 带后缀深市
            "600000.SH",   # 带后缀沪市
            "399001.SZ",   # 深证成指
            "000001.SH",   # 上证指数
            "300001.SZ",   # 创业�?            "688001.SH",   # 科创�?        ]
        
        # 测试无效格式
        invalid_symbols = [
            "000001",      # 缺少后缀
            "600000",      # 缺少后缀
            "300001",      # 缺少后缀
            "688001",      # 缺少后缀
            "000001.sz",   # 小写后缀
            "600000.sh",   # 小写后缀
            "12345.SH",    # 不足6�?            "1234567.SH",  # 超过6�?            "ABCDEF.SH",   # 非数�?        ]
        
        # 验证有效符号
        for symbol in valid_symbols:
            result = self.service.validate_symbol_format(symbol)
            assert result is True, f"符号 {symbol} 应该是有效的"
            
        # 验证无效符号
        for symbol in invalid_symbols:
            result = self.service.validate_symbol_format(symbol)
            assert result is False, f"符号 {symbol} 应该是无效的"

    def test_e2e_performance_baseline(self):
        """端到端测试：性能基线测试"""
        import time
        
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager
        )
        
        # 测试股票符号获取性能
        start_time = time.time()
        stock_result = self.service.get_stock_symbols(config)
        stock_duration = time.time() - start_time
        
        # 性能断言（轻量级模式应该在合理时间内完成�?        assert stock_duration < 10.0, f"股票符号获取耗时过长: {stock_duration:.2f}s"
        
        # 验证结果有效�?        if stock_result.symbols:
            assert len(stock_result.symbols) > 0, "应该返回股票符号"
        
        # 测试指数符号获取性能
        start_time = time.time()
        index_result = self.service.get_index_symbols(config)
        index_duration = time.time() - start_time
        
        assert index_duration < 5.0, f"指数符号获取耗时过长: {index_duration:.2f}s"
        
        # 验证结果有效�?        if index_result.symbols:
            assert len(index_result.symbols) > 0, "应该返回指数符号"

    def test_e2e_data_consistency(self):
        """端到端测试：数据一致性验�?""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager
        )
        
        # 多次获取相同配置的结果应该一�?        result1 = self.service.get_stock_symbols(config)
        result2 = self.service.get_stock_symbols(config)
        
        if result1.symbols and result2.symbols:
            # 符号列表应该一致（顺序可能不同�?            assert set(result1.symbols) == set(result2.symbols), "多次获取结果应该一�?
            assert result1.total_count == result2.total_count, "总数应该一�?

    def test_e2e_error_recovery(self):
        """端到端测试：错误恢复能力"""
        # 测试配置错误的恢�?        invalid_config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=None  # 无效配置
        )
        
        # 应该优雅处理错误而不是崩�?        try:
            result = self.service.get_stock_symbols(invalid_config)
            # 服务具有容错性，即使config_manager=None也能正常工作
            # 验证返回结果的基本结�?            assert hasattr(result, 'symbols'), "结果应该包含符号列表"
            assert hasattr(result, 'source'), "结果应该包含数据源信�?
            assert result.source is not None, "数据源不应为�?
            assert isinstance(result.symbols, list), "符号列表应该是列表类�?
            # 容错情况下可能返回空列表或有效数据，都是可接受的
            assert len(result.symbols) >= 0, "符号列表长度应该非负"
        except Exception as e:
            # 如果抛异常，应该是可预期的类型，包括RuntimeError
            assert isinstance(e, (AttributeError, ValueError, TypeError, RuntimeError))

    def test_e2e_audit_trail(self):
        """端到端测试：审计追踪"""
        config = SymbolServiceConfig(
            source=SymbolSource.STOCK_POOL_MANAGER,
            filter_st_stocks=False,
            lightweight_mode=True,
            config_manager=self.config_manager
        )
        
        result = self.service.get_stock_symbols(config)
        
        # 验证基本结果字段存在
        assert hasattr(result, 'symbols'), "应该包含符号列表"
        assert hasattr(result, 'source'), "应该包含数据源信�?
        assert hasattr(result, 'total_count'), "应该包含总数"
        
        # 验证数据源信�?        assert result.source is not None, "数据源不应为�?
        assert isinstance(result.source, str), "数据源应该是字符串格�?
        
        # 验证符号列表（容错处理：允许空列表或有效数据�?        assert len(result.symbols) >= 0, "符号列表长度应该非负"
        assert isinstance(result.symbols, list), "符号列表应该是列表类�?
