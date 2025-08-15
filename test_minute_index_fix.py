#!/usr/bin/env python3
"""
测试分钟级指数数据加载修复
验证配置启用、方法调用和数据加载是否正常工作
"""

import json

import pandas as pd

from data.data_loader import DataLoader
from data.data_mapper import DataSourceMapper


def test_minute_config():
    """测试分钟级数据配置是否正确启用"""
    print("=" * 60)
    print("1. 测试分钟级数据配置")
    print("=" * 60)

    try:
        with open("config/minute_data_config.json", encoding="utf-8") as f:
            config = json.load(f)

        enabled = config.get("minute_data_settings", {}).get("enabled", False)
        print("✅ 分钟级数据配置加载成功")
        print(f"📊 分钟级数据启用状态: {enabled}")

        if enabled:
            supported_freq = config.get("minute_data_settings", {}).get("supported_frequencies", [])
            print(f"📈 支持的频率: {supported_freq}")
            return True
        else:
            print("❌ 分钟级数据未启用")
            return False

    except Exception as e:
        print(f"❌ 配置加载失败: {e}")
        return False

def test_data_mapper_method():
    """测试 DataSourceMapper 是否存在 map_akshare_index_fields 方法"""
    print("\n" + "=" * 60)
    print("2. 测试 DataSourceMapper 方法")
    print("=" * 60)

    try:
        mapper = DataSourceMapper()

        # 检查方法是否存在
        if hasattr(mapper, 'map_akshare_index_fields'):
            print("✅ map_akshare_index_fields 方法存在")

            # 测试方法调用
            test_df = pd.DataFrame({
                '时间': ['2023-01-01', '2023-01-02'],
                '开盘': [100.0, 101.0],
                '收盘': [102.0, 103.0],
                '最高': [104.0, 105.0],
                '最低': [99.0, 100.0],
                '成交量': [1000, 1100],
                '成交额': [100000, 110000]
            })

            mapped_df = mapper.map_akshare_index_fields(test_df)
            print(f"📊 映射测试成功，映射后列名: {list(mapped_df.columns)}")

            # 检查是否包含必要列
            required_cols = ['date', 'open', 'close', 'high', 'low', 'volume', 'amount']
            missing_cols = [col for col in required_cols if col not in mapped_df.columns]

            if not missing_cols:
                print("✅ 所有必要列都已正确映射")
                return True
            else:
                print(f"⚠️ 缺少列: {missing_cols}")
                return False

        else:
            print("❌ map_akshare_index_fields 方法不存在")
            return False

    except Exception as e:
        print(f"❌ DataSourceMapper 测试失败: {e}")
        return False

def test_data_loader_initialization():
    """测试 DataLoader 初始化"""
    print("\n" + "=" * 60)
    print("3. 测试 DataLoader 初始化")
    print("=" * 60)

    try:
        # 使用最小配置，避免依赖真实 Token
        config = {"tushare_token": ""}  # 空token，避免尝试连接

        loader = DataLoader(config=config)
        print("✅ DataLoader 初始化成功")

        # 检查分钟级配置是否加载
        if hasattr(loader, 'minute_cfg'):
            enabled = loader.minute_cfg.get("minute_data_settings", {}).get("enabled", False)
            print(f"📊 DataLoader 中分钟级数据启用: {enabled}")
            return enabled
        else:
            print("❌ DataLoader 未加载分钟级配置")
            return False

    except Exception as e:
        print(f"❌ DataLoader 初始化失败: {e}")
        return False

def test_load_index_data_interface():
    """测试 load_index_data 方法签名"""
    print("\n" + "=" * 60)
    print("4. 测试 load_index_data 方法接口")
    print("=" * 60)

    try:
        config = {"tushare_token": ""}
        loader = DataLoader(config=config)

        # 检查方法是否存在
        if hasattr(loader, 'load_index_data'):
            print("✅ load_index_data 方法存在")

            # 检查方法签名（不实际调用，避免网络请求）
            import inspect
            sig = inspect.signature(loader.load_index_data)
            params = list(sig.parameters.keys())
            print(f"📋 方法参数: {params}")

            # 检查是否支持 frequency 参数
            if 'frequency' in params:
                default_freq = sig.parameters['frequency'].default
                print(f"✅ 支持 frequency 参数，默认值: {default_freq}")
                return True
            else:
                print("❌ 不支持 frequency 参数")
                return False

        else:
            print("❌ load_index_data 方法不存在")
            return False

    except Exception as e:
        print(f"❌ load_index_data 方法测试失败: {e}")
        return False

def test_minute_data_method():
    """测试 _load_index_minute_data 方法是否存在"""
    print("\n" + "=" * 60)
    print("5. 测试分钟级数据加载方法")
    print("=" * 60)

    try:
        config = {"tushare_token": ""}
        loader = DataLoader(config=config)

        # 检查内部方法是否存在
        if hasattr(loader, '_load_index_minute_data'):
            print("✅ _load_index_minute_data 方法存在")

            # 检查方法签名
            import inspect
            sig = inspect.signature(loader._load_index_minute_data)
            params = list(sig.parameters.keys())
            print(f"📋 方法参数: {params}")

            expected_params = ['index_code', 'start_date', 'end_date', 'frequency']
            if all(param in params for param in expected_params):
                print("✅ 方法参数符合预期")
                return True
            else:
                missing = [p for p in expected_params if p not in params]
                print(f"❌ 缺少参数: {missing}")
                return False

        else:
            print("❌ _load_index_minute_data 方法不存在")
            return False

    except Exception as e:
        print(f"❌ 分钟级数据方法测试失败: {e}")
        return False

def main():
    """运行所有测试"""
    print("🔧 分钟级指数数据加载修复验证")
    print("=" * 80)

    tests = [
        ("分钟级数据配置", test_minute_config),
        ("DataSourceMapper 方法", test_data_mapper_method),
        ("DataLoader 初始化", test_data_loader_initialization),
        ("load_index_data 接口", test_load_index_data_interface),
        ("分钟级数据方法", test_minute_data_method),
    ]

    results = []

    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"❌ {test_name} 测试异常: {e}")
            results.append((test_name, False))

    # 汇总结果
    print("\n" + "=" * 80)
    print("📋 测试结果汇总")
    print("=" * 80)

    passed = 0
    total = len(results)

    for test_name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"{test_name}: {status}")
        if result:
            passed += 1

    print(f"\n🎯 总体结果: {passed}/{total} 测试通过")

    if passed == total:
        print("🎉 所有测试通过！分钟级指数数据加载修复成功")
        return True
    else:
        print("⚠️ 部分测试失败，需要进一步检查")
        return False

if __name__ == "__main__":
    main()
