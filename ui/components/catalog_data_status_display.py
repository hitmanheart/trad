#!/usr/bin/env python3
"""
Catalog数据状态展示组件

基于CatalogUIDataModel的全新数据状态展示组件。
完全替代原有的数据状态展示逻辑，统一使用Catalog作为数据源。

设计特点：
1. 清晰的组件化设计
2. 统一的数据模型和展示逻辑
3. 高性能的渲染优化
4. 良好的用户体验
"""

import streamlit as st

from core.logging.log_config import get_logger
from trad_data.data_type_definitions import DataType
from ui.models.catalog_ui_data_model import (
    CatalogUIDataModel,
    DataCoverageInfo,
    DataTypeStatistics,
    FundDataStatistics,
    UIDisplayConfig,
    format_coverage_percentage,
    format_file_size,
)


class CatalogDataStatusDisplay:
    """Catalog数据状态展示组件"""

    def __init__(self, display_config: UIDisplayConfig | None = None):
        self.config = display_config or UIDisplayConfig()
        self.logger = get_logger(__name__)

    def render_complete_status_dashboard(self, ui_data: CatalogUIDataModel) -> None:
        """渲染完整的数据状态仪表板"""
        st.header("📊 数据状态总览")

        # 系统整体状态
        self._render_system_overview(ui_data)

        # 分隔线
        st.divider()

        # 三大数据类型详细状态
        col1, col2, col3 = st.columns(3)

        with col1:
            self._render_stock_status_card(ui_data.stock_statistics)

        with col2:
            self._render_fund_status_card(ui_data.fund_statistics)

        with col3:
            self._render_index_status_card(ui_data.index_statistics)

        # Gap分析结果
        if ui_data.gap_analysis_summary:
            st.divider()
            self._render_gap_analysis_section(ui_data.gap_analysis_summary)

        # 活跃下载任务
        if ui_data.active_download_tasks:
            st.divider()
            self._render_active_downloads(ui_data.active_download_tasks)

        # 详细覆盖信息（可展开）
        if ui_data.detailed_coverage:
            st.divider()
            self._render_detailed_coverage_section(ui_data.detailed_coverage)

    def _render_system_overview(self, ui_data: CatalogUIDataModel) -> None:
        """渲染系统整体概览"""
        # 整体状态指示器
        overall_status = ui_data.overall_system_status
        status_color = self.config.status_colors[overall_status]
        status_icon = self.config.status_icons[overall_status]

        col1, col2, col3, col4 = st.columns([1, 2, 2, 1])

        with col1:
            st.markdown(f"### {status_icon}")

        with col2:
            st.markdown(
                f"**系统状态**: <span style='color: {status_color}'>"
                f"{overall_status.value.upper()}</span>",
                unsafe_allow_html=True,
            )
            st.caption(f"更新时间: {ui_data.generated_at.strftime('%Y-%m-%d %H:%M:%S')}")

        with col3:
            coverage_summary = ui_data.system_coverage_summary
            st.metric(
                label="整体覆盖率",
                value=format_coverage_percentage(coverage_summary["overall_coverage"]),
                delta=None,
            )

        with col4:
            st.caption(f"Catalog版本: {ui_data.catalog_version[:8]}...")

        # 覆盖率详细指标
        st.subheader("📈 覆盖率指标")

        metric_cols = st.columns(3)
        coverage_summary = ui_data.system_coverage_summary

        with metric_cols[0]:
            st.metric(
                label="股票数据覆盖率",
                value=format_coverage_percentage(coverage_summary["stock_coverage"]),
                help="股票日线数据的记录覆盖率",
            )

        with metric_cols[1]:
            st.metric(
                label="基金数据覆盖率",
                value=format_coverage_percentage(coverage_summary["fund_coverage"]),
                help="基金四类数据的平均覆盖率",
            )

        with metric_cols[2]:
            st.metric(
                label="指数数据覆盖率",
                value=format_coverage_percentage(coverage_summary["index_coverage"]),
                help="指数日线数据的记录覆盖率",
            )

    def _render_stock_status_card(self, stock_stats: DataTypeStatistics) -> None:
        """渲染股票数据状态卡片"""
        st.subheader("🏢 股票数据")

        # 状态指示器
        status_icon = self.config.status_icons[stock_stats.overall_status]
        status_color = self.config.status_colors[stock_stats.overall_status]

        st.markdown(
            f"{status_icon} <span style='color: {status_color}'>"
            f"**{stock_stats.overall_status.value.upper()}**</span>",
            unsafe_allow_html=True,
        )

        # 关键指标
        st.metric(
            label="标的覆盖",
            value=f"{stock_stats.covered_symbols}/{stock_stats.total_symbols}",
            delta=format_coverage_percentage(stock_stats.symbol_coverage_rate),
        )

        st.metric(
            label="记录覆盖率", value=format_coverage_percentage(stock_stats.record_coverage_rate)
        )

        if self.config.show_file_sizes:
            st.caption(f"总文件大小: {format_file_size(stock_stats.total_file_size)}")

        if self.config.show_record_counts:
            st.caption(f"实际记录: {stock_stats.actual_records:,}")

        # 日期范围
        if stock_stats.date_range_start and stock_stats.date_range_end:
            st.caption(f"数据范围: {stock_stats.date_range_start} ~ {stock_stats.date_range_end}")

    def _render_fund_status_card(self, fund_stats: FundDataStatistics) -> None:
        """渲染基金数据状态卡片"""
        st.subheader("💰 基金数据")

        # 整体状态
        overall_status = fund_stats.overall_status
        status_icon = self.config.status_icons[overall_status]
        status_color = self.config.status_colors[overall_status]

        st.markdown(
            f"{status_icon} <span style='color: {status_color}'>"
            f"**{overall_status.value.upper()}**</span>",
            unsafe_allow_html=True,
        )

        # 总体覆盖率
        st.metric(
            label="总体覆盖率", value=format_coverage_percentage(fund_stats.total_coverage_rate)
        )

        # 四个子类型的简要状态
        st.caption("**子类型状态:**")

        # 使用统一的基金数据类型
        fund_data_stats = fund_stats.fund_data

        # 状态指示器
        status_icon = self.config.status_icons[fund_data_stats.overall_status]
        status_color = self.config.status_colors[fund_data_stats.overall_status]

        st.markdown(
            f"{status_icon} <span style='color: {status_color}'>"
            f"**{fund_data_stats.overall_status.value.upper()}**</span>",
            unsafe_allow_html=True,
        )

        # 关键指标
        st.metric(
            label="标的覆盖",
            value=f"{fund_data_stats.covered_symbols}/{fund_data_stats.total_symbols}",
            delta=format_coverage_percentage(fund_data_stats.symbol_coverage_rate),
        )

        st.metric(
            label="记录覆盖率",
            value=format_coverage_percentage(fund_data_stats.record_coverage_rate),
        )

        if self.config.show_file_sizes:
            st.caption(f"总文件大小: {format_file_size(fund_data_stats.total_file_size)}")

        if self.config.show_record_counts:
            st.caption(f"实际记录: {fund_data_stats.actual_records:,}")

        # 日期范围
        if fund_data_stats.date_range_start and fund_data_stats.date_range_end:
            st.caption(
                f"数据范围: {fund_data_stats.date_range_start} ~ {fund_data_stats.date_range_end}"
            )

        # 基金数据统一显示完成

    def _render_index_status_card(self, index_stats: DataTypeStatistics) -> None:
        """渲染指数数据状态卡片"""
        st.subheader("📈 指数数据")

        # 状态指示器
        status_icon = self.config.status_icons[index_stats.overall_status]
        status_color = self.config.status_colors[index_stats.overall_status]

        st.markdown(
            f"{status_icon} <span style='color: {status_color}'>"
            f"**{index_stats.overall_status.value.upper()}**</span>",
            unsafe_allow_html=True,
        )

        # 关键指标
        st.metric(
            label="标的覆盖",
            value=f"{index_stats.covered_symbols}/{index_stats.total_symbols}",
            delta=format_coverage_percentage(index_stats.symbol_coverage_rate),
        )

        st.metric(
            label="记录覆盖率", value=format_coverage_percentage(index_stats.record_coverage_rate)
        )

        if self.config.show_file_sizes:
            st.caption(f"总文件大小: {format_file_size(index_stats.total_file_size)}")

        if self.config.show_record_counts:
            st.caption(f"实际记录: {index_stats.actual_records:,}")

        # 日期范围
        if index_stats.date_range_start and index_stats.date_range_end:
            st.caption(f"数据范围: {index_stats.date_range_start} ~ {index_stats.date_range_end}")

    def _render_gap_analysis_section(self, gap_analysis) -> None:
        """渲染Gap分析结果区域"""
        st.subheader("🔍 数据缺口分析")

        # 这里需要根据UnifiedGapAnalysisResult的实际结构来实现
        # 暂时提供一个基本框架

        if hasattr(gap_analysis, "total_gaps") and gap_analysis.total_gaps > 0:
            st.warning(f"发现 {gap_analysis.total_gaps} 个数据缺口")

            # 展开显示详细缺口信息
            with st.expander("查看详细缺口信息", expanded=False):
                if hasattr(gap_analysis, "gap_details"):
                    for gap_detail in gap_analysis.gap_details[:10]:  # 限制显示数量
                        st.text(f"• {gap_detail}")

                    if len(gap_analysis.gap_details) > 10:
                        st.caption(f"... 还有 {len(gap_analysis.gap_details) - 10} 个缺口")
        else:
            st.success("✅ 未发现数据缺口")

    def _render_active_downloads(self, active_tasks: list[str]) -> None:
        """渲染活跃下载任务"""
        st.subheader("⬇️ 正在进行的下载")

        if active_tasks:
            for task in active_tasks:
                st.info(f"🔄 {task}")
        else:
            st.caption("当前没有正在进行的下载任务")

    def _render_detailed_coverage_section(
        self, detailed_coverage: dict[DataType, list[DataCoverageInfo]]
    ) -> None:
        """渲染详细覆盖信息区域"""
        st.subheader("📋 详细覆盖信息")

        # 数据类型选择器 - 使用统一数据类型管理器
        from core.config.unified_data_type_manager import unified_data_type_manager

        # 获取主要数据类型及其显示名称
        primary_types = unified_data_type_manager.get_primary_types()
        data_type_options = {
            dt: unified_data_type_manager.get_display_name(dt)
            for dt in primary_types
            if dt in [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]  # 仅显示这些类型
        }

        available_types = [dt for dt in data_type_options.keys() if dt in detailed_coverage]

        if not available_types:
            st.info("暂无详细覆盖信息")
            return

        selected_type = st.selectbox(
            "选择数据类型",
            options=available_types,
            format_func=lambda x: data_type_options[x],
            key="detailed_coverage_selector",
        )

        if selected_type:
            coverage_list = detailed_coverage[selected_type]
            self._render_coverage_table(coverage_list, selected_type)

    def _render_coverage_table(
        self, coverage_list: list[DataCoverageInfo], data_type: DataType
    ) -> None:
        """渲染覆盖信息表格"""
        if not coverage_list:
            st.info(f"暂无{data_type.value}的覆盖信息")
            return

        # 分页处理
        total_items = len(coverage_list)
        items_per_page = self.config.max_symbols_per_page

        if total_items > items_per_page:
            page_count = (total_items + items_per_page - 1) // items_per_page
            current_page = st.number_input(
                f"页码 (共{page_count}页)",
                min_value=1,
                max_value=page_count,
                value=1,
                key=f"coverage_page_{data_type.value}",
            )

            start_idx = (current_page - 1) * items_per_page
            end_idx = min(start_idx + items_per_page, total_items)
            page_items = coverage_list[start_idx:end_idx]
        else:
            page_items = coverage_list

        # 构建表格数据
        table_data = []
        for coverage in page_items:
            status_icon = self.config.status_icons[coverage.status]

            row = {
                "状态": status_icon,
                "标的代码": coverage.symbol,
                "记录数": f"{coverage.record_count:,}" if coverage.record_count else "-",
                "文件大小": format_file_size(coverage.file_size) if coverage.file_size else "-",
                "日期范围": f"{coverage.date_start} ~ {coverage.date_end}"
                if coverage.date_start and coverage.date_end
                else "-",
            }

            if self.config.show_last_updated and coverage.last_updated:
                row["最后更新"] = coverage.last_updated.strftime("%Y-%m-%d %H:%M")

            table_data.append(row)

        # 显示表格
        if table_data:
            st.dataframe(table_data, use_container_width=True, hide_index=True)

            # 显示统计信息
            st.caption(f"显示 {len(page_items)} / {total_items} 项")

    def render_dashboard(self, ui_data: CatalogUIDataModel) -> None:
        """渲染数据状态仪表板（主要入口方法）"""
        self.render_complete_status_dashboard(ui_data)

    def render_quick_status_summary(self, ui_data: CatalogUIDataModel) -> None:
        """渲染快速状态摘要（用于侧边栏或紧凑显示）"""
        overall_status = ui_data.overall_system_status
        status_icon = self.config.status_icons[overall_status]

        st.markdown(f"### {status_icon} 数据状态")

        coverage_summary = ui_data.system_coverage_summary

        # 紧凑的指标显示
        st.metric("整体覆盖率", format_coverage_percentage(coverage_summary["overall_coverage"]))

        # 简化的状态列表
        st.caption("**各类型状态:**")
        st.caption(f"📈 股票: {format_coverage_percentage(coverage_summary['stock_coverage'])}")
        st.caption(f"💰 基金: {format_coverage_percentage(coverage_summary['fund_coverage'])}")
        st.caption(f"📊 指数: {format_coverage_percentage(coverage_summary['index_coverage'])}")

        st.caption(f"更新: {ui_data.generated_at.strftime('%H:%M:%S')}")
