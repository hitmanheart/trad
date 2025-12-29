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


class UnifiedDataManager(UnifiedBaseManager, IUnifiedDataManager):
    """统一数据管理器
    整合所有数据类型的统一管理, 包括:
    - 股票数据（日线、分钟线、基础信息）
    - 资金数据（ETF、基金）
    - 指数数据（市场指数、行业指数）
    - 新闻和政策数据（未来扩展）
    """

    # 类属性  用于测试时覆盖数据路径
    BASE_DATA_PATH = None

    def __init__(
        self,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader=None,
        config: dict[str, Any] | None = None,
        config_manager=None,
        logger=None,
        **kwargs,
    ):
        """初始化统一数据管理器

        Args:
            base_path: 数据存储基础路径
            cache_dir: 缓存目录路径
            data_loader: 数据加载器实例（用于回测功能）
            config: 直接提供的配置字典
            config_manager: 配置管理器实例
            logger: 自定义日志记录器
            **kwargs: 其他初始化参数

        """
        # 调用父类构造函数
        super().__init__(
            name="unified_data_manager",
            config=config,
            logger=logger,
        )

        # 存储config_manager引用以满足契约要求
        self.config_manager = config_manager

        # 执行子类特定的初始化
        self._initialize(
            base_path=base_path,
            cache_dir=cache_dir,
            data_loader=data_loader,
            **kwargs,
        )

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值或默认值
        """
        return self._config.get(key, default)

    @property
    def config(self) -> dict[str, Any]:
        """获取配置（重写父类方法以确保线程安全契约）

        Returns:
            配置字典（同一个对象引用）
        """
        return self._config

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "base_path": "temp/unified_data_manager",
            "cache_dir": "temp/cache/unified_data_manager",
            "cache_enabled": True,
            "cache_expiry_days": 7,
            "cache_max_size_mb": 1000,
            "data_quality_check": True,
            "parallel_processing": True,
            "max_workers": 4,
            "retry_attempts": 3,
            "retry_delay": 1.0,
            "enable_cache": True,
            "max_cache_size_mb": 1000,
            "enable_indicators": True,
            "default_indicators": ["sma_20", "rsi_14", "macd"],
        }

    def _get_data_sources_config(self) -> dict[str, Any]:
        """统一数据源配置访问
        中央ized management of data_sources configuration access using unified_config_v2

        Returns:
            数据源配置字典
        """
        try:
            from config.unified_config_v2 import get_data_source_config

            data_source_config = get_data_source_config()
            return {
                "source_priority": data_source_config.source_priority,
                "tushare": data_source_config.tushare,
                "akshare": data_source_config.akshare,
                "baostock": data_source_config.baostock,
            }
        except Exception as e:
            self.logger.error(f"获取数据源配置失败 {e}")
            return {}

    def _create_tushare_loader(self):
        """Create Tushare loader instance
        Create TushareLoader using unified configuration access method

        Returns:
            TushareLoader instance or None
        """
        try:
            from trad_data.sources.tushare.tushare_config import TushareConfig
            from trad_data.sources.tushare.tushare_loader import TushareLoader

            data_sources_config = self._get_data_sources_config()
            tushare_config = TushareConfig.from_unified_config(data_sources_config)
            return TushareLoader(tushare_config)
        except Exception as e:
            self.logger.error(f"创建 Tushare 加载器失败 {e}")
            return None

    def _initialize(
        self,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader=None,
        **kwargs,
    ) -> None:
        """初始化增强数据管理器

        Args:
            base_path: 数据存储基础路径
            cache_dir: 缓存目录路径
            data_loader: 数据加载器实例（用于回测功能）
            **kwargs: 其他初始化参数

        """
        self.base_path = base_path or self.get_config_value("base_path", "temp/unified_data_manager")
        self.cache_dir = cache_dir or self.get_config_value(
            "cache_dir",
            "temp/cache/unified_data_manager",
        )

        # 初始化数据加载器（回测功能）
        if data_loader is None:
            # 添加递归防护机制
            if hasattr(self, "_initializing_loader"):
                self.logger.warning("检测到数据加载器初始化递归，使用默认配置")
                self.data_loader = None
                return

            self._initializing_loader = True
            try:
                # 延迟导入以避免循环导入
                from zinfra.config.data_source_helper import get_preferred_data_source
                from zinfra.persistence.data_loader_factory import get_data_loader_factory

                # 从配置中获取首选数据源，避免硬编码
                preferred_source = get_preferred_data_source("stock_basic")
                self.logger.info(f"UnifiedDataManager使用数据源 {preferred_source}")

                # 使用DataLoaderFactory创建数据加载器实例，避免循环依赖
                try:
                    factory = get_data_loader_factory()
                    # 尝试使用首选数据源创建加载器
                    self.data_loader = factory.get_loader(preferred_source)

                    # 如果首选数据源不可用，尝试其他可用的加载器
                    if self.data_loader is None:
                        available_loaders = factory.get_available_loaders()
                        if available_loaders:
                            fallback_source = available_loaders[0]
                            self.logger.info(f"首选数据源不可用，使用备用数据源 {fallback_source}")
                            self.data_loader = factory.get_loader(fallback_source)

                    if self.data_loader is not None:
                        loader_name = type(self.data_loader).__name__
                        self.logger.info(f"成功通过DataLoaderFactory创建数据加载器 {loader_name}")
                    else:
                        self.logger.warning("DataLoaderFactory无法创建任何数据加载器")

                except Exception as e:
                    self.logger.warning(f"通过DataLoaderFactory创建数据加载器失败 {e}，将使用None")
                    self.data_loader = None

            finally:
                # 确保清理递归防护标志
                if hasattr(self, "_initializing_loader"):
                    delattr(self, "_initializing_loader")
        else:
            self.data_loader = data_loader

        # 初始化技术指标管理器（延迟加载）
        self._technical_indicators = None
        self._indicators = None

        # 缓存管理
        from zinfra.cache_compatibility_adapter import CacheCompatibilityAdapter
        from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager

        cache_strategy_manager = get_cache_strategy_manager()

        # 为缓存统一契约测试提供兼容性适配器
        cache_manager = cache_strategy_manager.get_cache_manager("data")
        metadata_cache_manager = cache_strategy_manager.get_cache_manager("metadata")

        self.cache = CacheCompatibilityAdapter(cache_manager)
        self.cache_metadata = CacheCompatibilityAdapter(metadata_cache_manager)
        # 兼容 tests 对 _cache 的直接访问（使用简单 dict 记录条目数）
        self._cache: dict[str, Any] = {}

        # 回测相关目录
        self.data_cache_dir = os.path.join(self.cache_dir, "backtest")

        # 确保目录存在
        os.makedirs(self.cache_dir, exist_ok=True)
        os.makedirs(self.data_cache_dir, exist_ok=True)

        # 加载缓存元数据
        self._load_cache_metadata()

        # 自定义指标注册表
        self._custom_indicators: dict[str, Callable[..., pd.Series]] = {}

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""
        # 验证基础路径
        if not self.get_config_value("base_path", "temp/unified_data_manager"):
            raise ValueError("base_path 配置不能为空")

        # 验证缓存目录
        if not self.get_config_value("cache_dir", "temp/cache/unified_data_manager"):
            raise ValueError("cache_dir 配置不能为空")

        # 验证缓存大小限制
        max_cache_size = self.get_config_value("max_cache_size_mb", 1000)
        if not isinstance(max_cache_size, (int, float)) or max_cache_size <= 0:
            raise ValueError("max_cache_size_mb 必须是正数")

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调"""
        # 如果基础路径或缓存目录发生变化，重新初始化相关组件
        if "base_path" in config_updates:
            self.base_path = config_updates["base_path"]
            self.logger.info(f"基础路径已更改 {self.base_path}")

        if "cache_dir" in config_updates:
            self.cache_dir = config_updates["cache_dir"]
            self.data_cache_dir = os.path.join(self.cache_dir, "backtest")
            os.makedirs(self.cache_dir, exist_ok=True)
            os.makedirs(self.data_cache_dir, exist_ok=True)
            self.logger.info(f"缓存目录已更改 {self.cache_dir}")

        # 如果技术指标配置发生变化，重新初始化技术指标
        if "enable_indicators" in config_updates or "default_indicators" in config_updates:
            # 重置技术指标，下次访问时会重新初始化
            self._technical_indicators = None
            self._indicators = None
            self.logger.info("技术指标配置已更新，将在下次使用时重新加载")

    def _perform_health_check(self) -> dict[str, Any]:
        """执行子类特定的健康检查"""
        health_info = {"subclass_health": "ok"}

        try:
            # 检查数据加载器状态
            if hasattr(self, "data_loader") and self.data_loader:
                health_info["data_loader"] = "available"
            else:
                health_info["data_loader"] = "unavailable"
                health_info["subclass_health"] = "warning"

            # 检查技术指标状态
            if self._technical_indicators is not None and self.technical_indicators:
                health_info["technical_indicators"] = "available"
            else:
                health_info["technical_indicators"] = "unavailable"
                health_info["subclass_health"] = "warning"

            # 检查缓存目录
            if os.path.exists(self.cache_dir):
                health_info["cache_dir"] = "exists"
            else:
                health_info["cache_dir"] = "missing"
                health_info["subclass_health"] = "error"

            # 检查数据目录
            if os.path.exists(self.base_path):
                health_info["base_path"] = "exists"
            else:
                health_info["base_path"] = "missing"
                health_info["subclass_health"] = "warning"

        except Exception as e:
            health_info["health_check_error"] = str(e)
            health_info["subclass_health"] = "error"

        return health_info

    def _init_technical_indicators(self):
        """延迟初始化技术指标管理器"""
        try:
            # 分层强约束：zinfra 禁止通过动态导入/字符串导入绕过 Import Linter。
            # 指标能力应由上层通过 share.di 的 technical_indicators_service 提供。
            try:
                from share.di import get_global_registry

                registry = get_global_registry()
                indicators_service = registry.get_service("technical_indicators_service")
            except Exception:
                indicators_service = None

            class _TechnicalIndicatorsAdapter:
                def __init__(self, service):
                    self._service = service

                def calculate_indicators(self, data, configs, symbol=None, use_cache=True):
                    _ = symbol
                    _ = use_cache
                    if not self._service or not hasattr(self._service, "get_technical_indicators"):
                        return data
                    return self._service.get_technical_indicators(data, configs)

                def add_basic_indicators(self, data):
                    default_configs = {
                        "ma": {"periods": [5, 10, 20, 60]},
                        "rsi": {"period": 14},
                        "macd": {"fast": 12, "slow": 26, "signal": 9},
                    }
                    return self.calculate_indicators(data, default_configs)

                def calculate_batch_indicators(self, **kwargs):
                    data = kwargs.get("data")
                    configs = kwargs.get("configs") or {}
                    if data is None:
                        return {}
                    result = self.calculate_indicators(data, configs)
                    return {"data": result}

            if indicators_service is None:
                self.logger.warning("technical_indicators_service 未注册，使用 DummyIndicators")

            self._technical_indicators = _TechnicalIndicatorsAdapter(indicators_service)
            self._indicators = self._technical_indicators

        except Exception as e:
            self.logger.warning(f"技术指标初始化失败，使用 DummyIndicators: {e}")

            class DummyIndicators:
                def calculate_indicators(self, data, configs, symbol=None, use_cache=True):
                    _ = configs
                    _ = symbol
                    _ = use_cache
                    return data

                def add_basic_indicators(self, data):
                    return data

                def calculate_batch_indicators(self, **kwargs):
                    return {}

            self._technical_indicators = DummyIndicators()
            self._indicators = self._technical_indicators

    @property
    def technical_indicators(self):
        """技术指标管理器属性- 延迟加载"""
        if self._technical_indicators is None:
            self._init_technical_indicators()
        return self._technical_indicators

    @property
    def indicators(self):
        """指标管理器属性- 延迟加载（兼容别名）"""
        if self._indicators is None:
            self._init_technical_indicators()
        return self._indicators

    def set_data_loader(self, data_loader):
        """设置数据加载器（向后兼容性方法）"""
        self.data_loader = data_loader

    def get_source_priority(self):
        """获取数据优先级（向后兼容性方法）"""
        return ["unified_source"]

    def get_loader(self, source=None):
        """获取数据加载器（向后兼容性方法）"""
        return self.data_loader

    def _generate_cache_key(
        self,
        data_type: str,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> str:
        """生成缓存键（兼容测试与 legacy 调用）"""
        parts = [data_type or "data", symbol or "unknown"]
        if start_date:
            parts.append(str(start_date))
        if end_date:
            parts.append(str(end_date))
        if kwargs:
            parts.append(str(sorted(kwargs.items())))
        return "|".join(parts)

    def _ensure_series(self, data: pd.DataFrame | pd.Series, column: str = "close") -> pd.Series:
        """从 DataFrame/Series 提取 Series（用于指标计算）"""
        if isinstance(data, pd.Series):
            return data
        if isinstance(data, pd.DataFrame):
            if column in data.columns:
                return data[column]
            if len(data.columns) > 0:
                return data.iloc[:, 0]
        return pd.Series(dtype=float)

    def _get_indicator_calculator(self):
        """获取可用的技术指标计算器"""
        try:
            from indicators.training_adapter import TechnicalIndicators as AdapterIndicators

            return AdapterIndicators
        except Exception:
            pass

        try:
            from indicators.training_utils_adapter import TechnicalIndicators as UtilsIndicators

            return UtilsIndicators
        except Exception:
            self.logger.warning("技术指标模块不可用，返回空结果占位")
            return None

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        data_type: str = "stock",
        **kwargs,
    ) -> pd.DataFrame | None:
        """兼容性 patch 点：从底层数据源加载 DataFrame。

        约束：薄委托，不引入新业务规则；用于测试/legacy 调用方的 patch。
        """
        if not self.data_loader:
            return None

        # 优先走旧 load_* 接口（此前 load_stock_data/load_index_data 依赖此表面）
        if data_type == "stock":
            if hasattr(self.data_loader, "load_stock_data"):
                return self.data_loader.load_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            if hasattr(self.data_loader, "get_stock_data"):
                return self.data_loader.get_stock_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            return None

        if data_type == "index":
            if hasattr(self.data_loader, "load_index_data"):
                return self.data_loader.load_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            if hasattr(self.data_loader, "get_index_data"):
                return self.data_loader.get_index_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            return None

        if data_type == "fund":
            # fund 可能返回 dict（多种资金数据）或 DataFrame（兼容模式）
            if hasattr(self.data_loader, "load_fund_data"):
                result = self.data_loader.load_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            elif hasattr(self.data_loader, "get_fund_data"):
                result = self.data_loader.get_fund_data(
                    symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                )
            else:
                return None

            if isinstance(result, pd.DataFrame):
                return result
            if isinstance(result, dict):
                for value in result.values():
                    if isinstance(value, pd.DataFrame) and not value.empty:
                        return value
            return None

        return None

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: list[dict[str, Any]] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame | None:
        """加载股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            股票数据DataFrame，若无数据则返回None

        """
        try:
            data = None

            # 优先使用兼容性加载器（便于测试 patch）
            try:
                loader = (
                    StockDataLoader(self.data_loader)
                    if self.data_loader is not None
                    else StockDataLoader(None)
                )
                data = loader.load_data(symbol=symbol, start_date=start_date, end_date=end_date)
            except Exception:
                data = None

            # 回退到底层数据源
            if data is None or getattr(data, "empty", False):
                data = self._load_from_source(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_type="stock",
                )

            if data is None or data.empty:
                self.logger.warning(f"股票数据为空, 跳过保存: {symbol}")
                return None

            # 数据预处理
            data = self._preprocess_data(data)

            # 添加技术指标
            if with_indicators:
                if indicator_configs:
                    # 使用指定的指标配置
                    data = self.technical_indicators.calculate_indicators(
                        data,
                        indicator_configs,
                        symbol,
                        use_cache and not force_refresh,
                    )
                else:
                    # 添加基础指标
                    data = self.technical_indicators.add_basic_indicators(data)

            return data

        except Exception as e:
            self.logger.error(f"加载股票数据失败 {symbol}: {e}")
            return None

    def get_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        indicators: list[str] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame | None:
        """获取股票数据（兼容接口）

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            indicators: 指标名称列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            股票数据DataFrame

        """
        # 转换指标配置
        indicator_configs = None
        if indicators:
            indicator_configs = [{"name": ind} for ind in indicators]

        return self.load_stock_data(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            with_indicators=bool(indicators),
            indicator_configs=indicator_configs,
            use_cache=use_cache,
            force_refresh=force_refresh,
        )

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载数据（兼容接口）

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            数据DataFrame

        """
        return self.get_data(symbol, start_date, end_date, **kwargs)

    def update_metadata(
        self,
        symbol: str,
        data_type: str,
        **kwargs,
    ) -> bool:
        """更新元数据
        Args:
            symbol: 股票代码
            data_type: 数据类型
            **kwargs: 其他参数

        Returns:
            是否更新成功

        """
        try:
            # 这里可以实现具体的元数据更新逻辑
            # 目前作为兼容接口返回True
            self.logger.debug(f"更新元数据 {symbol}, {data_type}")
            return True
        except Exception as e:
            self.logger.error(f"更新元数据失败 {e}")
            return False

    def load_stock_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: list[dict[str, Any]] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        max_workers: int = 4,
    ) -> dict[str, pd.DataFrame]:
        """批量加载股票池数据
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: DataFrame} 字典

        """
        if with_indicators and indicator_configs:
            # 使用技术指标管理器的批量处理
            return self.technical_indicators.calculate_batch_indicators(
                symbols=symbols,
                indicators=indicator_configs,
                start_date=start_date,
                end_date=end_date,
                max_workers=max_workers,
                use_cache=use_cache and not force_refresh,
            )
        # 传统方式逐个加载
        results = {}
        for symbol in symbols:
            data = self.load_stock_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                with_indicators=with_indicators,
                indicator_configs=indicator_configs,
                use_cache=use_cache,
                force_refresh=force_refresh,
            )
            if data is not None:
                results[symbol] = data
        return results

    def load_batch_stock_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> dict[str, pd.DataFrame | None]:
        """批量加载股票数据（向后兼容接口）"""
        results: dict[str, pd.DataFrame | None] = {}
        for symbol in symbols:
            data = self.load_stock_data(symbol, start_date=start_date, end_date=end_date, **kwargs)
            results[symbol] = data
        return results

    def load_equity_market_data(
        self,
        *,
        as_of_date: str,
        universe: list[str],
        **kwargs: Any,
    ) -> dict[str, pd.DataFrame | None]:
        """批量加载权益类行情快照（面向选股/评估等上层场景）。"""
        # 以 as_of_date 作为单日快照：start_date=end_date=as_of_date
        return self.load_batch_stock_data(
            symbols=list(universe),
            start_date=str(as_of_date),
            end_date=str(as_of_date),
            **kwargs,
        )

    def load_fund_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame | None:
        """加载资金数据（向后兼容：返回 DataFrame）
        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            资金数据 DataFrame，失败时返回 None

        """
        try:
            data = self._load_from_source(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                data_type="fund",
            )
            if data is None or data.empty:
                # 兼容旧逻辑：当 _load_from_source 不可用/不可返回 DataFrame 时回退
                loader = FundDataLoader(self)
                data = loader.load_data(symbol=symbol, start_date=start_date, end_date=end_date)
            if data is None or data.empty:
                return None
            return data

        except Exception as e:
            self.logger.error(f"加载资金数据失败 {symbol}: {e}")
            return None

    def get_fund_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs,
    ) -> dict[str, Any] | None:
        """获取资金数据（融资融券、大宗交易、大单净流入、北向资金等）
        Args:
            symbol: 股票代码
            start_date: 开始日期, 默认为当前日期往前推3年
            end_date: 结束日期, 默认为当前日期
            source: 数据, 默认使用配置的源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新缓存
            **kwargs: 其他参数

        Returns:
            资金数据字典, 包含各类型资金数据, 失败时返回None

        """
        try:
            # 导入datetime模块和时间窗口配置
            from datetime import datetime, timedelta

            from config.time_window_config import (
                DataTypeCategory,
                TimeWindowType,
                calculate_date_range,
                get_lookback_years,
            )

            # 处理默认日期
            end_date_str = _normalize_date_arg(end_date) or datetime.now().strftime("%Y-%m-%d")
            start_date_str = _normalize_date_arg(start_date)
            if start_date_str is None:
                # 使用统一时间窗口配置计算开始日期
                try:
                    start_date_str, _ = calculate_date_range(
                        window_type=TimeWindowType.DATA_DOWNLOAD,
                        data_type=DataTypeCategory.FUND_DATA,
                        end_date=end_date_str,
                    )
                    self.logger.debug(f"使用配置化时间窗口 {start_date_str} - {end_date_str}")
                except Exception as e:
                    # 向后兼容: 如果配置加载失败, 使用默认
                    self.logger.warning(f"时间窗口配置加载失败, 使用默认 {e}")
                    end_dt = datetime.strptime(end_date_str, "%Y-%m-%d")
                    years = get_lookback_years("fund_behavior")
                    start_dt = end_dt - timedelta(days=years * 365)
                    start_date_str = start_dt.strftime("%Y-%m-%d")

            # 生成缓存键
            cache_key = f"fund_data_{symbol}_{start_date_str}_{end_date_str}_{source or 'default'}"

            # 检查缓存
            if use_cache and not force_refresh:
                cached_data = self._get_cache(cache_key)
                if cached_data is not None:
                    self.logger.debug(f"从缓存获取资金数据 {symbol}")
                    return cached_data

            # 直接使用Tushare加载器获取资金数据
            try:
                # 使用统一的配置访问方法
                tushare_loader = self._create_tushare_loader()
                if not tushare_loader:
                    self.logger.error("无法创建 Tushare 加载器")
                    return None

                # 调用Tushare加载器获取资金数据
                fund_data = tushare_loader.get_fund_data(
                    start_date=start_date_str.replace("-", ""),  # Tushare需要YYYYMMDD格式
                    end_date=end_date_str.replace("-", ""),
                    **kwargs,
                )
            except Exception as loader_error:
                self.logger.error(f"创建Tushare加载器失败 {loader_error}")
                return None

            # 注意: Tushare的资金数据API主要提供市场整体数据, 不是特定股票的数据
            # 如果需要特定股票的资金数据, 可以在这里进行过滤
            if fund_data is None:
                self.logger.warning(f"未能获取资金数据: {symbol}")
                return None

            # 数据质量检查
            if isinstance(fund_data, dict):
                # 检查是否包含预期的数据类型（使用TushareLoader实际返回的键名）
                expected_keys = ["margin", "block_trade", "moneyflow", "hsgt_flow"]
                available_keys = [
                    key
                    for key in expected_keys
                    if key in fund_data and fund_data[key] is not None and not fund_data[key].empty
                ]

                if not available_keys:
                    self.logger.warning(f"资金数据为空或格式不正确: {symbol}")
                    return None

                self.logger.info(f"成功获取资金数据: {symbol}, 包含数据类型: {available_keys}")

                # 打印数据摘要信息用于调试
                for key in available_keys:
                    df = fund_data[key]
                    if isinstance(df, pd.DataFrame) and not df.empty:
                        self.logger.info(f"{key}数据: {len(df)}行 {len(df.columns)}列")
                    else:
                        self.logger.info(f"{key}数据: 空数据框")

            # 缓存数据
            if use_cache:
                self._set_cache(cache_key, fund_data)

            return fund_data

        except Exception as e:
            self.logger.error(f"获取资金数据失败 {symbol}: {e}")
            return None

    def get_fund_data_batch(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs,
    ) -> dict[str, dict[str, Any] | None]:
        """批量获取资金数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期, 默认为当前日期往前推3年
            end_date: 结束日期, 默认为当前日期
            source: 数据, 默认使用配置的源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新缓存
            **kwargs: 其他参数

        Returns:
            资金数据字典, 键为股票代码, 值为对应的资金数据

        """
        results = {}

        for symbol in symbols:
            try:
                fund_data = self.get_fund_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    source=source,
                    use_cache=use_cache,
                    force_refresh=force_refresh,
                    **kwargs,
                )
                results[symbol] = fund_data

            except Exception as e:
                self.logger.error(f"批量获取资金数据失败 {symbol}: {e}")
                results[symbol] = None

        return results

    def load_fund_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[str] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        max_workers: int = 4,
        **kwargs,
    ) -> dict[str, dict[str, pd.DataFrame] | None]:
        """批量加载资金池数据（统一接口风格）
        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            data_types: 要加载的数据类型列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            max_workers: 最大并行工作线程数
            **kwargs: 其他参数

        Returns:
            资金数据字典, 键为股票代码, 值为对应的资金数据字典

        """
        results = {}

        # 目前使用串行处理, 未来可以考虑并行处理
        for symbol in symbols:
            try:
                fund_data = self.get_fund_data(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    use_cache=use_cache,
                    force_refresh=force_refresh,
                    **kwargs,
                )

                if fund_data is not None and data_types is not None:
                    filtered = {k: v for k, v in fund_data.items() if k in data_types}
                    fund_data = filtered or None
                results[symbol] = fund_data

            except Exception as e:
                self.logger.error(f"批量加载资金数据失败 {symbol}: {e}")
                results[symbol] = None

        return results

    def load_index_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: list[dict[str, Any]] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
    ) -> pd.DataFrame | None:
        """加载指数数据

        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新

        Returns:
            指数数据DataFrame，若无数据则返回None

        """
        try:
            data = None

            try:
                loader = (
                    IndexDataLoader(self.data_loader)
                    if self.data_loader is not None
                    else IndexDataLoader(None)
                )
                data = loader.load_data(symbol=symbol, start_date=start_date, end_date=end_date)
            except Exception:
                data = None

            if data is None or getattr(data, "empty", False):
                data = self._load_from_source(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    data_type="index",
                )

            if data is None or data.empty:
                self.logger.warning(f"指数数据为空, 跳过保存: {symbol}")
                return None

            # 数据预处理
            data = self._preprocess_data(data)

            # 添加技术指标
            if with_indicators:
                if indicator_configs:
                    # 使用指定的指标配置
                    data = self.technical_indicators.calculate_indicators(
                        data,
                        indicator_configs,
                        symbol,
                        use_cache and not force_refresh,
                    )
                else:
                    # 添加基础指标
                    data = self.technical_indicators.add_basic_indicators(data)

            return data

        except Exception as e:
            self.logger.error(f"加载指数数据失败 {symbol}: {e}")
            return None

    def load_index_pool_data(
        self,
        symbols: list[str],
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        indicator_configs: list[dict[str, Any]] | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        max_workers: int = 4,
    ) -> dict[str, pd.DataFrame]:
        """批量加载指数池数据
        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            with_indicators: 是否包含技术指标
            indicator_configs: 指标配置列表
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            max_workers: 最大并行工作线程数

        Returns:
            {symbol: DataFrame} 字典

        """
        results = {}
        for symbol in symbols:
            data = self.load_index_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                with_indicators=with_indicators,
                indicator_configs=indicator_configs,
                use_cache=use_cache,
                force_refresh=force_refresh,
            )
            if data is not None:
                results[symbol] = data
        return results

    def save_data(
        self,
        data: pd.DataFrame,
        symbol: str,
        data_type: str = "stock",
        format: str = "parquet",
        **kwargs,
    ) -> bool:
        """保存数据到文件
        Args:
            data: 要保存的数据
            symbol: 股票代码
            data_type: 数据类型
            format: 保存格式
            **kwargs: 其他参数

        Returns:
            是否保存成功

        """
        try:
            # 构建保存路径
            save_dir = os.path.join(self.base_path, data_type)
            os.makedirs(save_dir, exist_ok=True)

            if format == "parquet":
                file_path = os.path.join(save_dir, f"{symbol}.parquet")
                data.to_parquet(file_path, **kwargs)
            elif format == "csv":
                file_path = os.path.join(save_dir, f"{symbol}.csv")
                data.to_csv(file_path, **kwargs)
            else:
                raise ValueError(f"不支持的保存格式: {format}")

            self.logger.info(f"数据保存成功: {file_path}")
            return True

        except Exception as e:
            self.logger.error(f"保存数据失败 {symbol}: {e}")
            return False

    def export_to_csv(self, data: pd.DataFrame, file_path: str, **kwargs) -> bool:
        """导出数据到 CSV（兼容测试口径）"""
        try:
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            data.to_csv(file_path, index=False, **kwargs)
            return True
        except Exception as e:
            self.logger.error(f"导出 CSV 失败 {file_path}: {e}")
            return False

    def import_from_csv(self, file_path: str, **kwargs) -> pd.DataFrame:
        """从 CSV 导入数据（兼容测试口径）"""
        try:
            return pd.read_csv(file_path, **kwargs)
        except Exception as e:
            self.logger.error(f"导入 CSV 失败 {file_path}: {e}")
            return pd.DataFrame()

    def preprocess_data(self, data, operations=None):
        """数据预处理
        Args:
            data: 原始数据DataFrame
            operations: 预处理操作列表
        Returns:
            pd.DataFrame: 预处理后的数据
        """
        if data is None or data.empty:
            return data

        processed_data = data.copy()

        if operations is None:
            operations = ["fill_missing", "remove_outliers", "normalize_columns"]

        try:
            for operation in operations:
                if operation == "fill_missing":
                    processed_data = self._fill_missing_values(processed_data)
                elif operation == "remove_outliers":
                    processed_data = self._remove_outliers(processed_data)
                elif operation == "normalize_columns":
                    processed_data = self._normalize_columns(processed_data)

            return processed_data

        except Exception as e:
            self.logger.error(f"数据预处理失败 {e}")
            return data

    def _fill_missing_values(self, data):
        """填充缺失值"""
        numeric_columns = data.select_dtypes(include=[float, int]).columns
        data[numeric_columns] = data[numeric_columns].fillna(method="ffill")
        return data

    def _remove_outliers(self, data):
        """移除异常值"""
        # 简单的异常值处理逻辑
        return data

    def _normalize_columns(self, data):
        """标准化列"""
        # 确保日期索引
        if "trade_date" in data.columns and data.index.name != "trade_date":
            data = data.set_index("trade_date")
        elif "date" in data.columns and not isinstance(data.index, pd.DatetimeIndex):
            data["date"] = pd.to_datetime(data["date"])
            data = data.set_index("date")
        return data

    def normalize_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """简单标准化（零均值单位方差），空值填 0"""
        try:
            normalized = data.copy()
            numeric_cols = normalized.select_dtypes(include=["float", "int"]).columns
            for col in numeric_cols:
                series = normalized[col]
                std = series.std(ddof=0)
                if std == 0 or pd.isna(std):
                    normalized[col] = 0.0
                else:
                    normalized[col] = (series - series.mean()) / std
            return normalized.fillna(0)
        except Exception as e:
            self.logger.error(f"标准化数据失败: {e}")
            return data

    def aggregate_data(self, data: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
        """按频率聚合（默认基于 date 索引）"""
        try:
            if "date" in data.columns:
                df = data.copy()
                df["date"] = pd.to_datetime(df["date"])
                df = df.set_index("date")
            else:
                df = data.copy()
            agg = df.resample(freq).mean().dropna(how="all")
            return agg.reset_index() if "date" in agg.index.names else agg
        except Exception as e:
            self.logger.error(f"聚合数据失败: {e}")
            return data

    def filter_by_date_range(
        self, data: pd.DataFrame, start_date: str | None = None, end_date: str | None = None
    ) -> pd.DataFrame:
        """按日期范围过滤"""
        try:
            if "date" not in data.columns:
                return data
            df = data.copy()
            df["date"] = pd.to_datetime(df["date"])
            if start_date:
                df = df[df["date"] >= pd.to_datetime(start_date)]
            if end_date:
                df = df[df["date"] <= pd.to_datetime(end_date)]
            return df
        except Exception as e:
            self.logger.error(f"日期过滤失败: {e}")
            return data

    def filter_by_value(
        self,
        data: pd.DataFrame,
        column: str,
        min_value: float | None = None,
        max_value: float | None = None,
    ) -> pd.DataFrame:
        """按值过滤"""
        try:
            if column not in data.columns:
                return data
            df = data.copy()
            if min_value is not None:
                df = df[df[column] >= min_value]
            if max_value is not None:
                df = df[df[column] <= max_value]
            return df
        except Exception as e:
            self.logger.error(f"值过滤失败: {e}")
            return data

    def get_default_config(self) -> dict[str, Any]:
        """获取默认配置

        Returns:
            默认配置字典

        """
        return self._get_default_config()

    def get_available_indicators(self) -> list[str]:
        """获取可用的技术指标列表
        Returns:
            可用技术指标名称列表
        """
        try:
            # 使用服务注册机制获取技术指标服务
            from share.di import get_global_registry

            registry = get_global_registry()
            indicators_service = registry.get_service("technical_indicators_service")
            if indicators_service and hasattr(indicators_service, "get_available_indicators"):
                return indicators_service.get_available_indicators()
        except Exception as e:
            self.logger.warning(f"获取技术指标列表失败 {e}")

        # 如果技术指标服务不可用，返回默认指标列表
        return ["sma", "ema", "rsi", "macd", "bollinger_bands"]

    def _preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """数据预处理
        Args:
            data: 原始数据

        Returns:
            预处理后的数据

        """
        if data is None or data.empty:
            return data

        # 确保日期索引
        if "trade_date" in data.columns and data.index.name != "trade_date":
            data = data.set_index("trade_date")

        # 排序
        data = data.sort_index()

        # 去重
        data = data[~data.index.duplicated(keep="last")]

        # 数据类型转换
        numeric_columns = ["open", "high", "low", "close", "volume", "amount"]
        for col in numeric_columns:
            if col in data.columns:
                data[col] = pd.to_numeric(data[col], errors="coerce")

        return data

    def _get_cache(self, key: str) -> Any:
        """获取缓存数据"""
        cache_enabled = self.get_config_value(
            "enable_cache", self.get_config_value("cache_enabled", True)
        )
        if not cache_enabled:
            return None

        if key in self.cache:
            # 检查缓存是否过期
            metadata = self.cache_metadata.get(key, {})
            if self._is_cache_valid(metadata):
                return self.cache[key]
            # 清理过期缓存
            del self.cache[key]
            if key in self._cache:
                del self._cache[key]
            if key in self.cache_metadata:
                del self.cache_metadata[key]

        return None

    def _set_cache(self, key: str, data: Any) -> None:
        """设置缓存数据"""
        cache_enabled = self.get_config_value(
            "enable_cache", self.get_config_value("cache_enabled", True)
        )
        if not cache_enabled:
            return

        # 检查缓存大小限制
        self._check_cache_size()

        self.cache[key] = data
        self._cache[key] = data
        self.cache_metadata[key] = {
            "timestamp": datetime.now().timestamp(),
            "size": self._estimate_size(data),
        }

        # 保存缓存元数据
        self._save_cache_metadata()

        # 再次检查数量限制，确保新增项后仍满足上限
        if isinstance(self.get_config_value("max_cache_size", None), (int, float)):
            self._check_cache_size()

    def _is_cache_valid(self, metadata: dict) -> bool:
        """检查缓存是否有效"""
        if not metadata:
            return False

        cache_time = metadata.get("timestamp", 0)
        current_time = datetime.now().timestamp()
        ttl_seconds = self._get_cache_ttl_seconds()
        return ttl_seconds > 0 and (current_time - cache_time) < ttl_seconds

    def _get_cache_ttl_seconds(self) -> float:
        """获取 TTL（秒），兼容 cache_ttl（秒）与 cache_expiry_days（天）"""
        ttl = self.get_config_value("cache_ttl", None)
        if isinstance(ttl, (int, float)) and ttl > 0:
            return float(ttl)
        expiry_days = self.get_config_value("cache_expiry_days", 7)
        try:
            days = float(expiry_days)
            return days * 24 * 3600 if days > 0 else 0
        except Exception:
            return 0

    def _check_cache_size(self) -> None:
        """检查并清理缓存大小"""
        # 优先兼容测试使用的 “max_cache_size” （按条目数）
        max_items = self.get_config_value("max_cache_size", None)
        if isinstance(max_items, (int, float)) and max_items > 0:
            while len(self.cache_metadata) > max_items:
                # 按元数据时间戳淘汰最旧
                if self.cache_metadata:
                    oldest_key = sorted(
                        self.cache_metadata.keys(),
                        key=lambda k: self.cache_metadata[k].get("timestamp", 0),
                    )[0]
                    del self.cache[oldest_key]
                    self._cache.pop(oldest_key, None)
                    if oldest_key in self.cache_metadata:
                        del self.cache_metadata[oldest_key]
                else:
                    break
            return

        max_size_mb = self.get_config_value("max_cache_size_mb", 1000)
        current_size_mb = sum(meta.get("size", 0) for meta in self.cache_metadata.values()) / (
            1024 * 1024
        )

        if current_size_mb > max_size_mb:
            # 按时间戳排序，删除最旧的缓存
            sorted_keys = sorted(
                self.cache_metadata.keys(),
                key=lambda k: self.cache_metadata[k].get("timestamp", 0),
            )

            # 删除一半的缓存
            keys_to_remove = sorted_keys[: len(sorted_keys) // 2]
            for key in keys_to_remove:
                if key in self.cache:
                    del self.cache[key]
                self._cache.pop(key, None)
                if key in self.cache_metadata:
                    del self.cache_metadata[key]

            self.logger.info(f"清理缓存: 删除 {len(keys_to_remove)} 个缓存项")

    def _estimate_size(self, data: Any) -> int:
        """估算数据大小(字节)"""
        try:
            if isinstance(data, pd.DataFrame):
                return int(data.memory_usage(deep=True).sum())
            if isinstance(data, dict):
                return sum(self._estimate_size(v) for v in data.values())
            return len(str(data).encode("utf-8"))
        except Exception:
            return 1024  # 默认1KB

    def _load_cache_metadata(self) -> None:
        """加载缓存元数据（损坏时自愈为默认空字典）"""
        metadata_file = os.path.join(self.cache_dir, "cache_metadata.json")
        if not os.path.exists(metadata_file):
            return

        try:
            import json

            with open(metadata_file, encoding="utf-8") as f:
                loaded = json.load(f)

            if isinstance(loaded, dict):
                self.cache_metadata.clear()
                self.cache_metadata.update(loaded)
            else:
                raise ValueError("缓存元数据格式错误")
        except Exception as e:
            # 自愈：损坏时重置为空，避免重复 WARN 噪声
            self.logger.warning(f"加载缓存元数据失败 {metadata_file}: {e}，将重置为空")
            self.cache_metadata.clear()
            try:
                import json

                with open(metadata_file, "w", encoding="utf-8") as f:
                    json.dump({}, f, ensure_ascii=False, indent=2)
            except Exception as reset_err:
                self.logger.warning(f"重置缓存元数据失败 {metadata_file}: {reset_err}")

    def _save_cache_metadata(self) -> None:
        """保存缓存元数据"""
        metadata_file = os.path.join(self.cache_dir, "cache_metadata.json")
        try:
            import json

            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(self.cache_metadata.copy(), f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.logger.warning(f"保存缓存元数据失败 {e}")

    def clear_cache(self, pattern: str | None = None) -> int:
        """清空缓存

        说明：当前实现为全量清空；pattern 保留为将来的精细化清理入口。
        """
        _ = pattern
        cleared = len(self.cache)
        self.cache.clear()
        self.cache_metadata.clear()
        self._cache.clear()
        self._save_cache_metadata()
        self.logger.info("缓存已清空")
        return cleared

    def get_cache_info(self) -> dict:
        """获取缓存信息"""
        total_size_mb = sum(meta.get("size", 0) for meta in self.cache_metadata.values()) / (
            1024 * 1024
        )

        return {
            "cache_count": len(self.cache),
            "total_size_mb": round(total_size_mb, 2),
            "max_size_mb": self.get_config_value("max_cache_size_mb", 1000),
            "expiry_days": self.get_config_value("cache_expiry_days", 7),
            "enabled": self.get_config_value("enable_cache", True),
        }

    # ========== IUnifiedDataManager 抽象方法实现 ==========

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        with_indicators: bool = False,
        indicator_configs: dict[str, Any] | None = None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """获取股票数据

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            with_indicators: 是否包含技术指标
            indicator_configs: 技术指标配置
            **kwargs: 其他参数

        Returns:
            股票数据DataFrame，失败时返回None
        """
        try:
            _ = source
            _ = frequency
            start_date_str = _normalize_date_arg(start_date)
            end_date_str = _normalize_date_arg(end_date)
            return self.load_stock_data(
                symbol=symbol,
                start_date=start_date_str,
                end_date=end_date_str,
                with_indicators=with_indicators,
                indicator_configs=indicator_configs
                if isinstance(indicator_configs, list)
                else None,
                use_cache=use_cache,
                force_refresh=force_refresh,
                **kwargs,
            )

        except Exception as e:
            self.logger.error(f"获取股票数据失败 {symbol}: {e}")
            return None

    def get_index_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        source: str | None = None,
        use_cache: bool = True,
        force_refresh: bool = False,
        **kwargs,
    ) -> pd.DataFrame | None:
        """获取指数数据

        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期
            source: 数据源
            use_cache: 是否使用缓存
            force_refresh: 是否强制刷新
            **kwargs: 其他参数

        Returns:
            指数数据DataFrame，失败时返回None
        """
        try:
            _ = source
            _ = frequency
            start_date_str = _normalize_date_arg(start_date)
            end_date_str = _normalize_date_arg(end_date)
            return self.load_index_data(
                symbol=symbol,
                start_date=start_date_str,
                end_date=end_date_str,
                use_cache=use_cache,
                force_refresh=force_refresh,
                **kwargs,
            )

        except Exception as e:
            self.logger.error(f"获取指数数据失败 {symbol}: {e}")
            return None

    @classmethod
    def get_data_path(cls, data_kind: str, asset_type: str, data_type: str) -> Path:
        """获取数据目录路径（脚本/索引器常用）。

        说明：路径 SSOT 由 `zinfra.config.path_settings.resolve_data_dir()` 提供。
        """
        return Path(resolve_data_dir()) / data_kind / asset_type / data_type

    def _get_legacy_symbol_csv_path(self, symbol: str, data_type: str = "stock") -> str:
        """旧口径：根据实例 base_path 推导 {symbol}.csv 的路径（仅用于旧逻辑/兼容）。"""
        return os.path.join(self.base_path, data_type, f"{symbol}.csv")

    def get_available_symbols(self, data_type: str = "stock") -> list[str]:
        """获取可用的股票/指数代码列表

        Args:
            data_type: 数据类型

        Returns:
            可用代码列表
        """
        try:
            data_dir = os.path.join(self.base_path, data_type)
            if not os.path.exists(data_dir):
                return []

            symbols = []
            for file in os.listdir(data_dir):
                if file.endswith(".csv"):
                    symbols.append(file[:-4])  # 移除.csv后缀

            return sorted(symbols)

        except Exception as e:
            self.logger.error(f"获取可用代码列表失败: {e}")
            return []

    def get_data_info(self, symbol: str, data_type: str = "stock") -> dict[str, Any]:
        """获取数据信息

        Args:
            symbol: 股票/指数代码
            data_type: 数据类型

        Returns:
            数据信息字典
        """
        try:
            data_path = self._get_legacy_symbol_csv_path(symbol, data_type)
            if not os.path.exists(data_path):
                return {}

            # 获取文件基本信息
            stat = os.stat(data_path)
            info = {
                "symbol": symbol,
                "data_type": data_type,
                "file_path": data_path,
                "file_size": stat.st_size,
                "last_modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            }

            # 尝试获取数据行数和列数
            try:
                df = pd.read_csv(data_path, nrows=1)
                info["columns"] = list(df.columns)

                # 获取总行数（不加载全部数据）
                with open(data_path) as f:
                    info["row_count"] = sum(1 for _ in f) - 1  # 减去标题行

            except Exception as e:
                self.logger.warning(f"获取数据详细信息失败 {symbol}: {e}")

            return info

        except Exception as e:
            self.logger.error(f"获取数据信息失败 {symbol}: {e}")
            return {}

    def add_technical_indicators(
        self,
        data: pd.DataFrame,
        indicator_configs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """添加技术指标

        Args:
            data: 原始数据
            indicator_configs: 技术指标配置

        Returns:
            包含技术指标的数据
        """
        try:
            _ = kwargs
            if data is None or data.empty:
                return data

            configs = indicator_configs or {
                "ma": {"periods": [5, 10, 20, 60]},
                "rsi": {"period": 14},
                "macd": {"fast": 12, "slow": 26, "signal": 9},
            }

            # 优先使用服务注册机制（如可用）
            try:
                from share.di import get_global_registry

                registry = get_global_registry()
                indicators_service = registry.get_service("technical_indicators_service")
                if indicators_service and hasattr(indicators_service, "get_technical_indicators"):
                    return indicators_service.get_technical_indicators(data, configs)
            except Exception:
                pass

            # 不再回退导入 zcore（zinfra -> zcore 分层违规）；由上层注册
            # share.di 的 `technical_indicators_service` 来提供实现。
            self.logger.warning(
                "technical_indicators_service 未注册，返回原始数据",
            )
            return data

        except Exception as e:
            self.logger.error(f"添加技术指标失败: {e}")
            return data

    def calculate_sma(
        self, data: pd.DataFrame | pd.Series, period: int = 20, column: str = "close"
    ) -> pd.Series:
        """计算简单移动平均线（兼容 period/window 口径）"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_sma"):
                return calculator.calculate_sma(series, window=period)
        except TypeError:
            # 兼容 span/period 不同参数名
            return (
                calculator.calculate_sma(series, period=period)
                if calculator
                else pd.Series(dtype=float, index=series.index)
            )
        except Exception as e:
            self.logger.error(f"SMA 计算失败: {e}")
        return pd.Series(dtype=float, index=series.index)

    def calculate_ema(
        self, data: pd.DataFrame | pd.Series, period: int = 20, column: str = "close"
    ) -> pd.Series:
        """计算指数移动平均线"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_ema"):
                return calculator.calculate_ema(series, span=period)
        except TypeError:
            return (
                calculator.calculate_ema(series, period=period)
                if calculator
                else pd.Series(dtype=float, index=series.index)
            )
        except Exception as e:
            self.logger.error(f"EMA 计算失败: {e}")
        # 最小回退实现
        try:
            return series.ewm(span=period).mean()
        except Exception:
            return pd.Series(dtype=float, index=series.index)

    def calculate_rsi(
        self, data: pd.DataFrame | pd.Series, period: int = 14, column: str = "close"
    ) -> pd.Series:
        """计算 RSI 指标"""
        series = self._ensure_series(data, column)
        calculator = self._get_indicator_calculator()
        try:
            if calculator and hasattr(calculator, "calculate_rsi"):
                return calculator.calculate_rsi(series, period=period)
        except Exception as e:
            self.logger.error(f"RSI 计算失败: {e}")
        # 简单回退实现
        try:
            delta = series.diff()
            gain = delta.where(delta > 0, 0.0)
            loss = (-delta.where(delta < 0, 0.0)).fillna(0.0)
            avg_gain = gain.rolling(window=period, min_periods=period).mean()
            avg_loss = loss.rolling(window=period, min_periods=period).mean()
            rs = avg_gain / (avg_loss + 1e-12)
            return 100.0 - (100.0 / (1.0 + rs))
        except Exception:
            return pd.Series(dtype=float, index=series.index)

    def validate_data(self, data: pd.DataFrame, data_type: str = "stock") -> bool:
        """验证数据质量

        Args:
            data: 待验证数据
            data_type: 数据类型

        Returns:
            验证是否通过
        """
        try:
            if data is None or data.empty:
                return False

            # 基本验证
            required_columns = {
                "stock": ["open", "high", "low", "close", "volume"],
                "index": ["open", "high", "low", "close"],
            }

            if data_type in required_columns:
                missing_cols = set(required_columns[data_type]) - set(data.columns)
                if missing_cols:
                    self.logger.warning(f"缺少必需列: {missing_cols}")
                    return False

            # 数据完整性检查
            if data.isnull().all().any():
                self.logger.warning("存在全空列")
                return False

            return True

        except Exception as e:
            self.logger.error(f"数据验证失败: {e}")
            return False

    def check_data_quality(self, data: pd.DataFrame) -> dict[str, Any]:
        """返回数据质量报告（缺失值/重复值等）"""
        try:
            if data is None or data.empty:
                return {"missing_values": 0, "duplicate_rows": 0, "empty": True}
            missing = int(data.isnull().sum().sum())
            duplicates = int(data.duplicated().sum())
            return {
                "missing_values": missing,
                "duplicate_rows": duplicates,
                "empty": False,
            }
        except Exception as e:
            self.logger.error(f"检查数据质量失败: {e}")
            return {"missing_values": 0, "duplicate_rows": 0, "empty": True}

    def register_custom_indicator(self, name: str, func: Callable[..., pd.Series]) -> None:
        """注册自定义指标函数"""
        if not callable(func):
            raise TypeError("自定义指标必须是可调用对象")
        self._custom_indicators[name] = func

    def calculate_custom_indicator(
        self, name: str, data: pd.DataFrame | pd.Series, **kwargs
    ) -> pd.Series:
        """计算自定义指标"""
        if name not in self._custom_indicators:
            raise KeyError(f"未注册的自定义指标: {name}")
        series = self._ensure_series(data)
        return self._custom_indicators[name](
            series if isinstance(data, pd.Series) else data, **kwargs
        )

    def _get_current_time(self) -> float:
        """返回当前时间戳（秒）"""
        return datetime.now().timestamp()

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值
        """
        return self.get_config_value(key, default)

    def get_backtest_data(
        self,
        symbols: list[str] | str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> pd.DataFrame | dict[str, pd.DataFrame]:
        """获取回测数据

        Args:
            symbols: 股票代码或代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            回测数据DataFrame或字典
        """
        try:
            if isinstance(symbols, str):
                # 单个股票
                data = self.load_stock_data(
                    symbol=symbols, start_date=start_date, end_date=end_date, **kwargs
                )
                return data if data is not None else pd.DataFrame()
            else:
                # 多个股票
                result = {}
                for symbol in symbols:
                    try:
                        data = self.load_stock_data(
                            symbol=symbol, start_date=start_date, end_date=end_date, **kwargs
                        )
                        if data is not None and not data.empty:
                            result[symbol] = data
                    except Exception as e:
                        self.logger.warning(f"加载回测数据失败 {symbol}: {e}")
                        continue

                return result

        except Exception as e:
            self.logger.error(f"获取回测数据失败: {e}")
            if isinstance(symbols, str):
                return pd.DataFrame()
            else:
                return {}

    def set_config(self, key: str, value: Any) -> None:
        """设置配置值

        Args:
            key: 配置键
            value: 配置值
        """
        try:
            # BaseManager 里 config 是只读 copy，真实存储在 _config
            self._config[key] = value

            self.logger.debug(f"设置配置 {key} = {value}")

        except Exception as e:
            self.logger.error(f"设置配置失败 {key}: {e}")

    # ========== UnifiedBaseManager 抽象方法实现 ==========

    def _initialize_impl(self) -> None:
        """具体初始化实现"""
        pass

    def _start_impl(self) -> None:
        """具体启动实现"""
        pass

    def _stop_impl(self) -> None:
        """具体停止实现"""
        pass

    def _post_stop(self) -> None:
        """停止后处理"""
        pass


# 向后兼容的别名
EnhancedDataManager = UnifiedDataManager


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
