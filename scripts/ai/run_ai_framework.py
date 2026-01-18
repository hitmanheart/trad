#!/usr/bin/env python3
"""AI 框架主程序
该脚本负责设置和运行整个AI策略框架，包括：
1.  加载配置和市场数据。
2.  构建用于训练的交易环境 (TradingEnv)。
3.  实现遗传算法的策略构建和验证。
4.  运行并进化 AI 框架 (AIEvolutionaryFramework)，该框架使用
    (EvolutionaryOptimizer) 来寻找最优的交易策略。
"""

from optim.evolutionary_optimizer import EvolutionaryOptimizer

from backtest.engine.backtest_engine import BacktestEngine
from config import get_config_value, get_raw_config_data
from strategies.ai_traders.genetic_trader import GeneticOptimizer
from strategies.ai_traders.trader_stable import TradingEnv
from strategies.hyperparameter_optimizer import HyperparameterOptimizer
from zcore.evaluation.ssot_evaluator import SSOTEvaluator
from zinfra.logging.log_config import get_logger
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework

# 初始化日志
logger = get_logger("AIRunner")


def main():
    """主函数，用于设置和运行AI框架"""
    logger.info("🚀 开始运行 AI 框架...")

    try:
        # 1. 初始化配置管理器
        logger.info("🔧 加载配置...")
        config = get_raw_config_data()

        # 2. 加载数据
        logger.info("📈 加载数据...")
        # 本程序使用本地数据源加载数据
        data_loader = get_unified_data_manager_factory().get_instance(source="local").get_loader()
        market_data = data_loader.load_all_historical_data()
        if market_data.empty:
            logger.error("❌ 未加载任何市场数据，无法继续。请检查数据源配置。")
            return
        logger.info(f"✅ 数据加载完成，共 {len(market_data)} 条记录。")

        # 3. 实现核心组件
        logger.info("🧠 初始化核心组件...")
        ssot_evaluator = SSOTEvaluator(config)

        # 环境构建函数
        def env_creator(data_slice):
            return TradingEnv(data=data_slice)

        # 构建一个临时环境以获取 state_size 和 action_size
        temp_env = env_creator(market_data.iloc[:2])  # 使用少量数据进行初始化
        state_size = temp_env.observation_space.shape[0]
        action_size = temp_env.action_space.n

        # 策略构建函数
        def strategy_creator(params):
            return GeneticOptimizer(state_size, action_size, params)

        # 定义参数空间
        param_space = {
            "layer_sizes": [32, 64, 128],
            "mutation_rate": (0.01, 0.2),
            "crossover_rate": (0.6, 0.9),
        }

        # 4. 实现进化优化器
        logger.info("🧬 初始化进化优化器...")
        optimizer = EvolutionaryOptimizer(
            param_space=param_space,
            strategy_creator=strategy_creator,
            env_creator=env_creator,
            evaluator=ssot_evaluator,
            population_size=int(get_config_value("ai_framework.population_size", 50)),
            generations=int(get_config_value("ai_framework.generations", 20)),
        )

        # 5. 实现AI框架
        logger.info("🧠 初始化AI核心组件...")
        backtest_engine = BacktestEngine(config)
        hyperparameter_optimizer = HyperparameterOptimizer(
            strategy_creator=strategy_creator,
            env_creator=env_creator,
            n_trials=int(get_config_value("ai_framework.n_trials", 100)),
        )
        ai_framework = AIEvolutionaryFramework(
            backtest_engine=backtest_engine,
            evaluator=ssot_evaluator,
            hyperparameter_optimizer=hyperparameter_optimizer,
            evolutionary_optimizer=optimizer,
        )

        # 6. 运行进化周期
        logger.info("🌱 开始进化周期...")
        ai_framework.run_evolutionary_cycle()
        logger.info("✅ 进化周期已完成。")

    except Exception as e:
        logger.error(f"❌ 在进化周期中发生错误: {e}", exc_info=True)


if __name__ == "__main__":
    main()
