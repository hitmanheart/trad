#!/usr/bin/env python3
"""
测试指数数据多数据源功能
验证 load_index_data 支持多数据源和30分钟频率
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from data.data_loader import DataLoader
from utils.log_config import get_logger

logger = get_logger(__name__)

def test_index_data_sources():
    """测试指数数据的多数据源支持"""
    loader = DataLoader()

    # 测试参数
    index_code = "000001"  # 上证指数
    start_date = "2024-01-15"
    end_date = "2024-01-19"

    print("=== 测试指数数据多数据源支持 ===\n")

    # 1. 测试日线数据 - 默认数据源（自动回退）
    print("1. 测试日线数据 - 默认数据源（自动回退）")
    try:
        df_default = loader.load_index_data(index_code, start_date, end_date, frequency="daily")
        print(f"   默认数据源获取数据：{len(df_default)} 行")
        if not df_default.empty:
            print(f"   列名：{list(df_default.columns)}")
            print(f"   日期范围：{df_default.index.min()} 到 {df_default.index.max()}")
        print()
    except Exception as e:
        print(f"   错误：{e}\n")

    # 2. 测试日线数据 - 指定 AKShare
    print("2. 测试日线数据 - 指定 AKShare")
    try:
        df_akshare = loader.load_index_data(index_code, start_date, end_date, frequency="daily", source="akshare")
        print(f"   AKShare 获取数据：{len(df_akshare)} 行")
        if not df_akshare.empty:
            print(f"   列名：{list(df_akshare.columns)}")
        print()
    except Exception as e:
        print(f"   错误：{e}\n")

    # 3. 测试日线数据 - 指定 Tushare
    print("3. 测试日线数据 - 指定 Tushare")
    try:
        df_tushare = loader.load_index_data(index_code, start_date, end_date, frequency="daily", source="tushare")
        print(f"   Tushare 获取数据：{len(df_tushare)} 行")
        if not df_tushare.empty:
            print(f"   列名：{list(df_tushare.columns)}")
        print()
    except Exception as e:
        print(f"   错误：{e}\n")

    # 4. 测试日线数据 - 指定 Baostock
    print("4. 测试日线数据 - 指定 Baostock")
    try:
        df_baostock = loader.load_index_data(index_code, start_date, end_date, frequency="daily", source="baostock")
        print(f"   Baostock 获取数据：{len(df_baostock)} 行")
        if not df_baostock.empty:
            print(f"   列名：{list(df_baostock.columns)}")
        print()
    except Exception as e:
        print(f"   错误：{e}\n")

    # 5. 测试30分钟频率
    print("5. 测试30分钟频率")
    try:
        df_30min = loader.load_index_data(index_code, start_date, end_date, frequency="30min")
        print(f"   30分钟数据：{len(df_30min)} 行")
        if not df_30min.empty:
            print(f"   列名：{list(df_30min.columns)}")
            print(f"   时间范围：{df_30min.index.min()} 到 {df_30min.index.max()}")
        print()
    except Exception as e:
        print(f"   错误：{e}\n")

    # 6. 测试其他分钟级频率
    print("6. 测试其他分钟级频率")
    for freq in ["5min", "15min", "60min"]:
        try:
            df_freq = loader.load_index_data(index_code, start_date, end_date, frequency=freq)
            print(f"   {freq} 数据：{len(df_freq)} 行")
        except Exception as e:
            print(f"   {freq} 错误：{e}")
    print()

    # 7. 测试分钟级数据指定非 AKShare 数据源（应该警告并使用 AKShare）
    print("7. 测试分钟级数据指定非 AKShare 数据源")
    try:
        df_minute_tushare = loader.load_index_data(index_code, start_date, end_date, frequency="15min", source="tushare")
        print(f"   15分钟数据（指定Tushare但应使用AKShare）：{len(df_minute_tushare)} 行")
    except Exception as e:
        print(f"   错误：{e}")
    print()

def test_different_index_codes():
    """测试不同指数代码"""
    loader = DataLoader()

    print("=== 测试不同指数代码 ===\n")

    # 测试不同格式的指数代码
    test_codes = [
        "000001",      # 上证指数
        "000001.SH",   # 上证指数（带后缀）
        "399001",      # 深证成指
        "399001.SZ",   # 深证成指（带后缀）
        "000300",      # 沪深300
    ]

    start_date = "2024-01-18"
    end_date = "2024-01-19"

    for code in test_codes:
        print(f"测试指数代码：{code}")
        try:
            # 测试日线数据
            df_daily = loader.load_index_data(code, start_date, end_date, frequency="daily")
            print(f"   日线数据：{len(df_daily)} 行")

            # 测试30分钟数据
            df_30min = loader.load_index_data(code, start_date, end_date, frequency="30min")
            print(f"   30分钟数据：{len(df_30min)} 行")

        except Exception as e:
            print(f"   错误：{e}")
        print()

if __name__ == "__main__":
    try:
        test_index_data_sources()
        test_different_index_codes()
        print("测试完成！")
    except Exception as e:
        logger.error(f"测试失败：{e}")
        print(f"测试失败：{e}")
