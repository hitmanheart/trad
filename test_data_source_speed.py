import logging
import time

from datetime import datetime, timedelta

import pandas as pd

from data.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class DataSourceSpeedTester:
    def __init__(self):
        self.data_loader = DataLoader()
        # 测试股票列表（可以从配置文件加载）
        self.test_stocks = [
            "000001.SZ",
            "000002.SZ",
            "000004.SZ",
            "000005.SZ",
            "000006.SZ",
            "000007.SZ",
            "000008.SZ",
            "000009.SZ",
            "000010.SZ",
            "000011.SZ",
            "600000.SH",
            "600004.SH",
            "600006.SH",
            "600007.SH",
            "600008.SH",
            "600009.SH",
            "600010.SH",
            "600011.SH",
            "600012.SH",
            "600015.SH",
        ]
        # 测试时间范围（最近一年）
        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
        self.time_range = (start_date, end_date)
        # 测试时长（2分钟）
        self.test_duration = 120  # 秒

    def test_single_source(self, source: str) -> dict:
        """
        测试单个数据源的速度
        :param source: 数据源名称
        :return: 测试结果字典
        """
        result = {
            "source": source,
            "total_stocks": len(self.test_stocks),
            "successful_stocks": 0,
            "failed_stocks": 0,
            "total_records": 0,
            "average_records_per_stock": 0,
            "total_time": 0,
            "average_time_per_stock": 0,
            "start_time": datetime.now(),
            "end_time": None,
            "failed_symbols": [],
        }

        logger.info(f"Starting speed test for {source}...")
        start_time = time.time()

        for symbol in self.test_stocks:
            # 检查是否超出测试时间
            if time.time() - start_time > self.test_duration:
                logger.info(f"Test duration exceeded for {source}. Stopping test.")
                break

            try:
                logger.info(f"Testing {source} for stock {symbol}...")
                stock_start_time = time.time()
                df = self.data_loader.load_stock_data(
                    symbol=symbol, start_date=self.time_range[0], end_date=self.time_range[1], source=source
                )
                stock_end_time = time.time()
                stock_time = stock_end_time - stock_start_time

                result["total_time"] += stock_time
                result["successful_stocks"] += 1
                result["total_records"] += len(df)

                logger.info(
                    f"Successfully loaded {len(df)} records for {symbol} from {source} in {stock_time:.2f} seconds"
                )
            except Exception as e:
                result["failed_stocks"] += 1
                result["failed_symbols"].append(symbol)
                logger.error(f"Failed to load data for {symbol} from {source}: {e}")

        result["end_time"] = datetime.now()
        result["total_time"] = time.time() - start_time

        if result["successful_stocks"] > 0:
            result["average_time_per_stock"] = result["total_time"] / result["successful_stocks"]
            result["average_records_per_stock"] = result["total_records"] / result["successful_stocks"]

        logger.info(f"Speed test for {source} completed in {result['total_time']:.2f} seconds")
        logger.info(
            f"Results: {result['successful_stocks']} successful, {result['failed_stocks']} failed, {result['total_records']} total records"
        )

        return result

    def test_all_sources(self) -> dict:
        """
        测试所有数据源的速度
        :return: 所有数据源的测试结果字典
        """
        sources = ["akshare", "tushare", "baostock"]
        results = {}

        for source in sources:
            results[source] = self.test_single_source(source)
            # 短暂休息，避免连续请求导致API限制
            time.sleep(5)

        return results

    def generate_report(self, results: dict) -> None:
        """
        生成测试报告
        :param results: 测试结果字典
        """
        logger.info("\n===== Data Source Speed Test Report =====")
        logger.info(f"Test date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Test duration per source: {self.test_duration} seconds")
        logger.info(f"Test stocks: {len(self.test_stocks)}")
        logger.info(f"Time range: {self.time_range[0]} to {self.time_range[1]}\n")

        # 创建报告DataFrame
        report_data = []
        for source, result in results.items():
            report_data.append(
                {
                    "Source": source,
                    "Successful Stocks": result["successful_stocks"],
                    "Failed Stocks": result["failed_stocks"],
                    "Total Records": result["total_records"],
                    "Avg. Records per Stock": round(result["average_records_per_stock"], 2),
                    "Total Time (s)": round(result["total_time"], 2),
                    "Avg. Time per Stock (s)": round(result["average_time_per_stock"], 2),
                    "Records per Second": (
                        round(result["total_records"] / result["total_time"], 2) if result["total_time"] > 0 else 0
                    ),
                }
            )

        report_df = pd.DataFrame(report_data)
        logger.info("\n" + report_df.to_string(index=False))

        # 找出最快的数据源
        fastest_source = max(
            results.items(), key=lambda x: x[1]["total_records"] / x[1]["total_time"] if x[1]["total_time"] > 0 else 0
        )[0]
        logger.info(f"\nFastest data source based on records per second: {fastest_source}")

        # 记录失败的股票
        for source, result in results.items():
            if result["failed_stocks"] > 0:
                logger.info(f"\nFailed stocks for {source}: {', '.join(result['failed_symbols'])}")

        logger.info("\n=========================================")


if __name__ == "__main__":
    tester = DataSourceSpeedTester()
    results = tester.test_all_sources()
    tester.generate_report(results)
