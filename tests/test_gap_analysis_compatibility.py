#!/usr/bin/env python3
"""
测试GapAnalysisService的CatalogService兼容接口

验证新增的标准化接口方法是否正常工作，确保与CatalogService的兼容性。
"""

from datetime import datetime
from unittest.mock import patch

import pytest

from services.gap_analysis_service import (
    GapAnalysisService,
    GapDataType,
    GapInfo,
    GateDecision,
    UnifiedGapAnalysisResult,
)


class TestGapAnalysisCompatibility:
    """测试GapAnalysisService兼容接口"""

    @pytest.fixture
    def mock_gap_service(self):
        """创建模拟的GapAnalysisService实例"""
        with (
            patch("services.gap_analysis_service.get_data_baseline_service"),
            patch("services.gap_analysis_service.UniverseResolver"),
            patch("services.gap_analysis_service.get_data_consistency_manager"),
            patch("services.gap_analysis_service.MetaManagerFactory"),
        ):
            service = GapAnalysisService(data_root="/tmp/test")
            return service

    def test_get_data_type_coverage_success(self, mock_gap_service):
        """测试get_data_type_coverage方法成功场景"""
        # 模拟analyze_gaps返回结果
        mock_result = UnifiedGapAnalysisResult(
            data_type="stock_daily",
            total_symbols=100,
            total_gaps=5,
            gaps=[],
            estimated_time_minutes=10.0,
            estimated_volume_mb=50,
            gate_decision=GateDecision.PASS,
            gate_message="Test gate message",
            diagnosis={},
            analysis_timestamp=datetime.now().isoformat(),
            trace_id="test-trace-123",
        )

        with patch.object(mock_gap_service, "analyze_gaps", return_value=mock_result):
            result = mock_gap_service.get_data_type_coverage(
                data_type="stock_daily",
                symbols=["000001", "000002"],
                start_date="2024-01-01",
                end_date="2024-01-31",
            )

        # 验证返回格式
        assert "data_type" in result
        assert "total_symbols" in result
        assert "symbols_with_gaps" in result
        assert "coverage_rate" in result
        assert "total_gaps" in result
        assert "estimated_volume_mb" in result
        assert "gate_decision" in result
        assert "analysis_timestamp" in result
        assert "trace_id" in result

        # 验证具体值
        assert result["data_type"] == "stock_daily"
        assert result["total_symbols"] == 100
        assert result["total_gaps"] == 5
        assert result["estimated_volume_mb"] == 50
        assert result["gate_decision"] == "pass"
        assert result["trace_id"] == "test-trace-123"

    def test_get_data_type_coverage_error(self, mock_gap_service):
        """测试get_data_type_coverage方法异常场景"""
        with patch.object(mock_gap_service, "analyze_gaps", side_effect=Exception("Test error")):
            result = mock_gap_service.get_data_type_coverage(data_type="invalid_type")

        # 验证错误处理
        assert result["data_type"] == "invalid_type"
        assert result["total_symbols"] == 0
        assert result["coverage_rate"] == 0.0
        assert result["gate_decision"] == "error"
        assert "error" in result

    def test_get_symbol_coverage_success(self, mock_gap_service):
        """测试get_symbol_coverage方法成功场景"""
        # 模拟缺口信息
        mock_gaps = [
            GapInfo(
                symbol="000001",
                data_type="stock_daily",
                start_date="2024-01-01",
                end_date="2024-01-05",
                gap_days=5,
                priority="high",
            )
        ]

        mock_result = UnifiedGapAnalysisResult(
            data_type="stock_daily",
            total_symbols=1,
            total_gaps=1,
            gaps=mock_gaps,
            estimated_time_minutes=5.0,
            estimated_volume_mb=10,
            gate_decision=GateDecision.PASS,
            gate_message="Test gate message",
            diagnosis={},
            analysis_timestamp=datetime.now().isoformat(),
            trace_id="test-trace-456",
        )

        with patch.object(mock_gap_service, "analyze_gaps", return_value=mock_result):
            result = mock_gap_service.get_symbol_coverage(
                symbol="000001",
                data_type="stock_daily",
                start_date="2024-01-01",
                end_date="2024-01-31",
            )

        # 验证返回格式
        assert "symbol" in result
        assert "data_type" in result
        assert "covered_ranges" in result
        assert "total_gaps" in result
        assert "coverage_rate" in result
        assert "analysis_timestamp" in result
        assert "trace_id" in result

        # 验证具体值
        assert result["symbol"] == "000001"
        assert result["data_type"] == "stock_daily"
        assert result["total_gaps"] == 1
        assert len(result["covered_ranges"]) == 1
        assert result["covered_ranges"][0]["start"] == "2024-01-01"
        assert result["covered_ranges"][0]["end"] == "2024-01-05"
        assert result["covered_ranges"][0]["gap_days"] == 5
        assert result["trace_id"] == "test-trace-456"

    def test_convert_string_to_gap_data_type(self, mock_gap_service):
        """测试数据类型转换方法"""
        # 测试已知类型
        assert (
            mock_gap_service._convert_string_to_gap_data_type("stock_daily")
            == GapDataType.STOCK_DAILY
        )
        assert mock_gap_service._convert_string_to_gap_data_type("stock") == GapDataType.STOCK_DAILY
        assert (
            mock_gap_service._convert_string_to_gap_data_type("fund_data") == GapDataType.FUND_DATA
        )
        assert mock_gap_service._convert_string_to_gap_data_type("fund") == GapDataType.FUND_DATA
        assert (
            mock_gap_service._convert_string_to_gap_data_type("index_daily")
            == GapDataType.INDEX_DAILY
        )
        assert mock_gap_service._convert_string_to_gap_data_type("index") == GapDataType.INDEX_DAILY

        # 测试大小写不敏感
        assert (
            mock_gap_service._convert_string_to_gap_data_type("STOCK_DAILY")
            == GapDataType.STOCK_DAILY
        )
        assert mock_gap_service._convert_string_to_gap_data_type("Stock") == GapDataType.STOCK_DAILY

        # 测试未知类型（应返回默认股票类型）
        assert (
            mock_gap_service._convert_string_to_gap_data_type("unknown_type")
            == GapDataType.STOCK_DAILY
        )

    def test_compatibility_interface_integration(self, mock_gap_service):
        """测试兼容接口的集成性"""
        # 验证方法存在且可调用
        assert hasattr(mock_gap_service, "get_data_type_coverage")
        assert hasattr(mock_gap_service, "get_symbol_coverage")
        assert hasattr(mock_gap_service, "_convert_string_to_gap_data_type")

        # 验证方法签名

        # get_data_type_coverage签名 - 直接测试方法存在性
        assert callable(getattr(mock_gap_service, "get_data_type_coverage", None))

        # 测试实际调用（简化版本）
        with patch.object(mock_gap_service, "analyze_gaps") as mock_analyze:
            mock_analyze.return_value = UnifiedGapAnalysisResult(
                data_type="test",
                total_symbols=1,
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=1.0,
                estimated_volume_mb=1,
                gate_decision=GateDecision.PASS,
                gate_message="test",
                diagnosis={},
                analysis_timestamp=datetime.now().isoformat(),
                trace_id="test",
            )
            result = mock_gap_service.get_data_type_coverage("stock_daily")
            assert "data_type" in result

        # get_symbol_coverage签名 - 直接测试方法存在性
        assert callable(getattr(mock_gap_service, "get_symbol_coverage", None))

        # 测试实际调用（简化版本）
        with patch.object(mock_gap_service, "analyze_gaps") as mock_analyze:
            mock_analyze.return_value = UnifiedGapAnalysisResult(
                data_type="test",
                total_symbols=1,
                total_gaps=0,
                gaps=[],
                estimated_time_minutes=1.0,
                estimated_volume_mb=1,
                gate_decision=GateDecision.PASS,
                gate_message="test",
                diagnosis={},
                analysis_timestamp=datetime.now().isoformat(),
                trace_id="test",
            )
            result = mock_gap_service.get_symbol_coverage("000001", "stock_daily")
            assert "symbol" in result
