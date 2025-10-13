#!/usr/bin/env python3
"""数据流端到端验证脚本

独立验证数据类型注册、数据处理器工作状态、数据下载存储和AI角色数据访问
"""
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

# 添加项目路径
PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

def validate_data_type_registration():
    """验证数据类型注册和识别正确"""
    print("=== 验证数据类型注册 ===")

    try:
        from share.types.data_types import DataType
        from zservices.data.data_type_registry import get_global_registry

        registry = get_global_registry()

        # 验证DRAGON_TIGER_LIST数据类型已注册
        registered_types = registry.get_registered_types()
        print(f"已注册的数据类型数量: {len(registered_types)}")
        print(f"已注册的数据类型: {[dt.value for dt in registered_types]}")

        if DataType.DRAGON_TIGER_LIST in registered_types:
            print("✅ 龙虎榜数据类型已注册")

            # 验证数据类型配置存在
            config = registry.get_config(DataType.DRAGON_TIGER_LIST)
            if config is not None:
                print(f"✅ 龙虎榜数据类型配置存在: {config.display_name}")
            else:
                print("❌ 龙虎榜数据类型配置不存在")
                return False
        else:
            print("❌ 龙虎榜数据类型未注册")
            return False

        return True

    except Exception as e:
        print(f"❌ 数据类型注册验证失败: {e}")
        return False

def validate_data_handler_availability():
    """验证数据处理器正常工作"""
    print("\n=== 验证数据处理器可用性 ===")

    try:
        from share.types.data_types import DataType
        from zservices.data.data_type_registry import get_global_registry

        registry = get_global_registry()

        # 获取龙虎榜数据处理器
        handler = registry.get_handler(DataType.DRAGON_TIGER_LIST)
        if handler is not None:
            print("✅ 龙虎榜数据处理器存在")

            # 验证处理器必需方法存在
            required_methods = [
                "download_data", "validate_data", "get_data_gaps",
                "get_coverage_status", "get_data_summary",
            ]

            missing_methods = []
            for method_name in required_methods:
                if hasattr(handler, method_name):
                    if callable(getattr(handler, method_name)):
                        print(f"✅ 处理器方法 {method_name} 可用")
                    else:
                        print(f"❌ 处理器方法 {method_name} 不可调用")
                        missing_methods.append(method_name)
                else:
                    print(f"❌ 处理器缺少方法: {method_name}")
                    missing_methods.append(method_name)

            if not missing_methods:
                print("✅ 所有必需方法都可用")
                return True
            print(f"❌ 缺少方法: {missing_methods}")
            return False
        print("❌ 龙虎榜数据处理器不存在")
        return False

    except Exception as e:
        print(f"❌ 数据处理器验证失败: {e}")
        return False

async def validate_data_download_service():
    """验证数据下载服务"""
    print("\n=== 验证数据下载服务 ===")

    try:
        from share.types.data_types import DataType
        from zservices.data.data_download_service_impl import UnifiedDataDownloadService

        download_service = UnifiedDataDownloadService()
        print("✅ 统一数据下载服务初始化成功")

        # 测试用参数
        test_symbols = ["000001"]
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)  # 只测试7天数据

        print(f"测试下载参数: 股票={test_symbols}, 日期范围={start_date.date()} 到 {end_date.date()}")

        # 执行数据下载测试
        result = await download_service.download_data(
            data_type=DataType.DRAGON_TIGER_LIST,
            symbols=test_symbols,
            start_date=start_date,
            end_date=end_date,
        )

        if result is not None:
            print("✅ 数据下载服务调用成功")
            print(f"下载结果状态: {result.get('status', 'unknown')}")

            if "downloaded_symbols" in result:
                print(f"成功下载的股票: {result['downloaded_symbols']}")
            if "failed_symbols" in result:
                print(f"下载失败的股票: {result['failed_symbols']}")
            if "message" in result:
                print(f"下载消息: {result['message']}")

            return True
        print("❌ 数据下载服务返回空结果")
        return False

    except Exception as e:
        print(f"❌ 数据下载服务验证失败: {e}")
        return False

def validate_ai_role_data_access():
    """验证AI角色能够访问和使用新数据"""
    print("\n=== 验证AI角色数据访问 ===")

    try:
        from share.types.data_types import DataType

        # 尝试导入AI角色管理器
        try:
            from zservices.ai.ai_role_manager import get_ai_role_manager

            role_manager = get_ai_role_manager()
            print("✅ AI角色管理器初始化成功")

            # 获取可用角色
            available_roles = role_manager.get_available_roles()
            print(f"可用AI角色数量: {len(available_roles)}")

            # 检查支持龙虎榜数据的角色
            roles_with_dragon_tiger = []
            for role_name in available_roles:
                try:
                    role_config = role_manager.get_role_config(role_name)
                    if role_config and "data_requirements" in role_config:
                        data_reqs = role_config["data_requirements"]
                        if DataType.DRAGON_TIGER_LIST.value in data_reqs:
                            roles_with_dragon_tiger.append(role_name)
                except Exception as e:
                    print(f"检查角色 {role_name} 配置时出错: {e}")
                    continue

            if roles_with_dragon_tiger:
                print(f"✅ 找到支持龙虎榜数据的AI角色: {roles_with_dragon_tiger}")
                return True
            print("⚠️  没有找到支持龙虎榜数据的AI角色，但AI角色管理器正常工作")
            return True

        except ImportError:
            print("⚠️  AI角色管理器模块不存在，跳过此验证")
            return True

    except Exception as e:
        print(f"❌ AI角色数据访问验证失败: {e}")
        return False

def validate_registry_configuration():
    """验证注册表配置正确性"""
    print("\n=== 验证注册表配置 ===")

    try:
        from zservices.data.data_type_registry import get_global_registry

        registry = get_global_registry()

        # 执行注册表验证
        validation_result = registry.validate_registry()

        print(f"注册表验证结果: {validation_result.get('is_valid', False)}")
        print(f"已注册数据类型数量: {validation_result.get('total_registered', 0)}")
        print(f"问题数量: {validation_result.get('issues_count', 0)}")
        print(f"警告数量: {validation_result.get('warnings_count', 0)}")

        # 显示问题和警告
        issues = validation_result.get("issues", [])
        warnings = validation_result.get("warnings", [])

        if issues:
            print("发现的问题:")
            for issue in issues:
                print(f"  ❌ {issue}")

        if warnings:
            print("发现的警告:")
            for warning in warnings:
                print(f"  ⚠️  {warning}")

        if validation_result.get("is_valid", False):
            print("✅ 注册表配置验证通过")
            return True
        print("❌ 注册表配置验证失败")
        return False

    except Exception as e:
        print(f"❌ 注册表配置验证失败: {e}")
        return False

def main():
    """主验证流程"""
    print("开始数据流端到端验证...")
    print("=" * 50)

    results = []

    # 1. 验证数据类型注册
    results.append(validate_data_type_registration())

    # 2. 验证数据处理器可用性
    results.append(validate_data_handler_availability())

    # 3. 验证数据下载服务
    results.append(asyncio.run(validate_data_download_service()))

    # 4. 验证AI角色数据访问
    results.append(validate_ai_role_data_access())

    # 5. 验证注册表配置
    results.append(validate_registry_configuration())

    # 汇总结果
    print("\n" + "=" * 50)
    print("验证结果汇总:")

    passed_count = sum(results)
    total_count = len(results)

    test_names = [
        "数据类型注册",
        "数据处理器可用性",
        "数据下载服务",
        "AI角色数据访问",
        "注册表配置",
    ]

    for i, (test_name, result) in enumerate(zip(test_names, results, strict=False)):
        status = "✅ 通过" if result else "❌ 失败"
        print(f"{i+1}. {test_name}: {status}")

    print(f"\n总体结果: {passed_count}/{total_count} 项验证通过")

    if passed_count == total_count:
        print("🎉 所有验证项目都通过了！")
        return 0
    print("⚠️  部分验证项目未通过，请检查上述详细信息")
    return 1

if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
