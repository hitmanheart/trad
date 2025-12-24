"""OpponentAnalyzer监控面板

实时监控对手盘分析结果和准确率
"""

from datetime import datetime, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from pymongo import MongoClient

from zinfra.config.mongo_settings import (
    DEFAULT_MONGO_URI_SLASH,
    mongo_db_name_from_env,
    mongo_uri_from_env,
)


class OpponentAnalyzerDashboard:
    """OpponentAnalyzer监控面板"""

    def __init__(self):
        """Initialize dashboard without connecting to MongoDB immediately"""
        # Use lazy initialization for MongoDB connection
        self._mongo_client = None
        self._db = None
        self._analysis_collection = None
        self._accuracy_collection = None
        self._connection_error = None

    def _ensure_connection(self):
        """Ensure MongoDB connection is established (lazy initialization)"""
        if self._mongo_client is None:
            try:
                mongo_uri = mongo_uri_from_env() or DEFAULT_MONGO_URI_SLASH
                db_name = mongo_db_name_from_env() or "trad_db"

                # Use shorter timeout to fail fast if MongoDB is unavailable
                self._mongo_client = MongoClient(
                    mongo_uri,
                    serverSelectionTimeoutMS=2000,  # 2 second timeout
                    connectTimeoutMS=2000,
                    socketTimeoutMS=5000,
                )
                # Test connection
                self._mongo_client.admin.command("ping")

                self._db = self._mongo_client[db_name]
                self._analysis_collection = self._db["opponent_analysis"]
                self._accuracy_collection = self._db["opponent_analysis_accuracy"]
                self._connection_error = None
            except Exception as e:
                self._connection_error = str(e)
                raise

    @property
    def mongo_client(self):
        """Lazy-loaded MongoDB client"""
        self._ensure_connection()
        return self._mongo_client

    @property
    def db(self):
        """Lazy-loaded database"""
        self._ensure_connection()
        return self._db

    @property
    def analysis_collection(self):
        """Lazy-loaded analysis collection"""
        self._ensure_connection()
        return self._analysis_collection

    @property
    def accuracy_collection(self):
        """Lazy-loaded accuracy collection"""
        self._ensure_connection()
        return self._accuracy_collection

    def render(self):
        """渲染主页面"""
        st.title("🎯 OpponentAnalyzer 对手盘分析监控")

        # Check MongoDB connection before rendering
        try:
            self._ensure_connection()
        except Exception as e:
            st.error("❌ 无法连接到MongoDB数据库")
            st.warning(f"错误信息: {str(e)}")
            st.info("请确保MongoDB服务已启动，或检查连接配置")

            # Show connection details
            with st.expander("连接详情"):
                mongo_uri = mongo_uri_from_env() or DEFAULT_MONGO_URI_SLASH
                db_name = mongo_db_name_from_env() or "trad_db"
                st.code(f"连接地址: {mongo_uri}\n数据库: {db_name}\n超时设置: 2秒")
                st.markdown("### 解决方法：")
                st.markdown("1. 检查Docker容器状态: `docker compose ps`")
                st.markdown("2. 启动MongoDB: `docker compose up -d mongo`")
                st.markdown("3. 检查网络连接: `docker compose logs mongo`")
            return

        # 标签页
        tab1, tab2, tab3, tab4 = st.tabs(
            ["📊 实时分析", "📈 准确率监控", "⚠️ 风险预警", "🎲 规则权重"]
        )

        with tab1:
            self._render_realtime_analysis()

        with tab2:
            self._render_accuracy_monitoring()

        with tab3:
            self._render_risk_alerts()

        with tab4:
            self._render_rule_weights()

    def _render_realtime_analysis(self):
        """渲染实时分析标签页"""
        st.header("实时对手盘分析")

        # 过滤器
        col1, col2, col3 = st.columns(3)

        with col1:
            days_back = st.selectbox("时间范围", [1, 3, 7, 14, 30], index=2)

        with col2:
            pattern_filter = st.multiselect(
                "筛选模式",
                ["accumulation", "washout", "markup", "distribution", "false_breakout"],
                default=[],
            )

        with col3:
            min_confidence = st.slider("最低置信度", 0.0, 1.0, 0.6, 0.1)

        # 获取数据
        query = {
            "analysis_date": {
                "$gte": (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")
            },
            "analysis_status": "success",
            "opponent_intent.confidence": {"$gte": min_confidence},
        }

        if pattern_filter:
            query["opponent_intent.pattern"] = {"$in": pattern_filter}

        analyses = list(self.analysis_collection.find(query).sort("analysis_date", -1).limit(100))

        if not analyses:
            st.info("暂无符合条件的分析结果")
            return

        # 统计卡片
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("总分析数", len(analyses))

        with col2:
            吸筹_count = sum(
                1 for a in analyses if a.get("opponent_intent", {}).get("pattern") == "accumulation"
            )
            st.metric("吸筹机会", 吸筹_count)

        with col3:
            出货_count = sum(
                1 for a in analyses if a.get("opponent_intent", {}).get("pattern") == "distribution"
            )
            st.metric("出货预警", 出货_count, delta=f"-{出货_count}", delta_color="inverse")

        with col4:
            avg_conf = sum(
                a.get("opponent_intent", {}).get("confidence", 0) for a in analyses
            ) / len(analyses)
            st.metric("平均置信度", f"{avg_conf:.1%}")

        # 模式分布饼图
        pattern_counts = {}
        for a in analyses:
            pattern = a.get("opponent_intent", {}).get("pattern", "unknown")
            pattern_counts[pattern] = pattern_counts.get(pattern, 0) + 1

        if pattern_counts:
            pattern_names = {
                "accumulation": "吸筹",
                "washout": "洗盘",
                "markup": "拉升",
                "distribution": "出货",
                "false_breakout": "诱多",
                "unknown": "未知",
            }

            fig_pie = go.Figure(
                data=[
                    go.Pie(
                        labels=[pattern_names.get(p, p) for p in pattern_counts.keys()],
                        values=list(pattern_counts.values()),
                        hole=0.3,
                    )
                ]
            )
            fig_pie.update_layout(title="对手盘模式分布")
            st.plotly_chart(fig_pie, use_container_width=True)

        # 详细列表
        st.subheader("分析详情")

        table_data = []
        for a in analyses[:50]:  # 显示最近50条
            intent = a.get("opponent_intent", {})
            suggestions = a.get("business_suggestions", {})
            stock_sel = suggestions.get("stock_selection", {})

            table_data.append(
                {
                    "股票": a["symbol"],
                    "日期": a["analysis_date"],
                    "模式": intent.get("pattern", ""),
                    "阶段": intent.get("stage", ""),
                    "置信度": f"{intent.get('confidence', 0):.1%}",
                    "风险": intent.get("risk_level", ""),
                    "选股建议": stock_sel.get("action", ""),
                    "推荐权重": f"{stock_sel.get('recommended_weight', 0):.1%}",
                }
            )

        if table_data:
            df = pd.DataFrame(table_data)
            st.dataframe(df, use_container_width=True, height=400)

    def _render_accuracy_monitoring(self):
        """渲染准确率监控标签页"""
        st.header("准确率监控")

        # 时间范围选择
        days_back = st.selectbox("统计周期", [7, 14, 30, 60, 90], index=2, key="acc_days")

        # 获取准确率数据
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)

        query = {
            "validation_date": {
                "$gte": start_date.strftime("%Y-%m-%d"),
                "$lte": end_date.strftime("%Y-%m-%d"),
            }
        }

        validations = list(self.accuracy_collection.find(query))

        if not validations:
            st.warning(f"最近{days_back}天暂无验证数据")
            return

        # 总体准确率
        total = len(validations)
        correct = sum(1 for v in validations if v.get("prediction_correct"))
        overall_acc = correct / total if total > 0 else 0

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("验证总数", total)

        with col2:
            st.metric("正确预测", correct)

        with col3:
            color = "normal" if overall_acc >= 0.7 else "inverse"
            st.metric("总体准确率", f"{overall_acc:.1%}", delta="目标70%", delta_color=color)

        # 按模式统计准确率
        by_pattern = {}
        for v in validations:
            pattern = v.get("pattern", "unknown")
            if pattern not in by_pattern:
                by_pattern[pattern] = {"correct": 0, "total": 0}

            by_pattern[pattern]["total"] += 1
            if v.get("prediction_correct"):
                by_pattern[pattern]["correct"] += 1

        # 计算各模式准确率
        pattern_acc_data = []
        for pattern, stats in by_pattern.items():
            acc = stats["correct"] / stats["total"] if stats["total"] > 0 else 0
            pattern_acc_data.append(
                {
                    "模式": pattern,
                    "验证数": stats["total"],
                    "正确数": stats["correct"],
                    "准确率": acc,
                }
            )

        if pattern_acc_data:
            df_acc = pd.DataFrame(pattern_acc_data)

            # 准确率柱状图
            fig_bar = px.bar(
                df_acc,
                x="模式",
                y="准确率",
                title="各模式准确率",
                text=df_acc["准确率"].apply(lambda x: f"{x:.1%}"),
            )
            fig_bar.add_hline(
                y=0.7, line_dash="dash", line_color="green", annotation_text="目标70%"
            )
            fig_bar.update_layout(yaxis_range=[0, 1])
            st.plotly_chart(fig_bar, use_container_width=True)

            # 详细表格
            st.dataframe(df_acc, use_container_width=True)

        # 准确率曲线（按日期）
        st.subheader("准确率趋势")

        # 按日期分组
        daily_acc = {}
        for v in validations:
            val_date = v.get("validation_date", "")
            if val_date not in daily_acc:
                daily_acc[val_date] = {"correct": 0, "total": 0}

            daily_acc[val_date]["total"] += 1
            if v.get("prediction_correct"):
                daily_acc[val_date]["correct"] += 1

        # 计算每日准确率
        daily_data = []
        for date, stats in sorted(daily_acc.items()):
            acc = stats["correct"] / stats["total"] if stats["total"] > 0 else 0
            daily_data.append({"日期": date, "准确率": acc, "样本数": stats["total"]})

        if daily_data:
            df_daily = pd.DataFrame(daily_data)

            fig_line = go.Figure()
            fig_line.add_trace(
                go.Scatter(
                    x=df_daily["日期"],
                    y=df_daily["准确率"],
                    mode="lines+markers",
                    name="准确率",
                    text=df_daily["样本数"],
                    hovertemplate="日期: %{x}<br>准确率: %{y:.1%}<br>样本数: %{text}",
                )
            )
            fig_line.add_hline(y=0.7, line_dash="dash", line_color="green")
            fig_line.update_layout(title="每日准确率趋势", yaxis_title="准确率", yaxis_range=[0, 1])
            st.plotly_chart(fig_line, use_container_width=True)

    def _render_risk_alerts(self):
        """渲染风险预警标签页"""
        st.header("⚠️ 风险预警")

        # 获取最近的风险预警
        query = {
            "analysis_status": "success",
            "business_suggestions.risk_alert": {"$ne": None},
            "analysis_date": {"$gte": (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")},
        }

        risk_analyses = list(self.analysis_collection.find(query).sort("analysis_date", -1))

        if not risk_analyses:
            st.success("✅ 最近7天无风险预警")
            return

        # 按风险等级分组
        critical = [
            a
            for a in risk_analyses
            if a.get("business_suggestions", {}).get("risk_alert", {}).get("level") == "critical"
        ]
        warning = [
            a
            for a in risk_analyses
            if a.get("business_suggestions", {}).get("risk_alert", {}).get("level") == "warning"
        ]

        # 统计卡片
        col1, col2 = st.columns(2)

        with col1:
            st.metric(
                "🔴 严重风险", len(critical), delta=f"-{len(critical)}", delta_color="inverse"
            )

        with col2:
            st.metric("🟡 警告风险", len(warning), delta=f"-{len(warning)}", delta_color="inverse")

        # 严重风险列表
        if critical:
            st.subheader("🔴 严重风险预警")

            for a in critical:
                risk_alert = a.get("business_suggestions", {}).get("risk_alert", {})

                with st.expander(f"{a['symbol']} - {a['analysis_date']}"):
                    st.error(f"**{risk_alert.get('message')}**")
                    st.write(f"- 风险等级: {risk_alert.get('level')}")
                    st.write(f"- 当前持仓: {risk_alert.get('current_position', 0)}")
                    st.write(f"- 建议动作: {risk_alert.get('recommended_action')}")

                    intent = a.get("opponent_intent", {})
                    st.write(f"- 对手盘模式: {intent.get('pattern')} ({intent.get('stage')})")
                    st.write(f"- 置信度: {intent.get('confidence', 0):.1%}")

        # 警告风险列表
        if warning:
            st.subheader("🟡 警告风险")

            warning_data = []
            for a in warning:
                risk_alert = a.get("business_suggestions", {}).get("risk_alert", {})
                intent = a.get("opponent_intent", {})

                warning_data.append(
                    {
                        "股票": a["symbol"],
                        "日期": a["analysis_date"],
                        "风险消息": risk_alert.get("message", ""),
                        "模式": intent.get("pattern", ""),
                        "置信度": f"{intent.get('confidence', 0):.1%}",
                    }
                )

            if warning_data:
                df_warning = pd.DataFrame(warning_data)
                st.dataframe(df_warning, use_container_width=True)

    def _render_rule_weights(self):
        """渲染规则权重标签页"""
        st.header("🎲 规则权重配置")

        st.info("此页面用于展示和调整OpponentAnalyzer的规则权重")

        # 显示当前置信度阈值
        st.subheader("置信度阈值")

        from strategies.opponent_analyzer import (
            CONFIDENCE_THRESHOLD,
            CONFIDENCE_THRESHOLDS_BY_PATTERN,
        )

        col1, col2 = st.columns(2)

        with col1:
            st.metric("全局阈值", f"{CONFIDENCE_THRESHOLD:.1%}")

        with col2:
            st.write("**分模式阈值**")
            threshold_data = []
            for pattern, threshold in CONFIDENCE_THRESHOLDS_BY_PATTERN.items():
                threshold_data.append({"模式": pattern, "阈值": f"{threshold:.1%}"})

            df_thresholds = pd.DataFrame(threshold_data)
            st.dataframe(df_thresholds, use_container_width=True)

        # 选股权重规则
        st.subheader("选股权重规则")

        from share.contracts.opponent_analyzer_contract import STOCK_WEIGHT_RULES

        weight_data = []
        for (pattern, stage), weight in STOCK_WEIGHT_RULES.items():
            weight_data.append({"模式": pattern, "阶段": stage, "推荐权重": f"{weight:.1%}"})

        df_weights = pd.DataFrame(weight_data)
        st.dataframe(df_weights, use_container_width=True)

        # 仓位建议规则
        st.subheader("仓位建议规则")

        from share.contracts.opponent_analyzer_contract import POSITION_RULES

        position_data = []
        for (pattern, stage), (pos_range, timing) in POSITION_RULES.items():
            position_data.append(
                {"模式": pattern, "阶段": stage, "建议仓位": pos_range, "时机": timing}
            )

        df_positions = pd.DataFrame(position_data)
        st.dataframe(df_positions, use_container_width=True)


def show_opponent_analyzer_dashboard():
    """显示OpponentAnalyzer监控面板"""
    dashboard = OpponentAnalyzerDashboard()
    dashboard.render()


# Page Factory兼容的render函数
def render_opponent_analyzer_dashboard():
    """渲染OpponentAnalyzer监控面板（Page Factory入口）"""
    show_opponent_analyzer_dashboard()


if __name__ == "__main__":
    show_opponent_analyzer_dashboard()
