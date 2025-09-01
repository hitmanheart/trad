#!/usr/bin/env python3
"""
测试修复后的数据下载功能
"""

import os
import sys

from datetime import datetime, timedelta

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.config_manager import ConfigManager
from core.data.data_update_service import DataUpdateService
from core.system_status import SystemStatus
from trad_data.data_cache import DataCache
from trad_data.loader.data_source_manager import DataSourceManager


def test_fixed_download():
    """测试修复后的数据下载功能"""
    print("=== 测试修复后的数据下载功能 ===")

    try:
        # 初始化配置管理器
        config_manager = ConfigManager()
        config = config_manager.get_config()

        # 获取缓存目录配置
        cache_dir = config.get("data_cache_path", "./trad_data/cache")

        # 初始化各个组件
        data_cache = DataCache(cache_dir=cache_dir, config=config)
        system_status = SystemStatus()
        data_source_manager = DataSourceManager(config_manager, data_cache)

        # 创建数据更新服务
        DataUpdateService(
            config_manager=config_manager,
            data_source_manager=data_source_manager,
            data_cache=data_cache,
            system_status=system_status,
        )

        # 设置测试股票代码（少量测试）
        test_stocks = ["000001", "000002", "600000"]

        print(f"开始下载测试股票数据: {test_stocks}")

        # 设置下载状态
        system_status.set_data_loading_status(
            status="running", total_stocks=len(test_stocks), current_stock="", progress=0
        )

        # 执行下载
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")

        success_count = 0
        for i, stock_code in enumerate(test_stocks):
            print(f"正在下载 {stock_code}... ({i + 1}/{len(test_stocks)})")

            # 更新进度
            system_status.update_data_loading_progress(completed_stocks=i, current_stock=stock_code)

            try:
                # 尝试下载数据
                data = data_source_manager.get_loader("tushare").load_stock_daily(
                    stock_code=stock_code, start_date=start_date, end_date=end_date, adjust="hfq"
                )

                if data is not None and not data.empty:
                    # 保存到缓存
                    data_cache.save_stock_data(
                        stock_code=stock_code, data_type="stock_daily", data=data, source="tushare"
                    )
                    success_count += 1
                    print(f"✓ {stock_code} 下载成功，共 {len(data)} 条记录")
                else:
                    print(f"✗ {stock_code} 无数据")

            except Exception as e:
                print(f"✗ {stock_code} 下载失败: {e!s}")

        # 更新最终状态
        system_status.set_data_loading_status(
            status="completed", total_stocks=len(test_stocks), current_stock="", progress=100
        )

        print("\n=== 测试结果 ===")
        print(f"测试股票: {len(test_stocks)} 支")
        print(f"成功下载: {success_count} 支")
        print(f"最终状态: {system_status.get_status()}")

        return success_count == len(test_stocks)

    except Exception as e:
        print(f"测试失败: {e!s}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_fixed_download()
    sys.exit(0 if success else 1)
