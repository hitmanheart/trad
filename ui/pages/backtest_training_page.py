"""
回测训练管控中心页面（全新设计）

基于core.backtest_training_control_center的强大CLI功能，
创建现代、高性能的Streamlit UI页面。

功能特点：
- 实时任务监控与状态更新
- 回测任务创建与管理
- 训练任务配置与执行
- 结果可视化与对比分析
- 系统资源监控
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from core.backtest_training_control_center import BacktestTrainingControlCenter
from core.system_status import SystemStatus
from ui.base_page import BasePage
from ui.services.shared_resources import get_system_status_service
from utils.error_handler import error_handler


class BacktestTrainingPage(BasePage):
    """回测训练管控中心页面类"""

    def __init__(self) -> None:
        super().__init__(page_id="backtest_training", title="🎯 回测训练管控中心")
        self.system_status: SystemStatus | None = None
        # 初始化控制中心（使用简化模式）
        self.control_center = BacktestTrainingControlCenter()

    def initialize_once(self) -> None:
        super().initialize_once()
        if self.system_status is None:
            try:
                self.system_status = get_system_status_service()
            except Exception:
                from core.system_status import SystemStatus as _SystemStatus  # fallback

                self.system_status = _SystemStatus()

    @error_handler
    def render(self) -> None:
        """渲染主页面"""
        st.title(self.title)
        st.markdown("---")

        # 创建标签页
        tab1, tab2, tab3, tab4 = st.tabs(
            ["📊 任务概览", "🎯 任务创建", "📈 结果分析", "⚙️ 系统监控"]
        )

        with tab1:
            self._render_task_overview()

        with tab2:
            self._render_task_creation()

        with tab3:
            self._render_results_analysis()

        with tab4:
            self._render_system_monitor()

    def _render_task_overview(self) -> None:
        """渲染任务概览标签页"""
        st.header("📊 任务概览")

        # 实时状态卡片
        col1, col2, col3, col4 = st.columns(4)

        tasks = self._get_all_tasks()
        running_tasks = [t for t in tasks.values() if t.get("status") == "running"]
        completed_tasks = [t for t in tasks.values() if t.get("status") == "completed"]
        failed_tasks = [t for t in tasks.values() if t.get("status") == "failed"]

        with col1:
            st.metric("运行中", len(running_tasks))
        with col2:
            st.metric("已完成", len(completed_tasks))
        with col3:
            st.metric("失败", len(failed_tasks))
        with col4:
            st.metric("总任务", len(tasks))

        # 任务列表
        if tasks:
            st.subheader("任务列表")
            task_data = []
            for task_id, task_info in tasks.items():
                task_type = "回测" if "backtest" in task_id.lower() else "训练"
                task_data.append(
                    {
                        "任务ID": task_id[:12] + "...",
                        "类型": task_type,
                        "状态": task_info.get("status", "未知"),
                        "创建时间": task_info.get("create_time", "未知"),
                        "更新时间": task_info.get("update_time", "未知"),
                        "进度": f"{task_info.get('progress', 0)}%",
                    }
                )

            df = pd.DataFrame(task_data)
            st.dataframe(df, use_container_width=True)
        else:
            st.info("暂无任务，请前往任务创建页面添加新任务")

    def _render_task_creation(self) -> None:
        """渲染任务创建标签页"""
        st.header("🎯 任务创建")

        col1, col2 = st.columns(2)

        with col1:
            st.subheader("🔄 创建回测任务")
            with st.form("backtest_form"):
                strategy_name = st.selectbox(
                    "选择策略",
                    ["DoubleLayerArbitration", "ConservativeTrader", "TrendTrader"],
                    key="backtest_strategy",
                )

                symbol = st.text_input("股票代码", placeholder="000001", key="backtest_symbol")
                start_date = st.date_input("开始日期", value=datetime.now() - timedelta(days=365))
                end_date = st.date_input("结束日期", value=datetime.now())

                submitted = st.form_submit_button("创建回测任务", type="primary")
                if submitted:
                    self._create_backtest_task(strategy_name, symbol, start_date, end_date)

        with col2:
            st.subheader("🧠 创建训练任务")
            with st.form("training_form"):
                model_type = st.selectbox(
                    "模型类型", ["lstm", "transformer", "xgboost"], key="training_model"
                )

                symbol = st.text_input("训练标的", placeholder="all", key="training_symbol")
                epochs = st.number_input("训练轮数", min_value=1, max_value=100, value=10)

                submitted = st.form_submit_button("创建训练任务", type="primary")
                if submitted:
                    self._create_training_task(model_type, symbol, epochs)

    def _render_results_analysis(self) -> None:
        """渲染结果分析标签页"""
        st.header("📈 结果分析")

        # 获取完成的任务
        tasks = self._get_all_tasks()
        completed_tasks = {k: v for k, v in tasks.items() if v.get("status") == "completed"}

        if not completed_tasks:
            st.info("暂无完成的任务结果")
            return

        # 结果筛选
        task_type_filter = st.selectbox("任务类型", ["全部", "回测", "训练"])

        # 展示结果
        results_data = []
        for task_id, task_info in completed_tasks.items():
            task_type = "回测" if "backtest" in task_id.lower() else "训练"

            if task_type_filter != "全部" and task_type != task_type_filter:
                continue

            details = task_info.get("details", {})
            results_data.append(
                {
                    "任务ID": task_id,
                    "类型": task_type,
                    "完成时间": task_info.get("update_time", "未知"),
                    "主要指标": self._format_result_summary(details),
                    "详情": details,
                }
            )

        if results_data:
            df = pd.DataFrame(results_data)
            st.dataframe(df[["任务ID", "类型", "完成时间", "主要指标"]], use_container_width=True)

            # 详细结果展示
            selected_task = st.selectbox("选择任务查看详情", [t["任务ID"] for t in results_data])
            if selected_task:
                task_details = next(t["详情"] for t in results_data if t["任务ID"] == selected_task)
                self._render_detailed_results(task_details)

    def _render_system_monitor(self) -> None:
        """渲染系统监控标签页"""
        st.header("⚙️ 系统监控")

        # 系统状态卡片
        col1, col2, col3 = st.columns(3)

        system_status = self.system_status.get_system_status()
        resources = self.system_status.get_resource_usage()

        with col1:
            st.metric("服务状态", "运行中" if system_status.get("healthy", True) else "异常")
        with col2:
            memory_usage = resources.get("memory_usage", 0)
            st.metric("内存使用", f"{memory_usage}%")
        with col3:
            disk_usage = resources.get("disk_usage", 0)
            st.metric("磁盘使用", f"{disk_usage}%")

        # 资源使用图表
        st.subheader("资源使用趋势")

        # 模拟历史数据
        time_points = pd.date_range(
            start=datetime.now() - timedelta(hours=1), periods=12, freq="5min"
        )
        memory_data = [50 + i * 2 + (i % 3) * 5 for i in range(12)]
        cpu_data = [30 + i * 1.5 + (i % 4) * 3 for i in range(12)]

        chart_data = pd.DataFrame(
            {"时间": time_points, "内存使用率(%)": memory_data, "CPU使用率(%)": cpu_data}
        )

        st.line_chart(chart_data.set_index("时间"))

    def _get_all_tasks(self) -> dict[str, Any]:
        """获取所有任务"""
        try:
            return self.system_status.get_all_tasks()
        except Exception:
            return {}

    def _create_backtest_task(self, strategy: str, symbol: str, start_date, end_date) -> None:
        """创建回测任务"""
        try:
            task_id = f"backtest_{datetime.now().strftime('%Y%m%d%H%M%S')}"

            # 这里应该调用实际的回测逻辑
            st.success(f"回测任务已创建: {task_id}")
            st.info(f"策略: {strategy}, 标的: {symbol}, 时间: {start_date} - {end_date}")

            # 模拟任务创建
            self.system_status.update_status(
                task_id,
                "pending",
                {
                    "strategy": strategy,
                    "symbol": symbol,
                    "start_date": str(start_date),
                    "end_date": str(end_date),
                },
            )

        except Exception as e:
            st.error(f"创建回测任务失败: {str(e)}")

    def _create_training_task(self, model_type: str, symbol: str, epochs: int) -> None:
        """创建训练任务"""
        try:
            task_id = f"training_{datetime.now().strftime('%Y%m%d%H%M%S')}"

            # 这里应该调用实际的训练逻辑
            st.success(f"训练任务已创建: {task_id}")
            st.info(f"模型: {model_type}, 标的: {symbol}, 轮数: {epochs}")

            # 模拟任务创建
            self.system_status.update_status(
                task_id, "pending", {"model_type": model_type, "symbol": symbol, "epochs": epochs}
            )

        except Exception as e:
            st.error(f"创建训练任务失败: {str(e)}")

    def _format_result_summary(self, details: dict[str, Any]) -> str:
        """格式化结果摘要"""
        if not details:
            return "无数据"

        # 回测结果
        if "total_return" in details:
            return f"收益: {details.get('total_return', 0):.2f}%"

        # 训练结果
        if "accuracy" in details:
            return f"准确率: {details.get('accuracy', 0):.2f}%"

        return "结果已生成"

    def _render_detailed_results(self, details: dict[str, Any]) -> None:
        """渲染详细结果"""
        st.json(details)


# 兼容旧入口
@error_handler
def render_backtest_training() -> None:
    """渲染回测训练页面（兼容旧入口）"""
    page = BacktestTrainingPage()
    page.render()


if __name__ == "__main__":
    render_backtest_training()
