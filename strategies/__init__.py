# 交易策略包初始化文件
# 采用惰性加载，避免导入 strategies 包时强制加载重量级依赖（如 TensorFlow、SB3 等）
from importlib import import_module
from typing import Any

__all__ = [
    "BaseTrader",
    "ExplorerTrader",
    "MarketEnvJudge",
    "ParameterOptimizer",
]

_MODULE_ATTR_MAP = {
    "BaseTrader": "strategies.base_trader",
    "ParameterOptimizer": "strategies.evolutionary_optimizer",
    "ExplorerTrader": "strategies.trader_explorer",
    "MarketEnvJudge": "strategies.market_env_judge",
}


def __getattr__(name: str) -> Any:  # PEP 562: module-level __getattr__
    module_name = _MODULE_ATTR_MAP.get(name)
    if module_name is None:
        raise AttributeError(f"module 'strategies' has no attribute {name!r}")
    module = import_module(module_name)
    return getattr(module, name)
