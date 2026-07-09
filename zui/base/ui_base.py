"""UI基础组件模块

提供所有UI组件的基础类和通用功能，包括：
- 基础UI组件类
- 通用UI工具函数
- 组件生命周期管理
- 状态管理和缓存
- 统一架构支持（qianyi-2迁移）
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol, cast

import streamlit as st

from share.contracts.ui_components import (
    ComponentMetadata as ContractComponentMetadata,
    ComponentStatus as ContractComponentStatus,
    RenderContext as ContractRenderContext,
)
from share.interfaces.i_ui_component import IUIComponent
from share.types.ui_types import ComponentMetadata, ComponentStatus, RenderContext
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.web_performance import get_web_performance_manager
from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger

UI_BASE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return {}


def _metric_threshold_rows(value: object) -> list[tuple[float, str, str]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    rows: list[tuple[float, str, str]] = []
    for item in value:
        if not isinstance(item, Sequence) or isinstance(item, (str, bytes)) or len(item) < 3:
            continue
        threshold, status, message = item[0], item[1], item[2]
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
            continue
        rows.append((float(threshold), str(status), str(message)))
    return rows


class _StatusProxy:
    """状态代理：按值比较，兼容 share.types 与 share.contracts 的 ComponentStatus。"""

    def __init__(self, value: str) -> None:
        self.value = value

    def __eq__(self, other: object) -> bool:
        if isinstance(other, (ComponentStatus, ContractComponentStatus)):
            return other.value == self.value
        if hasattr(other, "value"):
            try:
                return str(other.value) == self.value
            except (RuntimeError, TypeError, ValueError, AttributeError):
                return False
        return str(other) == self.value

    def __repr__(self) -> str:
        return f"<ComponentStatus.{self.value.upper()}: '{self.value}'>"


class _RenderContextLike(Protocol):
    page_name: str
    session_data: object


class _RefreshManagerLike(Protocol):
    def should_refresh(self, component_id: str, trigger: object) -> bool: ...
    def refresh_component(self, component_id: str, force: bool = False) -> bool: ...


class BaseUIComponent(UnifiedBaseManager, IUIComponent, ABC):
    """UI组件基类

    提供所有UI组件的基础功能：
    - 组件初始化和配置
    - 状态管理
    - 缓存控制
    - 刷新机制
    - 错误处理
    - 统一架构支持（依赖注入、元数据管理）
    """

    def __init__(
        self,
        component_name: str | RenderContext | ContractRenderContext | None = None,
        config_manager: object | None = None,
        metadata: ComponentMetadata | None = None,
    ) -> None:
        """初始化UI组件

        Args:
            component_name: 组件名称（向后兼容）
            config_manager: 配置管理器
            metadata: 组件元数据（统一架构）

        """
        # 兼容：部分测试/调用方会把 RenderContext 作为第一个参数传入（历史构造方式）
        injected_context: RenderContext | None = None

        def _is_render_context(obj: object) -> bool:
            return obj is not None and hasattr(obj, "page_name") and hasattr(obj, "session_data")

        if _is_render_context(component_name):
            injected_context = cast(RenderContext, component_name)
            component_name = None
        if _is_render_context(metadata):
            injected_context = cast(RenderContext, metadata)
            metadata = None

        def _coerce_metadata(meta: object) -> ComponentMetadata | None:
            if isinstance(meta, ComponentMetadata):
                return meta
            if isinstance(meta, ContractComponentMetadata):
                return ComponentMetadata(
                    name=meta.name,
                    display_name=meta.display_name,
                    description=meta.description,
                    dependencies=list(meta.dependencies or []),
                    version=meta.version,
                )
            return None

        # 处理统一架构的metadata参数
        self._metadata: ComponentMetadata | None
        normalized_metadata = _coerce_metadata(metadata)
        if normalized_metadata is not None:
            self._metadata = normalized_metadata
            effective_component_name = normalized_metadata.name
        else:
            # 向后兼容：使用传统的component_name参数
            effective_component_name = (
                component_name if isinstance(component_name, str) and component_name else self.__class__.__name__
            )
            self._metadata = None

        # UnifiedBaseManager(=UnifiedManager) 的契约是 (name, config, logger)，
        # 不接受 config_manager。
        super().__init__(effective_component_name, config=None)
        self._config_manager = config_manager
        self.component_name = effective_component_name
        self.web_performance_manager = get_web_performance_manager()
        try:
            self.refresh_manager = self.web_performance_manager.get_refresh_manager()
        except RuntimeError:
            # 迁移期兼容：部分组件在构造期直接获取 refresh_manager，
            # 但 WebPerformanceManager 可能尚未 initialize。
            self.web_performance_manager.initialize()
            self.refresh_manager = self.web_performance_manager.get_refresh_manager()
        self._last_render_time: datetime | None = None
        self._render_count = 0
        # 同步维护状态值（字符串）+ types/contract 枚举缓存
        self._status_value = ComponentStatus.INACTIVE.value
        self._status = ComponentStatus.INACTIVE
        self._status_contract = ContractComponentStatus.INACTIVE
        self._services: dict[str, object] = {}

        # 如果注入了 RenderContext，把 session_data 中的服务注入到组件（用于 e2e 测试与旧调用方）
        if injected_context is not None:
            if isinstance(injected_context, ContractRenderContext):
                injected_context = RenderContext(
                    page_name=injected_context.page_name,
                    tab_name=injected_context.tab_name,
                    user_permissions=list(injected_context.user_permissions or []),
                    session_data=dict(injected_context.session_data or {}),
                )
            if isinstance(injected_context, RenderContext) and isinstance(
                injected_context.session_data, dict
            ):
                for service_name, service_instance in injected_context.session_data.items():
                    self.inject_service(service_name, service_instance)

        # 初始化组件状态
        self._init_component_state()

    def _init_component_state(self):
        """初始化组件状态"""
        if f"{self.component_name}_state" not in st.session_state:
            st.session_state[f"{self.component_name}_state"] = {
                "initialized": True,
                "last_update": datetime.now(),
                "render_count": 0,
                "cache_valid": True,
            }

    @abstractmethod
    def render(self, context: RenderContext | None = None) -> object:
        """统一渲染接口

        Args:
            context: 渲染上下文（统一架构）

        Returns:
            渲染结果

        """
        # 子类必须实现具体的渲染逻辑
        # 可以通过 _render_with_context 或 _render_legacy 实现

    def _render_with_context(self, context: RenderContext) -> object:
        """使用上下文渲染（统一架构）

        子类可以重写此方法以支持上下文渲染
        """
        # 默认实现：调用传统的render方法
        return self._render_legacy()

    def _render_legacy(self) -> object | None:
        """传统渲染方法（向后兼容）

        子类可以重写此方法以保持向后兼容
        """
        # 默认实现：什么都不做

    def validate_dependencies(self) -> bool:
        """验证组件依赖是否满足

        Returns:
            True: 所有依赖已满足
            False: 存在未满足的依赖

        """
        if self._metadata is None:
            # 向后兼容：没有元数据时认为依赖已满足
            return True

        # 检查所有声明的依赖是否都已注入
        for dependency in self._metadata.dependencies:
            if dependency not in self._services:
                return False

        return True

    def inject_service(self, service_name: str, service_instance: object) -> None:
        """注入服务依赖

        Args:
            service_name: 服务名称
            service_instance: 服务实例

        """
        self._services[service_name] = service_instance

    def get_service(self, service_name: str) -> object:
        """获取已注入的服务

        Args:
            service_name: 服务名称

        Returns:
            服务实例

        Raises:
            KeyError: 服务未注册

        """
        if service_name not in self._services:
            raise KeyError(f"Service '{service_name}' not registered")
        return self._services[service_name]

    @property
    def metadata(self) -> ComponentMetadata | None:
        """组件元数据"""
        return self._metadata

    @property
    def status(self) -> ComponentStatus:
        """组件状态。"""
        return self._status

    def activate(self) -> bool:
        """激活组件

        Returns:
            True: 激活成功
            False: 激活失败

        """
        deps_ok = self.validate_dependencies()
        if not deps_ok:
            self._set_status(ComponentStatus.ERROR)
            try:
                self.logger.warning(
                    "组件依赖未全部满足，激活失败",
                    extra={"component": self.component_name},
                )
            except UI_BASE_RECOVERABLE_EXCEPTIONS:
                pass
            return False
        self._set_status(ComponentStatus.ACTIVE)
        return True

    def deactivate(self) -> None:
        """去激活组件"""
        self._set_status(ComponentStatus.INACTIVE)

    def should_refresh(self) -> bool:
        """检查组件是否需要刷新

        Returns:
            bool: 是否需要刷新

        """
        refresh_manager = cast(_RefreshManagerLike, self.refresh_manager)
        return bool(refresh_manager.should_refresh(self.component_name, trigger=RefreshTrigger.MANUAL))

    def mark_refreshed(self) -> None:
        """标记组件已刷新"""
        refresh_manager = cast(_RefreshManagerLike, self.refresh_manager)
        refresh_manager.refresh_component(self.component_name, force=True)
        self._last_render_time = datetime.now()
        self._render_count += 1

        # 更新会话状态
        if f"{self.component_name}_state" in st.session_state:
            st.session_state[f"{self.component_name}_state"].update(
                {
                    "last_update": self._last_render_time,
                    "render_count": self._render_count,
                }
            )

    def _set_status(self, status_value: ComponentStatus | ContractComponentStatus) -> None:
        """同步设置内部状态，确保 types 与 contracts 两侧保持一致。"""
        try:
            value_str = status_value.value
        except (RuntimeError, TypeError, ValueError, AttributeError):
            value_str = str(status_value)

        # 优先以 types 枚举存储
        try:
            self._status = ComponentStatus(value_str)
        except (RuntimeError, TypeError, ValueError, AttributeError):
            self._status = ComponentStatus.INACTIVE

        try:
            self._status_contract = ContractComponentStatus(value_str)
        except (RuntimeError, TypeError, ValueError, AttributeError):
            self._status_contract = ContractComponentStatus.INACTIVE

        self._status_value = value_str

    def force_refresh(self) -> None:
        """强制刷新组件"""
        refresh_manager = cast(_RefreshManagerLike, self.refresh_manager)
        refresh_manager.refresh_component(self.component_name, force=True)
        self.invalidate_cache()

    def invalidate_cache(self) -> None:
        """使组件缓存失效"""
        if f"{self.component_name}_state" in st.session_state:
            st.session_state[f"{self.component_name}_state"]["cache_valid"] = False

    def get_component_state(self) -> JsonDict:
        """获取组件状态

        Returns:
            dict[str, object]: 组件状态信息

        """
        return _dict_or_empty(st.session_state.get(f"{self.component_name}_state", {}))

    def update_component_state(self, updates: Mapping[str, object]) -> None:
        """更新组件状态

        Args:
            updates: 要更新的状态字典

        """
        if f"{self.component_name}_state" in st.session_state:
            st.session_state[f"{self.component_name}_state"].update(updates)

    def safe_render(self) -> bool:
        """安全渲染组件，包含错误处理

        Returns:
            bool: 渲染是否成功

        """
        try:
            self.render()
            self.mark_refreshed()
            return True
        except UI_BASE_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("组件 %s 渲染失败: %s", self.component_name, e)
            st.error(f"组件渲染失败: {e!s}")
            return False


class UIUtils:
    """UI工具类，提供通用的UI辅助功能"""

    @staticmethod
    def show_loading(message: str = "加载中..."):
        """显示加载状态"""
        return st.spinner(message)

    @staticmethod
    def show_success(message: str):
        """显示成功消息"""
        st.success(message)

    @staticmethod
    def show_error(message: str):
        """显示错误消息"""
        st.error(message)

    @staticmethod
    def show_warning(message: str):
        """显示警告消息"""
        st.warning(message)

    @staticmethod
    def show_info(message: str):
        """显示信息消息"""
        st.info(message)

    @staticmethod
    def create_columns(ratios: list[float]):
        """创建列布局

        Args:
            ratios: 列宽比例列表

        Returns:
            列对象列表

        """
        return st.columns(ratios)

    @staticmethod
    def create_tabs(tab_names: list[str]):
        """创建标签页

        Args:
            tab_names: 标签页名称列表

        Returns:
            标签页对象列表

        """
        return st.tabs(tab_names)

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: Sequence[Mapping[str, object]],
        num_columns: int = 2,
    ) -> None:
        """Render metrics in a grid layout with data-driven configuration

        Args:
            title: Section title (optional)
            metrics_data: List of metric configurations, each containing:
                - label: Metric label
                - value: Metric value
                - delta: Delta value (optional)
                - help: Help text (optional)
                - format: Format string (optional)
                - thresholds: List of (threshold, status, message) tuples (optional)
            num_columns: Number of columns in grid
        """
        if title:
            st.markdown(f"#### {title}")

        cols = st.columns(num_columns)

        for idx, metric_data in enumerate(metrics_data):
            if not isinstance(metric_data, Mapping):
                st.error("指标数据格式错误：期望 Mapping。")
                continue
            col = cols[idx % num_columns]

            with col:
                # Extract metric configuration
                label = metric_data.get("label", "")
                value = metric_data.get("value", "")
                delta = metric_data.get("delta")
                help_text = metric_data.get("help")

                # Format value if format string provided
                format_str = metric_data.get("format")
                if isinstance(format_str, str) and isinstance(value, (int, float)):
                    try:
                        formatted_value = format_str.format(value)
                    except (ValueError, TypeError):
                        formatted_value = str(value)
                else:
                    formatted_value = str(value)

                # Render metric
                st.metric(
                    label=str(label),
                    value=formatted_value,
                    delta=delta if isinstance(delta, (str, int, float)) else None,
                    help=str(help_text) if help_text else None,
                )

                # Evaluate against thresholds if provided
                thresholds = _metric_threshold_rows(metric_data.get("thresholds", []))
                if thresholds and isinstance(value, (int, float)):
                    for threshold, status, message in thresholds:
                        if value > threshold:
                            if status == "success":
                                st.success(message)
                            elif status == "info":
                                st.info(message)
                            elif status == "warning":
                                st.warning(message)
                            elif status == "error":
                                st.error(message)
                            break

    @staticmethod
    def format_number(value: float, decimals: int = 2) -> str:
        """格式化数字显示

        Args:
            value: 数值
            decimals: 小数位数

        Returns:
            str: 格式化后的字符串

        """
        if value is None:
            return "N/A"
        return f"{value:,.{decimals}f}"

    @staticmethod
    def format_percentage(value: float, decimals: int = 2) -> str:
        """格式化百分比显示

        Args:
            value: 数值（0-1之间）
            decimals: 小数位数

        Returns:
            str: 格式化后的百分比字符串

        """
        if value is None:
            return "N/A"
        return f"{value * 100:.{decimals}f}%"

    @staticmethod
    def format_datetime(dt: datetime, format_str: str = "%Y-%m-%d %H:%M:%S") -> str:
        """格式化日期时间显示

        Args:
            dt: 日期时间对象
            format_str: 格式字符串

        Returns:
            str: 格式化后的日期时间字符串

        """
        if dt is None:
            return "N/A"
        return dt.strftime(format_str)


# 全局UI工具实例
ui_utils = UIUtils()


def get_ui_utils() -> UIUtils:
    """获取全局UI工具实例

    Returns:
        UIUtils: UI工具实例

    """
    return ui_utils
