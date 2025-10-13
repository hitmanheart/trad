#!/usr/bin/env python3
"""临时测试文件，验证配置模块导入功�?""

try:
    from config.config_utils import load_env
    print("�?config_utils.load_env 导入成功")
except ImportError as e:
    print(f"�?config_utils.load_env 导入失败: {e}")

try:
    from config.unified_config_v2 import get_unified_config
    print("�?unified_config_v2.get_unified_config 导入成功")
except ImportError as e:
    print(f"�?unified_config_v2.get_unified_config 导入失败: {e}")

try:
    from trad_data.loader.data_loader import DataLoader
    _ = DataLoader  # 防止未使用导入警�?    print("�?DataLoader 导入成功")
except ImportError as e:
    print(f"�?DataLoader 导入失败: {e}")

try:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager
    _ = UnifiedDataManager  # 防止未使用导入警�?    print("�?UnifiedDataManager 导入成功")
except ImportError as e:
    print(f"�?UnifiedDataManager 导入失败: {e}")

print("\n测试配置加载功能:")
try:
    config = get_unified_config()
    print(f"�?统一配置加载成功，数据源类型: {type(config.data_sources)}")
    print(f"  - MongoDB配置: {config.mongodb.host}:{config.mongodb.port}")
    print(f"  - Redis配置: {config.redis.host}:{config.redis.port}")
except Exception as e:
    print(f"�?统一配置加载失败: {e}")

try:
    env_config = load_env()
    print(f"�?环境配置加载成功，配置项数量: {len(env_config)}")
except Exception as e:
    print(f"�?环境配置加载失败: {e}")
