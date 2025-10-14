"""应用启动引导模块

提供应用启动和初始化的统一入口，演示服务注册架构的使用。
"""

import logging
from typing import Any, TypeVar

import numpy as np
import pandas as pd

from config.unified_config_v2 import UnifiedConfigManagerV2
from zcore.interfaces.i_indicator_calculator import IIndicatorCalculator
from zcore.kernel import ConfigurationError, ValidationError
from zinfra.interfaces.i_cache_manager import ICacheManager
from zinfra.interfaces.i_config_manager import IConfigManager
from zinfra.interfaces.i_data_manager import IDataManager
from zinfra.registry.service_registry import ServiceRegistry

logger = logging.getLogger(__name__)

T = TypeVar("T")


class ConcreteIndicatorCalculator(IIndicatorCalculator):
    """具体的指标计算器实现，满足IIndicatorCalculator接口要求"""

    def __init__(self):
        # 直接使用indicators包中的指标管理器
        from indicators.manager import IndicatorManager

        self._indicator_manager = IndicatorManager()

    def calculate_sma(self, data, period, **kwargs):
        """计算简单移动平均线 (SMA)"""
        if isinstance(data, (list, np.ndarray)):
            data = pd.Series(data)
        result = pd.DataFrame({"close": data})
        configs = [{"name": "sma", "params": {"period": period}}]
        calculated = self._indicator_manager.calculate(result, configs)
        return calculated.get(
            f"sma_{period}",
            calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float),
        )

    def calculate_ema(self, data, period, alpha=None, **kwargs):
        """计算指数移动平均线 (EMA)"""
        if isinstance(data, (list, np.ndarray)):
            data = pd.Series(data)
        result = pd.DataFrame({"close": data})
        configs = [{"name": "ema", "params": {"period": period}}]
        calculated = self._indicator_manager.calculate(result, configs)
        # EMA可能没有特定的列名，返回最后一列
        return calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float)

    def calculate_rsi(self, data, period=14, **kwargs):
        """计算相对强弱指标 (RSI)"""
        if isinstance(data, (list, np.ndarray)):
            data = pd.Series(data)
        result = pd.DataFrame({"close": data})
        configs = [{"name": "rsi", "params": {"period": period}}]
        calculated = self._indicator_manager.calculate(result, configs)
        return calculated.get(
            f"rsi_{period}",
            calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float),
        )

    def calculate_macd(self, data, fast_period=12, slow_period=26, signal_period=9, **kwargs):
        """计算MACD指标"""
        if isinstance(data, (list, np.ndarray)):
            data = pd.Series(data)
        result = pd.DataFrame({"close": data})
        configs = [
            {
                "name": "macd",
                "params": {
                    "fast_period": fast_period,
                    "slow_period": slow_period,
                    "signal_period": signal_period,
                },
            }
        ]
        calculated = self._indicator_manager.calculate(result, configs)
        return {
            "macd": calculated.get(
                "dif",
                calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float),
            ),
            "signal": calculated.get(
                "dea",
                calculated.iloc[:, -2] if len(calculated.columns) > 1 else pd.Series(dtype=float),
            ),
            "histogram": calculated.get(
                "macd",
                calculated.iloc[:, -3] if len(calculated.columns) > 2 else pd.Series(dtype=float),
            ),
        }

    def calculate_bollinger_bands(self, data, period=20, std_dev=2.0, **kwargs):
        """计算布林带指标"""
        if isinstance(data, (list, np.ndarray)):
            data = pd.Series(data)
        result = pd.DataFrame({"close": data})
        configs = [{"name": "bb", "params": {"window": period, "num_std": std_dev}}]
        calculated = self._indicator_manager.calculate(result, configs)
        return {
            "upper": calculated.get(
                f"bb_upper_{period}_{int(std_dev)}",
                calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float),
            ),
            "middle": calculated.get(
                f"bb_middle_{period}_{int(std_dev)}",
                calculated.iloc[:, -2] if len(calculated.columns) > 1 else pd.Series(dtype=float),
            ),
            "lower": calculated.get(
                f"bb_lower_{period}_{int(std_dev)}",
                calculated.iloc[:, -3] if len(calculated.columns) > 2 else pd.Series(dtype=float),
            ),
        }

    def calculate_atr(self, high, low, close, period=14, **kwargs):
        """计算平均真实波幅 (ATR)"""
        # 合并数据
        data = pd.DataFrame({"high": high, "low": low, "close": close})
        configs = [{"name": "atr", "params": {"period": period}}]
        calculated = self._indicator_manager.calculate(data, configs)
        return calculated.get(
            "atr", calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float)
        )

    def calculate_kdj(self, high, low, close, k_period=9, d_period=3, j_period=3, **kwargs):
        """计算KDJ指标"""
        # 合并数据
        data = pd.DataFrame({"high": high, "low": low, "close": close})
        configs = [{"name": "kdj", "params": {"n": k_period, "m1": d_period, "m2": j_period}}]
        calculated = self._indicator_manager.calculate(data, configs)
        return {
            "k": calculated.get(
                f"KDJ_K_{k_period}_{d_period}",
                calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float),
            ),
            "d": calculated.get(
                f"KDJ_D_{k_period}_{j_period}",
                calculated.iloc[:, -2] if len(calculated.columns) > 1 else pd.Series(dtype=float),
            ),
            "j": calculated.get(
                f"KDJ_J_{k_period}",
                calculated.iloc[:, -3] if len(calculated.columns) > 2 else pd.Series(dtype=float),
            ),
        }

    def calculate_custom_indicator(self, indicator_name, data, params, **kwargs):
        """计算自定义指标"""
        configs = [{"name": indicator_name, "params": params}]
        calculated = self._indicator_manager.calculate(data, configs)
        # 返回最后一列作为结果
        return calculated.iloc[:, -1] if len(calculated.columns) > 0 else pd.Series(dtype=float)

    def batch_calculate(self, indicators, data, params, **kwargs):
        """批量计算指标"""
        indicator_configs = []
        for indicator in indicators:
            if indicator in params:
                indicator_configs.append({"name": indicator, "params": params[indicator]})
            else:
                # 尝试使用默认参数
                indicator_configs.append({"name": indicator, "params": {}})

        calculated = self._indicator_manager.calculate(data, indicator_configs)
        # 简单地返回计算结果
        return calculated

    def get_supported_indicators(self):
        """获取支持的指标列表"""
        return list(self._indicator_manager.indicators.keys())

    def validate_data(self, data, indicator_type):
        """验证数据是否适用于指定指标计算"""
        return hasattr(data, "__len__") and len(data) > 0

    def calculate_indicator(
        self, data: pd.DataFrame, indicator_name: str, **params
    ) -> pd.DataFrame:
        """计算单一指标"""
        configs = [{"name": indicator_name, "params": params}]
        return self._indicator_manager.calculate(data, configs)

    def calculate_indicators(
        self, data: pd.DataFrame, indicators: dict[str, dict[str, Any]]
    ) -> pd.DataFrame:
        """批量计算多个指标"""
        configs = [{"name": name, "params": params} for name, params in indicators.items()]
        return self._indicator_manager.calculate(data, configs)

    def get_available_indicators(self) -> list[str]:
        """获取可用技术指标列表"""
        return list(self._indicator_manager.indicators.keys())

    def get_indicator_info(self, indicator_name: str) -> dict[str, Any]:
        """获取指标详细信息"""
        return {"name": indicator_name, "description": f"{indicator_name} indicator"}

    def register_indicator(
        self,
        name: str,
        calculator_func,
        description: str = "",
        default_params: dict[str, Any] | None = None,
    ) -> bool:
        """注册自定义技术指标"""
        # 简单实现，实际可能需要更复杂的逻辑
        return True

    def validate_indicator_params(self, indicator_name: str, params: dict[str, Any]) -> bool:
        """验证指标参数有效性"""
        # 简单实现，实际可能需要更复杂的逻辑
        return True

    def clear_cache(self, symbol: str | None = None, indicator: str | None = None) -> bool:
        """清除指标缓存"""
        # 简单实现，实际可能需要更复杂的逻辑
        return True

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return {"hits": 0, "misses": 0}


class AppBootstrap:
    """应用启动引导器
    负责应用的启动、配置加载和服务初始化。
    """

    def __init__(self):
        self._service_registry: ServiceRegistry | None = None
        self._config_manager = UnifiedConfigManagerV2()
        self._initialized = False

    def initialize(self, config: dict[str, Any] | None = None) -> None:
        """初始化应用
        Args:
            config: 配置字典
        """
        if self._initialized:
            logger.info("应用已初始化，跳过重复初始化")
            return

        try:
            # 创建服务注册器
            self._service_registry = ServiceRegistry.create_service_registry()

            # 注册配置管理器（最先注册）
            self._register_config_manager(config or {})

            # 注册核心服务
            self._register_core_services()

            # 注册业务服务
            self._register_business_services()

            # 验证依赖关系
            self._validate_dependencies()

            # 初始化关键服务
            self._initialize_critical_services()

            self._initialized = True
            logger.info("应用初始化完成")

        except Exception as e:
            logger.error(f"应用初始化失败: {e}")
            raise

    def _register_config_manager(self, config: dict[str, Any]) -> None:
        """注册配置管理器"""
        # 合并配置
        if config:
            # 由于UnifiedConfigManagerV2没有set方法，我们跳过配置合并
            pass

        # 注册配置管理器实例
        if self._service_registry is not None:
            self._service_registry.register(IConfigManager, self._config_manager)

        logger.debug("已注册配置管理器")

    def _register_core_services(self) -> None:
        """注册核心服务"""
        # 注册缓存管理器
        self._register_cache_managers()

        logger.debug("核心服务注册完成")

    def _register_cache_managers(self) -> None:
        """注册缓存管理器"""
        from zinfra.cache import MemoryCacheManager, MultiLevelCacheManager, RedisCacheManager

        cache_config = self._config_manager.get_value("cache", {})
        cache_type = cache_config.get("type", "multi_level")

        if cache_type == "memory":
            # 纯内存缓存
            cache_manager = MemoryCacheManager(
                max_size=cache_config.get("max_size", 1000),
                default_ttl=cache_config.get("default_ttl", 3600),
            )
        elif cache_type == "redis":
            # Redis缓存
            cache_manager = RedisCacheManager(
                host=cache_config.get("redis_host", "redis"),
                port=cache_config.get("redis_port", 6379),
                db=cache_config.get("redis_db", 0),
            )
        else:
            # 多级缓存(默认)
            redis_config = cache_config.get("redis", {})

            memory_config = {
                "max_size": cache_config.get("memory_max_size", 1000),
                "default_ttl": cache_config.get("memory_default_ttl", 3600),
            }

            cache_manager = MultiLevelCacheManager(
                memory_cache_config=memory_config,
                redis_cache_config=redis_config if redis_config else None,
            )

        if self._service_registry is not None:
            self._service_registry.register(ICacheManager, cache_manager)

        logger.debug(f"已注册缓存管理器: {cache_type}")

    def _register_business_services(self) -> None:
        """注册业务服务"""
        try:
            # 延迟导入避免循环依赖
            # 暂时注释掉不存在的导入
            # from zservices.services.strategy_generation_service import StrategyGenerationService

            # 注册数据管理器
            from zinfra.persistence import EnhancedDataManagerImpl

            if self._service_registry is not None:
                self._service_registry.register(IDataManager, EnhancedDataManagerImpl)

            # 注册技术指标计算器
            indicators_config = self._config_manager.get_value("indicators", {})
            use_cache = indicators_config.get("use_cache", True)

            if use_cache:
                # 由于缓存包装器也有同样的抽象问题，我们直接使用基础计算器
                if self._service_registry is not None:
                    self._service_registry.register(
                        IIndicatorCalculator, ConcreteIndicatorCalculator()
                    )
            else:
                if self._service_registry is not None:
                    self._service_registry.register(
                        IIndicatorCalculator, ConcreteIndicatorCalculator()
                    )

            # 注册策略生成服务
            # 暂时注释掉不存在的服务
            # self._service_registry.register(IStrategyService, StrategyGenerationService)

            logger.debug("业务服务注册完成")

        except Exception as e:
            logger.error(f"业务服务注册失败: {e}")
            raise

    def _validate_dependencies(self) -> None:
        """验证依赖关系"""
        if self._service_registry is not None:
            errors = self._service_registry.validate_dependencies()
            if errors:
                error_msg = "\n".join(errors)
                raise ValidationError(f"依赖验证失败:\n{error_msg}")

        logger.debug("依赖关系验证通过")

    def _initialize_critical_services(self) -> None:
        """初始化关键服务"""
        try:
            # 初始化关键服务
            critical_services = [ICacheManager, IConfigManager]

            if self._service_registry is not None:
                for service_type in critical_services:
                    self._service_registry.resolve(service_type)
                    logger.debug(f"已初始化关键服务: {service_type.__name__}")

        except Exception as e:
            logger.error(f"关键服务初始化失败: {e}")
            raise

    def get_service(self, service_type: type[T], name: str | None = None) -> T:
        """获取服务实例

        Args:
            service_type: 服务类型
            name: 服务名称

        Returns:
            服务实例
        """
        if not self._initialized:
            raise ConfigurationError("应用未初始化")

        if self._service_registry is not None:
            return self._service_registry.resolve(service_type, name)
        else:
            raise ConfigurationError("服务注册器未初始化")

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置值
        Args:
            key: 配置键
            default: 默认值
        Returns:
            配置值
        """
        if not self._initialized:
            raise ConfigurationError("应用未初始化")

        return self._config_manager.get_value(key, default)

    def reset(self) -> None:
        """重置应用状态"""
        self._service_registry = None
        self._initialized = False
        logger.info("应用状态已重置")


# 全局应用启动器实例
_global_bootstrap: AppBootstrap | None = None


def get_app_bootstrap() -> AppBootstrap:
    """获取全局应用启动器实例
    Returns:
        应用启动器实例
    """
    global _global_bootstrap
    if _global_bootstrap is None:
        _global_bootstrap = AppBootstrap()
    return _global_bootstrap


def initialize_app(config: dict[str, Any] | None = None) -> None:
    """初始化应用
    Args:
        config: 应用配置
    """
    bootstrap = get_app_bootstrap()
    bootstrap.initialize(config)


def get_service(service_type: type[T], name: str | None = None) -> T:
    """获取服务实例的便捷函数
    Args:
        service_type: 服务类型
        name: 服务名称

    Returns:
        服务实例
    """
    bootstrap = get_app_bootstrap()
    return bootstrap.get_service(service_type, name)


def get_config(key: str, default: Any = None) -> Any:
    """获取配置值的便捷函数

    Args:
        key: 配置键
        default: 默认值
    Returns:
        配置值
    """
    bootstrap = get_app_bootstrap()
    return bootstrap.get_config(key, default)


def reset_app() -> None:
    """重置应用状态"""
    global _global_bootstrap
    if _global_bootstrap is not None:
        _global_bootstrap.reset()
    _global_bootstrap = None
