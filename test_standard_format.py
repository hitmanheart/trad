"""
测试标准化数据格式的测试文件
验证删除兼容层后的数据加载是否正常
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from data.data_loader import DataLoader
from utils.log_config import get_logger

logger = get_logger(__name__)

def test_tushare_minute_data():
    """测试Tushare分钟数据标准化"""
    print("=== 测试Tushare分钟数据标准化 ===")

    loader = DataLoader()

    # 测试5分钟数据
    df = loader._load_tushare_minute_data("000001", "2024-01-01", "2024-01-05", "5min")

    print(f"数据形状: {df.shape}")
    print(f"列名: {list(df.columns)}")
    print(f"索引名: {df.index.name}")
    print("前5行数据:")
    print(df.head())

    # 检查是否为标准格式
    expected_columns = {'symbol', 'open', 'high', 'low', 'close', 'volume', 'amount'}
    actual_columns = set(df.columns)

    print(f"\n期望列: {expected_columns}")
    print(f"实际列: {actual_columns}")
    print(f"缺失列: {expected_columns - actual_columns}")
    print(f"额外列: {actual_columns - expected_columns}")

    return df

def test_tushare_daily_data():
    """测试Tushare日线数据标准化"""
    print("\n=== 测试Tushare日线数据标准化 ===")

    loader = DataLoader()

    # 测试日线数据
    df = loader._load_tushare_daily_data("000001", "2024-01-01", "2024-01-05")

    print(f"数据形状: {df.shape}")
    print(f"列名: {list(df.columns)}")
    print(f"索引名: {df.index.name}")
    print("前5行数据:")
    print(df.head())

    # 检查是否为标准格式
    expected_columns = {'symbol', 'open', 'high', 'low', 'close', 'volume', 'amount'}
    actual_columns = set(df.columns)

    print(f"\n期望列: {expected_columns}")
    print(f"实际列: {actual_columns}")
    print(f"缺失列: {expected_columns - actual_columns}")
    print(f"额外列: {actual_columns - expected_columns}")

    return df

def test_tushare_index_daily_data():
    """测试Tushare指数日线数据标准化"""
    print("\n=== 测试Tushare指数日线数据标准化 ===")

    loader = DataLoader()

    # 测试指数数据
    df = loader._load_tushare_index_daily_data("000001", "2024-01-01", "2024-01-05")

    print(f"数据形状: {df.shape}")
    print(f"列名: {list(df.columns)}")
    print(f"索引名: {df.index.name}")
    print("前5行数据:")
    print(df.head())

    # 检查是否为标准格式
    expected_columns = {'symbol', 'open', 'high', 'low', 'close', 'volume', 'amount'}
    actual_columns = set(df.columns)

    print(f"\n期望列: {expected_columns}")
    print(f"实际列: {actual_columns}")
    print(f"缺失列: {expected_columns - actual_columns}")
    print(f"额外列: {actual_columns - expected_columns}")

    return df

def test_load_stock_data():
    """测试load_stock_data的标准化接口"""
    print("\n=== 测试load_stock_data接口 ===")

    loader = DataLoader()

    # 测试日线数据
    df = loader.load_stock_data("000001", "2024-01-01", "2024-01-05", source="tushare", frequency="daily")

    print(f"数据形状: {df.shape}")
    print(f"列名: {list(df.columns)}")
    print(f"索引名: {df.index.name}")
    print("前5行数据:")
    print(df.head())

    return df

def test_load_index_data():
    """测试load_index_data的标准化接口"""
    print("\n=== 测试load_index_data接口 ===")

    loader = DataLoader()

    # 测试指数日线数据
    df = loader.load_index_data("000001", "2024-01-01", "2024-01-05", source="tushare", frequency="daily")

    print(f"数据形状: {df.shape}")
    print(f"列名: {list(df.columns)}")
    print(f"索引名: {df.index.name}")
    print("前5行数据:")
    print(df.head())

    return df

if __name__ == "__main__":
    try:
        # 先测试改造前的情况
        print("开始测试数据标准化...")

        # 分别测试各个方法
        minute_df = test_tushare_minute_data()
        daily_df = test_tushare_daily_data()
        index_df = test_tushare_index_daily_data()

        # 测试公共接口
        stock_df = test_load_stock_data()
        index_df2 = test_load_index_data()

        print("\n=== 测试总结 ===")
        print("所有测试完成，检查数据格式是否符合预期")

    except Exception as e:
        logger.error(f"测试过程中发生错误: {e}")
        print(f"错误: {e}")
