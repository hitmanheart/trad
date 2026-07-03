"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_interpretation_renderers.py
文件名：trading_plan_page_interpretation_renderers.py
文件职责：
- TradingPlanPage 的"解释性渲染"片段（仅 UI 展示），用于把证据转换成可读提示；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

from typing import Any, SupportsFloat, SupportsIndex

import pandas as pd
import streamlit as st


def _to_float_or_none(value: object) -> float | None:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _metric_text(value: object) -> str:
    if value is None:
        return "-"
    text = str(value).strip()
    return text if text else "-"


def _status_text(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "success": "成功",
        "ready": "就绪",
        "ok": "正常",
        "failed": "失败",
        "error": "异常",
        "missing": "缺失",
        "unknown": "未知",
    }
    return mapping.get(key, str(value or "-"))


def _render_market_env_interpretation(*, market_env: dict[str, Any]) -> None:
    """市场环境解读：把 facts-only 证据变成"人能看懂"的解释。

    约束：
    - 只展示落盘证据，不猜测，不写入任何 SSOT。
    - 重点解决"中性=缺数据？"这类误解。
    """
    st.markdown("#### 🧾 市场环境解读（证据 + 解释）")

    status = str(market_env.get("status") or "").strip().lower()
    if status != "success":
        reason = str(market_env.get("reason") or "").strip() or "未提供"
        st.caption(
            f"当前市场环境证据不可用：状态={_status_text(status)}；原因={reason}。"
            '这不是"中性/震荡"，而是"未知/失败"。'
        )
        return

    confidence = _to_float_or_none(market_env.get("confidence"))

    idx = str(market_env.get("index_symbol") or "").strip() or "-"
    rows = market_env.get("input_rows")
    try:
        rows_s = str(int(rows)) if rows is not None else "-"
    except (TypeError, ValueError, OverflowError):
        rows_s = "-"

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("模型置信度", f"{confidence:.0%}" if isinstance(confidence, float) else "-")
    c2.metric("市场环境状态", _metric_text(market_env.get("environment")))
    c3.metric("指数样本", idx)
    c4.metric("输入行数", rows_s)

    st.info(
        '解释：这里的"中性/震荡"表示\'趋势不明显\'，不是\'缺数据\'。'
        "置信度越低代表模型越不确定；它不等于赚钱概率。"
    )

    prob = market_env.get("probability_distribution")
    if isinstance(prob, dict) and prob:
        direction_top1 = str(market_env.get("probability_direction_top1") or "").strip()
        volatility_top1 = str(market_env.get("probability_volatility_top1") or "").strip()
        combined_state = str(market_env.get("probability_combined_state") or "").strip()
        combined_confidence = market_env.get("probability_combined_confidence")
        combined_margin = market_env.get("probability_combined_margin")
        if direction_top1 or volatility_top1 or combined_state:
            st.caption(
                "两轴读法："
                f"方向=`{direction_top1 or '-'}`，"
                f"波动=`{volatility_top1 or '-'}`，"
                f"组合=`{combined_state or '-'}`，"
                f"组合置信=`{combined_confidence if combined_confidence not in {None, ''} else '-'}`，"
                f"组合差距=`{combined_margin if combined_margin not in {None, ''} else '-'}`。"
                "五标签 Top1/Top2 只作历史兼容摘要，不再作为 MarketEnv 置信主语义。"
            )
        items: list[tuple[str, float]] = []
        try:
            for k, v in prob.items():
                key = str(k).strip().lower()
                if not key:
                    continue
                items.append((key, float(v)))
            items = sorted(items, key=lambda x: -x[1])[:5]
        except (TypeError, ValueError, OverflowError):
            items = []

        if items:
            env_map = {
                "bull_market": "牛市",
                "bear_market": "熊市",
                "trend_up": "上升趋势",
                "trend_down": "下降趋势",
                "range_bound": "震荡市",
                "high_volatility": "高波动",
                "low_volatility": "低波动",
                "neutral": "震荡（无明显趋势）",
                "unknown": "未知",
            }
            st.caption("环境概率（Top5）：用于表达'模型倾向'，不是赚钱概率；业务上优先按方向轴 + 波动轴阅读。")
            df = pd.DataFrame([{"环境": env_map.get(k, k), "概率": f"{v:.1%}"} for (k, v) in items])
            st.dataframe(df, use_container_width=True, hide_index=True)

    evidence = {
        "trade_date_min": market_env.get("input_trade_date_min"),
        "trade_date_max": market_env.get("input_trade_date_max"),
        "lookback_days": market_env.get("lookback_days"),
        "model_version": market_env.get("model_version"),
        "processing_time_ms": market_env.get("processing_time_ms"),
    }
    if any(v is not None for v in evidence.values()):
        with st.expander("查看证据字段（只读）", expanded=False):
            st.json(evidence)


def _render_local_market_data_preflight_interpretation(*, preflight: dict[str, Any]) -> None:
    """本地行情覆盖预检解读：把 facts-only 证据变成"人能看懂"的解释。

    约束：
    - 只展示落盘证据，不猜测，不写入任何 SSOT。
    - 重点解决"为什么计划生成失败/为什么数据看起来不够"这类运营问题。
    """
    st.markdown("#### 🧾 本地行情覆盖预检（证据 + 解释）")

    status = str(preflight.get("status") or "").strip().lower()
    reason = str(preflight.get("reason") or "").strip() or None
    as_of = str(preflight.get("as_of_date") or "").strip() or None

    if status in {"missing", "unknown"}:
        st.caption("当前计划未提供本地行情覆盖预检信息（可能是旧计划或未启用预检）。")
        return

    if status != "success":
        st.error(
            f"本地行情覆盖预检失败：状态={_status_text(status)}"
            + (f"；原因={reason}" if reason else "")
        )
        st.caption(
            "解释：这是为了保证计划/离线评估基于本地 SSOT 可回放。失败通常代表本地数据缺口过大，"
            "继续生成计划会产生误导性产物，因此链路选择 fail-fast。"
        )
    else:
        st.caption("状态：成功（本地 SSOT 覆盖满足计划生成/回放的最小要求；允许小幅可解释降级剔除）。")

    excluded_raw = preflight.get("excluded")
    excluded: dict[str, Any] = excluded_raw if isinstance(excluded_raw, dict) else {}
    pre_raw = preflight.get("preflight")
    pre: dict[str, Any] = pre_raw if isinstance(pre_raw, dict) else {}
    pfe_raw = preflight.get("preflight_error")
    pfe: dict[str, Any] = pfe_raw if isinstance(pfe_raw, dict) else {}

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("计划日期", as_of or "-")
    with c2:
        st.metric("候选检查数", _metric_text(preflight.get("candidate_symbols_checked")))
    with c3:
        st.metric(
            "剔除总数",
            _metric_text((excluded or {}).get("total")) if (excluded or {}).get("total") is not None else "-",
        )
    with c4:
        st.metric("缺文件", _metric_text(pre.get("missing_files")))

    c5, c6, c7, c8 = st.columns(4)
    with c5:
        st.metric("数据落后", _metric_text(pre.get("behind_count")))
    with c6:
        st.metric("短股", _metric_text(pre.get("insufficient_history")))
    with c7:
        st.metric("窗口起点", _metric_text(pre.get("window_start")))
    with c8:
        st.metric("窗口终点", _metric_text(pre.get("window_end_iso")))

    preview = (excluded or {}).get("preview")
    if isinstance(preview, list) and preview:
        st.caption("剔除标的预览（最多10只；facts-only）：")
        st.code(", ".join([str(x) for x in preview[:10]]))

    if status != "success" and pfe:
        with st.expander("查看失败证据（只读）", expanded=False):
            st.json(pfe)

    artifacts_raw = preflight.get("artifacts")
    artifacts: dict[str, Any] = artifacts_raw if isinstance(artifacts_raw, dict) else {}
    last_path = str(artifacts.get("last") or "").strip()
    if last_path:
        st.caption(f"预检 SSOT 落盘：`{last_path}`（失败也会写，便于排障）")

    st.info(
        "运营建议：如果你看到缺文件/数据落后/短股超阈值，优先用系统内置的数据初始化/补拉机制补齐，"
        "避免临时脚本脑裂下载；补齐后再重新跑 daily_workflow。"
    )
