import os
import sys

import numpy as np
import pandas as pd

# Add the project root to the path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from trad_data.data_cleaner import DataCleaner
from trad_data.data_processor import DataProcessor
from trad_data.data_validator_module import DataValidator
from trad_data.feature_calculator import FeatureCalculator


def create_test_data():
    """创建测试数据"""
    # 创建日期范围
    dates = pd.date_range(start="2023-01-01", end="2023-01-31", freq="D")

    # 创建测试数据
    data = {
        "trade_date": dates.strftime("%Y%m%d"),
        "ts_code": "000001.SZ",
        "open": np.random.uniform(10, 20, len(dates)),
        "high": np.random.uniform(20, 30, len(dates)),
        "low": np.random.uniform(5, 15, len(dates)),
        "close": np.random.uniform(15, 25, len(dates)),
        "volume": np.random.uniform(1000000, 5000000, len(dates)),
        "amount": np.random.uniform(10000000, 50000000, len(dates)),
    }

    # 添加一些缺失值和异常值用于测试
    df = pd.DataFrame(data)
    df.loc[5, "close"] = np.nan  # 添加缺失值
    df.loc[10, "high"] = 50  # 添加异常值

    return df


def test_data_cleaner():
    """测试DataCleaner"""
    print("测试DataCleaner...")
    df = create_test_data()
    cleaner = DataCleaner()

    # 测试数据清洗
    cleaned_df = cleaner.clean_data(df, "daily")
    print(f"原始数据行数: {len(df)}, 清洗后数据行数: {len(cleaned_df)}")

    # 测试类型转换
    cleaner.enforce_data_types(cleaned_df)
    print("数据类型转换完成")

    print("DataCleaner测试完成\n")


def test_data_validator():
    """测试DataValidator"""
    print("测试DataValidator...")
    df = create_test_data()
    validator = DataValidator()

    # 测试数据验证
    validation_result = validator.validate_data(df, "daily")
    print(f"数据验证结果: {validation_result}")

    quality_report = validator.validate_data_quality(df)
    print(f"数据质量报告: {quality_report}")

    print("DataValidator测试完成\n")


def test_feature_calculator():
    """测试FeatureCalculator"""
    print("测试FeatureCalculator...")
    df = create_test_data()
    calculator = FeatureCalculator()

    # 设置数据
    calculator.set_data(df)

    # 测试特征计算
    features = ["ma", "rsi"]
    result_df = calculator.calculate_features(features)
    print(f"原始列数: {len(df.columns)}, 计算特征后列数: {len(result_df.columns)}")

    print("FeatureCalculator测试完成\n")


def test_data_processor():
    """测试重构后的DataProcessor"""
    print("测试重构后的DataProcessor...")
    df = create_test_data()

    # 创建DataProcessor实例
    processor = DataProcessor()

    # 测试数据清洗
    cleaned_df = processor.clean_data(df, "daily")
    print(f"DataProcessor清洗后数据行数: {len(cleaned_df)}")

    # 测试技术指标计算
    if len(cleaned_df) > 0 and processor.indicator_manager:
        indicator_configs = [
            {"name": "atr", "params": {"period": 14}},
            {"name": "kdj", "params": {}},
            {"name": "roc", "params": {}},
            {"name": "cci", "params": {}},
        ]
        indicators_df = processor.indicator_manager.calculate(cleaned_df, indicator_configs)
        print(f"技术指标计算后列数: {len(indicators_df.columns)}")

    print("DataProcessor测试完成\n")


def main():
    """主测试函数"""
    print("开始测试重构后的数据处理模块...\n")

    try:
        test_data_cleaner()
        test_data_validator()
        test_feature_calculator()
        test_data_processor()

        print("所有测试完成!")
    except Exception as e:
        print(f"测试过程中出现错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
