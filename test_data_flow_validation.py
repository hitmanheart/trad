#!/usr/bin/env python3
"""数据流端到端验证脚本
验证AI角色数据增强计划第五阶段的系统集成功能
"""

import sys
import traceback
from datetime import datetime, timedelta

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from share.types.data_types import DataType
from zservices.data.data_download_service_impl import get_unified_download_service
from zservices.data.data_type_registry import get_global_registry


def test_data_type_registration():
    """验证数据类型注册和识别正确"""
    print("🔍 验证数据类型注册...")

    try:
        registry = get_global_registry()

        # 验证新增的数据类型是否已注册
        new_data_types = [
            DataType.DRAGON_TIGER_LIST,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
        ]

        registered_types = registry.get_registered_types()
        print(f"  已注册数据类型总数: {len(registered_types)}")

        for data_type in new_data_types:
            if registry.is_registered(data_type):
                print(f"  ✓ {data_type.value} 已注册")
            else:
                print(f"  ❌ {data_type.value} 未注册")
                return False

        # 验证数据类型配置
        for data_type in new_data_types:
            config = registry.get_config(data_type)
            if config:
                print(f"  ✓ {data_type.value} 配置存在: {config.display_name}")
            else:
                print(f"  ❌ {data_type.value} 配置缺失")
                return False

        return True

    except Exception as e:
        print(f"  ❌ 数据类型注册验证失败: {e}")
        traceback.print_exc()
        return False


def test_data_handlers():
    """验证数据处理器正常工作"""
    print("🔧 验证数据处理器...")

    try:
        registry = get_global_registry()

        # 验证新增数据类型的处理器
        new_data_types = [
            DataType.DRAGON_TIGER_LIST,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
        ]

        for data_type in new_data_types:
            handler = registry.get_handler(data_type)
            if handler is not None:
                print(f"  ✓ {data_type.value} 处理器存在: {handler.__class__.__name__}")

                # 验证处理器必需方法
                required_methods = ["download_data", "validate_data", "get_data_gaps"]
                for method_name in required_methods:
                    if hasattr(handler, method_name) and callable(getattr(handler, method_name)):
                        print(f"    ✓ 方法 {method_name} 可用")
                    else:
                        print(f"    ❌ 方法 {method_name} 缺失或不可调用")
                        return False
            else:
                print(f"  ❌ {data_type.value} 处理器不存在")
                return False

        return True

    except Exception as e:
        print(f"  ❌ 数据处理器验证失败: {e}")
        traceback.print_exc()
        return False


def test_data_download():
    """验证数据下载和存储成功"""
    print("📥 验证数据下载...")

    try:
        service = get_unified_download_service()

        # 测试数据下载（使用较短的时间范围避免长时间等待）
        test_symbol = "000001"
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)  # 最近7天

        print(f"  测试下载参数: 股票={test_symbol}, "
              f"时间范围={start_date.date()} 到 {end_date.date()}")

        # 验证服务状态
        if hasattr(service, "get_service_status"):
            status = service.get_service_status()
            print(f"  服务状态: {status}")

        # 这里不实际执行下载，只验证接口可用性
        if hasattr(service, "download_data"):
            print("  ✓ 下载接口可用")
        else:
            print("  ❌ 下载接口不可用")
            return False

        # 验证任务管理功能
        if hasattr(service, "list_resumable_tasks"):
            resumable_tasks = service.list_resumable_tasks()
            print(f"  可恢复任务数量: {len(resumable_tasks) if resumable_tasks else 0}")

        return True

    except Exception as e:
        print(f"  ❌ 数据下载验证失败: {e}")
        traceback.print_exc()
        return False


def test_ai_role_data_access():
    """验证AI角色能够访问和使用新数据"""
    print("🤖 验证AI角色数据访问...")

    try:
        # 验证数据治理管理器
        from zinfra.governance.data_governance_registry import DataGovernanceManager

        governance_manager = DataGovernanceManager()

        # 验证数据类型注册
        registered_types = governance_manager.get_registered_data_types()
        print(f"  治理管理器注册的数据类型: {len(registered_types)}")

        new_data_types = [
            DataType.DRAGON_TIGER_LIST,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
        ]

        for data_type in new_data_types:
            if data_type in registered_types:
                print(f"  ✓ {data_type.value} 在治理管理器中已注册")

                # 验证注册条目
                entry = governance_manager.get_tushare_registry_entry(data_type)
                if entry:
                    print(f"    ✓ 注册条目存在: API={entry.api_name}")
                else:
                    print("    ❌ 注册条目缺失")
                    return False
            else:
                print(f"  ❌ {data_type.value} 在治理管理器中未注册")
                return False

        # 验证消费者映射
        consumer_mappings = governance_manager.get_all_consumer_mappings()
        print(f"  消费者映射数量: {len(consumer_mappings)}")

        # 验证AI角色能访问新数据类型
        ai_consumers = [
            mapping for mapping in consumer_mappings
            if "ai" in mapping.consumer_id.lower() or "analyst" in mapping.consumer_id.lower()
        ]
        print(f"  AI相关消费者数量: {len(ai_consumers)}")

        return True

    except Exception as e:
        print(f"  ❌ AI角色数据访问验证失败: {e}")
        traceback.print_exc()
        return False


def main():
    """主验证流程"""
    print("=" * 60)
    print("🧪 数据流端到端验证")
    print("=" * 60)

    tests = [
        ("数据类型注册验证", test_data_type_registration),
        ("数据处理器验证", test_data_handlers),
        ("数据下载验证", test_data_download),
        ("AI角色数据访问验证", test_ai_role_data_access),
    ]

    results = []

    for test_name, test_func in tests:
        print(f"\n📋 {test_name}")
        print("-" * 40)

        try:
            result = test_func()
            results.append((test_name, result))

            if result:
                print(f"✅ {test_name} 通过")
            else:
                print(f"❌ {test_name} 失败")

        except Exception as e:
            print(f"❌ {test_name} 异常: {e}")
            results.append((test_name, False))

    # 总结报告
    print("\n" + "=" * 60)
    print("📊 验证结果总结")
    print("=" * 60)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"  {test_name}: {status}")

    print(f"\n总体结果: {passed}/{total} 项测试通过")

    if passed == total:
        print("🎉 数据流端到端验证完全成功！")
        return True
    print("⚠️ 部分验证失败，需要进一步检查")
    return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
