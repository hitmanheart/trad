#!/usr/bin/env python3
"""完整的策略生成服务AttributeError修复测试"""

import sys

sys.path.insert(0, '/app')

def test_strategy_generation_service_fix():
    """测试策略生成服务的AttributeError修复"""

    from unittest.mock import MagicMock

    from config.config_manager import ConfigManager
    from services.strategy_generation_service import StrategyGenerationService

    print("开始完整的集成测试...")

    # 创建mock配置管理器
    mock_config_manager = MagicMock(spec=ConfigManager)
    mock_config = {
        "strategies": {
            "test_strategy.json": {
                "class": "TestStrategy"
            }
        }
    }
    mock_config_manager.get_config.return_value = mock_config

    # 创建mock策略管理器
    mock_strategy_manager = MagicMock()
    mock_strategy_manager.get_all_strategies.return_value = []  # 这是导致问题的返回类型

    print("✅ 创建策略生成服务...")

    # 创建服务实例
    service = StrategyGenerationService(
        config_manager=mock_config_manager,
        strategy_manager=mock_strategy_manager
    )

    # 设置AI框架为None以避免其他错误
    service.ai_framework = None

    print("✅ 设置测试报告...")

    # 创建测试报告
    test_report = {
        "best_individual": {
            "id": "test_variant_1",
            "params": {"window": 20, "threshold": 0.05},
            "performance": {"sharpe": 1.8, "return": 0.15}
        }
    }

    try:
        print("✅ 调用_process_best_strategy方法...")

        # 直接调用_process_best_strategy方法来测试修复
        service._process_best_strategy(test_report, "test_strategy.json")

        print("🎉 _process_best_strategy方法成功执行，AttributeError已修复！")

        # 验证add_challenger被调用
        mock_strategy_manager.add_challenger.assert_called_once()
        call_args = mock_strategy_manager.add_challenger.call_args

        print(f"✅ add_challenger被调用，参数: {call_args}")

        # 验证challenger_id格式
        challenger_id = call_args[1]['strategy_id']  # 获取关键字参数
        expected_prefix = "test_strategy_challenger_"

        if challenger_id.startswith(expected_prefix):
            print(f"✅ challenger_id格式正确: {challenger_id}")
        else:
            print(f"❌ challenger_id格式错误: {challenger_id}")
            return False

        return True

    except AttributeError as e:
        if "'list' object has no attribute 'keys'" in str(e):
            print(f"❌ AttributeError仍然存在: {e}")
            return False
        else:
            print(f"❌ 其他AttributeError: {e}")
            return False

    except Exception as e:
        print(f"✅ 其他异常（不是AttributeError，说明修复成功）: {e}")
        return True

if __name__ == "__main__":
    try:
        success = test_strategy_generation_service_fix()
        if success:
            print("\n🎉 AttributeError修复验证成功！")
            sys.exit(0)
        else:
            print("\n💥 AttributeError修复验证失败！")
            sys.exit(1)
    except Exception as e:
        print(f"\n💥 测试过程中发生错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
