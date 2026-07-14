"""
文件路径：zui/pages/data_management_page.py
文件名：data_management_page.py
文件职责：提供 Web UI 数据下载、处理、监控等数据管理页面入口。

提供数据下载、处理、监控等功能的统一管理界面。
支持多种数据源和数据类型的管理。

2025-10-20 重构：
- 所有渲染逻辑已迁移到模块化子组件 (data_management_page_modules/)
- 删除所有废弃的旧渲染方法（原163-1910行，约1750行废弃代码）
- 保持核心类结构和模块化架构
"""

from collections.abc import Callable, Mapping, Sequence

import streamlit as st

import zui.base.base_page as _base_page
from zinfra.logging import get_logger
from zui.base import BasePage
from zui.mixins import DownloadMixin
from zui.pages.data_management_page_modules.download_business_logic import (
    get_stock_symbols_for_download,
)

_module_logger = get_logger(__name__)
JsonDict = dict[str, object]

DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS = (
    ImportError,
    Exception,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class _ImmediateFuture:
    """Minimal Future-like object for synchronous execution (tests can patch submit_task)."""

    def __init__(self, result: object = None) -> None:
        self._result = result

    def done(self) -> bool:
        return True

    def result(self) -> object:
        return self._result


def _int_or_zero(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def submit_task(
    task_key: str,
    func: Callable[..., object],
    *args: object,
    **kwargs: object,
) -> _ImmediateFuture:
    """Submit a UI task (legacy hook point for tests).

    Production UI may override/patch this to run asynchronously; default is synchronous.
    """

    return _ImmediateFuture(func(*args, **kwargs))


class _UIDataAdapter:
    """Legacy UI adapter used by tests and backward-compatible page methods."""

    def download_unified_data(self) -> None:
        # Redirect legacy entrypoint to the same implementation used by the
        # "数据下载" tab (DataDownloadWebService), to avoid drifting download logic.
        from zui.services.data_download_operations import get_web_service

        get_web_service().download_initial_data(years=3.0)

    def download_stock_data(self) -> None:
        # Best-effort: treat as unified download for now.
        self.download_unified_data()

    def get_stock_codes(self) -> list[str]:
        return get_stock_symbols_for_download()

    def get_stock_data(self) -> JsonDict:
        # Legacy placeholder: real stock data retrieval is handled by UnifiedDataManager paths.
        return {}


def get_data_adapter() -> _UIDataAdapter:
    """Legacy hook: return an adapter instance for DataManagementPage operations.

    Tests patch this symbol directly: `zui.pages.data_management_page.get_data_adapter`.
    """

    return _UIDataAdapter()


class DataManagementPage(BasePage, DownloadMixin):
    """数据管理页面"""

    def __init__(self, metadata: JsonDict | None = None) -> None:
        """初始化数据管理页面"""
        super().__init__(page_name="data_management", title="数据管理")
        DownloadMixin.__init__(self)
        # 确保基类使用与当前模块一致的 streamlit mock（便于单测注入）
        _base_page.st = st
        self.metadata = metadata or {}
        self.data_adapter: _UIDataAdapter | None = None

        _module_logger.info("数据管理页面初始化完成")

    # ---------------------------------------------------------------------
    # Legacy/private wrappers kept for backward compatibility & tests.
    # These names were used by older UI implementations and some integration tests.
    # ---------------------------------------------------------------------

    def download_unified_data(self) -> None:
        try:
            self.data_adapter = get_data_adapter()
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("获取数据适配器失败: %s", e, exc_info=True)
            st.error(f"初始化失败: {e!s}")
            return
        if self.data_adapter is None:
            _module_logger.error("获取数据适配器失败: 数据适配器不可用")
            st.error("初始化失败: 数据适配器不可用")
            return
        validation = self._prepare_download("data")
        if not validation.can_proceed:
            st.error(validation.message)
            return
        try:
            submit_task("download_unified_data", self.data_adapter.download_unified_data)
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("统一数据下载失败: %s", e, exc_info=True)
            st.error(f"下载失败: {e!s}")

    def download_stock_data(self) -> None:
        try:
            self.data_adapter = get_data_adapter()
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("获取数据适配器失败: %s", e, exc_info=True)
            st.error(f"初始化失败: {e!s}")
            return
        validation = self._prepare_download("stock")
        if not validation.can_proceed:
            st.error(validation.message)
            return
        try:
            submit_task("download_stock_data", self.data_adapter.download_stock_data)
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("股票数据下载失败: %s", e, exc_info=True)
            st.error(f"下载失败: {e!s}")

    def get_stock_codes(self) -> None:
        try:
            self.data_adapter = get_data_adapter()
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("获取数据适配器失败: %s", e, exc_info=True)
            st.error(f"初始化失败: {e!s}")
            return
        submit_task("get_stock_codes", self._get_stock_codes)

    def get_stock_data(self) -> None:
        try:
            self.data_adapter = get_data_adapter()
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("获取数据适配器失败: %s", e, exc_info=True)
            st.error(f"初始化失败: {e!s}")
            return
        submit_task("get_stock_data", self._get_stock_data)

    def _download_unified_data(self) -> None:
        validation = self._prepare_download("data")
        if not validation.can_proceed:
            st.error(validation.message)
            return
        if self.data_adapter is not None and hasattr(self.data_adapter, "download_unified_data"):
            self.data_adapter.download_unified_data()

    def _download_stock_data(self) -> None:
        validation = self._prepare_download("stock")
        if not validation.can_proceed:
            st.error(validation.message)
            return
        try:
            if self.data_adapter is not None and hasattr(self.data_adapter, "download_stock_data"):
                self.data_adapter.download_stock_data()
            else:
                raise AttributeError("data_adapter does not support download_stock_data")
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("下载股票数据失败: %s", e, exc_info=True)
            st.error(f"下载失败: {e!s}")

    def _get_stock_codes(self) -> list[str]:
        try:
            if self.data_adapter is not None and hasattr(self.data_adapter, "get_stock_codes"):
                return self.data_adapter.get_stock_codes()
            raise AttributeError("data_adapter does not support get_stock_codes")
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("获取股票代码失败: %s", e, exc_info=True)
            st.error(f"获取股票代码失败: {e!s}")
            return []

    def _get_stock_data(self) -> JsonDict:
        try:
            if self.data_adapter is not None and hasattr(self.data_adapter, "get_stock_data"):
                return self.data_adapter.get_stock_data()
            raise AttributeError("data_adapter does not support get_stock_data")
        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _module_logger.error("获取股票数据失败: %s", e, exc_info=True)
            st.error(f"获取股票数据失败: {e!s}")
            return {}

    def _download_fund_data(self) -> None:
        validation = self._prepare_download("fund")
        if not validation.can_proceed:
            st.error(validation.message)
            return
        # Keep behavior minimal: delegate to unified download entry point for now.
        if self.data_adapter is not None and hasattr(self.data_adapter, "download_unified_data"):
            self.data_adapter.download_unified_data()

    def _start_news_download(self, max_articles: int, source_selection: str) -> None:
        validation = self._prepare_download("news")
        if not validation.can_proceed:
            st.error(validation.message)
            return
        if self.data_adapter is not None and hasattr(self.data_adapter, "trigger_news_download"):
            self.data_adapter.trigger_news_download(
                max_articles=max_articles, source_selection=source_selection
            )
            return
        raise AttributeError("data_adapter does not support trigger_news_download")

    def _is_download_task_running(self) -> bool:
        return self._is_any_download_running()

    def _refresh_download_cache_summary(self) -> JsonDict:
        results = self._refresh_download_caches()
        if isinstance(results, dict):
            return dict(results)
        success_count = sum(1 for x in results if x)
        error_count = sum(1 for x in results if not x)
        return {"success_count": success_count, "error_count": error_count, "errors": []}

    def _refresh_all_caches(self) -> None:
        results = self._refresh_download_cache_summary()
        total = _int_or_zero(results.get("success_count")) + _int_or_zero(results.get("error_count"))

        st.progress(0)
        st.success(
            f"Successfully refreshed {results.get('success_count', 0)}/{max(total, 1)} caches"
        )

    def _get_default_config(self) -> JsonDict:
        """获取默认配置"""
        return {
            "page_name": "data_management",
            "page_title": "数据管理",
            "description": "数据源管理和数据操作",
            "version": "1.0.0",
            "refresh_interval": 60,
        }

    def _initialize(self, **kwargs) -> None:
        """执行页面特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: Mapping[str, object]) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> JsonDict:
        """执行页面特定的健康检查"""
        return {"page_health": "ok", "data_sources": "connected"}

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: Sequence[Mapping[str, object]],
        num_columns: int = 4,
    ) -> None:
        """渲染数据驱动的指标网格

        Args:
            title: 网格标题，为None时不显示标题
            metrics_data: 指标数据列表，每个元素包含label、value等字段
            num_columns: 列数
        """
        if title:
            st.subheader(title)

        # 创建列布局
        cols = st.columns(num_columns)

        for i, metric in enumerate(metrics_data):
            col_index = i % num_columns
            with cols[col_index]:
                # 支持metric类型的指标
                if metric.get("type") == "metric" or "type" not in metric:
                    st.metric(
                        label=str(metric["label"]),
                        value=str(metric["value"]),
                        delta=str(metric.get("delta")) if metric.get("delta") is not None else None,
                        help=str(metric.get("help")) if metric.get("help") is not None else None,
                    )
                # 支持chart类型的指标
                elif metric.get("type") == "chart":
                    st.subheader(str(metric["label"]))
                    if "chart_data" in metric:
                        st.plotly_chart(metric["chart_data"], use_container_width=True)

    # UnifiedBaseManager抽象方法实现
    def _initialize_impl(self) -> None:
        """初始化实现"""
        pass

    def _start_impl(self) -> None:
        """启动实现"""
        pass

    def _stop_impl(self) -> None:
        """停止实现"""
        pass

    def _post_stop(self) -> None:
        """停止后处理"""
        pass

    def render_content(self) -> None:
        """渲染数据管理主界面

        ✅ 完全模块化：所有标签页渲染逻辑已分离到独立模块
        """
        # 立即输出 loading 占位，替换 Streamlit 的 stale DOM（解决页面切换残影）
        _loading_placeholder = st.empty()
        with _loading_placeholder.container():
            st.info("⏳ 正在加载数据管理页面各分区...")

        try:
            from zui.pages.data_management_page_modules import (
                render_config_tab,
                render_news_tab,
                render_simplified_download_tab,
                render_statistics_tab,
            )

            # 创建标签页
            tabs = st.tabs(
                [
                    "📥 数据下载",
                    "📰 新闻管理",
                    "📊 统计分析",
                    "⚙️ 数据配置",
                ]
            )
            if not isinstance(tabs, (list, tuple)) or len(tabs) != 4:
                _loading_placeholder.empty()
                return

            tab1, tab2, tab3, tab4 = tabs

            with tab1:
                render_simplified_download_tab()

            with tab2:
                render_news_tab(self)

            with tab3:
                render_statistics_tab(self)

            with tab4:
                render_config_tab(self)

            _loading_placeholder.empty()

        except DATA_MANAGEMENT_UI_RECOVERABLE_EXCEPTIONS as e:
            _loading_placeholder.empty()

            get_logger(__name__).error("渲染数据管理页面失败: %s", e, exc_info=True)
            st.error(f"页面渲染失败：{e!s}")


__all__ = [
    "DataManagementPage",
    "get_data_adapter",
    "submit_task",
]


# ===== 以下代码已废弃（2025-10-20）=====
# 原因：所有渲染逻辑已迁移到模块化子组件 (data_management_page_modules/)
#
# 废弃内容统计：
# - 删除行数：约1750行（原第163-1910行）
# - 废弃方法：12个旧渲染方法及所有辅助方法
#
# 废弃方法列表：
# - _render_data_download() -> 已迁移到 download_tab_renderer.py
# - _render_data_overview() -> 已迁移到 overview_tab_renderer.py
# - _render_data_processing() -> 已废弃，功能合并到 download_tab
# - _render_news_management() -> 已迁移到 news_tab_renderer.py
# - _render_statistics_analysis() -> 已迁移到 statistics_tab_renderer.py
# - _render_data_configuration() -> 已迁移到 config_tab_renderer.py
# - _start_download() -> 已迁移到 download_business_logic.py
# - _start_processing() -> 已废弃
# - _trigger_specific_data_download() -> 已迁移到 download_business_logic.py
# - _run_full_scope_analysis() -> 已废弃
# - _run_gap_analysis() -> 已废弃
# - _render_analysis_result() -> 已废弃
# - _render_gap_result() -> 已废弃
# - _download_unified_data() -> 已迁移到 download_business_logic.py::execute_unified_data_download
# - _get_stock_symbols_for_download() -> 已迁移到 download_business_logic.py
# - _get_index_symbols_for_download() -> 已迁移到 download_business_logic.py
# - _display_analysis_summary() -> 已废弃
# - _render_download_confirmation() -> 已废弃
# - _get_all_stock_symbols() -> 已废弃
# - _refresh_all_caches() -> 已废弃
# - _get_mock_data_service() -> 已废弃
# - _start_news_download() -> 已迁移到 news_tab_renderer.py
# - _render_news_download_progress() -> 已迁移到 news_tab_renderer.py
# - _render_news_history() -> 已迁移到 news_tab_renderer.py
# - _count_files_in_path() -> 已迁移到 statistics_tab_renderer.py
# - _get_directory_size() -> 已迁移到 statistics_tab_renderer.py
