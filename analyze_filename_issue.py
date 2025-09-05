#!/usr/bin/env python3
"""详细分析股票数据文件命名问题"""

from pathlib import Path

import pandas as pd

print("=== 分析股票数据文件命名问题 ===")


# 1. 创建一个测试DataFrame，模拟下载的数据
def create_test_dataframe():
    """创建测试数据"""
    data = {
        "open": [10.0, 10.2, 10.1, 10.3, 10.5, 10.4, 10.6, 10.7, 10.8, 10.9],
        "high": [10.2, 10.3, 10.3, 10.4, 10.6, 10.5, 10.7, 10.8, 10.9, 11.0],
        "low": [9.9, 10.1, 10.0, 10.2, 10.3, 10.3, 10.5, 10.6, 10.7, 10.8],
        "close": [10.1, 10.2, 10.1, 10.3, 10.5, 10.4, 10.6, 10.7, 10.8, 10.9],
    }
    # 创建DataFrame并添加日期索引
    dates = pd.date_range(start="2024-01-01", periods=10)
    df = pd.DataFrame(data, index=dates)
    return df


# 2. 测试不同索引情况下的文件名生成
def test_filename_generation():
    """测试文件名生成"""
    print("\n=== 测试不同索引情况下的文件名生成 ===")
    print("\n测试1: 使用默认数字索引")
    df1 = pd.DataFrame({"value": [1, 2, 3]})
    print(f"索引类型: {type(df1.index[0])}")
    print(f"索引值: {df1.index[0]}, {df1.index[-1]}")
    print(f"是否有date列: {'date' in df1.columns}")

    print("\n测试2: 使用日期索引")
    df2 = create_test_dataframe()
    print(f"索引类型: {type(df2.index[0])}")
    print(f"索引值: {df2.index[0]}, {df2.index[-1]}")
    # 测试文件名生成
    min_date = df2.index.min()
    max_date = df2.index.max()
    print(f"从索引获取的min_date: {min_date}, max_date: {max_date}")
    # 模拟文件名生成逻辑
    if hasattr(min_date, "strftime"):
        filename = f"test_{min_date.strftime('%Y%m%d')}_{max_date.strftime('%Y%m%d')}.csv"
        print(f"生成的文件名: {filename}")


# 3. 检查实际文件命名模式
def check_file_naming_pattern():
    """检查文件命名模式"""
    print("\n=== 检查实际文件命名模式 ===")
    # 检查数据目录
    data_dir = Path("data")
    if data_dir.exists():
        csv_files = list(data_dir.glob("**/*.csv"))
        print(f"找到 {len(csv_files)} 个CSV文件")
        # 统计命名模式
        pattern_count = {}
        for _file in csv_files[:50]:  # 检查前50个文件
            pattern = _file.name.split("_")[0] if "_" in _file.name else "other"
            pattern_count[pattern] = pattern_count.get(pattern, 0) + 1
        print("文件命名模式统计:")
        for pattern, count in sorted(pattern_count.items(), key=lambda x: x[1], reverse=True):
            print(f"  {pattern}: {count} 个文件")
    else:
        print(f"数据目录不存在: {data_dir}")


# 4. 检查DataFrame索引类型
def check_dataframe_index():
    """检查DataFrame索引类型"""
    print("\n=== 检查DataFrame索引类型 ===")
    # 创建不同类型的DataFrame
    df_numeric = pd.DataFrame({"value": [1, 2, 3]})
    df_date = create_test_dataframe()
    print("数字索引DataFrame:")
    print(f"  索引类型: {type(df_numeric.index[0])}")
    print(f"  索引dtype: {df_numeric.index.dtype}")
    print("日期索引DataFrame:")
    print(f"  索引类型: {type(df_date.index[0])}")
    print(f"  索引dtype: {df_date.index.dtype}")
    print(f"  索引是否为日期类型: {pd.api.types.is_datetime64_any_dtype(df_date.index)}")


if __name__ == "__main__":
    # 运行所有分析
    test_filename_generation()
    check_file_naming_pattern()
    check_dataframe_index()
    print("\n=== 分析完成 ===")
