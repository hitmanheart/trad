import os
import time
from datetime import datetime
from typing import Any

import streamlit as st

from services.unified_data_download_service import UnifiedDataDownloadService
from services.unified_data_downloader import UnifiedDataDownloader  # 保持向后兼容
from trad_data.metadata.manager_factory import MetaManagerFactory
from ui.base_page import BasePage
from ui.components.catalog_data_status_display import CatalogDataStatusDisplay

# 导入基于Catalog的新架构组件
from ui.services.optimized_status_service import OptimizedStatusService
from ui.services.unified_status_query_service import unified_status_service
from ui.utils.smart_refresh_manager import RefreshTrigger, get_smart_refresh_manager


class DataManagementPage(BasePage):
    """数据管理页面 - 统一的多数据类型元数据管理界面"""

    def _get_catalog_service_with_di(self):
        """通过DI获取CatalogService实例，回退到直接实例化"""
        try:
            from core.di.bootstrap import get_initialized_container
            from core.interfaces.data_catalog_service import IDataCatalogService

            container = get_initialized_container()
            return container.get(IDataCatalogService)
        except Exception:
            pass
        from core.data.catalog_service import CatalogService

        return CatalogService()

    def _get_gap_analysis_service_with_di(self):
        """通过DI获取GapAnalysisService实例，回退到直接实例化"""
        try:
            from core.app_config import get_service

            app_config = get_service()
            if app_config and app_config.is_catalog_di_enabled():
                return app_config.get_gap_analysis_service()
        except Exception:
            pass
        from services.gap_analysis_service import GapAnalysisService

        return GapAnalysisService()

    def __init__(self):
        super().__init__(title="🗃️ 数据管理", page_id="data_management")

        # 初始化统一数据类型管理器（边界注入点）
        from core.config.unified_data_type_manager import unified_data_type_manager

        self.unified_type_manager = unified_data_type_manager

        self.meta_managers = self._initialize_meta_managers()
        # 初始化股票数据下载器
        self.stock_downloader = None  # 保持向后兼容
        self.data_adapter = None  # 新的统一适配器
        self._init_downloader()

        # 初始化配置管理器和系统状态
        try:
            from config.unified_config import UnifiedConfigManager

            self.config_manager = UnifiedConfigManager()
            self.data_dir = self.config_manager.get_config().get("data_dir", "/app/data")
        except Exception:
            self.config_manager = None
            self.data_dir = "/app/data"

        # 初始化系统状态和数据状态检查器
        try:
            from core.system_status import SystemStatus

            self.system_status = SystemStatus()
        except Exception:
            self.system_status = None

        try:
            from ui.utils.data_status_checker import DataStatusChecker

            self.data_status_checker = DataStatusChecker()
        except Exception:
            self.data_status_checker = None

        # 初始化基于Catalog的新架构服务（使用依赖注入）
        try:
            from core.app_config import get_app_config
            from ui.services.catalog_ui_data_service import CatalogUIDataService

            # 获取应用配置和依赖注入容器
            app_config = get_app_config()
            if not app_config.is_initialized():
                app_config.initialize()
            container = app_config.get_container()

            # 通过依赖注入获取CatalogUIDataService（支持渐进式迁移）
            self.catalog_ui_service = container.resolve(CatalogUIDataService)
            self.catalog_display = CatalogDataStatusDisplay()
            self.use_catalog_architecture = True  # 启用新架构

            # 记录迁移模式
            migration_mode = getattr(self.catalog_ui_service, "_migration_mode", "unknown")
            st.info(f"✅ Catalog架构初始化成功，迁移模式: {migration_mode}")

        except Exception as e:
            st.warning(f"Catalog架构初始化失败，回退到原有架构: {e}")
            # 回退到手动初始化
            try:
                # 尝试通过DI获取服务实例
                catalog_service = self._get_catalog_service_with_di()
                gap_analysis_service = self._get_gap_analysis_service_with_di()
                self.catalog_ui_service = CatalogUIDataService(
                    catalog_service, gap_analysis_service
                )
                self.catalog_display = CatalogDataStatusDisplay()
                self.use_catalog_architecture = True
                st.warning("⚠️ 使用手动初始化模式")
            except Exception as fallback_error:
                st.error(f"完全初始化失败: {fallback_error}")
                self.catalog_ui_service = None
                self.catalog_display = None
                self.use_catalog_architecture = False

        # 初始化优化的状态服务和刷新管理器（在data_adapter初始化后）
        self._init_optimized_services()

        # 设置统一状态查询服务的数据适配器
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

    def _init_optimized_services(self):
        """初始化优化的状态服务和刷新管理器"""
        try:
            # 确保data_adapter已初始化
            if self.data_adapter:
                self.optimized_status_service = OptimizedStatusService(self.data_adapter)
            else:
                self.optimized_status_service = None

            # 初始化智能刷新管理器
            self.refresh_manager = get_smart_refresh_manager()
        except Exception as e:
            print(f"初始化优化服务失败: {e}")
            self.optimized_status_service = None
            self.refresh_manager = None

    def render(self):
        """渲染数据管理页面"""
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
                    self.catalog_ui_service.clear_cache()
                    st.success("缓存已清理，正在重新加载数据...")
                    st.rerun()

            with col3:
                if st.button("📋 缓存信息", key="cache_info_catalog", help="查看当前缓存状态"):
                    cache_info = self.catalog_ui_service.get_cache_info()
                    with st.expander("缓存详情", expanded=True):
                        st.json(cache_info)

            with col4:
                if st.button(
                    "🔄 增量刷新", key="incremental_refresh_catalog", help="触发增量数据刷新"
                ):
                    success = self.catalog_ui_service.trigger_catalog_refresh("incremental")
                    if success:
                        st.success("已触发增量刷新，请稍后查看数据更新")
                    else:
                        st.error("触发增量刷新失败，请检查后台服务")

            with col5:
                if st.button("🔄 全量刷新", key="full_refresh_catalog", help="触发全量数据刷新"):
                    success = self.catalog_ui_service.trigger_catalog_refresh("full")
                    if success:
                        st.success("已触发全量刷新，请稍后查看数据更新")
                    else:
                        st.error("触发全量刷新失败，请检查后台服务")

            # 获取统一的数据模型（支持强制刷新）
            force_refresh = st.session_state.get("force_refresh_triggered", False)
            if force_refresh:
                st.session_state["force_refresh_triggered"] = False

            data_model = self.catalog_ui_service.get_ui_data_model(
                include_detailed_coverage=True, force_refresh=force_refresh
            )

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
            st.rerun()

    def _refresh_all_caches(self):
        """刷新所有缓存"""
        success_count = 0
        total_count = len([m for m in self.meta_managers.values() if m is not None])

        progress_bar = st.progress(0)
        status_text = st.empty()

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
                from core.data.data_integrity_service import DataIntegrityService, IntegrityLevel

                # 创建完整性服务实例
                integrity_service = DataIntegrityService(self.config_manager)

                # 转换验证级别
                level_map = {
                    "BASIC": IntegrityLevel.BASIC,
                    "STANDARD": IntegrityLevel.STANDARD,
                    "COMPREHENSIVE": IntegrityLevel.COMPREHENSIVE,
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
                from core.data.data_validation_framework import DataValidationFramework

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
            if "news_download_progress" not in st.session_state:
                st.error("下载状态未初始化")
                return

            adapter = st.session_state.news_download_progress.get("adapter")
            if not adapter:
                st.error("数据适配器未初始化")
                return

            progress_bar = st.progress(0)
            status_text = st.empty()

            # 准备数据源列表
            if source == "所有可用源":
                sources = None  # 使用所有可用数据源
            elif source == "百度经济热点":
                sources = ["baidu_economic"]
            else:
                sources = [source.lower().replace(" ", "_")]

            status_text.text("正在启动下载任务...")

            # 执行实际下载
            success = adapter.trigger_news_download(sources=sources, days_back=1095)  # 3年数据

            if success:
                # 监控下载进度
                max_wait_time = 300  # 最大等待5分钟
                start_time = time.time()

                while time.time() - start_time < max_wait_time:
                    task_status = adapter.get_task_status()

                    if "error" in task_status:
                        st.error(f"获取状态失败: {task_status['error']}")
                        break

                    progress = task_status.get("progress", 0)
                    current_source = task_status.get("current_source", "N/A")
                    completed = task_status.get("completed_sources", 0)
                    total = task_status.get("total_sources", 1)

                    progress_bar.progress(progress / 100)
                    status_text.text(f"正在处理: {current_source} ({completed}/{total})")

                    # 更新会话状态
                    st.session_state.news_download_progress.update(
                        {
                            "progress": progress,
                            "current_step": f"处理数据源: {current_source}",
                            "downloaded": completed,
                        }
                    )

                    if task_status.get("status") == "completed":
                        total_news = task_status.get("total_news", 0)
                        st.session_state.news_download_progress["status"] = "completed"
                        st.session_state.news_download_progress["current_step"] = "下载完成"

                        # 添加到历史记录
                        download_record = {
                            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "source": source,
                            "count": total_news,
                            "status": "成功",
                        }
                        st.session_state.news_download_history.append(download_record)

                        # 保持最近10条记录
                        if len(st.session_state.news_download_history) > 10:
                            st.session_state.news_download_history = (
                                st.session_state.news_download_history[-10:]
                            )

                        st.success(f"成功下载 {total_news} 条新闻数据")
                        break

                    time.sleep(2)  # 每2秒检查一次状态
                else:
                    st.warning("下载任务超时，请检查任务状态")
            else:
                st.error("下载任务启动失败")
                st.session_state.news_download_progress["status"] = "error"

        except Exception as e:
            st.error(f"下载过程中出错: {e}")
            import traceback

            st.error(f"详细错误: {traceback.format_exc()}")
            if "news_download_progress" in st.session_state:
                st.session_state.news_download_progress["status"] = "error"
                st.session_state.news_download_progress["errors"].append(str(e))

                # 记录错误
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
                st.rerun()

        # 当前步骤
        st.write(f"**当前步骤**: {progress_data['current_step']}")

        # 如果完成，自动清除进度（延迟5秒）
        if progress_data["status"] in ["completed", "error"]:
            import time

            time.sleep(2)  # 显示结果2秒后自动清除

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
            from config.unified_config import UnifiedConfigManager

            # 使用新的统一数据下载服务
            self.data_adapter = UnifiedDataDownloadService()

            # 保持旧的下载器以确保向后兼容
            config_manager = UnifiedConfigManager()
            self.stock_downloader = UnifiedDataDownloader(
                config_manager=config_manager
            )  # 保持向后兼容

            # 记录初始化成功
            print("数据下载器初始化完成（新旧架构并存）")
        except Exception as e:
            st.error(f"初始化数据下载器失败: {str(e)}")

    def _download_unified_data(self):
        """重构后的统一数据下载方法 - 使用统一数据状态服务"""
        if not hasattr(self, "data_adapter") or not self.data_adapter:
            st.error("数据下载适配器未初始化")
            return

        # 导入统一数据状态服务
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
                    f"🎉 所有数据都是最新的，无需下载！"
                    f"（总计检查 {summary['stock_symbols_count']} 只股票，"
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
            from services.universe_resolver import UniverseResolver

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
                                f"• {gap.symbol}: {gap.start_date} ~ "
                                f"{gap.end_date} ({gap.missing_days}天)"
                            )

                        # 如果有更多缺口，显示提示
                        if analysis_result.total_gaps > sample_size:
                            remaining = analysis_result.total_gaps - sample_size
                            st.info(
                                f"💡 还有 {remaining} 个缺口未显示，"
                                f"共计 {analysis_result.total_gaps} 个缺口"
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
        import threading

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

        # 启动后台线程
        download_thread = threading.Thread(target=download_worker)
        download_thread.daemon = True
        download_thread.start()

        st.success("数据下载已启动，请稍等片刻查看进度...")
        time.sleep(1)
        st.rerun()

    def _refresh_all_caches(self):
        """刷新所有相关缓存"""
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
            st.warning(f"缓存刷新部分失败: {e}")

    def _download_with_retry(self, data_type: str, progress_key: str):
        """带重试机制的数据下载方法

        Args:
            data_type: 数据类型 ('stock' 或 'fund_data')
            progress_key: 进度状态键名
        """
        # 生成trace_id用于审计日志贯通
        from core.audit import generate_trace_id

        trace_id = generate_trace_id()

        max_retries = 3
        retry_interval = 30  # 30秒重试间隔

        for attempt in range(max_retries + 1):  # 0, 1, 2, 3 (总共4次尝试)
            try:
                # 更新状态为运行中
                if attempt == 0:
                    st.session_state[progress_key]["status"] = "running"
                    st.session_state[progress_key]["current_step"] = f"正在更新{data_type}数据..."
                else:
                    st.session_state[progress_key]["status"] = "retrying"
                    st.session_state[progress_key]["retry_count"] = attempt
                    st.session_state[progress_key]["current_step"] = f"第{attempt}次重试中..."

                # 执行下载
                result = self.data_adapter.trigger_unified_download(
                    use_full_market=True, data_type=data_type, trace_id=trace_id
                )

                # 检查下载结果
                if result:
                    st.session_state[progress_key]["status"] = "completed"
                    st.session_state[progress_key]["progress"] = 100
                    st.session_state[progress_key]["current_step"] = f"{data_type}数据更新完成"
                    return  # 成功，退出重试循环
                else:
                    raise Exception(f"{data_type}数据下载返回失败结果")

            except Exception as e:
                error_msg = str(e)

                if attempt < max_retries:
                    # 还有重试机会
                    st.session_state[progress_key]["status"] = "retrying"
                    st.session_state[progress_key]["retry_count"] = attempt + 1
                    st.session_state[progress_key]["current_step"] = f"下载失败: {error_msg}"

                    # 等待重试间隔
                    time.sleep(retry_interval)
                else:
                    # 重试次数用完，切换到容错模式
                    st.session_state[progress_key]["retry_count"] = max_retries
                    try:
                        # 尝试容错模式下载
                        st.session_state[progress_key]["status"] = "tolerance_mode"
                        st.session_state[progress_key]["current_step"] = "切换到容错模式下载..."

                        # 使用容错模式参数
                        tolerance_result = self.data_adapter.trigger_unified_download(
                            use_full_market=True,
                            data_type=data_type,
                            fail_fast=False,  # 容错模式
                            error_handling="tolerant",
                        )

                        if tolerance_result:
                            st.session_state[progress_key]["status"] = "completed"
                            st.session_state[progress_key]["progress"] = 100
                            st.session_state[progress_key]["current_step"] = (
                                f"{data_type}数据容错模式完成"
                            )
                        else:
                            st.session_state[progress_key]["status"] = "error"
                            st.session_state[progress_key]["current_step"] = (
                                f"{data_type}数据容错模式也失败"
                            )

                    except Exception as tolerance_error:
                        st.session_state[progress_key]["status"] = "error"
                        st.session_state[progress_key]["current_step"] = (
                            f"容错模式失败: {str(tolerance_error)}"
                        )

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
                time.sleep(2)
                st.rerun()

            else:
                if st.button("确认开始下载", key="confirm_fund_download"):
                    # 异步启动下载任务
                    import threading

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
                    download_thread = threading.Thread(target=start_download)
                    download_thread.daemon = True
                    download_thread.start()

                    st.success("资金数据下载已启动，请稍等片刻查看进度...")
                    time.sleep(1)
                    st.rerun()

            # 显示资金下载进度（如果有）
            if "fund_download_progress" in st.session_state:
                self._render_download_progress("fund")

                # 如果正在下载，自动刷新页面
                if st.session_state["fund_download_progress"].get("status") == "running":
                    time.sleep(1)
                    st.rerun()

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
                st.rerun()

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
    page = DataManagementPage()
    page.render()
