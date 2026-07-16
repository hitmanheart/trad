"""
文件路径：zinfra/persistence/unified_data_manager_config_mixin.py
文件名：unified_data_manager_config_mixin.py
主要职责：UnifiedDataManager 的拆分实现（从 unified_data_manager.py 超大文件拆分，保持语义不变）。
"""


"""统一数据管理器
整合UnifiedDataManager和BacktestDataManager的功能, 提供:
1. 统一的数据加载和保存接口
2. 智能缓存管理
3. 技术指标集
4. 数据预处理和验证
"""

import logging
import os
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Protocol, cast

import pandas as pd

from share.interfaces import IIndicatorCalculator
from share.interfaces.i_cache_manager import ICacheManager

# 全局实例变量（单例模式）
JsonDict = dict[str, object]
JsonNestedDict = dict[str, JsonDict]


def _indicator_param_dict(configs: object) -> JsonNestedDict:
    if not isinstance(configs, Mapping):
        return {}

    params: JsonNestedDict = {}
    for raw_name, raw_config in configs.items():
        if not isinstance(raw_name, str):
            continue
        if isinstance(raw_config, Mapping):
            params[raw_name] = {
                str(config_key): config_value for config_key, config_value in raw_config.items()
            }
        else:
            params[raw_name] = {}
    return params


class IndicatorBatchAdapter(Protocol):
    def calculate_indicators(
        self,
        data: pd.DataFrame,
        configs: object,
        symbol: object | None = None,
        use_cache: bool = True,
    ) -> pd.DataFrame: ...

    def add_basic_indicators(self, data: pd.DataFrame) -> pd.DataFrame: ...

    def calculate_batch_indicators(self, **kwargs: object) -> dict[str, object]: ...


class _TechnicalIndicatorsAdapter:
    def __init__(
        self,
        calculator: object | None,
    ) -> None:
        self._calculator = calculator

    def calculate_indicators(
        self,
        data: pd.DataFrame,
        configs: object,
        symbol: object | None = None,
        use_cache: bool = True,
    ) -> pd.DataFrame:
        _ = symbol
        _ = use_cache
        params = configs if isinstance(configs, dict) else {}
        calculator = self._calculator
        if calculator is not None and hasattr(calculator, "calculate_indicators"):
            result_data = calculator.calculate_indicators(data, params)
            return result_data if isinstance(result_data, pd.DataFrame) else data
        if isinstance(calculator, IIndicatorCalculator):
            input_data: JsonDict = {"data": data}
            batch_params = _indicator_param_dict(params)
            result = calculator.batch_calculate(
                indicators=list(batch_params.keys()),
                data=input_data,
                params=batch_params,
            )
            result_data = result.get("data")
            return result_data if isinstance(result_data, pd.DataFrame) else data
        return data

    def add_basic_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        default_configs = {
            "ma": {"periods": [5, 10, 20, 60]},
            "rsi": {"period": 14},
            "macd": {"fast": 12, "slow": 26, "signal": 9},
        }
        return self.calculate_indicators(data, default_configs)

    def calculate_batch_indicators(self, **kwargs: object) -> dict[str, object]:
        data = kwargs.get("data")
        configs = kwargs.get("configs") or {}
        if not isinstance(data, pd.DataFrame):
            return {}
        result = self.calculate_indicators(data, configs)
        return {"data": result}


class _DummyIndicators:
    def calculate_indicators(
        self,
        data: pd.DataFrame,
        configs: object,
        symbol: object | None = None,
        use_cache: bool = True,
    ) -> pd.DataFrame:
        _ = configs
        _ = symbol
        _ = use_cache
        return data

    def add_basic_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        return data

    def calculate_batch_indicators(self, **kwargs: object) -> dict[str, object]:
        return {}


class UnifiedDataManagerConfigMixin:
    if TYPE_CHECKING:
        _config: JsonDict
        logger: logging.Logger
        base_path: str
        cache_dir: str
        data_cache_dir: str
        data_loader: object | None
        _technical_indicators: IndicatorBatchAdapter | None
        _custom_indicators: dict[str, Callable[..., pd.Series]]
        _initializing_loader: bool
        config_manager: object | None
        cache: ICacheManager

        def _load_cache_metadata(self) -> None: ...

    def __init__(
        self,
        base_path: str | None = None,
        cache_dir: str | None = None,
        data_loader: object | None = None,
        config: JsonDict | None = None,
        config_manager: object | None = None,
        logger: object | None = None,
        **kwargs: object,
    ) -> None:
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
        base_init = cast(Callable[..., None], super().__init__)
        base_init(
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

    def get_config_value(self, key: str, default: object = None) -> object:
        """获取配置值

        Args:
            key: 配置键
            default: 默认值

        Returns:
            配置值或默认值
        """
        return self._config.get(key, default)

    @property
    def config(self) -> JsonDict:
        """获取配置（重写父类方法以确保线程安全契约）

        Returns:
            配置字典（同一个对象引用）
        """
        return self._config

    def _get_default_config(self) -> JsonDict:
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

    def _get_data_sources_config(self) -> JsonDict:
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
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("获取数据源配置失败 %s", e)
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
        except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("创建 Tushare 加载器失败 %s", e)
            return None

    def _resolve_storage_paths(self, **kwargs: object) -> tuple[str, str]:
        base_path_arg = kwargs.get("base_path")
        cache_dir_arg = kwargs.get("cache_dir")
        base_path = base_path_arg if isinstance(base_path_arg, str) else None
        cache_dir = cache_dir_arg if isinstance(cache_dir_arg, str) else None

        configured_base_path = self.get_config_value("base_path", "temp/unified_data_manager")
        configured_cache_dir = self.get_config_value(
            "cache_dir",
            "temp/cache/unified_data_manager",
        )
        resolved_base_path = base_path or (
            configured_base_path if isinstance(configured_base_path, str) else "temp/unified_data_manager"
        )
        resolved_cache_dir = cache_dir or (
            configured_cache_dir if isinstance(configured_cache_dir, str) else "temp/cache/unified_data_manager"
        )
        return resolved_base_path, resolved_cache_dir

    def _initialize_data_loader(self, data_loader: object | None) -> None:
        if data_loader is not None:
            self.data_loader = data_loader
            return

        if hasattr(self, "_initializing_loader"):
            self.logger.warning("检测到数据加载器初始化递归，使用默认配置")
            self.data_loader = None
            return

        self._initializing_loader = True
        try:
            from zinfra.config.data_source_helper import DataSourceHelper
            from zinfra.persistence.data_loader_factory import resolve_data_loader_factory

            preferred_source = DataSourceHelper.get_preferred_data_source("stock_basic")
            self.logger.info("UnifiedDataManager使用数据源 %s", preferred_source)

            try:
                factory = resolve_data_loader_factory(owner=self)
                self.data_loader = factory.get_loader(preferred_source)

                if self.data_loader is None:
                    available_loaders = factory.get_available_loaders()
                    if available_loaders:
                        fallback_source = available_loaders[0]
                        self.logger.info("首选数据源不可用，使用备用数据源 %s", fallback_source)
                        self.data_loader = factory.get_loader(fallback_source)

                if self.data_loader is not None:
                    loader_name = type(self.data_loader).__name__
                    self.logger.info("成功通过DataLoaderFactory创建数据加载器 %s", loader_name)
                else:
                    self.logger.warning("DataLoaderFactory无法创建任何数据加载器")

            except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning("通过DataLoaderFactory创建数据加载器失败 %s，将使用None", e)
                self.data_loader = None

        finally:
            if hasattr(self, "_initializing_loader"):
                delattr(self, "_initializing_loader")

    def _initialize_cache_manager(self) -> None:
        from zinfra.persistence.cache_strategy_manager import resolve_cache_strategy_manager

        cache_strategy_manager = resolve_cache_strategy_manager(owner=self)
        cache_manager = cache_strategy_manager.get_cache_manager("data")
        if cache_manager is None:
            raise RuntimeError("cache strategy manager returned None for 'data' cache manager")
        self.cache = cache_manager

    def _resolve_indicator_calculator(self) -> object | None:
        candidate = getattr(self, "_indicator_calculator", None)
        return candidate

    def _get_indicator_calculator(self) -> IIndicatorCalculator | None:
        """Return the calculator injected by the composition root."""
        calculator = self._resolve_indicator_calculator()
        return cast(IIndicatorCalculator, calculator) if calculator is not None else None

    def _initialize(
        self,
        **kwargs: object,
    ) -> None:
        """初始化增强数据管理器

        Args:
            base_path: 数据存储基础路径
            cache_dir: 缓存目录路径
            data_loader: 数据加载器实例（用于回测功能）
            **kwargs: 其他初始化参数

        """
        data_loader = kwargs.get("data_loader")
        self._indicator_calculator = kwargs.get("indicator_calculator")
        self.base_path, self.cache_dir = self._resolve_storage_paths(**kwargs)
        self._initialize_data_loader(data_loader)

        # 初始化技术指标管理器（延迟加载）
        self._technical_indicators = None

        # 缓存管理
        # SSOT: 生产链路直接依赖 ICacheManager（share.interfaces.i_cache_manager）
        # 迁移原则：不再通过 dict-like shim 扩大导入面/兼容面；缺失时 fail-fast 暴露问题。
        self._initialize_cache_manager()

        # cache_metadata 保持为本地 dict + cache_metadata.json 落盘，不与 ICacheManager 混用。
        # 原因：避免"缓存实现 + 元数据落盘"双重入口叠加带来的脑裂与隐式行为。
        self.cache_metadata: dict[str, JsonDict] = {}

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

    def _on_config_updated(self, config_updates: Mapping[str, object]) -> None:
        """配置更新回调"""
        # 如果基础路径或缓存目录发生变化，重新初始化相关组件
        if "base_path" in config_updates:
            base_path = config_updates["base_path"]
            if not isinstance(base_path, str):
                raise ValueError("base_path 配置必须是字符串")
            self.base_path = base_path
            self.logger.info("基础路径已更改 %s", self.base_path)

        if "cache_dir" in config_updates:
            cache_dir = config_updates["cache_dir"]
            if not isinstance(cache_dir, str):
                raise ValueError("cache_dir 配置必须是字符串")
            self.cache_dir = cache_dir
            self.data_cache_dir = os.path.join(self.cache_dir, "backtest")
            os.makedirs(self.cache_dir, exist_ok=True)
            os.makedirs(self.data_cache_dir, exist_ok=True)
            self.logger.info("缓存目录已更改 %s", self.cache_dir)

        # 如果技术指标配置发生变化，重新初始化技术指标
        if "enable_indicators" in config_updates or "default_indicators" in config_updates:
            # 重置技术指标，下次访问时会重新初始化
            self._technical_indicators = None
            self.logger.info("技术指标配置已更新，将在下次使用时重新加载")

    def _perform_health_check(self) -> JsonDict:
        """执行子类特定的健康检查"""
        health_info: JsonDict = {"subclass_health": "ok"}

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

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            health_info["health_check_error"] = str(e)
            health_info["subclass_health"] = "error"

        return health_info

    def _init_technical_indicators(self):
        """延迟初始化技术指标管理器"""
        try:
            # 分层强约束：zinfra 禁止通过动态导入/字符串导入绕过 Import Linter。
            # 指标能力应由上层通过主 DI 容器注册 IIndicatorCalculator 提供。
            indicator_calculator = self._resolve_indicator_calculator()
            if indicator_calculator is None:
                self.logger.warning("IIndicatorCalculator 未注册，使用 DummyIndicators")

            self._technical_indicators = _TechnicalIndicatorsAdapter(
                indicator_calculator,
            )

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("技术指标初始化失败，使用 DummyIndicators: %s", e)
            self._technical_indicators = _DummyIndicators()

    @property
    def technical_indicators(self) -> IndicatorBatchAdapter:
        """技术指标管理器属性- 延迟加载"""
        if self._technical_indicators is None:
            self._init_technical_indicators()
        return cast(IndicatorBatchAdapter, self._technical_indicators)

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
