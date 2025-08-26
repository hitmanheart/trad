import logging
import os
import json
from backtest.engine.backtest_engine import BacktestEngine
from core.evaluation.ssot_evaluator import SSOTEvaluator
from strategies.hyperparameter_optimizer import HyperparameterOptimizer
from strategies.evolutionary_optimizer import ParameterOptimizer as EvolutionaryOptimizer
from strategies.ai_evolutionary_framework import AIEvolutionaryFramework
from config.config_manager import ConfigManager

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("ai_framework.log"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

def setup_mock_configs():
    """创建模拟的配置文件用于测试"""
    strategy_config = {
        "strategy": {
            "name": "MockStrategy",
            "class": "MockStrategy",
            "params": {
                "fast_ma": 10,
                "slow_ma": 30
            }
        },
        "data": {
            "path": "g:/gp/trad/data/mock_data.csv"
        }
    }
    with open('g:/gp/trad/configs/strategies/mock_strategy_config.json', 'w') as f:
        json.dump(strategy_config, f, indent=4)

    # 模拟HPO配置文件
    hpo_config = {
        "study_name": "mock_hpo_study",
        "direction": "maximize",
        "metric": "reward_score",
        "param_space": {
            "fast_ma": ["int", 5, 20],
            "slow_ma": ["int", 25, 50]
        }
    }
    with open('g:/gp/trad/configs/hpo/mock_hpo_config.json', 'w') as f:
        json.dump(hpo_config, f, indent=4)

    # 模拟进化优化器参数空间
    evo_param_space = {
        "window_size": (50, 100)
    }
    return 'mock_strategy_config.json', 'mock_hpo_config.json', evo_param_space

def main():
    """主函数，用于设置和运行AI进化框架"""
    logger.info("Setting up AI Evolutionary Framework...")

    # 1. 创建模拟配置文件
    strategy_config_name, hpo_config_name, evo_param_space = setup_mock_configs()

    # 1.5. 配置ConfigManager
    cm = ConfigManager.get_instance()
    cm.update_config_from_file(f'g:/gp/trad/configs/strategies/{strategy_config_name}')

    # 2. 实例化核心组件
    backtest_engine = BacktestEngine(config_manager=cm)
    evaluator = SSOTEvaluator()
    hpo = HyperparameterOptimizer(
        backtest_engine=backtest_engine, 
        evaluator=evaluator
    )
    evo = EvolutionaryOptimizer(
        param_space=evo_param_space,
        strategy_creator=None,  # 在框架中不需要，因为评估被覆盖了
        env_creator=None, # 同上
        n_jobs=1 # 为了调试方便，设为1
    )

    # 3. 实例化AI进化框架
    ai_framework = AIEvolutionaryFramework(
        backtest_engine=backtest_engine,
        evaluator=evaluator,
        hyperparameter_optimizer=hpo,
        evolutionary_optimizer=evo
    )

    # 4. 运行进化周期
    logger.info("Starting evolutionary cycle...")
    try:
        report = ai_framework.run_evolutionary_cycle(
            strategy_config_name=strategy_config_name,
            hpo_config_name=hpo_config_name,
            evo_generations=3,  # 减少代数以便快速测试
            hpo_trials_per_individual=5 # 减少试验次数以便快速测试
        )
        logger.info("Evolutionary cycle finished successfully.")
        logger.info(f"Final Report: {json.dumps(report, indent=4)}")

    except Exception as e:
        logger.error("An error occurred during the evolutionary cycle.", exc_info=True)

if __name__ == "__main__":
    # 确保配置目录存在
    os.makedirs('g:/gp/trad/configs/strategies', exist_ok=True)
    os.makedirs('g:/gp/trad/configs/hpo', exist_ok=True)
    os.makedirs('g:/gp/trad/configs/backtest', exist_ok=True)
    os.makedirs('g:/gp/trad/configs/evaluation', exist_ok=True)
    main()