try:
    import zinfra.app_config
    _ = zinfra.app_config  # 防止未使用导入警�?
    print("�?zinfra.app_config 导入成功")

    import zservices.strategy
    _ = zservices.strategy  # 防止未使用导入警�?
    print("�?zservices.strategy 导入成功")

    print("�?循环依赖测试通过�?)

except ImportError as e:
    print(f"�?循环依赖测试失败: {e}")
    exit(1)
