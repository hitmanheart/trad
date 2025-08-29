#!/usr/bin/env python3
"""
验证脚本：确认修复后的promote测试是否通过
"""

import json
import os

# Import the actual StrategyManager
import sys

from unittest.mock import mock_open, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))
from strategies.strategy_manager import StrategyManager


def test_promote_challenger_to_champion_success():
    """测试修复后的promote功能"""

    # 配置和数据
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

    print("=== 测试修复后的promote功能 ===")

    with patch("builtins.open", new_callable=mock_open) as mock_file:
        # Arrange
        mock_file.return_value.read.return_value = json.dumps(mock_registry_data)
        manager = StrategyManager(strategy_dir="", config=config, data_cache=None, load_strategies=False)

        # Act
        success = manager.promote_challenger_to_champion("ChallengerStrategy1", "test_env")

        # Assert
        try:
            assert success, "promote_challenger_to_champion应该返回True"
            print("✓ 基本功能测试通过")

            # Verify the file was written to (修复后的断言)
            mock_file.assert_called_with("config/test_registry.json", "w", encoding="utf-8")
            print("✓ 文件调用断言通过")

            # Verify the content written
            written_content = "".join(call.args[0] for call in mock_file().write.call_args_list)
            updated_registry = json.loads(written_content)

            env_config = updated_registry["environments"]["test_env"]
            assert (
                env_config["champion_strategy_id"] == "ChallengerStrategy1"
            ), f"冠军策略ID不匹配：{env_config['champion_strategy_id']}"
            assert (
                env_config["previous_champion_id"] == "ChampionStrategy"
            ), f"前任冠军ID不匹配：{env_config['previous_champion_id']}"
            assert "last_promotion_date" in env_config, "缺少晋升日期"
            print("✓ 注册表更新验证通过")

            promoted_challenger = next(
                c for c in env_config["challenger_strategies"] if c["id"] == "ChallengerStrategy1"
            )
            assert promoted_challenger["status"] == "promoted", f"挑战者状态不正确：{promoted_challenger['status']}"
            assert "end_date" in promoted_challenger, "缺少结束日期"
            print("✓ 挑战者状态更新验证通过")

            print("\n🎉 所有测试断言都通过了！修复成功！")
            return True

        except AssertionError as e:
            print(f"❌ 测试失败: {e}")
            return False
        except Exception as e:
            print(f"❌ 测试出错: {e}")
            return False


if __name__ == "__main__":
    success = test_promote_challenger_to_champion_success()
    if success:
        print("\n✅ 修复验证成功！")
    else:
        print("\n❌ 修复验证失败！")
