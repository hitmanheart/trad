#!/usr/bin/env python3
"""
数据状态显示组件

专门负责UI中的数据状态展示，与统一数据状态服务配合使用。
简化UI逻辑，提供清晰的状态展示界面。
"""

from collections.abc import Callable

import streamlit as st

from core.services.unified_data_status_service import (
    DataStatusInfo,
    DataStatusLevel,
    GapAnalysisResult,
    UnifiedDataStatusService,
)


class DataStatusDisplay:
    """数据状态显示组件

    提供统一的数据状态展示界面，包括状态指示器、详细信息和操作建议。
    """

    def __init__(self, status_service: UnifiedDataStatusService | None = None):
        if status_service is None:
            self.status_service = UnifiedDataStatusService()
        else:
            self.status_service = status_service

    def render_status_card(
        self, status_info: DataStatusInfo, title: str = "数据状态", show_details: bool = True
    ) -> None:
        """渲染状态卡片

        Args:
            status_info: 数据状态信息
            title: 卡片标题
            show_details: 是否显示详细信息
        """
        # 检查状态信息是否为空
        if status_info is None:
            st.warning("无可用的数据状态信息")
            return

        # 根据状态级别选择颜色和图标
        color, icon = self._get_status_style(status_info.status_level)

        with st.container():
            # 状态标题行
            col1, col2 = st.columns([3, 1])

            with col1:
                st.markdown(f"### {icon} {title}")

            with col2:
                # 状态标签
                st.markdown(
                    f'<span style="background-color: {color}; color: white; '
                    f'padding: 4px 8px; border-radius: 4px; font-size: 12px;">'
                    f"{status_info.status_level.value.upper()}</span>",
                    unsafe_allow_html=True,
                )

            # 主要消息
            st.info(status_info.message)

            # 详细信息
            if show_details:
                self._render_status_details(status_info)

            # 操作建议
            if status_info.recommended_action:
                st.warning(f"💡 建议操作: {status_info.recommended_action}")

    def render_gap_analysis_result(
        self,
        analysis_result: GapAnalysisResult,
        show_gap_details: bool = False,
        sample_size: int = 20,
    ) -> None:
        """渲染缺口分析结果

        Args:
            analysis_result: 缺口分析结果
            show_gap_details: 是否显示缺口详情
            sample_size: 详情展示的样例数量，默认20条
        """
        # 检查分析结果是否为空
        if analysis_result is None:
            st.warning("无可用的缺口分析数据")
            return

        # 渲染状态信息
        self.render_status_card(analysis_result.status_info, "数据缺口分析")

        # 添加缺口分析详情标题
        st.subheader("📊 缺口分析详情")

        # 渲染缺口统计 - 优先使用分桶统计
        if (
            hasattr(analysis_result, "bucket_stats")
            and analysis_result.bucket_stats
            and analysis_result.bucket_stats.total_gaps > 0
        ):
            st.markdown("#### 📊 缺口统计")

            # 显示总体统计
            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric("总缺口数", analysis_result.bucket_stats.total_gaps)

            with col2:
                # 计算涉及的股票数（基于实际gaps列表）
                if hasattr(analysis_result, "gaps") and analysis_result.gaps:
                    symbols_with_gaps = len(set(gap["symbol"] for gap in analysis_result.gaps))
                else:
                    symbols_with_gaps = 0
                st.metric("涉及股票", symbols_with_gaps)

            with col3:
                st.metric("分析时间", analysis_result.analysis_time.strftime("%H:%M:%S"))

            # 显示分桶统计
            st.markdown("#### 📈 缺口分布")
            bucket_data = analysis_result.bucket_stats.to_dict()

            # 创建分桶展示的列
            bucket_cols = st.columns(4)
            bucket_labels = ["1天", "2-5天", "6-20天", ">20天"]
            bucket_values = [
                bucket_data["1天"],
                bucket_data["2-5天"],
                bucket_data["6-20天"],
                bucket_data[">20天"],
            ]

            for i, (label, value) in enumerate(zip(bucket_labels, bucket_values, strict=False)):
                with bucket_cols[i]:
                    # 根据缺口天数设置不同的颜色提示
                    if label == "1天":
                        st.metric(f"🟢 {label}", value, help="轻微缺口，影响较小")
                    elif label == "2-5天":
                        st.metric(f"🟡 {label}", value, help="中等缺口，建议关注")
                    elif label == "6-20天":
                        st.metric(f"🟠 {label}", value, help="较大缺口，需要处理")
                    else:  # >20天
                        st.metric(f"🔴 {label}", value, help="严重缺口，优先处理")

            # 缺口详情（可选展开）
            if show_gap_details and hasattr(analysis_result, "gaps") and analysis_result.gaps:
                self._render_gap_details(
                    analysis_result.gaps, sample_size, analysis_result.bucket_stats.total_gaps
                )
        elif hasattr(analysis_result, "total_gaps") and analysis_result.total_gaps > 0:
            # 兼容旧版本：没有分桶统计时的显示方式
            st.markdown("#### 📊 缺口统计")

            col1, col2, col3 = st.columns(3)

            with col1:
                # 使用真实的total_gaps而不是len(gaps)
                st.metric("总缺口数", analysis_result.total_gaps)

            with col2:
                # 计算涉及的股票数（基于实际gaps列表）
                if hasattr(analysis_result, "gaps") and analysis_result.gaps:
                    symbols_with_gaps = len(set(gap["symbol"] for gap in analysis_result.gaps))
                else:
                    symbols_with_gaps = 0
                st.metric("涉及股票", symbols_with_gaps)

            with col3:
                st.metric("分析时间", analysis_result.analysis_time.strftime("%H:%M:%S"))

            # 缺口详情
            if show_gap_details and hasattr(analysis_result, "gaps") and analysis_result.gaps:
                self._render_gap_details(
                    analysis_result.gaps, sample_size, analysis_result.total_gaps
                )
        elif analysis_result.gaps:  # 兼容旧版本
            st.markdown("#### 📊 缺口统计")

            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric("总缺口数", len(analysis_result.gaps))

            with col2:
                symbols_with_gaps = len(set(gap["symbol"] for gap in analysis_result.gaps))
                st.metric("涉及股票", symbols_with_gaps)

            with col3:
                st.metric("分析时间", analysis_result.analysis_time.strftime("%H:%M:%S"))

            # 缺口详情
            if show_gap_details:
                self._render_gap_details(analysis_result.gaps, sample_size)
        else:
            # 无缺口情况
            st.info("✅ 未发现数据缺口，数据完整性良好")

    def render_quick_status_check(
        self, symbols: list[str], data_type: str = "stock_daily", container_key: str | None = None
    ) -> DataStatusInfo | None:
        """渲染快速状态检查

        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            container_key: 容器键（用于避免重复渲染）

        Returns:
            DataStatusInfo: 状态信息
        """
        # 检查股票代码列表是否为空
        if not symbols:
            st.error("股票代码列表不能为空")
            return None

        try:
            # 获取状态信息
            status_info = self.status_service.get_quick_status(symbols, data_type)
        except Exception as e:
            st.error(f"快速状态检查失败: {str(e)}")
            return None

        # 渲染状态卡片
        container_key = container_key or f"quick_status_{data_type}"

        with st.container():
            st.markdown(f"##### 📋 {data_type.replace('_', ' ').title()} 数据状态")

            # 简化的状态显示
            color, icon = self._get_status_style(status_info.status_level)

            col1, col2, col3 = st.columns([1, 2, 1])

            with col1:
                st.markdown(f"**{icon} 状态**")
                st.markdown(
                    f'<div style="background-color: {color}; color: white; '
                    f'padding: 8px; border-radius: 4px; text-align: center;">'
                    f"{status_info.status_level.value.upper()}</div>",
                    unsafe_allow_html=True,
                )

            with col2:
                st.markdown("**详情**")
                st.write(status_info.message)
                if status_info.last_check_time:
                    st.caption(f"检查时间: {status_info.last_check_time.strftime('%H:%M:%S')}")

            with col3:
                st.markdown("**统计**")
                st.write(f"总数: {status_info.total_symbols}")
                if status_info.symbols_with_gaps > 0:
                    st.write(f"缺失: {status_info.symbols_with_gaps}")

        return status_info

    def render_action_buttons(
        self,
        status_info: DataStatusInfo,
        on_download_click: Callable | None = None,
        on_refresh_click: Callable | None = None,
    ) -> dict[str, bool]:
        """渲染操作按钮

        Args:
            status_info: 状态信息
            on_download_click: 下载按钮点击回调
            on_refresh_click: 刷新按钮点击回调

        Returns:
            Dict[str, bool]: 按钮点击状态
        """
        button_states = {}

        col1, col2, col3 = st.columns([2, 2, 1])

        with col1:
            # 根据状态决定下载按钮的文本和样式
            if status_info.status_level == DataStatusLevel.ERROR:
                download_text = "🔄 重新下载数据"
                download_type = "primary"
            elif status_info.status_level == DataStatusLevel.WARNING:
                download_text = "📥 增量更新数据"
                download_type = "secondary"
            else:
                download_text = "✅ 数据已是最新"
                download_type = "secondary"

            download_clicked = st.button(
                download_text,
                type=download_type,
                disabled=(status_info.status_level == DataStatusLevel.GOOD),
                key=f"download_{id(status_info)}",
            )

            if download_clicked and on_download_click:
                on_download_click(status_info)

            button_states["download"] = download_clicked

        with col2:
            refresh_clicked = st.button("🔍 重新检查状态", key=f"refresh_{id(status_info)}")

            if refresh_clicked and on_refresh_click:
                on_refresh_click()

            button_states["refresh"] = refresh_clicked

        with col3:
            # 显示最后检查时间
            if status_info.last_check_time:
                st.caption(f"检查时间: {status_info.last_check_time.strftime('%H:%M:%S')}")

        return button_states

    def _get_status_style(self, level: DataStatusLevel) -> tuple:
        """获取状态对应的样式

        Returns:
            tuple: (颜色, 图标)
        """
        styles = {
            DataStatusLevel.GOOD: ("#28a745", "✅"),
            DataStatusLevel.WARNING: ("#ffc107", "⚠️"),
            DataStatusLevel.ERROR: ("#dc3545", "❌"),
            DataStatusLevel.UNKNOWN: ("#6c757d", "❓"),
        }
        return styles.get(level, ("#6c757d", "❓"))

    def _render_status_details(self, status_info: DataStatusInfo) -> None:
        """渲染状态详细信息"""
        with st.expander("📋 详细信息", expanded=False):
            col1, col2 = st.columns(2)

            with col1:
                st.write(f"**总股票数:** {status_info.total_symbols}")
                if status_info.symbols_with_gaps > 0:
                    st.write(f"**缺失股票数:** {status_info.symbols_with_gaps}")
                if len(status_info.gaps) > 0:
                    st.write(f"**数据缺口数:** {len(status_info.gaps)}")

            with col2:
                if status_info.last_check_time:
                    st.write(
                        f"**检查时间:** {status_info.last_check_time.strftime('%Y-%m-%d %H:%M:%S')}"
                    )
                if status_info.total_missing_days > 0:
                    st.write(f"**缺失天数:** {status_info.total_missing_days}")

    def _render_gap_details(
        self, gaps: list, sample_size: int = 20, total_gaps: int | None = None
    ) -> None:
        """渲染缺口详细信息

        Args:
            gaps: 缺口列表
            sample_size: 展示的样例数量
            total_gaps: 真实的总缺口数（可选，用于更准确的提示）
        """
        actual_total = total_gaps if total_gaps is not None else len(gaps)

        with st.expander(f"🔍 缺口详情（仅展示前{sample_size}条）", expanded=False):
            if actual_total > sample_size:
                st.info(f"💡 缺口数量较多，共 {actual_total} 个，仅显示前 {sample_size} 个作为示例")
                display_gaps = gaps[:sample_size]
            else:
                display_gaps = gaps

            # 创建数据框显示缺口信息
            import pandas as pd

            df_data = []
            for gap in display_gaps:
                df_data.append(
                    {
                        "股票代码": gap.get("symbol", "N/A"),
                        "缺口开始": gap.get("start_date", "N/A"),
                        "缺口结束": gap.get("end_date", "N/A"),
                        "缺失天数": gap.get("missing_days", 0),
                        "优先级": gap.get("priority", "N/A"),
                    }
                )

            if df_data:
                df = pd.DataFrame(df_data)
                st.dataframe(df, use_container_width=True)

            # 按股票分组显示（保留原有显示方式作为备选）
            # gaps_by_symbol = {}
            # for gap in display_gaps:
            #     symbol = gap['symbol']
            #     if symbol not in gaps_by_symbol:
            #         gaps_by_symbol[symbol] = []
            #     gaps_by_symbol[symbol].append(gap)
            #
            # for symbol, symbol_gaps in gaps_by_symbol.items():
            #     st.write(f"**{symbol}:**")
            #     for gap in symbol_gaps:
            #         date_range = gap.get('date_range', {})
            #         start_date = date_range.get('start', 'N/A')
            #         end_date = date_range.get('end', 'N/A')
            #         st.write(f"  - {start_date} 至 {end_date}")

            # 如果有更多缺口未显示，给出提示
            if actual_total > len(display_gaps):
                remaining = actual_total - len(display_gaps)
                st.caption(f"还有 {remaining} 个缺口未显示，共计 {actual_total} 个缺口")

    def render_comparison_view(
        self, stock_status: DataStatusInfo, fund_status: DataStatusInfo
    ) -> None:
        """渲染股票和资金数据状态对比视图"""
        st.markdown("#### 📊 数据状态对比")

        col1, col2 = st.columns(2)

        with col1:
            st.markdown("##### 📈 股票数据")
            self.render_status_card(stock_status, show_details=False)

        with col2:
            st.markdown("##### 💰 资金数据")
            self.render_status_card(fund_status, show_details=False)

        # 综合状态评估
        overall_level = self._get_overall_status_level(
            stock_status.status_level, fund_status.status_level
        )
        overall_color, overall_icon = self._get_status_style(overall_level)

        st.markdown("---")
        st.markdown(
            f"**{overall_icon} 综合状态:** "
            f'<span style="color: {overall_color}; font-weight: bold;">'
            f"{overall_level.value.upper()}</span>",
            unsafe_allow_html=True,
        )

    def _get_overall_status_level(
        self, stock_level: DataStatusLevel, fund_level: DataStatusLevel
    ) -> DataStatusLevel:
        """获取综合状态级别"""
        # 取两者中较严重的状态
        level_priority = {
            DataStatusLevel.GOOD: 0,
            DataStatusLevel.WARNING: 1,
            DataStatusLevel.ERROR: 2,
            DataStatusLevel.UNKNOWN: 3,
        }

        stock_priority = level_priority.get(stock_level, 3)
        fund_priority = level_priority.get(fund_level, 3)

        max_priority = max(stock_priority, fund_priority)

        for level, priority in level_priority.items():
            if priority == max_priority:
                return level

        return DataStatusLevel.UNKNOWN


# 便捷函数
def create_status_display(
    status_service: Optional[UnifiedDataStatusService] = None,
) -> DataStatusDisplay:
    """创建数据状态显示组件实例"""
    if status_service is None:
        from core.services.unified_data_status_service import unified_data_status_service

        status_service = unified_data_status_service

    return DataStatusDisplay(status_service)
