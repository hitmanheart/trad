#!/usr/bin/env python3
"""
数据缺口统计准确性测试

验证GapAnalysisService和UnifiedDataStatusService的数据缺口统计是否正确：
1. 全量股票数量统计
2. 当前落盘数据统计
3. 缺口数据计算
"""

import sys
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from services.gap_analysis_service import (
    GapAnalysisService,
    GapInfo,
    GateDecision,
    UnifiedGapAnalysisResult,
)
from services.unified_data_status_service import UnifiedDataStatusService
from trad_data.data_type_definitions import DataType


class TestGapStatisticsAccuracy(unittest.TestCase):
    """数据缺口统计准确性测试类"""

    def setUp(self):
        """测试前准备"""
        # 创建服务实例
        self.gap_service = GapAnalysisService()
        self.status_service = UnifiedDataStatusService()

        # 清理缓存
        self.status_service._status_cache.clear()

    def test_full_market_stock_count(self):
        """测试全市场股票数量统计"""
        # 模拟UniverseResolver返回的股票列表
        mock_symbols = [f"{i:06d}" for i in range(1, 4001)]  # 模拟4000只股票

        with patch.object(
            self.gap_service.universe_resolver, "get_symbols_by_type", return_value=mock_symbols
        ):
            # 获取全市场股票
            target_symbols = self.gap_service._resolve_target_symbols(
                symbols=None, data_type=DataType.STOCK, use_full_market=True
            )

            # 验证股票数量
            self.assertEqual(
                len(target_symbols), 4000, f"期望4000只股票，实际{len(target_symbols)}只"
            )
            print(f"全市场股票数量: {len(target_symbols)}")

    def test_current_disk_data_count(self):
        """测试当前落盘数据统计"""
        # 模拟股票列表
        symbols = ["000001", "000002", "000003"]

        # 模拟MetaManager返回的覆盖信息
        mock_meta_manager = Mock()

        # 模拟每只股票的覆盖情况
        # 股票1: 完整覆盖 (无缺口)
        # 股票2: 部分覆盖 (有缺口)
        # 股票3: 无覆盖 (完全缺失)

        with patch.object(
            self.gap_service.meta_factory, "get_manager", return_value=mock_meta_manager
        ):
            # 模拟DataBaselineService.calculate_baseline方法抛出异常，强制使用降级模式
            with patch.object(
                self.gap_service.data_baseline_service, "calculate_baseline"
            ) as mock_baseline:
                mock_baseline.side_effect = Exception("模拟基准计算失败")

                # 模拟交易日
                trading_days = [
                    "2024-01-01",
                    "2024-01-02",
                    "2024-01-03",
                    "2024-01-04",
                    "2024-01-05",
                ]

                with patch.object(self.gap_service, "_get_trading_days", return_value=trading_days):
                    # 模拟universe_resolver的clip_time_window_by_asset_lifecycle方法
                    with patch.object(
                        self.gap_service.universe_resolver, "clip_time_window_by_asset_lifecycle"
                    ) as mock_clip:
                        # 返回有效的时间窗口，不进行裁剪
                        mock_clip.return_value = ("2024-01-01", "2024-01-05")

                        # 执行缺口分析
                        result = self.gap_service.analyze_gaps(
                            symbols=symbols, data_type=DataType.STOCK
                        )

                        # 验证统计信息
                        self.assertEqual(
                            result.total_symbols, 3, f"期望3只股票，实际{result.total_symbols}只"
                        )
                        self.assertGreaterEqual(
                            result.total_gaps, 0, f"缺口数应为非负数，实际{result.total_gaps}"
                        )

                        print(f"分析股票数量: {result.total_symbols}")
                        print(f"发现缺口数量: {result.total_gaps}")
                        print(f"估算时间: {result.estimated_time_minutes} 分钟")
                        print(f"估算数据量: {result.estimated_volume_mb} MB")

    def test_gap_calculation_accuracy(self):
        """测试缺口计算准确性"""
        # 模拟股票列表
        symbols = ["000001"]

        # 模拟DataBaselineService.calculate_baseline方法抛出异常，强制使用降级模式
        with patch.object(
            self.gap_service.data_baseline_service, "calculate_baseline"
        ) as mock_baseline:
            mock_baseline.side_effect = Exception("模拟基准计算失败")

            # 模拟交易日
            trading_days = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]

            with patch.object(self.gap_service, "_get_trading_days", return_value=trading_days):
                # 模拟universe_resolver的clip_time_window_by_asset_lifecycle方法
                with patch.object(
                    self.gap_service.universe_resolver, "clip_time_window_by_asset_lifecycle"
                ) as mock_clip:
                    # 返回有效的时间窗口，不进行裁剪
                    mock_clip.return_value = ("2024-01-01", "2024-01-05")

                    # 执行缺口分析
                    result = self.gap_service.analyze_gaps(
                        symbols=symbols, data_type=DataType.STOCK
                    )

                    # 验证缺口计算
                    # 在降级模式下，每只股票应该有完整的5天缺口
                    expected_gaps_per_symbol = 5
                    expected_total_gaps = len(symbols) * expected_gaps_per_symbol

                    print(f"期望缺口总数: {expected_total_gaps}")
                    print(f"实际缺口总数: {result.total_gaps}")
                    print(f"每个标的期望缺口天数: {expected_gaps_per_symbol}")

                    # 验证缺口信息
                    for gap in result.gaps:
                        self.assertIsInstance(gap, GapInfo)
                        self.assertEqual(gap.gap_days, expected_gaps_per_symbol)
                        print(f"缺口信息 - 标的: {gap.symbol}, 缺口天数: {gap.gap_days}")

    def test_unified_status_service_statistics(self):
        """测试统一数据状态服务的统计准确性"""
        # 准备测试数据
        symbols = ["000001", "000002", "000003"]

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

        mock_result = UnifiedGapAnalysisResult(
            data_type=DataType.STOCK.value,
            total_symbols=3,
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

        # 替换GapAnalysisService
        original_service = self.status_service.gap_analysis_service
        self.status_service.gap_analysis_service = Mock()
        self.status_service.gap_analysis_service.analyze_gaps.return_value = mock_result

        try:
            # 执行测试
            result = self.status_service.analyze_data_status_and_gaps(
                symbols=symbols, data_type="stock_daily"
            )

            # 验证统计信息
            self.assertEqual(
                result.status_info.total_symbols,
                3,
                f"期望3只股票，实际{result.status_info.total_symbols}只",
            )
            self.assertEqual(len(result.gaps), 2, f"期望2个缺口，实际{len(result.gaps)}个")
            self.assertEqual(
                result.status_info.symbols_with_gaps,
                2,
                f"期望2只股票有缺口，实际{result.status_info.symbols_with_gaps}只",
            )
            self.assertEqual(
                result.status_info.total_missing_days,
                8,
                f"期望总缺失8天，实际{result.status_info.total_missing_days}天",
            )

            print("状态服务统计:")
            print(f"  总股票数: {result.status_info.total_symbols}")
            print(f"  有缺口股票数: {result.status_info.symbols_with_gaps}")
            print(f"  总缺失天数: {result.status_info.total_missing_days}")
            print(f"  缺口数量: {len(result.gaps)}")

        finally:
            # 恢复原始服务
            self.status_service.gap_analysis_service = original_service

    def test_fund_data_statistics(self):
        """测试资金数据统计"""
        # 模拟股票列表
        symbols = ["000001", "000002"]

        # 模拟DataBaselineService.calculate_baseline方法抛出异常，强制使用降级模式
        with patch.object(
            self.gap_service.data_baseline_service, "calculate_baseline"
        ) as mock_baseline:
            mock_baseline.side_effect = Exception("模拟基准计算失败")

            # 模拟交易日
            trading_days = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]

            with patch.object(self.gap_service, "_get_trading_days", return_value=trading_days):
                # 模拟universe_resolver的clip_time_window_by_asset_lifecycle方法
                with patch.object(
                    self.gap_service.universe_resolver, "clip_time_window_by_asset_lifecycle"
                ) as mock_clip:
                    # 返回有效的时间窗口，不进行裁剪
                    mock_clip.return_value = ("2024-01-01", "2024-01-05")

                    # 执行资金数据缺口分析
                    result = self.gap_service.analyze_gaps(
                        symbols=symbols, data_type=DataType.FUND_DATA
                    )

                    # 验证统计信息
                    self.assertEqual(result.data_type, DataType.FUND_DATA.value)
                    self.assertEqual(result.total_symbols, 2)
                    print("资金数据统计:")
                    print(f"  分析股票数: {result.total_symbols}")
                    print(f"  缺口数量: {result.total_gaps}")
                    print(f"  估算时间: {result.estimated_time_minutes} 分钟")
                    print(f"  估算数据量: {result.estimated_volume_mb} MB")


if __name__ == "__main__":
    unittest.main()
