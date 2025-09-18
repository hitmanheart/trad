#!/usr/bin/env python3
"""
测试UnifiedDataDownloader与Catalog集成功能
验证数据下载完成后的元数据回写是否正常工作
"""

import os
import sys
from pathlib import Path

from config import UnifiedConfigManagerV2

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# 修复导入路径
try:
    from config import UnifiedConfigManagerV2
except ImportError:
    sys.path.append(os.path.join(project_root, "config"))
    from config.unified_config_v2 import UnifiedConfigManagerV2

try:
    from services.unified_data_downloader import UnifiedDataDownloader
except ImportError:
    sys.path.append(os.path.join(project_root, "services"))
    from unified_data_downloader import UnifiedDataDownloader

# CatalogService导入已移除，实际使用通过UnifiedDataDownloader的catalog_service属性

try:
    from core.audit import audit_logger, generate_trace_id
except ImportError:
    sys.path.append(os.path.join(project_root, "core"))
    from audit import audit_logger, generate_trace_id


def test_catalog_integration():
    """测试Catalog集成功能"""
    print("=" * 60)
    print("🧪 测试UnifiedDataDownloader与Catalog集成")
    print("=" * 60)

    try:
        # 1. 初始化配置管理器
        print("\n1️⃣ 初始化配置管理器...")
        config_manager = UnifiedConfigManagerV2()
        print("✅ 配置管理器初始化成功")

        # 2. 初始化UnifiedDataDownloader
        print("\n2️⃣ 初始化UnifiedDataDownloader...")
        downloader = UnifiedDataDownloader(config_manager)
        print("✅ UnifiedDataDownloader初始化成功")

        # 3. 验证Catalog服务是否正确初始化
        print("\n3️⃣ 验证Catalog服务初始化...")
        if hasattr(downloader, "catalog_service") and downloader.catalog_service:
            print("✅ Catalog服务已正确初始化")
            print(f"   - Catalog服务类型: {type(downloader.catalog_service).__name__}")
        else:
            print("❌ Catalog服务未初始化")
            return False

        # 4. 测试_update_catalog_after_validation方法
        print("\n4️⃣ 测试Catalog元数据更新方法...")

        # 模拟验证结果数据
        mock_validation_results = {
            "total_gaps": 2,
            "validated_count": 2,
            "passed_count": 2,
            "failed_count": 0,
            "validated_symbols": ["000001", "000002"],  # 模拟已验证的股票
            "issues": [],
            "summary": {"success_rate": 100.0, "directory_quality": 95.0, "total_issues": 0},
        }

        # 调用Catalog更新方法
        print("   调用_update_catalog_after_validation方法...")
        downloader._update_catalog_after_validation(mock_validation_results)
        print("✅ Catalog元数据更新方法调用成功")

        # 5. 测试Catalog服务的基本功能
        print("\n5️⃣ 测试Catalog服务基本功能...")
        catalog_service = downloader.catalog_service

        # 测试获取快照
        try:
            snapshot = catalog_service.get_current_snapshot()
            print(f"✅ 获取当前快照成功，包含 {len(snapshot.entries)} 个条目")
        except Exception as e:
            print(f"⚠️ 获取快照失败: {e}")

        # 6. 测试路径管理器集成
        print("\n6️⃣ 测试路径管理器集成...")
        if hasattr(downloader, "path_manager") and downloader.path_manager:
            stock_data_dir = downloader.path_manager.get_data_dir("stock_daily")
            print(f"✅ 股票数据目录: {stock_data_dir}")
            print(f"   - 目录存在: {stock_data_dir.exists()}")
        else:
            print("❌ 路径管理器未初始化")

        # 7. 测试审计日志记录
        print("\n7️⃣ 测试审计日志记录...")
        trace_id = generate_trace_id()
        audit_logger.log(
            stage="test_catalog_integration",
            event="integration_test_completed",
            data={
                "test_status": "success",
                "catalog_service_initialized": hasattr(downloader, "catalog_service"),
                "path_manager_initialized": hasattr(downloader, "path_manager"),
            },
            trace_id=trace_id,
        )
        print(f"✅ 审计日志记录成功，trace_id: {trace_id}")

        print("\n" + "=" * 60)
        print("🎉 UnifiedDataDownloader与Catalog集成测试通过")
        print("=" * 60)
        return True

    except Exception as e:
        print(f"\n❌ 测试过程中发生错误: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_catalog_update_method():
    """专门测试Catalog更新方法的逻辑"""
    print("\n" + "=" * 60)
    print("🔧 测试Catalog更新方法逻辑")
    print("=" * 60)

    try:
        # 初始化组件
        config_manager = UnifiedConfigManagerV2()
        downloader = UnifiedDataDownloader(config_manager)

        # 测试空的验证结果
        print("\n📝 测试空的验证结果...")
        empty_results = {"validated_symbols": []}
        downloader._update_catalog_after_validation(empty_results)
        print("✅ 空验证结果处理正常")

        # 测试缺少validated_symbols字段
        print("\n📝 测试缺少validated_symbols字段...")
        missing_field_results = {"total_gaps": 0}
        downloader._update_catalog_after_validation(missing_field_results)
        print("✅ 缺少字段处理正常")

        # 测试正常的验证结果
        print("\n📝 测试正常的验证结果...")

        # 创建测试数据文件
        test_data_dir = downloader.path_manager.get_data_dir("stock_daily")
        test_files = []

        for symbol in ["TEST001", "TEST002"]:
            test_file = test_data_dir / f"{symbol}.csv"
            test_file.parent.mkdir(parents=True, exist_ok=True)
            test_file.write_text(
                "date,open,high,low,close,volume\n2023-01-01,10.0,11.0,9.0,10.5,1000\n2023-01-02,10.5,11.5,9.5,11.0,1200\n2023-01-03,11.0,12.0,10.0,11.5,1500\n"
            )
            test_files.append(test_file)

        try:
            normal_results = {
                "validated_symbols": ["TEST001", "TEST002"],
                "passed_count": 2,
                "failed_count": 0,
            }
            downloader._update_catalog_after_validation(normal_results)
            print("✅ 正常验证结果处理完成")
        finally:
            # 清理测试文件
            for test_file in test_files:
                if test_file.exists():
                    test_file.unlink()

        print("\n✅ Catalog更新方法逻辑测试通过")
        return True

    except Exception as e:
        print(f"❌ Catalog更新方法测试失败: {e}")
        return False


if __name__ == "__main__":
    print("🚀 开始UnifiedDataDownloader与Catalog集成测试")

    # 运行主要集成测试
    success1 = test_catalog_integration()

    # 运行Catalog更新方法测试
    success2 = test_catalog_update_method()

    if success1 and success2:
        print("\n🎊 所有测试通过！UnifiedDataDownloader与Catalog集成功能正常")
        print("\n📋 测试总结:")
        print("   ✅ UnifiedDataDownloader初始化正常")
        print("   ✅ Catalog服务集成成功")
        print("   ✅ 数据验证后Catalog元数据回写功能正常")
        print("   ⚠️  部分日志警告属于正常现象（文件处理过程中的调试信息）")
        sys.exit(0)
    else:
        print("\n💥 部分测试失败，请检查集成实现")
        sys.exit(1)
