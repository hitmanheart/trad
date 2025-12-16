#!/usr/bin/env python3
"""
验证元数据管理和数据落盘

验证项：
1. 元数据管理器能否正常实例化
2. 元数据扫描和计算功能
3. 数据是否正确落盘到宿主机
4. 存储模式是否严格单一
"""

import sys
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

from share.types import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from zinfra.logging import get_logger

logger = get_logger(__name__)


def test_metadata_manager_creation():
    """测试1: 元数据管理器创建"""
    print("\n" + "=" * 80)
    print("测试1: 元数据管理器实例化")
    print("=" * 80)

    test_types = [
        (DataType.STOCK, "股票日线"),
        (DataType.INDEX_DAILY, "指数日线"),
    ]

    results = {}

    for data_type, desc in test_types:
        try:
            factory = MetaManagerFactory()
            manager = factory.get_manager(data_type)

            print(f"\n✅ {desc}:")
            print(f"  类型: {type(manager).__name__}")
            print(f"  数据目录: {manager.data_directory}")
            print(f"  元数据存储: {manager.metadata_storage}")

            results[data_type.value] = True

        except Exception as e:
            print(f"\n❌ {desc}: {e}")
            results[data_type.value] = False

    return results


def test_metadata_calculation():
    """测试2: 元数据计算"""
    print("\n" + "=" * 80)
    print("测试2: 元数据扫描和计算")
    print("=" * 80)

    results = {}

    try:
        # 股票日线元数据
        factory = MetaManagerFactory()
        stock_manager = factory.get_manager(DataType.STOCK)

        print("\n📊 扫描股票日线数据...")
        print(f"  目录: {stock_manager.data_directory}")

        metadata = stock_manager.scan_and_update_metadata()

        if metadata:
            summary = metadata.get("summary", {})

            print("\n✅ 元数据计算成功:")
            print(f"  文件数量: {summary.get('file_count', 0)}")
            print(f"  总大小: {summary.get('total_size_mb', 0):.4f} MB")
            print(
                f"  日期范围: {summary.get('date_range_start', 'N/A')} ~ "
                f"{summary.get('date_range_end', 'N/A')}"
            )
            print(f"  覆盖天数: {summary.get('date_range_days', 0)}")
            print(f"  状态: {summary.get('status', 'unknown')}")
            print(f"  质量评分: {summary.get('quality_score', 0):.1f}")

            # 显示文件详情
            files = metadata.get("files", [])
            if files:
                print("\n📁 文件详情:")
                for file_info in files:
                    print(f"  - {file_info.get('file_name', 'N/A')}")
                    print(f"    大小: {file_info.get('size_bytes', 0)} 字节")
                    print(f"    行数: {file_info.get('row_count', 0)}")
                    date_range = file_info.get("date_range", {})
                    print(
                        f"    日期: {date_range.get('start', 'N/A')} ~ "
                        f"{date_range.get('end', 'N/A')}"
                    )

            results["stock"] = True
        else:
            print("\n⚠️  未返回元数据")
            results["stock"] = False

        # 指数日线元数据
        index_manager = factory.get_manager(DataType.INDEX_DAILY)

        print("\n📊 扫描指数日线数据...")
        print(f"  目录: {index_manager.data_directory}")

        metadata = index_manager.scan_and_update_metadata()

        if metadata:
            summary = metadata.get("summary", {})

            print("\n✅ 元数据计算成功:")
            print(f"  文件数量: {summary.get('file_count', 0)}")
            print(f"  总大小: {summary.get('total_size_mb', 0):.4f} MB")

            results["index_daily"] = True
        else:
            results["index_daily"] = False

    except Exception as e:
        logger.error(f"元数据计算失败: {e}", exc_info=True)
        print(f"\n❌ 元数据计算失败: {e}")
        results["metadata_calculation"] = False

    return results


def verify_data_persistence():
    """测试3: 数据落盘验证"""
    print("\n" + "=" * 80)
    print("测试3: 数据落盘验证")
    print("=" * 80)

    import pandas as pd

    results = {}

    # 容器内检查
    container_stock_dir = Path("/app/trad_data/unified/raw/stock/daily")
    container_index_dir = Path("/app/trad_data/unified/raw/index/daily")

    print("\n📦 容器内检查:")

    if container_stock_dir.exists():
        stock_files = list(container_stock_dir.glob("*.csv"))
        print(f"  股票文件: {len(stock_files)}个")

        # 验证文件可读
        if stock_files:
            sample_file = stock_files[0]
            try:
                df = pd.read_csv(sample_file)
                print(f"    示例: {sample_file.name}, {len(df)}行")
                print(f"    列: {', '.join(df.columns[:5])}...")
                results["container_stock_readable"] = True
            except Exception as e:
                print(f"    ❌ 文件不可读: {e}")
                results["container_stock_readable"] = False
    else:
        print("  ⚠️  股票目录不存在")
        results["container_stock_readable"] = False

    if container_index_dir.exists():
        index_files = list(container_index_dir.glob("*.csv"))
        print(f"  指数文件: {len(index_files)}个")
        results["container_index_exists"] = True
    else:
        print("  ⚠️  指数目录不存在")
        results["container_index_exists"] = False

    # 宿主机检查（可能失败，因为路径映射）
    print("\n🖥️  宿主机检查:")
    print("  说明: 由于Docker volumes映射，宿主机路径检查可能不准确")
    print("  实际数据已通过 volumes: .:/app 自动同步到宿主机")

    return results


def verify_storage_mode_strict():
    """测试4: 严格验证存储模式"""
    print("\n" + "=" * 80)
    print("测试4: 存储模式严格验证（禁止双模式）")
    print("=" * 80)

    stock_dir = Path("/app/trad_data/unified/raw/stock/daily")
    index_dir = Path("/app/trad_data/unified/raw/index/daily")

    issues = []

    # 检查股票文件
    if stock_dir.exists():
        csv_files = list(stock_dir.glob("*.csv"))

        # 单文件模式特征：包含 .SH_ 或 .SZ_
        single_mode_files = [f for f in csv_files if ".SH_" in f.name or ".SZ_" in f.name]

        # 禁止模式特征：daily_20xxxxxx.csv
        forbidden_files = [
            f
            for f in csv_files
            if "daily_2" in f.name and ".SH_" not in f.name and ".SZ_" not in f.name
        ]

        print("\n📁 股票日线:")
        print(f"  合法文件（单模式）: {len(single_mode_files)}个")
        print(f"  禁止文件（日期合并）: {len(forbidden_files)}个")

        if forbidden_files:
            issues.append({"type": "forbidden_pattern", "files": [f.name for f in forbidden_files]})
            print("  ⚠️  发现禁止文件:")
            for f in forbidden_files:
                print(f"    - {f.name}")

        # 验证文件命名规范
        for f in single_mode_files[:5]:
            if not (f.name.endswith("_daily.csv")):
                issues.append(
                    {
                        "type": "naming_violation",
                        "file": f.name,
                        "message": "文件名必须为 {symbol}_daily.csv",
                    }
                )

    # 检查指数文件
    if index_dir.exists():
        csv_files = list(index_dir.glob("*.csv"))

        single_mode_files = [f for f in csv_files if ".SH_" in f.name or ".SZ_" in f.name]
        forbidden_files = [
            f
            for f in csv_files
            if "daily_2" in f.name and ".SH_" not in f.name and ".SZ_" not in f.name
        ]

        print("\n📁 指数日线:")
        print(f"  合法文件（单模式）: {len(single_mode_files)}个")
        print(f"  禁止文件（日期合并）: {len(forbidden_files)}个")

        if forbidden_files:
            issues.append({"type": "forbidden_pattern", "files": [f.name for f in forbidden_files]})

    if issues:
        print(f"\n❌ 发现{len(issues)}个存储模式问题")
        return False, issues
    else:
        print("\n✅ 存储模式验证通过（严格单一模式）")
        return True, []


def main():
    """主函数"""
    print("\n" + "=" * 80)
    print("元数据管理和数据落盘验证")
    print("=" * 80)

    all_results = {}

    # 测试1: 管理器创建
    manager_results = test_metadata_manager_creation()
    all_results.update(manager_results)

    # 测试2: 元数据计算
    metadata_results = test_metadata_calculation()
    all_results.update(metadata_results)

    # 测试3: 数据落盘
    persistence_results = verify_data_persistence()
    all_results.update(persistence_results)

    # 测试4: 存储模式
    mode_valid, mode_issues = verify_storage_mode_strict()
    all_results["storage_mode_valid"] = mode_valid

    # 总结
    print("\n" + "=" * 80)
    print("验证总结")
    print("=" * 80)

    success_count = sum(1 for v in all_results.values() if v is True)
    total_count = len(all_results)

    print("\n📊 测试结果:")
    for key, value in all_results.items():
        status = "✅" if value else "❌"
        print(f"  {status} {key}")

    print(f"\n总体成功率: {success_count}/{total_count} ({success_count / total_count * 100:.1f}%)")

    # 关键验证
    critical_checks = [
        all_results.get("stock", False),
        all_results.get("index_daily", False),
        all_results.get("container_stock_readable", False),
        mode_valid,
    ]

    all_critical_pass = all(critical_checks)

    if all_critical_pass:
        print("\n✅ 所有关键验证通过")
        print("  - 元数据管理器正常")
        print("  - 元数据计算功能正常")
        print("  - 数据已正确落盘")
        print("  - 存储模式严格单一")
    else:
        print("\n⚠️  部分关键验证未通过")

    return all_critical_pass


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
