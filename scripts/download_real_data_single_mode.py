#!/usr/bin/env python3
"""
下载真实数据 - 单一存储模式

强制规则：
1. 每个股票一个文件：{symbol}_daily.csv
2. 禁止日期合并文件模式
3. 支持增量追加和去重
4. 数据必须落盘到宿主机
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

import pandas as pd

from zinfra.logging import get_logger

logger = get_logger(__name__)


class DownloadResult(TypedDict):
    success_count: int
    failed_count: int
    total_rows: int
    details: list[dict[str, Any]]


class SingleModeDataDownloader:
    """单一模式数据下载器

    严格遵循：每个股票一个文件，禁止双模式混用。
    """

    def __init__(self):
        """初始化下载器"""
        self.data_root = Path("/app/trad_data/unified/raw")
        self.tushare_pro = None

    def _init_tushare(self):
        """初始化Tushare"""
        try:
            import tushare as ts

            from config.unified_config_v2 import get_data_source_config

            config = get_data_source_config()
            token = config.tushare.get("token", "")

            if not token:
                raise ValueError("Tushare token未配置")

            ts.set_token(token)
            self.tushare_pro = ts.pro_api()
            logger.info("Tushare初始化成功")

        except Exception as e:
            logger.error(f"Tushare初始化失败: {e}")
            raise

    def _save_single_stock_file(
        self, symbol: str, new_df: pd.DataFrame, data_type: str = "stock/daily"
    ) -> tuple[bool, str]:
        """保存单个股票文件（增量合并模式）

        Args:
            symbol: 股票代码
            new_df: 新数据
            data_type: 数据类型目录

        Returns:
            (是否成功, 消息)
        """
        try:
            # 创建目录
            output_dir = self.data_root / data_type
            output_dir.mkdir(parents=True, exist_ok=True)

            # 文件路径：{symbol}_daily.csv
            file_path = output_dir / f"{symbol}_daily.csv"

            # 如果文件已存在，读取并合并
            if file_path.exists():
                df_existing = pd.read_csv(file_path)

                # 合并新旧数据
                df_merged = pd.concat([df_existing, new_df], ignore_index=True)

                # 去重（保留最新数据）
                if "trade_date" in df_merged.columns:
                    df_merged = df_merged.drop_duplicates(subset=["trade_date"], keep="last")
                    df_merged = df_merged.sort_values("trade_date", ascending=False)

                df_merged.to_csv(file_path, index=False, encoding="utf-8")

                added_rows = len(df_merged) - len(df_existing)
                msg = (
                    f"合并成功: 原{len(df_existing)}行 + 新{len(new_df)}行 = "
                    f"{len(df_merged)}行 (净增{added_rows}行)"
                )
                logger.info(f"{symbol}: {msg}")
                return True, msg
            else:
                # 新文件，直接保存
                new_df.to_csv(file_path, index=False, encoding="utf-8")
                msg = f"创建成功: {len(new_df)}行"
                logger.info(f"{symbol}: {msg}")
                return True, msg

        except Exception as e:
            msg = f"保存失败: {e}"
            logger.error(f"{symbol}: {msg}", exc_info=True)
            return False, msg

    def download_stock_daily(
        self, symbols: list[str], start_date: str, end_date: str
    ) -> DownloadResult:
        """下载股票日线数据（单一模式）

        Args:
            symbols: 股票代码列表
            start_date: 开始日期 YYYYMMDD
            end_date: 结束日期 YYYYMMDD

        Returns:
            下载结果统计
        """
        if not self.tushare_pro:
            self._init_tushare()

        results: DownloadResult = {
            "success_count": 0,
            "failed_count": 0,
            "total_rows": 0,
            "details": [],
        }

        print("\n📥 下载股票日线数据 (单一模式)")
        print(f"  标的数量: {len(symbols)}")
        print(f"  日期范围: {start_date} ~ {end_date}")
        print("  存储模式: 每个股票一个文件\n")

        for i, symbol in enumerate(symbols, 1):
            try:
                print(f"  [{i}/{len(symbols)}] {symbol}...", end=" ")

                # 下载数据
                df = self.tushare_pro.daily(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    # 保存到单文件
                    success, msg = self._save_single_stock_file(symbol, df, "stock/daily")

                    if success:
                        results["success_count"] += 1
                        results["total_rows"] += len(df)
                        print(f"✅ {msg}")
                    else:
                        results["failed_count"] += 1
                        print(f"❌ {msg}")

                    results["details"].append(
                        {"symbol": symbol, "success": success, "rows": len(df), "message": msg}
                    )
                else:
                    results["failed_count"] += 1
                    print("⚠️  无数据")
                    results["details"].append(
                        {"symbol": symbol, "success": False, "rows": 0, "message": "无数据返回"}
                    )

                # 限流：每秒最多1个请求
                import time

                time.sleep(1.0)

            except Exception as e:
                results["failed_count"] += 1
                print(f"❌ {e}")
                results["details"].append(
                    {"symbol": symbol, "success": False, "rows": 0, "message": str(e)}
                )

        return results

    def download_index_daily(
        self, symbols: list[str], start_date: str, end_date: str
    ) -> DownloadResult:
        """下载指数日线数据（单一模式）"""
        if not self.tushare_pro:
            self._init_tushare()

        results: DownloadResult = {
            "success_count": 0,
            "failed_count": 0,
            "total_rows": 0,
            "details": [],
        }

        print("\n📥 下载指数日线数据 (单一模式)")
        print(f"  标的数量: {len(symbols)}")
        print(f"  日期范围: {start_date} ~ {end_date}")
        print("  存储模式: 每个指数一个文件\n")

        for i, symbol in enumerate(symbols, 1):
            try:
                print(f"  [{i}/{len(symbols)}] {symbol}...", end=" ")

                df = self.tushare_pro.index_daily(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    success, msg = self._save_single_stock_file(symbol, df, "index/daily")

                    if success:
                        results["success_count"] += 1
                        results["total_rows"] += len(df)
                        print(f"✅ {msg}")
                    else:
                        results["failed_count"] += 1
                        print(f"❌ {msg}")

                    results["details"].append(
                        {"symbol": symbol, "success": success, "rows": len(df), "message": msg}
                    )
                else:
                    results["failed_count"] += 1
                    print("⚠️  无数据")

                import time

                time.sleep(1.0)

            except Exception as e:
                results["failed_count"] += 1
                print(f"❌ {e}")

        return results

    def verify_storage_mode(self) -> dict[str, Any]:
        """验证存储模式（确保只有单一模式）"""
        print("\n" + "=" * 80)
        print("验证存储模式（禁止双模式混用）")
        print("=" * 80)

        issues: list[dict[str, Any]] = []

        # 检查股票日线目录
        stock_daily_dir = self.data_root / "stock/daily"
        if stock_daily_dir.exists():
            csv_files = list(stock_daily_dir.glob("*.csv"))

            # 检查是否有日期合并文件（禁止模式）
            forbidden_files = [
                f
                for f in csv_files
                if "daily_2" in f.name and ".SH_" not in f.name and ".SZ_" not in f.name
            ]

            if forbidden_files:
                issues.append(
                    {
                        "type": "forbidden_pattern",
                        "directory": "stock/daily",
                        "files": [f.name for f in forbidden_files],
                        "message": "检测到禁止的日期合并文件，必须删除",
                    }
                )

            # 统计合法文件
            valid_files = [f for f in csv_files if ".SH_" in f.name or ".SZ_" in f.name]
            print("\n✅ 股票日线:")
            print(f"  合法文件: {len(valid_files)}个")
            print(f"  禁止文件: {len(forbidden_files)}个")

            if valid_files:
                # 显示前5个示例
                print("\n  文件示例:")
                for f in valid_files[:5]:
                    size = f.stat().st_size
                    print(f"    - {f.name}: {size}字节")

        # 检查指数日线目录
        index_daily_dir = self.data_root / "index/daily"
        if index_daily_dir.exists():
            csv_files = list(index_daily_dir.glob("*.csv"))

            forbidden_files = [
                f
                for f in csv_files
                if "daily_2" in f.name and ".SH_" not in f.name and ".SZ_" not in f.name
            ]

            if forbidden_files:
                issues.append(
                    {
                        "type": "forbidden_pattern",
                        "directory": "index/daily",
                        "files": [f.name for f in forbidden_files],
                        "message": "检测到禁止的日期合并文件，必须删除",
                    }
                )

            valid_files = [f for f in csv_files if ".SH_" in f.name or ".SZ_" in f.name]
            print("\n✅ 指数日线:")
            print(f"  合法文件: {len(valid_files)}个")
            print(f"  禁止文件: {len(forbidden_files)}个")

        return {"has_issues": len(issues) > 0, "issues": issues}


def main():
    """主函数"""
    print("\n" + "=" * 80)
    print("真实数据下载 - 单一存储模式")
    print("=" * 80)
    print(f"开始时间: {datetime.now()}")

    downloader = SingleModeDataDownloader()

    try:
        # 下载3只股票的近5天数据（测试）
        test_stocks = ["600000.SH", "000001.SZ", "600519.SH"]
        end_date = datetime.now()
        start_date = end_date - timedelta(days=5)

        stock_results = downloader.download_stock_daily(
            symbols=test_stocks,
            start_date=start_date.strftime("%Y%m%d"),
            end_date=end_date.strftime("%Y%m%d"),
        )

        # 下载2个指数的近5天数据
        test_indices = ["000001.SH", "399001.SZ"]
        index_results = downloader.download_index_daily(
            symbols=test_indices,
            start_date=start_date.strftime("%Y%m%d"),
            end_date=end_date.strftime("%Y%m%d"),
        )

        # 验证存储模式
        verification = downloader.verify_storage_mode()

        # 总结
        print("\n" + "=" * 80)
        print("下载总结")
        print("=" * 80)

        print("\n📊 股票数据:")
        print(f"  成功: {stock_results['success_count']}")
        print(f"  失败: {stock_results['failed_count']}")
        print(f"  总行数: {stock_results['total_rows']}")

        print("\n📊 指数数据:")
        print(f"  成功: {index_results['success_count']}")
        print(f"  失败: {index_results['failed_count']}")
        print(f"  总行数: {index_results['total_rows']}")

        print("\n📁 存储模式验证:")
        if verification["has_issues"]:
            print(f"  ⚠️  发现{len(verification['issues'])}个问题:")
            for issue in verification["issues"]:
                print(f"    - {issue['directory']}: {issue['message']}")
                print(f"      禁止文件: {', '.join(issue['files'])}")
        else:
            print("  ✅ 存储模式正确（单一模式）")

        # 验证宿主机文件
        print("\n🔍 验证宿主机文件:")
        host_stock_dir = Path("G:/gp/trad/trad_data/unified/raw/stock/daily")
        host_index_dir = Path("G:/gp/trad/trad_data/unified/raw/index/daily")

        if host_stock_dir.exists():
            host_stock_files = list(host_stock_dir.glob("*.csv"))
            print(f"  股票文件: {len(host_stock_files)}个")
        else:
            print(f"  ⚠️  宿主机股票目录不存在: {host_stock_dir}")

        if host_index_dir.exists():
            host_index_files = list(host_index_dir.glob("*.csv"))
            print(f"  指数文件: {len(host_index_files)}个")
        else:
            print(f"  ⚠️  宿主机指数目录不存在: {host_index_dir}")

        print(f"\n结束时间: {datetime.now()}")

        # 判断是否成功
        total_success = stock_results["success_count"] + index_results["success_count"]
        # total_failed = stock_results["failed_count"] + index_results["failed_count"]
        # 未使用变量，已注释

        return total_success > 0 and not verification["has_issues"]

    except Exception as e:
        logger.error(f"下载失败: {e}", exc_info=True)
        print(f"\n❌ 下载失败: {e}")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
