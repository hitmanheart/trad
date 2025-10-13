#!/usr/bin/env python3

"""
缓存失效机制集成测试

测试场景：验证数据下载后缓存自动清理机制的正确�?模拟：dry-run �?下载 �?再次dry-run，确保第二次分析返回更新后的结果
"""

import time
from datetime import datetime
from unittest.mock import patch

import pytest

from share.types.data_types import DataType as GapDataType
from zinfra.base.audit import generate_trace_id
from zservices.data.unified_data_downloader import UnifiedDataDownloader
from zservices.services.gap_analysis_service import get_gap_analysis_service


class TestCacheInvalidationAfterDownload:
    """缓存失效机制测试�?""

    @pytest.fixture(autouse=True)
    def setup_test_environment(self):
        """设置测试环境"""
        self.trace_id = generate_trace_id()

        # 初始化服�?        self.gap_service = get_gap_analysis_service()
        self.downloader = UnifiedDataDownloader()

        # 测试数据
        self.test_symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        self.test_data_type = GapDataType.STOCK

        # 清理缓存，确保测试隔�?        self.gap_service.clear_cache()
        if hasattr(self.gap_service, 'coverage_analyzer'):
            self.gap_service.coverage_analyzer.invalidate_symbols_cache(
                symbols=self.test_symbols, data_type=self.test_data_type.value
            )

        yield

        # 测试清理
        self.gap_service.clear_cache()

    def test_cache_invalidation_after_successful_download(self):
        """测试成功下载后缓存失效机�?""

        # Step 1: 第一�?dry-run，建立缓�?        print("🔍 执行第一�?dry-run 分析...")
        first_result = self.gap_service.analyze_gaps(
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            use_full_market=False,
            force_refresh=False,  # 允许使用缓存
            trace_id=self.trace_id,
        )

        # 验证第一次分析结�?        assert first_result is not None
        assert first_result.data_type == self.test_data_type.value
        assert first_result.total_symbols == len(self.test_symbols)
        print(f"�?第一次分析完成，发现缺口: {first_result.total_gaps}�?)

        # Step 2: 模拟数据下载完成，触发缓存清�?        print("📥 模拟数据下载完成，触发缓存清�?..")

        # 构造验证结果，模拟成功下载
        validation_results = {"validated_symbols": self.test_symbols, "fund_files": [], "index_files": []}

        # 调用下载后的 catalog 更新方法，这会触发缓存清�?        self.downloader._update_catalog_after_validation(validation_results)
        print("🗑�?缓存清理完成")

        # Step 3: 等待一小段时间确保清理完成
        time.sleep(0.1)

        # Step 4: 第二�?dry-run，验证缓存已失效
        print("🔍 执行第二�?dry-run 分析...")
        second_result = self.gap_service.analyze_gaps(
            symbols=self.test_symbols,
            data_type=self.test_data_type,
            use_full_market=False,
            force_refresh=False,  # 不强制刷新，验证缓存失效
            trace_id=self.trace_id,
        )

        # 验证第二次分析结�?        assert second_result is not None
        assert second_result.data_type == self.test_data_type.value
        assert second_result.total_symbols == len(self.test_symbols)
        assert second_result.cache_hit is False  # 关键：应该不是缓存命�?        print(f"�?第二次分析完成，发现缺口: {second_result.total_gaps}�?)

        # Step 5: 验证分析时间戳不同（证明重新计算了）
        first_timestamp = datetime.fromisoformat(first_result.analysis_timestamp)
        second_timestamp = datetime.fromisoformat(second_result.analysis_timestamp)

        assert second_timestamp > first_timestamp, "第二次分析应该晚于第一�?

        time_diff = (second_timestamp - first_timestamp).total_seconds()
        assert time_diff > 0.05, f"两次分析间隔太短，可能使用了缓存: {time_diff}�?

        print(f"⏱️ 两次分析间隔: {time_diff:.3f}秒，确认未使用缓�?)

        print("🎉 缓存失效机制测试通过�?)

    def test_cache_invalidation_with_multiple_data_types(self):
        """测试多种数据类型的缓存失�?""

        test_scenarios = [
            {
                "data_type": GapDataType.STOCK,
                "validation_key": "validated_symbols",
                "symbols": ["000001.SZ", "600000.SH"],
            },
            {"data_type": GapDataType.FUND_DATA, "validation_key": "fund_files", "symbols": ["159919.SZ", "510050.SH"]},
            {
                "data_type": GapDataType.INDEX_DAILY,
                "validation_key": "index_files",
                "symbols": ["000001.SH", "399001.SZ"],
            },
        ]

        for scenario in test_scenarios:
            data_type = scenario["data_type"]
            symbols = scenario["symbols"]

            print(f"🧪 测试 {data_type.value} 数据类型缓存失效...")

            # 执行第一次分析但不存储结果，因为我们只需要触发缓�?            with patch.object(self.gap_service, '_resolve_target_symbols', return_value=symbols):
                _ = self.gap_service.analyze_gaps(
                    symbols=symbols, data_type=data_type, use_full_market=False, trace_id=self.trace_id
                )

            # 模拟下载完成
            validation_results = {scenario["validation_key"]: symbols}
            if scenario["validation_key"] == "fund_files":
                validation_results[scenario["validation_key"]] = [
                    {"symbol": symbol, "file_path": f"/data/{symbol}.csv"} for symbol in symbols
                ]
            elif scenario["validation_key"] == "index_files":
                validation_results[scenario["validation_key"]] = [
                    {"symbol": symbol, "file_path": f"/data/{symbol}.csv"} for symbol in symbols
                ]

            self.downloader._invalidate_related_cache(validation_results)

            # 执行第二次分�?            with patch.object(self.gap_service, '_resolve_target_symbols', return_value=symbols):
                second_result = self.gap_service.analyze_gaps(
                    symbols=symbols, data_type=data_type, use_full_market=False, trace_id=self.trace_id
                )

            # 验证缓存失效
            assert second_result.cache_hit is False
            print(f"�?{data_type.value} 缓存失效验证通过")

    def test_cache_invalidation_error_handling(self):
        """测试缓存失效过程中的错误处理"""

        # 模拟缓存清理失败的情�?        with patch.object(self.gap_service, 'invalidate_symbols', side_effect=Exception("缓存清理失败")):
            validation_results = {"validated_symbols": self.test_symbols}

            # 应该不抛出异常，错误被优雅处�?            try:
                self.downloader._invalidate_related_cache(validation_results)
                print("�?缓存清理失败时错误处理正�?)
            except Exception as e:
                pytest.fail(f"缓存清理失败不应该影响主流程: {e}")

    def test_manual_cache_invalidation(self):
        """测试手动缓存失效接口"""

        # 测试 GapAnalysisService.invalidate_symbols
        try:
            self.gap_service.invalidate_symbols(
                data_type=self.test_data_type, symbols=self.test_symbols, trace_id=self.trace_id
            )
            print("�?GapAnalysisService.invalidate_symbols 调用成功")
        except Exception as e:
            pytest.fail(f"手动缓存失效失败: {e}")

        # 测试 AccurateCoverageAnalyzer.invalidate_symbols_cache
        if hasattr(self.gap_service, 'coverage_analyzer'):
            try:
                self.gap_service.coverage_analyzer.invalidate_symbols_cache(
                    symbols=self.test_symbols, data_type=self.test_data_type.value, trace_id=self.trace_id
                )
                print("�?AccurateCoverageAnalyzer.invalidate_symbols_cache 调用成功")
            except Exception as e:
                pytest.fail(f"覆盖率分析器缓存失效失败: {e}")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
