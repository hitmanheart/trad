"""MetricTypeé©±å¨ææ å¯è§åç»ä»¶

ç¨äºæ°¢æ°ç³»ç»ææ å±ç¤ºï¼å®ç°MetricTypeææ ç»å±ç¤ºè¯ä¼°ç»æ
"""

from collections.abc import Mapping

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from share.contracts.evaluation_contracts import MetricType
from share.contracts.unified_evaluator_schema import PerformanceMetrics

MetricValueMap = Mapping[str, object]
MetricTypeMetrics = dict[MetricType, MetricValueMap]


def _metric_type_metrics(value: object) -> MetricTypeMetrics:
    if not isinstance(value, Mapping):
        return {}
    rows: MetricTypeMetrics = {}
    for metric_type, metric_values in value.items():
        if isinstance(metric_type, MetricType) and isinstance(metric_values, Mapping):
            rows[metric_type] = {str(key): item for key, item in metric_values.items()}
    return rows


class MetricTypeDisplay:
    """MetricTypeé©±å¨ææ æ¾ç¤ºç»ä»¶"""

    # MetricType æ¾ç¤ºåç§°åæç¤º
    METRIC_TYPE_INFO = {
        MetricType.RETURN: {
            "name": "æ¶çææ ",
            "icon": "ð",
            "color": "#4CAF50",
            "description": "è¯ä¼°èµäº§æ¶çè¡¨ç°",
        },
        MetricType.RISK: {
            "name": "é£é©ææ ",
            "icon": "â ï¸",
            "color": "#FF5722",
            "description": "è¡¡éèµäº§é£é©æ°´å¹³",
        },
        MetricType.EFFICIENCY: {
            "name": "æçææ ",
            "icon": "â¡",
            "color": "#2196F3",
            "description": "è¯ä¼°é£é©è°æ´æ¶ç",
        },
        MetricType.STABILITY: {
            "name": "ç¨³å®ææ ",
            "icon": "ð",
            "color": "#9C27B0",
            "description": "è¡¡éç­ç¥ç¨³å®æ§",
        },
        MetricType.BEHAVIORAL: {
            "name": "è¡ä¸ºææ ",
            "icon": "ð¤",
            "color": "#FF9800",
            "description": "åæäº¤æè¡ä¸ºç¹å¾",
        },
        MetricType.DRAWDOWN: {
            "name": "åæ¤ææ ",
            "icon": "ð",
            "color": "#F44336",
            "description": "è¯ä¼°åæ¤é£é©",
        },
        MetricType.CORRELATION: {
            "name": "ç¸å³ææ ",
            "icon": "ð",
            "color": "#607D8B",
            "description": "ä¸åºåçç¸å³æ§",
        },
        MetricType.TIMING: {
            "name": "æ¶æºææ ",
            "icon": "â°",
            "color": "#5D4037",
            "description": "æ¶æºææ¡è½åè¯ä¼°",
        },
        MetricType.DIVERSIFICATION: {
            "name": "å¤æ ·ææ ",
            "icon": "ð¨",
            "color": "#E64A19",
            "description": "æèµç»åå¤æ ·å",
        },
        MetricType.LIQUIDITY: {
            "name": "æµå¨ææ ",
            "icon": "ð§",
            "color": "#0288D1",
            "description": "æµå¨æ§é£é©",
        },
        MetricType.OVERALL: {
            "name": "ç»¼åææ ",
            "icon": "ð",
            "color": "#FFD700",
            "description": "æ»ä½è¯ä¼°å¾å",
        },
    }

    @classmethod
    def render_categorized_metrics(
        cls,
        metrics: PerformanceMetrics,
        title: str = "ð ææ æ¦è§",
        show_charts: bool = True,
        categories_filter: list[MetricType] | None = None,
    ) -> None:
        """æ¸²æMetricTypeåç±»ææ 

        Args:
            metrics: ææ å®ä¾
            title: æ é¢
            show_charts: æ¯å¦æ¾ç¤ºå¾è¡¨
            categories_filter: è¿æ»¤æå®MetricTypeç±»å«

        """
        st.subheader(title)

        # æååç±»æ°æ®
        categorized_data = _metric_type_metrics(metrics.to_categorized_dict(serialize_keys=False))
        category_scores = metrics.aggregate_by_metric_type()
        category_summary: dict[MetricType, MetricValueMap] = {}

        # åºç¨è¿æ»¤å¨
        if categories_filter:
            categorized_data = {k: v for k, v in categorized_data.items() if k in categories_filter}
            category_scores = {k: v for k, v in category_scores.items() if k in categories_filter}

        # ä¿®æ­£ç±»å«æè¦
        for metric_type in categorized_data:
            # k å¯è½æ¯MetricType æstr
            if isinstance(metric_type, MetricType):
                category_summary[metric_type] = {
                    "count": len(categorized_data[metric_type]),
                    "avg_score": (
                        category_scores.get(metric_type, 0.0)
                        / max(len(categorized_data[metric_type]), 1)
                    ),
                }

        # æ¾ç¤ºåç±»å¡ç
        cls._render_category_cards(category_scores, category_summary)

        # æ¾ç¤ºè¯¦ç»ææ 
        cls._render_detailed_metrics(categorized_data)

        # æ¾ç¤ºå¾è¡¨
        if show_charts:
            cls._render_charts(category_scores)

    @classmethod
    def _render_category_cards(
        cls,
        category_scores: dict[MetricType, float],
        category_summary: Mapping[MetricType, MetricValueMap],
    ) -> None:
        """æ¸²æåç±»å¡çæ¦è§"""
        # è®¡ç®éè¦çåæ°
        n_categories = len(category_scores)
        n_cols = min(4, n_categories)  # æå¤4å

        if n_categories == 0:
            st.info("ææ ææ æ°æ®")
            return

        # åå»ºè¡æ¥å®¹çº³åç±»
        rows_needed = (n_categories + n_cols - 1) // n_cols

        categories = list(category_scores.items())
        for row in range(rows_needed):
            cols = st.columns(n_cols)
            for col_idx in range(n_cols):
                category_idx = row * n_cols + col_idx
                if category_idx < len(categories):
                    metric_type, score = categories[category_idx]
                    summary = category_summary.get(metric_type, {})
                    with cols[col_idx]:
                        cls._render_single_category_card(metric_type, score, summary)

    @classmethod
    def _render_single_category_card(
        cls,
        metric_type: MetricType,
        score: float,
        summary: MetricValueMap,
    ) -> None:
        """æ¸²æåä¸ªåç±»å¡ç"""
        info = cls.METRIC_TYPE_INFO.get(metric_type, {})

        # å¡çå®¹å¨
        with st.container():
            # ä½¿ç¨èªå®ä¹æ ·å¼
            st.markdown(
                f"""
                <div style="
                    border: 2px solid {info.get("color", "#888888")};
                    border-radius: 10px;
                    padding: 15px;
                    margin: 10px 0;
                    background: linear-gradient(
                        135deg,
                        {info.get("color", "#888888")}20,
                        transparent
                    );
                ">
                    <div style="text-align: center;">
                        <div style="font-size: 2em; margin-bottom: 5px;">
                            {info.get("icon", "ð")}
                        </div>
                        <div style="font-weight: bold; font-size: 1.1em; margin-bottom: 5px;">
                            {info.get("name", metric_type.value)}
                        </div>
                        <div style="
                            font-size: 1.5em;
                            font-weight: bold;
                            color: {info.get("color", "#888888")};
                        ">
                            {score:.3f}
                        </div>
                        <div style="font-size: 0.8em; color: #666; margin-top: 5px;">
                            {info.get("description", "")}
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # æ¾ç¤ºæ±æ»ä¿¡æ¯
            if summary:
                with st.expander(f"è¯¦ç»ä¿¡æ¯ - {info.get('name', metric_type.value)}"):
                    for key, value in summary.items():
                        if isinstance(value, (int, float)):
                            st.metric(key, f"{value:.4f}")
                        else:
                            st.text(f"{key}: {value}")

    @classmethod
    def _render_detailed_metrics(cls, categorized_data: Mapping[MetricType, MetricValueMap]) -> None:
        """æ¸²æè¯¦ç»ææ """
        if not categorized_data:
            return

        st.subheader("ð è¯¦ç»ææ ")

        # åå»ºéé¡¹å¡ï¼æ¯ä¸ªMetricTypeä¸ä¸ª
        if len(categorized_data) > 1:
            tabs = st.tabs(
                [cls.METRIC_TYPE_INFO.get(mt, {}).get("name", mt.value) for mt in categorized_data]
            )

            for i, (metric_type, metrics_data) in enumerate(categorized_data.items()):
                with tabs[i]:
                    cls._render_metrics_table(metrics_data, metric_type)
        else:
            # åªæä¸ä¸ªç±»å«æ¶ç´æ¥æ¾ç¤º
            metric_type, metrics_data = next(iter(categorized_data.items()))
            cls._render_metrics_table(metrics_data, metric_type)

    @classmethod
    def _render_metrics_table(cls, metrics_data: MetricValueMap, metric_type: MetricType) -> None:
        """æ¸²æææ è¡¨æ ¼"""
        if not metrics_data:
            st.info(f"ææ  {metric_type.value} ç±»å«è¯¦ç»ææ ")
            return

        # è½¬æ¢ä¸ºDataFrameä»¥ä¾¿å±ç¤º
        df_data = []
        for metric_name, metric_value in metrics_data.items():
            df_data.append(
                {
                    "ææ åç§°": metric_name,
                    "ææ å¼": (
                        f"{metric_value:.6f}"
                        if isinstance(metric_value, float)
                        else str(metric_value)
                        if metric_value is not None
                        else "N/A"
                    ),
                    "ç±»å«": metric_type.value,
                }
            )

        if df_data:
            df = pd.DataFrame(df_data)
            st.dataframe(df, use_container_width=True)
        else:
            st.info("ææ å¯æ¾ç¤ºçææ æ°æ®")

    @classmethod
    def _render_charts(cls, category_scores: dict[MetricType, float]) -> None:
        """æ¸²æææ å¾è¡¨"""
        if not category_scores:
            return

        st.subheader("ð ææ å¾è¡¨")

        # åå»ºä¸¤åå¸å±
        col1, col2 = st.columns(2)

        with col1:
            # åç±»å¾åæ±ç¶å¾
            cls._render_category_scores_chart(category_scores)

        with col2:
            # åç±»å¾åé·è¾¾å¾
            cls._render_category_radar_chart(category_scores)

    @classmethod
    def _render_category_scores_chart(cls, category_scores: dict[MetricType, float]) -> None:
        """æ¸²æåç±»å¾åæ±ç¶å¾"""
        try:
            # åå¤æ°æ®
            chart_data = []
            for metric_type, score in category_scores.items():
                info = cls.METRIC_TYPE_INFO.get(metric_type, {})
                chart_data.append(
                    {
                        "ç±»å«": info.get("name", metric_type.value),
                        "å¾å": score,
                        "é¢è²": info.get("color", "#888888"),
                    }
                )

            if not chart_data:
                st.info("ææ å¾è¡¨æ°æ®")
                return

            df = pd.DataFrame(chart_data)

            # åå»ºæ±ç¶å¾
            fig = px.bar(
                df,
                x="ç±»å«",
                y="å¾å",
                title="ð åç±»å¾åå¯¹æ¯",
                color="å¾å",
                color_continuous_scale="viridis",
            )
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)

        except (KeyError, TypeError, ValueError) as e:
            st.error(f"æ¸²æåç±»å¾åå¾è¡¨å¤±è´¥: {e}")

    @classmethod
    def _render_category_radar_chart(cls, category_scores: dict[MetricType, float]) -> None:
        """æ¸²æåç±»å¾åé·è¾¾å¾"""
        try:
            if len(category_scores) < 3:
                st.info("éè¦è³å°3ä¸ªææ ç±»å«æè½ç»å¶é·è¾¾å¾")
                return

            # åå¤é·è¾¾å¾æ°æ®
            categories = []
            values = []

            for metric_type, score in category_scores.items():
                info = cls.METRIC_TYPE_INFO.get(metric_type, {})
                categories.append(info.get("name", metric_type.value))
                values.append(score)

            # é­åé·è¾¾å¾
            categories.append(categories[0])
            values.append(values[0])

            # åå»ºé·è¾¾å¾
            fig = go.Figure()

            fig.add_trace(
                go.Scatterpolar(
                    r=values,
                    theta=categories,
                    fill="toself",
                    name="ææ å¾å",
                    line_color="rgb(1,90,200)",
                    fillcolor="rgba(1,90,200,0.25)",
                )
            )

            fig.update_layout(
                polar=dict(
                    radialaxis=dict(
                        visible=True,
                        range=[0, max(values[:-1]) * 1.1] if values[:-1] else [0, 1],
                    )
                ),
                title="ð¯ ææ é·è¾¾å¾",
                showlegend=True,
            )

            st.plotly_chart(fig, use_container_width=True)

        except (KeyError, TypeError, ValueError) as e:
            st.error(f"æ¸²æé·è¾¾å¾å¤±è´¥: {e}")

    @staticmethod
    def _hex_to_rgb(hex_color: str) -> str:
        """å°åå­è¿å¶é¢è²è½¬æ¢ä¸ºRGBå­ç¬¦ä¸²"""
        try:
            hex_color = hex_color.lstrip("#")
            rgb = tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
            return f"{rgb[0]}, {rgb[1]}, {rgb[2]}"
        except (ValueError, IndexError):
            return "136, 136, 136"  # é»è®¤ç°è²

    @classmethod
    def render_strategy_comparison(
        cls,
        metrics_list: list[PerformanceMetrics],
        labels: list[str],
        title: str = "ð ç­ç¥ææ å¯¹æ¯",
    ) -> None:
        """æ¸²æå¤ä¸ªç­ç¥ææ å¯¹æ¯

        Args:
            metrics_list: ææ åè¡¨
            labels: ç­ç¥æ ç­¾
            title: æ é¢

        """
        if len(metrics_list) != len(labels):
            st.error("ææ åè¡¨ä¸æ ç­¾åè¡¨é¿åº¦ä¸å¹é")
            return

        st.subheader(title)

        # æ¶éåç­ç¥çåç±»å¾å
        comparison_data = []
        for i, metrics in enumerate(metrics_list):
            label = labels[i]
            category_scores = metrics.aggregate_by_metric_type()
            for metric_type, score in category_scores.items():
                info = cls.METRIC_TYPE_INFO.get(metric_type, {})
                comparison_data.append(
                    {
                        "ç­ç¥": label,
                        "ææ ç±»å«": info.get("name", metric_type.value),
                        "å¾å": score,
                    }
                )

        if not comparison_data:
            st.warning("ææ å¯¹æ¯æ°æ®")
            return

        df = pd.DataFrame(comparison_data)

        # åå»ºå¯¹æ¯å¾è¡¨
        col1, col2 = st.columns(2)

        with col1:
            # åç»æ±ç¶å¾
            fig_bar = px.bar(
                df,
                x="ææ ç±»å«",
                y="å¾å",
                color="ç­ç¥",
                title="ð ç­ç¥å¯¹æ¯ - æ±ç¶å¾",
                barmode="group",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

        with col2:
            # çº¿å¾å¯¹æ¯
            fig_line = px.line(
                df,
                x="ææ ç±»å«",
                y="å¾å",
                color="ç­ç¥",
                title="ð ç­ç¥å¯¹æ¯ - è¶å¿å¾",
                markers=True,
            )
            st.plotly_chart(fig_line, use_container_width=True)
