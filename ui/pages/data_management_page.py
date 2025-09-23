import os
import time
from datetime import datetime
from typing import Any

import streamlit as st

from trad_data.metadata.manager_factory import MetaManagerFactory
from ui.base_page import BasePage
from ui.page_registry import render_page
from ui.services.catalog_cache import clear_catalog_ui_model_cache, get_catalog_ui_model
from ui.services.optimized_status_service import OptimizedStatusService
from ui.services.shared_resources import (
    get_catalog_display,
    get_catalog_ui_service,
    get_data_download_adapter,
    get_data_status_checker_service,
    get_refresh_manager,
    get_system_status_service,
    get_unified_config_manager,
    get_unified_data_downloader,
)
from ui.services.task_dispatcher import clear_task, get_task_status, submit_background_task
from ui.services.unified_status_query_service import unified_status_service
from ui.utils.smart_refresh_manager import RefreshTrigger

# 向后兼容：为测试提供可补丁的工厂别名
DataDownloadAdapter = get_data_download_adapter
UnifiedDataDownloader = get_unified_data_downloader


class DataManagementPage(BasePage):
    """数据管理页面 - 统一的多数据类型元数据管理界面"""

    def __init__(self):
        super().__init__(title="🗃️ 数据管理", page_id="data_management")

        import logging

        self.logger = logging.getLogger(__name__)

        # 延迟初始化属性
        self.unified_type_manager = None
        self.meta_managers: dict[str, Any] = {}
        self.stock_downloader = None
        self.data_adapter = None
        self.config_manager = None
        self.data_dir = "/app/data"
        self.system_status = None
        self.data_status_checker = None
        self.catalog_ui_service = None
        self.catalog_display = None
        self.use_catalog_architecture = False
        self.optimized_status_service = None
        self.refresh_manager = None

    def initialize_once(self) -> None:
        super().initialize_once()

        if self.unified_type_manager is None:
            from core.config.unified_data_type_manager import unified_data_type_manager

            self.unified_type_manager = unified_data_type_manager

        if not self.meta_managers:
            self.meta_managers = self._initialize_meta_managers()

        self._init_downloader()
        self._ensure_config_manager()
        self._ensure_system_status()
        self._ensure_data_status_checker()
        self._ensure_catalog_services()
        self._init_optimized_services()

        if self.data_adapter:
            unified_status_service.set_data_adapter(self.data_adapter)

    def _initialize_meta_managers(self) -> dict[str, Any]:
        """初始化所有数据类型的元数据管理器"""

        managers = {}

        # 使用统一数据类型管理器获取主要类型（边界注入点）

        primary_types = self.unified_type_manager.get_primary_types()

        for data_type_enum in primary_types:
            # 获取存储键用于管理器创建

            storage_key = self.unified_type_manager.get_storage_key(data_type_enum)

            try:
                manager = MetaManagerFactory.create_manager(storage_key)

                if manager and hasattr(manager, "is_implemented") and manager.is_implemented():
                    managers[storage_key] = manager

                else:
                    managers[storage_key] = None

            except Exception as e:
                display_name = self.unified_type_manager.get_display_name(data_type_enum)

                st.warning(f"初始化{display_name}数据管理器失败: {str(e)}")

                managers[storage_key] = None

        return managers

    def _ensure_config_manager(self) -> None:
        """确保统一配置管理器只初始化一次"""
        try:
            self.config_manager = get_unified_config_manager()
            self.data_dir = self.config_manager.get_config().get("data_dir", "/app/data")
        except Exception:
            self.config_manager = None
            self.data_dir = "/app/data"

    def _ensure_system_status(self) -> None:
        """确保系统状态服务只初始化一次"""
        try:
            self.system_status = get_system_status_service()
        except Exception:
            self.system_status = None

    def _ensure_data_status_checker(self) -> None:
        """确保数据状态检查器只初始化一次"""
        try:
            self.data_status_checker = get_data_status_checker_service()
        except Exception:
            self.data_status_checker = None

    def _ensure_catalog_services(self) -> None:
        """确保 Catalog 相关服务只初始化一次"""
        if self.catalog_ui_service is not None and self.catalog_display is not None:
            return
        try:
            self.catalog_ui_service = get_catalog_ui_service()
            self.catalog_display = get_catalog_display()
            self.use_catalog_architecture = True
        except Exception as e:
            self.catalog_ui_service = None
            self.catalog_display = None
            self.use_catalog_architecture = False
            st.warning(f"Catalog架构初始化失败，回退到原有架构: {e}")

    def _init_optimized_services(self):
        """初始化优化的状态服务和刷新管理器"""

        try:
            if self.data_adapter and self.optimized_status_service is None:
                self.optimized_status_service = OptimizedStatusService(self.data_adapter)
            if self.refresh_manager is None:
                self.refresh_manager = get_refresh_manager()
        except Exception as e:
            self.logger.warning(f"初始化优化服务失败: {e}")
            self.optimized_status_service = None
            self.refresh_manager = None

    def render(self):
        """渲染数据管理页面"""
        self.ensure_initialized()

        st.title("📊 数据管理中心")

        st.markdown("统一管理股票、新闻、政策、基金等多类型数据的元数据信息")

        # 显示股票基础信息状态告警横幅

        self._render_stock_pool_status_banner()

        # 创建标签页

        tabs = st.tabs(["📈 数据概览", "🔧 数据操作", "📊 统计分析"])

        with tabs[0]:
            # 使用Catalog架构渲染数据概览

            self._render_catalog_data_overview()

        with tabs[1]:
            self._render_data_operations()

        with tabs[2]:
            self._render_data_statistics()

    def _render_stock_pool_status_banner(self):
        """渲染股票基础信息状态告警横幅"""

        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            factory = StockPoolManagerFactory.get_instance()

            spm = factory.get_stock_pool_manager(
                config_manager=getattr(self, "config_manager", None)
            )

            # 获取详细的错误状态信息

            error_status = spm.get_error_status()

            stock_pool = spm.get_stock_pool()

            # 根据状态级别显示不同的告警

            status_level = error_status["status_level"]

            consecutive_days = error_status["consecutive_error_days"]

            if status_level == "CRITICAL":
                # 连续4天失败，严重告警

                st.error(
                    f"🚨 **严重告警：股票池连续{consecutive_days}天获取失败** - 数据分析已停止\n\n"
                    f"**最后错误：** {error_status['last_error']}\n\n"
                    "**影响：** 所有股票数据分析功能已暂停\n\n"
                    "**建议操作：**\n"
                    "• 立即检查数据源连接状态\n"
                    "• 验证tushare等数据源配置\n"
                    "• 检查网络连接和防火墙设置\n"
                    "• 联系系统管理员紧急处理"
                )

            elif status_level == "WARNING":
                # 连续1-3天失败，警告

                st.warning(
                    f"⚠️ **警告：股票池连续{consecutive_days}天获取失败** - 正在使用备用数据\n\n"
                    f"**最后错误：** {error_status['last_error']}\n\n"
                    "**当前状态：** 系统正在使用前一天的股票池数据\n\n"
                    "**建议操作：**\n"
                    "• 检查数据源连接状态\n"
                    "• 验证网络连接\n"
                    "• 如问题持续，请联系管理员"
                )

            elif stock_pool is None or stock_pool.empty:
                # 股票池为空但没有错误记录

                st.error(
                    "🚨 **股票基础信息获取失败** - 系统无法获取股票池数据\n\n"
                    "**可能原因：**\n"
                    "• 数据源配置错误或网络连接问题\n"
                    "• 股票基础信息文件缺失或格式错误\n"
                    "• DataLoader未正确初始化\n\n"
                    "**建议操作：**\n"
                    "• 检查网络连接和数据源配置\n"
                    "• 重新下载股票基础信息\n"
                    "• 联系系统管理员"
                )

            else:
                # 股票池正常，显示成功状态

                stock_count = len(stock_pool)

                last_success = error_status.get("last_success_time")

                success_info = (
                    f" (最后更新: {last_success[:19] if last_success else '未知'})"
                    if last_success
                    else ""
                )

                st.success(
                    f"✅ 股票基础信息正常 - 已加载 {stock_count} 只股票的基础信息{success_info}"
                )

        except Exception as e:
            # 异常情况，显示警告

            st.warning(f"⚠️ 股票基础信息状态检查异常: {str(e)}")

    def _render_catalog_data_overview(self):
        """渲染基于Catalog的数据概览"""

        try:
            # 添加强制刷新按钮和缓存控制

            col1, col2, col3, col4, col5 = st.columns([2, 1, 1, 1, 1])

            with col1:
                st.subheader("📊 数据状态总览")

            with col2:
                if st.button(
                    "🔄 强制刷新", key="force_refresh_catalog", help="强制刷新所有缓存数据"
                ):
                    # 清理缓存并强制刷新

                    if self.catalog_ui_service:
                        self.catalog_ui_service.clear_cache()
                    clear_catalog_ui_model_cache()

                    st.success("缓存已清理，正在重新加载数据...")

                    st.experimental_rerun()

            fund_task_state = get_task_status("fund_download")
            if fund_task_state and fund_task_state.get("state") in {"completed", "error"}:
                clear_task("fund_download")

            with col3:
                if st.button("📋 缓存信息", key="cache_info_catalog", help="查看当前缓存状态"):
                    cache_info = {}
                    if self.catalog_ui_service:
                        cache_info = self.catalog_ui_service.get_cache_info()
                    cache_info.setdefault("streamlit_cache_ttl", "120s")

                    with st.expander("缓存详情", expanded=True):
                        st.json(cache_info)

            with col4:
                if st.button(
                    "🔄 增量刷新", key="incremental_refresh_catalog", help="触发增量数据刷新"
                ):
                    success = (
                        self.catalog_ui_service.trigger_catalog_refresh("incremental")
                        if self.catalog_ui_service
                        else False
                    )

                    if success:
                        clear_catalog_ui_model_cache()
                        st.success("已触发增量刷新，请稍后查看数据更新")

                    else:
                        st.error("触发增量刷新失败，请检查后台服务")

            with col5:
                if st.button("🔄 全量刷新", key="full_refresh_catalog", help="触发全量数据刷新"):
                    success = (
                        self.catalog_ui_service.trigger_catalog_refresh("full")
                        if self.catalog_ui_service
                        else False
                    )

                    if success:
                        clear_catalog_ui_model_cache()
                        st.success("已触发全量刷新，请稍后查看数据更新")

                    else:
                        st.error("触发全量刷新失败，请检查后台服务")

            # 获取统一的数据模型（支持强制刷新）

            data_model = get_catalog_ui_model(include_detailed=True)

            # 使用新的展示组件渲染完整仪表板

            if hasattr(self.catalog_display, "render_dashboard"):
                self.catalog_display.render_dashboard(data_model)

            else:
                # 如果没有render_dashboard方法，使用render_complete_status_dashboard

                self.catalog_display.render_complete_status_dashboard(data_model)

        except Exception as e:
            st.error(f"Catalog数据概览渲染失败: {e}")

    def _render_data_operations(self):
        """渲染数据操作"""

        st.subheader("🔧 数据操作")

        # 创建子标签页

        tabs = st.tabs(["📈 股票数据", "📰 新闻数据", "📜 政策数据"])

        with tabs[0]:
            self._render_stock_data_operations()

        with tabs[1]:
            self._render_news_data_operations()

        with tabs[2]:
            self._render_policy_data_operations()

        # 数据下载区域

        st.subheader("📥 数据下载")

        # 统一的数据获取按钮

        if st.button(
            "获取近3年股票、资金和指数数据",
            type="primary",
            help="智能增量更新股票价格、资金流向和大盘指数数据",
        ):
            self._download_unified_data()

        # 缓存管理和数据验证区域

        st.subheader("🔧 系统操作")

        col3, col4 = st.columns(2)

        with col3:
            st.subheader("缓存管理")

            if st.button("刷新所有缓存"):
                self._refresh_all_caches()

            if st.button("清理过期缓存"):
                self._clean_expired_caches()

        with col4:
            st.subheader("数据验证")

            if st.button("验证数据完整性"):
                self._validate_data_integrity()

            if st.button("检查数据质量"):
                self._check_data_quality()

    def _render_stock_data_operations(self):
        """渲染股票数据操作"""

        st.subheader("📈 股票数据操作")

        # 操作选项

        operation = st.radio(
            "选择操作类型", ["🔍 查询单只股票", "📦 批量更新", "🧹 数据清理"], key="stock_operation"
        )

        if operation == "🔍 查询单只股票":
            self._render_single_stock_query()

        elif operation == "📦 批量更新":
            self._render_batch_update()

        else:
            st.info("数据清理功能开发中...")

    def _render_news_data_operations(self):
        """渲染新闻数据操作"""

        st.subheader("📰 新闻数据操作")

        # 数据源状态显示

        st.write("**可用数据源状态：**")

        col1, col2, col3 = st.columns(3)

        with col1:
            st.success("✅ 百度经济热点 (历史数据)")

        with col2:
            st.warning("⚠️ 东方财富 (需修复)")

        with col3:
            st.warning("⚠️ 权威新闻源 (需修复)")

        st.divider()

        # 新闻数据抓取操作

        st.write("**新闻数据抓取**")

        col1, col2 = st.columns([2, 1])

        with col1:
            # 抓取参数设置

            news_limit = st.slider("抓取数量", min_value=5, max_value=100, value=20, step=5)

            data_source = st.selectbox(
                "选择数据源", ["百度经济热点", "所有可用源"], help="目前仅百度经济热点完全可用"
            )

        with col2:
            st.write("")

            st.write("")

            # 抓取按钮

            if st.button("🚀 开始抓取新闻", type="primary", use_container_width=True):
                self._start_news_download(news_limit, data_source)

        # 进度显示区域

        if "news_download_progress" in st.session_state:
            self._render_news_download_progress()

        st.divider()

        # 历史抓取记录

        st.write("**最近抓取记录**")

        if "news_download_history" in st.session_state and st.session_state.news_download_history:
            for record in st.session_state.news_download_history[-3:]:
                with st.expander(f"📅 {record['time']} - {record['source']} ({record['count']}条)"):
                    st.write(f"**状态**: {record['status']}")

                    if "error" in record:
                        st.error(f"错误: {record['error']}")

                    else:
                        st.success(f"成功抓取 {record['count']} 条新闻")

        else:
            st.info("暂无抓取记录")

    def _render_policy_data_operations(self):
        """渲染政策数据操作"""

        st.subheader("📜 政策数据操作")

        st.info("政策数据操作功能开发中...")

    def _render_data_statistics(self):
        """渲染数据统计"""

        st.subheader("📊 数据统计")

        # 基本统计信息

        col1, col2 = st.columns(2)

        with col1:
            # 统计各类数据文件数量

            data_dir = getattr(self, "data_dir", "/app/data")

            stock_count = self._count_files_in_subdirs(os.path.join(data_dir, "stock"))

            news_count = self._count_files_in_subdirs(os.path.join(data_dir, "news"))

            policy_count = self._count_files_in_subdirs(os.path.join(data_dir, "policy"))

            fund_count = self._count_files_in_subdirs(os.path.join(data_dir, "fund"))

            st.metric("股票数据文件", stock_count)

            st.metric("新闻数据文件", news_count)

        with col2:
            st.metric("政策数据文件", policy_count)

            st.metric("基金数据文件", fund_count)

        # 刷新统计按钮

        if st.button("刷新统计", key="refresh_statistics"):
            st.success("统计信息已刷新")

            st.experimental_rerun()

    def _refresh_all_caches(self):
        """刷新所有缓存"""
        success_count = 0
        total_count = len([m for m in self.meta_managers.values() if m is not None])

        progress_bar = st.progress(0)
        status_text = st.empty()

        try:
            # 刷新统一数据状态服务缓存
            from services.unified_data_status_service import unified_data_status_service

            unified_data_status_service.clear_cache()

            # 刷新统一状态查询服务缓存
            unified_status_service.invalidate_cache()

            # 刷新其他缓存
            if hasattr(self, "data_status_checker"):
                self.data_status_checker.clear_cache()

            if hasattr(self, "meta_manager"):
                self.meta_manager.clear_cache()

        except Exception as e:
            st.error(f"刷新服务缓存失败: {str(e)}")

        # 刷新meta_managers缓存
        for i, (data_type, manager) in enumerate(self.meta_managers.items()):
            if manager:
                try:
                    status_text.text(f"正在刷新 {data_type} 缓存...")
                    if hasattr(manager, "refresh_cache"):
                        manager.refresh_cache()
                    success_count += 1
                except Exception as e:
                    st.error(f"刷新{data_type}缓存失败: {str(e)}")
                progress_bar.progress((i + 1) / len(self.meta_managers))

        status_text.text("缓存刷新完成")
        st.success(f"成功刷新 {success_count}/{total_count} 个缓存")

    def _clean_expired_caches(self):
        """清理过期缓存"""

        st.info("清理过期缓存功能开发中...")

    def _validate_data_integrity(self):
        """验证数据完整性"""

        st.subheader("📊 数据完整性验证")

        # 创建两列布局

        col1, col2 = st.columns([2, 1])

        with col1:
            # 股票代码输入

            symbols_input = st.text_area(
                "股票代码 (每行一个或用逗号分隔)",
                placeholder="例如：000001.SZ\n000002.SZ\n或 000001.SZ,000002.SZ",
                height=100,
            )

            # 解析股票代码

            symbols = []

            if symbols_input.strip():
                # 支持换行符和逗号分隔

                raw_symbols = symbols_input.replace("\n", ",").split(",")

                symbols = [s.strip().upper() for s in raw_symbols if s.strip()]

        with col2:
            # 验证级别选择

            integrity_level = st.selectbox(
                "验证级别",
                options=["BASIC", "STANDARD", "COMPREHENSIVE"],
                index=1,
                help="BASIC: 基础检查\nSTANDARD: 标准检查\nCOMPREHENSIVE: 全面检查",
            )

            # 数据类型选择 - 使用统一数据类型管理器

            from core.config.unified_data_type_manager import unified_data_type_manager
            from trad_data.data_type_definitions import DataType

            # 获取可用的数据类型选项

            available_types = [DataType.STOCK, DataType.FUND_DATA]

            type_options = {
                dt: unified_data_type_manager.get_display_name(dt) for dt in available_types
            }

            selected_data_type = st.selectbox(
                "数据类型",
                options=list(type_options.keys()),
                format_func=lambda x: type_options[x],
                index=0,
            )

            # 转换为catalog字符串格式（用于后续处理）

            data_type = unified_data_type_manager.get_catalog_string(selected_data_type)

            # 验证按钮

            validate_btn = st.button("🔍 开始验证", type="primary", disabled=len(symbols) == 0)

        # 显示解析的股票代码

        if symbols:
            st.info(
                f"将验证 {len(symbols)} 只股票: "
                f"{', '.join(symbols[:5])}{'...' if len(symbols) > 5 else ''}"
            )

        # 执行验证

        if validate_btn and symbols:
            try:
                # 导入数据完整性服务

                from infra.int_data.i_data_integrity_service import (
                    IntegrityCheckLevel as IntegrityLevel,
                )
                from infra.persistence.data_integrity_service import DataIntegrityService

                # 创建完整性服务实例

                integrity_service = DataIntegrityService(self.config_manager)

                # 转换验证级别

                level_map = {
                    "BASIC": IntegrityLevel.BASIC,
                    "STANDARD": IntegrityLevel.STANDARD,
                    "COMPREHENSIVE": IntegrityLevel.STRICT,  # 使用STRICT替代COMPREHENSIVE
                }

                level = level_map[integrity_level]

                # 显示进度

                progress_bar = st.progress(0)

                status_text = st.empty()

                status_text.text(f"正在验证 {len(symbols)} 只股票的数据完整性...")

                progress_bar.progress(0.1)

                # 执行完整性检查

                report = integrity_service.check_data_integrity(
                    symbols=symbols, level=level, data_type=data_type
                )

                progress_bar.progress(1.0)

                status_text.text("验证完成")

                # 显示验证结果

                st.success("✅ 数据完整性验证完成")

                # 创建结果展示区域

                result_col1, result_col2 = st.columns([1, 1])

                with result_col1:
                    # 总体统计

                    st.metric("验证股票数", report.total_symbols)

                    st.metric("通过验证", report.passed_symbols, delta=None)

                    st.metric(
                        "验证失败",
                        report.failed_symbols,
                        delta=None if report.failed_symbols == 0 else -report.failed_symbols,
                    )

                with result_col2:
                    # 问题统计

                    if report.summary:
                        st.metric("发现问题", report.summary.get("total_issues", 0))

                        st.metric("严重错误", report.summary.get("error_count", 0))

                        st.metric("警告信息", report.summary.get("warning_count", 0))

                # 详细问题列表

                if report.issues:
                    st.subheader("🔍 发现的问题")

                    # 按严重程度分组显示

                    error_issues = [i for i in report.issues if i.level == "error"]

                    warning_issues = [i for i in report.issues if i.level == "warning"]

                    info_issues = [i for i in report.issues if i.level == "info"]

                    if error_issues:
                        st.error(f"❌ 严重错误 ({len(error_issues)}个)")

                        for issue in error_issues:
                            st.write(f"• **{issue.symbol}**: {issue.message}")

                    if warning_issues:
                        st.warning(f"⚠️ 警告信息 ({len(warning_issues)}个)")

                        for issue in warning_issues:
                            st.write(f"• **{issue.symbol}**: {issue.message}")

                    if info_issues:
                        st.info(f"ℹ️ 提示信息 ({len(info_issues)}个)")

                        for issue in info_issues:
                            st.write(f"• **{issue.symbol}**: {issue.message}")

                else:
                    st.success("🎉 所有数据都通过了完整性验证！")

                # 修复建议

                if report.recommendations:
                    st.subheader("💡 修复建议")

                    for i, recommendation in enumerate(report.recommendations, 1):
                        st.write(f"{i}. {recommendation}")

                # 详细报告下载

                if st.button("📥 下载详细报告"):
                    import json
                    from datetime import datetime

                    # 生成报告数据

                    report_data = {
                        "timestamp": datetime.now().isoformat(),
                        "validation_level": integrity_level,
                        "data_type": data_type,
                        "total_symbols": report.total_symbols,
                        "passed_symbols": report.passed_symbols,
                        "failed_symbols": report.failed_symbols,
                        "summary": report.summary,
                        "issues": [
                            {
                                "level": issue.level,
                                "category": issue.category,
                                "symbol": issue.symbol,
                                "message": issue.message,
                            }
                            for issue in report.issues
                        ],
                        "recommendations": report.recommendations,
                    }

                    # 提供下载

                    st.download_button(
                        label="下载JSON报告",
                        data=json.dumps(report_data, ensure_ascii=False, indent=2),
                        file_name=f"data_integrity_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                        mime="application/json",
                    )

            except Exception as e:
                st.error(f"数据完整性验证失败: {str(e)}")

                self.logger.error(f"数据完整性验证失败: {e}", exc_info=True)

    def _check_data_quality(self):
        """检查数据质量"""

        st.subheader("📈 数据质量检查")

        # 创建两列布局

        col1, col2 = st.columns([2, 1])

        with col1:
            # 股票代码输入

            symbols_input = st.text_area(
                "股票代码 (每行一个或用逗号分隔)",
                placeholder="例如：000001.SZ\n000002.SZ\n或 000001.SZ,000002.SZ",
                height=80,
            )

            # 解析股票代码

            symbols = []

            if symbols_input.strip():
                raw_symbols = symbols_input.replace("\n", ",").split(",")

                symbols = [s.strip().upper() for s in raw_symbols if s.strip()]

        with col2:
            # 质量检查选项

            check_missing_data = st.checkbox("检查缺失数据", value=True)

            check_outliers = st.checkbox("检查异常值", value=True)

            check_duplicates = st.checkbox("检查重复数据", value=True)

            # 检查按钮

            check_btn = st.button("🔍 开始检查", type="primary", disabled=len(symbols) == 0)

        # 显示解析的股票代码

        if symbols:
            st.info(
                f"将检查 {len(symbols)} 只股票的数据质量: "
                f"{', '.join(symbols[:5])}{'...' if len(symbols) > 5 else ''}"
            )

        # 执行质量检查

        if check_btn and symbols:
            try:
                # 导入数据验证框架

                from infra.persistence.data_validation_framework import DataValidationFramework

                # 创建验证框架实例

                validation_framework = DataValidationFramework(self.config_manager)

                # 显示进度

                progress_bar = st.progress(0)

                status_text = st.empty()

                quality_results = []

                for i, symbol in enumerate(symbols):
                    status_text.text(f"正在检查 {symbol} 的数据质量...")

                    progress_bar.progress((i + 1) / len(symbols))

                    try:
                        # 执行数据质量检查

                        result = validation_framework.validate_data_quality(
                            symbol=symbol,
                            check_missing=check_missing_data,
                            check_outliers=check_outliers,
                            check_duplicates=check_duplicates,
                        )

                        quality_results.append(
                            {"symbol": symbol, "status": "success", "result": result}
                        )

                    except Exception as e:
                        quality_results.append(
                            {"symbol": symbol, "status": "error", "error": str(e)}
                        )

                status_text.text("质量检查完成")

                # 显示检查结果

                st.success("✅ 数据质量检查完成")

                # 统计结果

                success_count = len([r for r in quality_results if r["status"] == "success"])

                error_count = len([r for r in quality_results if r["status"] == "error"])

                col1, col2, col3 = st.columns(3)

                with col1:
                    st.metric("检查股票数", len(symbols))

                with col2:
                    st.metric("检查成功", success_count)

                with col3:
                    st.metric("检查失败", error_count)

                # 详细结果展示

                for result in quality_results:
                    if result["status"] == "success":
                        with st.expander(f"📊 {result['symbol']} - 质量检查结果"):
                            quality_data = result["result"]

                            if quality_data.get("issues"):
                                st.warning(f"发现 {len(quality_data['issues'])} 个质量问题")

                                for issue in quality_data["issues"]:
                                    st.write(f"• {issue}")

                            else:
                                st.success("数据质量良好，未发现问题")

                            # 显示统计信息

                            if quality_data.get("statistics"):
                                st.json(quality_data["statistics"])

                    else:
                        st.error(f"❌ {result['symbol']}: {result['error']}")

            except Exception as e:
                st.error(f"数据质量检查失败: {str(e)}")

                self.logger.error(f"数据质量检查失败: {e}", exc_info=True)

    def _start_news_download(self, limit: int, source: str):
        """开始新闻数据下载"""

        try:
            # 检查适配器是否初始化

            if not hasattr(self, "data_adapter") or not self.data_adapter:
                st.error("数据下载适配器未初始化")

                return

            # 准备数据源列表

            if source == "所有可用源":
                sources = None  # 使用所有可用数据源

            elif source == "百度经济热点":
                sources = ["baidu_economic"]

            else:
                sources = [source.lower().replace(" ", "_")]

            # 先进行dry-run分析

            analysis = self.data_adapter.trigger_news_download(
                sources=sources, days_back=1095, dry_run=True
            )

            if "error" in analysis:
                st.error(f"分析失败: {analysis['error']}")

                return

            # 初始化进度状态

            st.session_state.news_download_progress = {
                "status": "running",
                "progress": 0,
                "total": limit,
                "current_step": "初始化下载任务...",
                "downloaded": 0,
                "errors": [],
                "analysis": analysis,
                "adapter": self.data_adapter,
            }

            # 初始化历史记录

            if "news_download_history" not in st.session_state:
                st.session_state.news_download_history = []

            # 显示分析结果

            st.info(f"分析完成: {analysis.get('message', '准备开始下载')}")

            if analysis.get("gap_analysis", {}).get("total_gaps", 0) > 0:
                st.info(
                    f"预计时间: {analysis.get('estimated_time', 'N/A')}, "
                    f"数据量: {analysis.get('data_volume', 'N/A')}"
                )

            # 执行下载

            self._execute_news_download(limit, source)

        except Exception as e:
            st.error(f"启动新闻下载失败: {str(e)}")

            import traceback

            st.error(f"详细错误: {traceback.format_exc()}")

            if "news_download_progress" in st.session_state:
                st.session_state.news_download_progress["status"] = "error"

                st.session_state.news_download_progress["current_step"] = f"错误: {str(e)}"

    def _execute_news_download(self, limit: int, source: str):
        """执行新闻数据下载"""

        try:
            progress_state = st.session_state.get("news_download_progress")
            if not progress_state:
                st.error("新闻下载进度尚未初始化")
                return

            adapter = progress_state.get("adapter")
            if not adapter:
                st.error("新闻下载适配器未就绪")
                return

            progress_state.setdefault("started_at", time.time())
            progress_state.setdefault("triggered", False)

            if not progress_state["triggered"]:
                if source == "全部数据源":
                    sources = None
                elif source == "百度经济带":
                    sources = ["baidu_economic"]
                elif source:
                    sources = [source.lower().replace(" ", "_")]
                else:
                    sources = None

                progress_state["current_step"] = "开始执行新闻数据下载..."
                triggered = adapter.trigger_news_download(sources=sources, days_back=1095)
                if not triggered:
                    st.error("触发新闻下载失败")
                    progress_state["status"] = "error"
                    return
                progress_state["triggered"] = True

            task_status = adapter.get_task_status() or {}
            if "error" in task_status:
                st.error(f"下载失败: {task_status['error']}")
                progress_state["status"] = "error"
                self.refresh_manager.refresh_on_error(task_status)
                return

            progress = task_status.get("progress", progress_state.get("progress", 0))
            current_source = task_status.get("current_source", "N/A")
            completed = task_status.get("completed_sources", 0)
            total = task_status.get("total_sources", max(limit, 1))

            st.progress(min(progress, 100) / 100)
            st.write(f"当前进度: {current_source} ({completed}/{total})")

            progress_state.update(
                {
                    "status": task_status.get("status", "running"),
                    "progress": progress,
                    "current_step": f"正在处理数据源: {current_source}",
                    "downloaded": completed,
                    "total": total,
                }
            )

            if task_status.get("status") == "completed":
                total_news = task_status.get("total_news", 0)
                progress_state["status"] = "completed"
                progress_state["current_step"] = "下载完成"

                if "news_download_history" not in st.session_state:
                    st.session_state.news_download_history = []

                download_record = {
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "source": source,
                    "count": total_news,
                    "status": "成功",
                }
                st.session_state.news_download_history.append(download_record)
                if len(st.session_state.news_download_history) > 10:
                    st.session_state.news_download_history = st.session_state.news_download_history[
                        -10:
                    ]

                st.success(f"成功下载 {total_news} 条新闻数据")
                return

            if time.time() - progress_state["started_at"] >= 300:
                st.warning("新闻下载超时，请稍后重试")
                progress_state["status"] = "timeout"
                return

            self.refresh_manager.refresh_if_download_progress_changed(task_status)

        except Exception as e:
            st.error(f"新闻下载过程中出现异常: {e}")
            import traceback

            st.error(f"详细错误: {traceback.format_exc()}")

            progress_state = st.session_state.get("news_download_progress")
            if progress_state is not None:
                progress_state["status"] = "error"
                progress_state.setdefault("errors", []).append(str(e))

                if "news_download_history" not in st.session_state:
                    st.session_state.news_download_history = []

                download_record = {
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "source": source,
                    "count": 0,
                    "status": "失败",
                    "error": str(e),
                }
                st.session_state.news_download_history.append(download_record)

    def _render_news_download_progress(self):
        """渲染新闻下载进度"""

        progress_data = st.session_state.news_download_progress

        st.write("**下载进度**")

        # 进度条

        st.progress(progress_data["progress"] / 100)

        # 状态信息

        col1, col2, col3 = st.columns(3)

        with col1:
            if progress_data["status"] == "running":
                st.info(f"🔄 进行中: {progress_data['progress']}%")

            elif progress_data["status"] == "completed":
                st.success(f"✅ 已完成: {progress_data['progress']}%")

            else:
                st.error(f"❌ 失败: {progress_data['progress']}%")

        with col2:
            st.write(f"**已下载**: {progress_data.get('downloaded', 0)} 条")

        with col3:
            if st.button("清除进度", key="clear_news_progress"):
                del st.session_state.news_download_progress

                st.experimental_rerun()

        # 当前步骤

        st.write(f"**当前步骤**: {progress_data['current_step']}")

        # 如果完成，自动清除进度（延迟5秒）
        # 自动刷新提示，由刷新管理器控制节奏
        if progress_data["status"] in ["completed", "error"]:
            self.refresh_manager.refresh_on_user_action("news_download_finished")
            return

    def _render_single_stock_query(self):
        """渲染单只股票查询功能"""

        st.subheader("🔍 单只股票查询")

        # 数据类型选择 - 使用统一数据类型管理器

        from trad_data.data_type_definitions import DataType

        # 定义可用的数据类型（保持原有功能）

        available_query_types = [
            (DataType.STOCK, "股票日线数据"),
            (DataType.STOCK, "股票分钟数据"),  # 暂时映射到STOCK
            (DataType.INDEX_DAILY, "指数数据"),
        ]

        # 创建显示选项

        display_options = [display_name for _, display_name in available_query_types]

        selected_display = st.selectbox(
            "选择数据类型", display_options, key="single_stock_data_type"
        )

        # 根据选择获取对应的DataType

        data_type = selected_display  # 保持原有的字符串格式用于后续处理

        # 股票代码输入

        stock_code = st.text_input(
            "请输入股票代码", placeholder="例如: 000001", key="single_stock_code"
        )

        if stock_code:
            try:
                import os

                import pandas as pd

                # 构建数据文件路径

                if data_type == "股票日线数据":
                    data_dir = os.path.join(self.data_dir, "stock", "daily")

                    filename = f"{stock_code}_daily.csv"

                elif data_type == "股票分钟数据":
                    data_dir = os.path.join(self.data_dir, "stock", "minute")

                    filename = f"{stock_code}_minute.csv"

                else:
                    data_dir = os.path.join(self.data_dir, "index")

                    filename = f"{stock_code}_index.csv"

                file_path = os.path.join(data_dir, filename)

                # 检查文件是否存在

                if os.path.exists(data_dir) and filename in os.listdir(data_dir):
                    # 读取数据

                    df = pd.read_csv(file_path)

                    if not df.empty:
                        st.success(f"查询股票: {stock_code}")

                        # 显示基本统计信息

                        col1, col2, col3 = st.columns(3)

                        with col1:
                            st.metric("数据条数", len(df))

                        with col2:
                            if "date" in df.columns:
                                date_range = f"{df['date'].min()} ~ {df['date'].max()}"

                                st.metric("日期范围", date_range)

                        with col3:
                            if "close" in df.columns:
                                avg_price = df["close"].mean()

                                st.metric("平均价格", f"{avg_price:.2f}")

                        # 显示数据表格

                        st.subheader("数据预览")

                        st.dataframe(df.head(10), use_container_width=True)

                        # 提供下载按钮

                        csv_data = df.to_csv(index=False)

                        st.download_button(
                            label="下载完整数据", data=csv_data, file_name=filename, mime="text/csv"
                        )

                    else:
                        st.warning(f"股票 {stock_code} 的数据文件为空")

                else:
                    st.warning(f"未找到股票 {stock_code} 的{data_type}")

            except Exception as e:
                st.error(f"查询股票数据时出错: {str(e)}")

    def _trigger_full_load_async(self) -> bool:
        """触发异步全量数据加载"""

        try:
            if hasattr(self, "data_adapter") and self.data_adapter:
                result = self.data_adapter.trigger_unified_download(data_type="stock")

                return (
                    bool(result.get("success", False)) if isinstance(result, dict) else bool(result)
                )

            return False

        except Exception as e:
            st.error(f"触发全量加载失败: {str(e)}")

            return False

    def _render_task_status(self):
        """渲染任务状态"""

        st.subheader("📊 任务状态")

        if hasattr(self, "system_status") and self.system_status:
            try:
                status = self.system_status.get_data_loading_status()

                if status and status.get("status") != "idle":
                    # 显示进度条

                    progress = status.get("progress", 0)

                    st.progress(progress / 100.0 if progress <= 100 else 1.0)

                    # 显示详细信息

                    col1, col2, col3 = st.columns(3)

                    with col1:
                        st.metric("进度", f"{progress}%")

                    with col2:
                        completed = status.get("completed_stocks", 0)

                        total = status.get("total_stocks", 0)

                        st.metric("完成数量", f"{completed}/{total}")

                    with col3:
                        current = status.get("current_stock", "N/A")

                        st.metric("当前处理", current)

                    st.info(f"任务状态: {status.get('status', 'unknown')}")

                else:
                    st.info("当前没有运行中的任务")

            except Exception as e:
                st.error(f"获取任务状态失败: {str(e)}")

        else:
            st.info("系统状态服务未初始化")

    def _render_batch_update(self):
        """渲染批量更新功能"""

        st.subheader("📦 批量更新")

        if self.data_status_checker:
            try:
                status = self.data_status_checker.check()

                st.info(status.get("message", "数据状态检查完成"))

            except Exception as e:
                st.error(f"数据状态检查失败: {str(e)}")

        # 更新选项

        update_option = st.radio(
            "选择更新方式", ["更新所有股票", "增量更新", "自定义更新"], key="batch_update_option"
        )

        if st.button("开始批量更新", key="start_batch_update"):
            st.info(f"开始{update_option}...")

        # 总是渲染任务状态

        self._render_task_status()

    def _render_index_info(self):
        """渲染指数信息"""

        st.subheader("📊 指数信息")

        # 模拟索引数据文件路径

        index_file_path = os.path.join(self.data_dir, "index_info.json")

        if os.path.exists(index_file_path):
            try:
                import json

                with open(index_file_path, encoding="utf-8") as f:
                    index_data = json.load(f)

                # 创建三列布局显示指标

                col1, col2, col3 = st.columns(3)

                with col1:
                    symbols_count = len(index_data.get("symbols", {}))

                    st.metric("股票数量", f"{symbols_count}只")

                with col2:
                    date_ranges_count = len(index_data.get("date_ranges", {}))

                    st.metric("数据年份", f"{date_ranges_count}年")

                with col3:
                    last_updated = index_data.get("last_updated", "N/A")

                    st.metric("最后更新", last_updated)

                # 可折叠的详细信息

                with st.expander("🔍 查看详细索引信息", expanded=False):
                    st.json(index_data)

            except Exception as e:
                st.error(f"读取索引信息失败: {str(e)}")

        else:
            st.info("索引信息文件不存在，请先生成索引数据。")

    def _count_files_in_subdirs(self, directory: str) -> int:
        """统计子目录中的文件数量"""

        try:
            import os

            count = 0

            if os.path.exists(directory):
                for _root, _dirs, files in os.walk(directory):
                    count += len(files)

            return count

        except Exception:
            return 0

    def _init_downloader(self):
        """初始化数据下载器"""

        try:
            if self.data_adapter is None:
                self.data_adapter = DataDownloadAdapter()
            if self.stock_downloader is None:
                self.stock_downloader = UnifiedDataDownloader()
            self.logger.debug("数据下载器已就绪（共享实例）")
        except Exception as e:
            st.error(f"初始化数据下载器失败: {str(e)}")
            self.data_adapter = None
            self.stock_downloader = None

    def _download_unified_data(self):
        """重构后的统一数据下载方法 - 使用统一数据状态服务"""

        if not hasattr(self, "data_adapter") or not self.data_adapter:
            st.error("数据下载适配器未初始化")

            return

        # 导入统一数据状态服务

        task_state = get_task_status("unified_download")
        if task_state:
            if task_state.get("state") == "running":
                st.info("后台统一下载任务正在执行中...")
                self.refresh_manager.refresh_if_download_progress_changed(task_state)
                return
            message = (
                "后台统一下载已完成"
                if task_state.get("state") == "completed"
                else f"后台任务失败: {task_state.get('error', '未知错误')}"
            )
            (st.success if task_state.get("state") == "completed" else st.error)(message)
            clear_task("unified_download")

        try:
            from services.unified_data_status_service import (
                unified_data_status_service,  # noqa: F401
            )

        except ImportError:
            st.error("统一数据状态服务未找到，请检查服务是否正确安装")

            return

        # 获取股票池

        symbols = self._get_stock_symbols_for_download()

        if not symbols:
            st.error("🚨 股票基础信息获取失败，无法进行数据分析")

            st.warning("请检查数据源配置或网络连接，确保能够获取股票基础信息")

            return

        # 获取指数代码列表

        index_symbols = self._get_index_symbols_for_download()

        if not index_symbols:
            st.warning("未找到指数配置")

            return

        try:
            # 使用统一编排器进行数据分析（方案B2.1核心改动）

            with st.spinner("正在分析数据状态..."):
                from services.data_operation_service import DataOperationService

                data_operation_service = DataOperationService()

                orchestration_result = (
                    data_operation_service.orchestrate_unified_data_analysis_and_download(
                        stock_symbols=symbols,
                        index_symbols=index_symbols,
                        enable_integrity_check=True,
                        use_cache=False,  # 禁用缓存以获取最新状态
                    )
                )

                if not orchestration_result.get("success", False):
                    st.error(f"数据分析编排失败: {orchestration_result.get('error', '未知错误')}")

                    return

                # 从编排结果中提取分析数据

                analysis_results = orchestration_result["analysis_results"]

                stock_analysis = analysis_results["stock"]

                fund_analysis = analysis_results["fund"]

                index_analysis = analysis_results["index"]

            # 显示分析结果

            st.subheader("📊 数据状态分析结果")

            col1, col2, col3 = st.columns(3)

            with col1:
                st.write("**股票数据:**")

                self._display_analysis_summary(stock_analysis, "股票")

            with col2:
                st.write("**资金数据:**")

                self._display_analysis_summary(fund_analysis, "资金")

            with col3:
                st.write("**指数数据:**")

                self._display_analysis_summary(index_analysis, "指数")

            # 从编排结果中获取下载需求

            download_needs = orchestration_result["download_needs"]

            stock_needs_download = download_needs["stock"]

            fund_needs_download = download_needs["fund"]

            index_needs_download = download_needs["index"]

            summary = orchestration_result["summary"]

            if not summary["needs_download"]:
                st.success(
                    f"🎉 所有数据都是最新的，无需下载！（总计检查 "
                    f"{summary['stock_symbols_count']} 只股票，"
                    f"{summary['index_symbols_count']} 只指数）"
                )

                return

            # 检查是否有正在运行的任务

            if self._is_download_task_running():
                self._display_running_task_status()

                return

            # 显示下载确认按钮

            self._render_download_confirmation(
                stock_needs_download,
                fund_needs_download,
                index_needs_download,
                symbols,
                index_symbols,
            )

        except Exception as e:
            st.error(f"数据状态分析失败: {str(e)}")

            with st.expander("查看详细错误信息"):
                st.code(str(e))

    def _get_index_symbols_for_download(self) -> list[str]:
        """获取用于下载的指数代码列表"""

        try:
            # 从UniverseResolver获取大盘指数列表

            from core.services.universe_resolver import UniverseResolver

            resolver = UniverseResolver()

            indices = resolver.get_major_indices()

            return [asset.symbol for asset in indices]

        except Exception as e:
            st.error(f"获取指数列表失败: {str(e)}")

            # 返回默认指数列表

            return ["000001.SH", "399001.SZ", "399006.SZ", "000300.SH", "000905.SH"]

    def _get_stock_symbols_for_download(self) -> list[str]:
        """获取用于下载的股票代码列表"""

        try:
            # 使用工厂类获取正确配置的StockPoolManager实例

            from trad_data.stock_pool_factory import StockPoolManagerFactory

            factory = StockPoolManagerFactory.get_instance()

            spm = factory.get_stock_pool_manager(
                config_manager=getattr(self, "config_manager", None)
            )

            # 使用轻量级模式获取股票池，避免触发大量历史数据下载

            stock_pool = spm.get_stock_pool(lightweight=True)

            if stock_pool is not None and not stock_pool.empty:
                symbols = stock_pool["symbol"].tolist()

                if symbols:
                    return symbols

            # 尝试从配置获取股票池

            if hasattr(self, "config_manager") and self.config_manager:
                config = self.config_manager.get_config()

                symbols = config.get("stock_pool", [])

                if symbols:
                    return symbols

            # 股票池获取失败，返回空列表而不是硬编码股票池

            return []

        except Exception as e:
            # 记录异常但不使用硬编码股票池

            import streamlit as st

            st.error(f"获取股票池失败: {str(e)}")

            return []

    def _display_analysis_summary(self, analysis_result, data_name: str, sample_size: int = 5):
        """显示分析结果摘要







        Args:



            analysis_result: 分析结果对象



            data_name: 数据类型名称



            sample_size: 详情展示的样例数量，默认5条



        """

        try:
            # 显示状态级别

            level_colors = {"OK": "🟢", "WARNING": "🟡", "ERROR": "🔴"}

            level_icon = level_colors.get(analysis_result.status_level.name, "⚪")

            st.write(f"状态: {level_icon} {analysis_result.status_level.name}")

            # 显示缺口统计 - 使用真实的total_gaps

            if analysis_result.total_gaps > 0:
                st.warning(f"{data_name}：共 {analysis_result.total_gaps} 个数据缺口")

                # 显示缺口详情

                if analysis_result.gap_details:
                    with st.expander(f"查看{data_name}数据缺口详情（仅展示前{sample_size}条）"):
                        # 显示样例详情

                        display_gaps = analysis_result.gap_details[:sample_size]

                        for gap in display_gaps:
                            st.write(
                                f"• {gap.symbol}: {gap.start_date} ~ {gap.end_date} "
                                f"({gap.missing_days}天)"
                            )

                        # 如果有更多缺口，显示提示

                        if analysis_result.total_gaps > sample_size:
                            remaining = analysis_result.total_gaps - sample_size

                            st.info(
                                f"💡 还有 {remaining} 个缺口未显示，共计 "
                                f"{analysis_result.total_gaps} 个缺口"
                            )

            else:
                st.success(f"{data_name}数据完整")

            # 显示时间信息

            st.caption(f"分析时间: {analysis_result.analysis_time.strftime('%H:%M:%S')}")

        except Exception as e:
            st.error(f"显示{data_name}分析结果失败: {e}")

    def _is_download_task_running(self) -> bool:
        """检查是否有下载任务正在运行（统一状态查询版本）"""

        try:
            # 使用统一状态查询服务，消除重复调用

            return unified_status_service.is_any_download_running()

        except Exception:
            return False

    def _display_running_task_status(self):
        """显示正在运行的任务状态（统一状态查询版本）"""

        st.info("📥 数据下载任务正在运行中...")

        try:
            # 使用统一状态查询服务获取状态

            unified_status = unified_status_service.get_unified_task_status()

            if unified_status.progress > 0:
                progress_value = (
                    unified_status.progress / 100.0 if unified_status.progress <= 100 else 1.0
                )

                st.progress(progress_value)

                st.text(f"进度: {unified_status.progress_percentage:.1f}%")

            if unified_status.current_item:
                st.text(f"当前处理: {unified_status.current_item}")

            # 显示详细进度信息

            if unified_status.total_items > 0:
                st.text(f"已完成: {unified_status.completed_items}/{unified_status.total_items}")

            # 显示错误信息

            if unified_status.has_error and unified_status.error_message:
                st.error(f"错误: {unified_status.error_message}")

            # 使用智能刷新管理器，避免不必要的刷新

            if self.refresh_manager and self.refresh_manager.should_refresh(
                RefreshTrigger.TASK_PROGRESS, {"progress": unified_status.progress}
            ):
                self.refresh_manager.request_refresh()

        except Exception as e:
            st.warning(f"获取任务状态失败: {e}")

    def _render_download_confirmation(
        self,
        stock_needs_download: bool,
        fund_needs_download: bool,
        index_needs_download: bool,
        symbols: list[str],
        index_symbols: list[str],
    ):
        """渲染下载确认界面"""

        st.markdown("### 🚀 开始数据下载")

        # 显示将要下载的内容

        download_items = []

        if stock_needs_download:
            download_items.append("股票数据")

        if fund_needs_download:
            download_items.append("资金数据")

        if index_needs_download:
            download_items.append("指数数据")

        info_text = f"将下载: {', '.join(download_items)}"

        if stock_needs_download or fund_needs_download:
            info_text += f" (共 {len(symbols)} 只股票)"

        if index_needs_download:
            info_text += f" (共 {len(index_symbols)} 个指数)"

        st.info(info_text)

        # 下载按钮

        if st.button("🚀 开始增量更新", key="confirm_unified_download", type="primary"):
            self._start_simplified_download(
                stock_needs_download,
                fund_needs_download,
                index_needs_download,
                symbols,
                index_symbols,
            )

    def _start_simplified_download(
        self,
        stock_needs_download: bool,
        fund_needs_download: bool,
        index_needs_download: bool,
        symbols: list[str],
        index_symbols: list[str],
    ):
        """启动简化的下载流程"""

        from core.audit import audit_logger, generate_trace_id

        trace_id = generate_trace_id()

        def download_worker():
            try:
                st.session_state["download_task_running"] = True

                # 记录审计日志

                audit_logger.log(
                    stage="unified_download",
                    event="download_started",
                    data={
                        "stock_download": stock_needs_download,
                        "fund_download": fund_needs_download,
                        "index_download": index_needs_download,
                        "symbols_count": len(symbols),
                        "index_symbols_count": len(index_symbols),
                    },
                    trace_id=trace_id,
                )

                # 执行下载

                if stock_needs_download:
                    self.data_adapter.trigger_unified_download(
                        use_full_market=True, data_type="stock", trace_id=trace_id
                    )

                if fund_needs_download:
                    self.data_adapter.trigger_unified_download(
                        use_full_market=True, data_type="fund_data", trace_id=trace_id
                    )

                if index_needs_download:
                    self.data_adapter.trigger_unified_download(
                        use_full_market=False,  # 指数使用指定列表
                        data_type="index",
                        symbols=index_symbols,
                        trace_id=trace_id,
                    )

                # 清理缓存

                self._refresh_all_caches()

                audit_logger.log(
                    stage="unified_download",
                    event="download_completed",
                    data={"success": True},
                    trace_id=trace_id,
                )

            except Exception as e:
                audit_logger.log(
                    stage="unified_download",
                    event="download_failed",
                    data={"error": str(e)},
                    trace_id=trace_id,
                )

            finally:
                st.session_state["download_task_running"] = False

        submit_background_task("unified_download", download_worker)
        st.success("数据下载已启动，请稍等片刻查看进度...")
        self.refresh_manager.refresh_on_user_action("download_progress")
        return

    def _download_with_retry(self, data_type: str, progress_key: str):
        """带重试的统一数据下载流程。"""

        from core.audit import generate_trace_id

        progress_state = st.session_state.setdefault(progress_key, {})
        next_retry_at = progress_state.get("next_retry_at")
        if next_retry_at and time.time() < next_retry_at:
            self.refresh_manager.refresh_on_user_action("retry_waiting")
            return

        trace_id = generate_trace_id()
        max_retries = 3
        retry_interval = 30  # 秒

        start_attempt = progress_state.get("retry_count", 0)

        for attempt in range(start_attempt, max_retries + 1):
            try:
                if attempt == 0:
                    progress_state["status"] = "running"
                    progress_state["current_step"] = f"{data_type} 下载中..."
                else:
                    progress_state["status"] = "retrying"
                    progress_state["retry_count"] = attempt
                    progress_state["current_step"] = f"第 {attempt} 次重试: {data_type}"

                result = self.data_adapter.trigger_unified_download(
                    use_full_market=True, data_type=data_type, trace_id=trace_id
                )

                if result:
                    progress_state["status"] = "completed"
                    progress_state["progress"] = 100
                    progress_state["current_step"] = f"{data_type} 下载完成"
                    progress_state.pop("next_retry_at", None)
                    return

                raise Exception(f"{data_type} 下载失败")

            except Exception as exc:  # noqa: BLE001
                error_msg = str(exc)

                if attempt < max_retries:
                    progress_state["status"] = "retrying"
                    progress_state["retry_count"] = attempt + 1
                    progress_state["current_step"] = f"准备重试: {error_msg}"
                    progress_state["next_retry_at"] = time.time() + retry_interval
                    self.refresh_manager.refresh_on_user_action("retry_waiting")
                    return

                progress_state["retry_count"] = max_retries
                try:
                    progress_state["status"] = "tolerance_mode"
                    progress_state["current_step"] = "进入容错模式下载..."
                    tolerance_result = self.data_adapter.trigger_unified_download(
                        use_full_market=True,
                        data_type=data_type,
                        fail_fast=False,
                        error_handling="tolerant",
                    )
                    if tolerance_result:
                        progress_state["status"] = "completed"
                        progress_state["progress"] = 100
                        progress_state["current_step"] = f"{data_type} 已经通过容错模式下载完成"
                    else:
                        progress_state["status"] = "error"
                        progress_state["current_step"] = f"{data_type} 容错模式仍失败"
                except Exception as tolerance_error:  # noqa: BLE001
                    progress_state["status"] = "error"
                    progress_state["current_step"] = f"容错模式失败: {tolerance_error}"
                finally:
                    progress_state.pop("next_retry_at", None)
                return

    def _download_fund_data(self):
        """下载资金数据"""

        if not hasattr(self, "data_adapter") or not self.data_adapter:
            st.error("数据下载适配器未初始化")

            return

        try:
            # 先进行dry-run分析（使用全量市场数据，资金数据类型）

            with st.spinner("正在分析资金数据需求..."):
                dry_run_result = self.data_adapter.trigger_unified_download(
                    dry_run=True, use_full_market=True, data_type="fund_data"
                )

            if isinstance(dry_run_result, dict) and "error" in dry_run_result:
                st.error(f"分析失败: {dry_run_result['error']}")

                return

            # 显示分析结果

            if isinstance(dry_run_result, dict):
                st.info(f"股票数量: {dry_run_result.get('stock_count', 0)}")

                st.info(f"预计下载时间: {dry_run_result.get('estimated_time', 'N/A')}")

                st.info(f"预计数据量: {dry_run_result.get('data_volume', 'N/A')}")

                st.info(f"状态: {dry_run_result.get('message', 'N/A')}")

                # 从gap_analysis中提取日期范围

                gap_analysis = dry_run_result.get("gap_analysis", {})

                gaps = gap_analysis.get("gaps", [])

                if gaps:
                    # 计算所有缺口的日期范围

                    start_dates = []

                    end_dates = []

                    for gap in gaps:
                        date_range = gap.get("date_range", {})

                        if date_range.get("start"):
                            start_dates.append(date_range["start"])

                        if date_range.get("end"):
                            end_dates.append(date_range["end"])

                    if start_dates and end_dates:
                        overall_start = min(start_dates)

                        overall_end = max(end_dates)

                        st.info(f"日期范围: {overall_start} 到 {overall_end}")

                    else:
                        st.info("日期范围: 数据完整，无需下载")

                else:
                    st.info("日期范围: 数据完整，无需下载")

            # 检查是否有正在运行的任务

            task_status = self.data_adapter.get_task_status()

            is_running = (
                task_status.get("status") == "running" if "status" in task_status else False
            )

            # 确认下载按钮

            if is_running:
                st.button("正在下载中...", key="confirm_fund_download", disabled=True)

                # 显示实时进度

                progress = task_status.get("progress", 0)

                completed = task_status.get("completed_stocks", 0)

                total = task_status.get("total_stocks", 0)

                current = task_status.get("current_stock", "N/A")

                st.progress(progress / 100.0 if progress <= 100 else 1.0)

                st.text(f"进度: {progress}% ({completed}/{total})")

                st.text(f"当前处理: {current}")

                # 自动刷新页面以更新进度

                self.refresh_manager.refresh_if_download_progress_changed(task_status)
                return

            else:
                if st.button("确认开始下载", key="confirm_fund_download"):
                    # 异步启动下载任务

                    def start_download():
                        """在后台线程中启动下载"""

                        try:
                            # 初始化资金下载进度状态

                            st.session_state["fund_download_progress"] = {
                                "status": "running",
                                "progress": 0,
                                "current_step": "正在启动资金数据下载...",
                                "downloaded": 0,
                                "total": 0,
                            }

                            result = self.data_adapter.trigger_unified_download(
                                dry_run=False, use_full_market=True, data_type="fund_data"
                            )

                            if result:
                                st.session_state["fund_download_progress"]["status"] = "completed"

                                st.session_state["fund_download_progress"]["progress"] = 100

                                st.session_state["fund_download_progress"]["current_step"] = (
                                    "资金数据下载完成"
                                )

                            else:
                                st.session_state["fund_download_progress"]["status"] = "error"

                                st.session_state["fund_download_progress"]["current_step"] = (
                                    "资金数据下载失败"
                                )

                        except Exception as e:
                            st.session_state["fund_download_progress"]["status"] = "error"

                            st.session_state["fund_download_progress"]["current_step"] = (
                                f"错误: {str(e)}"
                            )

                    # 启动后台下载
                    import threading

                    download_thread = threading.Thread(target=start_download)
                    download_thread.daemon = True

                    download_thread.start()

                    st.success("资金数据下载已启动，请稍等片刻查看进度...")

                    self.refresh_manager.refresh_if_download_progress_changed(task_status)
                    return

            # 显示资金下载进度（如果有）

            if "fund_download_progress" in st.session_state:
                self._render_download_progress("fund")

                # 如果正在下载，自动刷新页面

                if st.session_state["fund_download_progress"].get("status") == "running":
                    self.refresh_manager.refresh_if_download_progress_changed(task_status)
                    return

        except Exception as e:
            st.error(f"下载资金数据失败: {str(e)}")

            # 显示详细错误信息

            with st.expander("查看详细错误信息"):
                st.code(str(e))

    def _render_dual_download_progress(self):
        """渲染双进度条显示"""

        st.subheader("📊 数据更新进度")

        # 创建两列布局

        col1, col2 = st.columns(2)

        with col1:
            st.write("**📈 股票数据:**")

            if "stock_download_progress" in st.session_state:
                self._render_single_progress("stock_download_progress", "股票数据")

            else:
                st.info("未启动")

        with col2:
            st.write("**💰 资金数据:**")

            if "fund_download_progress" in st.session_state:
                self._render_single_progress("fund_download_progress", "资金数据")

            else:
                st.info("未启动")

        # 提供清除进度的选项

        stock_status = st.session_state.get("stock_download_progress", {}).get("status")

        fund_status = st.session_state.get("fund_download_progress", {}).get("status")

        if stock_status in ["completed", "error", "skipped"] and fund_status in [
            "completed",
            "error",
            "skipped",
        ]:
            if st.button("清除进度信息", key="clear_dual_progress"):
                if "stock_download_progress" in st.session_state:
                    del st.session_state["stock_download_progress"]

                if "fund_download_progress" in st.session_state:
                    del st.session_state["fund_download_progress"]

                st.experimental_rerun()

    def _render_single_progress(self, progress_key: str, data_name: str):
        """渲染单个进度条"""

        if progress_key not in st.session_state:
            return

        progress_info = st.session_state[progress_key]

        status = progress_info.get("status", "unknown")

        current_step = progress_info.get("current_step", "未知状态")

        progress = progress_info.get("progress", 0)

        retry_count = progress_info.get("retry_count", 0)

        max_retries = progress_info.get("max_retries", 3)

        # 显示当前状态

        if status == "running":
            st.info(f"⏳ {current_step}")

            if progress > 0:
                st.progress(progress / 100.0)

                st.text(f"进度: {progress}%")

            else:
                # 显示不确定进度条

                st.progress(0.5)

                st.text("处理中...")

        elif status == "retrying":
            st.warning(f"🔄 下载失败,重试中 {retry_count}/{max_retries}")

            if progress > 0:
                st.progress(progress / 100.0)

                st.text(f"失败前进度: {progress}%")

            else:
                st.progress(0.3)

                st.text(f"准备第 {retry_count} 次重试...")

        elif status == "completed":
            st.success(f"✅ {current_step}")

            st.progress(1.0)

        elif status == "error":
            if retry_count >= max_retries:
                st.error("❌ 重试失败，切换到容错模式")

            else:
                st.error(f"❌ {current_step}")

            # 显示失败时的进度（如果有）

            if progress > 0:
                st.progress(progress / 100.0)

                st.text(f"失败前进度: {progress}%")

        elif status == "tolerance_mode":
            st.warning("⚠️ 容错模式下载中...")

            if progress > 0:
                st.progress(progress / 100.0)

                st.text(f"容错进度: {progress}%")

        elif status == "skipped":
            st.success(f"✅ {current_step}")

        elif status == "pending":
            st.info(f"⏳ {current_step}")

        # 显示详细信息（如果有）

        downloaded = progress_info.get("downloaded", 0)

        total = progress_info.get("total", 0)

        if total > 0:
            st.text(f"已完成: {downloaded}/{total}")

        # 显示重试信息

        if retry_count > 0 and status not in ["completed", "skipped"]:
            st.text(f"重试次数: {retry_count}/{max_retries}")


def render_data_management_page():
    """渲染数据管理页面的入口函数"""

    render_page(DataManagementPage)
