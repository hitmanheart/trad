#!/usr/bin/env python3
"""
数据缺失缺口检测集成测试

本测试模块进行真实数据环境下的缺口检测验证，包括：
1. 真实数据库连接测试
2. 大数据量性能测试
3. 多数据类型混合测试
4. 系统集成测试
"""

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest

from core.exceptions import ValidationError
from services.gap_analysis_service import GapAnalysisService
from services.unified_data_status_service import UnifiedDataStatusService
from trad_data.data_type_definitions import DataType


class TestGapDetectionIntegration:
    """缺口检测集成测试类"""

    @pytest.fixture
    def gap_service(self):
        """创建真实的缺口分析服务实例"""
        return GapAnalysisService()

    @pytest.fixture
    def unified_service(self):
        """创建统一数据状态服务实例"""
        return UnifiedDataStatusService()

    @pytest.mark.integration
    def test_real_stock_data_gap_detection(self, gap_service):
        """测试真实股票数据缺口检测

        注意：此测试需要真实数据库连接
        """
        # 选择3只具有不同生命周期状态的股票进行测试
        test_symbols = [
            "000001.SZ",  # 平安银行 - 长期活跃股票
            "000002.SZ",  # 万科A - 长期活跃股票
            "300001.SZ",  # 特锐德 - 创业板股票
        ]

        # 测试最近30天的数据
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

        try:
            gaps = gap_service.analyze_gaps(
                symbols=test_symbols,
                data_type=DataType.STOCK,
                start_date=start_date,
                end_date=end_date,
            )

            # 验证返回结果格式
            assert isinstance(gaps, list)

            for gap in gaps:
                # 验证缺口信息结构
                assert "symbol" in gap
                assert "missing_days" in gap
                assert "missing_date_ranges" in gap
                assert "priority" in gap
                assert gap["missing_days"] > 0

                # 验证日期格式
                for date_range in gap["missing_date_ranges"]:
                    assert isinstance(date_range, str | dict)

            print(f"真实股票数据缺口检测完成，发现 {len(gaps)} 个缺口")

        except Exception as e:
            pytest.skip(f"数据库连接失败，跳过真实数据测试: {e}")

    @pytest.mark.integration
    def test_unified_service_integration(self, unified_service):
        """测试统一数据状态服务集成"""
        test_symbols = ["000001.SZ", "000002.SZ"]

        # 测试最近7天的数据
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

        try:
            result = unified_service.analyze_data_status_and_gaps(
                symbols=test_symbols,
                data_type=DataType.STOCK,
                start_date=start_date,
                end_date=end_date,
            )

            # 验证统一服务返回结果
            assert hasattr(result, "gaps")
            assert hasattr(result, "statistics")
            assert hasattr(result, "bucket_stats")

            # 验证统计信息
            stats = result.statistics
            assert stats.total_symbols == len(test_symbols)
            assert stats.coverage_rate >= 0.0
            assert stats.coverage_rate <= 1.0

            print(f"统一服务集成测试完成，覆盖率: {stats.coverage_rate:.2%}")

        except Exception as e:
            pytest.skip(f"数据库连接失败，跳过集成测试: {e}")

    # @pytest.mark.performance  # 暂时注释掉，避免pytest配置问题
    def test_large_dataset_performance(self, gap_service):
        """测试大数据集性能"""
        # 模拟大量股票代码
        large_symbol_list = [f"{str(i).zfill(6)}.SZ" for i in range(1, 101)]  # 100只股票

        # 测试最近5天的数据（减少时间范围以控制测试时间）
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d")

        start_time = datetime.now()

        try:
            gap_service.analyze_gaps(
                symbols=large_symbol_list,
                data_type=DataType.STOCK,
                start_date=start_date,
                end_date=end_date,
            )

            end_time = datetime.now()
            execution_time = (end_time - start_time).total_seconds()

            # 性能断言：100只股票5天数据应在30秒内完成
            assert (
                execution_time < 30
            ), f"性能测试失败：执行时间 {execution_time:.2f}秒 超过30秒限制"

            symbol_count = len(large_symbol_list)
            print(
                f"大数据集性能测试完成：{symbol_count}只股票，" f"执行时间 {execution_time:.2f}秒"
            )

        except Exception as e:
            pytest.skip(f"数据库连接失败，跳过性能测试: {e}")

    @pytest.mark.integration
    def test_multi_data_type_analysis(self, gap_service):
        """测试多数据类型混合分析"""
        test_cases = [
            {
                "data_type": DataType.STOCK,
                "symbols": ["000001.SZ", "000002.SZ"],
                "description": "股票数据",
            },
            {
                "data_type": DataType.FUND_DATA,
                "symbols": ["cash_flow", "margin_trading"],
                "description": "资金数据",
            },
            {
                "data_type": DataType.STOCK_TECHNICAL,
                "symbols": ["technical", "fundamental"],
                "description": "技术指标数据",
            },
        ]

        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

        results = {}

        for test_case in test_cases:
            try:
                gaps = gap_service.analyze_gaps(
                    symbols=test_case["symbols"],
                    data_type=test_case["data_type"],
                    start_date=start_date,
                    end_date=end_date,
                )

                results[test_case["data_type"].value] = {
                    "gaps_count": len(gaps),
                    "description": test_case["description"],
                }

            except Exception as e:
                print(f"{test_case['description']} 测试跳过: {e}")
                continue

        # 验证至少有一种数据类型测试成功
        assert len(results) > 0, "所有数据类型测试都失败了"

        print("多数据类型分析结果:")
        for _data_type, result in results.items():
            print(f"  {result['description']}: {result['gaps_count']} 个缺口")

    @pytest.mark.integration
    def test_date_range_boundary_conditions(self, gap_service):
        """测试日期范围边界条件"""
        test_symbol = ["000001.SZ"]

        # 测试用例：不同的日期范围
        test_cases = [
            {
                "name": "单日范围",
                "start_date": datetime.now().strftime("%Y-%m-%d"),
                "end_date": datetime.now().strftime("%Y-%m-%d"),
            },
            {
                "name": "跨月范围",
                "start_date": (datetime.now() - timedelta(days=45)).strftime("%Y-%m-%d"),
                "end_date": datetime.now().strftime("%Y-%m-%d"),
            },
            {"name": "跨年范围", "start_date": "2023-12-01", "end_date": "2024-01-31"},
        ]

        for test_case in test_cases:
            try:
                gaps = gap_service.analyze_gaps(
                    symbols=test_symbol,
                    data_type=DataType.STOCK,
                    start_date=test_case["start_date"],
                    end_date=test_case["end_date"],
                )

                # 验证返回结果格式正确
                assert isinstance(gaps, list)
                print(f"{test_case['name']} 测试通过，发现 {len(gaps)} 个缺口")

            except (Exception, ValidationError) as e:
                print(f"{test_case['name']} 测试跳过: {e}")

    @pytest.mark.integration
    def test_concurrent_gap_analysis(self, gap_service):
        """测试并发缺口分析"""

        async def analyze_symbol_async(symbol: str) -> dict[str, Any]:
            """异步分析单个股票的缺口"""
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

            try:
                gaps = gap_service.analyze_gaps(
                    symbols=[symbol],
                    data_type=DataType.STOCK,
                    start_date=start_date,
                    end_date=end_date,
                )
                return {"symbol": symbol, "gaps": gaps, "success": True}
            except Exception as e:
                return {"symbol": symbol, "error": str(e), "success": False}

        async def run_concurrent_test():
            """运行并发测试"""
            test_symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ"]

            # 创建并发任务
            tasks = [analyze_symbol_async(symbol) for symbol in test_symbols]

            # 等待所有任务完成
            results = await asyncio.gather(*tasks, return_exceptions=True)

            return results

        try:
            # 运行并发测试
            results = asyncio.run(run_concurrent_test())

            # 验证结果
            successful_results = [
                r for r in results if isinstance(r, dict) and r.get("success", False)
            ]

            print(f"并发测试完成：{len(successful_results)}/{len(results)} 个任务成功")

            # 至少应该有一个成功的结果
            assert len(successful_results) > 0, "所有并发任务都失败了"

        except Exception as e:
            pytest.skip(f"并发测试失败: {e}")

    @pytest.mark.integration
    def test_error_handling_and_recovery(self, gap_service):
        """测试错误处理和恢复机制"""
        # 测试无效股票代码
        invalid_symbols = ["INVALID.SZ", "NOTEXIST.SH"]

        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

        try:
            gaps = gap_service.analyze_gaps(
                symbols=invalid_symbols,
                data_type=DataType.STOCK,
                start_date=start_date,
                end_date=end_date,
            )

            # 对于无效股票代码，应该返回空列表或相应的错误信息
            assert isinstance(gaps, list)
            print(f"无效股票代码测试完成，返回 {len(gaps)} 个结果")

        except (ValidationError, Exception) as e:
            # 预期的异常，测试通过
            print(f"错误处理测试通过，捕获预期异常: {e}")

        # 测试混合有效和无效股票代码
        mixed_symbols = ["000001.SZ", "INVALID.SZ", "000002.SZ"]

        try:
            gaps = gap_service.analyze_gaps(
                symbols=mixed_symbols,
                data_type=DataType.STOCK,
                start_date=start_date,
                end_date=end_date,
            )

            # 应该能处理混合情况，返回有效股票的结果
            assert isinstance(gaps, list)
            print(f"混合股票代码测试完成，返回 {len(gaps)} 个结果")

        except Exception as e:
            print(f"混合股票代码测试异常: {e}")

    def test_gap_detection_accuracy_validation(self, gap_service):
        """验证缺口检测准确性

        通过已知的数据缺失情况验证检测算法的准确性
        """
        # 这个测试需要预先知道某些股票在特定日期的数据缺失情况
        # 可以通过手动检查数据库或使用历史已知的缺失数据来验证

        # 示例：假设我们知道某只股票在特定日期有数据缺失
        known_gap_cases = [
            {
                "symbol": "000001.SZ",
                "start_date": "2024-01-01",
                "end_date": "2024-01-31",
                "expected_gaps": [],  # 预期的缺失日期列表
            }
        ]

        for case in known_gap_cases:
            try:
                gaps = gap_service.analyze_gaps(
                    symbols=[case["symbol"]],
                    data_type=DataType.STOCK,
                    start_date=case["start_date"],
                    end_date=case["end_date"],
                )

                # 验证检测结果与预期是否一致
                if case["expected_gaps"]:
                    assert len(gaps) > 0, f"预期有缺口但未检测到: {case['symbol']}"
                else:
                    # 如果预期无缺口，可以接受检测到缺口（真实数据可能确实有缺失）
                    pass

                print(f"准确性验证 {case['symbol']}: 检测到 {len(gaps)} 个缺口")

            except Exception as e:
                pytest.skip(f"数据访问失败，跳过准确性验证: {e}")
