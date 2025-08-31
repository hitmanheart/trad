import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import logging

from autogen.autogen_service import AutogenService
from autogen.evaluator import StrategyEvaluator
from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.data.market_data_provider import MarketDataProvider
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def load_search_space(filepath: str) -> dict:
    """从 JSON 文件加载搜索空间。"""
    with open(filepath) as f:
        return json.load(f)


def main():
    """自动策略生成和评估的主流程。"""
    logging.info("开始自动策略生成和评估流程...")

    # 0. 初始化配置和核心组件
    config_manager = ConfigManager()

    # 解决循环依赖：先创建实例，再互相注入
    data_loader = DataLoader(config_manager=config_manager)
    stock_pool_manager = StockPoolManager(config_manager=config_manager)

    data_loader.set_stock_pool_manager(stock_pool_manager)
    stock_pool_manager.set_data_loader(data_loader)

    market_data_provider = MarketDataProvider(data_loader)

    # 1. 获取基础股票池
    logging.info("正在获取基础股票池...")
    try:
        stock_pool_df = stock_pool_manager.get_stock_pool()
        if stock_pool_df.empty:
            logging.error("获取的基础股票池为空，无法继续执行。")
            return
        stock_pool = stock_pool_df["ts_code"].tolist()
        logging.info(f"成功获取 {len(stock_pool)} 支股票到基础股票池。")
    except Exception as e:
        logging.error(f"获取股票池时发生错误: {e}")
        return

    # 2. 初始化组件
    search_space_path = "autogen/search_space.json"
    search_space = load_search_space(search_space_path)

    # 将获取到的股票池注入到搜索空间
    search_space["symbols"]["values"] = stock_pool

    # 假设 BacktestEngine 可以被直接初始化
    backtesting_engine = BacktestEngine()
    evaluator = StrategyEvaluator(backtesting_engine)

    # 初始化 AutogenService
    autogen_service = AutogenService(
        search_space=search_space, evaluator=evaluator, market_data_provider=market_data_provider
    )

    # 3. 运行分区进化
    logging.info("开始运行分区进化...")
    generations = 5  # 定义进化代数
    population_size = 10  # 定义种群大小

    autogen_service.run_evolution(
        generations=generations, population_size=population_size, start_date="2022-01-01", end_date="2023-12-31"
    )

    logging.info("流程结束。")


if __name__ == "__main__":
    main()
