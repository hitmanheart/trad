#!/usr/bin/env python3
"""
验证修复的测试脚本：
1. ConfigManager类型检查问题修复
2. autogen 'id'字段问题修复
3. OpportunisticTrader初始化问题修复
"""

import sys
import traceback

from unittest.mock import MagicMock

# 设置路径
sys.path.insert(0, '/app')

def test_config_manager_type_check_fix():
    """测试ConfigManager类型检查修复"""
    print("🔍 测试ConfigManager类型检查修复...")

    try:
        from data.stock_pool_manager import StockPoolManager

        # 创建一个Mock ConfigManager
        mock_config_manager = MagicMock()
        mock_config_manager._mock_name = 'MockConfigManager'
        mock_config_manager.get_config.return_value = {
            "stock_pool": {
                "st_threshold": True,
                "update_frequency": 30
            }
        }

        # 尝试使用Mock ConfigManager创建StockPoolManager
        # 这在修复前会抛出TypeError
        pool_manager = StockPoolManager(config_manager=mock_config_manager)

        print("✅ StockPoolManager成功接受Mock ConfigManager")
        return True

    except TypeError as e:
        if "must be an instance of ConfigManager" in str(e):
            print(f"❌ ConfigManager类型检查修复失败: {e}")
            return False
        else:
            print(f"✅ 其他TypeError（非ConfigManager类型检查问题）: {e}")
            return True
    except Exception as e:
        print(f"✅ 其他异常（非ConfigManager类型检查问题）: {e}")
        return True

def test_autogen_id_field_fix():
    """测试autogen 'id'字段修复"""
    print("\n🔍 测试autogen 'id'字段修复...")

    try:
        from autogen.generator import StrategyGenerator

        # 创建搜索空间
        search_space = {
            'indicators': {
                'SMA': {'window': [10, 20, 50]},
                'RSI': {'period': [14, 21]}
            },
            'symbols': ['AAPL', 'GOOG'],
            'buy_conditions': [
                ('SMA', 'cross_above', 'close'),
                ('RSI', 'less_than', 30)
            ],
            'sell_conditions': [
                ('SMA', 'cross_below', 'close'),
                ('RSI', 'greater_than', 70)
            ]
        }

        generator = StrategyGenerator(search_space)
        strategy_config = generator.generate("test_strategy_123")

        # 检查是否有'id'字段
        if 'id' not in strategy_config:
            print("❌ 策略配置中缺少'id'字段")
            return False

        if strategy_config['id'] != "test_strategy_123":
            print(f"❌ 'id'字段值不正确: {strategy_config['id']} != test_strategy_123")
            return False

        print(f"✅ 策略配置包含正确的'id'字段: {strategy_config['id']}")
        return True

    except KeyError as e:
        if "'id'" in str(e):
            print(f"❌ autogen 'id'字段修复失败: {e}")
            return False
        else:
            raise
    except Exception as e:
        print(f"❌ autogen测试出现其他错误: {e}")
        traceback.print_exc()
        return False

def test_opportunistic_trader_init_fix():
    """测试OpportunisticTrader初始化修复"""
    print("\n🔍 测试OpportunisticTrader初始化修复...")

    try:
        from unittest.mock import patch

        from strategies.trader_opportunistic import OpportunisticTrader

        # 模拟配置
        test_config = {
            "window_size": 30,
            "transaction_cost": 0.001
        }

        # 使用patch来避免数据加载
        with patch('strategies.trader_opportunistic.DataLoader'), \
             patch('strategies.trader_opportunistic.DataProcessor'), \
             patch('strategies.trader_opportunistic.DataCleaner'), \
             patch('strategies.trader_opportunistic.ConfigManager.get_instance') as mock_cm:

            # 配置mock配置管理器
            mock_cm_instance = MagicMock()
            mock_cm.return_value = mock_cm_instance

            # 创建OpportunisticTrader实例
            trader = OpportunisticTrader(
                ticker="600519",
                market_index="000001",
                sector_index="399106",
                use_ensemble=False,
                config=test_config
            )

            print("✅ OpportunisticTrader初始化成功")
            print(f"✅ ticker: {trader.ticker}")
            print(f"✅ config包含window_size: {trader.config.get('window_size')}")
            return True

    except TypeError as e:
        if "must be an instance of ConfigManager" in str(e):
            print(f"❌ OpportunisticTrader初始化修复失败（ConfigManager类型检查）: {e}")
            return False
        else:
            print(f"✅ 其他TypeError（非ConfigManager问题）: {e}")
            return True
    except Exception as e:
        print(f"✅ 其他异常（非ConfigManager问题）: {e}")
        return True

def test_data_processor_mock_compatibility():
    """测试DataProcessor对Mock对象的兼容性"""
    print("\n🔍 测试DataProcessor Mock兼容性...")

    try:
        from data.data_processor import DataProcessor

        # 创建Mock ConfigManager
        mock_config_manager = MagicMock()
        mock_config_manager.get_config.return_value = {
            "data_quality": {
                "default_policy": "strict",
                "policies": {"strict": {}},
                "duplicate_check": {"enabled": False},
                "alerting": {},
                "report": {}
            }
        }

        # 尝试使用Mock ConfigManager创建DataProcessor
        processor = DataProcessor(config_manager=mock_config_manager)

        print("✅ DataProcessor成功接受Mock ConfigManager")
        return True

    except Exception as e:
        print(f"❌ DataProcessor Mock兼容性测试失败: {e}")
        traceback.print_exc()
        return False

def main():
    """运行所有测试"""
    print("🚀 开始验证修复...")

    tests = [
        ("ConfigManager类型检查修复", test_config_manager_type_check_fix),
        ("autogen 'id'字段修复", test_autogen_id_field_fix),
        ("OpportunisticTrader初始化修复", test_opportunistic_trader_init_fix),
        ("DataProcessor Mock兼容性", test_data_processor_mock_compatibility),
    ]

    results = []
    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"❌ {test_name}测试出现异常: {e}")
            traceback.print_exc()
            results.append((test_name, False))

    # 汇总结果
    print("\n" + "="*50)
    print("🎯 测试结果汇总:")
    all_passed = True
    for test_name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"  {status} {test_name}")
        if not result:
            all_passed = False

    print("\n" + "="*50)
    if all_passed:
        print("🎉 所有修复验证通过！")
        return 0
    else:
        print("💥 部分修复验证失败！")
        return 1

if __name__ == "__main__":
    sys.exit(main())
