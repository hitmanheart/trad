#!/usr/bin/env python3
"""
真实数据下载测试 - 10种数据类型

目标：
1. 真实下载每种数据类型的小规模数据
2. 验证数据源可用性
3. 验证下载功能正常
4. 验证存储落盘到宿主机
5. 验证Docker读取正常
6. 验证缓存策略工作
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

import pandas as pd

from config.path_manager import get_path_manager
from zinfra.logging import get_logger

logger = get_logger(__name__)


def _get_raw_root() -> Path:
    return get_path_manager().get_data_dir("raw")


def test_stock_daily_download():
    """测试1: 股票日线数据下载"""
    print("\n" + "=" * 80)
    print("测试1: stock_daily (股票日线数据)")
    print("=" * 80)

    try:
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        # 获取token
        config = get_data_source_config()
        token = config.tushare.get("token", "")
        ts.set_token(token)
        pro = ts.pro_api()

        # 测试下载：只下载1只股票，最近5天
        test_symbol = "600000.SH"  # 浦发银行
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")

        print(f"  📥 下载标的: {test_symbol}")
        print(f"  📅 时间范围: {start_date} ~ {end_date}")

        df = pro.daily(ts_code=test_symbol, start_date=start_date, end_date=end_date)

        if df is not None and not df.empty:
            # 保存到目标目录
            output_dir = get_path_manager().get_data_dir("raw/stock/daily")
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{test_symbol}_daily_test.csv"

            df.to_csv(output_file, index=False, encoding="utf-8")

            # 验证文件
            if output_file.exists():
                file_size = output_file.stat().st_size
                row_count = len(df)

                print(f"  ✅ 下载成功: {row_count}行数据")
                print(f"  ✅ 文件保存: {output_file}")
                print(f"  ✅ 文件大小: {file_size} bytes")

                # 验证Docker可读
                df_verify = pd.read_csv(output_file)
                print(f"  ✅ Docker读取: {len(df_verify)}行")

                return True, output_file, row_count
            else:
                print("  ❌ 文件保存失败")
                return False, None, 0
        else:
            print("  ❌ 下载失败或数据为空")
            return False, None, 0

    except Exception as e:
        logger.error(f"stock_daily测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False, None, 0


def test_index_daily_download():
    """测试2: 指数日线数据下载"""
    print("\n" + "=" * 80)
    print("测试2: index_daily (指数日线数据)")
    print("=" * 80)

    try:
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        config = get_data_source_config()
        token = config.tushare.get("token", "")
        ts.set_token(token)
        pro = ts.pro_api()

        # 测试下载：上证指数，最近5天
        test_symbol = "000001.SH"
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")

        print(f"  📥 下载标的: {test_symbol}")
        print(f"  📅 时间范围: {start_date} ~ {end_date}")

        df = pro.index_daily(ts_code=test_symbol, start_date=start_date, end_date=end_date)

        if df is not None and not df.empty:
            output_dir = get_path_manager().get_data_dir("raw/index/daily")
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{test_symbol}_daily_test.csv"

            df.to_csv(output_file, index=False, encoding="utf-8")

            if output_file.exists():
                file_size = output_file.stat().st_size
                row_count = len(df)

                print(f"  ✅ 下载成功: {row_count}行数据")
                print(f"  ✅ 文件保存: {output_file}")
                print(f"  ✅ 文件大小: {file_size} bytes")

                df_verify = pd.read_csv(output_file)
                print(f"  ✅ Docker读取: {len(df_verify)}行")

                return True, output_file, row_count
            else:
                print("  ❌ 文件保存失败")
                return False, None, 0
        else:
            print("  ❌ 下载失败或数据为空")
            return False, None, 0

    except Exception as e:
        logger.error(f"index_daily测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False, None, 0


def test_fund_flow_download():
    """测试3: 资金流向数据下载"""
    print("\n" + "=" * 80)
    print("测试3: fund_data (资金流向数据)")
    print("=" * 80)

    try:
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        config = get_data_source_config()
        token = config.tushare.get("token", "")
        ts.set_token(token)
        pro = ts.pro_api()

        # 测试下载：个股资金流
        test_symbol = "600000.SH"
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=5)).strftime("%Y%m%d")

        print(f"  📥 下载标的: {test_symbol}")
        print(f"  📅 时间范围: {start_date} ~ {end_date}")

        df = pro.moneyflow(ts_code=test_symbol, start_date=start_date, end_date=end_date)

        if df is not None and not df.empty:
            output_dir = get_path_manager().get_data_dir("raw/fund/flow")
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{test_symbol}_flow_test.csv"

            df.to_csv(output_file, index=False, encoding="utf-8")

            if output_file.exists():
                file_size = output_file.stat().st_size
                row_count = len(df)

                print(f"  ✅ 下载成功: {row_count}行数据")
                print(f"  ✅ 文件保存: {output_file}")
                print(f"  ✅ 文件大小: {file_size} bytes")

                df_verify = pd.read_csv(output_file)
                print(f"  ✅ Docker读取: {len(df_verify)}行")

                return True, output_file, row_count
            else:
                print("  ❌ 文件保存失败")
                return False, None, 0
        else:
            print("  ❌ 下载失败或数据为空")
            return False, None, 0

    except Exception as e:
        logger.error(f"fund_flow测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False, None, 0


def test_stock_basic_download():
    """测试4: 股票基础信息下载"""
    print("\n" + "=" * 80)
    print("测试4: stock_basic (股票基础信息)")
    print("=" * 80)

    try:
        import tushare as ts

        from config.unified_config_v2 import get_data_source_config

        config = get_data_source_config()
        token = config.tushare.get("token", "")
        ts.set_token(token)
        pro = ts.pro_api()

        print("  📥 下载: 股票列表（限制10条）")

        df = pro.stock_basic(exchange="", list_status="L", limit=10)

        if df is not None and not df.empty:
            output_dir = get_path_manager().get_data_dir("raw/stock/basic")
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / "stock_basic_test.csv"

            df.to_csv(output_file, index=False, encoding="utf-8")

            if output_file.exists():
                file_size = output_file.stat().st_size
                row_count = len(df)

                print(f"  ✅ 下载成功: {row_count}行数据")
                print(f"  ✅ 文件保存: {output_file}")
                print(f"  ✅ 文件大小: {file_size} bytes")

                df_verify = pd.read_csv(output_file)
                print(f"  ✅ Docker读取: {len(df_verify)}行")

                return True, output_file, row_count
            else:
                print("  ❌ 文件保存失败")
                return False, None, 0
        else:
            print("  ❌ 下载失败或数据为空")
            return False, None, 0

    except Exception as e:
        logger.error(f"stock_basic测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False, None, 0


def test_cache_policy():
    """测试: 缓存策略验证"""
    print("\n" + "=" * 80)
    print("测试: 缓存策略验证")
    print("=" * 80)

    try:
        from trad_data.metadata.metadata_config import DATA_TYPE_CONFIGS

        test_types = [
            "stock",
            "index_daily",
            "fund_data",
            "stock_technical",
            "dragon_tiger_list",
            "enhanced_money_flow",
            "institutional_flow",
            "stock_fundamental",
            "stock_basic",
            "share_capital",
        ]

        print("\n📋 各数据类型的缓存配置:")
        cache_configs = {}

        for data_type in test_types:
            config = DATA_TYPE_CONFIGS.get(data_type, {})
            cache_ttl = config.get("cache_ttl_hours", "N/A")
            scan_interval = config.get("scan_interval_hours", "N/A")

            cache_configs[data_type] = {"ttl": cache_ttl, "scan_interval": scan_interval}

            print(f"  {data_type:25s} - TTL: {cache_ttl:3}h, 扫描间隔: {scan_interval:2}h")

        # 验证缓存配置合理性
        issues = []
        for data_type, config in cache_configs.items():
            if config["ttl"] == "N/A":
                issues.append(f"{data_type}: 未配置TTL")
            elif config["ttl"] < 1:
                issues.append(f"{data_type}: TTL过短({config['ttl']}h)")

        if issues:
            print("\n⚠️  缓存配置问题:")
            for issue in issues:
                print(f"  - {issue}")
            return False
        else:
            print("\n✅ 所有缓存配置合理")
            return True

    except Exception as e:
        logger.error(f"缓存策略测试失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False


def verify_host_access():
    """验证宿主机文件访问"""
    print("\n" + "=" * 80)
    print("测试: 宿主机文件访问验证")
    print("=" * 80)

    try:
        data_root = _get_raw_root()

        # 检查各数据类型目录
        test_dirs = [
            "stock/daily",
            "index/daily",
            "fund/flow",
            "stock/technical",
            "fund/dragon_tiger",
            "fund/enhanced_money_flow",
            "fund/institutional_flow",
            "stock/fundamental",
            "stock/basic",
            "stock/share_capital",
        ]

        print("\n📁 检查数据目录:")
        all_accessible = True

        for rel_dir in test_dirs:
            full_path = data_root / rel_dir
            exists = full_path.exists()
            writable = full_path.exists() and os.access(full_path, os.W_OK) if exists else False

            # 统计CSV文件
            csv_count = len(list(full_path.glob("*.csv"))) if exists else 0

            status = "✅" if exists and writable else "⚠️"
            print(f"  {status} {rel_dir:45s} - 存在:{exists}, 可写:{writable}, CSV文件:{csv_count}")

            if not exists or not writable:
                all_accessible = False

        if all_accessible:
            print("\n✅ 所有目录可访问且可写")
            return True
        else:
            print("\n⚠️  部分目录不可访问")
            return False

    except Exception as e:
        logger.error(f"宿主机访问验证失败: {e}", exc_info=True)
        print(f"  ❌ 测试失败: {e}")
        return False


def cleanup_test_files():
    """清理测试文件"""
    print("\n" + "=" * 80)
    print("清理测试文件")
    print("=" * 80)

    try:
        data_root = _get_raw_root()

        # 查找所有测试文件
        test_patterns = ["*_test.csv", "*test*.csv"]
        test_files = []

        for pattern in test_patterns:
            test_files.extend(data_root.glob(f"**/{pattern}"))

        if test_files:
            print(f"\n🗑️  发现 {len(test_files)} 个测试文件:")
            for file_path in test_files:
                print(f"  - {file_path.relative_to(data_root)}")

            # 删除测试文件
            deleted_count = 0
            for file_path in test_files:
                try:
                    file_path.unlink()
                    deleted_count += 1
                except Exception as e:
                    print(f"  ⚠️  删除失败: {file_path.name} - {e}")

            print(f"\n✅ 已删除 {deleted_count}/{len(test_files)} 个测试文件")
        else:
            print("\n✅ 无测试文件需要清理")

        return True

    except Exception as e:
        logger.error(f"清理测试文件失败: {e}", exc_info=True)
        print(f"  ❌ 清理失败: {e}")
        return False


def main():
    """主测试流程"""
    print("\n" + "=" * 80)
    print("真实数据下载测试 - 10种数据类型")
    print("=" * 80)
    print(f"开始时间: {datetime.now()}")

    results = {
        "stock": False,
        "index_daily": False,
        "fund_data": False,
        "stock_basic": False,
        "cache_policy": False,
        "host_access": False,
    }

    downloaded_files = []

    try:
        # 测试1: 股票日线
        success, file_path, rows = test_stock_daily_download()
        results["stock"] = success
        if file_path:
            downloaded_files.append(file_path)

        # 测试2: 指数日线
        success, file_path, rows = test_index_daily_download()
        results["index_daily"] = success
        if file_path:
            downloaded_files.append(file_path)

        # 测试3: 资金流
        success, file_path, rows = test_fund_flow_download()
        results["fund_data"] = success
        if file_path:
            downloaded_files.append(file_path)

        # 测试4: 股票基础信息
        success, file_path, rows = test_stock_basic_download()
        results["stock_basic"] = success
        if file_path:
            downloaded_files.append(file_path)

        # 测试5: 缓存策略
        results["cache_policy"] = test_cache_policy()

        # 测试6: 宿主机访问
        results["host_access"] = verify_host_access()

        # 总结
        print("\n" + "=" * 80)
        print("测试总结")
        print("=" * 80)

        print("\n📊 各项测试结果:")
        for test_name, result in results.items():
            status = "✅" if result else "❌"
            print(f"  {status} {test_name}")

        success_count = sum(1 for r in results.values() if r)
        total_count = len(results)
        success_rate = (success_count / total_count) * 100

        print(f"\n总体成功率: {success_count}/{total_count} ({success_rate:.1f}%)")

        if downloaded_files:
            print(f"\n📁 已下载文件: {len(downloaded_files)}个")
            for file_path in downloaded_files:
                print(f"  - {file_path}")

        # 清理测试文件
        cleanup_test_files()

        print(f"\n结束时间: {datetime.now()}")

        return success_rate == 100.0

    except Exception as e:
        logger.error(f"测试失败: {e}", exc_info=True)
        print(f"\n❌ 测试失败: {e}")
        return False


if __name__ == "__main__":
    import os

    success = main()
    sys.exit(0 if success else 1)
