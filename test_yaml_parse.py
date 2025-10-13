#!/usr/bin/env python3
"""测试YAML文件解析"""

import sys
from pathlib import Path

# 添加项目根目录到路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

def test_yaml_parse():
    """测试YAML文件解析"""
    print("📄 测试YAML文件解析...")

    try:
        import yaml

        yaml_file = Path("config/system/evolution_enhancement_config.yaml")
        print(f"1. 检查文件存在: {yaml_file.exists()}")

        if yaml_file.exists():
            print("2. 读取YAML文件...")
            with open(yaml_file, encoding="utf-8") as f:
                data = yaml.safe_load(f)

            print(f"   - YAML数据类型: {type(data)}")
            print(f"   - YAML数据: {data}")

            if data and "evolution_enhancement" in data:
                evolution_config = data["evolution_enhancement"]
                print(f"   - 进化增强配置: {evolution_config}")
                print(f"   - 配置键: {list(evolution_config.keys())}")
            else:
                print("   - 未找到evolution_enhancement配置")

        return True

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_yaml_parse()
    sys.exit(0 if success else 1)
