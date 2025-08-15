import logging
import time
import traceback

from data.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_data_source_limits():
    """
    测试三个数据源在2分钟内可以获取的股票数据量
    """
    try:
        # 初始化数据加载器
        logger.info("初始化数据加载器...")
        loader = DataLoader()
        logger.info("数据加载器初始化完成")

        # 测试参数
        symbol = "000001.SH"
        start_date = "2023-01-01"
        end_date = "2023-12-31"
        time_limit = 120  # 2分钟，单位：秒

        # 存储结果
        results = {
            "akshare": {"count": 0, "total_rows": 0},
            "tushare": {"count": 0, "total_rows": 0},
            "baostock": {"count": 0, "total_rows": 0},
        }

        # 开始时间
        start_time = time.time()
        end_time = start_time + time_limit

        logger.info(f"开始测试，时间限制: {time_limit}秒")
        logger.info(f"测试股票: {symbol}")
        logger.info(f"时间范围: {start_date} 至 {end_date}")

        # 测试循环
        while time.time() < end_time:
            current_time = time.time()
            remaining_time = end_time - current_time
            logger.info(f"剩余时间: {remaining_time:.2f}秒")

            # 测试akshare
            if remaining_time > 10:  # 确保有足够时间完成一次请求
                logger.info("测试akshare...")
                try:
                    df = loader.load_stock_data(symbol, start_date, end_date, "akshare")
                    results["akshare"]["count"] += 1
                    results["akshare"]["total_rows"] += len(df)
                    logger.info(f"akshare获取成功: {len(df)}行数据")
                except Exception as e:
                    logger.error(f"akshare测试失败: {e!s}")
                    logger.error(traceback.format_exc())

            # 测试tushare (考虑到每分钟1次的限制)
            if remaining_time > 70 and results["tushare"]["count"] < 2:  # 2分钟最多2次
                logger.info("测试tushare...")
                try:
                    df = loader.load_stock_data(symbol, start_date, end_date, "tushare")
                    results["tushare"]["count"] += 1
                    results["tushare"]["total_rows"] += len(df)
                    logger.info(f"tushare获取成功: {len(df)}行数据")
                except Exception as e:
                    logger.error(f"tushare测试失败: {e!s}")
                    logger.error(traceback.format_exc())

            # 测试baostock
            if remaining_time > 10:  # 确保有足够时间完成一次请求
                logger.info("测试baostock...")
                try:
                    df = loader.load_stock_data(symbol, start_date, end_date, "baostock")
                    results["baostock"]["count"] += 1
                    results["baostock"]["total_rows"] += len(df)
                    logger.info(f"baostock获取成功: {len(df)}行数据")
                except Exception as e:
                    logger.error(f"baostock测试失败: {e!s}")
                    logger.error(traceback.format_exc())

            # 短暂休眠，避免过于频繁请求
            logger.info("休眠5秒...")
            time.sleep(5)

        # 输出结果
        logger.info("\n测试结果汇总:")
        for source, data in results.items():
            logger.info(f"{source}:")
            logger.info(f"  请求次数: {data['count']}")
            logger.info(f"  总数据行数: {data['total_rows']}")
            if data["count"] > 0:
                logger.info(f"  平均每次请求行数: {data['total_rows'] / data['count']:.2f}")
    except Exception as e:
        logger.error(f"测试过程中发生未捕获异常: {e!s}")
        logger.error(traceback.format_exc())


if __name__ == "__main__":
    logger.info("启动测试脚本...")
    test_data_source_limits()
    logger.info("测试脚本执行完毕")
