"""
数据操作子组件
迁移自DataManagementPage的_render_data_operations方法
"""

import streamlit as st

from contracts.ui_components import ComponentMetadata, RenderContext, SubPageComponent


class DataOperationsComponent(SubPageComponent):
    """数据操作组件 - 提供数据下载、缓存管理等功能"""

    def __init__(self, context: RenderContext | None = None):
        metadata = ComponentMetadata(
            name="data_operations",
            display_name="数据操作",
            description="提供数据下载、缓存刷新、清理等操作功能",
            version="1.0.0",
            dependencies=["data_adapter", "refresh_manager"],
        )
        super().__init__(metadata)

        # 从上下文注入服务
        if context and context.session_data:
            for service_name in ["data_adapter", "refresh_manager"]:
                if service_name in context.session_data:
                    self.inject_service(service_name, context.session_data[service_name])

    def validate_dependencies(self) -> bool:
        """验证组件依赖是否满足"""
        try:
            # 检查必需的服务是否可用
            required_services = ["data_adapter", "refresh_manager"]
            for service_name in required_services:
                if service_name not in self._services:
                    return False
            return True
        except Exception:
            return False

    def render(self, context: RenderContext) -> None:
        """渲染数据操作组件"""
        try:
            self._render_data_operations()
        except Exception as e:
            st.error(f"数据操作组件渲染失败: {e}")

    def _render_data_operations(self) -> None:
        """渲染数据操作界面"""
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

    def _render_stock_data_operations(self) -> None:
        """渲染股票数据操作"""
        st.subheader("📈 股票数据操作")

        # 操作选项
        operation = st.radio("选择操作类型", ["🔍 查询单只股票", "📦 批量更新", "🧹 数据清理"], key="stock_operation")

        if operation == "🔍 查询单只股票":
            self._render_single_stock_query()
        elif operation == "📦 批量更新":
            self._render_batch_update()
        else:
            st.info("数据清理功能开发中...")

    def _render_news_data_operations(self) -> None:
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
            data_source = st.selectbox("选择数据源", ["百度经济热点", "所有可用源"], help="目前仅百度经济热点完全可用")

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

    def _render_policy_data_operations(self) -> None:
        """渲染政策数据操作"""
        st.subheader("📜 政策数据操作")
        st.info("政策数据操作功能开发中...")

    def _render_single_stock_query(self) -> None:
        """渲染单只股票查询界面"""
        st.write("**单只股票查询**")

        col1, col2 = st.columns([2, 1])

        with col1:
            stock_code = st.text_input("股票代码", placeholder="例如: 000001")

        with col2:
            if st.button("🔍 查询", type="primary"):
                if stock_code:
                    self._query_single_stock(stock_code)
                else:
                    st.warning("请输入股票代码")

    def _render_batch_update(self) -> None:
        """渲染批量更新界面"""
        st.write("**批量更新**")

        update_type = st.selectbox("更新类型", ["增量更新", "全量更新", "指定日期范围"])

        if update_type == "指定日期范围":
            col1, col2 = st.columns(2)
            with col1:
                st.date_input("开始日期")
            with col2:
                st.date_input("结束日期")

        if st.button("🚀 开始批量更新", type="primary"):
            self._start_batch_update(update_type)

    def _download_unified_data(self) -> None:
        """下载统一数据 - 获取近3年股票、资金和指数数据"""
        # 检查是否有缓存的分析结果
        if "unified_download_analysis" not in st.session_state:
            # 第一阶段：dry-run分析
            self._perform_dry_run_analysis()
            return

        # 第二阶段：显示结果并等待确认
        analysis_results = st.session_state["unified_download_analysis"]
        self._display_analysis_and_confirm(analysis_results)

    def _perform_dry_run_analysis(self) -> None:
        """执行dry-run分析并缓存结果"""
        try:
            from infra.int_data.i_data_download_service import DataTypeEnum

            data_adapter = self.get_service("data_adapter")

            # 按业务需求下载三种主要数据类型：股票、资金、指数
            data_types = [DataTypeEnum.STOCK, DataTypeEnum.FUND, DataTypeEnum.INDEX]

            with st.spinner("正在分析数据需求..."):
                # 进行dry-run预览缺口分析
                dry_run_results = []
                for data_type in data_types:
                    dry_result = data_adapter.trigger_unified_download(
                        use_full_market=True, data_type=data_type, dry_run=True
                    )
                    if dry_result and isinstance(dry_result, dict):
                        dry_run_results.append({"data_type": data_type.value, "result": dry_result})

                # 缓存分析结果
                st.session_state["unified_download_analysis"] = dry_run_results
                st.rerun()  # 刷新页面显示结果

        except Exception as e:
            st.error(f"数据分析失败: {e}")
            # 记录详细错误信息用于调试
            import traceback

            st.error(f"详细错误: {traceback.format_exc()}")

    def _display_analysis_and_confirm(self, analysis_results: list) -> None:
        """显示分析结果并等待用户确认"""
        try:
            # 显示缺口分析结果
            if analysis_results:
                st.info("📊 缺口分析完成，发现以下数据需要下载：")

                has_gaps = False
                for analysis in analysis_results:
                    data_type_name = analysis["data_type"]
                    result = analysis["result"]
                    if result.get("success") and result.get("total_gaps", 0) > 0:
                        gaps_count = result.get('total_gaps', 0)
                        st.write(f"- {data_type_name}: 发现 {gaps_count} 个缺口")
                        has_gaps = True

                if not has_gaps:
                    st.success("🎉 所有数据都是最新的，无需下载！")
                    # 清理缓存
                    if "unified_download_analysis" in st.session_state:
                        del st.session_state["unified_download_analysis"]
                    return

                # 添加确认下载按钮
                col1, col2 = st.columns([1, 1])

                with col1:
                    if st.button("🚀 确认下载", type="primary", key="confirm_unified_download"):
                        self._start_actual_download(analysis_results)
                        # 清理缓存
                        del st.session_state["unified_download_analysis"]

                with col2:
                    if st.button("❌ 取消", key="cancel_unified_download"):
                        st.info("已取消数据下载")
                        # 清理缓存
                        del st.session_state["unified_download_analysis"]
                        st.rerun()
            else:
                st.warning("未获取到有效的分析结果")
                # 清理缓存
                if "unified_download_analysis" in st.session_state:
                    del st.session_state["unified_download_analysis"]

        except Exception as e:
            st.error(f"显示分析结果失败: {e}")
            # 清理缓存
            if "unified_download_analysis" in st.session_state:
                del st.session_state["unified_download_analysis"]

    def _start_actual_download(self, analysis_results: list) -> None:
        """启动实际下载任务"""
        try:
            from core.audit import generate_trace_id
            from infra.int_data.i_data_download_service import DataTypeEnum
            from ui.components.download_entry import DownloadEntry

            data_adapter = self.get_service("data_adapter")
            trace_id = generate_trace_id()

            def download_worker():
                """下载工作函数"""
                download_results = []

                for analysis in analysis_results:
                    data_type_name = analysis["data_type"]
                    result = analysis["result"]

                    # 只下载有缺口的数据类型
                    if result.get("success") and result.get("total_gaps", 0) > 0:
                        # 将字符串转换为DataTypeEnum
                        if data_type_name.upper() == "STOCK":
                            data_type = DataTypeEnum.STOCK
                        elif data_type_name.upper() == "FUND":
                            data_type = DataTypeEnum.FUND
                        elif data_type_name.upper() == "INDEX":
                            data_type = DataTypeEnum.INDEX
                        else:
                            continue

                        download_result = data_adapter.trigger_unified_download(
                            use_full_market=True, data_type=data_type, dry_run=False, trace_id=trace_id
                        )

                        download_results.append(
                            {
                                "data_type": data_type_name,
                                "success": download_result
                                and (
                                    download_result.get("success", False)
                                    if isinstance(download_result, dict)
                                    else bool(download_result)
                                ),
                            }
                        )

                return len([r for r in download_results if r["success"]]) > 0

            # 使用DownloadEntry启动后台下载
            DownloadEntry.start_background_download(
                task_name="unified_download",
                download_func=download_worker,
                progress_key="unified_download_progress",
                data_name="统一数据下载",
                trace_id=trace_id,
            )

            st.success("✅ 数据下载已启动，请稍后查看进度")

        except Exception as e:
            st.error(f"启动下载失败: {e}")
            import traceback

            st.error(f"详细错误: {traceback.format_exc()}")

    def _refresh_all_caches(self) -> None:
        """刷新所有缓存"""
        try:
            refresh_manager = self.get_service("refresh_manager")
            refresh_manager.refresh_all_caches()
            st.success("所有缓存已刷新")
        except Exception as e:
            st.error(f"缓存刷新失败: {e}")

    def _clean_expired_caches(self) -> None:
        """清理过期缓存"""
        try:
            refresh_manager = self.get_service("refresh_manager")
            refresh_manager.clean_expired_caches()
            st.success("过期缓存已清理")
        except Exception as e:
            st.error(f"缓存清理失败: {e}")

    def _validate_data_integrity(self) -> None:
        """验证数据完整性"""
        try:
            data_adapter = self.get_service("data_adapter")
            with st.spinner("正在验证数据完整性..."):
                result = data_adapter.validate_data_integrity()

            if result.get("valid", False):
                st.success("数据完整性验证通过")
            else:
                st.warning(f"数据完整性问题: {result.get('message', '未知错误')}")
        except Exception as e:
            st.error(f"数据验证失败: {e}")

    def _check_data_quality(self) -> None:
        """检查数据质量"""
        try:
            data_adapter = self.get_service("data_adapter")
            with st.spinner("正在检查数据质量..."):
                result = data_adapter.check_data_quality()

            if result.get("quality_score", 0) > 0.8:
                st.success(f"数据质量良好，评分: {result.get('quality_score', 0):.2f}")
            else:
                st.warning(f"数据质量需要改善，评分: {result.get('quality_score', 0):.2f}")
        except Exception as e:
            st.error(f"数据质量检查失败: {e}")

    def _query_single_stock(self, stock_code: str) -> None:
        """查询单只股票"""
        try:
            data_adapter = self.get_service("data_adapter")
            with st.spinner(f"正在查询股票 {stock_code}..."):
                result = data_adapter.query_stock_data(stock_code)

            if result:
                st.success(f"股票 {stock_code} 查询成功")
                st.json(result)
            else:
                st.warning(f"未找到股票 {stock_code} 的数据")
        except Exception as e:
            st.error(f"股票查询失败: {e}")

    def _start_batch_update(self, update_type: str) -> None:
        """开始批量更新"""
        try:
            data_adapter = self.get_service("data_adapter")
            with st.spinner(f"正在启动{update_type}..."):
                result = data_adapter.start_batch_update(update_type)

            if result:
                st.success(f"{update_type}已启动")
            else:
                st.error(f"{update_type}启动失败")
        except Exception as e:
            st.error(f"批量更新失败: {e}")

    def _start_news_download(self, limit: int, source: str) -> None:
        """开始新闻下载"""
        try:
            data_adapter = self.get_service("data_adapter")
            with st.spinner("正在启动新闻抓取..."):
                result = data_adapter.start_news_download(limit, source)

            if result:
                st.success("新闻抓取已启动")
                # 更新session state
                if "news_download_progress" not in st.session_state:
                    st.session_state.news_download_progress = {}
                st.session_state.news_download_progress["status"] = "running"
            else:
                st.error("新闻抓取启动失败")
        except Exception as e:
            st.error(f"新闻抓取失败: {e}")

    def _render_news_download_progress(self) -> None:
        """渲染新闻下载进度"""
        progress_info = st.session_state.get("news_download_progress", {})

        if progress_info.get("status") == "running":
            st.info("新闻抓取进行中...")
            st.progress(0)

            # 这里可以添加实际的进度更新逻辑
            # 例如从后台任务获取进度信息

        elif progress_info.get("status") == "completed":
            st.success("新闻抓取完成")
            del st.session_state.news_download_progress
        elif progress_info.get("status") == "error":
            st.error(f"新闻抓取失败: {progress_info.get('error', '未知错误')}")
            del st.session_state.news_download_progress
