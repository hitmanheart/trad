#!/usr/bin/env python3
"""
调试脚本：分析test_promote_challenger_to_champion_success失败的原因
"""

import json
import os

# Import the actual StrategyManager
import sys

from unittest.mock import call, mock_open, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))
from strategies.strategy_manager import StrategyManager


def debug_promote_test():
    """调试promote测试失败原因"""

    # 复制测试配置
    config = {
        "environment": "test_env",
        "strategy_registry_path": "config/test_registry.json",
        "strategies": [
            {"name": "ChampionStrategy", "enabled": True, "type": "standard"},
            {"name": "ChallengerStrategy1", "enabled": True, "type": "standard"},
            {"name": "ChallengerStrategy2", "enabled": True, "type": "standard"},
        ],
    }

    mock_registry_data = {
        "environments": {
            "test_env": {
                "champion_strategy_id": "ChampionStrategy",
                "challenger_strategies": [
                    {"id": "ChallengerStrategy1", "status": "active"},
                    {"id": "ChallengerStrategy2", "status": "active"},
                ],
            }
        }
    }

    print("=== 开始调试promote测试 ===")
    print(f"配置的registry_path: {config.get('strategy_registry_path')}")
    print(f"Mock注册表数据: {json.dumps(mock_registry_data, indent=2)}")

    with patch("builtins.open", new_callable=mock_open) as mock_file:
        # 设置mock的返回值
        mock_file.return_value.read.return_value = json.dumps(mock_registry_data)

        # 创建StrategyManager实例
        print("\n=== 创建StrategyManager ===")
        manager = StrategyManager(strategy_dir="", config=config, data_cache=None, load_strategies=False)
        print(f"Manager registry_path: {manager.registry_path}")

        # 执行promote操作
        print("\n=== 执行promote操作 ===")
        success = manager.promote_challenger_to_champion("ChallengerStrategy1", "test_env")
        print(f"Promote结果: {success}")

        # 分析mock调用
        print("\n=== 分析mock_file调用 ===")
        print(f"总调用次数: {mock_file.call_count}")

        print("\n所有调用:")
        for i, call_obj in enumerate(mock_file.call_args_list):
            print(f"  Call {i}: {call_obj}")

        # 检查是否有写入调用
        print("\n=== 检查写入操作 ===")
        write_calls = [
            call_obj
            for call_obj in mock_file.call_args_list
            if len(call_obj.args) > 0
            and call_obj.args[0].endswith("test_registry.json")
            and len(call_obj.args) > 1
            and call_obj.args[1] == "w"
        ]

        print(f"写入调用数量: {len(write_calls)}")
        for i, write_call in enumerate(write_calls):
            print(f"  Write call {i}: {write_call}")

        # 检查预期的调用
        expected_call = call("config/test_registry.json", "w")
        print(f"\n预期调用: {expected_call}")
        print(f"是否包含预期调用: {expected_call in mock_file.call_args_list}")

        # 检查写入的内容
        print("\n=== 检查写入内容 ===")
        if mock_file().write.call_args_list:
            written_content = "".join(call_obj.args[0] for call_obj in mock_file().write.call_args_list)
            print(f"写入内容长度: {len(written_content)}")
            try:
                updated_registry = json.loads(written_content)
                print("成功解析写入的JSON内容:")
                print(json.dumps(updated_registry, indent=2))

                # 验证内容
                env_config = updated_registry.get("environments", {}).get("test_env", {})
                print("\n=== 验证更新内容 ===")
                print(f"新的冠军策略ID: {env_config.get('champion_strategy_id')}")
                print(f"前任冠军策略ID: {env_config.get('previous_champion_id')}")
                print(f"包含晋升日期: {'last_promotion_date' in env_config}")

                challenger_strategies = env_config.get("challenger_strategies", [])
                promoted_challenger = next((c for c in challenger_strategies if c["id"] == "ChallengerStrategy1"), None)
                if promoted_challenger:
                    print(f"晋升的挑战者状态: {promoted_challenger.get('status')}")
                    print(f"包含结束日期: {'end_date' in promoted_challenger}")
                else:
                    print("未找到晋升的挑战者")

            except json.JSONDecodeError as e:
                print(f"无法解析写入的JSON内容: {e}")
        else:
            print("没有检测到写入操作")

    print("\n=== 调试完成 ===")


if __name__ == "__main__":
    debug_promote_test()
