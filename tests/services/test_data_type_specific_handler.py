#!/usr/bin/env python3
"""
数据类型特殊处理逻辑服务测试

测试内容：
1. 各数据类型处理器的初始化和配置
2. 数据类型特定验证规则
3. 生命周期调整逻辑
4. 优先级评分计算
5. Gate策略应用
6. 处理时间和数据量估算
7. 统一管理器的集成功能
"""

import sys
from datetime import date
from unittest.mock import patch

import pytest

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from services.data_type_specific_handler import (
    DataTypeCategory,
    DataTypeConfig,
    DataTypeSpecificHandler,
    FundDataTypeHandler,
    IndexDataTypeHandler,
    LifecycleInfo,
    StockDataTypeHandler,
    get_data_type_specific_handler,
)
from services.enhanced_gap_analysis_service import EnhancedDataStatus, EnhancedGapInfo
from services.gap_analysis_service import GateDecision
from trad_data.data_type_definitions import DataType


class TestDataTypeConfig:
    """测试数据类型配置"""

    def test_config_initialization(self):
        """测试配置初始化"""
        config = DataTypeConfig(
            category=DataTypeCategory.STOCK,
            expected_trading_days_per_year=250,
            min_symbols_threshold=3000,
        )

        assert config.category == DataTypeCategory.STOCK
        assert config.expected_trading_days_per_year == 250
        assert config.min_symbols_threshold == 3000
        assert config.quality_check_enabled is True  # 默认值
        assert config.special_validation_rules == []  # 默认空列表
        assert config.priority_adjustment_rules == {}  # 默认空字典

    def test_config_with_custom_rules(self):
        """测试带自定义规则的配置"""
        validation_rules = ["rule1", "rule2"]
        priority_rules = {"high_priority": {"multiplier": 1.5}}

        config = DataTypeConfig(
            category=DataTypeCategory.FUND,
            special_validation_rules=validation_rules,
            priority_adjustment_rules=priority_rules,
        )

        assert config.special_validation_rules == validation_rules
        assert config.priority_adjustment_rules == priority_rules


class TestLifecycleInfo:
    """测试生命周期信息"""

    def test_lifecycle_info_initialization(self):
        """测试生命周期信息初始化"""
        lifecycle = LifecycleInfo(
            symbol="000001",
            list_date=date(2020, 1, 1),
            delist_date=date(2025, 12, 31),
            status="active",
        )

        assert lifecycle.symbol == "000001"
        assert lifecycle.list_date == date(2020, 1, 1)
        assert lifecycle.delist_date == date(2025, 12, 31)
        assert lifecycle.status == "active"
        assert lifecycle.suspend_periods == []  # 默认空列表

    def test_is_active_on_date(self):
        """测试指定日期活跃状态检查"""
        lifecycle = LifecycleInfo(
            symbol="000001",
            list_date=date(2020, 1, 1),
            delist_date=date(2025, 12, 31),
            suspend_periods=[(date(2022, 6, 1), date(2022, 6, 30))],
        )

        # 上市前
        assert not lifecycle.is_active_on_date(date(2019, 12, 31))

        # 正常交易期间
        assert lifecycle.is_active_on_date(date(2021, 6, 15))

        # 停牌期间
        assert not lifecycle.is_active_on_date(date(2022, 6, 15))

        # 退市后
        assert not lifecycle.is_active_on_date(date(2026, 1, 1))

    def test_get_active_days_in_range(self):
        """测试获取范围内活跃天数"""
        lifecycle = LifecycleInfo(
            symbol="000001",
            list_date=date(2020, 1, 1),
            suspend_periods=[(date(2020, 1, 10), date(2020, 1, 12))],  # 停牌3天
        )

        # 测试包含停牌期间的范围
        active_days = lifecycle.get_active_days_in_range(date(2020, 1, 1), date(2020, 1, 15))

        # 总共15天，减去停牌的3天
        assert active_days == 12


class TestStockDataTypeHandler:
    """测试股票数据类型处理器"""

    def setup_method(self):
        """测试前准备"""
        self.handler = StockDataTypeHandler()
        self.sample_gap = EnhancedGapInfo(
            symbol="000001",
            start_date="2024-01-01",
            end_date="2024-01-10",
            gap_days=10,
            data_status=EnhancedDataStatus.NO_DATA,
            priority="medium",
            metadata={},
        )

    def test_handler_initialization(self):
        """测试处理器初始化"""
        assert self.handler.config.category == DataTypeCategory.STOCK
        assert self.handler.config.expected_trading_days_per_year == 250
        assert self.handler.config.min_symbols_threshold == 3000
        assert self.handler.config.supports_lifecycle_check is True
        assert "check_price_continuity" in self.handler.config.special_validation_rules

    def test_validate_data_specific(self):
        """测试股票数据特定验证"""
        # 模拟数据
        data = {"price": 10.0, "volume": 1000000}

        # 由于验证方法是简化实现，应该返回空错误列表
        errors = self.handler.validate_data_specific(data, "000001")
        assert isinstance(errors, list)

    def test_adjust_gap_for_lifecycle(self):
        """测试股票生命周期调整"""
        lifecycle = LifecycleInfo(
            symbol="000001",
            list_date=date(2024, 1, 1),
            suspend_periods=[(date(2024, 1, 5), date(2024, 1, 7))],  # 停牌3天
        )

        adjusted_gap = self.handler.adjust_gap_for_lifecycle(self.sample_gap, lifecycle)

        # 检查是否添加了生命周期调整标记
        assert "lifecycle_adjusted" in adjusted_gap.metadata
        assert "active_days" in adjusted_gap.metadata

    def test_calculate_priority_score(self):
        """测试优先级评分计算"""
        score = self.handler.calculate_priority_score(self.sample_gap)

        assert isinstance(score, float)
        assert 0 <= score <= 3.0  # 评分应该在合理范围内

    def test_estimate_processing_time(self):
        """测试处理时间估算"""
        gaps = [self.sample_gap]
        time_estimate = self.handler.estimate_processing_time(gaps)

        assert isinstance(time_estimate, float)
        assert time_estimate > 0

    def test_estimate_data_volume(self):
        """测试数据量估算"""
        gaps = [self.sample_gap]
        volume_estimate = self.handler.estimate_data_volume(gaps)

        assert isinstance(volume_estimate, int)
        assert volume_estimate > 0

    def test_apply_gate_strategy(self):
        """测试Gate策略应用"""
        gaps = [self.sample_gap]
        estimated_time = self.handler.estimate_processing_time(gaps)
        estimated_volume = self.handler.estimate_data_volume(gaps)

        decision, reason = self.handler.apply_gate_strategy(gaps, estimated_time, estimated_volume)

        assert isinstance(decision, GateDecision)
        assert isinstance(reason, str)
        assert len(reason) > 0

    def test_special_stock_identification(self):
        """测试特殊股票识别"""
        # 测试ST股票识别
        assert self.handler._is_st_stock("ST000001")
        assert self.handler._is_st_stock("*ST000001")
        assert not self.handler._is_st_stock("000001")


class TestFundDataTypeHandler:
    """测试资金数据类型处理器"""

    def setup_method(self):
        """测试前准备"""
        self.handler = FundDataTypeHandler()
        self.sample_gap = EnhancedGapInfo(
            symbol="000001",
            data_type=DataType.FUND_DATA.value,
            start_date="2024-01-01",
            end_date="2024-01-10",
            gap_days=10,
            data_status=EnhancedDataStatus.PARTIAL_DATA,
            priority="medium",
            metadata={},
        )

    def test_handler_initialization(self):
        """测试处理器初始化"""
        assert self.handler.config.category == DataTypeCategory.FUND
        assert self.handler.config.min_symbols_threshold == 1000
        assert self.handler.config.supports_realtime_update is False
        assert "validate_fund_flow_consistency" in self.handler.config.special_validation_rules

    def test_calculate_priority_score(self):
        """测试资金数据优先级评分"""
        score = self.handler.calculate_priority_score(self.sample_gap)

        assert isinstance(score, float)
        assert 0 <= score <= 2.5  # 资金数据评分上限较低

    def test_main_board_stock_identification(self):
        """测试主板股票识别"""
        assert self.handler._is_main_board_stock("600000")  # 沪市主板
        assert self.handler._is_main_board_stock("000001")  # 深市主板
        assert not self.handler._is_main_board_stock("300001")  # 创业板
        assert not self.handler._is_main_board_stock("688001")  # 科创板


class TestIndexDataTypeHandler:
    """测试指数数据类型处理器"""

    def setup_method(self):
        """测试前准备"""
        self.handler = IndexDataTypeHandler()
        self.sample_gap = EnhancedGapInfo(
            symbol="000001",
            data_type=DataType.INDEX_DAILY.value,
            start_date="2024-01-01",
            end_date="2024-01-05",
            gap_days=5,
            data_status=EnhancedDataStatus.ERROR_DATA,
            priority="high",
            metadata={},
        )

    def test_handler_initialization(self):
        """测试处理器初始化"""
        assert self.handler.config.category == DataTypeCategory.INDEX
        assert self.handler.config.min_symbols_threshold == 10
        assert self.handler.config.supports_lifecycle_check is False
        assert "validate_index_calculation" in self.handler.config.special_validation_rules

    def test_adjust_gap_for_lifecycle(self):
        """测试指数生命周期调整（应该不调整）"""
        lifecycle = LifecycleInfo(symbol="000001")
        adjusted_gap = self.handler.adjust_gap_for_lifecycle(self.sample_gap, lifecycle)

        # 指数数据不应该进行生命周期调整
        assert "index_no_lifecycle_adjustment" in adjusted_gap.metadata

    def test_calculate_priority_score(self):
        """测试指数优先级评分"""
        score = self.handler.calculate_priority_score(self.sample_gap)

        assert isinstance(score, float)
        assert 0 <= score <= 2.0  # 指数数据评分上限最低

    def test_major_index_identification(self):
        """测试主要指数识别"""
        assert self.handler._is_major_index("000001")  # 上证指数
        assert self.handler._is_major_index("399001")  # 深证成指
        assert self.handler._is_major_index("000300")  # 沪深300
        assert not self.handler._is_major_index("999999")  # 非主要指数

    def test_sector_index_identification(self):
        """测试行业指数识别"""
        assert self.handler._is_sector_index("399101")  # 深证行业指数格式
        assert not self.handler._is_sector_index("000001")  # 非行业指数
        assert not self.handler._is_sector_index("39910")  # 长度不对


class TestDataTypeSpecificHandler:
    """测试数据类型特殊处理统一管理器"""

    def setup_method(self):
        """测试前准备"""
        self.handler = DataTypeSpecificHandler()
        self.sample_gaps = [
            EnhancedGapInfo(
                symbol="000001",
                data_type=DataType.STOCK.value,
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                data_status=EnhancedDataStatus.NO_DATA,
                priority="high",
                metadata={},
            ),
            EnhancedGapInfo(
                symbol="000002",
                data_type=DataType.STOCK.value,
                start_date="2024-01-05",
                end_date="2024-01-15",
                gap_days=11,
                data_status=EnhancedDataStatus.PARTIAL_DATA,
                priority="medium",
                metadata={},
            ),
        ]

    def test_handler_initialization(self):
        """测试管理器初始化"""
        assert len(self.handler.handlers) == 3  # 股票、资金、指数
        assert DataTypeCategory.STOCK in self.handler.handlers
        assert DataTypeCategory.FUND in self.handler.handlers
        assert DataTypeCategory.INDEX in self.handler.handlers

        # 检查数据类型映射
        assert DataType.STOCK in self.handler.data_type_mapping
        assert DataType.FUND_DATA in self.handler.data_type_mapping
        assert DataType.INDEX_DAILY in self.handler.data_type_mapping

    def test_get_handler(self):
        """测试获取处理器"""
        # 测试股票数据类型
        stock_handler = self.handler.get_handler(DataType.STOCK)
        assert isinstance(stock_handler, StockDataTypeHandler)

        # 测试资金数据类型
        fund_handler = self.handler.get_handler(DataType.FUND_DATA)
        assert isinstance(fund_handler, FundDataTypeHandler)

        # 测试指数数据类型
        index_handler = self.handler.get_handler(DataType.INDEX_DAILY)
        assert isinstance(index_handler, IndexDataTypeHandler)

        # 测试不支持的数据类型
        unknown_handler = self.handler.get_handler(DataType.NEWS)
        assert unknown_handler is None

    def test_validate_data_with_specific_rules(self):
        """测试使用特定规则验证数据"""
        data = {"price": 10.0, "volume": 1000000}

        # 测试股票数据验证
        errors = self.handler.validate_data_with_specific_rules(DataType.STOCK, data, "000001")
        assert isinstance(errors, list)

        # 测试不支持的数据类型
        errors = self.handler.validate_data_with_specific_rules(DataType.NEWS, data, "000001")
        assert errors == []

    def test_adjust_gaps_with_lifecycle(self):
        """测试使用生命周期调整缺口"""
        lifecycle_infos = {
            "000001": LifecycleInfo(symbol="000001", list_date=date(2024, 1, 1)),
            "000002": LifecycleInfo(symbol="000002", list_date=date(2023, 1, 1)),
        }

        adjusted_gaps = self.handler.adjust_gaps_with_lifecycle(
            DataType.STOCK, self.sample_gaps, lifecycle_infos
        )

        assert len(adjusted_gaps) == len(self.sample_gaps)
        # 检查是否添加了生命周期调整信息
        for gap in adjusted_gaps:
            if gap.symbol in lifecycle_infos:
                assert (
                    "lifecycle_adjusted" in gap.metadata
                    or "fund_lifecycle_adjusted" in gap.metadata
                )

    def test_calculate_priority_scores(self):
        """测试计算优先级评分"""
        scores = self.handler.calculate_priority_scores(DataType.STOCK, self.sample_gaps)

        assert len(scores) == len(self.sample_gaps)
        for __symbol, score in scores.items():
            assert isinstance(score, float)
            assert score > 0

    def test_apply_gate_strategies(self):
        """测试应用Gate策略"""
        decision, reason = self.handler.apply_gate_strategies(DataType.STOCK, self.sample_gaps)

        assert isinstance(decision, GateDecision)
        assert isinstance(reason, str)
        assert len(reason) > 0

    def test_get_processing_estimates(self):
        """测试获取处理估算"""
        estimates = self.handler.get_processing_estimates(DataType.STOCK, self.sample_gaps)

        assert "estimated_time" in estimates
        assert "estimated_volume" in estimates
        assert isinstance(estimates["estimated_time"], float)
        assert isinstance(estimates["estimated_volume"], int)
        assert estimates["estimated_time"] > 0
        assert estimates["estimated_volume"] > 0

    def test_get_config_for_data_type(self):
        """测试获取数据类型配置"""
        # 测试支持的数据类型
        config = self.handler.get_config_for_data_type(DataType.STOCK)
        assert isinstance(config, DataTypeConfig)
        assert config.category == DataTypeCategory.STOCK

        # 测试不支持的数据类型
        config = self.handler.get_config_for_data_type(DataType.NEWS)
        assert config is None

    def test_get_supported_data_types(self):
        """测试获取支持的数据类型"""
        supported_types = self.handler.get_supported_data_types()

        assert isinstance(supported_types, list)
        assert len(supported_types) > 0
        assert DataType.STOCK in supported_types
        assert DataType.FUND_DATA in supported_types
        assert DataType.INDEX_DAILY in supported_types

    @patch("services.data_type_specific_handler.audit_logger")
    @patch("services.data_type_specific_handler.generate_trace_id")
    def test_generate_processing_report(self, mock_trace_id, mock_audit_logger):
        """测试生成处理报告"""
        mock_trace_id.return_value = "test-trace-123"
        trace_id = "test-trace-123"

        report = self.handler.generate_processing_report(DataType.STOCK, self.sample_gaps, trace_id)

        # 检查报告结构
        assert "trace_id" in report
        assert "data_type" in report
        assert "handler_category" in report
        assert "total_gaps" in report
        assert "total_gap_days" in report
        assert "estimated_processing_time_minutes" in report
        assert "estimated_data_volume_mb" in report
        assert "status_statistics" in report
        assert "gate_decision" in report
        assert "gate_reason" in report
        assert "handler_config" in report
        assert "timestamp" in report

        # 检查数据正确性
        assert report["trace_id"] == trace_id
        assert report["data_type"] == DataType.STOCK.value
        assert report["handler_category"] == DataTypeCategory.STOCK.value
        assert report["total_gaps"] == len(self.sample_gaps)
        assert report["total_gap_days"] == sum(gap.gap_days for gap in self.sample_gaps)

        # 检查审计日志调用
        mock_audit_logger.info.assert_called_once()

    def test_unsupported_data_type_report(self):
        """测试不支持数据类型的报告生成"""
        report = self.handler.generate_processing_report(
            DataType.NEWS, self.sample_gaps, "test-trace"
        )

        assert "error" in report
        assert report["error"] == "不支持的数据类型"


class TestSingletonPattern:
    """测试单例模式"""

    def test_singleton_instance(self):
        """测试单例实例"""
        handler1 = get_data_type_specific_handler()
        handler2 = get_data_type_specific_handler()

        assert handler1 is handler2
        assert isinstance(handler1, DataTypeSpecificHandler)


class TestIntegrationScenarios:
    """测试集成场景"""

    def setup_method(self):
        """测试前准备"""
        self.handler = DataTypeSpecificHandler()

    def test_complete_stock_processing_workflow(self):
        """测试完整的股票数据处理工作流"""
        # 准备测试数据
        gaps = [
            EnhancedGapInfo(
                symbol="000001",
                start_date="2024-01-01",
                end_date="2024-01-10",
                gap_days=10,
                data_status=EnhancedDataStatus.NO_DATA,
                priority="high",
                metadata={},
            )
        ]

        lifecycle_infos = {
            "000001": LifecycleInfo(symbol="000001", list_date=date(2023, 1, 1), status="active")
        }

        # 1. 数据验证
        data = {"price": 10.0, "volume": 1000000}
        validation_errors = self.handler.validate_data_with_specific_rules(
            DataType.STOCK, data, "000001"
        )
        assert isinstance(validation_errors, list)

        # 2. 生命周期调整
        adjusted_gaps = self.handler.adjust_gaps_with_lifecycle(
            DataType.STOCK, gaps, lifecycle_infos
        )
        assert len(adjusted_gaps) == 1

        # 3. 优先级评分
        priority_scores = self.handler.calculate_priority_scores(DataType.STOCK, adjusted_gaps)
        assert "000001" in priority_scores

        # 4. Gate策略
        gate_decision, gate_reason = self.handler.apply_gate_strategies(
            DataType.STOCK, adjusted_gaps
        )
        assert isinstance(gate_decision, GateDecision)

        # 5. 处理估算
        estimates = self.handler.get_processing_estimates(DataType.STOCK, adjusted_gaps)
        assert "estimated_time" in estimates
        assert "estimated_volume" in estimates

        # 6. 生成报告
        report = self.handler.generate_processing_report(
            DataType.STOCK, adjusted_gaps, "test-trace-123"
        )
        assert "total_gaps" in report
        assert report["total_gaps"] == 1

    def test_mixed_data_types_processing(self):
        """测试混合数据类型处理"""
        # 测试不同数据类型的配置获取
        stock_config = self.handler.get_config_for_data_type(DataType.STOCK)
        fund_config = self.handler.get_config_for_data_type(DataType.FUND_DATA)
        index_config = self.handler.get_config_for_data_type(DataType.INDEX_DAILY)

        assert stock_config.category == DataTypeCategory.STOCK
        assert fund_config.category == DataTypeCategory.FUND
        assert index_config.category == DataTypeCategory.INDEX

        # 验证不同数据类型的配置差异
        assert stock_config.min_symbols_threshold > fund_config.min_symbols_threshold
        assert fund_config.min_symbols_threshold > index_config.min_symbols_threshold

        assert stock_config.supports_lifecycle_check
        assert fund_config.supports_lifecycle_check
        assert not index_config.supports_lifecycle_check

    def test_error_handling_scenarios(self):
        """测试错误处理场景"""
        # 测试无效数据类型
        handler = self.handler.get_handler(DataType.NEWS)
        assert handler is None

        # 测试空缺口列表
        empty_gaps = []
        estimates = self.handler.get_processing_estimates(DataType.STOCK, empty_gaps)
        assert estimates["estimated_time"] == 0.0
        assert estimates["estimated_volume"] == 0

        # 测试生命周期调整异常处理
        invalid_gap = EnhancedGapInfo(
            symbol="000001",
            start_date="invalid-date",
            end_date="2024-01-10",
            gap_days=10,
            data_status=EnhancedDataStatus.NO_DATA,
            priority="high",
            metadata={},
        )

        lifecycle_infos = {"000001": LifecycleInfo(symbol="000001")}

        # 应该能够处理无效日期而不崩溃
        adjusted_gaps = self.handler.adjust_gaps_with_lifecycle(
            DataType.STOCK, [invalid_gap], lifecycle_infos
        )
        assert len(adjusted_gaps) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
