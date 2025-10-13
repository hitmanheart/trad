import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import json
import logging

from zinfra.data.market_data_provider import MarketDataProvider

from autogen.autogen_service import AutogenService
from autogen.evaluator import StrategyEvaluator
from autogen.generator import StrategyGenerator
from autogen.monitor import StrategyEvolutionMonitor
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter
from backtest.engine.backtest_engine import BacktestEngine
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def load_search_space(filepath: str) -> dict:
    """从 JSON 文件加载搜索空间。"""
    with open(filepath) as f:
        return json.load(f)


def main():
    """自动策略生成和评估的主流程。"""
    print("DEBUG: main函数开始执行")
    logging.info("开始自动策略生成和评估流程...")
    # 0. 初始化配置和核心组件
    from config.unified_config import UnifiedConfigManager
    config_manager = UnifiedConfigManager()
    # 解决循环依赖：先创建实例，再互相注入
    data_loader = (
        get_unified_data_manager_factory()
        .get_instance(source="local")
        .get_loader()
    )  # 使用本地数据源
    stock_pool_manager = StockPoolManager(config_manager=config_manager)
    # 只需要将data_loader注入到stock_pool_manager中
    stock_pool_manager.set_data_loader(data_loader)
    # 初始化市场数据提供者（虽然未使用，但保持代码完整性）
    MarketDataProvider(data_loader)

    # 1. 获取基础股票池
    print("DEBUG: 开始获取基础股票池")
    logging.info("正在获取基础股票池...")
    try:
        stock_pool_df = stock_pool_manager.get_stock_pool()
        if stock_pool_df.empty:
            logging.error("获取的基础股票池为空，无法继续执行。")
            return
        stock_pool = stock_pool_df["symbol"].tolist()
        logging.info(f"成功获取 {len(stock_pool)} 支股票到基础股票池。")
    except Exception as e:
        logging.exception(f"获取股票池时发生错误: {e}")
        return

    # 2. 初始化组件
    # 使用默认搜索空间，因为JSON格式与StrategySearchSpace不兼容
    from autogen.search_space import get_default_search_space
    search_space = get_default_search_space()
    logging.info(f"使用默认搜索空间，包含 {len(search_space.entry_signals)} 个入场信号指标")

    # 初始化各个组件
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

    # 创建所需的组件
    print(f"DEBUG: run_autogen.py fitness_weights keys: {list(fitness_weights.keys())}")
    generator = StrategyGenerator(search_space)
    evaluator = StrategyEvaluator(backtesting_engine, fitness_weights)
    persistence = MongoPersistenceAdapter()
    monitor = StrategyEvolutionMonitor()

    # 初始化 AutogenService
    autogen_service = AutogenService(
        generator=generator,
        evaluator=evaluator,
        persistence=persistence,
        monitor=monitor,
    )

    # 3. 运行分区进化
    logging.info("开始运行分区进化...")
    generations = 5  # 定义进化代数
    population_size = 10  # 定义种群大小
    autogen_service.run_evolution(
        generations=generations,
        population_size=population_size,
        top_k=3,  # 保留前3个最佳策略
        crossover_rate=0.7,
        mutation_rate=0.1,
    )
    logging.info("流程结束。")


if __name__ == "__main__":
    main()

