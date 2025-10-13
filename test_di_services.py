#!/usr/bin/env python3
"""验证DI容器中新增服务的注册和获取
"""

from zinfra.di.service_bootstrap import get_bootstrap_instance
from zinfra.di.service_locator import get_service, get_service_locator


def main():
    """验证服务注册和获取"""
    print("开始验证DI容器中的服务注册...")

    # 初始化服务
    bootstrap = get_bootstrap_instance()
    bootstrap.register_all_services()
    locator = get_service_locator()
    print(f"✓ 服务定位器初始化成功: {type(locator).__name__}")

    # 验证AI进化框架服务
    try:
        ai_framework = get_service("ai_evolutionary_framework")
        print(f"✓ AI进化框架服务获取成功: {type(ai_framework).__name__}")
    except Exception as e:
        print(f"✗ AI进化框架服务获取失败: {e}")

    # 验证进化监控器服务
    try:
        evolution_monitor = get_service("evolution_monitor")
        print(f"✓ 进化监控器服务获取成功: {type(evolution_monitor).__name__}")
    except Exception as e:
        print(f"✗ 进化监控器服务获取失败: {e}")

    # 验证分区进化运行器服务
    try:
        zoned_runner = get_service("zoned_evolution_runner")
        print(f"✓ 分区进化运行器服务获取成功: {type(zoned_runner).__name__}")

        # 验证依赖注入是否正常工作
        if hasattr(zoned_runner, "ai_framework") and hasattr(zoned_runner, "evolution_monitor"):
            print("✓ 分区进化运行器依赖注入正常")
        else:
            print("✗ 分区进化运行器依赖注入异常")

    except Exception as e:
        print(f"✗ 分区进化运行器服务获取失败: {e}")

    print("\n服务依赖验证完成")

if __name__ == "__main__":
    main()
