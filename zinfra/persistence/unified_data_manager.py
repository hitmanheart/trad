"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.path_settings import resolve_data_dir

# 全局实例变量（单例模式）
_unified_data_manager_instance = None


def _normalize_date_arg(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return value


class StockDataLoader:
    """兼容性加载器（测试 patch 点）：统一股票数据加载入口。

    约束：薄封装，仅做委托，禁止引入新业务规则。
    """

    def __init__(self, data_loader):
        self._data_loader = data_loader

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        return self._data_loader.load_stock_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class IndexDataLoader:
    """兼容性加载器（测试 patch 点）：统一指数数据加载入口。"""

    def __init__(self, data_loader):
        self._data_loader = data_loader

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        return self._data_loader.load_index_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class FundDataLoader:
    """兼容性加载器（测试 patch 点）：向后兼容的资金数据 DataFrame 入口。

    说明：系统内部更推荐通过 `get_fund_data()` 获取分类型字典；该类仅用于
    支撑 legacy 测试/调用方期望的 “load_data -> DataFrame” 模式。
    """

    def __init__(self, manager: "UnifiedDataManager"):
        self._manager = manager

    def load_data(self, symbol: str, start_date: str | None = None, end_date: str | None = None):
        fund_data = self._manager.get_fund_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )
        if not fund_data:
            return pd.DataFrame()

        for value in fund_data.values():
            if isinstance(value, pd.DataFrame) and not value.empty:
                return value

        return pd.DataFrame()



from .unified_data_manager_config_mixin import UnifiedDataManagerConfigMixin
from .unified_data_manager_load_stock_mixin import UnifiedDataManagerLoadStockMixin
from .unified_data_manager_load_fund_index_mixin import UnifiedDataManagerLoadFundIndexMixin
from .unified_data_manager_transform_mixin import UnifiedDataManagerTransformMixin
from .unified_data_manager_cache_mixin import UnifiedDataManagerCacheMixin
from .unified_data_manager_indicators_mixin import UnifiedDataManagerIndicatorsMixin
from .unified_data_manager_misc_mixin import UnifiedDataManagerMiscMixin

class UnifiedDataManager(
    UnifiedDataManagerConfigMixin,
    UnifiedDataManagerLoadStockMixin,
    UnifiedDataManagerLoadFundIndexMixin,
    UnifiedDataManagerTransformMixin,
    UnifiedDataManagerCacheMixin,
    UnifiedDataManagerIndicatorsMixin,
    UnifiedDataManagerMiscMixin,
    UnifiedBaseManager,
    IUnifiedDataManager,
):
    """统一数据管理器（组合类）。

    说明：
    - 具体实现拆分到同目录的 *_mixin.py 中；此类仅负责组合与对外稳定入口。
    - BaseManager 能力来自 UnifiedBaseManager（位于 MRO 末尾，供 mixin super() 链调用）。
    """

    pass

def get_unified_data_manager(
    base_path: str | None = None,
    cache_dir: str | None = None,
    data_loader=None,
    **kwargs,
) -> IUnifiedDataManager:
    """获取统一数据管理器实例（单例模式）
    使用标准化工厂模式创建和管理实例，确保架构一致性
    Args:
        base_path: 数据存储基础路径
        cache_dir: 缓存目录路径
        data_loader: 数据加载器实例
        **kwargs: 其他初始化参数
    Returns:
        IUnifiedDataManager实例
    """
    import importlib

    from share.interfaces.i_data_manager_factory import IDataManagerFactory

    factory_mod = importlib.import_module("zinfra.persistence.unified_data_manager_factory")
    get_unified_data_manager_factory = factory_mod.get_unified_data_manager_factory

    factory: IDataManagerFactory = get_unified_data_manager_factory()
    return factory.get_instance(
        base_path=base_path,
        cache_dir=cache_dir,
        data_loader=data_loader,
        **kwargs,
    )


def reset_unified_data_manager():
    """重置全局实例（测试用）"""
    import importlib

    from share.interfaces.i_data_manager_factory import IDataManagerFactory

    factory_mod = importlib.import_module("zinfra.persistence.unified_data_manager_factory")
    get_unified_data_manager_factory = factory_mod.get_unified_data_manager_factory

    factory: IDataManagerFactory = get_unified_data_manager_factory()
    factory.reset_factory()


def get_enhanced_data_manager(
    base_path: str | None = None,
    cache_dir: str | None = None,
    data_loader=None,
    config: dict[str, Any] | None = None,
    config_manager=None,
    logger=None,
    **kwargs,
) -> UnifiedDataManager:
    """获取增强数据管理器实例（工厂方法）

    Args:
        base_path: 数据存储基础路径
        cache_dir: 缓存目录路径
        data_loader: 数据加载器实例
        config: 直接提供的配置字典
        config_manager: 配置管理器实例
        logger: 自定义日志记录器
        **kwargs: 其他初始化参数

    Returns:
        UnifiedDataManager: 统一数据管理器实例
    """
    return UnifiedDataManager(
        base_path=base_path,
        cache_dir=cache_dir,
        data_loader=data_loader,
        config=config,
        config_manager=config_manager,
        logger=logger,
        **kwargs,
    )


# 模块级别的get_technical_indicators函数，用于测试和向后兼容
def get_technical_indicators(*args, **kwargs):
    """这是一个模块级别的函数, 主要用于测试中的patch操作和向后兼容
    在实际使用中, 应该通过UnifiedDataManager实例的技术指标功能来计算指标
    """
    # 使用服务注册机制获取技术指标服务
    try:
        from share.di import get_global_registry

        registry = get_global_registry()
        indicators_service = registry.get_service("technical_indicators_service")

        if indicators_service and hasattr(indicators_service, "get_technical_indicators"):
            return indicators_service.get_technical_indicators(*args, **kwargs)
    except Exception:
        pass

        # 如果技术指标服务不可用, 返回空DataFrame
        import pandas as pd

        return pd.DataFrame()
