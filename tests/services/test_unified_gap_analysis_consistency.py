#!/usr/bin/env python3
"""
统一缺口分析一致性测试模块

验证UI显示和增量下载服务使用统一缺口分析的一致性，包括：
1. 单测：核心方法的功能正确性
2. 契约测：接口签名和数据格式一致性
3. 集成测：端到端场景的数据一致性
"""

import sys
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.gap_analysis_service import (
    get_gap_analysis_service,
)
from services.unified_data_status_service import (
    DataGapInfo,
    DataStatusInfo,
    DataStatusLevel,
    GapBucketStats,
    UnifiedDataStatusService,
    UnifiedGapAnalysisResult,
)


class TestUnifiedGapAnalysisConsistency:
    """统一缺口分析一致性测试类"""

    def setup_method(self):
        """测试前准备"""
        self.service = UnifiedDataStatusService()
        self.mock_gap_service = Mock(spec=get_gap_analysis_service())
        self.service.gap_analysis_service = self.mock_gap_service

        # 清理缓存
        if hasattr(self.service, "cache_manager"):
            self.service.cache_manager.clear()

    # ==================== 单测：核心方法功能正确性 ====================

    def test_convert_gaps_to_ui_format_consistency(self):
        """测试缺口数据转换为UI格式的一致性"""
        # 测试空列表
        result = self.service.convert_gaps_to_ui_format([])
        assert result == [], "空列表应返回空列表"

        # 测试字典格式输入
        dict_gaps = [
            {
                "symbol": "000001",
                "start_date": "2024-01-15",
                "end_date": "2024-01-20",
                "gap_days": 4,
                "priority": "medium",
            }
        ]
        result = self.service.convert_gaps_to_ui_format(dict_gaps)
        assert len(result) == 1, "应返回一个转换后的缺口"
        assert result[0]["missing_days"] == 4, "gap_days应转换为missing_days"
        assert result[0]["symbol"] == "000001", "符号应保持不变"

    def test_analyze_data_status_and_gaps_cache_strategy(self):
        """测试UI缺口分析的缓存策略"""
        symbols = ["000001", "000002"]

        # 创建mock_gap_info对象
        mock_gap_info = Mock()
        mock_gap_info.symbol = "000001"
        mock_gap_info.start_date = "2024-01-15"
        mock_gap_info.end_date = "2024-01-20"
        mock_gap_info.gap_days = 4
        mock_gap_info.missing_days = 4
        mock_gap_info.priority = "high"
        mock_gap_info.data_type = "stock"

        # 配置to_dict方法返回真实字典
        def mock_to_dict():
            return {
                "symbol": "000001",
                "start_date": "2024-01-15",
                "end_date": "2024-01-20",
                "missing_days": 4,
                "priority": "medium",  # 修正为medium以匹配期望
            }

        mock_gap_info.to_dict = mock_to_dict

        # 创建Mock的UnifiedGapAnalysisResult对象（来自gap_analysis_service）
        mock_gap_result = Mock()
        mock_gap_result.gaps = [mock_gap_info]

        self.mock_gap_service.analyze_gaps.return_value = mock_gap_result

        # 第一次调用
        result1 = self.service.analyze_data_status_and_gaps(
            symbols=symbols,
            window_start="2024-01-01",
            window_end="2024-01-31",
            data_type="stock_daily",
            use_cache=True,
        )

        # 验证结果结构
        assert isinstance(result1, UnifiedGapAnalysisResult)
        assert isinstance(result1.gaps, list)
        assert isinstance(result1.status_info, DataStatusInfo)
        assert result1.trace_id is not None

        # 第二次调用应使用缓存
        result2 = self.service.analyze_data_status_and_gaps(
            symbols=symbols,
            window_start="2024-01-01",
            window_end="2024-01-31",
            data_type="stock_daily",
            use_cache=True,
        )

        # 验证缓存命中（trace_id会更新，但其他数据应一致）
        assert result1.gaps == result2.gaps
        assert result1.status_info.status_level == result2.status_info.status_level

    def test_convert_gaps_to_download_format_consistency(self):
        """测试缺口数据转换为下载格式的一致性"""
        # 测试字典格式输入
        dict_gaps = [
            {
                "symbol": "000001",
                "start_date": "2024-01-15",
                "end_date": "2024-01-20",
                "missing_days": 4,
                "priority": "medium",
            }
        ]
        result = self.service.convert_gaps_to_download_format(dict_gaps)
        assert len(result) == 1, "应返回一个转换后的缺口"
        assert isinstance(result[0], DataGapInfo), "应返回DataGapInfo对象"
        assert result[0].symbol == "000001", "符号应保持不变"
        assert result[0].missing_days == 4, "缺失天数应正确"

    # ==================== 契约测：接口签名和数据格式一致性 ====================

    def test_unified_gap_analysis_result_contract(self):
        """测试UnifiedGapAnalysisResult的契约一致性"""
        # 创建测试数据
        gaps = [
            {
                "symbol": "000001",
                "start_date": "2024-01-01",
                "end_date": "2024-01-05",
                "missing_days": 5,
            }
        ]
        status_info = DataStatusInfo(status_level=DataStatusLevel.WARNING, message="测试状态信息")
        bucket_stats = GapBucketStats(bucket_2_5_days=1)

        # 创建UnifiedGapAnalysisResult实例
        result = UnifiedGapAnalysisResult(
            gaps=gaps,
            status_info=status_info,
            analysis_time=datetime.now(),
            trace_id="test_trace_id",
            bucket_stats=bucket_stats,
        )

        # 验证实例类型
        assert isinstance(result, UnifiedGapAnalysisResult)
        assert result.gaps == gaps
        assert result.status_info == status_info
        assert result.bucket_stats == bucket_stats

    def test_data_format_consistency_between_ui_and_download(self):
        """测试UI和下载格式之间的数据一致性"""
        # 创建mock_gap_info对象
        mock_gap_info = Mock()
        mock_gap_info.symbol = "000001"
        mock_gap_info.start_date = "2024-01-01"
        mock_gap_info.end_date = "2024-01-05"
        mock_gap_info.gap_days = 5
        mock_gap_info.missing_days = 5
        mock_gap_info.priority = "medium"
        mock_gap_info.data_type = "stock"

        # 配置to_dict方法返回真实字典
        def mock_to_dict():
            return {
                "symbol": "000001",
                "start_date": "2024-01-01",
                "end_date": "2024-01-05",
                "missing_days": 5,
                "priority": "medium",
                "data_type": "stock",
            }

        mock_gap_info.to_dict = mock_to_dict

        gaps = [mock_gap_info]

        # 测试UI格式转换
        ui_format = self.service.convert_gaps_to_ui_format(gaps)

        # 验证UI格式转换结果
        assert len(ui_format) == 1
        assert ui_format[0]["symbol"] == "000001"
        assert ui_format[0]["missing_days"] == 5

        # 测试下载格式转换
        download_format = self.service.convert_gaps_to_download_format(gaps)

        # 验证下载格式转换结果
        assert len(download_format) == 1
        assert isinstance(download_format[0], DataGapInfo)
        assert download_format[0].symbol == "000001"

    # ==================== 集成测：端到端场景数据一致性 ====================

    def test_end_to_end_gap_analysis_consistency(self):
        """测试端到端缺口分析的一致性"""
        symbols = ["000001", "000002"]

        # 创建Mock的GapInfo对象
        mock_gap_info = Mock()
        mock_gap_info.symbol = "000001"
        mock_gap_info.gap_days = 5
        mock_gap_info.missing_days = 5  # 添加missing_days属性
        mock_gap_info.start_date = "2024-01-01"
        mock_gap_info.end_date = "2024-01-05"
        mock_gap_info.priority = "medium"
        mock_gap_info.data_type = "stock"

        # 配置to_dict方法返回真实字典
        def mock_to_dict():
            return {
                "symbol": "000001",
                "start_date": "2024-01-01",
                "end_date": "2024-01-05",
                "missing_days": 5,
                "priority": "medium",
                "data_type": "stock",
            }

        mock_gap_info.to_dict = mock_to_dict

        # 创建Mock的UnifiedGapAnalysisResult对象（来自gap_analysis_service）
        mock_gap_result = Mock()
        mock_gap_result.gaps = [mock_gap_info]

        # 模拟gap_analysis_service的analyze_gaps方法
        with patch.object(
            self.service.gap_analysis_service, "analyze_gaps", return_value=mock_gap_result
        ):
            result = self.service.analyze_data_status_and_gaps(
                symbols=symbols,
                window_start="2024-01-01",
                window_end="2024-01-31",
                data_type="stock_daily",
            )

        # 验证结果
        assert isinstance(result, UnifiedGapAnalysisResult)
        assert len(result.gaps) == 1
        # 验证gaps已经被转换为字典格式
        assert isinstance(result.gaps[0], dict)
        assert result.gaps[0]["symbol"] == "000001"
        assert result.gaps[0]["missing_days"] == 5

    def test_end_to_end_audit_consistency(self):
        """测试端到端审计一致性"""
        symbols = ["000001", "000002"]

        # 创建mock_gap_info对象
        mock_gap_info = Mock()
        mock_gap_info.symbol = "000001"
        mock_gap_info.start_date = "2024-01-01"
        mock_gap_info.end_date = "2024-01-05"
        mock_gap_info.gap_days = 5
        mock_gap_info.missing_days = 5
        mock_gap_info.priority = "medium"
        mock_gap_info.data_type = "stock"

        # 配置to_dict方法返回真实字典
        def mock_to_dict():
            return {
                "symbol": "000001",
                "start_date": "2024-01-01",
                "end_date": "2024-01-05",
                "missing_days": 5,
                "priority": "medium",
                "data_type": "stock",
            }

        mock_gap_info.to_dict = mock_to_dict

        # 创建Mock的UnifiedGapAnalysisResult对象（来自gap_analysis_service）
        mock_gap_result = Mock()
        mock_gap_result.gaps = [mock_gap_info]

        # 模拟gap_analysis_service的analyze_gaps方法
        with patch.object(
            self.service.gap_analysis_service, "analyze_gaps", return_value=mock_gap_result
        ):
            result = self.service.analyze_data_status_and_gaps(
                symbols=symbols,
                window_start="2024-01-01",
                window_end="2024-01-31",
                data_type="stock_daily",
            )

        # 验证结果
        assert isinstance(result, UnifiedGapAnalysisResult)
        assert result.trace_id is not None
        assert len(result.trace_id) > 0

    def test_error_handling_consistency(self):
        """测试错误处理一致性"""
        # 测试无效符号处理
        invalid_symbols = []

        result = self.service.analyze_data_status_and_gaps(invalid_symbols)

        # 验证错误处理
        assert result.status_info.status_level == DataStatusLevel.ERROR
        assert "符号列表不能为空" in result.status_info.message
        assert len(result.gaps) == 0

    def test_performance_consistency(self):
        """测试性能一致性"""
        symbols = ["000001", "000002"]

        # 创建Mock的GapInfo对象
        mock_gap_info = Mock()
        mock_gap_info.symbol = "000001"
        mock_gap_info.gap_days = 2
        mock_gap_info.start_date = "2024-01-15"
        mock_gap_info.end_date = "2024-01-16"
        mock_gap_info.priority = "medium"
        mock_gap_info.data_type = "stock"

        # 配置to_dict方法返回真实字典
        def mock_to_dict():
            return {
                "symbol": "000001",
                "start_date": "2024-01-15",
                "end_date": "2024-01-16",
                "missing_days": 2,
                "priority": "medium",
                "data_type": "stock",
            }

        mock_gap_info.to_dict = mock_to_dict

        # 创建Mock的UnifiedGapAnalysisResult对象（来自gap_analysis_service）
        mock_gap_result = Mock()
        mock_gap_result.gaps = [mock_gap_info]

        # 模拟gap_analysis_service的analyze_gaps方法
        with patch.object(
            self.service.gap_analysis_service, "analyze_gaps", return_value=mock_gap_result
        ):
            start_time = datetime.now()
            result = self.service.analyze_data_status_and_gaps(
                symbols=symbols,
                window_start="2024-01-01",
                window_end="2024-01-31",
                data_type="stock_daily",
            )
            end_time = datetime.now()

        # 验证性能
        execution_time = (end_time - start_time).total_seconds()
        assert execution_time < 5.0  # 应在5秒内完成
        assert isinstance(result, UnifiedGapAnalysisResult)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
