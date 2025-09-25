"""
数据操作子组件
迁移自DataManagementPage的_render_data_operations方法
"""


import streamlit as st

from contracts.ui_components import ComponentMetadata, RenderContext, SubPageComponent


class DataOperationsComponent(SubPageComponent):
    """数据操作组件 - 包含股票、新闻、政策数据操作和系统管理功能"""
    
    def __init__(self):
        metadata = ComponentMetadata(
            name="data_operations",
            display_name="数据操作",
            description="数据操作管理，包含股票、新闻、政策数据操作和系统管理功能",
            version="1.0.0",
            dependencies=["data_adapter", "refresh_manager"]
        )
        super().__init__(metadata)
    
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

    def _render_single_stock_query(self):
        """渲染单只股票查询"""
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

    def _render_batch_update(self):
        """渲染批量更新"""
        st.write("**批量更新**")
        
        update_type = st.selectbox(
            "更新类型", 
            ["增量更新", "全量更新", "指定日期范围"]
        )
        
        if update_type == "指定日期范围":
            col1, col2 = st.columns(2)
            with col1:
                st.date_input("开始日期")
            with col2:
                st.date_input("结束日期")
        
        if st.button("🚀 开始批量更新", type="primary"):
            self._start_batch_update(update_type)

    def _download_unified_data(self):
        """下载统一数据"""
        try:
            data_adapter = self.get_service("data_adapter")
            # 调用数据适配器的统一下载方法
            with st.spinner("正在启动数据下载..."):
                result = data_adapter.trigger_unified_download(
                    use_full_market=True,
                    data_type="all"
                )
            
            if result:
                st.success("数据下载已启动，请稍后查看进度")
            else:
                st.error("数据下载启动失败")
        except Exception as e:
            st.error(f"下载失败: {e}")

    def _refresh_all_caches(self):
        """刷新所有缓存"""
        try:
            refresh_manager = self.get_service("refresh_manager")
            refresh_manager.refresh_all_caches()
            st.success("所有缓存已刷新")
        except Exception as e:
            st.error(f"缓存刷新失败: {e}")

    def _clean_expired_caches(self):
        """清理过期缓存"""
        try:
            refresh_manager = self.get_service("refresh_manager")
            refresh_manager.clean_expired_caches()
            st.success("过期缓存已清理")
        except Exception as e:
            st.error(f"缓存清理失败: {e}")

    def _validate_data_integrity(self):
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

    def _check_data_quality(self):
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

    def _query_single_stock(self, stock_code: str):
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

    def _start_batch_update(self, update_type: str):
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

    def _start_news_download(self, limit: int, source: str):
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

    def _render_news_download_progress(self):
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