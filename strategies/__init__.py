# 交易策略核心初始化文件
# 使用惰性加载，避免导入strategies时强制加载所有依赖库，如TensorFlow、SB3等
from importlib import import_module
from typing import Any

# 导入子模块以支持直接访问
from . import ai_traders

# PEP 582: Lazy loading for submodules
__all__ = [
    "AIEvolutionaryFramework",
    "AdaptiveThresholdSystem",
    "BaseEnvTrader",
    "BaseTrader",
    "EvolutionManager",
    "ExplorerTrader",
    "GeneticOptimizer",
    "MarketEnvJudge",
    "ParameterOptimizer",
    "RLAgent",
    "UnifiedTrainingEvaluator",
    "ai_traders",
]

_module_mapping = {
    "AIEvolutionaryFramework": "ai_traders.ai_evolutionary_framework",
    "BaseEnvTrader": "ai_traders.ai_base_trader",
    "GeneticOptimizer": "ai_traders.genetic_trader",
    "EvolutionManager": "ai_traders.reinforcement_learning",
    "RLAgent": "ai_traders.base_agent",
    "UnifiedTrainingEvaluator": "ai_traders.unified_training_evaluator",
    "BaseTrader": "base_trader",
    "ExplorerTrader": "ai_traders.trader_explorer",
    "MarketEnvJudge": "market_env_judge",
    "ParameterOptimizer": "evolutionary_optimizer",
    "AdaptiveThresholdSystem": "adaptive_threshold_system",
}


def __getattr__(name: str) -> Any:
    """PEP 562: module-level __getattr__ for lazy loading."""
    if name in _module_mapping:
        module = import_module(f".{_module_mapping[name]}", __name__)
        return getattr(module, name)
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")
