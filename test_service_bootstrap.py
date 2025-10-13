#!/usr/bin/env python3
"""测试服务引导程序的初始化和服务注册
"""

try:
    from zinfra.di.container import Container
    from zinfra.di.service_bootstrap import ServiceBootstrap
    print("✅ 服务引导和容器导入成功")

    # 创建服务容器
    container = Container.get_instance()
    print("✅ 服务容器创建成功")

    # 创建服务引导实例
    bootstrap = ServiceBootstrap(container)
    print("✅ 服务引导实例创建成功")

    # 注册所有服务
    bootstrap.register_all_services()
    print("✅ 所有服务注册完成")

    # 验证 ai_evolutionary_framework 是否已注册
    try:
        ai_framework = container.resolve("ai_evolutionary_framework")
        print(f"✅ ai_evolutionary_framework 服务解析成功: {type(ai_framework)}")

        if ai_framework is None:
            print("⚠️ ai_evolutionary_framework 服务返回 None")
        else:
            print(f"✅ ai_evolutionary_framework 服务类型: {type(ai_framework)}")

    except Exception as e:
        print(f"❌ ai_evolutionary_framework 服务解析失败: {e}")

    # 验证 evolution_monitor 是否已注册
    try:
        evolution_monitor = container.resolve("evolution_monitor")
        print(f"✅ evolution_monitor 服务解析成功: {type(evolution_monitor)}")

        if evolution_monitor is None:
            print("⚠️ evolution_monitor 服务返回 None")
        else:
            print(f"✅ evolution_monitor 服务类型: {type(evolution_monitor)}")

    except Exception as e:
        print(f"❌ evolution_monitor 服务解析失败: {e}")

    # 验证 zoned_evolution_runner 是否已注册
    try:
        zoned_runner = container.resolve("zoned_evolution_runner")
        print(f"✅ zoned_evolution_runner 服务解析成功: {type(zoned_runner)}")

        if zoned_runner is None:
            print("⚠️ zoned_evolution_runner 服务返回 None")
        else:
            print(f"✅ zoned_evolution_runner 服务类型: {type(zoned_runner)}")

    except Exception as e:
        print(f"❌ zoned_evolution_runner 服务解析失败: {e}")

except Exception as e:
    print(f"❌ 测试失败: {e}")
    import traceback
    traceback.print_exc()
