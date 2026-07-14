#!/usr/bin/env python3
"""可视化服务类

提供统一的可视化功能接口，继承ServiceGovernanceBase基类，支持多种可视化类型和配置驱动的图表生成。
核心功能:
1. 进化可视化服务
2. 系统可视化服务
3. 图表配置管理
4. 可视化数据处理
5. 导出和缓存功能
"""

import time
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, cast

from zcore.rules.governance.service_base import ServiceGovernanceBase, _AuditServiceLike
from zinfra.logging import get_logger

if TYPE_CHECKING:
    from config.unified_config_v2 import UnifiedConfigManagerV2

logger = get_logger(__name__)
JsonDict = dict[str, object]


def _dict_value(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _float_value(value: object, default: float) -> float:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class VisualizationService(ServiceGovernanceBase):
    """可视化服务类

    继承自ServiceGovernanceBase，提供统一的可视化功能接口，支持：
    - 多种图表类型的渲染
    - 配置驱动的可视化生成
    - 性能优化和缓存管理
    - 错误处理和重试机制
    """

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: "UnifiedConfigManagerV2 | None" = None,
        **kwargs: object,
    ) -> None:
        """初始化可视化服务

        Args:
            config: 配置字典
            config_manager: 配置管理器实例
            **kwargs: 其他初始化参数
        """
        # 初始化基类
        audit_service = kwargs.pop("audit_service", None)
        super().__init__(
            "visualization_service",
            config_manager=config_manager,
            audit_service=cast(_AuditServiceLike | None, audit_service),
        )

        # 加载/合并配置：
        # - 若显式传入 config，则不再二次从 config_manager 拉取（避免重复 IO/便于测试断言）
        # - 否则从 config_manager 获取；失败时回退默认配置
        loaded: JsonDict
        if isinstance(config, dict) and config:
            loaded = {}
        else:
            loaded = self._load_config()

        merged = dict(loaded)
        if config is not None:
            merged.update(config)
        self._config = merged or self._get_default_config()

        # 初始化可视化组件与状态
        self._visualization_components: dict[str, object] = {}
        self._evolution_visualization_factory: object | None = kwargs.get(
            "evolution_visualization_factory"
        )
        self._evolution_visualization: object | None = kwargs.get("evolution_visualization")
        self._cache: dict[str, tuple[object, float]] = {}
        self._cache_hits = 0
        self._cache_misses = 0
        self._render_count = 0
        self._export_count = 0
        self._current_theme: JsonDict = {}

        # 初始化配置
        self._initialize_config()
        self._apply_theme(_dict_value(self._config.get("theme")))
        # 单测/契约口径：构造完成视为已初始化（避免依赖外部 initialize() 调用）
        self._initialized = True

    def _get_default_config(self) -> JsonDict:
        """获取默认配置

        Returns:
            JsonDict: 默认配置字典
        """
        return {
            "theme": {
                "primary_color": "#1f77b4",
                "background_color": "#ffffff",
                "font_family": "Arial",
            },
            "charts": {
                "default_width": 800,
                "default_height": 600,
                "enable_interactivity": True,
            },
            "cache": {
                "enabled": True,
                "ttl": 300,
                "max_size": 100,
            },
            "export": {
                "default_format": "png",
                "quality": 95,
                "dpi": 300,
            },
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
        }

    def _initialize_config(self) -> None:
        """初始化配置"""
        if not hasattr(self, "_config") or not self._config:
            self._config = self._get_default_config()

    def _config_section(self, section: str) -> JsonDict:
        return _dict_value(self._config.get(section))

    def _load_config(self) -> JsonDict:
        """从 config_manager 加载配置（单测/契约要求该方法存在）。"""
        try:
            if getattr(self, "config_manager", None) is None:
                return self._get_default_config()
            cfg = self.config_manager.get_config("visualization_service")
            if isinstance(cfg, dict) and cfg:
                return _dict_value(cfg)
            return self._get_default_config()
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return self._get_default_config()

    def _initialize_components(self) -> None:
        """初始化可视化组件（通过注入获取；禁止在 zservices 层导入 zui）。"""
        if self._evolution_visualization is not None:
            return
        factory = self._evolution_visualization_factory
        if callable(factory):
            try:
                self._evolution_visualization = factory()
            except (RuntimeError, TypeError, ValueError, AttributeError):
                self._evolution_visualization = None
            return
        self._evolution_visualization = None

    def _apply_theme(self, theme_config: Mapping[str, object]) -> None:
        is_valid, _errors = self._validate_theme(theme_config)
        if is_valid:
            self._current_theme = dict(theme_config)
        else:
            # 退回默认主题（保持稳定，不抛异常）
            self._current_theme = _dict_value(self._get_default_config().get("theme"))

    def _validate_theme(self, theme: Mapping[str, object]) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not isinstance(theme, dict):
            return False, ["theme must be a dict"]

        def _is_hex_color(value: object) -> bool:
            if not isinstance(value, str):
                return False
            if len(value) != 7 or not value.startswith("#"):
                return False
            try:
                int(value[1:], 16)
                return True
            except ValueError:
                return False

        if not _is_hex_color(theme.get("primary_color")):
            errors.append("primary_color must be a hex color like #RRGGBB")
        if not _is_hex_color(theme.get("background_color")):
            errors.append("background_color must be a hex color like #RRGGBB")
        if not isinstance(theme.get("font_family"), str) or not theme.get("font_family"):
            errors.append("font_family must be a non-empty string")

        return (len(errors) == 0), errors

    def _validate_chart_data(self, data: Mapping[str, object]) -> tuple[bool, list[str]]:
        errors: list[str] = []
        if not isinstance(data, dict):
            return False, ["data must be a dict"]

        x = data.get("x")
        y = data.get("y")
        labels = data.get("labels")

        if x is None or y is None:
            errors.append("x and y are required")
            return False, errors

        try:
            lx = len(x)
            ly = len(y)
        except TypeError:
            return False, ["x and y must be sized sequences"]

        if lx != ly:
            errors.append("x and y length mismatch")
        if labels is not None:
            try:
                if len(labels) != lx:
                    errors.append("labels length mismatch")
            except TypeError:
                errors.append("labels must be a sized sequence")

        return (len(errors) == 0), errors

    def _configure_chart(self, chart_config: Mapping[str, object]) -> JsonDict:
        """合并并返回图表配置（单测要求存在该方法）。"""
        cfg = dict(chart_config or {})
        charts_cfg = _dict_value(self._config.get("charts"))
        cfg.setdefault("width", charts_cfg.get("default_width", 800))
        cfg.setdefault("height", charts_cfg.get("default_height", 600))
        cfg.setdefault("interactive", charts_cfg.get("enable_interactivity", True))
        return cfg

    def _generate_chart_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex}"

    def _cache_get(self, key: str) -> object | None:
        cache_config = self._config_section("cache")
        if not cache_config.get("enabled", True):
            self._cache_misses += 1
            return None
        item = self._cache.get(key)
        if item is None:
            self._cache_misses += 1
            return None
        value, ts = item
        ttl = _float_value(cache_config.get("ttl"), 300.0)
        if ttl > 0 and (time.time() - ts) > ttl:
            self._cache.pop(key, None)
            self._cache_misses += 1
            return None
        self._cache_hits += 1
        return value

    def _cache_set(self, key: str, value: object) -> bool:
        if not self._config_section("cache").get("enabled", True):
            return False
        self._cache[key] = (value, time.time())
        return True

    def render_evolution_chart(
        self,
        evolution_data: object | None = None,
        chart_type: str = "timeline",
        **kwargs: object,
    ) -> object | None:
        """渲染进化图表（契约要求 evolution_data 命名，兼容旧 data 参数）。"""
        if chart_type not in {"timeline"}:
            raise ValueError("invalid chart_type")
        # 兼容旧调用：部分调用方仍传 data 位置参数
        data = evolution_data
        if data is None and "data" in kwargs:
            data = kwargs.get("data")
        if not data:
            return None

        if self._evolution_visualization is None:
            self._initialize_components()
        if self._evolution_visualization is None:
            return None

        try:
            self._render_count += 1
            if chart_type == "timeline":
                render_fn = getattr(
                    self._evolution_visualization, "render_evolution_timeline", None
                )
                if callable(render_fn):
                    return render_fn(data, **kwargs)
            return None
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            return None

    def render_system_dashboard(
        self, system_metrics: object = None, metrics: object = None
    ) -> None:
        """渲染系统仪表板（当前最小实现返回 None）。"""
        _ = system_metrics
        _ = metrics
        return None

    def health_check(self) -> JsonDict:
        """健康检查（契约方法）。"""
        try:
            info = self.check_health()
            # 兼容 contract：提供 healthy 字段
            healthy = info.get("status") == "healthy" if isinstance(info, dict) else True
            return {"healthy": bool(healthy), **_dict_value(info)}
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            return {"healthy": False, "error": str(e)}

    def _initialize_service(self) -> bool:
        """初始化服务

        执行服务的初始化操作，包括：
        - 可视化组件的初始化
        - 配置验证
        - 性能优化设置

        Returns:
            bool: 初始化是否成功
        """
        try:
            # 验证配置
            if not self._validate_config():
                logger.warning("配置验证失败，使用默认配置")
                self._config = self._get_default_config()

            # 初始化可视化组件
            self._initialize_visualization_components()

            # 设置性能优化
            self._setup_performance_optimization()

            logger.info("可视化服务初始化完成")
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("可视化服务初始化失败: %s", e)
            return False

    def _validate_config(self) -> bool:
        """验证配置

        Returns:
            bool: 配置是否有效
        """
        if not isinstance(self._config, dict):
            return False

        # 验证必需的配置项
        required_keys = ["chart_types", "performance", "rendering"]
        for key in required_keys:
            if key not in self._config:
                logger.warning("缺少必需的配置项: %s", key)
                return False

        return True

    def _initialize_visualization_components(self) -> None:
        """初始化可视化组件

        初始化可视化服务相关的组件，包括：
        - 图表渲染器
        - 数据处理器
        - 样式管理器
        """
        try:
            # 初始化图表渲染器
            self._visualization_components["chart_renderer"] = self._create_chart_renderer()

            # 初始化数据处理器
            self._visualization_components["data_processor"] = self._create_data_processor()

            # 初始化样式管理器
            self._visualization_components["style_manager"] = self._create_style_manager()

            logger.info("可视化组件初始化完成")

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("可视化组件初始化失败: %s", e)
            raise

    def _create_chart_renderer(self) -> dict[str, str]:
        """创建图表渲染器

        Returns:
            图表渲染器实例
        """
        # 这里可以创建具体的图表渲染器
        # 暂时返回一个简单的字典作为占位符
        return {"type": "chart_renderer", "version": "1.0"}

    def _create_data_processor(self) -> dict[str, str]:
        """创建数据处理器

        Returns:
            数据处理器实例
        """
        # 这里可以创建具体的数据处理器
        # 暂时返回一个简单的字典作为占位符
        return {"type": "data_processor", "version": "1.0"}

    def _create_style_manager(self) -> dict[str, str]:
        """创建样式管理器

        Returns:
            样式管理器实例
        """
        # 这里可以创建具体的样式管理器
        # 暂时返回一个简单的字典作为占位符
        return {"type": "style_manager", "version": "1.0"}

    def _setup_performance_optimization(self) -> None:
        """设置性能优化

        设置可视化服务的性能优化功能
        """
        if self._config_section("performance").get("enable_caching", True):
            # 设置缓存
            logger.info("性能缓存已启用")
        else:
            logger.info("性能缓存已禁用")

    def render_chart(
        self, chart_type: str, data: object, **kwargs: object
    ) -> dict[str, object] | None:
        """渲染图表

        Args:
            chart_type: 图表类型
            data: 图表数据
            **kwargs: 其他参数

        Returns:
            渲染后的图表
        """
        try:
            # 检查图表类型是否启用
            chart_type_config = _dict_value(
                self._config_section("chart_types").get(chart_type)
            )
            if not chart_type_config.get("enabled", True):
                logger.warning("图表类型 %s 未启用", chart_type)
                return None

            # 获取样式配置
            style_config = self._get_style_config(chart_type, **kwargs)

            # 渲染图表
            chart_result = self._render_chart_impl(chart_type, data, style_config, kwargs)

            logger.info("图表渲染成功: %s", chart_type)
            return chart_result

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("图表渲染失败: %s", e)
            raise

    def _get_style_config(self, chart_type: str, **kwargs: object) -> dict[str, object]:
        """获取样式配置

        Args:
            chart_type: 图表类型
            **kwargs: 其他参数

        Returns:
            样式配置字典
        """
        # 默认样式
        chart_type_config = _dict_value(self._config_section("chart_types").get(chart_type))
        rendering_config = self._config_section("rendering")
        default_style = chart_type_config.get("default_style", "modern")

        style_config = {
            "style": kwargs.get("style", default_style),
            "width": kwargs.get("width", rendering_config.get("default_width", 800)),
            "height": kwargs.get("height", rendering_config.get("default_height", 600)),
            "quality": kwargs.get("quality", rendering_config.get("quality", "high")),
        }

        return style_config

    def _render_chart_impl(
        self,
        chart_type: str,
        data: object,
        style_config: dict[str, object],
        kwargs: dict[str, object],
    ) -> dict[str, object]:
        """图表渲染实现

        Args:
            chart_type: 图表类型
            data: 图表数据
            style_config: 样式配置
            kwargs: 其他参数

        Returns:
            渲染结果
        """
        # 这里可以实现具体的图表渲染逻辑
        # 暂时返回一个简单的字典作为占位符
        return {
            "chart_type": chart_type,
            "data": data,
            "style": style_config,
            "rendered_at": "2024-01-01T00:00:00Z",  # 占位符时间
        }

    def generate_dashboard(
        self, dashboard_config: Mapping[str, object], data: object
    ) -> dict[str, object]:
        """生成仪表板

        Args:
            dashboard_config: 仪表板配置
            data: 仪表板数据

        Returns:
            生成的仪表板
        """
        try:
            # 验证配置
            if not isinstance(dashboard_config, dict):
                raise ValueError("仪表板配置必须是字典类型")

            # 生成仪表板
            dashboard = self._generate_dashboard_impl(dashboard_config, data)

            logger.info("仪表板生成成功")
            return dashboard

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("仪表板生成失败: %s", e)
            raise

    def _generate_dashboard_impl(
        self, dashboard_config: Mapping[str, object], data: object
    ) -> dict[str, object]:
        """仪表板生成实现

        Args:
            dashboard_config: 仪表板配置
            data: 仪表板数据

        Returns:
            生成的仪表板
        """
        # 这里可以实现具体的仪表板生成逻辑
        # 暂时返回一个简单的字典作为占位符
        return {
            "config": dict(dashboard_config),
            "data": data,
            "generated_at": "2024-01-01T00:00:00Z",  # 占位符时间
        }

    def export_chart(
        self,
        chart_data: object,
        export_format: str = "png",
        file_path: str | None = None,
        output_path: str | None = None,
    ) -> bool:
        """导出图表

        Args:
            chart_data: 图表数据
            export_format: 导出格式
            file_path: 输出路径（推荐）
            output_path: 输出路径（兼容旧参数名）

        Returns:
            导出是否成功
        """
        try:
            if file_path is None:
                file_path = output_path

            if chart_data is None or file_path is None:
                return False
            write_image = getattr(chart_data, "write_image", None)
            if not callable(write_image):
                return False
            write_image(file_path)
            self._export_count += 1
            logger.info("图表导出成功: %s", export_format)
            return True

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            logger.error("图表导出失败: %s", e)
            return False

    def clear_cache(self, cache_type: str | None = None) -> bool:
        """清理缓存

        Args:
            cache_type: 缓存类型

        Returns:
            清理是否成功
        """
        _ = cache_type
        self._cache.clear()
        logger.info("缓存清理成功")
        return True

    def get_service_status(self) -> JsonDict:
        """获取服务状态

        Returns:
            服务状态信息
        """
        try:
            initialized = self.is_initialized()
            return {
                "service_name": self.service_name,
                "is_initialized": initialized,
                "component_count": 1 if self._evolution_visualization is not None else 0,
                "cache_enabled": bool(self._config_section("cache").get("enabled", True)),
                "status": "active" if initialized else "inactive",
            }
        except (AttributeError, TypeError) as e:
            logger.error("获取服务状态失败: %s", e)
            return {"error": str(e)}

    def cleanup_resources(self) -> bool:
        """清理资源（单测契约方法）。"""
        self._cache.clear()
        self._visualization_components.clear()
        self._evolution_visualization = None
        return True

    def get_performance_metrics(self) -> dict[str, int]:
        return {
            "render_count": int(self._render_count),
            "export_count": int(self._export_count),
            "cache_hits": int(self._cache_hits),
            "cache_misses": int(self._cache_misses),
        }

    def _perform_health_check(self) -> JsonDict:
        """执行健康检查

        Returns:
            健康状态信息
        """
        return {
            "status": "healthy",
            "service_name": self.service_name,
            "components_healthy": True,
            "last_check": "2024-01-01T00:00:00Z",  # 占位符时间
        }

    def _perform_shutdown(self) -> None:
        """执行关闭操作"""
        logger.info("可视化服务正在关闭...")
        # 这里可以实现具体的关闭逻辑
        logger.info("可视化服务关闭完成")


# 便捷函数
def get_visualization_service(
    config: Mapping[str, object] | None = None,
    config_manager: "UnifiedConfigManagerV2 | None" = None,
    **kwargs: object,
) -> "VisualizationService":
    """获取可视化服务实例

    Args:
        config: 配置字典
        config_manager: 配置管理器实例
        **kwargs: 其他初始化参数

    Returns:
        可视化服务实例
    """
    # 显式传入 config/config_manager 时保持"按需创建"的语义，避免污染全局单例
    if config is not None or config_manager is not None or kwargs:
        return VisualizationService(config=config, config_manager=config_manager, **kwargs)

    # 默认走工厂单例（测试/运行期都更符合服务语义）
    from zservices.visualization.visualization_service_factory import (
        get_visualization_service_factory,
    )

    return cast("VisualizationService", get_visualization_service_factory().create_service())
