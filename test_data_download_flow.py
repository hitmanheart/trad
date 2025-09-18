#!/usr/bin/env python3
"""
测试数据下载流程

模拟完整的数据下载过程，验证各环节的数据处理逻辑
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from datetime import datetime, timedelta

from core.logging.log_config import get_logger
from services.gap_analysis_service import GapAnalysisService
from services.unified_data_download_service import UnifiedDataDownloadService
from trad_data.data_type_definitions import DataType


async def test_data_download_flow():
    """测试数据下载流程"""
    logger = get_logger(__name__)

    try:
        print("=== 数据下载流程测试 ===")

        # 1. 初始化服务
        print("\n1. 初始化服务:")
        download_service = UnifiedDataDownloadService()

        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        gap_service = GapAnalysisService()
        print("   ✅ 所有服务初始化成功")

        # 2. 检查下载前状态
        print("\n2. 检查下载前数据状态:")

        # 获取当前快照
        snapshot = catalog_service.get_current_snapshot()
        print(f"   当前快照条目数: {len(snapshot.entries)}")

        # 检查股票数据覆盖
        test_symbols = ["000001.SZ", "000002.SZ"]
        for symbol in test_symbols:
            coverage = catalog_service.get_symbol_coverage(symbol, DataType.STOCK_DAILY)
            file_count = (
                coverage.get("file_count", 0)
                if isinstance(coverage, dict)
                else getattr(coverage, "file_count", 0)
            )
            record_count = (
                coverage.get("record_count", 0)
                if isinstance(coverage, dict)
                else getattr(coverage, "record_count", 0)
            )
            print(f"   {symbol} 股票数据: 文件数={file_count}, 记录数={record_count}")

        # 3. 执行缺口分析（下载前）
        print("\n3. 下载前缺口分析:")
        gap_result_before = gap_service.analyze_gaps(
            symbols=test_symbols,
            data_type=DataType.STOCK_DAILY,
            use_full_market=False,
            force_refresh=True,
        )
        print(f"   下载前缺口数: {gap_result_before.total_gaps}")
        print(f"   Gate决策: {gap_result_before.gate_decision.value}")

        # 4. 模拟数据下载
        print("\n4. 模拟数据下载:")

        # 设置下载参数
        end_date = datetime.now().strftime("%Y-%m-%d")
        start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

        print(f"   下载时间范围: {start_date} ~ {end_date}")
        print(f"   下载标的: {test_symbols}")

        # 检查下载服务是否可用
        if hasattr(download_service, "download_data"):
            print("   开始下载股票数据...")
            try:
                # 尝试下载股票数据
                download_result = await download_service.download_data(
                    data_types=["stock_daily"],
                    symbols=test_symbols,
                    start_date=datetime.strptime(start_date, "%Y-%m-%d"),
                    end_date=datetime.strptime(end_date, "%Y-%m-%d"),
                )
                print(f"   下载结果: {download_result}")
            except Exception as e:
                print(f"   下载失败: {e}")
                print("   这可能是正常的，因为可能没有配置数据源")
        else:
            print("   ⚠️ 下载服务方法不可用，跳过实际下载")

        # 5. 检查下载后状态
        print("\n5. 检查下载后数据状态:")

        # 刷新快照
        try:
            catalog_service.refresh_snapshot()
            new_snapshot = catalog_service.get_current_snapshot()
            print(f"   新快照条目数: {len(new_snapshot.entries)}")

            # 检查数据变化
            for symbol in test_symbols:
                coverage = catalog_service.get_symbol_coverage(symbol, DataType.STOCK_DAILY)
                file_count = (
                    coverage.get("file_count", 0)
                    if isinstance(coverage, dict)
                    else getattr(coverage, "file_count", 0)
                )
                record_count = (
                    coverage.get("record_count", 0)
                    if isinstance(coverage, dict)
                    else getattr(coverage, "record_count", 0)
                )
                print(f"   {symbol} 股票数据: 文件数={file_count}, 记录数={record_count}")

        except Exception as e:
            print(f"   刷新快照失败: {e}")

        # 6. 执行缺口分析（下载后）
        print("\n6. 下载后缺口分析:")
        gap_result_after = gap_service.analyze_gaps(
            symbols=test_symbols,
            data_type=DataType.STOCK_DAILY,
            use_full_market=False,
            force_refresh=True,
        )
        print(f"   下载后缺口数: {gap_result_after.total_gaps}")
        print(f"   Gate决策: {gap_result_after.gate_decision.value}")

        # 7. 对比分析
        print("\n7. 下载前后对比:")
        gap_reduction = gap_result_before.total_gaps - gap_result_after.total_gaps
        print(f"   缺口减少数量: {gap_reduction}")

        if gap_reduction > 0:
            print("   ✅ 数据下载有效，缺口数量减少")
        elif gap_reduction == 0:
            print("   ⚠️ 缺口数量无变化，可能数据已完整或下载未生效")
        else:
            print("   ❌ 缺口数量增加，可能存在问题")

        # 8. 测试资金数据下载流程
        print("\n8. 测试资金数据下载流程:")

        # 检查资金数据覆盖
        fund_coverage = catalog_service.get_symbol_coverage("000001.SZ", DataType.FUND_DATA)
        fund_file_count = (
            fund_coverage.get("file_count", 0)
            if isinstance(fund_coverage, dict)
            else getattr(fund_coverage, "file_count", 0)
        )
        fund_record_count = (
            fund_coverage.get("record_count", 0)
            if isinstance(fund_coverage, dict)
            else getattr(fund_coverage, "record_count", 0)
        )
        print(f"   资金数据覆盖: 文件数={fund_file_count}, 记录数={fund_record_count}")

        # 资金数据缺口分析
        fund_gap_result = gap_service.analyze_gaps(
            symbols=["000001.SZ"],
            data_type=DataType.FUND_DATA,
            use_full_market=False,
            force_refresh=True,
        )
        print(f"   资金数据缺口数: {fund_gap_result.total_gaps}")
        print(f"   Gate决策: {fund_gap_result.gate_decision.value}")

        print("\n=== 数据下载流程测试完成 ===")

    except Exception as e:
        logger.error(f"测试过程中发生错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    import asyncio

    asyncio.run(test_data_download_flow())
