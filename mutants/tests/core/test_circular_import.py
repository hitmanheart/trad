try:
    import core.app_config

    _ = core.app_config  # 防止未使用导入警告

    print("✓ core.app_config 导入成功")

    import services.strategy_generation_service

    _ = services.strategy_generation_service  # 防止未使用导入警告

    print("✓ services.strategy_generation_service 导入成功")

    print("✓ 循环依赖测试通过！")

except ImportError as e:
    print(f"✗ 导入失败: {e}")
except Exception as e:
    print(f"✗ 其他错误: {e}")
