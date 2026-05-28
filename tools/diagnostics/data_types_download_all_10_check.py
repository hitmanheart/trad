#!/usr/bin/env python3
"""
测试所有10种数据类型的真实数据下载

数据类型及存储模式：
1. stock_daily - 模式A（单文件/标的）
2. index_daily - 模式A（单文件/标的）
3. stock_technical - 模式A（单文件/标的）
4. stock_fundamental - 模式A（单文件/标的）
5. share_capital - 模式A（单文件/标的）
6. fund_data - 模式B（日期合并）
7. dragon_tiger_list - 模式B（日期合并）
8. enhanced_money_flow - 模式B（日期合并）
9. institutional_flow - 模式B（日期合并）
10. stock_basic - 模式C（全局单文件）
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))


from config.path_manager import get_path_manager
from zinfra.config.secret_provider import get_secret_provider
from zinfra.logging import get_logger

logger = get_logger(__name__)


class MultiTypeDataDownloader:
    """多数据类型下载器"""

    def __init__(self) -> None:
        self.data_root = get_path_manager().get_data_dir("raw")
        self.tushare_pro: Any | None = None
        self.results: dict[str, dict[str, Any]] = {}

    def _init_tushare(self) -> None:
        """初始化Tushare"""
        try:
            import tushare as ts
            token = get_secret_provider().get_optional("TUSHARE_TOKEN", default="")

            if not token:
                raise ValueError("Tushare token未配置（请设置环境变量 TUSHARE_TOKEN）")

            ts.set_token(token)
            self.tushare_pro = ts.pro_api()
            logger.info("Tushare初始化成功")

        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error(f"Tushare初始化失败: {e}")
            raise

    def _get_tushare_pro(self) -> Any:
        if self.tushare_pro is None:
            self._init_tushare()
        if self.tushare_pro is None:
            raise RuntimeError("Tushare初始化后仍不可用")
        return self.tushare_pro

    # ========== 模式A: 单文件/标的 ==========

    def test_stock_daily(self, symbols: list[str], start_date: str, end_date: str) -> None:
        """测试1: 股票日线数据（模式A）"""
        print("\n" + "=" * 80)
        print("测试1: stock_daily（股票日线数据）- 模式A")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "stock/daily"
        output_dir.mkdir(parents=True, exist_ok=True)

        success_count = 0
        for symbol in symbols:
            try:
                df = pro.daily(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_daily.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    print(f"  ✅ {symbol}: {len(df)}行 → {file_path.name}")
                    success_count += 1
                else:
                    print(f"  ⚠️  {symbol}: 无数据")

                import time

                time.sleep(0.6)  # API限流

            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                print(f"  ❌ {symbol}: {e}")

        self.results["stock"] = {"success": success_count, "total": len(symbols)}
        print(f"\n✅ 完成: {success_count}/{len(symbols)}")

    def test_index_daily(self, symbols: list[str], start_date: str, end_date: str) -> None:
        """测试2: 指数日线数据（模式A）"""
        print("\n" + "=" * 80)
        print("测试2: index_daily（指数日线数据）- 模式A")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "index/daily"
        output_dir.mkdir(parents=True, exist_ok=True)

        success_count = 0
        for symbol in symbols:
            try:
                df = pro.index_daily(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_daily.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    print(f"  ✅ {symbol}: {len(df)}行 → {file_path.name}")
                    success_count += 1

                import time

                time.sleep(0.6)

            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                print(f"  ❌ {symbol}: {e}")

        self.results["index_daily"] = {"success": success_count, "total": len(symbols)}
        print(f"\n✅ 完成: {success_count}/{len(symbols)}")

    def test_stock_technical(self, symbols: list[str], start_date: str, end_date: str) -> None:
        """测试3: 股票技术指标（模式A）"""
        print("\n" + "=" * 80)
        print("测试3: stock_technical（股票技术指标）- 模式A")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "stock/technical"
        output_dir.mkdir(parents=True, exist_ok=True)

        success_count = 0
        for symbol in symbols:
            try:
                # Tushare的技术指标接口: stk_factor
                df = pro.stk_factor(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_technical.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    print(f"  ✅ {symbol}: {len(df)}行 → {file_path.name}")
                    success_count += 1
                else:
                    print(f"  ⚠️  {symbol}: 无数据")

                import time

                time.sleep(0.6)

            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                print(f"  ❌ {symbol}: {e}")

        self.results["stock_technical"] = {"success": success_count, "total": len(symbols)}
        print(f"\n✅ 完成: {success_count}/{len(symbols)}")

    def test_stock_fundamental(self, symbols: list[str]) -> None:
        """测试4: 股票基本面数据（模式A）"""
        print("\n" + "=" * 80)
        print("测试4: stock_fundamental（股票基本面数据）- 模式A")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "stock/fundamental"
        output_dir.mkdir(parents=True, exist_ok=True)

        success_count = 0
        for symbol in symbols:
            try:
                # 获取最近4个季度的财务数据
                df = pro.income(
                    ts_code=symbol, start_date="20240101", end_date="20251231"
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_fundamental.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    print(f"  ✅ {symbol}: {len(df)}行 → {file_path.name}")
                    success_count += 1
                else:
                    print(f"  ⚠️  {symbol}: 无数据")

                import time

                time.sleep(0.6)

            except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
                print(f"  ❌ {symbol}: {e}")

        self.results["stock_fundamental"] = {"success": success_count, "total": len(symbols)}
        print(f"\n✅ 完成: {success_count}/{len(symbols)}")

    def test_share_capital(self, symbols: list[str]) -> None:
        """测试5: 股本数据（模式A）"""
        print("\n" + "=" * 80)
        print("测试5: share_capital（股本数据）- 模式A")
        print("=" * 80)

        if not self.tushare_pro:
            self._init_tushare()

        output_dir = self.data_root / "stock/share_capital"
        output_dir.mkdir(parents=True, exist_ok=True)

        # share_capital is derived from the daily_basic snapshot (SSOT). This script no longer tests
        # a direct provider API for it (and must not call share_float).
        print("share_capital: SKIPPED (derived from daily_basic snapshot)")
        self.results["share_capital"] = {"success": 0, "total": len(symbols), "skipped": True}
        return

    # ========== 模式B: 日期合并 ==========

    def test_fund_flow(self, trade_date: str) -> None:
        """测试6: 资金流向数据（模式B）"""
        print("\n" + "=" * 80)
        print("测试6: fund_data（资金流向数据）- 模式B")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "fund/flow"
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 获取指定日期的全市场资金流数据
            df = pro.moneyflow(trade_date=trade_date)

            if df is not None and not df.empty:
                file_path = output_dir / f"fund_flow_{trade_date}.csv"
                df.to_csv(file_path, index=False, encoding="utf-8")
                symbol_count = df["ts_code"].nunique() if "ts_code" in df.columns else len(df)
                print(f"  ✅ {trade_date}: {len(df)}行, {symbol_count}只股票 → {file_path.name}")
                self.results["fund_data"] = {"success": 1, "total": 1}
            else:
                print(f"  ⚠️  {trade_date}: 无数据")
                self.results["fund_data"] = {"success": 0, "total": 1}

        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            print(f"  ❌ {trade_date}: {e}")
            self.results["fund_data"] = {"success": 0, "total": 1}

    def test_dragon_tiger_list(self, trade_date: str) -> None:
        """测试7: 龙虎榜数据（模式B）"""
        print("\n" + "=" * 80)
        print("测试7: dragon_tiger_list（龙虎榜数据）- 模式B")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "dragon_tiger"
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 获取龙虎榜数据
            df = pro.top_list(trade_date=trade_date)

            if df is not None and not df.empty:
                file_path = output_dir / f"{trade_date}_dragon_tiger.csv"
                df.to_csv(file_path, index=False, encoding="utf-8")
                print(f"  ✅ {trade_date}: {len(df)}行 → {file_path.name}")
                self.results["dragon_tiger_list"] = {"success": 1, "total": 1}
            else:
                print(f"  ⚠️  {trade_date}: 无数据（可能当日无龙虎榜）")
                self.results["dragon_tiger_list"] = {"success": 0, "total": 1}

        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            print(f"  ❌ {trade_date}: {e}")
            self.results["dragon_tiger_list"] = {"success": 0, "total": 1}

    def test_enhanced_money_flow(self, trade_date: str) -> None:
        """测试8: 增强资金流数据（模式B）"""
        print("\n" + "=" * 80)
        print("测试8: enhanced_money_flow（增强资金流数据）- 模式B")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "fund/moneyflow"
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # enhanced_money_flow is derived from moneyflow (not moneyflow_hsgt).
            df = pro.moneyflow(trade_date=trade_date)

            if df is not None and not df.empty:
                df = df.rename(
                    columns={
                        "trade_date": "date",
                        "ts_code": "symbol",
                        "buy_sm_amount": "small_buy",
                        "sell_sm_amount": "small_sell",
                        "buy_md_amount": "medium_buy",
                        "sell_md_amount": "medium_sell",
                        "buy_lg_amount": "large_buy",
                        "sell_lg_amount": "large_sell",
                        "buy_elg_amount": "xlarge_buy",
                        "sell_elg_amount": "xlarge_sell",
                    }
                )
                cols = [
                    "date",
                    "symbol",
                    "small_buy",
                    "small_sell",
                    "medium_buy",
                    "medium_sell",
                    "large_buy",
                    "large_sell",
                    "xlarge_buy",
                    "xlarge_sell",
                ]
                df = df[[c for c in cols if c in df.columns]]
                file_path = output_dir / f"{trade_date}_moneyflow.csv"
                df.to_csv(file_path, index=False, encoding="utf-8")
                print(f"  ✅ {trade_date}: {len(df)}行 → {file_path.name}")
                self.results["enhanced_money_flow"] = {"success": 1, "total": 1}
            else:
                print(f"  ⚠️  {trade_date}: 无数据")
                self.results["enhanced_money_flow"] = {"success": 0, "total": 1}

        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            print(f"  ❌ {trade_date}: {e}")
            self.results["enhanced_money_flow"] = {"success": 0, "total": 1}

    def test_institutional_flow(self, trade_date: str) -> None:
        """测试9: 机构资金流数据（模式B）"""
        print("\n" + "=" * 80)
        print("测试9: institutional_flow（机构资金流数据）- 模式B")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "fund/institutional_flow/daily"
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 使用block_trade（大宗交易）作为机构资金流代理
            df = pro.block_trade(trade_date=trade_date)

            if df is not None and not df.empty:
                file_path = output_dir / f"{trade_date}_institutional_flow.csv"
                df.to_csv(file_path, index=False, encoding="utf-8")
                print(f"  ✅ {trade_date}: {len(df)}行 → {file_path.name}")
                self.results["institutional_flow"] = {"success": 1, "total": 1}
            else:
                print(f"  ⚠️  {trade_date}: 无数据（可能当日无大宗交易）")
                self.results["institutional_flow"] = {"success": 0, "total": 1}

        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            print(f"  ❌ {trade_date}: {e}")
            self.results["institutional_flow"] = {"success": 0, "total": 1}

    # ========== 模式C: 全局单文件 ==========

    def test_stock_basic(self) -> None:
        """测试10: 股票基本信息（模式C）"""
        print("\n" + "=" * 80)
        print("测试10: stock_basic（股票基本信息）- 模式C")
        print("=" * 80)

        pro = self._get_tushare_pro()

        output_dir = self.data_root / "stock/basic"
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 获取全市场股票基本信息
            df = pro.stock_basic(exchange="", list_status="L")

            if df is not None and not df.empty:
                today = datetime.now().strftime("%Y%m%d")
                file_path = output_dir / f"stock_basic_{today}.csv"
                df.to_csv(file_path, index=False, encoding="utf-8")
                print(f"  ✅ 全量数据: {len(df)}只股票 → {file_path.name}")
                self.results["stock_basic"] = {"success": 1, "total": 1}
            else:
                print("  ⚠️  无数据")
                self.results["stock_basic"] = {"success": 0, "total": 1}

        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            print(f"  ❌ 下载失败: {e}")
            self.results["stock_basic"] = {"success": 0, "total": 1}

    def verify_all_files(self) -> dict[str, dict[str, Any]]:
        """验证所有文件"""
        print("\n" + "=" * 80)
        print("验证数据文件")
        print("=" * 80)

        verification = {}

        # 检查各数据类型目录
        data_types = [
            ("stock/daily", "stock"),
            ("index/daily", "index_daily"),
            ("stock/technical", "stock_technical"),
            ("stock/fundamental", "stock_fundamental"),
            ("stock/share_capital", "share_capital"),
            ("fund/flow", "fund_data"),
            ("fund/dragon_tiger", "dragon_tiger_list"),
            ("fund/enhanced_money_flow", "enhanced_money_flow"),
            ("fund/institutional_flow", "institutional_flow"),
            ("stock/basic", "stock_basic"),
        ]

        for rel_path, data_type in data_types:
            dir_path = self.data_root / rel_path
            if dir_path.exists():
                csv_files = list(dir_path.glob("*.csv"))
                verification[data_type] = {
                    "exists": True,
                    "file_count": len(csv_files),
                    "total_size": sum(f.stat().st_size for f in csv_files),
                }
                print(f"  ✅ {data_type:25s}: {len(csv_files)}个文件")
            else:
                verification[data_type] = {"exists": False, "file_count": 0, "total_size": 0}
                print(f"  ⚠️  {data_type:25s}: 目录不存在")

        return verification


def main() -> bool:
    """主测试流程"""
    print("\n" + "=" * 80)
    print("10种数据类型真实数据下载测试")
    print("=" * 80)
    print(f"开始时间: {datetime.now()}")

    downloader = MultiTypeDataDownloader()

    # 测试参数
    test_stocks = ["600000.SH", "000001.SZ"]  # 2只股票
    test_indices = ["000001.SH", "399001.SZ"]  # 2个指数
    end_date = datetime.now()
    start_date = end_date - timedelta(days=5)
    trade_date = "20251014"  # 指定交易日（使用历史交易日）

    try:
        # ========== 模式A测试 ==========
        downloader.test_stock_daily(
            test_stocks, start_date.strftime("%Y%m%d"), end_date.strftime("%Y%m%d")
        )

        downloader.test_index_daily(
            test_indices, start_date.strftime("%Y%m%d"), end_date.strftime("%Y%m%d")
        )

        downloader.test_stock_technical(
            test_stocks, start_date.strftime("%Y%m%d"), end_date.strftime("%Y%m%d")
        )

        downloader.test_stock_fundamental(test_stocks)

        downloader.test_share_capital(test_stocks)

        # ========== 模式B测试 ==========
        downloader.test_fund_flow(trade_date)

        downloader.test_dragon_tiger_list(trade_date)

        downloader.test_enhanced_money_flow(trade_date)

        downloader.test_institutional_flow(trade_date)

        # ========== 模式C测试 ==========
        downloader.test_stock_basic()

        # 验证文件
        verification = downloader.verify_all_files()

        # 总结
        print("\n" + "=" * 80)
        print("测试总结")
        print("=" * 80)

        print("\n📊 各数据类型测试结果:")
        for data_type, result in downloader.results.items():
            success = int(result.get("success", 0))
            total = int(result.get("total", 0))
            success_rate = success / total * 100 if total > 0 else 0
            status = "✅" if success > 0 else "❌"
            print(
                f"  {status} {data_type:25s}: {success}/{total} "
                f"({success_rate:.0f}%)"
            )

        print("\n📁 文件验证:")
        for data_type, info in verification.items():
            if info["exists"]:
                size_mb = info["total_size"] / 1024 / 1024
                print(f"  ✅ {data_type:25s}: {info['file_count']}个文件, {size_mb:.2f} MB")
            else:
                print(f"  ⚠️  {data_type:25s}: 目录不存在")

        total_success = sum(int(r.get("success", 0)) for r in downloader.results.values())
        total_tests = len(downloader.results)

        print(
            f"\n总体成功率: {total_success}/{total_tests} "
            f"({total_success / total_tests * 100:.0f}%)"
        )
        print(f"结束时间: {datetime.now()}")

        return total_success >= 7  # 至少7种数据类型成功

    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"测试失败: {e}", exc_info=True)
        print(f"\n❌ 测试失败: {e}")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
