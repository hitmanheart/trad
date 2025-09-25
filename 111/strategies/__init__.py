# 交易策略包初始化文件
# 采用惰性加载，避免导入 strategies 包时强制加载重量级依赖（如 TensorFlow、SB3 等）
from importlib import import_module
from typing import Any

# PEP 582: Lazy loading for submodules
__all__ = [
    "BaseTrader",
    "ExplorerTrader",
    "MarketEnvJudge",
    "ParameterOptimizer",
    "AIEvolutionaryFramework",
    "BaseEnvTrader",
    "GeneticTrader",
    "EvolutionManager",
    "RLAgent",
    "AdaptiveThresholdSystem",
]

_module_mapping = {
    "AIEvolutionaryFramework": "ai_traders.ai_evolutionary_framework",
    "BaseEnvTrader": "ai_traders.ai_base_trader",
    "GeneticTrader": "ai_traders.genetic_trader",
    "EvolutionManager": "ai_traders.reinforcement_learning",
    "RLAgent": "ai_traders.base_agent",
    "BaseTrader": "base_trader",
    "ExplorerTrader": "trader_explorer",
    "MarketEnvJudge": "market_env_judge",
    "ParameterOptimizer": "evolutionary_optimizer",
    "AdaptiveThresholdSystem": "adaptive_threshold_system",
}


def __getattr__(name: str) -> Any:
    """
    PEP 562: module-level __getattr__ for lazy loading.
    """
    if name in _module_mapping:
        module = import_module(f".{_module_mapping[name]}", __name__)
        return getattr(module, name)
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")
