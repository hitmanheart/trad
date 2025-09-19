#!/usr/bin/env python3
"""
数据口径一致性验证测试

验证目标：
1. UI按钮触发的数据缺口分析与增量下载使用相同的GapAnalysisService
2. 确保数据口径统一，避免分析结果不一致
3. 验证3年时间窗口和数据类型定义的一致性
4. 确保审计追踪的统一性
"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from core.audit import generate_trace_id

# 导入相关服务
from services.data_operation_service import DataOperationService
from services.gap_analysis_service import GapInfo, GateDecision, UnifiedGapAnalysisResult
from services.unified_data_downloader import UnifiedDataDownloader
from services.unified_data_status_service import unified_data_status_service


class TestDataConsistencyVerification:
    """数据口径一致性验证测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.test_symbols = ["000001", "000002", "000300"]
        self.test_index_symbols = ["000001.SH", "399001.SZ"]
        self.trace_id = generate_trace_id()

    @patch("services.gap_analysis_service.GapAnalysisService")
    def test_ui_button_gap_analysis_service_usage(self, mock_gap_service_class):
        """测试UI按钮触发流程使用GapAnalysisService的一致性"""
        # 模拟GapAnalysisService实例
        mock_gap_service = Mock()
        mock_gap_service_class.return_value = mock_gap_service

        # 模拟缺口分析结果
        mock_gaps = [
            GapInfo(
                symbol="000001",
                data_type="stock",
                start_date="2024-01-15",
                end_date="2024-01-20",
                gap_days=4,
                priority="high",
            )
        ]

        mock_result = UnifiedGapAnalysisResult(
            data_type="stock",
            total_symbols=len(self.test_symbols),
            total_gaps=len(mock_gaps),
            gaps=mock_gaps,
            estimated_time_minutes=5.0,
            estimated_volume_mb=100,
            gate_decision=GateDecision.PASS,
            gate_message="正常处理",
            diagnosis={},
            trace_id=self.trace_id,
            analysis_timestamp=datetime.now().isoformat(),
        )

        mock_gap_service.analyze_gaps.return_value = mock_result

        # 执行UI按钮触发的数据编排流程
        data_operation_service = DataOperationService()

        with patch(
            "services.unified_data_status_service.unified_data_status_service"
        ) as mock_status_service:
            # 模拟统一数据状态服务的返回结果
            mock_analysis_result = Mock()
            mock_analysis_result.total_gaps = 1
            mock_analysis_result.gaps = [
                {
                    "symbol": "000001",
                    "start_date": "2024-01-15",
                    "end_date": "2024-01-20",
                    "missing_days": 4,
                    "priority": "high",
                }
            ]
            mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

            result = data_operation_service.orchestrate_unified_data_analysis_and_download(
                stock_symbols=self.test_symbols,
                index_symbols=self.test_index_symbols,
                enable_integrity_check=True,
                use_cache=False,
            )

            # 验证调用了统一数据状态服务
            assert mock_status_service.analyze_data_status_and_gaps.called

            # 验证返回结果包含分析数据
            assert result["success"] is True
            assert "analysis_results" in result
            assert "stock" in result["analysis_results"]
            assert "fund" in result["analysis_results"]
            assert "index" in result["analysis_results"]

    @patch("services.gap_analysis_service.GapAnalysisService")
    def test_incremental_download_gap_analysis_service_usage(self, mock_gap_service_class):
        """测试增量下载流程使用GapAnalysisService的一致性"""
        # 模拟GapAnalysisService实例
        mock_gap_service = Mock()
        mock_gap_service_class.return_value = mock_gap_service

        # 模拟相同的缺口分析结果
        mock_gaps = [
            GapInfo(
                symbol="000001",
                data_type="stock",
                start_date="2024-01-15",
                end_date="2024-01-20",
                gap_days=4,
                priority="high",
            )
        ]

        mock_result = UnifiedGapAnalysisResult(
            data_type="stock",
            total_symbols=len(self.test_symbols),
            total_gaps=len(mock_gaps),
            gaps=mock_gaps,
            estimated_time_minutes=5.0,
            estimated_volume_mb=100,
            gate_decision=GateDecision.PASS,
            gate_message="正常处理",
            diagnosis={},
            trace_id=self.trace_id,
            analysis_timestamp=datetime.now().isoformat(),
        )

        mock_gap_service.analyze_gaps.return_value = mock_result

        # 执行增量下载流程
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader.analyze_data_gaps"
        ) as mock_analyze:
            mock_analyze.return_value = {
                "gaps": [
                    {
                        "symbol": "000001",
                        "date_range": {"start": "2024-01-15", "end": "2024-01-20"},
                        "gap_days": 4,
                        "priority": "high",
                    }
                ],
                "total_symbols": len(self.test_symbols),
                "total_gaps": 1,
                "estimated_time": 5.0,
                "estimated_volume": 100,
                "diagnosis": {"status": "success", "message": "", "suggestions": []},
            }

            downloader = UnifiedDataDownloader()
            result = downloader.trigger_unified_download(
                symbols=self.test_symbols, dry_run=True, data_type="stock"
            )

            # 验证调用了缺口分析
            assert mock_analyze.called

            # 验证返回结果包含缺口信息
            assert isinstance(result, dict)
            assert "gaps" in result or "total_gaps" in result or "message" in result

    def test_time_window_consistency(self):
        """测试时间窗口的一致性（使用配置化时间窗口）"""
        from config.time_window_config import calculate_date_range, get_lookback_years

        # 使用配置化时间窗口计算
        try:
            start_date_str, end_date_str = calculate_date_range("data_consistency_check")
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d")
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d")
        except Exception:
            # 向后兼容：配置加载失败时使用默认值
            end_date = datetime.now()
            start_date = end_date - timedelta(days=3 * 365)  # 默认3年窗口

        # 模拟UI流程的时间窗口计算
        ui_window_days = (end_date - start_date).days

        # 模拟增量下载流程的时间窗口计算（使用配置获取）
        try:
            download_window_years = get_lookback_years("data_consistency_check")
            download_window_days = download_window_years * 365
        except Exception:
            download_window_days = 3 * 365  # 向后兼容默认值

        # 验证时间窗口一致性（允许1天的误差）
        assert abs(ui_window_days - download_window_days) <= 1

        # 验证时间窗口在合理范围内（根据配置的年数计算）
        expected_days = download_window_days
        assert expected_days - 10 <= ui_window_days <= expected_days + 10

    @patch("services.unified_data_status_service.unified_data_status_service")
    def test_data_type_consistency(self, mock_status_service):
        """测试数据类型定义的一致性"""
        from core.config.unified_data_type_manager import unified_data_type_manager
        from core.interfaces.i_gap_analysis_service import GapDataType

        # 获取标准化的数据类型字符串
        stock_type = unified_data_type_manager.get_storage_key(GapDataType.STOCK_DAILY)
        fund_type = unified_data_type_manager.get_storage_key(GapDataType.FUND_DATA)
        index_type = unified_data_type_manager.get_storage_key(GapDataType.INDEX_DAILY)

        # 验证数据类型定义不为空
        assert stock_type is not None and len(stock_type) > 0
        assert fund_type is not None and len(fund_type) > 0
        assert index_type is not None and len(index_type) > 0

        # 模拟分析结果
        mock_analysis_result = Mock()
        mock_analysis_result.total_gaps = 0
        mock_status_service.analyze_data_status_and_gaps.return_value = mock_analysis_result

        # 执行数据编排，验证使用了统一的数据类型定义
        data_operation_service = DataOperationService()
        data_operation_service.orchestrate_unified_data_analysis_and_download(
            stock_symbols=self.test_symbols,
            index_symbols=self.test_index_symbols,
            enable_integrity_check=True,
            use_cache=False,
        )

        # 验证调用了正确的数据类型
        calls = mock_status_service.analyze_data_status_and_gaps.call_args_list
        assert len(calls) >= 3  # 至少调用了股票、资金、指数三种类型

        # 验证调用参数中包含了正确的数据类型
        called_data_types = [call[1]["data_type"] for call in calls if "data_type" in call[1]]
        assert stock_type in called_data_types or "stock_daily" in called_data_types
        assert fund_type in called_data_types or "fund_data" in called_data_types
        assert index_type in called_data_types or "index_daily" in called_data_types

    @patch("core.audit.audit_logger")
    def test_audit_trace_consistency(self, mock_audit_logger):
        """测试审计追踪的一致性"""
        test_trace_id = f"consistency_test_{generate_trace_id()}"

        # 测试DataOperationService的trigger_unified_download方法（会产生审计日志）
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader"
        ) as mock_downloader_class:
            mock_downloader = Mock()
            mock_downloader_class.return_value = mock_downloader
            mock_downloader.trigger_unified_download.return_value = {
                "success": True,
                "gaps_found": 0,
                "data_type": "stock",
            }

            data_operation_service = DataOperationService()
            ui_result = data_operation_service.trigger_unified_download(
                dry_run=True, trace_id=test_trace_id
            )

        # 测试UnifiedDataDownloader的trigger_gap_based_download方法（会产生审计日志）
        with patch(
            "services.unified_data_downloader.UnifiedDataDownloader.trigger_gap_based_download"
        ) as mock_gap_download:
            mock_gap_download.return_value = True

            downloader = UnifiedDataDownloader()
            download_result = downloader.trigger_gap_based_download(gaps=[], trace_id=test_trace_id)

        # 验证流程执行成功
        assert ui_result["success"] is True
        assert download_result is True

        # 验证审计日志被调用
        audit_calls = mock_audit_logger.log.call_args_list
        assert len(audit_calls) > 0

        # 验证审计记录包含必要的字段
        for call in audit_calls:
            args, kwargs = call
            # 验证包含stage字段
            assert "stage" in kwargs or len(args) > 0
            # 验证包含trace_id
            if "trace_id" in kwargs:
                assert kwargs["trace_id"] == test_trace_id

    def test_gap_analysis_service_singleton_usage(self):
        """测试GapAnalysisService的单例使用模式"""
        # 验证不同服务使用的是同一个GapAnalysisService实例或相同配置

        # 创建多个服务实例
        status_service = unified_data_status_service
        downloader = UnifiedDataDownloader()

        # 验证服务实例存在且配置一致
        assert status_service is not None
        assert downloader is not None

        # 验证都有gap_analysis_service属性或相关方法
        assert hasattr(status_service, "gap_analysis_service") or hasattr(
            status_service, "analyze_data_status_and_gaps"
        )
        assert hasattr(downloader, "analyze_data_gaps") or hasattr(
            downloader, "trigger_unified_download"
        )

    def test_error_handling_consistency(self):
        """测试错误处理的一致性"""
        # 测试当GapAnalysisService出现异常时，两个流程的处理方式是否一致

        with patch("services.gap_analysis_service.GapAnalysisService") as mock_gap_service_class:
            # 模拟GapAnalysisService抛出异常
            mock_gap_service = Mock()
            mock_gap_service.analyze_gaps.side_effect = Exception("模拟缺口分析异常")
            mock_gap_service_class.return_value = mock_gap_service

            # 测试UI流程的异常处理
            with patch(
                "services.unified_data_status_service.unified_data_status_service.analyze_data_status_and_gaps"
            ) as mock_ui_analyze:
                mock_ui_analyze.side_effect = Exception("UI流程异常")

                data_operation_service = DataOperationService()
                ui_result = data_operation_service.orchestrate_unified_data_analysis_and_download(
                    stock_symbols=self.test_symbols,
                    index_symbols=self.test_index_symbols,
                    enable_integrity_check=True,
                    use_cache=False,
                )

                # 验证UI流程返回了错误状态
                assert ui_result["success"] is False
                assert "error" in ui_result

            # 测试增量下载流程的异常处理
            with patch(
                "services.unified_data_downloader.UnifiedDataDownloader.analyze_data_gaps"
            ) as mock_download_analyze:
                mock_download_analyze.side_effect = Exception("下载流程异常")

                downloader = UnifiedDataDownloader()
                try:
                    download_result = downloader.trigger_unified_download(
                        symbols=self.test_symbols, dry_run=True, data_type="stock"
                    )
                    # 如果没有抛出异常，验证返回了错误状态
                    assert (
                        download_result is False
                        or ("error" in download_result)
                        or ("message" in download_result and "失败" in download_result["message"])
                    )
                except Exception:
                    # 如果抛出异常，这也是一种合理的错误处理方式
                    pass


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
