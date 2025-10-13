#!/usr/bin/env python3
"""测试数据加载器功�?""

try:
    from trad_data.loader.data_loader import DataLoader
    print("�?DataLoader 导入成功")
    
    # 测试初始�?    dl = DataLoader()
    print("�?DataLoader 初始化成�?)
    
    # 测试配置获取
    config = dl._get_data_sources_config()
    print(f"�?数据源配置获取成功，配置类型: {type(config)}")
    
except Exception as e:
    print(f"�?DataLoader 测试失败: {e}")

try:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager
    print("�?UnifiedDataManager 导入成功")
    
    # 测试初始�?    udm = UnifiedDataManager()
    print("�?UnifiedDataManager 初始化成�?)
    
except Exception as e:
    print(f"�?UnifiedDataManager 测试失败: {e}")

print("\n�?所有核心模块测试完�?)
