#!/usr/bin/env python3
"""测试数据加载器功能"""

try:
    from trad_data.loader.data_loader import DataLoader
    print("测试 DataLoader 导入成功")

    # 测试初始化
    dl = DataLoader()
    print("测试 DataLoader 初始化成功")

    # 测试配置获取
    config = dl._get_data_sources_config()
    print(f"测试数据源配置获取成功，配置类型: {type(config)}")

except Exception as e:
    print(f"测试 DataLoader 测试失败: {e}")

try:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager
    print("测试 UnifiedDataManager 导入成功")

    # 测试初始化
    udm = UnifiedDataManager()
    print("测试 UnifiedDataManager 初始化成功")

except Exception as e:
    print(f"测试 UnifiedDataManager 测试失败: {e}")

print("\n测试所有核心模块测试完成")
