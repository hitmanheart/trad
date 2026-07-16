"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

from config.path_manager import PathManager

# 移除对zcore的直接导入，改为延迟加载
# from zcore.indicators.technical_indicators import get_technical_indicators
# 移除对旧数据管理器的依赖
from share.interfaces.i_unified_data_manager import IUnifiedDataManager
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.path_settings import resolve_data_dir

_LOCAL_UNIFIED_DATA_MANAGER_CACHE_ROOT_ENV = "LOCAL_UNIFIED_DATA_MANAGER_CACHE_ROOT"


def _normalize_date_arg(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return value


class _StockLoaderLike(Protocol):
    def load_stock_data(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> object: ...


class _IndexLoaderLike(Protocol):
    def load_index_data(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> object: ...


class StockDataLoader:
    """兼容性加载器（测试 patch 点）：统一股票数据加载入口。

    约束：薄封装，仅做委托，禁止引入新业务规则。
    """

    def __init__(self, data_loader: object) -> None:
        self._data_loader = data_loader

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> object:
        loader = cast(_StockLoaderLike, self._data_loader)
        return loader.load_stock_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class IndexDataLoader:
    """兼容性加载器（测试 patch 点）：统一指数数据加载入口。"""

    def __init__(self, data_loader: object) -> None:
        self._data_loader = data_loader

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> object:
        loader = cast(_IndexLoaderLike, self._data_loader)
        return loader.load_index_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )


class FundDataLoader:
    """兼容性加载器（测试 patch 点）：向后兼容的资金数据 DataFrame 入口。

    说明：系统内部更推荐通过 `get_fund_data()` 获取分类型字典；该类仅用于
    支撑 legacy 测试/调用方期望的 "load_data -> DataFrame" 模式。
    """

    def __init__(self, manager: "UnifiedDataManager") -> None:
        self._manager = manager

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        fund_data = self._manager.get_fund_data(
            symbol=symbol, start_date=start_date, end_date=end_date
        )
        if not fund_data:
            return pd.DataFrame()

        for value in fund_data.values():
            if isinstance(value, pd.DataFrame) and not value.empty:
                return value

        return pd.DataFrame()



from .unified_data_manager_cache_mixin import UnifiedDataManagerCacheMixin
from .unified_data_manager_config_mixin import UnifiedDataManagerConfigMixin
from .unified_data_manager_indicators_mixin import UnifiedDataManagerIndicatorsMixin
from .unified_data_manager_load_fund_index_mixin import UnifiedDataManagerLoadFundIndexMixin
from .unified_data_manager_load_stock_mixin import UnifiedDataManagerLoadStockMixin
from .unified_data_manager_misc_mixin import UnifiedDataManagerMiscMixin
from .unified_data_manager_transform_mixin import UnifiedDataManagerTransformMixin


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
    data_loader: object | None = None,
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
    from share.interfaces.i_data_manager_factory import IDataManagerFactory
    from zinfra.persistence.unified_data_manager_factory import resolve_unified_data_manager_factory

    factory: IDataManagerFactory = resolve_unified_data_manager_factory()
    return factory.get_instance(
        base_path=base_path,
        cache_dir=cache_dir,
        data_loader=data_loader,
        **kwargs,
    )


def get_local_unified_data_manager(
    *,
    instance_key: str = "local_ssot",
    force_new: bool = False,
) -> IUnifiedDataManager:
    """Get a UnifiedDataManager wired to LocalLoader (local SSOT only).

    Design notes:
    - Use a dedicated instance_key to avoid changing the default manager used by
      download flows (which may legitimately talk to remote providers).
    - This is the canonical entrypoint for plan generation / offline evaluation
      / backtest engines that must be replayable and must not trigger implicit downloads.
    """
    from trad_data.sources.local.local_loader import LocalLoader
    from zinfra.config.path_settings import DEFAULT_DATA_DIR

    # Important: instance caching is keyed by instance_key only. Tests (and some tools)
    # may override TRAD_DATA_DIR within the same process. If we keep a single fixed
    # key, we can accidentally reuse a manager bound to a different data root,
    # which breaks "local SSOT only" semantics and makes tests flaky.
    data_root = resolve_data_dir(default=DEFAULT_DATA_DIR).replace("\\", "/").rstrip("/")
    pm = PathManager()
    unified_root = pm.get_data_dir()  # /trad_data_root/{unified|test_unified}
    raw_root = pm.get_data_dir("raw")
    configured_cache_root = str(os.getenv(_LOCAL_UNIFIED_DATA_MANAGER_CACHE_ROOT_ENV, "") or "").strip()
    cache_root = Path(configured_cache_root) if configured_cache_root else unified_root / "_cache" / "unified_data_manager"
    safe_suffix = data_root.replace("/", "_")
    safe_cache_suffix = str(cache_root).replace("\\", "_").replace("/", "_")
    effective_key = f"{instance_key}:{safe_suffix}:{safe_cache_suffix}"

    return get_unified_data_manager(
        instance_key=str(effective_key),
        force_new=bool(force_new),
        # Ensure base_path/cache_dir are isolated per TRAD_DATA_DIR to avoid cross-test/order-dependent state.
        # (UnifiedDataManager's internal cache manager is persistent; sharing a global cache_dir can make
        # local-SSOT tests flaky when different tests touch the same symbols.)
        base_path=str(unified_root).replace("\\", "/"),
        cache_dir=str(cache_root).replace("\\", "/"),
        data_loader=LocalLoader(data_root=raw_root),
    )
