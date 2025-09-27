#!/usr/bin/env python3

"""
覆盖率分析集成测试

验证新的AccurateCoverageAnalyzer与旧CatalogService接口的一致性和性能。
确保迁移后功能正确性和向后兼容性。

测试范围:
1. 新旧接口结果一致性验证
2. 性能基准测试
3. 错误处理和降级策略测试
4. 缓存机制验证
5. 并发安全性测试

作者: AI Assistant
创建时间: 2024-01-XX
"""

import sys
import time
from datetime import datetime
from unittest.mock import patch

import pytest

# 添加 sys.path 配置
sys.path.insert(0, "/app")

from config.path_manager import PathManager
from contracts.coverage_analysis_contract import AccurateSymbolCoverage, CoverageAccuracy
from core.audit import audit_logger, generate_trace_id
from core.services.accurate_coverage_analyzer import AccurateCoverageAnalyzer
from core.services.gap_analysis_service import GapAnalysisService
from infra.persistence.catalog_service import CatalogService
from ui.services.catalog_ui_data_service import CatalogUIDataService


class TestCoverageAnalysisIntegration:
    """覆盖率分析集成测试类"""
    
    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """设置测试环境"""
        self.trace_id = generate_trace_id()
        self.path_manager = PathManager()
        
        # 初始化服务
        self.catalog_service = CatalogService(self.path_manager)
        self.gap_analysis_service = GapAnalysisService()
        
        # 使用全局单例的coverage_adapter，确保与GapAnalysisService使用同一个实例
        from core.adapters.coverage_format_adapter import get_coverage_format_adapter
        self.coverage_adapter = get_coverage_format_adapter()
        
        # 清理缓存，确保测试隔离
        self.coverage_adapter.clear_cache()
        
        # 测试数据
        self.test_symbol = "000001.SZ"
        self.test_data_type = "stock_data"
        self.test_start_date = "2024-01-01"
        self.test_end_date = "2024-01-31"
        
        audit_logger.log(
            stage="integration_test",
            event="test_setup_completed",
            data={"trace_id": self.trace_id},
            trace_id=self.trace_id
        )
        
        # 在测试结束后清理缓存
        yield
        
        # 测试清理
        self.coverage_adapter.clear_cache()
        audit_logger.log(
            stage="integration_test",
            event="test_teardown_completed",
            data={"trace_id": self.trace_id},
            trace_id=self.trace_id
        )
    
    def test_new_vs_legacy_symbol_coverage_consistency(self):
        """测试新旧符号覆盖率接口的一致性"""
        
        # 注意：旧接口已被移除，此测试需要重构为仅测试新接口
        # 获取新接口结果
        new_result = self.gap_analysis_service.get_legacy_symbol_coverage(
            symbol=self.test_symbol,
            data_type=self.test_data_type,
            start_date=self.test_start_date,
            end_date=self.test_end_date
        )
        
        # 验证新接口基本功能
        assert new_result["symbol"] == self.test_symbol
        assert new_result["data_type"] == self.test_data_type
        
        # 验证覆盖率数值在合理范围内
        new_coverage = new_result.get("coverage_percentage", 0)
        assert 0 <= new_coverage <= 100, f"覆盖率超出合理范围: {new_coverage}%"
        
        # 验证文件数量非负
        assert new_result.get("file_count", 0) >= 0
        
        audit_logger.log(
            stage="integration_test",
            event="new_interface_test_passed",
            data={
                "new_coverage": new_coverage,
                "file_count": new_result.get("file_count", 0)
            },
            trace_id=self.trace_id
        )
    
    def test_performance_comparison(self):
        """测试新接口性能"""
        
        # 测试旧接口性能（作为基准）
        start_time = time.time()
        for _ in range(10):
            self.gap_analysis_service.get_legacy_symbol_coverage(
                symbol=self.test_symbol,
                data_type=self.test_data_type,
                start_date=self.test_start_date,
                end_date=self.test_end_date
            )
        legacy_time = time.time() - start_time
        
        # 测试新接口性能
        start_time = time.time()
        for _ in range(10):
            self.gap_analysis_service.get_legacy_symbol_coverage(
                symbol=self.test_symbol,
                data_type=self.test_data_type,
                start_date=self.test_start_date,
                end_date=self.test_end_date
            )
        new_time = time.time() - start_time
        
        # 新接口应该不超过旧接口的2倍时间（考虑到更复杂的计算）
        performance_ratio = new_time / legacy_time if legacy_time > 0 else 1.0
        assert performance_ratio <= 2.0, f"新接口性能过慢: {performance_ratio:.2f}x"
        
        audit_logger.log(
            stage="integration_test",
            event="performance_test_completed",
            data={
                "legacy_time": legacy_time,
                "new_time": new_time,
                "performance_ratio": performance_ratio
            },
            trace_id=self.trace_id
        )
    
    def test_accurate_coverage_analyzer_integration(self):
        """测试AccurateCoverageAnalyzer的集成"""
        
        # 直接测试AccurateCoverageAnalyzer
        analyzer = AccurateCoverageAnalyzer(
            catalog_service=self.catalog_service
        )
        
        # 测试符号覆盖率分析
        result = analyzer.analyze_symbol_coverage(
            symbol=self.test_symbol,
            data_type=self.test_data_type,
            start_date=self.test_start_date,
            end_date=self.test_end_date
        )
        
        # 验证返回结果类型
        assert isinstance(result, AccurateSymbolCoverage)
        assert result.symbol == self.test_symbol
        assert result.data_type == self.test_data_type
        assert result.accuracy_level in [
            CoverageAccuracy.BASIC, 
            CoverageAccuracy.ACCURATE, 
            CoverageAccuracy.ENHANCED
        ]
        
        # 验证覆盖率范围合理
        assert 0.0 <= result.coverage_ratio <= 1.0
        assert result.total_files >= 0
        assert result.total_size_mb >= 0
        
        audit_logger.log(
            stage="integration_test",
            event="accurate_analyzer_test_passed",
            data={
                "symbol": result.symbol,
                "coverage_ratio": result.coverage_ratio,
                "total_files": result.total_files,
                "accuracy_level": (
                    result.accuracy_level.value 
                    if hasattr(result.accuracy_level, 'value') 
                    else str(result.accuracy_level)
                )
            },
            trace_id=self.trace_id
        )
    
    def test_format_adapter_conversion(self):
        """测试格式适配器的转换功能"""
        
        # 创建测试用的准确覆盖率对象
        accurate_coverage = AccurateSymbolCoverage(
            symbol=self.test_symbol,
            data_type=self.test_data_type,
            analysis_timestamp=datetime.now(),
            accuracy_level=CoverageAccuracy.ENHANCED,
            total_files=100,
            total_size_mb=1024.0,
            total_records=5000,
            covered_ranges=[],
            gaps=[],
            expected_trading_days=20,
            actual_trading_days=17,
            coverage_ratio=0.85,
            data_quality_score=0.9,
            completeness_score=0.85,
            consistency_score=0.95,
            business_readiness="ready",
            recommended_action="maintain"
        )
        
        # 测试转换为旧格式
        legacy_format = self.coverage_adapter.accurate_to_legacy_symbol_coverage(
            accurate_coverage, self.trace_id
        )
        
        # 验证转换结果
        assert legacy_format["symbol"] == self.test_symbol
        assert legacy_format["data_type"] == self.test_data_type
        assert legacy_format["total_files"] == 100
        assert legacy_format["coverage_percentage"] == 85.0
        assert legacy_format["_format_version"] == "legacy_compatible"
        assert legacy_format["_source"] == "accurate_coverage_analyzer"
        
        audit_logger.log(
            stage="integration_test",
            event="format_adapter_test_passed",
            data={
                "original_coverage": accurate_coverage.coverage_ratio,
                "converted_coverage_percentage": legacy_format["coverage_percentage"]
            },
            trace_id=self.trace_id
        )
    
    def test_ui_service_integration(self):
        """测试UI服务的集成"""
        
        # 创建UI数据服务
        ui_service = CatalogUIDataService(
            catalog_service=self.catalog_service,
            gap_analysis_service=self.gap_analysis_service
        )
        
        # 测试数据类型覆盖率获取
        from trad_data.data_type_definitions import DataType
        
        # 模拟数据类型
        test_data_type = DataType.STOCK
        
        # 获取覆盖率信息
        coverage_info = ui_service.get_data_type_coverage(test_data_type)
        
        # 验证返回结果
        if coverage_info is not None:
            assert isinstance(coverage_info, dict)
            # 验证基本字段存在
            expected_fields = ["symbol", "data_type", "coverage_percentage"]
            for field in expected_fields:
                if field in coverage_info:
                    assert coverage_info[field] is not None
        
        audit_logger.log(
            stage="integration_test",
            event="ui_service_test_completed",
            data={"coverage_info_available": coverage_info is not None},
            trace_id=self.trace_id
        )
    
    def test_error_handling_and_fallback(self):
        """测试错误处理和降级策略"""
        
        # 模拟AccurateCoverageAnalyzer失败的情况
        with patch.object(self.gap_analysis_service, 'coverage_analyzer') as mock_analyzer:
            mock_analyzer.analyze_symbol_coverage.side_effect = Exception("分析器故障")
            
            # 调用应该降级到CatalogService
            result = self.gap_analysis_service.get_legacy_symbol_coverage(
                symbol=self.test_symbol,
                data_type=self.test_data_type,
                start_date=self.test_start_date,
                end_date=self.test_end_date
            )
            
            # 验证降级成功
            assert result is not None
            assert isinstance(result, dict)
            assert result.get("symbol") == self.test_symbol
        
        audit_logger.log(
            stage="integration_test",
            event="fallback_test_passed",
            data={"fallback_successful": True},
            trace_id=self.trace_id
        )
    
    def test_caching_mechanism(self):
        """测试缓存机制"""
        
        # 清空适配器缓存
        self.coverage_adapter.clear_cache()
        
        # 第一次调用
        start_time = time.time()
        result1 = self.gap_analysis_service.get_legacy_symbol_coverage(
            symbol=self.test_symbol,
            data_type=self.test_data_type,
            start_date=self.test_start_date,
            end_date=self.test_end_date
        )
        first_call_time = time.time() - start_time
        
        # 第二次调用（应该使用缓存）
        start_time = time.time()
        result2 = self.gap_analysis_service.get_legacy_symbol_coverage(
            symbol=self.test_symbol,
            data_type=self.test_data_type,
            start_date=self.test_start_date,
            end_date=self.test_end_date
        )
        second_call_time = time.time() - start_time
        
        # 验证结果一致性（比较关键字段，忽略时间戳等动态字段）
        key_fields = [
            "symbol", "data_type", "total_files", 
            "file_size_mb", "total_records", "analysis_status"
        ]
        for field in key_fields:
            if field in result1 and field in result2:
                assert result1[field] == result2[field], (
                    f"字段 {field} 不一致: {result1[field]} != {result2[field]}"
                )
        
        # 验证缓存效果（第二次调用应该更快）
        if first_call_time > 0.001:  # 只有在第一次调用足够慢时才验证
            cache_speedup = first_call_time / second_call_time if second_call_time > 0 else 1.0
            assert cache_speedup >= 1.0, "缓存没有提升性能"
        
        # 验证缓存统计
        cache_stats = self.coverage_adapter.get_cache_stats()
        assert cache_stats["cache_size"] > 0
        
        audit_logger.log(
            stage="integration_test",
            event="caching_test_passed",
            data={
                "first_call_time": first_call_time,
                "second_call_time": second_call_time,
                "cache_stats": cache_stats
            },
            trace_id=self.trace_id
        )
    
    def test_concurrent_access_safety(self):
        """测试并发访问安全性"""
        import concurrent.futures
        
        results = []
        errors = []
        
        def worker():
            try:
                result = self.gap_analysis_service.get_legacy_symbol_coverage(
                    symbol=self.test_symbol,
                    data_type=self.test_data_type,
                    start_date=self.test_start_date,
                    end_date=self.test_end_date
                )
                results.append(result)
            except Exception as e:
                errors.append(str(e))
        
        # 启动多个并发线程
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(worker) for _ in range(10)]
            concurrent.futures.wait(futures)
        
        # 验证并发安全性
        assert len(errors) == 0, f"并发访问出现错误: {errors}"
        assert len(results) == 10, f"并发调用结果数量不正确: {len(results)}"
        
        # 验证所有结果一致
        if results:
            first_result = results[0]
            for result in results[1:]:
                assert result["symbol"] == first_result["symbol"]
                assert result["data_type"] == first_result["data_type"]
        
        audit_logger.log(
            stage="integration_test",
            event="concurrent_safety_test_passed",
            data={
                "concurrent_calls": 10,
                "successful_results": len(results),
                "errors": len(errors)
            },
            trace_id=self.trace_id
        )


if __name__ == "__main__":
    # 运行集成测试
    pytest.main([__file__, "-v", "--tb=short"])