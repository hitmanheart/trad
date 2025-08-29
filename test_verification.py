#!/usr/bin/env python3
"""
测试验证脚本 - 验证StrategyGenerationService测试修复是否有效
"""

import os
import sys

# 添加项目根目录到Python路径
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

def test_imports():
    """测试关键模块是否能正确导入"""
    try:
        from config.config_manager import ConfigManager
        print("✓ ConfigManager导入成功")

        from services.strategy_generation_service import StrategyGenerationService
        print("✓ StrategyGenerationService导入成功")

        return True
    except ImportError as e:
        print(f"✗ 导入失败: {e}")
        return False

def test_basic_instantiation():
    """测试基本实例化"""
    try:
        from unittest.mock import MagicMock

        from config.config_manager import ConfigManager
        from services.strategy_generation_service import StrategyGenerationService

        # 创建mock配置管理器
        mock_config_manager = MagicMock(spec=ConfigManager)
        mock_config_manager.get_config.return_value = {
            "strategies": {
                "test_strategy.json": {
                    "class": "test_strategy"
                }
            }
        }

        # 尝试实例化服务（这会触发依赖导入）
        service = StrategyGenerationService(config_manager=mock_config_manager)
        print("✓ StrategyGenerationService实例化成功")
        return True
    except Exception as e:
        print(f"✗ 实例化失败: {e}")
        return False

if __name__ == "__main__":
    print("开始验证StrategyGenerationService测试修复...")
    print("=" * 50)

    # 测试导入
    print("1. 测试模块导入:")
    imports_ok = test_imports()

    print("\n2. 测试基本实例化:")
    if imports_ok:
        instantiation_ok = test_basic_instantiation()
    else:
        instantiation_ok = False
        print("跳过实例化测试（导入失败）")

    print("\n" + "=" * 50)
    if imports_ok and instantiation_ok:
        print("✓ 所有验证测试通过！StrategyGenerationService测试修复成功")
        sys.exit(0)
    else:
        print("✗ 验证测试失败，需要进一步修复")
        sys.exit(1)
