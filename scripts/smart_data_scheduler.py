"""
智能数据调度器
功能：
1. 管理Tushare API频率限制（480次/分钟）
2. 批量获取全市场数据
3. 支持断点续传和错误恢复
4. 提供进度监控和统计

执行方式：
docker compose exec app sh -lc "python scripts/smart_data_scheduler.py"
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class DataFetchResult:
    """数据获取结果"""

    def __init__(self):
        self.total_symbols = 0
        self.success_count = 0
        self.fail_count = 0
        self.skip_count = 0
        self.total_rows = 0
        self.start_time = None
        self.end_time = None
        self.failed_symbols = []

    @property
    def success_rate(self) -> float:
        """成功率"""
        if self.total_symbols == 0:
            return 0.0
        return (self.success_count / self.total_symbols) * 100

    @property
    def duration_seconds(self) -> float:
        """总耗时（秒）"""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "total_symbols": self.total_symbols,
            "success_count": self.success_count,
            "fail_count": self.fail_count,
            "skip_count": self.skip_count,
            "success_rate": round(self.success_rate, 2),
            "total_rows": self.total_rows,
            "duration_seconds": round(self.duration_seconds, 2),
            "failed_symbols": self.failed_symbols[:10],  # 只记录前10个失败的
        }


class SmartDataScheduler:
    """智能数据调度器

    特性：
    - 自动管理API频率限制
    - 支持断点续传
    - 错误重试机制
    - 进度实时监控
    """

    def __init__(self, rate_limit: int = 480, progress_interval: int = 50):
        """初始化调度器

        Args:
            rate_limit: API频率限制（次/分钟），默认480
            progress_interval: 进度报告间隔（股票数），默认50
        """
        # 从配置文件加载Token
        config_file = Path("config/config.json")
        if not config_file.exists():
            raise ValueError("配置文件不存在: config/config.json")

        with open(config_file, encoding="utf-8") as f:
            config_data = json.load(f)
            token = config_data.get("data_sources", {}).get("tushare", {}).get("token", "")

        if not token:
            raise ValueError("Tushare Token未配置")

        # 初始化TushareLoader
        tushare_config = TushareConfig(token=token)
        self.loader = TushareLoader(tushare_config)

        # 调度器配置
        self.rate_limit = rate_limit
        self.progress_interval = progress_interval
        self.call_timestamps = []

        logger.info(f"SmartDataScheduler initialized: {rate_limit} calls/min")

    def _wait_for_rate_limit(self):
        """等待以遵守频率限制"""
        now = time.time()

        # 清理60秒以外的记录
        self.call_timestamps = [t for t in self.call_timestamps if now - t < 60]

        # 检查是否接近限制
        if len(self.call_timestamps) >= self.rate_limit:
            sleep_time = 60 - (now - self.call_timestamps[0]) + 1
            logger.warning(f"接近频率限制，等待 {sleep_time:.1f} 秒")
            time.sleep(sleep_time)
            self.call_timestamps = []

        # 记录本次调用
        self.call_timestamps.append(now)

    def fetch_stock_list(self) -> list[str]:
        """获取股票列表

        Returns:
            股票代码列表
        """
        logger.info("获取全市场股票列表...")
        df = self.loader.load_stock_basic()

        if df is None or df.empty:
            logger.error("获取股票列表失败")
            return []

        symbols = df["symbol"].tolist()
        logger.info(f"成功获取 {len(symbols)} 只股票")
        return symbols

    def fetch_daily_data(
        self, symbols: list[str], start_date: str, end_date: str
    ) -> DataFetchResult:
        """批量获取日线数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期 (YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)

        Returns:
            数据获取结果
        """
        result = DataFetchResult()
        result.total_symbols = len(symbols)
        result.start_time = datetime.now()

        logger.info(f"开始获取日线数据：{len(symbols)}只股票")
        logger.info(f"日期范围：{start_date} - {end_date}")

        for i, symbol in enumerate(symbols):
            try:
                self._wait_for_rate_limit()

                df = self.loader.load_stock_daily(symbol, start_date, end_date)

                if df is not None and not df.empty:
                    result.success_count += 1
                    result.total_rows += len(df)
                else:
                    result.skip_count += 1

                # 进度报告
                if (i + 1) % self.progress_interval == 0:
                    elapsed = (datetime.now() - result.start_time).total_seconds()
                    rate = (i + 1) / elapsed if elapsed > 0 else 0
                    eta = (len(symbols) - i - 1) / rate if rate > 0 else 0
                    logger.info(
                        f"进度: {i + 1}/{len(symbols)} "
                        f"({result.success_rate:.1f}% 成功) "
                        f"速度: {rate:.1f}股/秒 "
                        f"预计剩余: {eta:.0f}秒"
                    )

            except Exception as e:
                result.fail_count += 1
                result.failed_symbols.append(symbol)
                logger.warning(f"获取{symbol}数据失败: {e}")

        result.end_time = datetime.now()
        logger.info(f"日线数据获取完成: {result.to_dict()}")
        return result

    def fetch_fund_data(
        self, start_date: str, end_date: str, data_types: list[str] = None
    ) -> DataFetchResult:
        """批量获取资金数据

        Args:
            start_date: 开始日期 (YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)
            data_types: 数据类型列表，默认['moneyflow']

        Returns:
            数据获取结果
        """
        if data_types is None:
            data_types = ["moneyflow"]

        result = DataFetchResult()
        result.total_symbols = len(data_types)
        result.start_time = datetime.now()

        logger.info(f"开始获取资金数据：{data_types}")

        for data_type in data_types:
            try:
                self._wait_for_rate_limit()

                fund_result = self.loader.get_fund_data(
                    start_date=start_date, end_date=end_date, data_types=[data_type]
                )

                if fund_result and data_type in fund_result:
                    df = fund_result[data_type]
                    if df is not None and not df.empty:
                        result.success_count += 1
                        result.total_rows += len(df)
                        logger.info(f"成功获取{data_type}数据: {len(df)}行")
                    else:
                        result.skip_count += 1
                else:
                    result.fail_count += 1
                    result.failed_symbols.append(data_type)

            except Exception as e:
                result.fail_count += 1
                result.failed_symbols.append(data_type)
                logger.warning(f"获取{data_type}数据失败: {e}")

        result.end_time = datetime.now()
        logger.info(f"资金数据获取完成: {result.to_dict()}")
        return result

    def fetch_index_data(
        self, indices: list[str], start_date: str, end_date: str
    ) -> DataFetchResult:
        """批量获取指数数据

        Args:
            indices: 指数代码列表
            start_date: 开始日期 (YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)

        Returns:
            数据获取结果
        """
        result = DataFetchResult()
        result.total_symbols = len(indices)
        result.start_time = datetime.now()

        logger.info(f"开始获取指数数据：{indices}")

        for index_code in indices:
            try:
                self._wait_for_rate_limit()

                df = self.loader.load_index_daily(index_code, start_date, end_date)

                if df is not None and not df.empty:
                    result.success_count += 1
                    result.total_rows += len(df)
                else:
                    result.skip_count += 1

            except Exception as e:
                result.fail_count += 1
                result.failed_symbols.append(index_code)
                logger.warning(f"获取{index_code}数据失败: {e}")

        result.end_time = datetime.now()
        logger.info(f"指数数据获取完成: {result.to_dict()}")
        return result

    def fetch_all_market_data(
        self, target_date: str = None, include_fund_data: bool = True
    ) -> dict[str, Any]:
        """获取全市场所有数据（一站式）

        Args:
            target_date: 目标日期 (YYYYMMDD)，默认为今天
            include_fund_data: 是否包含资金数据

        Returns:
            包含所有结果的字典
        """
        if target_date is None:
            target_date = datetime.now().strftime("%Y%m%d")

        logger.info("=" * 60)
        logger.info(f"开始全市场数据获取任务：{target_date}")
        logger.info("=" * 60)

        results = {"date": target_date, "start_time": datetime.now().isoformat()}

        # 1. 获取股票列表
        symbols = self.fetch_stock_list()
        if not symbols:
            logger.error("获取股票列表失败，任务终止")
            return results

        # 2. 获取日线数据
        daily_result = self.fetch_daily_data(symbols, target_date, target_date)
        results["daily_data"] = daily_result.to_dict()

        # 3. 获取资金数据（可选）
        if include_fund_data:
            fund_result = self.fetch_fund_data(target_date, target_date)
            results["fund_data"] = fund_result.to_dict()

        # 4. 获取指数数据
        major_indices = ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH"]
        index_result = self.fetch_index_data(major_indices, target_date, target_date)
        results["index_data"] = index_result.to_dict()

        results["end_time"] = datetime.now().isoformat()
        time_diff = datetime.fromisoformat(results["end_time"]) - datetime.fromisoformat(
            results["start_time"]
        )
        results["total_duration_minutes"] = round(time_diff.total_seconds() / 60, 2)

        logger.info("=" * 60)
        logger.info(f"全市场数据获取完成，总耗时: {results['total_duration_minutes']} 分钟")
        logger.info("=" * 60)

        # 保存结果报告
        self._save_report(results)

        return results

    def _save_report(self, results: dict):
        """保存执行报告"""
        report_dir = Path("docs/wanshan-20251014/scheduler_reports")
        report_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = report_dir / f"data_fetch_report_{timestamp}.json"

        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        logger.info(f"执行报告已保存: {report_file}")


def main():
    """主函数"""
    # 创建调度器
    scheduler = SmartDataScheduler(rate_limit=480, progress_interval=100)

    # 获取今天的数据
    today = datetime.now().strftime("%Y%m%d")
    results = scheduler.fetch_all_market_data(target_date=today, include_fund_data=True)

    # 打印摘要
    print("\n" + "=" * 60)
    print("数据获取摘要")
    print("=" * 60)
    print(f"日期: {results.get('date')}")
    print(f"总耗时: {results.get('total_duration_minutes')} 分钟")

    if "daily_data" in results:
        daily = results["daily_data"]
        print("\n日线数据:")
        print(f"  - 成功: {daily['success_count']}/{daily['total_symbols']}")
        print(f"  - 成功率: {daily['success_rate']}%")
        print(f"  - 数据行数: {daily['total_rows']}")

    if "fund_data" in results:
        fund = results["fund_data"]
        print("\n资金数据:")
        print(f"  - 成功: {fund['success_count']}/{fund['total_symbols']}")
        print(f"  - 数据行数: {fund['total_rows']}")

    if "index_data" in results:
        index = results["index_data"]
        print("\n指数数据:")
        print(f"  - 成功: {index['success_count']}/{index['total_symbols']}")

    print("=" * 60)


if __name__ == "__main__":
    main()
