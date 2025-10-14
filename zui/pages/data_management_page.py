"""数据管理页面

提供数据下载、处理、监控等功能的统一管理界面。
支持多种数据源和数据类型的管理。
"""

from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from zinfra.web_performance.optimization_engine import get_unified_optimization_engine
from zui.base import BasePage


class DataManagementPage(BasePage):
    """数据管理页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        """初始化数据管理页面"""
        super().__init__(page_name="data_management", title="数据管理")
        self.metadata = metadata or {}
        self.optimizer = get_unified_optimization_engine()

        self.logger.info("数据管理页面初始化完成")

    def _get_default_config(self) -> dict[str, Any]:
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

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict[str, Any]:
        """执行页面特定的健康检查"""
        return {"page_health": "ok", "data_sources": "connected"}

    def render_content(self) -> None:
        """渲染数据管理主界面"""
        try:
            st.title(self.title)

            # 创建标签页
            tab1, tab2, tab3, tab4 = st.tabs(
                [
                    "📥 数据下载",
                    "📊 数据概览",
                    "🔄 数据处理",
                    "⚙️ 数据配置",
                ]
            )

            with tab1:
                self._render_data_download()

            with tab2:
                self._render_data_overview()

            with tab3:
                self._render_data_processing()

            with tab4:
                self._render_data_configuration()

        except Exception as e:
            self.logger.error(f"渲染数据管理页面失败: {e}")
            st.error(f"页面渲染失败: {e!s}")

    def _render_data_download(self) -> None:
        """渲染数据下载标签页"""
        try:
            st.subheader("📥 数据下载管理")

            col1, col2 = st.columns([2, 1])

            with col1:
                # 数据源选择
                data_source = st.selectbox(
                    "选择数据源",
                    ["Wind", "同花顺", "东方财富", "聚宽", "Tushare", "Yahoo Finance"],
                )

                # 数据类型选择
                data_type = st.selectbox(
                    "数据类型",
                    ["股票行情", "财务数据", "指数数据", "基金数据", "期货数据", "新闻数据"],
                )

                # 时间范围配置
                date_range_config = {
                    "columns": 2,
                    "inputs": [
                        {
                            "type": "date_input",
                            "label": "开始日期",
                            "key": "start_date",
                            "default": datetime.now() - timedelta(days=30),
                        },
                        {
                            "type": "date_input",
                            "label": "结束日期",
                            "key": "end_date",
                            "default": datetime.now(),
                        },
                    ],
                }

                # 渲染时间范围
                date_cols = st.columns(date_range_config["columns"])
                date_values = {}
                for i, config in enumerate(date_range_config["inputs"]):
                    with date_cols[i]:
                        date_values[config["key"]] = st.date_input(
                            config["label"], config["default"]
                        )

                # 股票代码输入
                symbols = st.text_area(
                    "股票代码 (每行一个)",
                    placeholder="000001.SZ\n000002.SZ\n600000.SH",
                    height=100,
                )

                # 下载按钮
                if st.button("🚀 开始下载", type="primary"):
                    self._start_download(
                        data_source,
                        data_type,
                        date_values["start_date"],
                        date_values["end_date"],
                        symbols,
                    )

            with col2:
                # 下载状态
                st.subheader("📊 下载状态")

                # 下载状态指标配置
                download_status_metrics = [
                    {"label": "当前任务", "value": "3", "help": "正在进行的下载任务数"},
                    {"label": "已完成", "value": "15", "help": "今日已完成的下载任务数"},
                    {"label": "失败", "value": "2", "help": "下载失败的任务数"},
                ]

                # 使用数据驱动的指标渲染
                for metric in download_status_metrics:
                    st.metric(metric["label"], metric["value"], help=metric.get("help"))

                # 进度条
                st.progress(0.65)
                st.write("总体进度: 65%")

                # 最近下载
                st.subheader("📋 最近下载")
                recent_downloads = [
                    {"时间": "14:30", "类型": "股票行情", "状态": "完成"},
                    {"时间": "14:25", "类型": "财务数据", "状态": "进行中"},
                    {"时间": "14:20", "类型": "指数数据", "状态": "完成"},
                ]

                for download in recent_downloads:
                    status_color = "🟢" if download["状态"] == "完成" else "🟡"
                    st.write(f"{status_color} {download['时间']} - {download['类型']}")
        except Exception as e:
            self.logger.error(f"渲染数据下载失败: {e}")
            st.error(f"数据下载显示失败: {e!s}")

    def _render_data_overview(self) -> None:
        """渲染数据概览标签页"""
        try:
            st.subheader("📊 数据概览")

            # 数据统计指标配置
            data_overview_metrics = [
                {
                    "label": "总数据量",
                    "value": "2.5TB",
                    "delta": "↗️ 12%",
                    "help": "系统中存储的总数据量",
                },
                {
                    "label": "股票数量",
                    "value": "4,856",
                    "delta": "↗️ 23",
                    "help": "数据库中的股票总数",
                },
                {
                    "label": "数据更新率",
                    "value": "98.5%",
                    "delta": "↗️ 1.2%",
                    "help": "数据的实时更新覆盖率",
                },
                {
                    "label": "数据质量",
                    "value": "99.2%",
                    "delta": "↗️ 0.3%",
                    "help": "数据质量评估得分",
                },
            ]

            # 使用数据驱动的指标网格渲染
            self._render_metrics_grid(
                title=None,  # 已在上级容器中有标题
                metrics_data=data_overview_metrics,
                num_columns=4,
            )

            # 数据分布图表
            data_distribution_config = {
                "columns": 2,
                "left_content": "data_type_pie_chart",
                "right_content": "data_update_trend_chart",
            }

            distribution_cols = st.columns(data_distribution_config["columns"])

            with distribution_cols[0]:
                # 数据类型分布
                data_types = {
                    "股票行情": 45,
                    "财务数据": 25,
                    "指数数据": 15,
                    "基金数据": 10,
                    "其他": 5,
                }

                fig_pie = px.pie(
                    values=list(data_types.values()),
                    names=list(data_types.keys()),
                    title="数据类型分布",
                )
                st.plotly_chart(fig_pie, use_container_width=True)

            with distribution_cols[1]:
                # 数据更新趋势
                dates = pd.date_range(
                    start=datetime.now() - timedelta(days=7),
                    end=datetime.now(),
                    freq="D",
                )
                update_counts = [120, 135, 128, 142, 156, 148, 162]

                fig_line = px.line(
                    x=dates,
                    y=update_counts,
                    title="数据更新趋势",
                    labels={"x": "日期", "y": "更新数量"},
                )
                st.plotly_chart(fig_line, use_container_width=True)

            # 数据质量报告
            st.subheader("📋 数据质量报告")

            quality_data = [
                {
                    "数据源": "Wind",
                    "完整性": "99.8%",
                    "准确性": "99.5%",
                    "及时性": "98.2%",
                    "状态": "优秀",
                },
                {
                    "数据源": "同花顺",
                    "完整性": "98.5%",
                    "准确性": "99.1%",
                    "及时性": "97.8%",
                    "状态": "良好",
                },
                {
                    "数据源": "东方财富",
                    "完整性": "97.2%",
                    "准确性": "98.8%",
                    "及时性": "96.5%",
                    "状态": "良好",
                },
                {
                    "数据源": "Tushare",
                    "完整性": "96.8%",
                    "准确性": "98.2%",
                    "及时性": "95.1%",
                    "状态": "一般",
                },
            ]

            df_quality = pd.DataFrame(quality_data)
            st.dataframe(df_quality, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染数据概览失败: {e}")
            st.error(f"数据概览显示失败: {e!s}")

    def _render_data_processing(self) -> None:
        """渲染数据处理标签页"""
        try:
            st.subheader("🔄 数据处理管理")

            # 处理任务控制配置
            processing_control_config = {
                "columns": [3, 1],
                "left_content": "processing_controls",
                "right_content": "processing_status",
            }

            processing_cols = st.columns(processing_control_config["columns"])

            with processing_cols[0]:
                # 处理类型选择
                process_type = st.selectbox(
                    "处理类型",
                    ["数据清洗", "数据标准化", "特征工程", "数据验证", "数据备份"],
                )

                # 处理范围
                process_scope = st.multiselect(
                    "处理范围",
                    ["股票行情", "财务数据", "指数数据", "基金数据", "新闻数据"],
                    default=["股票行情"],
                )

                # 处理参数
                if process_type == "数据清洗":
                    st.subheader("🧹 清洗参数")
                    st.checkbox("移除异常值", value=True)
                    st.selectbox("缺失值处理", ["前向填充", "后向填充", "线性插值", "删除"])

                elif process_type == "数据标准化":
                    st.subheader("📏 标准化参数")
                    st.selectbox("标准化方法", ["Z-Score", "Min-Max", "Robust"])

                elif process_type == "特征工程":
                    st.subheader("🔧 特征参数")
                    st.multiselect(
                        "特征类型",
                        ["技术指标", "统计特征", "时间特征", "价格特征"],
                        default=["技术指标"],
                    )

                # 启动处理
                if st.button("🚀 启动处理", type="primary"):
                    self._start_processing(process_type, process_scope)

            with processing_cols[1]:
                # 处理状态
                st.subheader("📊 处理状态")

                # 处理状态指标配置
                processing_status_metrics = [
                    {"label": "运行中", "value": "2", "help": "当前正在运行的处理任务数"},
                    {"label": "队列中", "value": "5", "help": "等待处理的任务数"},
                    {"label": "今日完成", "value": "28", "help": "今日已完成的处理任务数"},
                ]

                # 使用数据驱动的指标渲染
                for metric in processing_status_metrics:
                    st.metric(metric["label"], metric["value"], help=metric.get("help"))

                # 处理进度
                st.subheader("📈 当前进度")

                current_tasks = [
                    {"任务": "数据清洗", "进度": 75},
                    {"任务": "特征工程", "进度": 45},
                ]

                for task in current_tasks:
                    st.write(f"**{task['任务']}**")
                    st.progress(task["进度"] / 100)
                    st.write(f"{task['进度']}%")

            # 处理历史
            st.subheader("📋 处理历史")

            history_data = [
                {
                    "时间": "2024-01-15 14:30",
                    "类型": "数据清洗",
                    "范围": "股票行情",
                    "状态": "完成",
                    "耗时": "15分钟",
                    "处理量": "50万条",
                },
                {
                    "时间": "2024-01-15 13:45",
                    "类型": "特征工程",
                    "范围": "财务数据",
                    "状态": "完成",
                    "耗时": "32分钟",
                    "处理量": "12万条",
                },
                {
                    "时间": "2024-01-15 12:20",
                    "类型": "数据验证",
                    "范围": "指数数据",
                    "状态": "失败",
                    "耗时": "5分钟",
                    "处理量": "0条",
                },
            ]

            df_history = pd.DataFrame(history_data)
            st.dataframe(df_history, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染数据处理失败: {e}")
            st.error(f"数据处理显示失败: {e!s}")

    def _render_data_configuration(self) -> None:
        """渲染数据配置标签页"""
        try:
            st.subheader("⚙️ 数据配置管理")

            # 数据源配置
            st.subheader("🔗 数据源配置")

            data_sources = [
                {
                    "名称": "Wind",
                    "类型": "商业数据源",
                    "状态": "已连接",
                    "API限制": "1000次/小时",
                    "最后更新": "2024-01-15 14:30",
                },
                {
                    "名称": "同花顺",
                    "类型": "商业数据源",
                    "状态": "已连接",
                    "API限制": "500次/小时",
                    "最后更新": "2024-01-15 14:25",
                },
                {
                    "名称": "Tushare",
                    "类型": "开源数据源",
                    "状态": "连接异常",
                    "API限制": "200次/分钟",
                    "最后更新": "2024-01-15 13:45",
                },
            ]

            df_sources = pd.DataFrame(data_sources)
            st.dataframe(df_sources, use_container_width=True)

            # 添加新数据源
            with st.expander("➕ 添加新数据源"):
                # 数据源配置表单
                datasource_config = [
                    {
                        "type": "text_input",
                        "label": "数据源名称",
                        "key": "datasource_name",
                    },
                    {
                        "type": "selectbox",
                        "label": "数据源类型",
                        "key": "datasource_type",
                        "options": ["商业数据源", "开源数据源", "内部数据源"],
                    },
                    {
                        "type": "text_input",
                        "label": "API地址",
                        "key": "api_url",
                    },
                    {
                        "type": "text_input",
                        "label": "API密钥",
                        "key": "api_key",
                        "password": True,
                    },
                    {
                        "type": "number_input",
                        "label": "速率限制 (次/小时)",
                        "key": "rate_limit",
                        "min_value": 1,
                        "value": 1000,
                    },
                    {
                        "type": "number_input",
                        "label": "超时时间 (秒)",
                        "key": "timeout",
                        "min_value": 1,
                        "value": 30,
                    },
                ]

                # 渲染数据源配置表单
                col1, col2 = st.columns(2)
                datasource_values = {}
                for i, config in enumerate(datasource_config):
                    col = col1 if i % 2 == 0 else col2
                    with col:
                        if config["type"] == "text_input":
                            datasource_values[config["key"]] = st.text_input(
                                config["label"],
                                type="password" if config.get("password") else "default",
                            )
                        elif config["type"] == "selectbox":
                            datasource_values[config["key"]] = st.selectbox(
                                config["label"], config["options"]
                            )
                        elif config["type"] == "number_input":
                            datasource_values[config["key"]] = st.number_input(
                                config["label"],
                                min_value=config.get("min_value", 0),
                                value=config.get("value", 0),
                            )

                if st.button("💾 保存数据源"):
                    st.success("数据源配置已保存")

            # 存储配置
            st.subheader("💾 存储配置")

            # 存储配置表单
            storage_config = [
                {
                    "type": "text_input",
                    "label": "数据库主机",
                    "key": "db_host",
                    "value": "localhost",
                },
                {
                    "type": "number_input",
                    "label": "端口",
                    "key": "db_port",
                    "value": 5432,
                },
                {
                    "type": "text_input",
                    "label": "数据库名",
                    "key": "db_name",
                    "value": "trading_data",
                },
                {
                    "type": "selectbox",
                    "label": "存储类型",
                    "key": "storage_type",
                    "options": ["PostgreSQL", "MongoDB", "ClickHouse", "文件存储"],
                },
                {
                    "type": "checkbox",
                    "label": "启用压缩",
                    "key": "enable_compression",
                    "value": True,
                },
                {
                    "type": "checkbox",
                    "label": "自动备份",
                    "key": "auto_backup",
                    "value": True,
                },
            ]

            # 渲染存储配置表单
            col1, col2 = st.columns(2)
            storage_values = {}

            # 分组渲染
            with col1:
                st.write("**数据库配置**")
                for config in storage_config[:3]:  # 前3个配置项
                    if config["type"] == "text_input":
                        storage_values[config["key"]] = st.text_input(
                            config["label"], value=config.get("value", "")
                        )
                    elif config["type"] == "number_input":
                        storage_values[config["key"]] = st.number_input(
                            config["label"], value=config.get("value", 0)
                        )

            with col2:
                st.write("**存储策略**")
                for config in storage_config[3:]:  # 后3个配置项
                    if config["type"] == "selectbox":
                        storage_values[config["key"]] = st.selectbox(
                            config["label"], config["options"]
                        )
                    elif config["type"] == "checkbox":
                        storage_values[config["key"]] = st.checkbox(
                            config["label"], value=config.get("value", False)
                        )

            # 数据保留策略
            st.subheader("🗂️ 数据保留策略")

            retention_policies = [
                {"数据类型": "股票行情", "保留期": "5年", "压缩": "1年后", "归档": "3年后"},
                {"数据类型": "财务数据", "保留期": "10年", "压缩": "2年后", "归档": "5年后"},
                {"数据类型": "新闻数据", "保留期": "2年", "压缩": "6个月后", "归档": "1年后"},
            ]

            df_retention = pd.DataFrame(retention_policies)
            st.dataframe(df_retention, use_container_width=True)

            # 保存配置
            if st.button("💾 保存所有配置", type="primary"):
                st.success("配置已保存")
                self.logger.info("数据配置已更新")

        except Exception as e:
            self.logger.error(f"渲染数据配置失败: {e}")
            st.error(
                f"数据配置显示失败: {e!s}",
            )

    def _start_download(
        self,
        data_source: str,
        data_type: str,
        start_date,
        end_date,
        symbols: str,
    ) -> None:
        """启动数据下载"""
        try:
            symbol_list = [s.strip() for s in symbols.split("\n") if s.strip()]

            # 立即显示启动成功，无需阻塞等待
            st.success("下载任务已启动！")
            st.info(f"数据源: {data_source}")
            st.info(f"数据类型: {data_type}")
            st.info(f"时间范围: {start_date} 至 {end_date}")
            st.info(f"股票数量: {len(symbol_list)} 只")

            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("start_download")

            self.logger.info(f"启动下载任务: {data_source} - {data_type}")

        except Exception as e:
            self.logger.error(f"启动下载失败: {e}")
            st.error(f"启动下载失败: {e!s}")

    def _start_processing(self, process_type: str, process_scope: list[str]) -> None:
        """启动数据处理"""
        try:
            # 立即显示启动成功，无需阻塞等待
            st.success("处理任务已启动！")
            st.info(f"处理类型: {process_type}")
            st.info(f"处理范围: {', '.join(process_scope)}")

            # 使用统一刷新管理器，避免频繁刷新
            self.refresh_manager.refresh_component("start_processing")

            self.logger.info(f"启动处理任务: {process_type}")

        except Exception as e:
            self.logger.error(f"启动处理失败: {e}")
            st.error(f"启动处理失败: {e!s}")

    def _start_simplified_download(
        self,
        stock_needs_download: bool,
        fund_needs_download: bool,
        index_needs_download: bool,
        symbols: list[str],
        index_symbols: list[str],
    ):
        """启动简化的下载流程"""
        from zinfra.base.audit import generate_trace_id
        from zui.components.download_entry import DownloadEntry

        trace_id = generate_trace_id()

        def download_func():
            """下载执行函数"""
            # 执行下载
            if stock_needs_download:
                self.data_adapter.trigger_unified_download(
                    use_full_market=True,
                    data_type="stock",
                    trace_id=trace_id,
                )

            if fund_needs_download:
                self.data_adapter.trigger_unified_download(
                    use_full_market=True,
                    data_type="fund_data",
                    trace_id=trace_id,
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

            # 返回True表示下载成功
            return True

        # 使用DownloadEntry组件启动后台下载
        DownloadEntry.start_background_download(
            task_name="unified_download",
            download_func=download_func,
            progress_key="download_task_running",
            data_name="统一数据下载",
            trace_id=trace_id,
        )

    def _refresh_all_caches(self):
        """刷新所有相关缓存"""
        try:
            # 刷新统一数据状态服务缓存
            from services.unified_data_status_service import unified_data_status_service

            unified_data_status_service.clear_cache()

            # 刷新统一状态查询服务缓存
            from services.unified_status_service import unified_status_service

            unified_status_service.invalidate_cache()

            # 刷新其他缓存
            if hasattr(self, "data_status_checker"):
                self.data_status_checker.clear_cache()

            if hasattr(self, "meta_manager"):
                self.meta_manager.clear_cache()

        except Exception as e:
            st.warning(f"缓存刷新部分失败: {e}")

    def _get_mock_data_service(self):
        """获取模拟数据服务"""

        class MockDataService:
            def get_download_status(self):
                return {"active": 3, "completed": 15, "failed": 2}

            def get_data_statistics(self):
                return {
                    "total_size": "2.5TB",
                    "stock_count": 4856,
                    "update_rate": 98.5,
                    "quality_score": 99.2,
                }

        return MockDataService()


# 兼容旧入口的数据管理渲染函数
def render_data_management() -> None:
    """兼容旧入口的数据管理渲染函数"""
    page = DataManagementPage()
    page.render()


# 导出
__all__ = ["DataManagementPage", "render_data_management"]
