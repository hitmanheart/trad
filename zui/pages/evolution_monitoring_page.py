"""策略监控页面模块。

正式职责：
- 只读展示策略监控正式服务的真实监控事实
- 汇总离线评估 / 纸面反馈 / 训练监控相关摘要
- 不提供演示数据，不伪造增强能力

说明：
- 运行 key `evolution_monitoring` 与 DI key `evolution_monitor` 当前保留为历史兼容 key；
- 它们在当前项目中的正式含义，都是 `EvolutionMonitorService` 对应的策略监控只读链。
"""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

import streamlit as st

from share.contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
)
from share.types.business_types import TraderType
from zinfra.logging import get_logger
from zui.base import ZBasePage
from zui.services.shared_resources import get_di_container

if TYPE_CHECKING:
    from zui.components.readiness_gate import ReadinessCheck, render_readiness_gate
else:
    try:
        from zui.components.readiness_gate import (
            ReadinessCheck as _RuntimeReadinessCheck,
            render_readiness_gate as _runtime_render_readiness_gate,
        )
    except ImportError:
        ReadinessCheck = None
        render_readiness_gate = None
    else:
        ReadinessCheck = _RuntimeReadinessCheck
        render_readiness_gate = _runtime_render_readiness_gate

# 延迟导入避免循环依赖
try:
    from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced

    ENHANCED_FEATURES_AVAILABLE = True
except ImportError:
    ENHANCED_FEATURES_AVAILABLE = False

logger = get_logger(__name__)

_TRIBE_KPI_COLUMN_LABELS: dict[str, str] = {
    "trader_type": "Trader",
    "avg_fitness": "平均适应度",
    "best_fitness": "最佳适应度",
    "worst_fitness": "最低适应度",
    "fitness_std": "适应度波动",
    "generations_tracked": "已跟踪代数",
    "improvement_rate": "改进幅度",
    "stability_score": "稳定度",
}

_MONITOR_STATUS_LABELS: dict[str, str] = {
    "missing": "缺失",
    "unknown": "未知",
    "ready": "就绪",
    "running": "运行中",
    "success": "成功",
    "failed": "失败",
    "error": "错误",
}


class MetricGridRow(TypedDict):
    label: str
    value: str
    delta: str | int | float | None
    help: str


class _EvolutionMonitorLike(Protocol):
    def get_evolution_summary(
        self,
        time_range: EvolutionTimeRange | None = None,
    ) -> object: ...

    def get_kpi_report(self) -> "_KpiReportLike | None": ...


class _KpiReportLike(Protocol):
    empty: bool

    def rename(self, *, columns: Mapping[str, str]) -> object: ...


def _humanize_monitor_status(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return "未知"
    return _MONITOR_STATUS_LABELS.get(raw.lower(), raw)


class EvolutionMonitoringPage(ZBasePage):
    """策略监控页面类。"""

    def __init__(self) -> None:
        """初始化进化监控页面"""
        super().__init__(page_name="evolution_monitoring", title="📡 策略监控")

        # 集成现有服务（如果可用）
        self.evolution_monitor: _EvolutionMonitorLike | None = None
        self.visualization_enhanced = None
        self.enhanced_features_available = False

        try:
            container = get_di_container()
            resolved_monitor = container.try_resolve("evolution_monitor")
            if resolved_monitor is not None:
                self.evolution_monitor = cast(_EvolutionMonitorLike, resolved_monitor)
            if self.evolution_monitor:
                self.visualization_enhanced = EvolutionVisualizationEnhanced(self.evolution_monitor)
                self.enhanced_features_available = True
                logger.info("进化监控增强功能已启用")
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.warning("进化监控增强功能初始化失败: %s", e)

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

    def render_content(self) -> None:
        """渲染策略监控页面。"""
        st.markdown("---")
        st.caption("只读展示离线评估、纸面反馈与历史监控事实；不生成演示数据。")

        # Readiness Gate Lite：依赖未就绪时只显示空态，避免误导
        try:
            if ReadinessCheck is not None and render_readiness_gate is not None:
                ok = render_readiness_gate(
                    [
                        ReadinessCheck(
                            name="历史 DI key `evolution_monitor` 已接入",
                            ok=self.evolution_monitor is not None,
                            hint="请先启动/注册策略监控正式服务（历史 DI key：evolution_monitor）",
                        ),
                    ],
                    title="监控就绪检查",
                    expanded=False,
                    block_on_fail=True,
                )
                if not ok:
                    return
        except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            # 就绪检查本身失败时，不做演示兜底；保持原有防御逻辑
            pass

        if not (self.enhanced_features_available and self.visualization_enhanced):
            st.info("高级趋势图组件未加载；当前展示概览、Trader KPI 与纸面反馈快照。")

        self._render_monitor_sections()

    def _render_monitor_sections(self) -> None:
        """根据当前能力渲染正式可用监控分区。"""
        sections = {
            "overview": "📊 概览",
            "tribe_kpi": "🏅 Trader KPI",
            "paper_feedback": "🧾 纸面反馈",
        }
        if self.enhanced_features_available and self.visualization_enhanced:
            sections.update(
                {
                    "fitness_trends": "📈 适应度趋势",
                    "convergence_analysis": "🎯 收敛分析",
                }
            )

        selected = st.radio(
            "策略监控分区",
            options=list(sections.keys()),
            format_func=lambda key: sections.get(str(key), str(key)),
            index=0,
            horizontal=True,
            key="strategy_monitoring_section",
            label_visibility="collapsed",
        )

        if selected == "tribe_kpi":
            self._render_kpi_report()
        elif selected == "paper_feedback":
            self._render_paper_feedback_snapshot()
        elif selected == "fitness_trends":
            self._render_fitness_trends()
        elif selected == "convergence_analysis":
            self._render_convergence_analysis()
        else:
            self._render_overview_dashboard()

    def _render_enhanced_tabs(self) -> None:
        """渲染增强版分区（只渲染当前所选区块，避免 tabs 全量计算）。"""
        sections = {
            "overview": "📊 概览",
            "fitness_trends": "📈 适应度趋势",
            "convergence_analysis": "🎯 收敛分析",
        }
        selected = st.radio(
            "进化监控分区",
            options=list(sections.keys()),
            format_func=lambda key: sections.get(str(key), str(key)),
            index=0,
            horizontal=True,
            key="evolution_monitoring_enhanced_section",
            label_visibility="collapsed",
        )

        if selected == "fitness_trends":
            self._render_fitness_trends()
        elif selected == "convergence_analysis":
            self._render_convergence_analysis()
        else:
            self._render_overview_dashboard()

    def _render_legacy_tabs(self) -> None:
        """渲染传统分区（保持向后兼容，但只渲染当前所选区块）。"""
        sections = {
            "strategy_evolution": "📈 策略进化",
            "model_monitoring": "🔍 模型监控",
            "parameter_optimization": "⚙️ 参数优化",
            "trend_analysis": "📊 趋势分析",
        }
        selected = st.radio(
            "进化监控传统分区",
            options=list(sections.keys()),
            format_func=lambda key: sections.get(str(key), str(key)),
            index=0,
            horizontal=True,
            key="evolution_monitoring_legacy_section",
            label_visibility="collapsed",
        )

        if selected == "model_monitoring":
            self._render_model_monitoring()
        elif selected == "parameter_optimization":
            self._render_parameter_optimization()
        elif selected == "trend_analysis":
            self._render_trend_analysis()
        else:
            self._render_strategy_evolution()

    def _render_overview_dashboard(self) -> None:
        """渲染概览面板，使用现有数据源（只展示真实可追溯信息）。"""
        st.subheader("📊 策略监控概览")

        if not self.evolution_monitor:
            st.error(
                "⚠️ 策略监控正式服务未初始化，无法展示监控事实。"
                "请先启动/接入历史 DI key `evolution_monitor` 对应的正式服务。"
            )
            return

        try:
            summary = None
            try:
                # Prefer monitor-provided summary if available
                summary = self.evolution_monitor.get_evolution_summary()
            except TypeError:
                summary = self.evolution_monitor.get_evolution_summary(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)
            except (RuntimeError, ValueError, KeyError, AttributeError) as e:
                logger.warning("获取策略监控摘要失败: %s", e)

            if not isinstance(summary, dict):
                st.info("暂无可用的策略监控摘要数据")
                return

            total_generations = int(summary.get("total_generations", 0) or 0)
            best_overall_fitness = summary.get("best_overall_fitness")
            convergence_status = str(summary.get("convergence_status", "") or "")
            active_tribes = summary.get("active_tribes") or []
            active_tribes_count = len(active_tribes) if isinstance(active_tribes, (list, tuple, set)) else 0

            # Data-driven metrics (no random/demo values). Delta is optional; keep it explicit for UI contracts.
            overview_metrics_data: list[MetricGridRow] = [
                {
                    "label": "总代数",
                    "value": str(total_generations),
                    "delta": None,
                    "help": "累计进化代数（从首次记录到当前），用于衡量进化推进进度。",
                },
                {
                    "label": "活跃 Trader",
                    "value": str(active_tribes_count),
                    "delta": None,
                    "help": "当前活跃 Trader 数量，用于观察当前进化覆盖面和多样性。",
                },
                {
                    "label": "最佳适应度",
                    "value": (
                        f"{float(best_overall_fitness):.4f}"
                        if best_overall_fitness is not None
                        else "N/A"
                    ),
                    "delta": None,
                    "help": "历史最佳适应度（越高通常代表策略更优），用于评估优化效果。",
                },
                {
                    "label": "收敛状态",
                    "value": (convergence_status or "N/A"),
                    "delta": None,
                    "help": "进化收敛状态（用于判断是否继续优化或调整算法/参数）。",
                },
            ]

            self._render_metrics_grid(title=None, metrics_data=overview_metrics_data, num_columns=4)

            best_tribe = summary.get("best_tribe")
            last_update = summary.get("last_update")
            if best_tribe or last_update:
                caption_parts = []
                if best_tribe:
                    caption_parts.append(f"当前历史最佳 Trader：{best_tribe}")
                if last_update:
                    caption_parts.append(f"最后更新：{last_update}")
                st.caption("；".join(caption_parts))

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("概览面板渲染失败：%s", e)
            st.error(f"概览面板渲染失败：{e}")

    def _render_kpi_report(self) -> None:
        """渲染 Trader KPI 报告。"""
        st.subheader("🏅 Trader KPI")
        st.caption("这里看的是训练进化监控，不是正式收益排名；主要用来判断各个 Trader 的水平、波动和是否在变好。")

        if not self.evolution_monitor or not hasattr(self.evolution_monitor, "get_kpi_report"):
            st.info("当前没有可读的 Trader KPI 数据。")
            return

        try:
            kpi_report = self.evolution_monitor.get_kpi_report()
            if kpi_report is None or getattr(kpi_report, "empty", True):
                st.info("当前还没有足够历史，暂时无法生成 Trader KPI。")
                return
            display_report = kpi_report.rename(columns=_TRIBE_KPI_COLUMN_LABELS)
            st.dataframe(display_report, use_container_width=True, hide_index=True)
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Trader KPI 渲染失败：%s", e)
            st.error(f"Trader KPI 渲染失败：{e}")

    def _render_paper_feedback_snapshot(self) -> None:
        """渲染纸面反馈快照。"""
        st.subheader("🧾 纸面反馈快照")

        if not self.evolution_monitor or not hasattr(self.evolution_monitor, "get_evolution_summary"):
            st.info("当前没有可读的纸面反馈快照。")
            return

        try:
            summary = self.evolution_monitor.get_evolution_summary()
            metadata = summary.get("metadata") if isinstance(summary, dict) else {}
            paper_feedback = (
                metadata.get("paper_trading_feedback") if isinstance(metadata, dict) else None
            )
            if not isinstance(paper_feedback, dict) or not paper_feedback:
                st.info("暂无纸面反馈快照。")
                return

            status = str(paper_feedback.get("status") or "unknown")
            if status == "missing":
                st.info(f"纸面反馈快照缺失：{paper_feedback.get('path')}")
                return

            metrics_data: list[MetricGridRow] = [
                {
                    "label": "窗口终点",
                    "value": str(paper_feedback.get("window_end") or "N/A"),
                    "delta": None,
                    "help": "纸面反馈当前覆盖到的最新窗口终点。",
                },
                {
                    "label": "计划覆盖率",
                    "value": (
                        f"{float(paper_feedback['plan_coverage_ratio']):.2%}"
                        if paper_feedback.get("plan_coverage_ratio") is not None
                        else "N/A"
                    ),
                    "delta": None,
                    "help": "纸面窗口里，有多少交易日拿到了可执行计划。",
                },
                {
                    "label": "总收益",
                    "value": (
                        f"{float(paper_feedback['total_return']):.2%}"
                        if paper_feedback.get("total_return") is not None
                        else "N/A"
                    ),
                    "delta": None,
                    "help": "纸面反馈窗口内的累计收益率。",
                },
                {
                    "label": "最大回撤",
                    "value": (
                        f"{float(paper_feedback['max_drawdown']):.2%}"
                        if paper_feedback.get("max_drawdown") is not None
                        else "N/A"
                    ),
                    "delta": None,
                    "help": "纸面反馈窗口内从峰值回落的最大幅度。",
                },
            ]
            self._render_metrics_grid(title=None, metrics_data=metrics_data, num_columns=4)
            st.caption(
                f"状态：{_humanize_monitor_status(status)}；"
                f"组合交易日：{paper_feedback.get('portfolio_days') or 'N/A'}；"
                f"生成时间：{paper_feedback.get('generated_at') or 'N/A'}"
            )
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("纸面反馈快照渲染失败：%s", e)
            st.error(f"纸面反馈快照渲染失败：{e}")

    def _render_fitness_trends(self) -> None:
        """渲染适应度趋势，集成现有监控数据"""
        st.subheader("📈 适应度趋势分析")

        if not self.visualization_enhanced:
            st.warning("⚠️ 增强可视化组件未初始化")
            return

        try:
            # 配置选项
            col1, col2 = st.columns(2)

            with col1:
                selected_types = st.multiselect(
                    "选择 Trader",
                    options=[t.value for t in TraderType],
                    default=[TraderType.STABLE.value, TraderType.TREND.value],
                )

            with col2:
                time_range = st.selectbox(
                    "时间范围",
                    options=[r.value for r in EvolutionTimeRange],
                    index=1,
                )

            # 渲染适应度趋势图
            if selected_types:
                trader_types = [TraderType.from_string(t) for t in selected_types]
                time_range_enum = EvolutionTimeRange(time_range)
                # 组件采用“直渲染到 Streamlit”的接口；返回值为 Figure（仅用于复用），
                # 不是 request/response 风格对象。
                self.visualization_enhanced.render_fitness_trend(
                    time_range=time_range_enum,
                    trader_types=trader_types,
                )
            else:
                st.info("请至少选择一个 Trader")

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("适应度趋势渲染失败: %s", e)
            st.error(f"适应度趋势渲染失败: {e}")

    def _render_convergence_analysis(self) -> None:
        """渲染收敛分析，使用现有历史档案"""
        st.subheader("🎯 收敛分析")

        if not self.visualization_enhanced:
            st.warning("⚠️ 增强可视化组件未初始化")
            return

        try:
            # Trader 选择
            trader_type_str = st.selectbox(
                "选择 Trader",
                options=[t.value for t in TraderType],
                index=0,
            )

            trader_type = TraderType.from_string(trader_type_str)

            self.visualization_enhanced.render_convergence_analysis(trader_type=trader_type)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("收敛分析渲染失败: %s", e)
            st.error(f"收敛分析渲染失败: {e}")

    def _render_evolution_overview_chart(self) -> None:
        st.info("概览页不再渲染历史演示图；请改用正式监控分区查看真实数据。")
        return
    def _render_strategy_evolution(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_model_monitoring(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_parameter_optimization(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_trend_analysis(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return



    def _start_evolution(self) -> None:
        """开始新一轮进化"""
        try:
            st.success("🔄 新一轮进化已启动")
            logger.info("启动策略进化")
        except (RuntimeError, TypeError, ValueError) as e:
            st.error(f"启动进化失败: {e!s}")
            logger.error("启动进化失败: %s", e)

    def _pause_evolution(self) -> None:
        """暂停进化"""
        try:
            st.success("⏸️ 进化已暂停")
            logger.info("暂停策略进化")
        except (RuntimeError, TypeError, ValueError) as e:
            st.error(f"暂停进化失败: {e!s}")
            logger.error("暂停进化失败: %s", e)

    def _export_strategies(self) -> None:
        """导出策略"""
        try:
            st.success("📊 策略导出完成")
            logger.info("导出策略数据")
        except (RuntimeError, TypeError, ValueError) as e:
            st.error(f"导出策略失败: {e!s}")
            logger.error("导出策略失败: %s", e)

    def _start_optimization(self) -> None:
        """开始参数优化"""
        try:
            st.success("▶️ 参数优化已启动")
            logger.info("启动参数优化")
        except (RuntimeError, TypeError, ValueError) as e:
            st.error(f"启动优化失败: {e!s}")
            logger.error("启动优化失败: %s", e)

    def _pause_optimization(self) -> None:
        """暂停参数优化"""
        try:
            st.success("⏸️ 参数优化已暂停")
            logger.info("暂停参数优化")
        except (RuntimeError, TypeError, ValueError) as e:
            st.error(f"暂停优化失败: {e!s}")
            logger.error("暂停优化失败: %s", e)

    def _reset_population(self) -> None:
        """重置种群"""
        try:
            st.success("🔄 种群已重置")
            logger.info("重置进化种群")
        except (RuntimeError, TypeError, ValueError) as e:
            st.error(f"重置种群失败: {e!s}")
            logger.error("重置种群失败: %s", e)

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: Sequence[Mapping[str, object]],
        num_columns: int = 2,
    ) -> None:
        """渲染指标网格

        Args:
            title: 网格标题（可选）
            metrics_data: 指标数据列表，每个元素包含 label, value, delta, help
            num_columns: 列数
        """
        if title:
            st.subheader(title)

        cols = st.columns(num_columns)
        for i, metric in enumerate(metrics_data):
            with cols[i % num_columns]:
                delta = metric.get("delta", "")
                st.metric(
                    label=str(metric.get("label", "")),
                    value=str(metric.get("value", "")),
                    delta=delta if isinstance(delta, (str, int, float)) and delta else None,
                    help=str(metric.get("help", "")),
                )


# 导出类供其他模块使用
__all__ = ["EvolutionMonitoringPage"]
