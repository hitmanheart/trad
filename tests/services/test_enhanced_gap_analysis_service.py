#!/usr/bin/env python3
"""
增强缺口分析服务测试用例

验证基于数据状态的缺口计算逻辑：
1. 无数据状态的处理
2. 部分数据状态的处理
3. 完整数据状态的处理
4. 错误数据状态的处理
5. 过期数据状态的处理
6. 数据类型特殊逻辑
7. Gate策略应用
"""

import sys
from datetime import datetime
from unittest.mock import Mock, patch

import pytest

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from services.enhanced_gap_analysis_service import (
    EnhancedDataStatus,
    EnhancedGapAnalysisService,
    EnhancedGapInfo,
    get_enhanced_gap_analysis_service,
)
from services.gap_analysis_service import GapAnalysisResult, GateDecision
from trad_data.data_type_definitions import DataType
from trad_data.metadata.unified_data_meta_manager import (
    CoverageMetrics,
    DataQualityMetrics,
    DataStatus,
    DataStatusLevel,
    UnifiedDataGap,
)


class TestEnhancedGapAnalysisService:
    """增强缺口分析服务测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.service = EnhancedGapAnalysisService()
        self.test_symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        self.test_data_type = DataType.STOCK

    def teardown_method(self):
        """测试后置清理"""
        pass

    @pytest.fixture
    def mock_unified_manager(self):
        """模拟统一元数据管理器"""
        manager = Mock()
        manager.get_data_status = Mock()
        manager.get_coverage_metrics = Mock()
        manager.get_quality_metrics = Mock()
        manager.get_data_gaps = Mock()
        manager.get_expected_date_range = Mock()
        manager.get_lifecycle_info = Mock()
        manager.get_fund_info = Mock()
        return manager

    @pytest.fixture
    def mock_meta_factory(self, mock_unified_manager):
        """模拟元数据管理器工厂"""
        factory = Mock()
        factory.get_manager.return_value = mock_unified_manager
        return factory

    def test_service_initialization(self):
        """测试服务初始化"""
        service = EnhancedGapAnalysisService()
        assert service is not None
        assert hasattr(service, "status_strategies")
        assert hasattr(service, "type_handlers")
        assert len(service.status_strategies) == 5  # 五种状态
        assert DataType.STOCK in service.type_handlers

    def test_singleton_pattern(self):
        """测试单例模式"""
        service1 = get_enhanced_gap_analysis_service()
        service2 = get_enhanced_gap_analysis_service()
        assert service1 is service2

    @patch("services.enhanced_gap_analysis_service.MetaManagerFactory")
    def test_analyze_gaps_enhanced_success(self, mock_factory_class, mock_unified_manager):
        """测试增强缺口分析成功场景"""
        # 设置模拟
        mock_factory_class.return_value.get_manager.return_value = mock_unified_manager

        # 模拟数据状态返回
        mock_unified_manager.get_data_status.return_value = DataStatus.PARTIAL
        mock_unified_manager.get_coverage_metrics.return_value = {
            CoverageMetrics.SYMBOL_COVERAGE: 0.8,
            CoverageMetrics.DATE_COVERAGE: 0.9,
            CoverageMetrics.RECORD_COVERAGE: 0.85,
            CoverageMetrics.FILE_COVERAGE: 0.95,
        }
        mock_unified_manager.get_quality_metrics.return_value = DataQualityMetrics(
            coverage_metrics={
                CoverageMetrics.SYMBOL_COVERAGE: 0.8,
                CoverageMetrics.DATE_COVERAGE: 0.9,
            },
            status_level=DataStatusLevel.PARTIAL,
            error_count=0,
            warning_count=1,
        )
        mock_unified_manager.get_data_gaps.return_value = [
            UnifiedDataGap(
                data_type=DataType.STOCK,
                symbol="000001.SZ",
                missing_dates=[datetime(2024, 1, 1).date(), datetime(2024, 1, 2).date()],
                gap_type="continuous",
                severity="medium",
            )
        ]
        mock_unified_manager.get_expected_date_range.return_value = {
            "start": "2024-01-01",
            "end": "2024-12-31",
        }

        # 执行测试
        result = self.service.analyze_gaps_enhanced(
            symbols=self.test_symbols, data_type=self.test_data_type
        )

        # 验证结果
        assert isinstance(result, GapAnalysisResult)
        assert result.data_type == self.test_data_type.value
        assert result.total_symbols == len(self.test_symbols)
        assert result.gate_decision in [GateDecision.PASS, GateDecision.WARN]
        assert "enhanced_features" in result.diagnosis

    @patch("services.enhanced_gap_analysis_service.MetaManagerFactory")
    def test_analyze_gaps_enhanced_fallback(self, mock_factory_class):
        """测试增强分析失败时的降级处理"""
        # 设置模拟：让统一管理器抛出异常
        mock_factory_class.return_value.get_manager.side_effect = Exception("统一管理器不可用")

        # 模拟降级服务
        with patch.object(self.service, "fallback_service") as mock_fallback:
            mock_fallback.analyze_gaps.return_value = GapAnalysisResult(
                data_type=self.test_data_type.value,
                total_symbols=len(self.test_symbols),
                total_gaps=5,
                gaps=[],
                estimated_time_minutes=10.0,
                estimated_volume_mb=50,
                gate_decision=GateDecision.PASS,
                gate_message="降级服务处理",
                diagnosis={"status": "fallback"},
                trace_id="test-trace",
                analysis_timestamp=datetime.now().isoformat(),
                cache_hit=False,
            )

            # 执行测试
            result = self.service.analyze_gaps_enhanced(
                symbols=self.test_symbols, data_type=self.test_data_type
            )

            # 验证降级调用
            mock_fallback.analyze_gaps.assert_called_once()
            assert result.diagnosis["status"] == "fallback"

    def test_determine_enhanced_status(self):
        """测试增强状态判断"""
        # 测试无数据状态
        status = self.service._determine_enhanced_status(DataStatus.NO_DATA, None, None)
        assert status == EnhancedDataStatus.NO_DATA

        # 测试错误状态
        status = self.service._determine_enhanced_status(DataStatus.ERROR, None, None)
        assert status == EnhancedDataStatus.ERROR_DATA

        # 测试完整数据状态
        quality_metrics = Mock()
        quality_metrics.is_stale = False
        status = self.service._determine_enhanced_status(DataStatus.COMPLETE, None, quality_metrics)
        assert status == EnhancedDataStatus.COMPLETE_DATA

        # 测试过期数据状态
        quality_metrics.is_stale = True
        status = self.service._determine_enhanced_status(DataStatus.COMPLETE, None, quality_metrics)
        assert status == EnhancedDataStatus.STALE_DATA

        # 测试部分数据状态
        status = self.service._determine_enhanced_status(DataStatus.PARTIAL, None, None)
        assert status == EnhancedDataStatus.PARTIAL_DATA

    def test_group_symbols_by_status(self):
        """测试按状态分组标的"""
        status_results = {
            "000001.SZ": {"enhanced_status": EnhancedDataStatus.NO_DATA},
            "000002.SZ": {"enhanced_status": EnhancedDataStatus.PARTIAL_DATA},
            "600000.SH": {"enhanced_status": EnhancedDataStatus.COMPLETE_DATA},
        }

        groups = self.service._group_symbols_by_status(status_results)

        assert len(groups[EnhancedDataStatus.NO_DATA]) == 1
        assert "000001.SZ" in groups[EnhancedDataStatus.NO_DATA]
        assert len(groups[EnhancedDataStatus.PARTIAL_DATA]) == 1
        assert "000002.SZ" in groups[EnhancedDataStatus.PARTIAL_DATA]
        assert len(groups[EnhancedDataStatus.COMPLETE_DATA]) == 1
        assert "600000.SH" in groups[EnhancedDataStatus.COMPLETE_DATA]

    def test_handle_no_data_status(self, mock_unified_manager):
        """测试无数据状态处理"""
        # 设置模拟
        mock_unified_manager.get_expected_date_range.return_value = {
            "start": "2024-01-01",
            "end": "2024-12-31",
        }

        # 执行测试
        gaps = self.service._handle_no_data_status(
            symbols=["000001.SZ"],
            data_type=DataType.STOCK,
            unified_manager=mock_unified_manager,
            trace_id="test-trace",
        )

        # 验证结果
        assert len(gaps) == 1
        gap = gaps[0]
        assert isinstance(gap, EnhancedGapInfo)
        assert gap.symbol == "000001.SZ"
        assert gap.data_status == EnhancedDataStatus.NO_DATA
        assert gap.priority == "critical"
        assert gap.quality_score == 0.0
        assert gap.coverage_ratio == 0.0
        assert gap.metadata["complete_gap"] is True

    def test_handle_partial_data_status(self, mock_unified_manager):
        """测试部分数据状态处理"""
        # 设置模拟
        mock_unified_manager.get_data_gaps.return_value = [
            UnifiedDataGap(
                data_type=DataType.STOCK,
                symbol="000002.SZ",
                missing_dates=[datetime(2024, 1, 1).date(), datetime(2024, 1, 2).date()],
                gap_type="missing_range",
                severity="normal",
            )
        ]
        mock_unified_manager.get_coverage_metrics.return_value = {
            CoverageMetrics.SYMBOL_COVERAGE: 0.9,
            CoverageMetrics.DATE_COVERAGE: 0.85,
            CoverageMetrics.RECORD_COVERAGE: 0.9,
            CoverageMetrics.FILE_COVERAGE: 0.95,
        }

        # 执行测试
        gaps = self.service._handle_partial_data_status(
            symbols=["000002.SZ"],
            data_type=DataType.STOCK,
            unified_manager=mock_unified_manager,
            trace_id="test-trace",
        )

        # 验证结果
        assert len(gaps) == 1
        gap = gaps[0]
        assert isinstance(gap, EnhancedGapInfo)
        assert gap.symbol == "000002.SZ"
        assert gap.data_status == EnhancedDataStatus.PARTIAL_DATA
        assert gap.quality_score == 0.85
        assert gap.coverage_ratio == 0.9
        assert "original_gap_metadata" in gap.metadata

    def test_handle_complete_data_status(self, mock_unified_manager):
        """测试完整数据状态处理"""
        # 设置模拟：有质量问题的完整数据
        mock_unified_manager.get_quality_metrics.return_value = DataQualityMetrics(
            coverage_metrics={
                CoverageMetrics.SYMBOL_COVERAGE: 0.8,
                CoverageMetrics.DATE_COVERAGE: 0.7,
            },
            status_level=DataStatusLevel.COMPLETE,
            error_count=2,
            warning_count=3,
            quality_score=0.6,
        )
        mock_unified_manager.get_expected_date_range.return_value = {
            "start": "2024-01-01",
            "end": "2024-12-31",
        }

        # 执行测试
        gaps = self.service._handle_complete_data_status(
            symbols=["600000.SH"],
            data_type=DataType.STOCK,
            unified_manager=mock_unified_manager,
            trace_id="test-trace",
        )

        # 验证结果
        assert len(gaps) == 1
        gap = gaps[0]
        assert isinstance(gap, EnhancedGapInfo)
        assert gap.symbol == "600000.SH"
        assert gap.data_status == EnhancedDataStatus.COMPLETE_DATA
        assert gap.priority == "low"
        assert gap.coverage_ratio == 1.0
        assert gap.metadata["repair_needed"] is True

    def test_handle_error_data_status(self, mock_unified_manager):
        """测试错误数据状态处理"""
        # 设置模拟
        mock_unified_manager.get_expected_date_range.return_value = {
            "start": "2024-01-01",
            "end": "2024-12-31",
        }

        # 执行测试
        gaps = self.service._handle_error_data_status(
            symbols=["000003.SZ"],
            data_type=DataType.STOCK,
            unified_manager=mock_unified_manager,
            trace_id="test-trace",
        )

        # 验证结果
        assert len(gaps) == 1
        gap = gaps[0]
        assert isinstance(gap, EnhancedGapInfo)
        assert gap.symbol == "000003.SZ"
        assert gap.data_status == EnhancedDataStatus.ERROR_DATA
        assert gap.priority == "high"
        assert gap.quality_score == 0.0
        assert gap.coverage_ratio == 0.0
        assert gap.error_details["requires_full_reload"] is True
        assert gap.metadata["full_reload_required"] is True

    def test_handle_stale_data_status(self, mock_unified_manager):
        """测试过期数据状态处理"""
        # 设置模拟
        coverage_metrics = Mock()
        coverage_metrics.last_update_date = "2024-01-01"
        coverage_metrics.quality_score = 0.8
        coverage_metrics.coverage_ratio = 0.9
        mock_unified_manager.get_coverage_metrics.return_value = coverage_metrics

        # 执行测试
        gaps = self.service._handle_stale_data_status(
            symbols=["000004.SZ"],
            data_type=DataType.STOCK,
            unified_manager=mock_unified_manager,
            trace_id="test-trace",
        )

        # 验证结果
        assert len(gaps) == 1
        gap = gaps[0]
        assert isinstance(gap, EnhancedGapInfo)
        assert gap.symbol == "000004.SZ"
        assert gap.data_status == EnhancedDataStatus.STALE_DATA
        assert gap.priority == "normal"
        assert gap.start_date == "2024-01-01"
        assert gap.metadata["last_update"] == "2024-01-01"

    def test_stock_specific_logic(self, mock_unified_manager):
        """测试股票特殊处理逻辑"""
        # 创建测试缺口
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            data_type=DataType.STOCK.value,
            start_date="2024-01-01",
            end_date="2024-01-10",
            gap_days=10,
            priority="normal",
            data_status=EnhancedDataStatus.PARTIAL_DATA,
        )

        # 设置模拟
        mock_unified_manager.get_lifecycle_info.return_value = {
            "listing_date": "2020-01-01",
            "delisting_date": None,
            "suspension_periods": [],
        }

        # 执行测试
        enhanced_gaps = self.service._handle_stock_specific_logic(
            gaps=[gap], unified_manager=mock_unified_manager, trace_id="test-trace"
        )

        # 验证结果
        assert len(enhanced_gaps) == 1
        enhanced_gap = enhanced_gaps[0]
        assert enhanced_gap.metadata["lifecycle_adjusted"] is True
        assert "lifecycle_info" in enhanced_gap.metadata

    def test_estimate_download_time_enhanced(self):
        """测试增强下载时间估算"""
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="normal",
                data_status=EnhancedDataStatus.NO_DATA,
            ),
            EnhancedGapInfo(
                symbol="000002.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-05",
                gap_days=5,
                priority="normal",
                data_status=EnhancedDataStatus.PARTIAL_DATA,
            ),
        ]

        # 执行测试
        estimated_time = self.service._estimate_download_time_enhanced(gaps, DataType.STOCK)

        # 验证结果
        assert estimated_time > 0
        # 无数据状态应该比部分数据状态耗时更多
        # 10天无数据 + 5天部分数据，预期时间应该合理
        assert 0.5 < estimated_time < 5.0  # 合理的时间范围

    def test_estimate_data_volume_enhanced(self):
        """测试增强数据量估算"""
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="normal",
                data_status=EnhancedDataStatus.NO_DATA,
            )
        ]

        # 执行测试
        estimated_volume = self.service._estimate_data_volume_enhanced(gaps, DataType.STOCK)

        # 验证结果
        assert estimated_volume > 0
        # 10天股票数据，预期约20MB
        assert 15 <= estimated_volume <= 25

    def test_apply_enhanced_gate_strategy(self):
        """测试增强Gate策略"""
        # 测试正常情况
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="normal",
                data_status=EnhancedDataStatus.PARTIAL_DATA,
            )
        ]

        decision, message = self.service._apply_enhanced_gate_strategy(
            gaps, 10.0, 50, DataType.STOCK
        )
        assert decision == GateDecision.PASS

        # 测试错误数据过多的情况
        error_gaps = [
            EnhancedGapInfo(
                symbol=f"00000{i}.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="high",
                data_status=EnhancedDataStatus.ERROR_DATA,
            )
            for i in range(150)  # 超过100个错误
        ]

        decision, message = self.service._apply_enhanced_gate_strategy(
            error_gaps, 10.0, 50, DataType.STOCK
        )
        assert decision == GateDecision.BLOCK
        assert "错误数据过多" in message

        # 测试时间过长的情况
        decision, message = self.service._apply_enhanced_gate_strategy(
            gaps,
            150.0,
            50,
            DataType.STOCK,  # 超过120分钟
        )
        assert decision == GateDecision.WARN
        assert "预估下载时间过长" in message

        # 测试数据量过大的情况
        decision, message = self.service._apply_enhanced_gate_strategy(
            gaps,
            10.0,
            1500,
            DataType.STOCK,  # 超过1000MB
        )
        assert decision == GateDecision.WARN
        assert "预估数据量过大" in message

    def test_generate_enhanced_diagnosis(self):
        """测试增强诊断信息生成"""
        symbols = ["000001.SZ", "000002.SZ"]
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="high",
                data_status=EnhancedDataStatus.NO_DATA,
                quality_score=0.0,
                coverage_ratio=0.0,
            ),
            EnhancedGapInfo(
                symbol="000002.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-05",
                gap_days=5,
                priority="normal",
                data_status=EnhancedDataStatus.PARTIAL_DATA,
                quality_score=0.8,
                coverage_ratio=0.9,
            ),
        ]

        status_groups = {
            EnhancedDataStatus.NO_DATA: ["000001.SZ"],
            EnhancedDataStatus.PARTIAL_DATA: ["000002.SZ"],
            EnhancedDataStatus.COMPLETE_DATA: [],
            EnhancedDataStatus.ERROR_DATA: [],
            EnhancedDataStatus.STALE_DATA: [],
        }

        # 执行测试
        diagnosis = self.service._generate_enhanced_diagnosis(
            symbols, gaps, DataType.STOCK, status_groups, False
        )

        # 验证结果
        assert diagnosis["status"] == "success"
        assert diagnosis["analysis_method"] == "enhanced_gap_analysis"
        assert diagnosis["total_symbols"] == 2
        assert diagnosis["total_gaps"] == 2
        assert diagnosis["data_type"] == DataType.STOCK.value
        assert "status_distribution" in diagnosis
        assert "gap_priority_distribution" in diagnosis
        assert "quality_summary" in diagnosis
        assert "recommendations" in diagnosis
        assert "enhanced_features" in diagnosis

        # 验证质量汇总
        quality_summary = diagnosis["quality_summary"]
        assert quality_summary["average_quality_score"] == 0.4  # (0.0 + 0.8) / 2
        assert quality_summary["average_coverage_ratio"] == 0.45  # (0.0 + 0.9) / 2

        # 验证增强特性标记
        enhanced_features = diagnosis["enhanced_features"]
        assert enhanced_features["status_based_analysis"] is True
        assert enhanced_features["quality_assessment"] is True
        assert enhanced_features["lifecycle_awareness"] is True
        assert enhanced_features["type_specific_logic"] is True

    def test_calculate_trading_days_count(self):
        """测试交易日计算"""
        # 测试正常日期范围
        days = self.service._calculate_trading_days_count("2024-01-01", "2024-01-10")
        assert days > 0
        assert days <= 10  # 不会超过总天数

        # 测试相同日期
        days = self.service._calculate_trading_days_count("2024-01-01", "2024-01-01")
        assert days >= 0

        # 测试无效日期格式
        days = self.service._calculate_trading_days_count("invalid", "2024-01-01")
        assert days == 0

    def test_generate_recommendations(self):
        """测试建议生成"""
        gaps = [
            EnhancedGapInfo(
                symbol="000001.SZ",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                priority="critical",
                data_status=EnhancedDataStatus.NO_DATA,
            )
        ]

        status_groups = {
            EnhancedDataStatus.NO_DATA: ["000001.SZ"],
            EnhancedDataStatus.PARTIAL_DATA: [],
            EnhancedDataStatus.COMPLETE_DATA: [],
            EnhancedDataStatus.ERROR_DATA: ["000002.SZ"],
            EnhancedDataStatus.STALE_DATA: ["000003.SZ"],
        }

        # 执行测试
        recommendations = self.service._generate_recommendations(gaps, status_groups)

        # 验证结果
        assert len(recommendations) >= 3  # 至少有错误、无数据、过期数据的建议
        assert any("错误数据" in rec for rec in recommendations)
        assert any("无数据标的" in rec for rec in recommendations)
        assert any("过期数据" in rec for rec in recommendations)
        assert any("高优先级缺口" in rec for rec in recommendations)


class TestEnhancedGapInfoDataClass:
    """增强缺口信息数据类测试"""

    def test_enhanced_gap_info_creation(self):
        """测试增强缺口信息创建"""
        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            data_type=DataType.STOCK.value,
            start_date="2024-01-01",
            end_date="2024-01-10",
            gap_days=10,
            priority="high",
            data_status=EnhancedDataStatus.PARTIAL_DATA,
            quality_score=0.85,
            coverage_ratio=0.9,
        )

        # 验证基本属性
        assert gap.symbol == "000001.SZ"
        assert gap.data_type == DataType.STOCK.value
        assert gap.data_status == EnhancedDataStatus.PARTIAL_DATA
        assert gap.quality_score == 0.85
        assert gap.coverage_ratio == 0.9

        # 验证元数据自动更新
        assert gap.metadata["data_status"] == EnhancedDataStatus.PARTIAL_DATA.value
        assert gap.metadata["quality_score"] == 0.85
        assert gap.metadata["coverage_ratio"] == 0.9
        assert gap.metadata["enhanced_analysis"] is True

    def test_enhanced_gap_info_with_error_details(self):
        """测试带错误详情的增强缺口信息"""
        error_details = {
            "error_type": "data_corruption",
            "error_message": "File corrupted",
            "requires_full_reload": True,
        }

        gap = EnhancedGapInfo(
            symbol="000001.SZ",
            data_type=DataType.STOCK.value,
            start_date="2024-01-01",
            end_date="2024-01-10",
            gap_days=10,
            priority="high",
            data_status=EnhancedDataStatus.ERROR_DATA,
            error_details=error_details,
        )

        # 验证错误详情
        assert gap.error_details == error_details
        assert gap.error_details["requires_full_reload"] is True


class TestIntegrationScenarios:
    """集成测试场景"""

    def setup_method(self):
        """测试前置设置"""
        self.service = EnhancedGapAnalysisService()

    @patch("services.enhanced_gap_analysis_service.MetaManagerFactory")
    def test_mixed_data_status_scenario(self, mock_factory_class):
        """测试混合数据状态场景"""
        # 设置复杂的模拟场景
        mock_manager = Mock()
        mock_factory_class.return_value.get_manager.return_value = mock_manager

        # 模拟不同标的的不同状态
        def mock_get_data_status(symbol):
            status_map = {
                "000001.SZ": DataStatus.NO_DATA,
                "000002.SZ": DataStatus.PARTIAL,
                "600000.SH": DataStatus.COMPLETE,
                "000003.SZ": DataStatus.ERROR,
            }
            return status_map.get(symbol, DataStatus.PARTIAL)

        def mock_get_coverage_metrics(symbol):
            if symbol == "000001.SZ":
                return None  # 无数据
            elif symbol == "000002.SZ":
                return {
                    CoverageMetrics.SYMBOL_COVERAGE: 0.7,
                    CoverageMetrics.DATE_COVERAGE: 0.8,
                    CoverageMetrics.RECORD_COVERAGE: 0.75,
                    CoverageMetrics.FILE_COVERAGE: 0.9,
                }
            elif symbol == "600000.SH":
                return {
                    CoverageMetrics.SYMBOL_COVERAGE: 1.0,
                    CoverageMetrics.DATE_COVERAGE: 0.95,
                    CoverageMetrics.RECORD_COVERAGE: 1.0,
                    CoverageMetrics.FILE_COVERAGE: 1.0,
                }
            else:
                return None

        def mock_get_quality_metrics(symbol):
            if symbol == "600000.SH":
                return DataQualityMetrics(
                    coverage_metrics={
                        CoverageMetrics.SYMBOL_COVERAGE: 1.0,
                        CoverageMetrics.DATE_COVERAGE: 0.95,
                    },
                    status_level=DataStatusLevel.COMPLETE,
                    error_count=0,
                    warning_count=0,
                    quality_score=0.95,
                )
            elif symbol == "000002.SZ":
                return DataQualityMetrics(
                    coverage_metrics={
                        CoverageMetrics.SYMBOL_COVERAGE: 0.7,
                        CoverageMetrics.DATE_COVERAGE: 0.8,
                    },
                    status_level=DataStatusLevel.PARTIAL,
                    error_count=0,
                    warning_count=1,
                    quality_score=0.8,
                )
            else:
                return None

        def mock_get_data_gaps(symbol):
            if symbol == "000002.SZ":
                return [
                    UnifiedDataGap(
                        data_type=DataType.STOCK,
                        symbol="000002.SZ",
                        missing_dates=[datetime(2024, 1, i).date() for i in range(1, 16)],
                        gap_type="continuous",
                        severity="normal",
                    )
                ]
            else:
                return []

        def mock_get_expected_date_range(symbol):
            return {"start": "2024-01-01", "end": "2024-12-31"}

        # 设置所有模拟方法
        mock_manager.get_data_status.side_effect = mock_get_data_status
        mock_manager.get_coverage_metrics.side_effect = mock_get_coverage_metrics
        mock_manager.get_quality_metrics.side_effect = mock_get_quality_metrics
        mock_manager.get_data_gaps.side_effect = mock_get_data_gaps
        mock_manager.get_expected_date_range.side_effect = mock_get_expected_date_range
        mock_manager.get_lifecycle_info.return_value = None

        # 执行测试
        symbols = ["000001.SZ", "000002.SZ", "600000.SH", "000003.SZ"]
        result = self.service.analyze_gaps_enhanced(symbols=symbols, data_type=DataType.STOCK)

        # 验证结果
        assert isinstance(result, GapAnalysisResult)
        assert result.total_symbols == 4
        assert result.total_gaps >= 2  # 至少无数据和部分数据会产生缺口

        # 验证诊断信息包含状态分布
        assert "status_distribution" in result.diagnosis
        status_dist = result.diagnosis["status_distribution"]
        assert status_dist["no_data"] >= 1
        assert status_dist["partial_data"] >= 1
        assert status_dist["error_data"] >= 1

    @patch("services.enhanced_gap_analysis_service.audit_logger")
    def test_audit_logging_integration(self, mock_audit_logger):
        """测试审计日志集成"""
        with patch("services.enhanced_gap_analysis_service.MetaManagerFactory") as mock_factory:
            # 设置基本模拟
            mock_manager = Mock()
            mock_factory.return_value.get_manager.return_value = mock_manager
            mock_manager.get_data_status.return_value = DataStatus.PARTIAL
            mock_manager.get_coverage_metrics.return_value = {
                CoverageMetrics.SYMBOL_COVERAGE: 0.8,
                CoverageMetrics.DATE_COVERAGE: 0.9,
                CoverageMetrics.RECORD_COVERAGE: 0.85,
                CoverageMetrics.FILE_COVERAGE: 0.95,
            }
            mock_manager.get_quality_metrics.return_value = DataQualityMetrics(
                coverage_metrics={
                    CoverageMetrics.SYMBOL_COVERAGE: 0.8,
                    CoverageMetrics.DATE_COVERAGE: 0.9,
                },
                status_level=DataStatusLevel.PARTIAL,
                error_count=0,
                warning_count=0,
                quality_score=0.9,
            )
            mock_manager.get_data_gaps.return_value = []

            # 执行测试
            result = self.service.analyze_gaps_enhanced(
                symbols=["000001.SZ"], data_type=DataType.STOCK
            )

            # 验证审计日志调用
            assert mock_audit_logger.log.call_count >= 2  # 至少开始和成功日志

            # 验证日志内容
            calls = mock_audit_logger.log.call_args_list
            start_call = calls[0]
            assert start_call[1]["stage"] == "enhanced_gap_analysis"
            assert start_call[1]["event"] == "analysis_started"

            success_call = calls[-1]
            assert success_call[1]["stage"] == "enhanced_gap_analysis"
            assert success_call[1]["event"] == "enhanced_analysis_success"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
