import json
import logging
import os

from backtest.engine.backtest_engine import BacktestEngine
from config.config_manager import ConfigManager
from core.evaluation.ssot_evaluator import SSOTEvaluator
from core.logging.log_config import get_logger
from data.loader.data_loader import DataLoader
from data.loader.data_source_manager import DataSourceManager
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.ai_traders.genetic_trader import GeneticTrader
from strategies.ai_traders.trader_stable import TradingEnv
from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer, RewardMechanism
from strategies.hyperparameter_optimizer import HyperparameterOptimizer

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler("ai_framework.log"), logging.StreamHandler()],
)

logger = get_logger(__name__)


def main():
    """主函数，用于设置和运行AI进化框架"""
    logger.info("Setting up AI Evolutionary Framework...")

    # 1. 配置ConfigManager
    cm = ConfigManager.get_instance()
    # 使用容器内的绝对路径确保文件被找到
    cm.update_config_from_file("/app/config/test_config.json")

    # 2. 实例化数据加载器并加载数据
    # 2. 实例化数据加载器并加载数据
    dsm = DataSourceManager.get_instance(config_manager=cm)
    data_loader = DataLoader.get_instance(config_manager=cm, data_cache=dsm.data_cache)
    # 从 test_config.json 获取数据配置
    strategy_config = cm.get_config().get("TestStrategy")
    if not strategy_config:
        logger.error("Failed to load 'TestStrategy' configuration. Aborting.")
        return

    data_source_config = strategy_config["data_source"]
    symbol = data_source_config["symbols"][0]
    start_date = data_source_config["start_date"]
    end_date = data_source_config["end_date"]
    data = data_loader.load_stock_data(
        symbol=symbol, start_date=start_date, end_date=end_date, data_config=data_source_config
    )

    # 3. 实例化核心组件
    backtest_engine = BacktestEngine(config_manager=cm)
    reward_mechanism = RewardMechanism()
    evaluator = SSOTEvaluator(reward_mechanism=reward_mechanism)
    results_path = "g:/gp/trad/temp_results"
    os.makedirs(results_path, exist_ok=True)
    hyperparameter_optimizer = HyperparameterOptimizer(
        backtest_engine=backtest_engine, evaluator=evaluator, results_path=results_path
    )

    # 为 EvolutionaryOptimizer 创建 env_creator 和 strategy_creator
    def env_creator(data_slice):
        return TradingEnv(data=data_slice)

    # 创建一个临时环境以获取 state_size 和 action_size
    temp_env = env_creator(data)
    state_size = temp_env.observation_space.shape[0] * temp_env.observation_space.shape[1]
    action_size = temp_env.action_space.n

    def strategy_creator(params):
        # params from param_space will be passed here
        return GeneticTrader(state_size=state_size, action_size=action_size, config=params)

    param_space = {"learning_rate": [0.001, 0.01], "batch_size": [32, 64]}

    evolutionary_optimizer = EvolutionaryOptimizer(
        env_creator=env_creator, strategy_creator=strategy_creator, param_space=param_space, n_jobs=1
    )

    # 4. 实例化AI进化框架
    ai_framework = AIEvolutionaryFramework(
        backtest_engine=backtest_engine,
        evaluator=evaluator,
        hyperparameter_optimizer=hyperparameter_optimizer,
        evolutionary_optimizer=evolutionary_optimizer,
    )

    # 5. 运行进化周期
    logger.info("Starting evolutionary cycle...")
    try:
        report = ai_framework.run_evolutionary_cycle(strategy_config_name="TestStrategy", hpo_config_name="TestHPO")
        logger.info("Evolutionary cycle finished successfully.")
        logger.info(f"Final Report: {json.dumps(report, indent=4)}")

    except Exception:
        logger.error("An error occurred during the evolutionary cycle.", exc_info=True)


if __name__ == "__main__":
    # 确保配置目录存在
    os.makedirs("g:/gp/trad/config", exist_ok=True)
    main()
