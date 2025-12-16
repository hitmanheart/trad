#!/usr/bin/env python3
"""下载3个月数据样本（用于观察和分析）

使用已验证的TushareLoader和480次/分钟频率
日期范围：2025-07-19 到 2025-10-19 (3个月)

频率控制：
- 使用现有TushareLoader的全局频率控制（480次/分钟）
- 安全率：96%（相对于500次/分钟的限制）
- 实现：_GLOBAL_CALL_INTERVAL = 60 / 480 = 0.125秒

目标：
1. 下载10种数据类型的样本数据
2. 观察实际文件结构
3. 为存储策略和元数据设计提供依据
"""

import sys
import time
import threading
from datetime import datetime, timedelta
from pathlib import Path

# 确保项目根目录在 sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd

from config.unified_config_v2 import get_data_source_config
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zinfra.logging import get_logger

logger = get_logger(__name__)


# ========== 下载监控器 ==========
class DownloadMonitor:
    """下载进度监控器"""

    def __init__(self):
        self.current_task = ""
        self.task_start_time = None
        self.last_activity_time = time.time()
        self.timeout_seconds = 30  # 30秒无活动发出警告
        self.is_active = True
        self.download_stats = {
            "total_calls": 0,
            "success_count": 0,
            "failure_count": 0,
            "start_time": time.time(),
        }

    def start_task(self, task_name: str, total_items: int = 0):
        """开始新任务"""
        self.current_task = task_name
        self.task_start_time = time.time()
        self.last_activity_time = time.time()
        logger.info(f"🔄 开始任务: {task_name} (共{total_items}项)")

    def update_progress(self, current: int, total: int, item_name: str = ""):
        """更新进度"""
        self.last_activity_time = time.time()
        elapsed = time.time() - self.task_start_time
        percent = (current / total * 100) if total > 0 else 0
        logger.info(f"  [{current}/{total}] {percent:.1f}% - {item_name} (耗时{elapsed:.1f}秒)")

    def record_success(self):
        """记录成功"""
        self.download_stats["success_count"] += 1
        self.download_stats["total_calls"] += 1

    def record_failure(self):
        """记录失败"""
        self.download_stats["failure_count"] += 1
        self.download_stats["total_calls"] += 1

    def finish_task(self, success: bool = True):
        """完成任务"""
        if self.task_start_time:
            elapsed = time.time() - self.task_start_time
            status = "✅" if success else "❌"
            logger.info(f"{status} 任务完成: {self.current_task} (耗时{elapsed:.1f}秒)")
        self.current_task = ""
        self.task_start_time = None

    def get_stats(self) -> dict:
        """获取统计信息"""
        elapsed = time.time() - self.download_stats["start_time"]
        return {
            "total_calls": self.download_stats["total_calls"],
            "success": self.download_stats["success_count"],
            "failure": self.download_stats["failure_count"],
            "elapsed_seconds": round(elapsed, 2),
            "avg_time_per_call": round(elapsed / self.download_stats["total_calls"], 3)
            if self.download_stats["total_calls"] > 0
            else 0,
        }


# ========== 数据样本下载器 ==========
class DataSampleDownloader:
    """数据样本下载器（使用TushareLoader）"""

    def __init__(self):
        """初始化"""
        self.data_root = Path("/app/trad_data/unified/raw")  # Docker路径
        self.monitor = DownloadMonitor()
        self._init_tushare_loader()

    def _init_tushare_loader(self):
        """初始化TushareLoader（已内置480次/分钟频率控制）"""
        try:
            config = get_data_source_config()
            token = config.tushare.get("token", "")

            if not token:
                raise ValueError("Tushare token未配置")

            tushare_config = TushareConfig(token=token)
            self.tushare_loader = TushareLoader(tushare_config)

            logger.info("✅ TushareLoader初始化成功（480次/分钟频率控制）")

        except Exception as e:
            logger.error(f"❌ TushareLoader初始化失败: {e}")
            raise

    def download_stock_daily_sample(
        self, symbols: list[str], start_date: str, end_date: str
    ):
        """下载股票日线数据样本

        Args:
            symbols: 股票代码列表（取前10只作为样本）
            start_date: 开始日期 YYYYMMDD
            end_date: 结束日期 YYYYMMDD
        """
        task_name = "股票日线数据样本"
        output_dir = self.data_root / "stock" / "daily"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 只取前10只作为样本
        sample_symbols = symbols[:10]

        self.monitor.start_task(task_name, len(sample_symbols))

        for i, symbol in enumerate(sample_symbols, 1):
            try:
                self.monitor.update_progress(i, len(sample_symbols), symbol)

                # 使用TushareLoader下载（已内置频率控制和重试）
                df = self.tushare_loader.load_stock_daily(
                    symbol=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_daily.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {symbol}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {symbol} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_index_daily_sample(
        self, index_codes: list[str], start_date: str, end_date: str
    ):
        """下载指数日线数据样本"""
        task_name = "指数日线数据样本"
        output_dir = self.data_root / "index" / "daily"
        output_dir.mkdir(parents=True, exist_ok=True)

        self.monitor.start_task(task_name, len(index_codes))

        for i, code in enumerate(index_codes, 1):
            try:
                self.monitor.update_progress(i, len(index_codes), code)

                df = self.tushare_loader.load_index_daily(
                    symbol=code, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{code}_daily.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {code}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {code} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_fund_flow_sample(self, start_date: str, end_date: str):
        """下载资金流数据样本（按交易日）"""
        task_name = "资金流数据样本"
        output_dir = self.data_root / "fund" / "flow"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 采样3个日期
        start = datetime.strptime(start_date, "%Y%m%d")
        sample_dates = [
            start,
            start + timedelta(days=30),
            start + timedelta(days=60),
        ]

        self.monitor.start_task(task_name, len(sample_dates))

        for i, date in enumerate(sample_dates, 1):
            try:
                trade_date = date.strftime("%Y%m%d")
                self.monitor.update_progress(i, len(sample_dates), trade_date)

                # 注意：TushareLoader没有直接的moneyflow方法，直接调用pro API
                df = self.tushare_loader.pro.moneyflow(trade_date=trade_date)

                if df is not None and not df.empty:
                    file_path = output_dir / f"fund_flow_{trade_date}.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {trade_date}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {trade_date} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_stock_basic(self):
        """下载股票基本信息（全局单文件）"""
        task_name = "股票基本信息"
        output_dir = self.data_root / "stock" / "basic"
        output_dir.mkdir(parents=True, exist_ok=True)

        self.monitor.start_task(task_name, 1)

        try:
            df = self.tushare_loader.load_stock_basic()

            if df is not None and not df.empty:
                today = datetime.now().strftime("%Y%m%d")
                file_path = output_dir / f"stock_basic_{today}.csv"
                df.to_csv(file_path, index=False, encoding="utf-8")
                logger.info(f"✅ 成功: {len(df)}条记录 -> {file_path.name}")
                self.monitor.record_success()
            else:
                logger.warning("⚠️ 无数据")
                self.monitor.record_failure()

        except Exception as e:
            logger.error(f"❌ 失败: {e}")
            self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_dragon_tiger_sample(self, start_date: str, end_date: str):
        """下载龙虎榜数据样本"""
        task_name = "龙虎榜数据样本"
        output_dir = self.data_root / "dragon_tiger"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 采样3个日期
        start = datetime.strptime(start_date, "%Y%m%d")
        sample_dates = [
            start,
            start + timedelta(days=30),
            start + timedelta(days=60),
        ]

        self.monitor.start_task(task_name, len(sample_dates))

        for i, date in enumerate(sample_dates, 1):
            try:
                trade_date = date.strftime("%Y%m%d")
                self.monitor.update_progress(i, len(sample_dates), trade_date)

                df = self.tushare_loader.pro.top_list(trade_date=trade_date)

                if df is not None and not df.empty:
                    file_path = output_dir / f"dragon_tiger_{trade_date}.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {trade_date}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {trade_date} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_stock_technical_sample(
        self, symbols: list[str], start_date: str, end_date: str
    ):
        """下载技术指标数据样本"""
        task_name = "技术指标数据样本"
        output_dir = self.data_root / "stock" / "technical"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 只取前5只作为样本
        sample_symbols = symbols[:5]

        self.monitor.start_task(task_name, len(sample_symbols))

        for i, symbol in enumerate(sample_symbols, 1):
            try:
                self.monitor.update_progress(i, len(sample_symbols), symbol)

                # 使用stk_factor接口获取技术因子
                df = self.tushare_loader.pro.stk_factor(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_technical.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {symbol}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {symbol} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_enhanced_money_flow_sample(self, start_date: str, end_date: str):
        """下载增强资金流数据样本（北向资金等）"""
        task_name = "增强资金流数据样本"
        output_dir = self.data_root / "fund" / "enhanced_flow"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 采样3个日期
        start = datetime.strptime(start_date, "%Y%m%d")
        sample_dates = [
            start,
            start + timedelta(days=30),
            start + timedelta(days=60),
        ]

        self.monitor.start_task(task_name, len(sample_dates))

        for i, date in enumerate(sample_dates, 1):
            try:
                trade_date = date.strftime("%Y%m%d")
                self.monitor.update_progress(i, len(sample_dates), trade_date)

                # 使用moneyflow_hsgt接口（沪深港通资金流）
                df = self.tushare_loader.pro.moneyflow_hsgt(trade_date=trade_date)

                if df is not None and not df.empty:
                    file_path = output_dir / f"enhanced_flow_{trade_date}.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {trade_date}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {trade_date} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_institutional_flow_sample(
        self, symbols: list[str], start_date: str, end_date: str
    ):
        """下载机构资金流数据样本"""
        task_name = "机构资金流数据样本"
        output_dir = self.data_root / "fund" / "institutional"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 只取前5只作为样本
        sample_symbols = symbols[:5]

        self.monitor.start_task(task_name, len(sample_symbols))

        for i, symbol in enumerate(sample_symbols, 1):
            try:
                self.monitor.update_progress(i, len(sample_symbols), symbol)

                # 使用stk_holdertrade接口（大股东增减持）
                df = self.tushare_loader.pro.stk_holdertrade(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_institutional.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {symbol}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {symbol} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_stock_fundamental_sample(
        self, symbols: list[str], start_date: str, end_date: str
    ):
        """下载基本面指标数据样本"""
        task_name = "基本面指标数据样本"
        output_dir = self.data_root / "stock" / "fundamental"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 只取前5只作为样本
        sample_symbols = symbols[:5]

        self.monitor.start_task(task_name, len(sample_symbols))

        for i, symbol in enumerate(sample_symbols, 1):
            try:
                self.monitor.update_progress(i, len(sample_symbols), symbol)

                # 使用daily_basic接口
                df = self.tushare_loader.pro.daily_basic(
                    ts_code=symbol, start_date=start_date, end_date=end_date
                )

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_fundamental.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {symbol}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {symbol} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)

    def download_share_capital_sample(self, symbols: list[str]):
        """下载股本结构数据样本"""
        task_name = "股本结构数据样本"
        output_dir = self.data_root / "stock" / "share_capital"
        output_dir.mkdir(parents=True, exist_ok=True)

        # 只取前5只作为样本
        sample_symbols = symbols[:5]

        self.monitor.start_task(task_name, len(sample_symbols))

        for i, symbol in enumerate(sample_symbols, 1):
            try:
                self.monitor.update_progress(i, len(sample_symbols), symbol)

                # 使用share_float接口（流通股本）
                df = self.tushare_loader.pro.share_float(ts_code=symbol)

                if df is not None and not df.empty:
                    file_path = output_dir / f"{symbol}_share_capital.csv"
                    df.to_csv(file_path, index=False, encoding="utf-8")
                    logger.info(f"    ✅ 成功: {len(df)}条记录 -> {file_path.name}")
                    self.monitor.record_success()
                else:
                    logger.warning(f"    ⚠️ 无数据: {symbol}")
                    self.monitor.record_failure()

            except Exception as e:
                logger.error(f"    ❌ 失败: {symbol} - {e}")
                self.monitor.record_failure()

        self.monitor.finish_task(success=True)


def main():
    """主函数"""
    logger.info("\n\n" + "=" * 80)
    logger.info("🚀 开始下载3个月数据样本（用于观察分析）")
    logger.info("=" * 80)
    logger.info("⚙️  频率控制：480次/分钟（TushareLoader全局限制）")
    logger.info("=" * 80 + "\n")

    # 日期范围
    start_date = "20250719"  # 2025-07-19
    end_date = "20251019"  # 2025-10-19

    logger.info(f"📅 日期范围: {start_date} ~ {end_date}")

    # 获取股票列表
    try:
        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager()
        if not spm.is_initialized:
            spm.initialize()

        stock_pool = spm.get_stock_pool(lightweight=True)
        stock_symbols = (
            stock_pool["symbol"].tolist() if not stock_pool.empty else []
        )
        logger.info(f"📊 获取股票列表成功: {len(stock_symbols)} 只\n")

    except Exception as e:
        logger.error(f"❌ 获取股票列表失败: {e}")
        return 1

    # 指数列表
    index_codes = [
        "000001.SH",  # 上证指数
        "399001.SZ",  # 深证成指
        "399006.SZ",  # 创业板指
        "000300.SH",  # 沪深300
        "000905.SH",  # 中证500
        "000852.SH",  # 中证1000
    ]

    # 开始下载
    downloader = DataSampleDownloader()

    try:
        logger.info("\n" + "=" * 80)
        logger.info("📦 准备下载10种数据类型")
        logger.info("=" * 80 + "\n")

        # 1. STOCK - 股票日线数据（样本：前10只）
        downloader.download_stock_daily_sample(stock_symbols, start_date, end_date)

        # 2. INDEX_DAILY - 指数日线数据（全部6个主要指数）
        downloader.download_index_daily_sample(index_codes, start_date, end_date)

        # 3. FUND_DATA - 资金流数据（样本：3个日期）
        downloader.download_fund_flow_sample(start_date, end_date)

        # 4. STOCK_TECHNICAL - 技术指标数据（样本：前5只）
        downloader.download_stock_technical_sample(stock_symbols, start_date, end_date)

        # 5. DRAGON_TIGER_LIST - 龙虎榜数据（样本：3个日期）
        downloader.download_dragon_tiger_sample(start_date, end_date)

        # 6. ENHANCED_MONEY_FLOW - 增强资金流数据（样本：3个日期）
        downloader.download_enhanced_money_flow_sample(start_date, end_date)

        # 7. INSTITUTIONAL_FLOW - 机构资金流数据（样本：前5只）
        downloader.download_institutional_flow_sample(stock_symbols, start_date, end_date)

        # 8. STOCK_FUNDAMENTAL - 基本面指标数据（样本：前5只）
        downloader.download_stock_fundamental_sample(stock_symbols, start_date, end_date)

        # 9. STOCK_BASIC - 股票基本信息（全局单文件）
        downloader.download_stock_basic()

        # 10. SHARE_CAPITAL - 股本结构数据（样本：前5只）
        downloader.download_share_capital_sample(stock_symbols)

        # 显示统计信息
        stats = downloader.monitor.get_stats()
        logger.info("\n\n" + "=" * 80)
        logger.info("📊 下载统计")
        logger.info("=" * 80)
        logger.info(f"总调用次数: {stats['total_calls']}")
        logger.info(f"成功: {stats['success']}")
        logger.info(f"失败: {stats['failure']}")
        logger.info(f"总耗时: {stats['elapsed_seconds']:.2f} 秒")
        logger.info(f"平均每次: {stats['avg_time_per_call']:.3f} 秒")

        logger.info("\n\n" + "=" * 80)
        logger.info("✅ 数据样本下载完成！")
        logger.info("=" * 80)
        logger.info("\n📂 数据保存位置: /app/trad_data/unified/raw/")
        logger.info("\n📋 下一步：观察文件结构，分析数据特点")

        return 0

    except Exception as e:
        logger.error(f"\n❌ 下载失败: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        logger.warning("\n⚠️ 用户中断下载")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ 脚本执行失败: {e}", exc_info=True)
        sys.exit(1)
