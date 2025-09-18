#!/usr/bin/env python3
"""
统一数据状态服务测试模块

测试UnifiedDataStatusService的核心功能，包括：
- 数据状态检测和缓存
- 缺口分析功能
- 快速状态检查
- 与DataGapPlanner的集成
- 错误处理和边界条件
"""

import sys
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.gap_analysis_service import (
    GapInfo,
    GateDecision,
    UnifiedGapAnalysisResult as GapServiceResult,
    get_gap_analysis_service,
)
from services.unified_data_status_service import (
    DataGapInfo,
    DataStatusInfo,
    DataStatusLevel,
    UnifiedDataStatusService,
    UnifiedGapAnalysisResult as GapAnalysisResult,
)
from trad_data.data_type_definitions import DataType


class TestUnifiedDataStatusService:
    """统一数据状态服务测试类"""

    def setup_method(self):
        """测试前准备"""
        # 创建模拟的GapAnalysisService
        self.mock_gap_service = Mock(spec=get_gap_analysis_service())

        # 创建服务实例
        self.service = UnifiedDataStatusService()
        self.service.gap_analysis_service = self.mock_gap_service

        # 清理缓存
        self.service._status_cache.clear()

    def test_initialization(self):
        """测试初始化"""
        # 测试默认初始化
        service = UnifiedDataStatusService()
        assert service.gap_analysis_service is not None
        assert isinstance(service._status_cache, dict)

        # 测试带参数初始化
        assert self.service.gap_analysis_service is self.mock_gap_service
        assert len(self.service._status_cache) == 0

    def test_analyze_data_status_and_gaps_success(self):
        """测试成功的数据状态和缺口分析"""
        # 准备测试数据
        symbols = ["000001", "000002"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        # 模拟GapAnalysisService返回结果
        mock_gaps = [
            GapInfo(
                symbol="000001",
                data_type=DataType.STOCK,
                start_date="2024-01-15",
                end_date="2024-01-20",
                gap_days=4,
                priority="high",
            ),
            GapInfo(
                symbol="000002",
                data_type=DataType.STOCK,
                start_date="2024-01-25",
                end_date="2024-01-30",
                gap_days=4,
                priority="medium",
            ),
        ]

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=2,
            total_gaps=len(mock_gaps),
            gaps=mock_gaps,
            estimated_time_minutes=5.0,
            estimated_volume_mb=100,
            gate_decision=GateDecision.PASS,
            gate_message="正常处理",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        # 执行测试
        result = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start=start_date, window_end=end_date
        )

        # 验证结果
        assert isinstance(result, GapAnalysisResult)
        assert result.status_info.status_level == DataStatusLevel.WARNING  # 有缺口但不严重
        assert len(result.gaps) == 2
        assert result.status_info.total_symbols == 2
        assert result.status_info.symbols_with_gaps == 2
        assert result.status_info.total_missing_days == 8

        # 验证缺口信息 - 现在gaps是字典格式
        gap1 = result.status_info.gaps[0]
        assert gap1["symbol"] == "000001"
        # 注意：convert_gaps_to_ui_format将gap_days转换为missing_days
        assert gap1["missing_days"] == 4

        # 验证GapAnalysisService被正确调用
        from unittest.mock import ANY

        self.mock_gap_service.analyze_gaps.assert_called_once_with(
            symbols=symbols, data_type=DataType.STOCK, use_full_market=False, trace_id=ANY
        )

    def test_analyze_data_status_no_gaps(self):
        """测试无缺口的数据状态分析"""
        symbols = ["000001", "000002"]

        # 模拟无缺口情况
        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=2,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="无缺口数据",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        result = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证结果
        assert isinstance(result, GapAnalysisResult)
        assert result.status_info.status_level == DataStatusLevel.GOOD
        assert len(result.gaps) == 0
        assert result.status_info.total_symbols == 2
        assert result.status_info.symbols_with_gaps == 0
        assert result.status_info.total_missing_days == 0
        assert "数据完整" in result.status_info.message

    def test_analyze_data_status_critical_gaps(self):
        """测试严重缺口的数据状态分析"""
        symbols = ["000001"]

        # 模拟严重缺口（大量缺失天数）
        mock_gaps = [
            GapInfo(
                symbol="000001",
                data_type=DataType.STOCK,
                start_date="2024-01-01",
                end_date="2024-01-31",
                gap_days=22,  # 超过20天
                priority="critical",
            )
        ]

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=1,
            total_gaps=len(mock_gaps),
            gaps=mock_gaps,
            estimated_time_minutes=10.0,
            estimated_volume_mb=200,
            gate_decision=GateDecision.WARN,
            gate_message="存在严重缺口",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        result = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证结果
        assert isinstance(result, GapAnalysisResult)
        assert result.status_info.status_level == DataStatusLevel.ERROR
        assert "严重缺口" in result.status_info.message
        assert result.status_info.symbols_with_gaps == 1
        assert result.status_info.total_missing_days == 22

    def test_get_quick_status_success(self):
        """测试快速状态检查成功"""
        symbols = ["000001", "000002"]

        # 模拟少量缺口
        mock_gaps = [
            GapInfo(
                symbol="000001",
                data_type=DataType.STOCK,
                start_date="2024-01-15",
                end_date="2024-01-16",
                gap_days=2,
                priority="low",
            )
        ]

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=2,
            total_gaps=len(mock_gaps),
            gaps=mock_gaps,
            estimated_time_minutes=2.0,
            estimated_volume_mb=50,
            gate_decision=GateDecision.PASS,
            gate_message="少量缺口",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        result = self.service.get_quick_status(symbols=symbols)

        # 验证结果
        assert isinstance(result, DataStatusInfo)
        assert result.status_level == DataStatusLevel.WARNING
        assert len(result.gaps) == 1

        # 验证GapAnalysisService被正确调用
        self.mock_gap_service.analyze_gaps.assert_called_once()

    def test_cache_functionality(self):
        """测试缓存功能"""
        symbols = ["000001"]
        start_date = "2024-01-01"
        end_date = "2024-01-31"

        # 模拟返回结果
        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="无缺口数据",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        # 第一次调用
        result1 = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start=start_date, window_end=end_date
        )

        # 第二次调用（应该使用缓存）
        result2 = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start=start_date, window_end=end_date
        )

        # 验证只调用了一次GapAnalysisService
        assert self.mock_gap_service.analyze_gaps.call_count == 1

        # 验证结果一致
        assert result1.status_info.status_level == result2.status_info.status_level
        assert len(result1.gaps) == len(result2.gaps)

    def test_cache_expiration(self):
        """测试缓存过期"""
        symbols = ["000001"]

        # 设置短缓存时间用于测试
        self.service._cache_ttl = timedelta(milliseconds=100)

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="缓存过期测试",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        # 第一次调用
        self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 等待缓存过期
        import time

        time.sleep(0.2)

        # 第二次调用（缓存已过期）
        self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证调用了两次GapAnalysisService
        assert self.mock_gap_service.analyze_gaps.call_count == 2

    def test_clear_cache(self):
        """测试清理缓存"""
        symbols = ["000001"]

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="清理缓存测试",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )

        self.mock_gap_service.analyze_gaps.return_value = mock_result

        # 创建缓存
        self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证缓存存在
        assert len(self.service._status_cache) > 0

        # 清理缓存
        self.service.clear_cache()

        # 验证缓存已清空
        assert len(self.service._status_cache) == 0

    def test_error_handling(self):
        """测试错误处理"""
        symbols = ["000001"]

        # 模拟GapAnalysisService抛出异常
        self.mock_gap_service.analyze_gaps.side_effect = Exception("测试异常")

        # 执行测试
        result = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证错误处理 - 使用更简单的断言方式
        assert isinstance(
            result, GapAnalysisResult
        ), f"Expected GapAnalysisResult, got {type(result)}"
        assert hasattr(result, "status_info"), "Result should have status_info attribute"
        assert isinstance(
            result.status_info, DataStatusInfo
        ), f"Expected DataStatusInfo, got {type(result.status_info)}"

        # 验证状态级别
        status_level = result.status_info.status_level
        assert status_level == DataStatusLevel.ERROR, f"Expected ERROR status, got {status_level}"

        # 验证消息内容
        message = result.status_info.message
        assert "错误" in message or "失败" in message, f"Expected error message, got: {message}"

        # 验证缺口列表为空
        assert len(result.gaps) == 0, f"Expected empty gaps list, got {len(result.gaps)} gaps"

    def test_invalid_parameters(self):
        """测试无效参数处理"""
        # 测试空符号列表
        result = self.service.analyze_data_status_and_gaps(
            symbols=[], window_start="2024-01-01", window_end="2024-01-31"
        )

        assert result.status_info.status_level == DataStatusLevel.ERROR
        assert "无效" in result.status_info.message or "错误" in result.status_info.message

        # 测试无效日期范围
        result = self.service.analyze_data_status_and_gaps(
            symbols=["000001"],
            window_start="2024-01-31",
            window_end="2024-01-01",  # 结束日期早于开始日期
        )

        assert result.status_info.status_level == DataStatusLevel.ERROR

    def test_get_cache_stats(self):
        """测试缓存统计信息"""
        # 初始状态
        stats = self.service.get_cache_stats()
        assert stats["total_entries"] == 0
        assert stats["valid_entries"] == 0

        # 创建一些缓存项
        symbols = ["000001"]
        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="缓存统计测试",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )
        self.mock_gap_service.analyze_gaps.return_value = mock_result

        self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证缓存统计
        stats = self.service.get_cache_stats()
        assert stats["total_entries"] == 1

    @patch("services.unified_data_status_service.audit_logger")
    def test_audit_logging(self, mock_audit_logger):
        """测试审计日志记录"""
        symbols = ["000001"]

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=1,
            total_gaps=0,
            gaps=[],
            estimated_time_minutes=0.0,
            estimated_volume_mb=0,
            gate_decision=GateDecision.PASS,
            gate_message="审计日志测试",
            diagnosis={},
            trace_id="test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )
        self.mock_gap_service.analyze_gaps.return_value = mock_result

        # 执行操作
        result = self.service.analyze_data_status_and_gaps(
            symbols=symbols, window_start="2024-01-01", window_end="2024-01-31"
        )

        # 验证审计日志被调用
        assert mock_audit_logger.log.called

        # 验证日志内容包含关键信息
        log_calls = mock_audit_logger.log.call_args_list
        assert any("rebalance_signals" in str(call) for call in log_calls)

        # 验证审计日志包含before/after结构
        found_before_after = False
        for call in log_calls:
            args, kwargs = call
            data = kwargs.get("data", {})
            if "before" in data and "after" in data:
                found_before_after = True
                # 验证before字段
                before = data["before"]
                assert "total_symbols" in before
                assert "data_type" in before
                assert "window_start" in before
                assert "window_end" in before

                # 验证after字段
                after = data["after"]
                assert "gaps_found" in after
                assert "status_level" in after
                assert "symbols_with_gaps" in after
                assert "total_missing_days" in after
                break

        assert found_before_after, "审计日志应包含before/after结构"

        # 验证trace_id传递
        assert result.trace_id is not None

    @patch("services.unified_data_status_service.audit_logger")
    def test_download_gap_analysis_audit_logging(self, mock_audit_logger):
        """测试下载缺口分析的审计日志记录"""
        symbols = ["000001", "000002"]

        mock_result = GapServiceResult(
            data_type=DataType.STOCK.value,
            total_symbols=2,
            total_gaps=1,
            gaps=[
                GapInfo(
                    symbol="000001",
                    data_type=DataType.STOCK,
                    start_date="2024-01-15",
                    end_date="2024-01-20",
                    gap_days=4,
                    priority="high",
                )
            ],
            estimated_time_minutes=2.0,
            estimated_volume_mb=50,
            gate_decision=GateDecision.PASS,
            gate_message="下载分析测试",
            diagnosis={},
            trace_id="download-test-trace-id",
            analysis_timestamp=datetime.now().isoformat(),
        )
        self.mock_gap_service.analyze_gaps.return_value = mock_result

        # 执行下载缺口分析
        result = self.service.analyze_gaps_for_download(
            symbols=symbols, data_type="stock", use_full_market=False
        )

        # 验证审计日志被调用
        assert mock_audit_logger.log.called

        # 验证下载分析特定的审计日志
        log_calls = mock_audit_logger.log.call_args_list
        download_log_found = False

        for call in log_calls:
            args, kwargs = call

            # 检查是否是下载分析的审计日志
            event = kwargs.get("event", "")
            if "download_gap_analysis_completed" in event:
                download_log_found = True

                # 验证stage统一为rebalance_signals
                assert kwargs.get("stage") == "rebalance_signals"

                # 验证数据结构
                data = kwargs.get("data", {})
                assert "before" in data
                assert "after" in data

                # 验证before字段
                before = data["before"]
                assert "symbols_count" in before
                assert "data_type" in before
                assert "use_full_market" in before

                # 验证after字段
                after = data["after"]
                assert "gaps_found" in after
                assert "status_level" in after
                assert "cache_key" in after

                # 验证trace_id
                assert kwargs.get("trace_id") is not None
                break

        assert download_log_found, "应找到下载分析的审计日志"
        assert isinstance(result, GapAnalysisResult)


class TestDataStatusInfo:
    """数据状态信息数据类测试"""

    def test_data_status_info_creation(self):
        """测试数据状态信息创建"""
        gaps = [
            DataGapInfo(
                symbol="000001",
                start_date="2024-01-01",
                end_date="2024-01-05",
                missing_days=3,
                priority="high",
            )
        ]

        status_info = DataStatusInfo(
            status_level=DataStatusLevel.WARNING,
            message="测试消息",
            gaps=gaps,
            total_symbols=1,
            symbols_with_gaps=1,
            total_missing_days=3,
            last_check_time=datetime.now(),
        )

        assert status_info.status_level == DataStatusLevel.WARNING
        assert status_info.message == "测试消息"
        assert len(status_info.gaps) == 1
        assert status_info.total_symbols == 1
        assert status_info.symbols_with_gaps == 1
        assert status_info.total_missing_days == 3

    def test_data_gap_info_creation(self):
        """测试数据缺口信息创建"""
        gap_info = DataGapInfo(
            symbol="000001",
            start_date="2024-01-01",
            end_date="2024-01-05",
            missing_days=3,
            priority="high",
        )

        assert gap_info.symbol == "000001"
        assert gap_info.start_date == "2024-01-01"
        assert gap_info.end_date == "2024-01-05"
        assert gap_info.missing_days == 3
        assert gap_info.priority == "high"


if __name__ == "__main__":
    pytest.main([__file__])
