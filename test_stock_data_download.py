#!/usr/bin/env python3
"""
测试股票数据下载脚本

用于验证股票数据下载功能是否正常工作
"""

import sys

sys.path.insert(0, "/app")

from datetime import datetime, timedelta

from config import UnifiedConfigManagerV2
from services.unified_data_downloader import UnifiedDataDownloader


def test_stock_data_download():
    """测试股票数据下载功能"""
    print("=== 股票数据下载测试 ===")

    try:
        # 初始化配置管理器和下载器
        config_manager = UnifiedConfigManagerV2()
        downloader = UnifiedDataDownloader(config_manager)

        # 测试股票代码
        test_symbols = ["000001", "000002", "600000"]

        print(f"测试股票代码: {test_symbols}")

        # 先进行dry-run分析
        print("\n【第一步】执行dry-run分析")
        dry_run_result = downloader.trigger_unified_download(
            symbols=test_symbols, dry_run=True, use_full_market=False, data_type="stock"
        )

        print(f"Dry-run结果: {dry_run_result}")

        # 如果dry-run成功，执行实际下载
        if isinstance(dry_run_result, dict) and not dry_run_result.get("error"):
            print("\n【第二步】执行实际数据下载")
            download_result = downloader.trigger_unified_download(
                symbols=test_symbols, dry_run=False, use_full_market=False, data_type="stock"
            )

            print(f"下载结果: {download_result}")

            if download_result:
                print("✅ 股票数据下载成功")
            else:
                print("❌ 股票数据下载失败")
        else:
            print(f"❌ Dry-run分析失败: {dry_run_result}")

    except Exception as e:
        print(f"❌ 测试过程中出现异常: {e}")
        import traceback

        traceback.print_exc()


def test_specific_date_download():
    """测试指定日期范围的股票数据下载"""
    print("\n=== 指定日期范围下载测试 ===")

    try:
        config_manager = UnifiedConfigManagerV2()
        downloader = UnifiedDataDownloader(config_manager)

        # 测试股票代码
        test_symbols = ["000001"]

        # 设置日期范围（使用配置化时间窗口）
        try:
            from config.time_window_config import calculate_date_range

            start_date_str, end_date_str = calculate_date_range("test_data_download")
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except Exception:
            # 向后兼容：配置加载失败时使用默认值（最近一周）
            end_date = datetime.now().date()
            start_date = end_date - timedelta(days=7)

        print(f"测试股票: {test_symbols}")
        print(f"日期范围: {start_date} 到 {end_date}")

        # 执行指定日期下载
        result = downloader.download_specific_stocks(
            symbols=test_symbols,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
        )

        print(f"指定日期下载结果: {result}")

        if result:
            print("✅ 指定日期范围下载成功")
        else:
            print("❌ 指定日期范围下载失败")

    except Exception as e:
        print(f"❌ 指定日期下载测试失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    # 执行测试
    test_stock_data_download()
    test_specific_date_download()

    print("\n=== 测试完成 ===")
