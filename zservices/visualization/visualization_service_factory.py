#!/usr/bin/env python3
"""可视化服务工厂类

提供可视化服务的单例工厂实现，遵循项目统一架构设计，支持配置驱动的服务创建和依赖注入。
"""

import threading
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, ClassVar, Protocol, cast, overload

from zinfra.base.factory_base import SingletonFactory

if TYPE_CHECKING:
    from config.unified_config_v2 import UnifiedConfigManagerV2

JsonDict = dict[str, object]


class _ConfigManagerLike(Protocol):
    def get_config(self, key: str, default: object | None = None) -> object: ...


class _VisualizationServiceLike(Protocol):
    def initialize(self) -> bool: ...

    def shutdown(self) -> None: ...


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def get_config_manager() -> "UnifiedConfigManagerV2":
    """兼容性入口：获取全局配置管理器（供单测 patch）。"""
    from config.unified_config_v2 import config_manager as _config_manager

    return _config_manager


class _HybridGetInstance:
    """让同名 get_instance 同时满足：

    - `VisualizationServiceFactory.get_instance()` 返回工厂单例（测试契约要求）；
    - `factory.get_instance()` 返回服务实例（测试契约要求）。

    说明：使用 descriptor 避免与 BaseFactory.get_instance(key, ...) 语义冲突。
    """

    @overload
    def __get__(
        self,
        obj: None,
        objtype: type["VisualizationServiceFactory"],
    ) -> Callable[[], "VisualizationServiceFactory"]: ...

    @overload
    def __get__(
        self,
        obj: "VisualizationServiceFactory",
        objtype: type["VisualizationServiceFactory"] | None = None,
    ) -> Callable[..., _VisualizationServiceLike]: ...

    def __get__(
        self,
        obj: "VisualizationServiceFactory | None",
        objtype: type["VisualizationServiceFactory"] | None = None,
    ) -> Callable[[], "VisualizationServiceFactory"] | Callable[..., _VisualizationServiceLike]:
        # class access: VisualizationServiceFactory.get_instance()
        if obj is None:

            def _get_factory_singleton() -> "VisualizationServiceFactory":
                cls = objtype
                if cls is None:
                    raise TypeError("get_instance descriptor requires owner class")
                if cls._instance is None:
                    cls._instance = cls()
                return cls._instance

            return _get_factory_singleton

        # instance access: factory.get_instance()
        def _get_service_instance(
            self: object | None = None,
            config: Mapping[str, object] | None = None,
            config_manager: _ConfigManagerLike | None = None,
            **kwargs: object,
        ) -> _VisualizationServiceLike:
            factory = obj
            return factory.get_or_create_service(
                config=config, config_manager=config_manager, **kwargs
            )

        return _get_service_instance


class VisualizationServiceFactory(SingletonFactory[_VisualizationServiceLike]):
    """可视化服务工厂类

    继承自SingletonFactory，提供可视化服务的单例工厂实现，支持：
    - 配置驱动的服务创建
    - 依赖注入管理
    - 服务生命周期管理
    """

    _instance: ClassVar["VisualizationServiceFactory | None"] = None
    get_instance: ClassVar[_HybridGetInstance]

    def __init__(self) -> None:
        """初始化可视化服务工厂

        设置工厂名称和默认配置
        """
        # 单例：避免重复初始化覆盖状态
        if getattr(self, "_factory_initialized", False):
            return
        super().__init__(name="VisualizationServiceFactory")
        self.factory_name = "visualization_service_factory"
        self._service_instance: _VisualizationServiceLike | None = None
        # unit tests 兼容别名
        self._service: _VisualizationServiceLike | None = None
        self._service_lock = threading.Lock()
        self._factory_initialized = True

    def __new__(cls, *args: object, **kwargs: object) -> "VisualizationServiceFactory":
        # 工厂本身单例（测试契约期望 `VisualizationServiceFactory()` 返回同一实例）
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    # 注意：这里用 descriptor 覆盖 BaseFactory.get_instance(key, ...) 的含义，满足历史契约测试
    get_instance = _HybridGetInstance()

    def get_or_create_service(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: _ConfigManagerLike | None = None,
        **kwargs: object,
    ) -> _VisualizationServiceLike:
        """获取或创建可视化服务实例。"""
        if self._service_instance is None:
            self._service_instance = self._create_instance(
                config=config,
                config_manager=config_manager,
                **kwargs,
            )
        return self._service_instance

    def _get_or_create_service(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: _ConfigManagerLike | None = None,
        **kwargs: object,
    ) -> _VisualizationServiceLike:
        """Backward-compatible private alias for legacy callers."""
        return self.get_or_create_service(
            config=config, config_manager=config_manager, **kwargs
        )

    def reset_service(self) -> None:
        """重置服务实例（用于测试/迁移期）。"""
        self._service_instance = None
        self._service = None

    # ========== unit tests / legacy API ==========

    def create_service(self) -> _VisualizationServiceLike:
        """创建/获取可视化服务（测试期兼容入口）。"""
        if self._service is not None:
            return self._service

        with self._service_lock:
            if self._service is not None:
                return self._service

            # 单测可能直接写入 `factory._service = None` 以强制重建：保持行为一致
            self._service_instance = None

            cfg_manager: _ConfigManagerLike | None = None
            try:
                cfg_manager = get_config_manager()
            except (RuntimeError, TypeError, ValueError, AttributeError):
                cfg_manager = None

            cfg: JsonDict | None = None
            if cfg_manager is not None and hasattr(cfg_manager, "get_config"):
                try:
                    loaded = cfg_manager.get_config("visualization_service")
                    cfg = _dict_value(loaded) if isinstance(loaded, dict) else None
                except (RuntimeError, TypeError, ValueError, AttributeError):
                    cfg = None

            # 已经显式加载了 cfg，避免 service 侧再次读取配置造成重复 get_config 调用
            service = self.get_instance(config=cfg, config_manager=None)
            self._service = service
            return service

    def get_config(self) -> JsonDict:
        """获取工厂配置

        Returns:
            JsonDict: 工厂配置字典
        """
        return {
            "service_class": "VisualizationService",
            "default_config": {
                "chart_types": {
                    "line": {"enabled": True, "default_style": "modern"},
                    "bar": {"enabled": True, "default_style": "modern"},
                    "scatter": {"enabled": True, "default_style": "modern"},
                    "pie": {"enabled": True, "default_style": "modern"},
                },
                "performance": {
                    "enable_caching": True,
                    "cache_ttl": 300,
                    "max_concurrent_renders": 5,
                },
                "rendering": {
                    "default_width": 800,
                    "default_height": 600,
                    "quality": "high",
                },
            },
            "dependencies": {
                "config_manager": None,
                "logger": None,
            },
        }

    # 契约别名（历史命名）
    def get_service_config(self) -> JsonDict:
        return self.get_config()

    def validate_service_config(self, config: Mapping[str, object]) -> bool:
        return self.validate_config(config)

    def _create_instance(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: _ConfigManagerLike | None = None,
        **kwargs: object,
    ) -> _VisualizationServiceLike:
        """创建可视化服务实例

        Args:
            config: 配置字典
            config_manager: 配置管理器实例
            **kwargs: 其他初始化参数

        Returns:
            可视化服务实例
        """
        try:
            from .visualization_service import VisualizationService

            # 合并配置
            merged_config = self._merge_config(config)

            # 创建服务实例
            service = VisualizationService(
                config=merged_config,
                config_manager=cast("UnifiedConfigManagerV2 | None", config_manager),
                **kwargs,
            )

            # 初始化服务
            service.initialize()

            self._logger.info("可视化服务实例创建成功")
            return service

        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("创建可视化服务实例失败: %s", e)
            raise

    def _merge_config(self, user_config: Mapping[str, object] | None = None) -> JsonDict:
        """合并配置

        Args:
            user_config: 用户提供的配置

        Returns:
            合并后的配置字典
        """
        factory_config = self.get_config()
        default_config = _dict_value(factory_config.get("default_config"))

        if user_config is None:
            return default_config

        # 深度合并配置
        merged_config = default_config.copy()
        self._deep_merge(merged_config, user_config)

        return merged_config

    def _deep_merge(self, base: JsonDict, update: Mapping[str, object]) -> None:
        """深度合并字典

        Args:
            base: 基础字典
            update: 更新字典
        """
        for key, value in update.items():
            base_value = base.get(key)
            if isinstance(base_value, dict) and isinstance(value, dict):
                nested = _dict_value(base_value)
                self._deep_merge(nested, _dict_value(value))
                base[str(key)] = nested
            else:
                base[str(key)] = value

    def validate_config(self, config: Mapping[str, object]) -> bool:
        """验证配置

        Args:
            config: 配置字典

        Returns:
            bool: 配置是否有效
        """
        try:
            # 先与默认配置合并，避免调用方仅提供增量时触发缺少必需项
            merged_config = self._merge_config(config)

            # 验证必需的配置项
            required_keys = ["chart_types", "performance", "rendering"]
            for key in required_keys:
                if key not in merged_config:
                    self._logger.warning("配置验证失败: 缺少必需的配置项 %s", key)
                    return False

            # 验证图表类型配置
            chart_types = merged_config.get("chart_types", {})
            if not isinstance(chart_types, dict):
                self._logger.warning("配置验证失败: chart_types 必须是字典")
                return False

            # 验证性能配置
            performance = merged_config.get("performance", {})
            if not isinstance(performance, dict):
                self._logger.warning("配置验证失败: performance 必须是字典")
                return False

            # 验证渲染配置
            rendering = merged_config.get("rendering", {})
            if not isinstance(rendering, dict):
                self._logger.warning("配置验证失败: rendering 必须是字典")
                return False

            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("配置验证失败: %s", e)
            return False

    def get_service_info(self) -> JsonDict:
        """获取服务信息

        Returns:
            服务信息字典
        """
        return {
            "factory_name": self.factory_name,
            "service_class": "VisualizationService",
            "description": "可视化服务工厂，提供统一的可视化服务管理",
            "supported_config_keys": ["chart_types", "performance", "rendering"],
            "dependencies": ["config_manager", "logger"],
        }

    def cleanup(self) -> None:
        """清理工厂资源

        清理工厂管理的所有服务实例和资源
        """
        try:
            # 清理所有服务实例
            for instance_key in list(self._instances.keys()):
                instance = self._instances[instance_key]
                if hasattr(instance, "shutdown"):
                    instance.shutdown()

            # 清空实例字典
            self._instances.clear()

            self._logger.info("可视化服务工厂清理完成")

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self._logger.error("可视化服务工厂清理失败: %s", e)


# 便捷函数
def get_visualization_service_factory() -> VisualizationServiceFactory:
    """获取可视化服务工厂实例

    Returns:
        可视化服务工厂实例
    """
    return VisualizationServiceFactory.get_instance()
