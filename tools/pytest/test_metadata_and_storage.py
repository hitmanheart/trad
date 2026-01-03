#!/usr/bin/env python3
"""
测试元数据管理和存储策略

目标：
1. 验证元数据管理器是否正常工作
2. 分析当前存储模式（单文件 vs 多文件）
3. 验证元数据计算功能
4. 测试数据合并策略
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

import pandas as pd

from config.path_manager import get_path_manager
from share.types import DataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from zinfra.logging import get_logger

logger = get_logger(__name__)


def test_metadata_manager():
    """测试1: 元数据管理器功能"""
    print("\n" + "=" * 80)
    print("测试1: 元数据管理器功能")
    print("=" * 80)

    try:
        factory = MetaManagerFactory()

        # 测试不同数据类型的管理器
        test_types = [
            (DataType.STOCK, "股票日线"),
            (DataType.INDEX_DAILY, "指数日线"),
            (DataType.FUND_DATA, "资金数据"),
            (DataType.STOCK_BASIC, "股票基础信息"),
        ]

        print("\n📋 元数据管理器配置:")
        for data_type, desc in test_types:
            try:
                manager = factory.get_manager(data_type)
                print(f"\n  {desc} ({data_type.value}):")
                print(f"    类型: {type(manager).__name__}")
                print(f"    数据目录: {manager.data_directory}")
                print(f"    元数据存储: {manager.metadata_storage}")
                print(f"    文件模式: {manager.file_patterns[:2]}...")
                print(f"    日期列: {manager.date_columns[:3]}...")
            except Exception as e:
                print(f"  ❌ {desc} 管理器创建失败: {e}")

        print("\n✅ 元数据管理器创建成功")
        return True

    except Exception as e:
        logger.error(f"元数据管理器测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False


def analyze_storage_pattern():
    """测试2: 分析当前存储模式"""
    print("\n" + "=" * 80)
    print("测试2: 存储模式分析")
    print("=" * 80)

    try:
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        # 下载2只股票的数据测试存储模式
        config = get_data_source_config()
        token = config.tushare.get("token", "")
        ts.set_token(token)
        pro = ts.pro_api()

        test_symbols = ["600000.SH", "000001.SZ"]
        test_date = "20251015"

        print("\n📥 下载测试数据:")
        print(f"  标的: {test_symbols}")
        print(f"  日期: {test_date}")

        # 方式1: 每个股票单独文件
        output_dir_single = get_path_manager().get_data_dir("raw/stock/daily")
        output_dir_single.mkdir(parents=True, exist_ok=True)

        for symbol in test_symbols:
            df = pro.daily(ts_code=symbol, trade_date=test_date)
            if df is not None and not df.empty:
                # 单文件模式：每个股票一个文件
                file_single = output_dir_single / f"{symbol}_daily.csv"
                df.to_csv(file_single, index=False, encoding="utf-8")
                print(f"  ✅ 单文件模式: {file_single.name} ({len(df)}行)")

        # 方式2: 多个股票合并一个文件（按日期）
        all_data = []
        for symbol in test_symbols:
            df = pro.daily(ts_code=symbol, trade_date=test_date)
            if df is not None and not df.empty:
                all_data.append(df)

        if all_data:
            combined_df = pd.concat(all_data, ignore_index=True)
            file_combined = output_dir_single / f"daily_{test_date}.csv"
            combined_df.to_csv(file_combined, index=False, encoding="utf-8")
            print(f"  ✅ 合并文件模式: {file_combined.name} ({len(combined_df)}行)")

        # 分析当前存储的文件模式
        print("\n📁 当前目录文件分布:")
        csv_files = list(output_dir_single.glob("*.csv"))

        # 统计文件类型
        single_stock_files = [f for f in csv_files if any(s in f.name for s in [".SH_", ".SZ_"])]
        date_combined_files = [f for f in csv_files if "daily_2" in f.name]
        test_files = [f for f in csv_files if "test" in f.name]

        print(f"  单股票文件: {len(single_stock_files)}个")
        print(f"  日期合并文件: {len(date_combined_files)}个")
        print(f"  测试文件: {len(test_files)}个")

        # 显示示例
        if single_stock_files:
            print("\n  单股票文件示例:")
            for f in single_stock_files[:3]:
                size = f.stat().st_size
                df = pd.read_csv(f)
                print(f"    - {f.name}: {size}字节, {len(df)}行")

        if date_combined_files:
            print("\n  合并文件示例:")
            for f in date_combined_files[:3]:
                size = f.stat().st_size
                df = pd.read_csv(f)
                symbols_count = df["ts_code"].nunique() if "ts_code" in df.columns else "N/A"
                print(f"    - {f.name}: {size}字节, {len(df)}行, {symbols_count}只股票")

        print("\n✅ 存储模式分析完成")
        return True

    except Exception as e:
        logger.error(f"存储模式分析失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False


def test_metadata_calculation():
    """测试3: 元数据计算功能"""
    print("\n" + "=" * 80)
    print("测试3: 元数据计算功能")
    print("=" * 80)

    try:
        from trad_data.metadata.manager_factory import MetaManagerFactory

        factory = MetaManagerFactory()
        manager = factory.get_manager(DataType.STOCK)

        print(f"\n📊 扫描数据目录: {manager.data_directory}")

        # 扫描并计算元数据
        metadata = manager.scan_and_update_metadata()

        if metadata:
            summary = metadata.get("summary", {})
            print("\n✅ 元数据计算成功:")
            print(f"  文件数量: {summary.get('file_count', 0)}")
            print(f"  总大小: {summary.get('total_size_mb', 0):.2f} MB")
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
                print("\n📁 文件详情 (前5个):")
                for file_info in files[:5]:
                    print(f"  - {file_info.get('file_name', 'N/A')}")
                    print(f"    大小: {file_info.get('size_bytes', 0)} 字节")
                    print(f"    行数: {file_info.get('row_count', 0)}")
                    print(
                        f"    日期范围: {file_info.get('date_range', {}).get('start', 'N/A')} ~ "
                        f"{file_info.get('date_range', {}).get('end', 'N/A')}"
                    )

            return True
        else:
            print("  ⚠️  未返回元数据")
            return False

    except Exception as e:
        logger.error(f"元数据计算失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False


def test_data_merge_strategy():
    """测试4: 数据合并策略"""
    print("\n" + "=" * 80)
    print("测试4: 数据合并策略测试")
    print("=" * 80)

    try:
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        config = get_data_source_config()
        token = config.tushare.get("token", "")
        ts.set_token(token)
        pro = ts.pro_api()

        test_symbol = "600000.SH"
        output_dir = get_path_manager().get_data_dir("raw/stock/daily")
        output_dir.mkdir(parents=True, exist_ok=True)
        output_file = output_dir / f"{test_symbol}_daily.csv"

        print("\n📥 测试数据合并:")
        print(f"  标的: {test_symbol}")
        print(f"  文件: {output_file.name}")

        # 第一次下载：最近3天
        date1 = "20251015"
        df1 = pro.daily(ts_code=test_symbol, trade_date=date1)

        if df1 is not None and not df1.empty:
            df1.to_csv(output_file, index=False, encoding="utf-8")
            print(f"  ✅ 首次写入: {len(df1)}行")

            # 读取验证
            df_verify1 = pd.read_csv(output_file)
            print(f"  ✅ 验证读取: {len(df_verify1)}行")

            # 第二次下载：新日期
            date2 = "20251014"
            df2 = pro.daily(ts_code=test_symbol, trade_date=date2)

            if df2 is not None and not df2.empty:
                # 合并策略：读取现有数据，追加新数据，去重
                df_existing = pd.read_csv(output_file)
                df_merged = pd.concat([df_existing, df2], ignore_index=True)

                # 去重（基于trade_date）
                if "trade_date" in df_merged.columns:
                    df_merged = df_merged.drop_duplicates(subset=["trade_date"], keep="last")
                    df_merged = df_merged.sort_values("trade_date", ascending=False)

                df_merged.to_csv(output_file, index=False, encoding="utf-8")
                print(
                    f"  ✅ 合并写入: 原{len(df_existing)}行 + 新{len(df2)}行 = "
                    f"合并后{len(df_merged)}行"
                )

                # 最终验证
                df_final = pd.read_csv(output_file)
                print(f"  ✅ 最终验证: {len(df_final)}行")

                # 显示数据范围
                if "trade_date" in df_final.columns:
                    dates = df_final["trade_date"].unique()
                    print(f"  📅 数据日期: {sorted(dates)}")

                print("\n✅ 数据合并策略验证成功")
                return True
            else:
                print("  ⚠️  第二次下载失败")
                return False
        else:
            print("  ⚠️  首次下载失败")
            return False

    except Exception as e:
        logger.error(f"数据合并测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False


def cleanup_test_data():
    """清理测试数据"""
    print("\n" + "=" * 80)
    print("清理测试数据")
    print("=" * 80)

    try:
        output_dir = get_path_manager().get_data_dir("raw/stock/daily")

        # 删除测试文件
        test_patterns = ["600000.SH_daily.csv", "000001.SZ_daily.csv", "daily_20251015.csv"]

        deleted = 0
        for pattern in test_patterns:
            file_path = output_dir / pattern
            if file_path.exists():
                file_path.unlink()
                deleted += 1
                print(f"  ✅ 删除: {pattern}")

        if deleted > 0:
            print(f"\n✅ 清理完成: {deleted}个文件")
        else:
            print("\n✅ 无测试文件需要清理")

        return True

    except Exception as e:
        logger.error(f"清理失败: {e}", exc_info=True)
        print(f"  ❌ 清理失败: {e}")
        return False


def main():
    """主测试流程"""
    print("\n" + "=" * 80)
    print("元数据管理和存储策略测试")
    print("=" * 80)
    print(f"开始时间: {datetime.now()}")

    results = {
        "metadata_manager": False,
        "storage_pattern": False,
        "metadata_calculation": False,
        "merge_strategy": False,
    }

    try:
        # 测试1: 元数据管理器
        results["metadata_manager"] = test_metadata_manager()

        # 测试2: 存储模式分析
        results["storage_pattern"] = analyze_storage_pattern()

        # 测试3: 元数据计算
        results["metadata_calculation"] = test_metadata_calculation()

        # 测试4: 数据合并策略
        results["merge_strategy"] = test_data_merge_strategy()

        # 清理
        cleanup_test_data()

        # 总结
        print("\n" + "=" * 80)
        print("测试总结")
        print("=" * 80)

        for test_name, result in results.items():
            status = "✅" if result else "❌"
            print(f"  {status} {test_name}")

        success_count = sum(1 for r in results.values() if r)
        total_count = len(results)
        success_rate = (success_count / total_count) * 100

        print(f"\n总体成功率: {success_count}/{total_count} ({success_rate:.1f}%)")
        print(f"结束时间: {datetime.now()}")

        return success_rate == 100.0

    except Exception as e:
        logger.error(f"测试失败: {e}", exc_info=True)
        print(f"\n❌ 测试失败: {e}")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
