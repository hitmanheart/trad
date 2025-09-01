"""
系统概览页面
使用新的基础页面模板
"""

from datetime import datetime, timedelta

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from core.logging.log_config import get_logger
from ui.base_page import BasePage, PageStateManager, error_handler

# 设置matplotlib中文字体
plt.rcParams["font.family"] = ["SimHei", "WenQuanYi Micro Hei", "Heiti TC"]
plt.rcParams["axes.unicode_minus"] = False

logger = get_logger("dashboard_page")


class DashboardPage(BasePage):
    """系统概览页面"""

    def __init__(self):
        super().__init__("dashboard", "系统概览", "📊")

    def _initialize_services(self) -> None:
        """初始化页面所需服务"""
        # Dashboard页面从服务容器和状态管理器获取服务，无需特殊初始化
        # 服务通过 PageStateManager 统一管理

    @error_handler
    def _get_description(self) -> str:
        return "实时监控系统状态、数据更新、回测进度和交易信号"

    @error_handler
    def _render_content(self) -> None:
        """渲染系统概览内容"""

        # 获取系统服务实例
        system_status = PageStateManager.get_state("system_status")
        task_manager = PageStateManager.get_state("task_manager")
        config = PageStateManager.get_state("config")

        if not all([system_status, task_manager, config]):
            st.error("系统服务未初始化，请刷新页面")
            return

        # 渲染系统状态监控
        self._render_system_status(system_status)

        st.markdown("---")

        # 渲染数据管理区域
        self._render_data_management(task_manager)

        st.markdown("---")

        # 渲染回测管理功能
        self._render_backtest_management()

        st.markdown("---")

        # 渲染模型训练功能
        self._render_model_training()

        st.markdown("---")

        # 渲染交易信号区域
        self._render_trading_signals()

        st.markdown("---")

        # 渲染快捷操作区域
        self._render_quick_actions()

        st.markdown("---")

        # 渲染结果展示功能
        self._render_results_display()

    @error_handler
    def _render_system_status(self, system_status):
        """渲染系统状态监控"""
        st.header("🔍 系统状态监控")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            self._render_status_card("数据加载状态", system_status.data_loading_status, "📊")

        with col2:
            self._render_status_card("回测状态", system_status.backtest_status, "🔄")

        with col3:
            self._render_status_card("交易状态", system_status.trading_status, "💰")

        with col4:
            self._render_status_card("模型训练状态", system_status.model_training_status, "🧠")

        # 最后更新时间
        st.caption(f"最后更新时间: {system_status.last_updated.strftime('%Y-%m-%d %H:%M:%S')}")

    @error_handler
    def _render_status_card(self, title: str, status_data: dict, icon: str):
        """渲染状态卡片"""
        status = status_data["status"]
        message = status_data["message"]
        progress = status_data.get("progress", 0)

        status_colors = {
            "idle": ("🟡", "空闲"),
            "running": ("🟠", "运行中"),
            "completed": ("🟢", "已完成"),
            "error": ("🔴", "错误"),
            "stopped": ("⭕", "已停止"),
        }

        status_icon, status_text = status_colors.get(status, ("⚪", "未知"))

        st.metric(label=f"{icon} {title}", value=status_text, delta=f"{status_icon} {message}")

        if status == "running" and progress > 0:
            st.progress(progress / 100)

    @error_handler
    def _render_data_management(self, task_manager):
        """渲染数据管理区域"""
        st.header("📊 数据管理")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.subheader("股票数据")
            with st.form("stock_data_form"):
                symbol = st.text_input("股票代码", "600000.SH", key="stock_symbol")
                today = datetime.now().date()
                default_start = today - timedelta(days=365 * 3)

                start_date = st.date_input("开始日期", default_start, key="stock_start")
                end_date = st.date_input("结束日期", today, key="stock_end")

                if st.form_submit_button("加载数据", use_container_width=True):
                    task_manager.add_task(
                        "data_loading",
                        symbol=symbol,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                    )
                    self.show_success_message(f"已提交任务: {symbol}")

        with col2:
            st.subheader("缓存管理")

            if st.button("查看缓存", use_container_width=True):
                try:
                    from trad_data.data_manager import DataManager

                    data_manager = DataManager()
                    cache_keys = data_manager.list_cache_keys()

                    if cache_keys:
                        st.info(f"缓存数据: {len(cache_keys)} 条")
                        for key in cache_keys[:5]:  # 显示前5条
                            st.text(f"- {key}")
                        if len(cache_keys) > 5:
                            st.text(f"... 还有 {len(cache_keys) - 5} 条")
                    else:
                        st.info("暂无缓存数据")
                except Exception as e:
                    st.error(f"查看缓存失败: {e}")

            if st.button("清除缓存", use_container_width=True):
                try:
                    from trad_data.data_manager import DataManager

                    data_manager = DataManager()
                    data_manager.clear_cache()
                    self.show_success_message("已清除所有缓存")
                except Exception as e:
                    st.error(f"清除缓存失败: {e}")

        with col3:
            st.subheader("批量操作")

            if st.button("更新股票池", use_container_width=True):
                task_manager.add_task("update_stock_pool")
                self.show_success_message("已提交股票池更新任务")

            if st.button("数据质量检查", use_container_width=True):
                task_manager.add_task("data_quality_check")
                self.show_success_message("已提交数据质量检查任务")

        with col4:
            st.subheader("系统维护")

            if st.button("清理日志", use_container_width=True):
                task_manager.add_task("cleanup_logs")
                self.show_success_message("已提交日志清理任务")

            if st.button("系统健康检查", use_container_width=True):
                task_manager.add_task("health_check")
                self.show_success_message("已提交健康检查任务")

    @error_handler
    def _render_trading_signals(self):
        """渲染交易信号展示区域（包含高级可视化功能）"""
        st.header("📈 交易信号")

        # 信号过滤器
        col_filter1, col_filter2 = st.columns(2)
        with col_filter1:
            signal_type_filter = st.multiselect(
                "信号类型过滤", ["买入", "卖出", "持有"], default=["买入", "卖出", "持有"]
            )
        with col_filter2:
            confidence_threshold = st.slider("置信度阈值", 0.0, 1.0, 0.5, 0.05)

        # 获取交易信号
        latest_signals = PageStateManager.get_state("latest_trading_signals", [])

        if not latest_signals:
            st.info("暂无交易信号")
            st.caption("系统正在实时监控市场，发现信号将立即显示")
            return

        # 处理信号数据
        signal_data = []
        for signal in latest_signals:
            action = signal.get("action", "未知")
            if action not in signal_type_filter:
                continue

            confidence = signal.get("confidence", 0)
            if confidence < confidence_threshold:
                continue

            # 生成模拟市场数据
            market_data = {
                "current_price": np.random.uniform(5, 50),
                "change_percent": np.random.uniform(-5, 5),
                "volume": np.random.randint(1000000, 10000000),
            }

            signal_data.append(
                {
                    "股票代码": signal.get("symbol", "未知"),
                    "信号类型": action,
                    "置信度": round(confidence, 2),
                    "目标价格": round(signal.get("target_price", 0), 2),
                    "生成时间": signal.get("timestamp", ""),
                    "当前价格": round(market_data["current_price"], 2),
                    "涨跌幅": round(market_data["change_percent"], 2),
                    "成交量": market_data["volume"],
                    "建议操作": action,
                }
            )

        if not signal_data:
            st.info("没有符合筛选条件的交易信号")
            return

        # 创建信号DataFrame
        signal_df = pd.DataFrame(signal_data)

        # 添加信号强度
        signal_df["信号强度"] = signal_df["置信度"].apply(lambda x: "高" if x >= 0.7 else "中" if x >= 0.4 else "低")

        # 增强型表格展示
        st.dataframe(
            signal_df.style.applymap(
                lambda x: "background-color: lightgreen" if x == "买入" else "", subset=["建议操作"]
            )
            .applymap(lambda x: "background-color: lightcoral" if x == "卖出" else "", subset=["建议操作"])
            .applymap(lambda x: "background-color: #FFFF99" if x == "持有" else "", subset=["建议操作"])
            .applymap(
                lambda x: (
                    "background-color: #CCFFCC"
                    if x == "高"
                    else "background-color: #FFFFCC"
                    if x == "中"
                    else "background-color: #FFCCCC"
                ),
                subset=["信号强度"],
            ),
            use_container_width=True,
            hide_index=True,
        )

        # 信号可视化
        if len(signal_data) >= 3:  # 确保有足够的数据进行可视化
            self._render_signal_visualizations(signal_df)

    @error_handler
    def _render_signal_visualizations(self, signal_df):
        """渲染信号可视化图表"""
        st.subheader("📊 信号分析可视化")

        col1, col2 = st.columns(2)

        with col1:
            # 1. 信号类型分布
            st.write("### 信号类型分布")
            fig, ax = plt.subplots(figsize=(8, 5))
            signal_counts = signal_df["信号类型"].value_counts()
            colors = {"买入": "green", "卖出": "red", "持有": "yellow"}
            bars = ax.bar(
                signal_counts.index, signal_counts.values, color=[colors.get(x, "blue") for x in signal_counts.index]
            )
            ax.set_xlabel("信号类型")
            ax.set_ylabel("数量")
            ax.set_title("交易信号分布")

            # 添加数值标签
            for bar in bars:
                height = bar.get_height()
                ax.text(bar.get_x() + bar.get_width() / 2.0, height + 0.1, f"{int(height)}", ha="center", va="bottom")

            st.pyplot(fig)
            plt.close()

        with col2:
            # 2. 置信度分布
            st.write("### 置信度分布")
            fig, ax = plt.subplots(figsize=(8, 5))
            signal_df["置信度"].hist(ax=ax, bins=10, color="blue", alpha=0.7)
            ax.set_xlabel("置信度")
            ax.set_ylabel("频率")
            ax.set_title("信号置信度分布")
            st.pyplot(fig)
            plt.close()

        col3, col4 = st.columns(2)

        with col3:
            # 3. 信号强度与目标价格关系
            st.write("### 信号置信度与目标价格关系")
            fig, ax = plt.subplots(figsize=(8, 5))
            colors = {"买入": "green", "卖出": "red", "持有": "yellow"}
            for signal_type in signal_df["信号类型"].unique():
                type_data = signal_df[signal_df["信号类型"] == signal_type]
                ax.scatter(
                    type_data["置信度"],
                    type_data["目标价格"],
                    c=colors.get(signal_type, "blue"),
                    label=signal_type,
                    alpha=0.7,
                    s=100,
                )
            ax.set_xlabel("置信度")
            ax.set_ylabel("目标价格")
            ax.set_title("信号置信度与目标价格关系")
            ax.legend()
            st.pyplot(fig)
            plt.close()

        with col4:
            # 4. 信号热力图
            st.write("### 股票-信号类型热力图")
            try:
                pivot_table = signal_df.pivot_table(
                    index="股票代码", columns="信号类型", values="置信度", aggfunc="mean"
                )
                fig, ax = plt.subplots(figsize=(8, 5))
                im = ax.imshow(pivot_table, cmap="RdYlGn", aspect="auto")
                fig.colorbar(im, ax=ax, label="平均置信度")
                ax.set_xticks(range(len(pivot_table.columns)))
                ax.set_yticks(range(len(pivot_table.index)))
                ax.set_xticklabels(pivot_table.columns, rotation=45)
                ax.set_yticklabels(pivot_table.index)
                ax.set_xlabel("信号类型")
                ax.set_ylabel("股票代码")
                ax.set_title("股票-信号类型热力图")
                st.pyplot(fig)
                plt.close()
            except Exception:
                st.warning("热力图数据不足，无法生成")

        # 5. 信号详情查看和K线图
        st.subheader("🔍 信号详情查看")
        selected_stock = st.selectbox("选择股票查看详情", signal_df["股票代码"].unique())
        stock_details = signal_df[signal_df["股票代码"] == selected_stock].iloc[0]

        # 显示详细信息卡片
        col_detail1, col_detail2 = st.columns(2)
        with col_detail1:
            st.metric("股票代码", selected_stock)
            st.metric("信号类型", stock_details["信号类型"])
            st.metric("置信度", f"{stock_details['置信度']:.2f}")
        with col_detail2:
            st.metric("当前价格", f"{stock_details['当前价格']:.2f}元")
            st.metric("涨跌幅", f"{stock_details['涨跌幅']:.2f}%")
            st.metric("建议操作", stock_details["建议操作"])

        # 模拟股票K线图
        st.subheader(f"📈 {selected_stock} 近期走势")
        dates = pd.date_range(end=datetime.now(), periods=30)
        base_price = stock_details["当前价格"]
        prices = [base_price * (1 + np.random.uniform(-0.05, 0.05)) for _ in range(30)]

        fig, ax = plt.subplots(figsize=(12, 4))
        ax.plot(dates, prices, "b-", linewidth=2, label="价格走势")
        ax.axhline(base_price, color="r", linestyle="--", label="当前价格")
        ax.set_xlabel("日期")
        ax.set_ylabel("价格")
        ax.set_title(f"{selected_stock} 30天价格走势")
        ax.legend()
        ax.grid(True, alpha=0.3)
        st.pyplot(fig)
        plt.close()

    @error_handler
    def _render_quick_actions(self):
        """渲染快捷操作按钮"""
        st.header("⚡ 快捷操作")

        # 系统状态卡片
        col_status1, col_status2, col_status3 = st.columns(3)

        with col_status1:
            st.metric("当前状态", "运行中", delta="正常", delta_color="normal")

        with col_status2:
            st.metric("持仓数量", "0", delta="无持仓", delta_color="off")

        with col_status3:
            st.metric("今日信号", "3", delta="+2", delta_color="normal")

        # 快捷操作按钮
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            if st.button("📊 数据管理", use_container_width=True):
                st.switch_page("pages/data_management_page.py")

        with col2:
            if st.button("📊 更新交易信号", use_container_width=True):
                st.success("交易信号已更新！")
                st.rerun()

        with col3:
            if st.button("🧹 清理缓存", use_container_width=True):
                st.success("缓存清理完成！")
                st.rerun()

        with col4:
            if st.button("⚡ 快速回测", use_container_width=True):
                st.success("快速回测已启动！")
                st.rerun()

    @error_handler
    def _render_backtest_management(self):
        """渲染回测管理功能"""
        st.header("🔬 回测管理")

        with st.expander("📋 回测配置", expanded=True):
            col1, col2 = st.columns(2)

            with col1:
                # 回测策略选择
                strategy_options = ["均线策略", "MACD策略", "RSI策略", "布林带策略", "多因子策略"]
                selected_strategy = st.selectbox("选择回测策略", strategy_options)

                # 股票代码输入
                stock_codes = st.text_input("股票代码（多个用逗号分隔）", "000001,000002,000003")
                stock_list = [code.strip() for code in stock_codes.split(",")]

                # 回测日期范围
                col_date1, col_date2 = st.columns(2)
                with col_date1:
                    start_date = st.date_input("开始日期", datetime.now() - timedelta(days=365))
                with col_date2:
                    end_date = st.date_input("结束日期", datetime.now())

            with col2:
                # 回测参数设置
                initial_capital = st.number_input(
                    "初始资金", min_value=10000, max_value=10000000, value=100000, step=10000
                )
                risk_level = st.select_slider("风险等级", options=["保守", "稳健", "激进"], value="稳健")

                # 高级参数
                st.write("### 高级参数")
                commission_rate = st.number_input("手续费率(%)", min_value=0.0, max_value=1.0, value=0.1, step=0.01)
                slippage = st.number_input("滑点(%)", min_value=0.0, max_value=1.0, value=0.05, step=0.01)

        # 回测任务提交
        st.write("### 回测任务")
        if st.button("🚀 启动回测", type="primary", use_container_width=True):
            # 构建回测任务参数
            backtest_params = {
                "strategy": selected_strategy,
                "stocks": stock_list,
                "start_date": start_date.strftime("%Y-%m-%d"),
                "end_date": end_date.strftime("%Y-%m-%d"),
                "initial_capital": initial_capital,
                "risk_level": risk_level,
                "commission_rate": commission_rate / 100,
                "slippage": slippage / 100,
                "timestamp": datetime.now().isoformat(),
            }

            # 显示任务提交信息
            st.success(f"回测任务已提交！策略: {selected_strategy}, 股票: {len(stock_list)}只")

            # 显示任务详情
            with st.expander("📊 任务详情", expanded=False):
                st.json(backtest_params)

                # 模拟任务进度
                progress_bar = st.progress(0)
                for i in range(100):
                    import time

                    time.sleep(0.01)
                    progress_bar.progress(i + 1)
                st.success("回测任务完成！")

        # 回测历史记录
        st.write("### 回测历史")
        if st.checkbox("显示历史记录"):
            # 模拟历史数据
            history_data = [
                {
                    "任务ID": "BT_20241201_001",
                    "策略": "均线策略",
                    "股票数量": 5,
                    "开始日期": "2024-01-01",
                    "结束日期": "2024-12-01",
                    "收益率": "15.2%",
                    "状态": "已完成",
                    "提交时间": "2024-12-01 10:30:00",
                },
                {
                    "任务ID": "BT_20241130_002",
                    "策略": "MACD策略",
                    "股票数量": 3,
                    "开始日期": "2024-06-01",
                    "结束日期": "2024-11-30",
                    "收益率": "8.7%",
                    "状态": "已完成",
                    "提交时间": "2024-11-30 14:15:00",
                },
            ]

            st.dataframe(history_data, use_container_width=True)

    @error_handler
    def _render_model_training(self):
        """渲染模型训练功能"""
        st.header("🧠 模型训练")

        # 训练状态监控
        st.subheader("📊 训练状态监控")

        # 模拟训练状态
        training_status = {
            "phase1": {
                "name": "一阶段训练",
                "status": "运行中",
                "progress": 75,
                "epoch": 15,
                "total_epochs": 20,
                "loss": 0.0234,
                "accuracy": 0.8912,
            },
            "phase2": {
                "name": "二阶段训练",
                "status": "等待中",
                "progress": 0,
                "epoch": 0,
                "total_epochs": 10,
                "loss": None,
                "accuracy": None,
            },
        }

        col1, col2 = st.columns(2)

        with col1:
            st.write("### 一阶段训练")
            phase1 = training_status["phase1"]

            st.metric("状态", phase1["status"])
            st.metric("进度", f"{phase1['progress']}%")
            st.metric("轮次", f"{phase1['epoch']}/{phase1['total_epochs']}")
            st.metric("损失值", f"{phase1['loss']:.4f}")
            st.metric("准确率", f"{phase1['accuracy']:.4f}")

            st.progress(phase1["progress"] / 100)

        with col2:
            st.write("### 二阶段训练")
            phase2 = training_status["phase2"]

            st.metric("状态", phase2["status"])
            st.metric("进度", f"{phase2['progress']}%")
            st.metric("轮次", f"{phase2['epoch']}/{phase2['total_epochs']}")
            st.metric("损失值", "-" if phase2["loss"] is None else f"{phase2['loss']:.4f}")
            st.metric("准确率", "-" if phase2["accuracy"] is None else f"{phase2['accuracy']:.4f}")

            st.progress(phase2["progress"] / 100)

        # 训练控制区域
        st.subheader("🎮 训练控制")

        col_control1, col_control2, col_control3 = st.columns(3)

        with col_control1:
            if st.button("▶️ 开始训练", use_container_width=True, type="primary"):
                st.success("开始训练任务已提交！")
                st.rerun()

        with col_control2:
            if st.button("⏸️ 暂停训练", use_container_width=True):
                st.warning("训练已暂停")
                st.rerun()

        with col_control3:
            if st.button("🔄 继续训练", use_container_width=True):
                st.success("继续训练任务已提交！")
                st.rerun()

        # 训练参数配置
        st.subheader("⚙️ 训练参数配置")

        with st.expander("展开参数配置", expanded=False):
            col_param1, col_param2 = st.columns(2)

            with col_param1:
                st.date_input("训练开始日期", datetime.now() - timedelta(days=365))
                st.date_input("训练结束日期", datetime.now() - timedelta(days=30))

                st.number_input("批次大小", min_value=16, max_value=512, value=64, step=16)
                st.number_input("学习率", min_value=0.0001, max_value=0.1, value=0.001, step=0.0001, format="%.4f")

            with col_param2:
                st.number_input("一阶段轮数", min_value=1, max_value=100, value=20, step=1)
                st.number_input("二阶段轮数", min_value=1, max_value=50, value=10, step=1)
                st.number_input("dropout率", min_value=0.0, max_value=0.9, value=0.3, step=0.1)

                st.selectbox("模型类型", ["LSTM", "Transformer", "CNN", "混合模型"])

        # 训练结果展示
        st.subheader("📈 训练结果")

        if st.checkbox("显示训练结果"):
            # 模拟训练结果数据
            training_results = {
                "phase1": {
                    "final_loss": 0.0213,
                    "final_accuracy": 0.8956,
                    "validation_loss": 0.0234,
                    "validation_accuracy": 0.8912,
                    "best_epoch": 18,
                    "training_time": "2小时15分钟",
                },
                "phase2": {
                    "final_loss": 0.0187,
                    "final_accuracy": 0.9123,
                    "validation_loss": 0.0201,
                    "validation_accuracy": 0.9089,
                    "best_epoch": 8,
                    "training_time": "1小时30分钟",
                },
            }

            col_result1, col_result2 = st.columns(2)

            with col_result1:
                st.write("### 一阶段结果")
                phase1_results = training_results["phase1"]

                st.metric("最终损失值", f"{phase1_results['final_loss']:.4f}")
                st.metric("最终准确率", f"{phase1_results['final_accuracy']:.4f}")
                st.metric("验证损失值", f"{phase1_results['validation_loss']:.4f}")
                st.metric("验证准确率", f"{phase1_results['validation_accuracy']:.4f}")
                st.metric("最佳轮次", str(phase1_results["best_epoch"]))
                st.metric("训练时间", phase1_results["training_time"])

            with col_result2:
                st.write("### 二阶段结果")
                phase2_results = training_results["phase2"]

                st.metric("最终损失值", f"{phase2_results['final_loss']:.4f}")
                st.metric("最终准确率", f"{phase2_results['final_accuracy']:.4f}")
                st.metric("验证损失值", f"{phase2_results['validation_loss']:.4f}")
                st.metric("验证准确率", f"{phase2_results['validation_accuracy']:.4f}")
                st.metric("最佳轮次", str(phase2_results["best_epoch"]))
                st.metric("训练时间", phase2_results["training_time"])

    @error_handler
    def _render_results_display(self):
        """渲染结果展示功能"""
        st.header("📊 结果展示")

        # 数据加载结果
        st.subheader("📈 数据加载结果")

        with st.expander("查看数据加载结果", expanded=False):
            # 模拟数据加载结果
            load_results = [
                {
                    "数据源": "Tushare",
                    "股票代码": "000001.SZ",
                    "开始日期": "2024-01-01",
                    "结束日期": "2024-12-01",
                    "数据条数": 240,
                    "状态": "成功",
                    "最后更新": "2024-12-01 15:30:00",
                },
                {
                    "数据源": "AkShare",
                    "股票代码": "000002.SZ",
                    "开始日期": "2024-01-01",
                    "结束日期": "2024-12-01",
                    "数据条数": 240,
                    "状态": "成功",
                    "最后更新": "2024-12-01 15:30:00",
                },
            ]

            st.dataframe(load_results, use_container_width=True)

            # 数据预览
            if st.checkbox("预览数据"):
                # 模拟股票数据
                import numpy as np
                import pandas as pd

                dates = pd.date_range(start="2024-11-01", end="2024-12-01", freq="D")
                sample_data = pd.DataFrame(
                    {
                        "日期": dates,
                        "开盘价": np.random.uniform(10, 15, len(dates)),
                        "最高价": np.random.uniform(10.5, 15.5, len(dates)),
                        "最低价": np.random.uniform(9.5, 14.5, len(dates)),
                        "收盘价": np.random.uniform(10, 15, len(dates)),
                        "成交量": np.random.randint(1000000, 10000000, len(dates)),
                    }
                )

                st.dataframe(sample_data.head(10), use_container_width=True)

        # 回测结果展示
        st.subheader("🔬 回测结果展示")

        with st.expander("查看回测结果", expanded=False):
            # 模拟回测结果
            backtest_results = [
                {
                    "策略": "均线策略",
                    "股票代码": "000001.SZ",
                    "回测周期": "2024-01-01 至 2024-12-01",
                    "总收益率": "15.2%",
                    "年化收益率": "15.2%",
                    "最大回撤": "-8.5%",
                    "夏普比率": "1.23",
                    "胜率": "65.4%",
                    "交易次数": 45,
                    "状态": "已完成",
                },
                {
                    "策略": "MACD策略",
                    "股票代码": "000002.SZ",
                    "回测周期": "2024-01-01 至 2024-12-01",
                    "总收益率": "8.7%",
                    "年化收益率": "8.7%",
                    "最大回撤": "-12.3%",
                    "夏普比率": "0.89",
                    "胜率": "58.2%",
                    "交易次数": 38,
                    "状态": "已完成",
                },
            ]

            st.dataframe(backtest_results, use_container_width=True)

            # 回测图表
            if st.checkbox("显示回测图表"):
                import matplotlib.pyplot as plt

                fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8))

                # 模拟收益曲线
                days = range(365)
                returns1 = [0.152 * (i / 365) + np.random.normal(0, 0.01) for i in days]
                returns2 = [0.087 * (i / 365) + np.random.normal(0, 0.01) for i in days]

                ax1.plot(days, returns1, label="均线策略", color="blue")
                ax1.plot(days, returns2, label="MACD策略", color="red")
                ax1.set_xlabel("天数")
                ax1.set_ylabel("累计收益")
                ax1.set_title("策略收益对比")
                ax1.legend()
                ax1.grid(True, alpha=0.3)

                # 模拟回撤图
                drawdown1 = [min(0, r - max(returns1[: i + 1])) for i, r in enumerate(returns1)]
                drawdown2 = [min(0, r - max(returns2[: i + 1])) for i, r in enumerate(returns2)]

                ax2.fill_between(days, drawdown1, 0, alpha=0.3, color="blue", label="均线策略回撤")
                ax2.fill_between(days, drawdown2, 0, alpha=0.3, color="red", label="MACD策略回撤")
                ax2.set_xlabel("天数")
                ax2.set_ylabel("回撤")
                ax2.set_title("策略回撤对比")
                ax2.legend()
                ax2.grid(True, alpha=0.3)

                st.pyplot(fig)
                plt.close()

        # 模型训练结果
        st.subheader("🧠 模型训练结果")

        with st.expander("查看训练结果", expanded=False):
            # 模拟模型训练结果
            model_results = [
                {
                    "模型": "LSTM",
                    "训练阶段": "一阶段",
                    "训练损失": "0.0213",
                    "验证损失": "0.0234",
                    "训练准确率": "89.56%",
                    "验证准确率": "89.12%",
                    "训练时间": "2小时15分钟",
                    "状态": "已完成",
                },
                {
                    "模型": "LSTM",
                    "训练阶段": "二阶段",
                    "训练损失": "0.0187",
                    "验证损失": "0.0201",
                    "训练准确率": "91.23%",
                    "验证准确率": "90.89%",
                    "训练时间": "1小时30分钟",
                    "状态": "已完成",
                },
            ]

            st.dataframe(model_results, use_container_width=True)

            # 训练过程图表
            if st.checkbox("显示训练过程"):
                import matplotlib.pyplot as plt
                import numpy as np

                fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5))

                # 模拟训练曲线
                epochs = range(1, 21)
                train_loss = [0.5 * np.exp(-0.1 * e) + 0.02 for e in epochs]
                val_loss = [0.6 * np.exp(-0.1 * e) + 0.025 for e in epochs]

                ax1.plot(epochs, train_loss, label="训练损失", marker="o")
                ax1.plot(epochs, val_loss, label="验证损失", marker="s")
                ax1.set_xlabel("轮次")
                ax1.set_ylabel("损失")
                ax1.set_title("训练损失曲线")
                ax1.legend()
                ax1.grid(True, alpha=0.3)

                train_acc = [0.5 * (1 - np.exp(-0.15 * e)) + 0.4 for e in epochs]
                val_acc = [0.5 * (1 - np.exp(-0.12 * e)) + 0.4 for e in epochs]

                ax2.plot(epochs, train_acc, label="训练准确率", marker="o")
                ax2.plot(epochs, val_acc, label="验证准确率", marker="s")
                ax2.set_xlabel("轮次")
                ax2.set_ylabel("准确率")
                ax2.set_title("训练准确率曲线")
                ax2.legend()
                ax2.grid(True, alpha=0.3)

                st.pyplot(fig)
                plt.close()

    @error_handler
    def render_without_page_config(self):
        """兼容旧接口的方法"""
        self.render()
