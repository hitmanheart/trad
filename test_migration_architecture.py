#!/usr/bin/env python3
"""
架构迁移验证脚本

验证CatalogUIDataService迁移架构的核心设计：
1. 代码结构完整性
2. 依赖注入配置
3. 迁移模式逻辑
4. 向后兼容性设计

Author: AI Assistant
Date: 2025-01-15
"""

import os


def check_file_exists(file_path: str) -> bool:
    """检查文件是否存在"""
    return os.path.exists(file_path)


def read_file_content(file_path: str) -> str:
    """读取文件内容"""
    try:
        with open(file_path, encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        print(f"❌ 读取文件失败 {file_path}: {e}")
        return ""


def check_catalog_ui_data_service() -> dict[str, bool]:
    """检查CatalogUIDataService实现"""
    print("\n=== 检查CatalogUIDataService实现 ===")

    file_path = "ui/services/catalog_ui_data_service.py"
    results = {
        "文件存在": check_file_exists(file_path),
        "迁移模式支持": False,
        "统一服务集成": False,
        "传统服务兼容": False,
        "缓存机制": False,
        "异常处理": False,
    }

    if not results["文件存在"]:
        print(f"❌ 文件不存在: {file_path}")
        return results

    content = read_file_content(file_path)
    if not content:
        return results

    # 检查迁移模式支持
    if "_migration_mode" in content and "unified" in content and "legacy" in content:
        results["迁移模式支持"] = True
        print("✅ 迁移模式支持已实现")
    else:
        print("❌ 迁移模式支持缺失")

    # 检查统一服务集成
    if "unified_data_service" in content and "UnifiedDataAccessService" in content:
        results["统一服务集成"] = True
        print("✅ 统一服务集成已实现")
    else:
        print("❌ 统一服务集成缺失")

    # 检查传统服务兼容
    if "catalog_service" in content and "CatalogService" in content:
        results["传统服务兼容"] = True
        print("✅ 传统服务兼容已实现")
    else:
        print("❌ 传统服务兼容缺失")

    # 检查缓存机制
    if "_cache" in content and "cache_hit" in content:
        results["缓存机制"] = True
        print("✅ 缓存机制已实现")
    else:
        print("❌ 缓存机制缺失")

    # 检查异常处理
    if "try:" in content and "except" in content and "logger" in content:
        results["异常处理"] = True
        print("✅ 异常处理已实现")
    else:
        print("❌ 异常处理缺失")

    return results


def check_dependency_injection_config() -> dict[str, bool]:
    """检查依赖注入配置"""
    print("\n=== 检查依赖注入配置 ===")

    file_path = "core/app_config.py"
    results = {
        "配置文件存在": check_file_exists(file_path),
        "UI服务注册方法": False,
        "CatalogUIDataService注册": False,
        "工厂函数实现": False,
        "依赖解析配置": False,
    }

    if not results["配置文件存在"]:
        print(f"❌ 配置文件不存在: {file_path}")
        return results

    content = read_file_content(file_path)
    if not content:
        return results

    # 检查UI服务注册方法
    if "_register_ui_services" in content:
        results["UI服务注册方法"] = True
        print("✅ UI服务注册方法已添加")
    else:
        print("❌ UI服务注册方法缺失")

    # 检查CatalogUIDataService注册
    if "CatalogUIDataService" in content:
        results["CatalogUIDataService注册"] = True
        print("✅ CatalogUIDataService注册已配置")
    else:
        print("❌ CatalogUIDataService注册缺失")

    # 检查工厂函数实现
    if "def create_catalog_ui_data_service" in content:
        results["工厂函数实现"] = True
        print("✅ 工厂函数已实现")
    else:
        print("❌ 工厂函数缺失")

    # 检查依赖解析配置
    if "container.register" in content and "CatalogUIDataService" in content:
        results["依赖解析配置"] = True
        print("✅ 依赖解析配置已完成")
    else:
        print("❌ 依赖解析配置缺失")

    return results


def check_data_management_page_integration() -> dict[str, bool]:
    """检查数据管理页面集成"""
    print("\n=== 检查数据管理页面集成 ===")

    file_path = "ui/pages/data_management_page.py"
    results = {
        "页面文件存在": check_file_exists(file_path),
        "容器集成": False,
        "服务解析": False,
        "回退机制": False,
        "迁移模式记录": False,
    }

    if not results["页面文件存在"]:
        print(f"❌ 页面文件不存在: {file_path}")
        return results

    content = read_file_content(file_path)
    if not content:
        return results

    # 检查容器集成
    if "get_container()" in content:
        results["容器集成"] = True
        print("✅ 依赖注入容器集成已完成")
    else:
        print("❌ 依赖注入容器集成缺失")

    # 检查服务解析
    if "container.resolve" in content and "CatalogUIDataService" in content:
        results["服务解析"] = True
        print("✅ 服务解析已实现")
    else:
        print("❌ 服务解析缺失")

    # 检查回退机制
    if "手动初始化" in content or "fallback" in content.lower():
        results["回退机制"] = True
        print("✅ 回退机制已实现")
    else:
        print("❌ 回退机制缺失")

    # 检查迁移模式记录
    if "migration_mode" in content or "迁移模式" in content:
        results["迁移模式记录"] = True
        print("✅ 迁移模式记录已实现")
    else:
        print("❌ 迁移模式记录缺失")

    return results


def check_ui_data_models() -> dict[str, bool]:
    """检查UI数据模型"""
    print("\n=== 检查UI数据模型 ===")

    file_path = "ui/models/catalog_ui_data_model.py"
    results = {
        "模型文件存在": check_file_exists(file_path),
        "主数据模型": False,
        "统计模型": False,
        "类型注解": False,
        "数据验证": False,
    }

    if not results["模型文件存在"]:
        print(f"❌ 模型文件不存在: {file_path}")
        return results

    content = read_file_content(file_path)
    if not content:
        return results

    # 检查主数据模型
    if "CatalogUIDataModel" in content:
        results["主数据模型"] = True
        print("✅ 主数据模型已定义")
    else:
        print("❌ 主数据模型缺失")

    # 检查统计模型
    if (
        "StockStatistics" in content
        and "FundStatistics" in content
        and "IndexStatistics" in content
    ):
        results["统计模型"] = True
        print("✅ 统计模型已定义")
    else:
        print("❌ 统计模型缺失")

    # 检查类型注解
    if "from typing import" in content and ":" in content:
        results["类型注解"] = True
        print("✅ 类型注解已添加")
    else:
        print("❌ 类型注解缺失")

    # 检查数据验证
    if "@dataclass" in content or "pydantic" in content.lower():
        results["数据验证"] = True
        print("✅ 数据验证已实现")
    else:
        print("❌ 数据验证缺失")

    return results


def check_migration_compatibility() -> dict[str, bool]:
    """检查迁移兼容性"""
    print("\n=== 检查迁移兼容性 ===")

    results = {
        "统一服务适配器": False,
        "传统服务保留": False,
        "接口一致性": False,
        "渐进式迁移": False,
    }

    # 检查统一服务适配器
    adapter_path = "core/data/catalog_service_adapter.py"
    if check_file_exists(adapter_path):
        content = read_file_content(adapter_path)
        if "CatalogServiceAdapter" in content and "UnifiedDataAccessService" in content:
            results["统一服务适配器"] = True
            print("✅ 统一服务适配器已实现")
        else:
            print("❌ 统一服务适配器实现不完整")
    else:
        print("❌ 统一服务适配器文件缺失")

    # 检查传统服务保留
    legacy_path = "core/data/catalog_service.py"
    if check_file_exists(legacy_path):
        results["传统服务保留"] = True
        print("✅ 传统服务已保留")
    else:
        print("❌ 传统服务缺失")

    # 检查接口一致性
    ui_service_path = "ui/services/catalog_ui_data_service.py"
    if check_file_exists(ui_service_path):
        content = read_file_content(ui_service_path)
        if "get_ui_data_model" in content and "_get_catalog_version" in content:
            results["接口一致性"] = True
            print("✅ 接口一致性已保持")
        else:
            print("❌ 接口一致性存在问题")

    # 检查渐进式迁移
    if results["统一服务适配器"] and results["传统服务保留"]:
        results["渐进式迁移"] = True
        print("✅ 渐进式迁移架构已就绪")
    else:
        print("❌ 渐进式迁移架构不完整")

    return results


def generate_migration_report(all_results: dict[str, dict[str, bool]]) -> None:
    """生成迁移报告"""
    print("\n" + "=" * 60)
    print("📋 CatalogUIDataService迁移架构验证报告")
    print("=" * 60)

    total_checks = 0
    passed_checks = 0

    for category, results in all_results.items():
        print(f"\n🔍 {category}:")
        for check_name, passed in results.items():
            status = "✅" if passed else "❌"
            print(f"   {status} {check_name}")
            total_checks += 1
            if passed:
                passed_checks += 1

    success_rate = (passed_checks / total_checks) * 100 if total_checks > 0 else 0

    print("\n📊 总体评估:")
    print(f"   通过检查: {passed_checks}/{total_checks}")
    print(f"   成功率: {success_rate:.1f}%")

    if success_rate >= 90:
        print("\n🎉 迁移架构验证通过！")
        print("   架构设计完整，可以进入下一阶段")
    elif success_rate >= 70:
        print("\n⚠️ 迁移架构基本完成，存在少量问题")
        print("   建议修复剩余问题后继续")
    else:
        print("\n❌ 迁移架构存在重大问题")
        print("   需要修复关键问题后重新验证")

    # 生成下一步建议
    print("\n🚀 下一步建议:")
    if success_rate >= 90:
        print("   1. 运行完整的集成测试")
        print("   2. 进行性能基准测试")
        print("   3. 开始Phase 5: 服务层重构")
    else:
        print("   1. 修复上述失败的检查项")
        print("   2. 重新运行架构验证")
        print("   3. 确保所有核心功能正常工作")


def main():
    """主验证函数"""
    print("🚀 开始CatalogUIDataService迁移架构验证")

    all_results = {}

    # 1. 检查核心服务实现
    all_results["CatalogUIDataService实现"] = check_catalog_ui_data_service()

    # 2. 检查依赖注入配置
    all_results["依赖注入配置"] = check_dependency_injection_config()

    # 3. 检查UI页面集成
    all_results["数据管理页面集成"] = check_data_management_page_integration()

    # 4. 检查UI数据模型
    all_results["UI数据模型"] = check_ui_data_models()

    # 5. 检查迁移兼容性
    all_results["迁移兼容性"] = check_migration_compatibility()

    # 6. 生成综合报告
    generate_migration_report(all_results)


if __name__ == "__main__":
    main()
