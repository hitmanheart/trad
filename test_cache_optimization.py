import os
import shutil
import time

from datetime import datetime, timedelta

import pandas as pd

from config.config_manager import get_config
from data.data_cache import DataCache


def test_cache_hit_ratio():
    print("===== 测试缓存命中率统计 =====")
    # 初始化缓存，使用统一配置
    unified_config = get_config()
    # 临时覆盖缓存路径用于测试
    unified_config['cache'] = unified_config.get('cache', {})
    unified_config['cache']['cache_dir'] = "./data/cache_test"
    cache = DataCache(config=unified_config)

    # 初始状态
    print(f"初始缓存命中率: {cache.get_cache_hit_ratio():.2%}")
    print(f"总请求数: {cache.cache_stats.get('total_requests', 0)}")
    print(f"缓存命中数: {cache.cache_stats.get('cache_hits', 0)}")
    print(f"缓存未命中数: {cache.cache_stats.get('cache_misses', 0)}")

    # 测试数据
    stock_code = "000001"
    start_date = "2023-01-01"
    end_date = "2023-01-10"
    adjust = "qfq"
    source = "akshare"

    # 生成测试数据
    dates = pd.date_range(start=start_date, end=end_date)
    data = pd.DataFrame(
        {
            "date": dates,
            "open": [10 + i * 0.1 for i in range(len(dates))],
            "close": [10.5 + i * 0.1 for i in range(len(dates))],
            "high": [11 + i * 0.1 for i in range(len(dates))],
            "low": [9.5 + i * 0.1 for i in range(len(dates))],
            "volume": [1000000 + i * 10000 for i in range(len(dates))],
        }
    )
    data.set_index("date", inplace=True)

    # 第一次请求，应该未命中
    print("\n第一次请求缓存...")
    cached_data = cache.get_cached_data("stock", stock_code, start_date, end_date, adjust, source)
    print(f"缓存命中: {cached_data is not None}")

    # 保存数据到缓存
    print("保存数据到缓存...")
    cache.save_data_to_cache("stock", stock_code, start_date, end_date, adjust, data, source)

    # 再次请求，应该命中
    print("再次请求缓存...")
    cached_data = cache.get_cached_data("stock", stock_code, start_date, end_date, adjust, source)
    print(f"缓存命中: {cached_data is not None}")

    # 多次请求，测试命中率
    print("\n多次请求缓存...")
    for i in range(5):
        cache.get_cached_data("stock", stock_code, start_date, end_date, adjust, source)
        time.sleep(0.1)

    # 打印统计结果
    print("\n缓存统计结果:")
    print(f"缓存命中率: {cache.get_cache_hit_ratio():.2%}")
    print(f"总请求数: {cache.cache_stats.get('total_requests', 0)}")
    print(f"缓存命中数: {cache.cache_stats.get('cache_hits', 0)}")
    print(f"缓存未命中数: {cache.cache_stats.get('cache_misses', 0)}")
    print(f"MongoDB命中数: {cache.cache_stats.get('mongodb_hits', 0)}")
    print(f"文件缓存命中数: {cache.cache_stats.get('file_hits', 0)}")

    # 清理测试缓存目录
    if os.path.exists("./data/cache_test"):
        shutil.rmtree("./data/cache_test")


def test_cache_cleanup():
    print("\n===== 测试缓存清理策略 =====")
    # 初始化缓存，使用统一配置并指定独立测试目录
    unified_config = get_config()
    unified_config['cache'] = unified_config.get('cache', {})
    unified_config['cache']['cache_dir'] = "./data/cache_test"
    cache = DataCache(config=unified_config)

    # 设置较小的最大缓存大小以触发清理
    cache.max_cache_size_mb = 0.1  # 100KB
    print(f"设置最大缓存大小: {cache.max_cache_size_mb}MB")

    # 打印初始缓存大小
    print(f"初始缓存大小: {cache._get_cache_size():.2f}MB")

    # 创建一些测试数据并保存到缓存
    print("创建测试数据并保存到缓存...")
    start_date = "2023-01-01"
    adjust = "qfq"
    source = "akshare"

    # 创建足够多的数据以触发大小限制
    for i in range(10):
        stock_code = f"0000{i + 1:02d}"
        end_date = (datetime.strptime(start_date, "%Y-%m-%d") + timedelta(days=10)).strftime("%Y-%m-%d")

        # 生成测试数据
        dates = pd.date_range(start=start_date, end=end_date)
        data = pd.DataFrame(
            {
                "date": dates,
                "open": [10 + i * 0.1 for i in range(len(dates))],
                "close": [10.5 + i * 0.1 for i in range(len(dates))],
                "high": [11 + i * 0.1 for i in range(len(dates))],
                "low": [9.5 + i * 0.1 for i in range(len(dates))],
                "volume": [1000000 + i * 10000 for i in range(len(dates))],
            }
        )
        data.set_index("date", inplace=True)

        # 保存到缓存
        cache.save_data_to_cache("stock", stock_code, start_date, end_date, adjust, data, source)
        print(f"已保存 {stock_code} 的数据到缓存")

        # 更新起始日期
        start_date = end_date

    # 打印创建数据后的缓存大小
    print(f"创建数据后的缓存大小: {cache._get_cache_size():.2f}MB")

    # 测试清理过期缓存
    print("测试清理过期缓存...")
    # 临时将过期时间设置为0天，以便清理所有缓存
    cache.expire_days = {"stock": 0, "index": 0, "financial": 0, "news": 0}
    cache.clear_expired_cache()

    # 打印清理后的缓存大小
    print(f"清理后的缓存大小: {cache._get_cache_size():.2f}MB")

    # 清理测试缓存目录
    if os.path.exists("./data/cache_test"):
        shutil.rmtree("./data/cache_test")


if __name__ == "__main__":
    # 测试缓存命中率
    test_cache_hit_ratio()

    # 测试缓存清理策略
    test_cache_cleanup()

    print("\n缓存优化测试完成!")
