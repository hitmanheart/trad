#!/usr/bin/env python3
"""
自动策略生成和评估主程序
"""

import json
import logging
from pathlib import Path

from backtest.engine.backtest_engine import BacktestEngine
from zservices.autogen.evaluator import StrategyEvaluator
from zservices.autogen.generator import StrategyGenerator

from trad_data.stock_pool_manager import StockPoolManager
from zinfra.persistence.market_data_provider import MarketDataProvider
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
from zservices.autogen.autogen_service import AutogenService
from zservices.autogen.monitor import StrategyEvolutionMonitor
from zservices.autogen.search_space import get_default_search_space


def load_config(config_path: str = "config/autogen_config.json") -> dict:
    """加载配置文件"""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    """自动策略生成和评估的主流程序"""
    logging.debug("main函数开始执行")
    logging.info("开始自动生成和评估流程...")
    # 0. 初始化配置和核心组件
    from config.unified_config_v2 import _unified_config_manager

    config_manager = _unified_config_manager
    # 解决循环依赖 先创建实例再相互注入
    data_loader = (
        get_unified_data_manager_factory().get_instance(source="local").get_loader()
    )  # 使用本地数据
    stock_pool_manager = StockPoolManager(config_manager=config_manager)
    # 需要将data_loader注入到stock_pool_manager
    stock_pool_manager.set_data_loader(data_loader)
    # 初始化市场数据提供器(虽然使用,但保留代码完整性)
    MarketDataProvider(data_loader)
    # 1. 获取股票池数据
    logging.debug("开始获取基础数据")
    logging.info("正在获取股票池数据.")
    try:
        stock_pool_df = stock_pool_manager.get_stock_pool()
        if stock_pool_df.empty:
            logging.error("获取基础数据池为空，无法继续")
            return
        stock_pool = stock_pool_df["symbol"].tolist()
        logging.info(f"成功获取 {len(stock_pool)} 只股票到股票池中")
    except Exception as e:
        logging.error(f"获取数据池时发生错误: {e}")
        return
    # 2. 初始化组
    # 使用默认搜索空间 因为JSON格式与StrategySearchSpace不兼容
    search_space = get_default_search_space()
    logging.info(f"使用默认搜索空间 包含{len(search_space.entry_signals)} 入场信号")
    # 初始化各组件
    backtesting_engine = BacktestEngine()
    # 定义适应度权重配置
    fitness_weights = {
        "stable": {
            "total_return": 0.3,
            "sharpe_ratio": 0.4,
            "max_drawdown": -0.3,
            "novelty_score": 0.1,
        },
        "trend": {
            "total_return": 0.5,
            "sharpe_ratio": 0.2,
            "max_drawdown": -0.2,
            "novelty_score": 0.1,
        },
        "opportunistic": {
            "total_return": 0.4,
            "sharpe_ratio": 0.3,
            "max_drawdown": -0.2,
            "novelty_score": 0.1,
        },
        "explorer": {
            "total_return": 0.2,
            "sharpe_ratio": 0.2,
            "max_drawdown": -0.1,
            "novelty_score": 0.5,
        },
    }
    # 初始化组
    logging.debug("fitness_weights keys=%s", list(fitness_weights.keys()))
    # 使用真实股票池注入 symbols，避免 Generator 默认使用演示 tickers 造成假能力。
    generator = StrategyGenerator(search_space, symbols=stock_pool)
    evaluator = StrategyEvaluator(backtesting_engine, fitness_weights)
    from zservices.autogen.persistence import MongoPersistenceAdapter

    persistence = MongoPersistenceAdapter()
    monitor = StrategyEvolutionMonitor()
    # 初始化AutogenService
    autogen_service = AutogenService(
        generator=generator, evaluator=evaluator, persistence=persistence, monitor=monitor
    )
    # 3. 运行区域进化
    logging.info("开始运行分区域进化...")
    generations = 5  # 定义进化代数
    population_size = 10  # 定义种群大小
    autogen_service.run_evolution(
        generations=generations,
        population_size=population_size,
        top_k=3,  # 保留3个最佳策略
        crossover_rate=0.7,
        mutation_rate=0.1,
    )
    logging.info("流程结束")


if __name__ == "__main__":
    main()
