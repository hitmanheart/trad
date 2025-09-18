#!/usr/bin/env python3
"""
AI 进化框架主运行脚本

该脚本负责设置和执行整个AI策略的进化流程，包括：
1.  加载配置和市场数据。
2.  创建用于回测和训练的交易环境 (TradingEnv)。
3.  定义遗传算法的参数空间和策略创建逻辑。
4.  实例化并运行 AI 进化框架 (AIEvolutionaryFramework)，该框架使用进化优化器
    (EvolutionaryOptimizer) 来寻找最优的交易策略。
"""

from optim.evolutionary_optimizer import EvolutionaryOptimizer

from backtest.engine.backtest_engine import BacktestEngine
from config import get_config
from core.data_manager_factory import get_loader
from core.evaluation.ssot_evaluator import SSOTEvaluator
from core.logging.log_config import get_logger
from strategies.ai_traders.ai_evolutionary_framework import AIEvolutionaryFramework
from strategies.ai_traders.genetic_trader import GeneticTrader
from strategies.ai_traders.trader_stable import TradingEnv
from strategies.hyperparameter_optimizer import HyperparameterOptimizer

# 初始化日志
logger = get_logger("AIRunner")


def main():
    """主函数，用于设置和运行AI进化框架"""
    logger.info("🚀 启动 AI 进化框架...")

    try:
        # 1. 初始化配置管理器
        logger.info("🔧 加载配置...")
        config = get_config()

        # 2. 加载数据
        logger.info("📊 加载数据...")
        # 使用本地数据源而非API数据源
        data_loader = get_loader(singleton=True, source="local")
        market_data = data_loader.load_all_historical_data()
        if market_data.empty:
            logger.error("❌ 未加载任何市场数据，无法继续。请检查数据源配置。")
            return
        logger.info(f"✅ 数据加载完成，共 {len(market_data)} 条记录。")

        # 3. 实例化核心组件
        logger.info("🛠️ 实例化核心组件...")
        ssot_evaluator = SSOTEvaluator(config)

        # 定义环境创建函数
        def env_creator(data_slice):
            return TradingEnv(data=data_slice)

        # 创建一个临时环境以获取 state_size 和 action_size
        temp_env = env_creator(market_data.iloc[:2])  # 使用少量数据进行初始化
        state_size = temp_env.observation_space.shape[0]
        action_size = temp_env.action_space.n

        # 定义策略创建函数
        def strategy_creator(params):
            return GeneticTrader(state_size, action_size, params)

        # 定义参数空间
        param_space = {
            "layer_sizes": [32, 64, 128],
            "mutation_rate": (0.01, 0.2),
            "crossover_rate": (0.6, 0.9),
        }

        # 4. 实例化进化优化器
        logger.info("🧬 实例化进化优化器...")
        optimizer = EvolutionaryOptimizer(
            param_space=param_space,
            strategy_creator=strategy_creator,
            env_creator=env_creator,
            evaluator=ssot_evaluator,
            population_size=config.get("ai_framework.population_size", 50),
            generations=config.get("ai_framework.generations", 20),
        )

        # 5. 实例化AI进化框架
        logger.info("🤖 实例化 AI 核心组件...")
        backtest_engine = BacktestEngine(config)
        hyperparameter_optimizer = HyperparameterOptimizer(
            backtest_engine=backtest_engine, evaluator=ssot_evaluator
        )
        ai_framework = AIEvolutionaryFramework(
            backtest_engine=backtest_engine,
            evaluator=ssot_evaluator,
            hyperparameter_optimizer=hyperparameter_optimizer,
            evolutionary_optimizer=optimizer,
        )

        # 6. 运行进化周期
        logger.info("🏃‍♂️ 开始进化周期...")
        ai_framework.run_evolutionary_cycle()
        logger.info("✅ 进化周期成功完成。")

    except Exception as e:
        logger.error(f"❌ 在进化周期中发生错误: {e}", exc_info=True)


if __name__ == "__main__":
    main()
