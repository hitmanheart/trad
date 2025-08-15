import logging
import time

import matplotlib.pyplot as plt
import seaborn as sns

from data.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class PerformanceBenchmark:
    """系统性能基准测试"""

    def __init__(self):
        self.loader = DataLoader()
        self.results = {}

    def benchmark_data_loading(self, symbol: str, start_date: str, end_date: str, source: str = "tushare") -> float:
        """测试数据加载性能

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源

        Returns:
            加载时间(秒)
        """
        logger.info(f"Benchmarking data loading for {symbol} from {start_date} to {end_date} using {source}")
        start_time = time.time()
        df = self.loader.load_stock_data(symbol, start_date, end_date, source)
        end_time = time.time()
        load_time = end_time - start_time

        # 检查数据是否为空
        if df is None or df.empty:
            logger.info(f"Data loading completed in {load_time:.4f} seconds, loaded 0 rows (no data available)")
        else:
            logger.info(f"Data loading completed in {load_time:.4f} seconds, loaded {len(df)} rows")
        return load_time

    def benchmark_multiple_symbols(
        self, symbols: list, start_date: str, end_date: str, source: str = "tushare"
    ) -> dict:
        """测试多个股票的数据加载性能

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源

        Returns:
            各股票加载时间字典
        """
        results = {}
        for symbol in symbols:
            results[symbol] = self.benchmark_data_loading(symbol, start_date, end_date, source)
        return results

    def benchmark_index_loading(self, index_code: str, start_date: str, end_date: str) -> float:
        """测试指数数据加载性能

        Args:
            index_code: 指数代码
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            加载时间(秒)
        """
        logger.info(f"Benchmarking index loading for {index_code} from {start_date} to {end_date}")
        start_time = time.time()
        df = self.loader.load_index_data(index_code, start_date, end_date)
        end_time = time.time()
        load_time = end_time - start_time

        # 检查数据是否为空
        if df is None or df.empty:
            logger.info(f"Index loading completed in {load_time:.4f} seconds, loaded 0 rows (no data available)")
        else:
            logger.info(f"Index loading completed in {load_time:.4f} seconds, loaded {len(df)} rows")
        return load_time

    def benchmark_financial_data_loading(self, symbol: str, report_type: str = "annual") -> float:
        """测试财务数据加载性能

        Args:
            symbol: 股票代码
            report_type: 报告类型

        Returns:
            加载时间(秒)
        """
        logger.info(f"Benchmarking financial data loading for {symbol}, report type: {report_type}")
        start_time = time.time()
        df = self.loader.load_financial_report(symbol, report_type)
        end_time = time.time()
        load_time = end_time - start_time

        # 检查数据是否为空
        if df is None or df.empty:
            logger.info(
                f"Financial data loading completed in {load_time:.4f} seconds, loaded 0 rows (no data available)"
            )
        else:
            logger.info(f"Financial data loading completed in {load_time:.4f} seconds, loaded {len(df)} rows")
        return load_time

    def run_benchmark(self):
        """运行完整的基准测试"""
        logger.info("Starting performance benchmark")

        # 测试单只股票数据加载
        self.results["single_stock"] = self.benchmark_data_loading("000001.SZ", "2020-01-01", "2023-12-31")

        # 测试多只股票数据加载
        symbols = ["000001.SZ", "600000.SH", "000063.SZ", "000066.SZ", "600036.SH"]
        self.results["multiple_stocks"] = self.benchmark_multiple_symbols(symbols, "2020-01-01", "2023-12-31")

        # 测试指数数据加载
        self.results["index"] = self.benchmark_index_loading("000001", "2020-01-01", "2023-12-31")

        # 测试财务数据加载
        self.results["financial"] = self.benchmark_financial_data_loading("000001.SZ")

        logger.info("Performance benchmark completed")
        self.print_results()
        self.visualize_results()

    def print_results(self):
        """打印基准测试结果"""
        logger.info("===== Performance Benchmark Results =====")
        logger.info(f"Single stock data loading time: {self.results['single_stock']:.4f} seconds")

        logger.info("Multiple stocks data loading times:")
        for symbol, time_taken in self.results["multiple_stocks"].items():
            logger.info(f"  {symbol}: {time_taken:.4f} seconds")

        logger.info(f"Index data loading time: {self.results['index']:.4f} seconds")
        logger.info(f"Financial data loading time: {self.results['financial']:.4f} seconds")

    def visualize_results(self):
        """可视化基准测试结果"""
        try:
            # 可视化多只股票加载时间
            plt.figure(figsize=(10, 6))
            sns.barplot(
                x=list(self.results["multiple_stocks"].keys()), y=list(self.results["multiple_stocks"].values())
            )
            plt.title("Data Loading Time for Multiple Stocks")
            plt.xlabel("Stock Symbol")
            plt.ylabel("Time (seconds)")
            plt.savefig("stock_loading_times.png")
            logger.info("Visualization saved as stock_loading_times.png")

            # 可视化不同类型数据加载时间
            data_types = ["single_stock", "index", "financial"]
            times = [self.results[dt] for dt in data_types]
            data_type_names = ["Single Stock", "Index", "Financial Data"]

            plt.figure(figsize=(10, 6))
            sns.barplot(x=data_type_names, y=times)
            plt.title("Data Loading Time by Data Type")
            plt.xlabel("Data Type")
            plt.ylabel("Time (seconds)")
            plt.savefig("data_type_loading_times.png")
            logger.info("Visualization saved as data_type_loading_times.png")
        except Exception as e:
            logger.error(f"Failed to generate visualizations: {e}")


if __name__ == "__main__":
    benchmark = PerformanceBenchmark()
    benchmark.run_benchmark()
