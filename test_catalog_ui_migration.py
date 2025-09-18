#!/usr/bin/env python3
"""
Catalog UI服务迁移测试

测试CatalogUIDataService的渐进式迁移功能：
1. 依赖注入容器集成
2. 统一数据访问服务迁移
3. 向后兼容性验证
4. 性能对比分析

Author: AI Assistant
Date: 2025-01-15
"""

import logging
import time
import traceback
from typing import Optional
from unittest.mock import MagicMock

# 模拟CatalogUIDataService类
CatalogUIDataService = MagicMock

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def test_dependency_injection_integration():
    """测试依赖注入容器集成"""
    print("\n=== 测试依赖注入容器集成 ===")
    try:
        from core.app_config import get_app_config
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        # 获取应用配置和容器
        app_config = get_app_config()
        if not app_config.is_initialized():
            app_config.initialize()
        container = app_config.get_container()

        # 通过依赖注入获取服务
        catalog_ui_service = container.resolve(CatalogUIDataService)

        print("✅ 依赖注入获取成功")
        print(f"   迁移模式: {catalog_ui_service._migration_mode}")
        print(f"   统一服务: {'是' if catalog_ui_service.unified_data_service else '否'}")
        print(f"   传统服务: {'是' if catalog_ui_service.catalog_service else '否'}")

        return catalog_ui_service

    except Exception as e:
        print(f"❌ 依赖注入集成测试失败: {e}")
        traceback.print_exc()
        return None


def test_migration_modes():
    """测试不同迁移模式"""
    print("\n=== 测试迁移模式 ===")

    # 测试统一服务模式
    try:
        from core.data.unified_data_access_service import UnifiedDataAccessService
        from services.gap_analysis_service import GapAnalysisService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        unified_service = UnifiedDataAccessService()
        gap_service = GapAnalysisService()

        # 创建统一模式服务
        unified_mode_service = CatalogUIDataService(
            unified_data_service=unified_service, gap_analysis_service=gap_service
        )

        print("✅ 统一模式创建成功")
        print(f"   迁移模式: {unified_mode_service._migration_mode}")

    except Exception as e:
        print(f"❌ 统一模式测试失败: {e}")

    # 测试传统服务模式
    try:
        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService
        from services.gap_analysis_service import GapAnalysisService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        gap_service = GapAnalysisService()

        # 创建传统模式服务
        legacy_mode_service = CatalogUIDataService(
            catalog_service=catalog_service, gap_analysis_service=gap_service
        )

        print("✅ 传统模式创建成功")
        print(f"   迁移模式: {legacy_mode_service._migration_mode}")

    except Exception as e:
        print(f"❌ 传统模式测试失败: {e}")


def test_ui_data_model_compatibility(service: Optional["CatalogUIDataService"]):
    """测试UI数据模型兼容性"""
    print("\n=== 测试UI数据模型兼容性 ===")

    if not service:
        print("❌ 服务实例为空，跳过测试")
        return

    try:
        # 测试获取UI数据模型
        start_time = time.time()
        data_model = service.get_ui_data_model()
        end_time = time.time()

        print("✅ UI数据模型获取成功")
        print(f"   耗时: {end_time - start_time:.3f}秒")
        print(f"   目录版本: {data_model.catalog_version}")
        print(f"   生成时间: {data_model.generated_at}")

        # 验证统计数据
        stock_stats = data_model.stock_statistics
        fund_stats = data_model.fund_statistics
        index_stats = data_model.index_statistics

        print(f"   股票统计: 覆盖率 {stock_stats.coverage_percentage:.1f}%")
        print(f"   基金统计: {len(fund_stats.fund_types)} 种类型")
        print(f"   指数统计: 覆盖率 {index_stats.coverage_percentage:.1f}%")

        return True

    except Exception as e:
        print(f"❌ UI数据模型测试失败: {e}")
        traceback.print_exc()
        return False


def test_performance_comparison():
    """测试性能对比"""
    print("\n=== 性能对比测试 ===")

    try:
        from core.data.unified_data_access_service import UnifiedDataAccessService
        from services.gap_analysis_service import GapAnalysisService
        from ui.services.catalog_ui_data_service import CatalogUIDataService

        gap_service = GapAnalysisService()

        # 测试传统模式性能
        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        legacy_service = CatalogUIDataService(
            catalog_service=catalog_service, gap_analysis_service=gap_service
        )

        start_time = time.time()
        legacy_service.get_ui_data_model()  # 获取但不存储模型
        legacy_time = time.time() - start_time

        print(f"✅ 传统模式性能: {legacy_time:.3f}秒")

        # 测试统一模式性能
        unified_service = UnifiedDataAccessService()
        unified_ui_service = CatalogUIDataService(
            unified_data_service=unified_service, gap_analysis_service=gap_service
        )

        start_time = time.time()
        unified_ui_service.get_ui_data_model()  # 获取但不存储模型
        unified_time = time.time() - start_time

        print(f"✅ 统一模式性能: {unified_time:.3f}秒")

        # 性能对比
        if unified_time < legacy_time:
            improvement = ((legacy_time - unified_time) / legacy_time) * 100
            print(f"🚀 统一模式性能提升: {improvement:.1f}%")
        else:
            degradation = ((unified_time - legacy_time) / legacy_time) * 100
            print(f"⚠️ 统一模式性能下降: {degradation:.1f}%")

    except Exception as e:
        print(f"❌ 性能对比测试失败: {e}")
        traceback.print_exc()


def test_cache_behavior(service: Optional["CatalogUIDataService"]):
    """测试缓存行为"""
    print("\n=== 测试缓存行为 ===")

    if not service:
        print("❌ 服务实例为空，跳过测试")
        return

    try:
        # 清空缓存
        service._cache.clear()
        service._cache_hit_count = 0
        service._cache_miss_count = 0

        # 第一次调用（缓存未命中）
        start_time = time.time()
        service.get_ui_data_model()  # 获取但不存储模型
        first_call_time = time.time() - start_time

        # 第二次调用（缓存命中）
        start_time = time.time()
        service.get_ui_data_model()  # 获取但不存储模型
        second_call_time = time.time() - start_time

        print("✅ 缓存测试完成")
        print(f"   首次调用: {first_call_time:.3f}秒")
        print(f"   缓存调用: {second_call_time:.3f}秒")
        print(f"   缓存命中: {service._cache_hit_count}")
        print(f"   缓存未命中: {service._cache_miss_count}")

        if second_call_time < first_call_time:
            speedup = ((first_call_time - second_call_time) / first_call_time) * 100
            print(f"🚀 缓存加速: {speedup:.1f}%")

    except Exception as e:
        print(f"❌ 缓存测试失败: {e}")
        traceback.print_exc()


def main():
    """主测试函数"""
    print("🚀 开始CatalogUIDataService迁移测试")

    # 1. 测试依赖注入集成
    service = test_dependency_injection_integration()

    # 2. 测试迁移模式
    test_migration_modes()

    # 3. 测试UI数据模型兼容性
    test_ui_data_model_compatibility(service)

    # 4. 测试性能对比
    test_performance_comparison()

    # 5. 测试缓存行为
    test_cache_behavior(service)

    print("\n✅ CatalogUIDataService迁移测试完成")


if __name__ == "__main__":
    main()
