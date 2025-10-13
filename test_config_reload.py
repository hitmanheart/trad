#!/usr/bin/env python3
"""测试配置重新加载"""

import sys
from pathlib import Path

# 添加项目根目录到路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

def test_config_reload():
    """测试配置重新加载"""
    print("🔄 测试配置重新加载...")

    try:
        from config.unified_config_v2 import _unified_config_manager

        print("1. 重新加载配置...")
        _unified_config_manager.reload_config()
        print("   ✅ 配置重新加载完成")

        print("2. 测试进化增强配置...")
        config = _unified_config_manager.get_evolution_enhancement_config()
        print(f"   - 配置类型: {type(config)}")
        print(f"   - 配置键: {list(config.keys()) if config else 'N/A'}")

        if config:
            print("3. 测试各节配置...")
            viz_config = config.get("visualization", {})
            print(f"   - 可视化配置: {viz_config}")

            zoned_config = config.get("zoned_evolution", {})
            print(f"   - 分区进化配置: {zoned_config}")

            param_config = config.get("parameter_optimization", {})
            print(f"   - 参数优化配置: {param_config}")

        print("4. 测试配置验证...")
        is_valid = _unified_config_manager.validate_evolution_enhancement_config()
        print(f"   - 配置验证结果: {'✅ 通过' if is_valid else '❌ 失败'}")

        return True

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_config_reload()
    sys.exit(0 if success else 1)
