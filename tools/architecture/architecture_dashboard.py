"""架构健康度仪表板
提供架构健康度的可视化展示,包括:
1. 违规趋势
2. 复杂度分析
3. 大文件统计
4. 健康度评估历史
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots


class ArchitectureDashboard:
    """架构健康度仪表板"""

    def __init__(self, project_root: str = ".") -> None:
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports" / "architecture"

    def load_reports(self, days: int = 30) -> list[dict[str, Any]]:
        """加载最近N天的架构报告"""
        if not self.reports_dir.exists():
            return []
        reports: list[dict[str, Any]] = []
        cutoff_date = datetime.now() - timedelta(days=days)

        for report_file in self.reports_dir.glob("architecture_report_*.json"):
            try:
                with open(report_file, encoding="utf-8") as f:
                    report = json.load(f)

                # 解析时间戳
                timestamp = datetime.fromisoformat(report["timestamp"])
                if timestamp >= cutoff_date:
                    report["parsed_timestamp"] = timestamp
                    reports.append(report)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
                st.warning(f"无法加载报告 {report_file}: {e}")

        return sorted(reports, key=lambda x: x["parsed_timestamp"])

    def render_dashboard(self) -> None:
        """渲染仪表板"""
        st.set_page_config(page_title="架构健康度仪表板", page_icon="🚀", layout="wide")
        st.title("🚀 架构健康度仪表板")
        st.markdown("---")

        # 侧边栏控制
        with st.sidebar:
            st.header("⚙️ 设置")
            days = st.slider("显示天数", 1, 90, 30)
            _ = st.checkbox("自动刷新", value=False)  # 变量被赋值但未使用，直接忽略返回值
            if st.button("🔄 刷新数据"):
                st.rerun()

        # 加载数据
        reports = self.load_reports(days)
        if not reports:
            st.warning("🔍 暂无架构报告数据")
            st.info("请先运行 `python tools/architecture/architecture_report.py` 生成报告")
            return

        # 概览报告
        latest_report = reports[-1]
        self._render_overview(latest_report)

        # 趋势分析
        if len(reports) > 1:
            self._render_trends(reports)

        # 详细分析
        self._render_details(latest_report)

    def _render_overview(self, report: dict[str, Any]) -> None:
        """渲染概览信息"""
        st.subheader("📊 架构健康度概览")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            violations = len(report.get("import_linter", {}).get("violations", []))
            st.metric("架构违规", violations, delta=None)

        with col2:
            complexity = report.get("complexity", {})
            avg_complexity = complexity.get("average_complexity", 0)
            st.metric("平均复杂度", f"{avg_complexity:.2f}", delta=None)

        with col3:
            duplicates = report.get("duplicates", {})
            duplicate_lines = duplicates.get("total_duplicate_lines", 0)
            st.metric("重复代码行", duplicate_lines, delta=None)

        with col4:
            health_score = report.get("health_score", 0)
            st.metric("健康度评分", f"{health_score:.1f}/10", delta=None)

    def _render_trends(self, reports: list[dict[str, Any]]) -> None:
        """渲染趋势分析"""
        st.subheader("📈 趋势分析")

        # 准备数据
        dates = [r["parsed_timestamp"] for r in reports]
        violations = [len(r.get("import_linter", {}).get("violations", [])) for r in reports]
        complexities = [r.get("complexity", {}).get("average_complexity", 0) for r in reports]
        health_scores = [r.get("health_score", 0) for r in reports]

        # 创建子图
        fig = make_subplots(
            rows=2,
            cols=2,
            subplot_titles=("架构违规趋势", "复杂度趋势", "健康度趋势", "综合指标"),
            specs=[
                [{"secondary_y": False}, {"secondary_y": False}],
                [{"secondary_y": False}, {"secondary_y": True}],
            ],
        )

        # 违规趋势
        fig.add_trace(
            go.Scatter(x=dates, y=violations, name="违规数量", line=dict(color="red")),
            row=1,
            col=1,
        )

        # 复杂度趋势
        fig.add_trace(
            go.Scatter(x=dates, y=complexities, name="平均复杂度", line=dict(color="orange")),
            row=1,
            col=2,
        )

        # 健康度趋势
        fig.add_trace(
            go.Scatter(x=dates, y=health_scores, name="健康度评分", line=dict(color="green")),
            row=2,
            col=1,
        )

        # 综合指标
        fig.add_trace(
            go.Scatter(x=dates, y=violations, name="违规", line=dict(color="red")),
            row=2,
            col=2,
        )
        fig.add_trace(
            go.Scatter(x=dates, y=health_scores, name="健康度", line=dict(color="green")),
            row=2,
            col=2,
        )

        fig.update_layout(height=600, showlegend=False)
        st.plotly_chart(fig, use_container_width=True)

    def _render_details(self, report: dict[str, Any]) -> None:
        """渲染详细分析"""
        st.subheader("🔍 详细分析")

        # 创建标签页
        tab1, tab2, tab3, tab4 = st.tabs(["违规详情", "文件分析", "模块依赖", "建议"])

        with tab1:
            self._render_violations_detail(report)
        with tab2:
            self._render_files_detail(report)
        with tab3:
            self._render_dependencies_detail(report)
        with tab4:
            self._render_recommendations(report)

    def _render_violations_detail(self, report: dict[str, Any]) -> None:
        """渲染违规详情"""
        violations = report.get("import_linter", {}).get("violations", [])
        if not violations:
            st.success("✅ 未发现架构违规")
            return

        st.subheader(f"发现 {len(violations)} 个违规")
        for i, violation in enumerate(violations, 1):
            with st.expander(f"违规 {i}: {violation.get('contract', 'Unknown')}"):
                st.write(f"**类型**: {violation.get('type', 'Unknown')}")
                st.write(f"**描述**: {violation.get('description', 'No description')}")
                if "source_module" in violation:
                    st.write(f"**源模块**: {violation['source_module']}")
                if "forbidden_module" in violation:
                    st.write(f"**禁止模块**: {violation['forbidden_module']}")

    def _render_files_detail(self, report: dict[str, Any]) -> None:
        """渲染文件分析详情"""
        duplicates = report.get("duplicates", {})
        if not duplicates:
            st.info("暂无重复代码分析数据")
            return

        st.subheader("重复代码分析")
        duplicate_files = duplicates.get("files", [])
        if duplicate_files:
            df = pd.DataFrame(duplicate_files)
            st.dataframe(df, use_container_width=True)
        else:
            st.success("✅ 未发现重复代码")

    def _render_dependencies_detail(self, report: dict[str, Any]) -> None:
        """渲染依赖关系详情"""
        st.subheader("模块依赖关系")
        st.info("依赖关系可视化功能开发中...")

    def _render_recommendations(self, report: dict[str, Any]) -> None:
        """渲染改进建议"""
        st.subheader("改进建议")

        violations = report.get("import_linter", {}).get("violations", [])
        complexity = report.get("complexity", {})
        duplicates = report.get("duplicates", {})

        recommendations: list[dict[str, str]] = []

        if violations:
            recommendations.append(
                {
                    "优先级": "高",
                    "类型": "架构违规",
                    "建议": f"修复 {len(violations)} 个架构违规问题",
                    "影响": "架构稳定性",
                }
            )

        if complexity.get("high_complexity_functions"):
            high_complex = len(complexity["high_complexity_functions"])
            recommendations.append(
                {
                    "优先级": "中",
                    "类型": "复杂度优化",
                    "建议": f"重构 {high_complex} 个高复杂度函数",
                    "影响": "代码可维护性",
                }
            )

        if duplicates.get("total_duplicate_lines", 0) > 100:
            recommendations.append(
                {
                    "优先级": "中",
                    "类型": "代码重复",
                    "建议": "消除重复代码，提取公共函数",
                    "影响": "代码质量",
                }
            )

        if recommendations:
            df = pd.DataFrame(recommendations)
            st.dataframe(df, use_container_width=True)
        else:
            st.success("🎉 架构状态良好，暂无改进建议")


def main() -> None:
    """主函数"""
    dashboard = ArchitectureDashboard()
    dashboard.render_dashboard()


if __name__ == "__main__":
    main()
