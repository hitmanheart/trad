#!/usr/bin/env python3
"""测试服务定位器中 ai_evolutionary_framework 组件的注册和获取
"""

try:
    from zinfra.di.service_locator import get_service_locator
    print("✅ 服务定位器导入成功")

    service_locator = get_service_locator()
    print("✅ 服务定位器实例化成功")

    # 尝试获取 ai_evolutionary_framework 服务
    ai_framework = service_locator.get("ai_evolutionary_framework")
    print(f"✅ ai_evolutionary_framework 服务获取成功: {type(ai_framework)}")

    if ai_framework is None:
        print("⚠️ ai_evolutionary_framework 服务返回 None")
    else:
        print(f"✅ ai_evolutionary_framework 服务类型: {type(ai_framework)}")

except Exception as e:
    print(f"❌ 测试失败: {e}")
    import traceback
    traceback.print_exc()
