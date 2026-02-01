"""交易计划页面

提供次日操作计划的生成和展示功能。

功能:
- 日期选择
- 持仓信息手动输入
- 触发/展示 production 落盘计划
- 计划生成统一走 TradingPlanGenerationService (canonical)
- 展示市场环境、资金状况、操作建议
- 导出计划为文本/CSV

@author: Claude Code
@date: 2025-10-18
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from share.types import TradingActionType
from zui.base import ZBasePage

logger = logging.getLogger(__name__)

_EXPECTED_TRADER_TYPES: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_latest_stock_selection_snapshot() -> dict[str, Any] | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    root = Path("runtime_data") / "stock_selection_history"
    if not root.exists():
        return None
    files = sorted([p for p in root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    if not files:
        return None
    latest = files[-1]
    obj = _try_read_json_dict(latest)
    if obj is not None:
        obj["_snapshot_path"] = str(latest.as_posix())
    return obj


def _load_trade_gate_pre_execution_snapshot() -> dict[str, Any] | None:
    """Read latest TradeGate pre-execution snapshot (facts-only)."""
    path = Path("runtime_data") / "trade_gate_pre_execution.json"
    obj = _try_read_json_dict(path)
    if obj is not None:
        obj["_snapshot_path"] = str(path.as_posix())
    return obj


def _market_env_display_from_diagnostics(diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    """将 diagnostics.market_env（SSOT证据）转换为交易计划页的展示口径。

    关键语义：
    - neutral = “震荡/无明显趋势”，不是“没数据”
    - 缺数据/未接入/异常：用 status!=success + reason 表达，并展示为“未知”
    """
    d = diagnostics or {}
    me_raw = d.get("market_env")
    me: dict[str, Any] = me_raw if isinstance(me_raw, dict) else {}

    status = str(me.get("status") or "").strip().lower()
    if status != "success":
        reason = str(me.get("reason") or "").strip()
        return {
            "environment": "未知",
            "volatility": "未知",
            "trend": "未知",
            "status": status or "unknown",
            "reason": reason or None,
            "warnings": me.get("warnings") if isinstance(me.get("warnings"), list) else None,
            "input_rows": me.get("input_rows"),
            "input_trade_date_min": me.get("input_trade_date_min"),
            "input_trade_date_max": me.get("input_trade_date_max"),
            "source": "diagnostics.market_env",
        }

    env_key = str(me.get("environment") or "").strip().lower()
    vol_key = str(me.get("volatility_state") or "").strip().lower()
    trend_key = str(me.get("trend_direction") or "").strip().lower()

    env_map = {
        "bull_market": "牛市",
        "bear_market": "熊市",
        "trend_up": "上升趋势",
        "trend_down": "下降趋势",
        "range_bound": "震荡市",
        "sideways": "震荡市",
        "high_volatility": "高波动",
        "high_vol": "高波动",
        "low_volatility": "低波动",
        "low_vol": "低波动",
        # neutral 是合法市场状态：表示“震荡/无明显趋势”，不是“缺数据/未接入”。
        "neutral": "震荡（无明显趋势）",
    }
    vol_map = {
        "high": "高",
        "medium": "中等",
        "low": "低",
        "unknown": "未知",
    }
    trend_map = {
        "upward": "向上",
        "downward": "向下",
        "sideways": "横盘/无明显趋势",
        "unknown": "未知",
    }

    # 兜底：保留原始 key，避免 UI 静默“看起来像真的”。
    env_label = env_map.get(env_key, f"未知({env_key})" if env_key else "未知")
    vol_label = vol_map.get(vol_key, "未知")
    trend_label = trend_map.get(trend_key, f"未知({trend_key})" if trend_key else "未知")

    confidence = None
    try:
        confidence = float(me.get("confidence")) if me.get("confidence") is not None else None
    except Exception:
        confidence = None

    prob = me.get("probability_distribution")
    prob_norm: dict[str, float] | None = None
    if isinstance(prob, dict) and prob:
        out_prob: dict[str, float] = {}
        for k, v in prob.items():
            key = str(k).strip().lower()
            if not key:
                continue
            try:
                fv = float(v)
            except Exception:
                continue
            if fv < 0.0:
                continue
            out_prob[key] = float(fv)
        if out_prob:
            prob_norm = out_prob

    return {
        "environment": env_label,
        "volatility": vol_label,
        "trend": trend_label,
        "status": "success",
        "reason": None,
        "confidence": confidence,
        "probability_distribution": prob_norm,
        "as_of_date": me.get("as_of_date"),
        "index_symbol": me.get("index_symbol"),
        "model_version": me.get("model_version"),
        "processing_time_ms": me.get("processing_time_ms"),
        "lookback_days": me.get("lookback_days"),
        "start_date": me.get("start_date"),
        "end_date": me.get("end_date"),
        "risk_level": me.get("risk_level"),
        "warnings": me.get("warnings") if isinstance(me.get("warnings"), list) else None,
        "input_rows": me.get("input_rows"),
        "input_trade_date_min": me.get("input_trade_date_min"),
        "input_trade_date_max": me.get("input_trade_date_max"),
        "source": "diagnostics.market_env",
    }


def _render_market_env_interpretation(*, market_env: dict[str, Any]) -> None:
    """市场环境解读：把 facts-only 证据变成“人能看懂”的解释。

    约束：
    - 只展示落盘证据，不猜测，不写入任何 SSOT。
    - 重点解决“中性=缺数据？”这类误解。
    """
    st.markdown("#### 🧾 市场环境解读（证据 + 解释）")

    status = str(market_env.get("status") or "").strip().lower()
    if status != "success":
        reason = str(market_env.get("reason") or "").strip() or "未提供"
        st.caption(
            f"当前市场环境证据不可用：status={status}；reason={reason}。"
            "这不是“中性/震荡”，而是“未知/失败”。"
        )
        return

    confidence = None
    try:
        confidence = float(market_env.get("confidence")) if market_env.get("confidence") is not None else None
    except Exception:
        confidence = None

    risk_key = str(market_env.get("risk_level") or "").strip().lower()
    risk_map = {"low": "低", "medium": "中", "high": "高"}
    risk_label = risk_map.get(risk_key, f"未知({risk_key})" if risk_key else "未知")

    idx = str(market_env.get("index_symbol") or "").strip() or "N/A"
    rows = market_env.get("input_rows")
    try:
        rows_s = str(int(rows)) if rows is not None else "N/A"
    except Exception:
        rows_s = "N/A"

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("模型置信度", f"{confidence:.0%}" if isinstance(confidence, float) else "N/A")
    c2.metric("风险等级(用于控仓)", risk_label)
    c3.metric("指数样本", idx)
    c4.metric("输入行数", rows_s)

    st.info(
        "解释：这里的“中性/震荡”表示‘趋势不明显’，不是‘缺数据’。"
        "置信度越低代表模型越不确定；它不等于赚钱概率。"
    )

    prob = market_env.get("probability_distribution")
    if isinstance(prob, dict) and prob:
        items: list[tuple[str, float]] = []
        try:
            for k, v in prob.items():
                key = str(k).strip().lower()
                if not key:
                    continue
                items.append((key, float(v)))
            items = sorted(items, key=lambda x: -x[1])[:5]
        except Exception:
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
            st.caption("环境概率（Top5）：用于表达‘模型倾向’，不是赚钱概率。")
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


def _trading_policy_display_from_diagnostics(diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    """将 diagnostics.trading_policy（facts-only）转换为交易计划页的展示口径。"""
    d = diagnostics or {}
    raw = d.get("trading_policy")
    pol: dict[str, Any] = raw if isinstance(raw, dict) else {}
    status = str(pol.get("status") or "").strip().lower()
    if not pol:
        # Backward-compat: old plans may not embed trading_policy. For display only,
        # derive deterministically from market_env + config to avoid operator confusion.
        me = d.get("market_env") if isinstance(d.get("market_env"), dict) else {}
        if str(me.get("status") or "").strip().lower() == "success":
            try:
                from zservices.trading.trading_policy_service import derive_policy_params

                params, _diag, _cfg = derive_policy_params(market_env_evidence=dict(me))
                rl = str(params.risk_level)
                rl_map = {
                    "low": "低风险（偏进攻/可更高仓位）",
                    "medium": "中风险（平衡）",
                    "high": "高风险（偏防守/可轻仓甚至空仓）",
                }
                return {
                    "status": "success",
                    "policy_version": str(params.policy_version),
                    "risk_level": rl_map.get(rl, f"未知({rl})" if rl else "未知"),
                    "risk_level_raw": rl or "unknown",
                    "target_cash_ratio": float(params.target_cash_ratio),
                    "max_daily_turnover_buy": float(params.max_daily_turnover_buy),
                    "max_daily_turnover_sell": float(params.max_daily_turnover_sell),
                    "entry_delta_score": float(params.entry_delta_score),
                    "take_profit_ladder": list(params.take_profit_ladder),
                    "source": "derived_from_market_env+config(system/trading_policy_config.json)",
                    "facts_only": True,
                }
            except Exception:
                return {"status": "missing", "source": "diagnostics.trading_policy"}
        return {"status": "missing", "source": "diagnostics.trading_policy"}
    if status and status != "success":
        return {
            "status": status,
            "policy_version": pol.get("policy_version"),
            "risk_level": pol.get("risk_level"),
            "budgets": pol.get("budgets"),
            "thresholds": pol.get("thresholds"),
            "source": "diagnostics.trading_policy",
        }

    rl = str(pol.get("risk_level") or "").strip().lower() or "unknown"
    rl_map = {
        "low": "低风险（偏进攻/可更高仓位）",
        "medium": "中风险（平衡）",
        "high": "高风险（偏防守/可轻仓甚至空仓）",
        "unknown": "未知",
    }
    budgets = pol.get("budgets") if isinstance(pol.get("budgets"), dict) else {}
    thresholds = pol.get("thresholds") if isinstance(pol.get("thresholds"), dict) else {}
    return {
        "status": "success",
        "policy_version": pol.get("policy_version"),
        "risk_level": rl_map.get(rl, f"未知({rl})" if rl else "未知"),
        "risk_level_raw": rl,
        "target_cash_ratio": budgets.get("target_cash_ratio"),
        "max_daily_turnover_buy": budgets.get("max_daily_turnover_buy"),
        "max_daily_turnover_sell": budgets.get("max_daily_turnover_sell"),
        "entry_delta_score": (thresholds.get("entry_delta_score") if isinstance(thresholds, dict) else None),
        "take_profit_ladder": thresholds.get("take_profit_ladder"),
        "source": "diagnostics.trading_policy",
    }


def _local_market_data_preflight_display_from_diagnostics(diagnostics: dict[str, Any] | None) -> dict[str, Any]:
    """将 diagnostics.local_market_data_preflight（facts-only）转换为交易计划页展示口径。

    关键语义（赚钱语义的底座）：
    - 这是“本地 SSOT 覆盖预检”，用于保证计划生成/离线评估可回放、可解释；不触发任何下载。
    - status=error 通常意味着：本地数据缺口过大（缺文件/落后/短股超阈值）→ 计划生成链路应 fail-fast。
    """
    d = diagnostics or {}
    raw = d.get("local_market_data_preflight")
    pf: dict[str, Any] = raw if isinstance(raw, dict) else {}
    artifacts_raw = d.get("local_market_data_preflight_artifacts")
    artifacts: dict[str, Any] = artifacts_raw if isinstance(artifacts_raw, dict) else {}

    if not pf:
        return {
            "status": "missing",
            "reason": None,
            "as_of_date": None,
            "candidate_symbols_checked": None,
            "excluded": None,
            "preflight": None,
            "preflight_error": None,
            "artifacts": dict(artifacts),
            "source": "diagnostics.local_market_data_preflight",
        }

    status = str(pf.get("status") or "").strip().lower() or "unknown"
    pre_obj = pf.get("preflight")
    pre: dict[str, Any] | None = dict(pre_obj) if isinstance(pre_obj, dict) else None
    pfe_obj = pf.get("preflight_error")
    pfe: dict[str, Any] | None = dict(pfe_obj) if isinstance(pfe_obj, dict) else None

    return {
        "status": status,
        "reason": pf.get("reason"),
        "as_of_date": pf.get("as_of_date"),
        "candidate_symbols_checked": pf.get("candidate_symbols_checked"),
        "excluded": pf.get("excluded") if isinstance(pf.get("excluded"), dict) else None,
        "preflight": pre,
        "preflight_error": pfe,
        "artifacts": dict(artifacts),
        "source": "diagnostics.local_market_data_preflight",
    }


def _render_local_market_data_preflight_interpretation(*, preflight: dict[str, Any]) -> None:
    """本地行情覆盖预检解读：把 facts-only 证据变成“人能看懂”的解释。

    约束：
    - 只展示落盘证据，不猜测，不写入任何 SSOT。
    - 重点解决“为什么计划生成失败/为什么数据看起来不够”这类运营问题。
    """
    st.markdown("#### 🧾 本地行情覆盖预检（证据 + 解释）")

    status = str(preflight.get("status") or "").strip().lower()
    reason = str(preflight.get("reason") or "").strip() or None
    as_of = str(preflight.get("as_of_date") or "").strip() or None

    if status in {"missing", "unknown"}:
        st.caption("当前计划未提供本地行情覆盖预检信息（可能是旧计划或未启用预检）。")
        return

    if status != "success":
        st.error(f"本地行情覆盖预检失败：status={status}" + (f"；reason={reason}" if reason else ""))
        st.caption(
            "解释：这是为了保证计划/离线评估基于本地 SSOT 可回放。失败通常代表本地数据缺口过大，"
            "继续生成计划会产生误导性产物，因此链路选择 fail-fast。"
        )
    else:
        st.caption("状态：success（本地 SSOT 覆盖满足计划生成/回放的最小要求；允许小幅可解释降级剔除）。")

    excluded = preflight.get("excluded") if isinstance(preflight.get("excluded"), dict) else {}
    pre = preflight.get("preflight") if isinstance(preflight.get("preflight"), dict) else {}
    pfe = preflight.get("preflight_error") if isinstance(preflight.get("preflight_error"), dict) else {}

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("as_of_date", as_of or "N/A")
    with c2:
        st.metric("候选检查数", str(preflight.get("candidate_symbols_checked") or "N/A"))
    with c3:
        st.metric("剔除(总)", str((excluded or {}).get("total") or 0))
    with c4:
        st.metric("缺文件", str(pre.get("missing_files") or 0))

    c5, c6, c7, c8 = st.columns(4)
    with c5:
        st.metric("数据落后", str(pre.get("behind_count") or 0))
    with c6:
        st.metric("短股", str(pre.get("insufficient_history") or 0))
    with c7:
        st.metric("窗口起点", str(pre.get("window_start") or "N/A"))
    with c8:
        st.metric("窗口终点", str(pre.get("window_end_iso") or "N/A"))

    preview = (excluded or {}).get("preview")
    if isinstance(preview, list) and preview:
        st.caption("剔除标的预览（最多10只；facts-only）：")
        st.code(", ".join([str(x) for x in preview[:10]]))

    if status != "success" and pfe:
        with st.expander("查看失败证据（只读）", expanded=False):
            st.json(pfe)

    artifacts = preflight.get("artifacts") if isinstance(preflight.get("artifacts"), dict) else {}
    last_path = str(artifacts.get("last") or "").strip()
    if last_path:
        st.caption(f"预检 SSOT 落盘：`{last_path}`（失败也会写，便于排障）")

    st.info(
        "运营建议：如果你看到缺文件/数据落后/短股超阈值，优先用系统内置的数据初始化/补拉机制补齐，"
        "避免临时脚本脑裂下载；补齐后再重新跑 daily_workflow。"
    )


def _build_view_plan_from_raw_plan(
    *,
    as_of_date: str,
    raw_plan: dict[str, Any],
    plan_path: str | None,
) -> dict[str, Any]:
    """将 production 落盘计划(trading_plan_default.json)包装成 UI 展示模型。"""
    diagnostics = raw_plan.get("diagnostics") if isinstance(raw_plan.get("diagnostics"), dict) else {}
    return {
        "date": str(as_of_date),
        # UI 展示用时间戳（不代表 SSOT 字段）；真实生成元信息在 _source.plan_metadata。
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "market_env": _market_env_display_from_diagnostics(diagnostics),
        "trading_policy": _trading_policy_display_from_diagnostics(diagnostics),
        "local_market_data_preflight": _local_market_data_preflight_display_from_diagnostics(diagnostics),
        "portfolio": {},
        "trading_plan": raw_plan.get("trading_plan") or {},
        "signals": raw_plan.get("signals") or [],
        "diagnostics": diagnostics,
        "_source": {
            "plan_path": str(plan_path or ""),
            "plan_metadata": raw_plan.get("plan_metadata") or {},
        },
    }


class TradingPlanPage(ZBasePage):
    """交易计划页面

    展示次日操作计划,包含:
    - 市场环境判断
    - 当前持仓和资金状况
    - 具体操作建议(清仓/减仓/增仓/新建仓)
    - 止盈止损点位
    - 操作理由和风险提示
    """

    def __init__(self):
        """初始化交易计划页面"""
        super().__init__(page_name="trading_plan", title="📋 次日操作计划")

        # 延迟初始化服务
        self._services_initialized = False
        self._market_env_judge = None

    def _init_services(self):
        """延迟初始化服务

        使用ServiceLocator获取所需服务。
        如果服务不可用,使用降级策略。
        """
        if self._services_initialized:
            return

        try:
            from zinfra.di.service_locator import get_service_locator

            sl = get_service_locator()

            # Resolve optional services for display-only purposes.
            self._market_env_judge = sl.try_get("market_env_judge")

            self._services_initialized = True

            logger.info(
                "services initialized: "
                f"MarketEnvJudge={'yes' if self._market_env_judge else 'no'}, "
                f"TradingPlanGenerationService={'yes' if self._check_services_availability() else 'no'}"
            )

        except Exception as e:
            logger.error(f"服务初始化失败: {e}", exc_info=True)
            self._services_initialized = True  # 标记为已初始化,避免重复尝试

    def render_content(self):
        """渲染页面主体"""
        # 初始化服务
        self._init_services()

        # 页面标题由 BasePage.render() 自动添加
        st.markdown("---")

        # Tab选择
        tab1, tab2 = st.tabs(["📝 生成新计划", "📚 历史计划"])

        with tab1:
            self._render_new_plan_tab()

        with tab2:
            self._render_history_tab()

    def _render_new_plan_tab(self):
        """渲染生成新计划的tab"""

        # 页面说明
        with st.expander("📖 使用说明", expanded=False):
            st.markdown("""
            ### 功能说明

            本页面用于生成**次日操作计划**,帮助您:
            1. 了解当前市场环境
            2. 查看持仓和资金状况
            3. 获取具体操作建议(清仓/减仓/增仓/新建仓)
            4. 查看止盈止损点位和操作理由

            ### 使用流程

            1. **选择计划日期** - 默认为次日
            2. **输入持仓信息** - 初始资金和当前持仓
            3. **生成操作计划** - 点击按钮自动分析
            4. **查看建议** - 浏览操作详情
            5. **导出计划** - 可选导出为文本或CSV

            ### 注意事项

            - 操作建议仅供参考,不构成投资建议
            - 请结合实际情况谨慎决策
            - 止盈止损是AI基于历史数据分析得出,并非固定百分比
            """)

        # 日期选择
        col1, col2 = st.columns([2, 3])

        with col1:
            # 生产口径：计划生成以“最新选股快照（stock_selection_history）”的日期为准。
            # 避免 UI 手工指定未来日期导致 reports/trader_plans 目录出现“未来 as_of_date”，
            # 从而污染离线评估的 window_end / SSOT 证据链。
            latest_snapshot = _load_latest_stock_selection_snapshot() or {}
            default_plan_date = datetime.now().date()
            try:
                sp = str(latest_snapshot.get("_snapshot_path") or "").strip()
                name = Path(sp).name if sp else ""
                if len(name) >= 10:
                    default_plan_date = date.fromisoformat(name[:10])
            except Exception:
                default_plan_date = datetime.now().date()

            plan_date = st.date_input(
                "📅 as_of_date（最新快照）",
                value=default_plan_date,
                help=(
                    "生产口径：计划生成以最新 stock_selection 快照日期为准；"
                    "UI 不建议手工指定未来日期（避免污染 reports/trader_plans 的评估窗口）。"
                ),
                disabled=True,
            )

        with col2:
            st.info(f"当前时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        st.markdown("---")

        # Paper lane 状态（只读事实）：帮助解释“为何资金/参数会变化”以及是否存在 AutoGen 晋升覆盖。
        with st.expander("🧬 Paper lane 状态（只读事实）", expanded=False):
            pae = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
            pap = _try_read_json_dict(Path("runtime_data") / "paper_active" / "paper_autogen_promotion_last.json") or {}
            pov = _try_read_json_dict(Path("runtime_data") / "paper_active" / "trader_model_overrides.json") or {}

            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("paper_auto_evolution", str(pae.get("status") or "N/A"))
                if pae.get("window_end"):
                    st.caption(f"window_end: `{pae.get('window_end')}`")
            with c2:
                st.metric("paper_autogen_promotion", str(pap.get("decision") or "N/A"))
                if pap.get("reason"):
                    st.caption(f"reason: `{pap.get('reason')}`")
            with c3:
                enabled = bool(pov.get("enabled")) if isinstance(pov, dict) else False
                st.metric("paper overrides", "启用" if enabled else "未启用")
                ov = pov.get("overrides") if isinstance(pov.get("overrides"), dict) else {}
                if enabled and ov:
                    st.caption("trader覆盖: " + "、".join(sorted([str(k) for k in ov.keys()])))

            st.caption(
                "说明：paper lane 的自动演进/晋升只影响 runtime_data/paper_active/；"
                "不改写 git 跟踪配置，也不影响生产 enforce。"
            )

        # 每日工作流选股落盘（只读事实）：展示最近一次“按 trader 的选股结果摘要”
        self._render_latest_stock_selection_summary()

        with st.expander("🧾 TradeGate（执行前门禁）摘要", expanded=False):
            self._render_trade_gate_pre_execution_summary()

        # 大盘/市场环境状态（真实数据优先）
        self._render_market_overview_panel()

        # 持仓信息输入
        st.subheader("💰 资金与持仓信息")
        portfolio = self._render_portfolio_input()

        st.markdown("---")

        # 生成计划按钮
        col1, col2, col3 = st.columns([1, 2, 1])

        with col2:
            generate_button = st.button(
                "🔄 生成操作计划",
                type="primary",
                use_container_width=True,
                help="点击生成次日操作计划",
            )

        # 生成并显示计划
        if generate_button:
            self._generate_and_display_plan(plan_date, portfolio)

        # 显示历史计划(如果session中有)
        elif "current_plan" in st.session_state:
            st.markdown("---")
            st.subheader("📊 当前计划")
            self._render_plan(st.session_state["current_plan"])

    def _render_portfolio_input(self) -> dict[str, Any]:
        """展示/管理账户资金 SSOT（PaperTrading 模拟盘）。

        关键语义（长期方案，避免“100000 假资金”误导）：
        - 计划生成的资金/持仓以 SSOT 为准：paper_trading_last.json -> accounting/account_snapshot_*.json
        - UI 不再提供“手填总资产/现金/持仓明细”的入口；只允许通过“出入金事件/初始化重置”改变 SSOT。
        """
        from zoneinfo import ZoneInfo

        st.caption(
            "说明：本区展示并管理模拟盘资金 SSOT；它会驱动次日计划的仓位/金额（不再固定 100000）。"
        )

        # Best-effort infer current as_of_date from latest stock_selection snapshot filename.
        inferred_as_of_date = datetime.now().date().isoformat()
        try:
            latest_snapshot = _load_latest_stock_selection_snapshot() or {}
            sp = str(latest_snapshot.get("_snapshot_path") or "").strip()
            name = Path(sp).name if sp else ""
            if len(name) >= 10:
                inferred_as_of_date = name[:10]
        except Exception:
            inferred_as_of_date = datetime.now().date().isoformat()

        snap_path = Path("runtime_data") / "accounting" / "account_snapshot_last.json"
        snap = _try_read_json_dict(snap_path) or {}
        snap_as_of = str(snap.get("as_of_date") or "").strip()
        status = str(snap.get("status") or "missing").strip().lower()
        reasons = snap.get("reasons") if isinstance(snap.get("reasons"), list) else []

        positions = snap.get("positions") if isinstance(snap.get("positions"), dict) else {}

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("as_of_date（计划日）", inferred_as_of_date)
        with c2:
            st.metric("账户快照状态", status.upper() if status else "N/A")
        with c3:
            st.metric("现金", f"¥{float(snap.get('cash') or 0.0):,.2f}")
        with c4:
            st.metric("组合总资产", f"¥{float(snap.get('current_portfolio_value') or 0.0):,.2f}")

        st.caption(f"持仓股票数：{len(positions)}｜快照文件：{snap_path.as_posix()}")

        if snap_as_of and snap_as_of != inferred_as_of_date:
            st.info(
                f"账户快照日期({snap_as_of})与当前计划日({inferred_as_of_date})不一致。"
                "说明：它会在 scheduler 执行 TRADER_PLAN_EXPORT 时自动刷新。"
            )
        if status != "ok":
            st.warning(f"当前账户快照不可用：status={status} reasons={reasons}")

        with st.expander("资金操作（SSOT：出入金/初始化重置）", expanded=False):
            epoch_path = Path("runtime_data") / "accounting" / "account_epoch.json"
            epoch = _try_read_json_dict(epoch_path) or {}
            epoch_initial = float(epoch.get("initial_capital") or 100000.0)

            col_a, col_b, col_c = st.columns([2, 2, 1])
            with col_a:
                init_capital = st.number_input(
                    "初始化资金（重置后现金=该值，持仓清零）",
                    min_value=0.0,
                    value=float(epoch_initial),
                    step=10000.0,
                    format="%.2f",
                )
            with col_b:
                reset_day = st.date_input(
                    "重置生效日期（交易日）",
                    value=date.fromisoformat(inferred_as_of_date),
                    help="建议选择当前计划日；重置会让模拟盘从该日开始重新累计。",
                )
            with col_c:
                do_reset = st.button("🧹 初始化/重置", use_container_width=True)

            if do_reset:
                try:
                    tz_name = "Asia/Shanghai"
                    try:
                        from config.unified_config_v2 import get_system_config

                        tz_name = str(get_system_config().timezone or tz_name)
                    except Exception:
                        tz_name = "Asia/Shanghai"

                    payload = {
                        "schema_version": 1,
                        "epoch_id": uuid.uuid4().hex[:12],
                        "reset_at": reset_day.isoformat(),
                        "initial_capital": float(init_capital),
                        "updated_at": datetime.now(tz=ZoneInfo(tz_name)).isoformat(timespec="seconds"),
                    }
                    epoch_path.parent.mkdir(parents=True, exist_ok=True)
                    epoch_path.write_text(
                        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    st.success(
                        f"✅ 已写入重置标记：{epoch_path.as_posix()}（下次计划生成会生效）"
                    )
                except Exception as exc:
                    st.error(f"❌ 写入重置标记失败：{exc}")

            st.markdown("---")
            col_x, col_y, col_d, col_z = st.columns([1, 2, 2, 1])
            with col_x:
                cash_action = st.selectbox("资金动作", options=["deposit", "withdraw"])
            with col_y:
                cash_amount = st.number_input("金额（¥）", min_value=0.0, value=0.0, step=1000.0)
            with col_d:
                event_day = st.date_input(
                    "资金变动日期",
                    value=date.fromisoformat(inferred_as_of_date),
                    help="该日期将影响模拟盘现金，并驱动计划金额；建议选择交易日。",
                )
            with col_z:
                do_cash = st.button("✅ 记录", use_container_width=True)

            if do_cash:
                try:
                    if float(cash_amount) <= 0.0:
                        st.error("金额必须 > 0")
                    else:
                        tz_name = "Asia/Shanghai"
                        try:
                            from config.unified_config_v2 import get_system_config

                            tz_name = str(get_system_config().timezone or tz_name)
                        except Exception:
                            tz_name = "Asia/Shanghai"

                        # Apply on the selected trading date (00:00 local time).
                        event_time = datetime.combine(event_day, datetime.min.time()).replace(
                            tzinfo=ZoneInfo(tz_name)
                        )
                        try:
                            from zservices.accounting.account_ledger import AccountLedger
                        except Exception as exc:
                            raise RuntimeError(f"account_ledger_import_error:{exc}") from exc

                        ledger = AccountLedger()
                        ledger.append_event(
                            {
                                "event_id": uuid.uuid4().hex,
                                "event_time": event_time.isoformat(),
                                "type": str(cash_action),
                                "payload": {"amount": float(cash_amount)},
                                "timezone": tz_name,
                            }
                        )
                        st.success("✅ 已追加出入金事件（下次计划生成/模拟盘回放会纳入）")
                except Exception as exc:
                    st.error(f"❌ 记录失败：{exc}")

        # Return a display-only portfolio dict; production plan sizing uses scheduler/account_config.
        try:
            total_value = float(snap.get("current_portfolio_value") or 0.0)
        except Exception:
            total_value = 0.0
        try:
            available_cash = float(snap.get("cash") or 0.0)
        except Exception:
            available_cash = 0.0
        position_value = max(total_value - available_cash, 0.0)
        current_position_ratio = (position_value / total_value) if total_value > 0 else 0.0
        return {
            "total_value": float(total_value),
            "available_cash": float(available_cash),
            "cash": float(available_cash),
            "position_value": float(position_value),
            "current_position_ratio": float(current_position_ratio),
            "positions": {},
            "source": "ssot(runtime_data/accounting/account_snapshot_last.json)",
        }

    def _render_market_overview_panel(self) -> None:
        """展示当前大盘/市场环境状态（真实数据优先；无数据则空态）。

        说明：
        - 当前实现仅展示“市场环境官”可提供的信息（如环境类型/波动/趋势/置信度/特征）。
        - 板块/热点/主升板块等信息：如系统未接入，则不展示，避免误导。
        """
        st.subheader("📌 大盘状态（市场环境官）")

        st.caption(
            "说明：本区基于本地落盘指数数据（SSOT）推导市场环境标签/趋势/波动；"
            "不展示非事实性的“建议/置信度”。"
        )

        # 若未注入 market_env_judge，则保持空态（不生成"看起来像真的"结果）。

        envs = self._get_market_environment_multi()
        if not envs:
            st.info("当前未接入可用的大盘状态数据源（MarketEnvJudge 不可用或指数数据不可得）。")
            st.caption("如需展示板块/热点/主升板块等，需要先接入可回放的板块识别数据源（本页不会生成模拟数据）。")
            return

        for title, env in envs:
            st.markdown(f"#### {title}")
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("环境类型", str(env.get("environment", "未知")))
            with col2:
                st.metric("波动率", str(env.get("volatility", "未知")))
            with col3:
                st.metric("趋势", str(env.get("trend", "未知")))

            features = env.get("features")
            if isinstance(features, dict) and features:
                with st.expander("查看环境特征（原始）", expanded=False):
                    st.json(features)

        # 板块/热点信息：仅在真实字段存在时展示
        sector_keys = [
            "hot_sectors",
            "leading_sectors",
            "ranging_sectors",
            "falling_sectors",
            "sector_states",
        ]
        sector_payload = None
        if isinstance(features, dict):
            for k in sector_keys:
                if k in features:
                    sector_payload = {k: features.get(k)}
                    break
        if sector_payload is not None:
            st.markdown("#### 板块/热点")
            st.json(sector_payload)
        else:
            st.caption("板块/热点信息：当前未接入（不展示）。")

    def _workflow_plan_root(self) -> Path:
        return Path("reports") / "trader_plans"

    def _load_workflow_plans_index(self) -> list[dict[str, str]]:
        """扫描落盘交易计划文件索引（不读取正文）。"""
        root = self._workflow_plan_root()
        if not root.exists() or not root.is_dir():
            return []

        plans: list[dict[str, str]] = []
        for date_dir in sorted([p for p in root.iterdir() if p.is_dir()]):
            date_str = date_dir.name
            for f in sorted([x for x in date_dir.iterdir() if x.is_file() and x.suffix.lower() == '.json']):
                plans.append(
                    {
                        "date": date_str,
                        "file_name": f.name,
                        "path": str(f),
                    }
                )
        return plans

    def _load_workflow_plan(self, meta: dict[str, str]) -> dict[str, Any] | None:
        """读取单个落盘计划文件并返回 full_plan dict。"""
        path = meta.get("path")
        if not path:
            return None

        try:
            import json

            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else None
        except Exception as e:
            logger.error(f"读取落盘计划失败: {e}", exc_info=True)
            return None

    def _generate_and_display_plan(self, plan_date: date, portfolio: dict[str, Any]):
        """提交后台任务并展示落盘交易计划（production SSOT）。

        重要变更（Plan B）：
        - 本页不再在 UI 进程内直接调用 generate_trading_plan_for_date 写入 reports/；
        - 改为写入 task_request inbox，由独立 scheduler 容器消费并生成计划，避免双主线/SSOT 污染。

        Args:
            plan_date: UI 展示用日期（当前固定为最新快照 as_of_date）
            portfolio: UI 输入的持仓信息（当前不参与 production 计划生成；避免 UI 临时输入污染 SSOT）
        """
        try:
            from zservices.jobs.data_update_scheduler.task_request_inbox import (
                submit_task_request,
                try_read_task_request_receipt,
            )

            latest_snapshot = _load_latest_stock_selection_snapshot() or {}
            sp = str(latest_snapshot.get("_snapshot_path") or "").strip()
            name = Path(sp).name if sp else ""
            inferred_as_of_date = name[:10] if len(name) >= 10 else plan_date.strftime("%Y-%m-%d")

            payload = {
                "as_of_date_mode": "latest_snapshot",
                # 默认：不覆盖 daily_workflow 当日产物（避免“按钮覆盖”造成评估 window_end 脑裂）。
                "plan_generation": {"mode": "generate_if_missing"},
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                # Ensure per-trader plan artifacts exist for downstream offline-eval/evidence.
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            }

            with st.spinner("🧾 正在提交后台计划生成请求..."):
                req = submit_task_request(
                    request_type="trader_plan_export",
                    payload=payload,
                    source="ui:trading_plan",
                )

            rid = str(req.get("request_id") or "").strip()
            if rid:
                st.session_state["trader_plan_export_request_id"] = rid

            st.success(f"✅ 已提交后台任务请求（request_id={rid}）")
            st.caption(
                "说明：计划生成由独立 scheduler 容器执行；"
                "如 scheduler 未运行，请先 `docker compose up -d scheduler`。"
            )

            # 1) 展示回执（如已生成）
            receipt = try_read_task_request_receipt(request_id=rid) if rid else None

            st.markdown("---")
            st.subheader("📬 请求回执（SSOT）")
            if receipt is None:
                st.info(
                    "尚未收到回执（可能 scheduler 尚未消费 inbox 或尚未启动）。"
                    "可稍后点击页面刷新。"
                )
            else:
                st.write(
                    {
                        "status": receipt.get("status"),
                        "created_task_ids": receipt.get("created_task_ids"),
                        "reasons": receipt.get("reasons"),
                        "resolved": receipt.get("resolved"),
                    }
                )

            # 2) 尝试读取当前 latest_snapshot 对应日期的落盘计划（若已存在则直接展示）
            out_dir = self._workflow_plan_root() / inferred_as_of_date
            plan_path = out_dir / "trading_plan_default.json"

            # Fact rewrite risk: make plan_generation.mode explicit (especially force_regenerate).
            resolved = receipt.get('resolved') if isinstance(receipt, dict) else {}
            pg = resolved.get('plan_generation') if isinstance(resolved, dict) else {}
            plan_mode = str((pg or {}).get('mode') or '').strip()
            if plan_mode == 'force_regenerate':
                msg = (
                    "⚠️ 危险：该请求为 force_regenerate，会覆盖已存在的计划文件；"
                    "可能污染 paper trading / 离线评估的历史可比性。"
                )
                st.error(msg)
            elif plan_mode:
                st.caption('计划生成模式: ' + plan_mode)
            raw_plan = _try_read_json_dict(plan_path)
            if raw_plan is None:
                st.info(
                    "尚未发现落盘计划文件（等待后台生成）。"
                    f"期望路径：{plan_path.as_posix()}"
                )
                return

            view_plan = _build_view_plan_from_raw_plan(
                as_of_date=inferred_as_of_date,
                raw_plan=raw_plan,
                plan_path=str(plan_path.as_posix()),
            )

            st.session_state.current_plan = view_plan

            st.success("✅ 已读取落盘计划(trading_plan_default.json)")
            st.caption(
                "说明：本页仅展示 production 落盘计划；"
                "计划文件由 scheduler 生成并写入 reports/trader_plans。"
            )
            st.markdown("---")
            self._render_plan(view_plan)

        except Exception as e:
            logger.error(f"提交/读取交易计划时发生错误: {e}", exc_info=True)
            st.error(f"❌ 操作失败: {str(e)}\n\n请查看日志获取详细信息。")

    def _check_services_availability(self) -> bool:
        """检查核心服务是否可用

        Returns:
            True表示核心服务可用
        """
        try:
            from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date
        except Exception:
            generate_trading_plan_for_date = None
        if generate_trading_plan_for_date is None:
            logger.warning("TradingPlanGenerationService 不可用")
            return False
        return True

    def _get_market_environment_for_symbol(self, symbol: str) -> dict[str, Any]:
        """基于本地指数数据（SSOT）推导市场环境（facts-only）。

        注意：
        - 本函数用于“页面展示”辅助信息，不应触发任何隐式下载。
        - MarketEnvJudgeService 需要 trade_date/close 等字段；UnifiedDataManager 的指数数据使用 date 列，
          需在 UI 层做一次轻量转换，否则会触发“默认输出=neutral”路径，导致“看起来总是中性”。
        """
        if self._market_env_judge is None:
            return {}

        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
        except Exception:
            return {}

        try:
            udm = get_local_unified_data_manager()
            end = datetime.now().strftime("%Y-%m-%d")
            start = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
            index_data = udm.load_index_data(symbol=symbol, start_date=start, end_date=end)
        except Exception:
            index_data = None

        if index_data is None or getattr(index_data, "empty", False):
            return {}

        try:
            df = index_data.copy()
            if "trade_date" not in df.columns and "date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")

            # 以数据本身的最新日期作为“as_of”（避免用 datetime.now() 造成口径漂移）
            ts = datetime.now()
            if "date" in df.columns and not df["date"].isna().all():
                try:
                    mx = pd.to_datetime(df["date"]).max()
                    ts = mx.to_pydatetime() if hasattr(mx, "to_pydatetime") else ts
                except Exception:
                    ts = datetime.now()

            # 支持两类实现（兼容 judge_market_state / identify_market_environment）：
            # - canonical: zservices.market_env.market_env_judge_service.MarketEnvJudgeService
            if hasattr(self._market_env_judge, "judge_market_state"):
                score = self._market_env_judge.judge_market_state(  # type: ignore[attr-defined]
                    index_data=df,
                    concept_data=None,
                    macro_data=None,
                    industry_data=None,
                    timestamp=ts,
                )
                market_env = getattr(score, "environment", None)
            else:
                market_env = self._market_env_judge.identify_market_environment(  # type: ignore[attr-defined]
                    df,
                    window=20,
                )

            features = self._market_env_judge.get_environment_features(  # type: ignore[attr-defined]
                df,
                window=20,
            )

            raw = getattr(market_env, "value", market_env)
            key = str(raw).lower() if raw is not None else "unknown"

            # Normalize different enum vocabularies (share.types vs zcore.domain).
            if key in {"sideways_market", "range_bound", "calm_sideways", "volatile_sideways"}:
                key = "sideways"
            if key == "high_volatility":
                key = "high_vol"
            if key == "low_volatility":
                key = "low_vol"

            env_map = {
                "bull_market": ("牛市", "持续上涨"),
                "bear_market": ("熊市", "持续下跌"),
                "trend_up": ("上升趋势", "趋势向上"),
                "trend_down": ("下降趋势", "趋势向下"),
                "sideways": ("震荡市", "横盘整理"),
                "high_vol": ("高波动", "价格剧烈波动"),
                "low_vol": ("低波动", "价格相对稳定"),
                # neutral 是合法市场状态：表示“无明显趋势/震荡”，不是“缺数据”。
                "neutral": ("震荡（无明显趋势）", "无明显趋势"),
            }
            env_label, trend = env_map.get(key, ("未知", "无法判断"))

            volatility = float((features or {}).get("volatility") or 0.0)
            if volatility > 0.02:
                vol_label = "高"
            elif volatility > 0.01:
                vol_label = "中等"
            else:
                vol_label = "低"

            return {
                "environment": env_label,
                "volatility": vol_label,
                "trend": trend,
                "features": features,
                "facts_only": True,
                "inputs": {"symbol": symbol, "window_days": 60, "judge_window": 20},
            }
        except Exception:
            return {}

    def _get_market_environment_multi(self) -> list[tuple[str, dict[str, Any]]]:
        envs: list[tuple[str, dict[str, Any]]] = []
        e1 = self._get_market_environment_for_symbol("000001.SH")
        if e1:
            envs.append(("上证综指（000001.SH）", e1))
        e2 = self._get_market_environment_for_symbol("000300.SH")
        if e2:
            envs.append(("沪深300（000300.SH）", e2))
        return envs

    def _render_plan(self, full_plan: dict[str, Any]):
        """渲染完整的交易计划

        Args:
            full_plan: 包含完整信息的计划字典
        """
        st.subheader("📊 交易计划详情")

        # 基本信息
        col1, col2 = st.columns(2)
        with col1:
            st.info(f"**计划日期**: {full_plan['date']}")
        with col2:
            st.info(f"**生成时间**: {full_plan['generated_at']}")

        # 市场环境
        st.markdown("### 🌍 市场环境")
        market_env = full_plan.get("market_env", {})

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("环境类型", market_env.get("environment", "未知"))
        with col2:
            st.metric("波动率", market_env.get("volatility", "未知"))
        with col3:
            st.metric("趋势", market_env.get("trend", "未知"))

        if str(market_env.get("status") or "").strip().lower() == "success":
            st.caption("注：显示“震荡（无明显趋势）”代表无明显趋势，不是缺数据。")

        status = str(market_env.get("status") or "").strip().lower()
        if status and status != "success":
            reason = market_env.get("reason")
            st.caption(f"说明：当前市场环境状态={status}（原因：{reason or '未提供'}）；缺数据时不会用“中性”冒充结果。")
        else:
            st.caption("说明：中性/震荡 = 无明显趋势；它不是“缺数据/无法判断”。（本页展示 SSOT 证据）")

        # TradingPolicy（仓位/现金/换手约束）用于解释“轻仓/空仓是否合理”，而不是强行追求满仓。
        tp = full_plan.get("trading_policy", {})
        if isinstance(tp, dict) and str(tp.get("status") or "").strip().lower() == "success":
            st.markdown("### 🧭 交易政策（仓位/换手/现金约束，facts-only）")
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("风险等级(用于控仓)", str(tp.get("risk_level") or "未知"))
            with c2:
                try:
                    tcr = float(tp.get("target_cash_ratio")) if tp.get("target_cash_ratio") is not None else None
                except Exception:
                    tcr = None
                st.metric("目标现金比例", f"{tcr:.0%}" if isinstance(tcr, float) else "N/A")
            with c3:
                try:
                    mb = float(tp.get("max_daily_turnover_buy")) if tp.get("max_daily_turnover_buy") is not None else None
                except Exception:
                    mb = None
                st.metric("买入最大日换手", f"{mb:.0%}" if isinstance(mb, float) else "N/A")
            with c4:
                try:
                    ms = float(tp.get("max_daily_turnover_sell")) if tp.get("max_daily_turnover_sell") is not None else None
                except Exception:
                    ms = None
                st.metric("卖出最大日换手", f"{ms:.0%}" if isinstance(ms, float) else "N/A")
            st.caption("说明：熊市/高风险/缺好标的时，轻仓甚至空仓是合理策略；这里展示的是系统当日统一口径的约束。")

        market_env_warnings = market_env.get('warnings') if isinstance(market_env, dict) else None
        if isinstance(market_env_warnings, list) and market_env_warnings:
            warn = (
                "⚠️ 市场环境证据提示：历史覆盖偏短/不稳定（"
                + ', '.join([str(x) for x in market_env_warnings])
                + "）。建议先补齐指数历史数据，再据此做策略判断。"
            )
            st.warning(warn)

        if isinstance(market_env, dict) and market_env:
            _render_market_env_interpretation(market_env=market_env)

        # 本地行情覆盖预检（用于解释“缺数据/短股/落后导致 fail-fast”）
        local_pf = full_plan.get("local_market_data_preflight", {})
        if isinstance(local_pf, dict) and local_pf:
            _render_local_market_data_preflight_interpretation(preflight=local_pf)

        st.markdown("---")

        # 资金状况
        st.markdown("### 💰 资金状况")
        portfolio = full_plan.get("portfolio", {})

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("总资产", f"¥{portfolio.get('total_value', 0):,.2f}")
        with col2:
            st.metric("可用现金", f"¥{portfolio.get('available_cash', 0):,.2f}")
        with col3:
            st.metric("持仓市值", f"¥{portfolio.get('position_value', 0):,.2f}")

        current_ratio = portfolio.get("current_position_ratio", 0)
        st.progress(current_ratio, text=f"当前仓位: {current_ratio:.1%}")

        st.markdown("---")

        # 操作建议
        st.markdown("### 📋 操作建议")
        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        if not orders:
            status = trading_plan.get("status", "unknown")
            if status == "no_signals":
                st.warning("⚠️ 无交易信号,建议持有观望")
            elif status == "risk_blocked":
                st.error(f"🚫 风险阻止: {trading_plan.get('reason', '未知原因')}")
            elif status == "error":
                st.error(f"❌ 生成失败: {trading_plan.get('error', '未知错误')}")
            else:
                st.info("📭 暂无操作建议")
            self._render_plan_evidence(full_plan)
            return

        # 按操作类型分组
        orders_by_action = self._group_orders_by_action(orders)

        # 统计信息
        total_orders = len(orders)
        total_value = trading_plan.get("total_value", 0)

        col1, col2 = st.columns(2)
        with col1:
            st.metric("操作数量", f"{total_orders}只")
        with col2:
            st.metric("涉及金额", f"¥{total_value:,.2f}")

        # 渲染各类操作
        self._render_orders_by_action(orders_by_action)

        st.markdown("---")

        # Evidence/diagnostics: show production artifact metadata and replayable signals
        self._render_plan_evidence(full_plan)

        st.markdown("---")

        # 导出功能
        self._render_export_options(full_plan)

    def _render_plan_evidence(self, full_plan: dict[str, Any]) -> None:
        """渲染证据字段(只读展示, 不参与交易语义生成)。

        目标：默认展示“人类可读摘要”，原始 JSON 仅在需要时展开查看，避免用户感知为“代码”。
        """

        src = full_plan.get("_source") or {}
        diagnostics = full_plan.get("diagnostics") or {}
        signals = full_plan.get("signals") or []

        if not isinstance(src, dict):
            src = {}
        if not isinstance(diagnostics, dict):
            diagnostics = {}
        if not isinstance(signals, list):
            signals = []

        has_any = bool(src) or bool(diagnostics) or bool(signals)
        if not has_any:
            return

        with st.expander("🔎 证据与诊断（只读事实，可回放）", expanded=False):
            def _fmt_pct(v: Any) -> str:
                try:
                    x = float(v)
                except Exception:
                    return "未知"
                return f"{x*100.0:.1f}%"

            # --- Contract validation summary (facts-only)
            cv = diagnostics.get("contract_validation")
            if not isinstance(cv, dict):
                cv = {}
            ok = bool(cv.get("ok")) if cv else None
            issues = cv.get("issues") if isinstance(cv.get("issues"), list) else []
            issue_count = int(len(issues))

            c1, c2, c3 = st.columns(3)
            with c1:
                if ok is True:
                    st.success("契约校验：OK")
                elif ok is False:
                    st.error("契约校验：FAIL")
                else:
                    st.info("契约校验：未知")
            with c2:
                st.metric("契约问题数", issue_count)
            with c3:
                st.metric("Signals 条数", int(len(signals)))

            if issues:
                st.write("契约问题（最多展示前 5 条）：")
                for it in issues[:5]:
                    st.write(f"- {it}")

            # --- Source summary
            plan_path = str(src.get("plan_path") or "").strip()
            pm = src.get("plan_metadata") if isinstance(src.get("plan_metadata"), dict) else {}
            generator_id = str(pm.get("generator_id") or "").strip()
            gate_version_id = str(pm.get("gate_version_id") or "").strip()
            workflow_id = str(pm.get("workflow_id") or "").strip()

            st.markdown("**计划来源摘要（只读事实）**")
            if plan_path:
                st.code(plan_path)
            meta_rows: list[tuple[str, str]] = []
            if generator_id:
                meta_rows.append(("生成器（generator_id）", generator_id))
            if workflow_id:
                meta_rows.append(("工作流ID（workflow_id）", workflow_id))
            if gate_version_id:
                meta_rows.append(("门禁版本（gate_version_id）", gate_version_id))
            if meta_rows:
                st.table([{"字段": k, "值": v} for k, v in meta_rows])

            # --- Signals summary (facts-only)
            if signals:
                pos = 0
                gross = 0.0
                top: list[tuple[str, float]] = []
                for s in signals:
                    if not isinstance(s, dict):
                        continue
                    sym = str(s.get("symbol") or "").strip()
                    try:
                        tp = float(s.get("target_position") or 0.0)
                    except Exception:
                        tp = 0.0
                    if tp > 0.0:
                        pos += 1
                        gross += float(tp)
                    if sym:
                        top.append((sym, float(tp)))
                top.sort(key=lambda x: x[1], reverse=True)

                st.markdown("**Signals 摘要（回放 SSOT 输入）**")
                st.write(f"正仓位条数：{pos}｜目标总敞口（粗略）：{gross:.3f}")
                if top:
                    st.write("Top 5（按 target_position 排序）：")
                    for sym, tp in top[:5]:
                        st.write(f"- {sym}: {tp:.4f}")

            # --- Exposure / cash utilization summary (facts-only, human readable)
            gl = diagnostics.get("generation_limits")
            if isinstance(gl, dict) and gl:
                st.markdown("**资金利用率与仓位上限（facts-only）**")
                st.caption("解释：这里展示的是“本次计划生成使用的有效上限/参数”，不直接等同于最终会下单多少。")

                gl_status = str(gl.get("status") or "").strip().lower()
                gl_reason = str(gl.get("reason") or "").strip()
                derived = gl.get("derived") if isinstance(gl.get("derived"), dict) else {}

                if gl_status != "success":
                    msg = f"generation_limits 状态：{gl_status or 'unknown'}"
                    if gl_reason:
                        msg += f"（{gl_reason}）"
                    st.info(msg)
                else:
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        st.metric("有效目标总仓位上限", _fmt_pct(derived.get("target_gross_exposure_effective")))
                    with c2:
                        st.metric("目标现金比例", _fmt_pct(derived.get("target_cash_ratio")))
                    with c3:
                        st.metric(
                            "单 Trader 最大订单数(有效)",
                            int(derived.get("max_orders_per_trader_effective") or 0),
                        )

                    pv = str(derived.get("policy_version") or "").strip()
                    risk = str(derived.get("risk_level") or "").strip()
                    if pv or risk:
                        st.write(f"- policy_version: `{pv or 'unknown'}`；risk_level: `{risk or 'unknown'}`")

            pb = diagnostics.get("position_budget")
            if isinstance(pb, dict) and pb:
                # "position_budget" is generated by the position redistributor in plan generation.
                status = str(pb.get("status") or "").strip().lower()
                if status == "success":
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        st.metric("目标总仓位(预算)", _fmt_pct(pb.get("target_exposure")))
                    with c2:
                        st.metric("预算分配后总仓位", _fmt_pct(pb.get("total_exposure_after")))
                    with c3:
                        st.metric("未分配预算", _fmt_pct(pb.get("remaining_unallocated")))

            # --- Team arbitration / contributions (facts-only, human readable)
            aw = diagnostics.get("arbitration_weights")
            if isinstance(aw, dict) and aw:
                st.markdown("**仲裁权重（团队谁说了算）**")
                mode = str(aw.get("mode") or "").strip()
                reason = str(aw.get("reason") or "").strip()
                report_path = str(aw.get("report_path") or "").strip()
                window_end = str(aw.get("window_end") or "").strip()
                gap = aw.get("staleness_trading_days")
                artifacts = aw.get("artifacts") if isinstance(aw.get("artifacts"), dict) else {}
                carry = aw.get("carry_forward") if isinstance(aw.get("carry_forward"), dict) else {}

                # Prefer explicit timestamps from artifacts/carry-forward payload (facts-only).
                generated_at = str(artifacts.get("generated_at") or "").strip()
                if not generated_at:
                    generated_at = str(carry.get("last_generated_at") or "").strip()

                summary_rows: list[dict[str, Any]] = []
                if mode:
                    summary_rows.append({"字段": "mode", "值": mode})
                if reason:
                    summary_rows.append({"字段": "reason", "值": reason})
                if window_end:
                    summary_rows.append({"字段": "window_end", "值": window_end})
                if generated_at:
                    summary_rows.append({"字段": "generated_at", "值": generated_at})
                if gap is not None:
                    summary_rows.append({"字段": "staleness_trading_days", "值": str(gap)})
                if report_path:
                    summary_rows.append({"字段": "report_path", "值": report_path})
                if summary_rows:
                    st.table(summary_rows)

                weights = aw.get("weights") if isinstance(aw.get("weights"), dict) else {}
                if weights:
                    # Keep stable order for the known trader types; append unknowns if any.
                    ordered = [t for t in _EXPECTED_TRADER_TYPES if t in weights]
                    for k in sorted(weights.keys()):
                        if k not in ordered:
                            ordered.append(k)
                    st.table(
                        [
                            {"trader": t, "weight": float(weights.get(t) or 0.0)}
                            for t in ordered
                        ]
                    )

            tc = diagnostics.get("team_contributions")
            if isinstance(tc, dict) and tc:
                st.markdown("**Trader 贡献占比（解释为何买这些）**")
                rows = tc.get("by_trader") if isinstance(tc.get("by_trader"), list) else []
                if rows:
                    st.table(
                        [
                            {
                                "trader": str(r.get("trader") or ""),
                                "weight_used": float(r.get("weight_used") or 0.0),
                                "contribution_pct": _fmt_pct(r.get("contribution_pct")),
                                "symbol_count": int(r.get("symbol_count") or 0),
                            }
                            for r in rows
                            if isinstance(r, dict)
                        ]
                    )

            sh = diagnostics.get("signal_homogeneity")
            if isinstance(sh, dict) and sh:
                st.markdown("**同质化指标（越高越像“大家都在做同一件事”）**")
                avg_j = sh.get("avg_pairwise_jaccard")
                max_pair = sh.get("max_pairwise_jaccard") if isinstance(sh.get("max_pairwise_jaccard"), dict) else {}
                cs = sh.get("consensus_count_stats") if isinstance(sh.get("consensus_count_stats"), dict) else {}

                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("平均重合度(Jaccard)", f"{float(avg_j):.3f}" if avg_j is not None else "未知")
                with c2:
                    if max_pair and max_pair.get("jaccard") is not None:
                        st.metric("最大重合度", f"{float(max_pair.get('jaccard') or 0.0):.3f}")
                    else:
                        st.metric("最大重合度", "未知")
                with c3:
                    st.metric(
                        "平均共识(trader数)",
                        f"{float(cs.get('avg')):.2f}" if cs.get("avg") is not None else "未知",
                    )
                if max_pair and max_pair.get("a") and max_pair.get("b"):
                    st.write(f"最大重合对：{max_pair.get('a')} vs {max_pair.get('b')}")

                pairs = sh.get("pairwise_jaccard") if isinstance(sh.get("pairwise_jaccard"), list) else []
                if pairs:
                    st.table(
                        [
                            {
                                "a": str(p.get("a") or ""),
                                "b": str(p.get("b") or ""),
                                "intersection": int(p.get("intersection") or 0),
                                "union": int(p.get("union") or 0),
                                "jaccard": f"{float(p.get('jaccard')):.3f}" if p.get("jaccard") is not None else "未知",
                            }
                            for p in pairs
                            if isinstance(p, dict)
                        ]
                    )

            # --- Diagnostics highlights (facts-only)
            st.markdown("**Diagnostics 摘要（只读事实，不改变交易行为）**")
            highlights: list[tuple[str, Any]] = []
            for key in (
                "universe_exclusions",
                "candidate_pool_exclusions",
                "generation_limits",
                "missing_inputs",
                "arbitration_weights",
                "executable_orders",
                "team_contributions",
                "signal_homogeneity",
                "position_budget",
                "position_sizing_preview",
                "data_freshness",
                "market_env",
                "market_env_trader_suggestion",
                "fallback_mode",
                "evolution_monitor",
            ):
                val = diagnostics.get(key)
                if val is not None:
                    highlights.append((key, val))
            if highlights:
                cn = {
                    "universe_exclusions": "选股快照剔除（停牌/不可交易/陈旧）",
                    "candidate_pool_exclusions": "候选池剔除（短历史等）",
                    "generation_limits": "生成上限（目标仓位/订单数/现金比例）",
                    "missing_inputs": "缺失输入",
                    "arbitration_weights": "仲裁权重（离线评估证据）",
                    "executable_orders": "可执行订单转换（缺价/成本/资金利用率）",
                    "team_contributions": "贡献占比（按今日入选标的）",
                    "signal_homogeneity": "同质化（重合度/共识）",
                    "position_budget": "仓位预算分配（是否有大量闲置）",
                    "position_sizing_preview": "仓位/波动率证据预览",
                    "data_freshness": "本地数据新鲜度/覆盖证据",
                    "market_env": "市场环境证据",
                    "market_env_trader_suggestion": "市场环境对 trader 建议",
                    "fallback_mode": "回退模式",
                    "evolution_monitor": "进化监控（monitoring-only）",
                }
                rows: list[dict[str, Any]] = []
                for k, v in highlights:
                    label = cn.get(k, k)
                    if isinstance(v, dict):
                        status = str(v.get("status") or "")
                        reason = str(v.get("reason") or "")
                        # common count fields (best-effort)
                        count = None
                        for ck in (
                            "count",
                            "excluded_total",
                            "excluded_symbols_count",
                            "issue_count",
                            "symbol_count",
                            "order_count",
                        ):
                            if ck in v:
                                count = v.get(ck)
                                break

                        # Special-case: executable order conversion summary
                        extra_bits: list[str] = []
                        if str(k) == "executable_orders":
                            summ = v.get("summary") if isinstance(v.get("summary"), dict) else {}
                            if isinstance(summ, dict):
                                rc = str(summ.get("reason_code") or "")
                                if rc:
                                    extra_bits.append(f"reason_code={rc}")
                                br = summ.get("buy_value_ratio_of_decision_value")
                                tr = summ.get("gross_turnover_ratio_of_decision_value")
                                try:
                                    if br is not None:
                                        extra_bits.append(f"buy_ratio={float(br):.2%}")
                                except Exception:
                                    pass
                                try:
                                    if tr is not None:
                                        extra_bits.append(f"turnover_ratio={float(tr):.2%}")
                                except Exception:
                                    pass

                        brief = ", ".join([x for x in [status, reason] if x] + extra_bits) or "（无摘要字段）"
                        rows.append({"模块": label, "摘要": brief, "数量": count})
                    else:
                        rows.append({"模块": label, "摘要": str(v), "数量": None})
                st.table(rows)
            else:
                st.write("（无额外诊断字段）")

            # Optional: show structured details with larger fonts (avoid tiny caption noise).
            if diagnostics:
                with st.expander("查看 Diagnostics 详情（按模块）", expanded=False):
                    for k, v in highlights:
                        label = str(k)
                        if isinstance(v, dict):
                            st.markdown(f"**{label}**")
                            st.json(v)

            # Raw JSON (opt-in)
            raw_key = f"tp_show_raw_json::{full_plan.get('date','')}::{plan_path}"
            if st.checkbox("显示原始 JSON（不建议日常查看）", value=False, key=raw_key):
                if src:
                    with st.expander("原始：计划来源", expanded=False):
                        st.json(src)
                if signals:
                    with st.expander("原始：Signals", expanded=False):
                        st.json(signals)
                if diagnostics:
                    with st.expander("原始：Diagnostics", expanded=False):
                        st.json(diagnostics)

    def _group_orders_by_action(
        self, orders: list[dict[str, Any]]
    ) -> dict[str, list[dict[str, Any]]]:
        """按操作类型分组订单

        Args:
            orders: 订单列表

        Returns:
            按操作类型分组的订单字典
        """
        grouped: dict[str, list[dict[str, Any]]] = {
            "CLEAR": [],
            "REDUCE": [],
            "ADD": [],
            "NEW": [],
            "HOLD": [],
            "SWAP": [],
            "WATCH": [],
        }

        for order in orders:
            action_type = order.get("action_type")

            if isinstance(action_type, TradingActionType):
                action_key = action_type.name
            else:
                # 兼容字符串格式
                action_key = order.get("action", "HOLD").upper()

            if action_key in grouped:
                grouped[action_key].append(order)
            else:
                # 未知操作类型,归入HOLD
                grouped["HOLD"].append(order)

        return grouped

    def _render_orders_by_action(self, orders_by_action: dict[str, list]):
        """渲染按操作类型分组的订单

        Args:
            orders_by_action: 按操作类型分组的订单
        """
        # 定义渲染顺序和样式
        action_config = {
            "CLEAR": {"title": "🔴 清仓", "color": "red", "icon": "⛔"},
            "REDUCE": {"title": "🟠 减仓", "color": "orange", "icon": "⬇️"},
            "ADD": {"title": "🟢 增仓", "color": "green", "icon": "⬆️"},
            "NEW": {"title": "🟢 新建仓", "color": "green", "icon": "🆕"},
            "SWAP": {"title": "🔵 换仓", "color": "blue", "icon": "🔄"},
            "HOLD": {"title": "⚪ 持有", "color": "gray", "icon": "➖"},
        }

        for action_type, config in action_config.items():
            orders = orders_by_action.get(action_type, [])

            if not orders:
                continue

            st.markdown(f"#### {config['title']} ({len(orders)}只)")

            for order in orders:
                self._render_order_card(order, config)

            st.markdown("")  # 空行分隔

    def _render_order_card(self, order: dict[str, Any], config: dict[str, str]):
        """渲染单个订单卡片

        Args:
            order: 订单信息
            config: 显示配置
        """
        symbol = order.get("symbol", "未知")
        description = order.get("description", "无描述")

        # 如果没有description,生成简单描述
        if not description or description == "无描述":
            action_type = order.get("action_type")
            if isinstance(action_type, TradingActionType):
                description = f"{symbol}: {action_type.get_description()}"
            else:
                description = f"{symbol}: {order.get('action', 'unknown')}"

        # 卡片容器
        with st.container():
            col1, col2 = st.columns([3, 1])

            with col1:
                st.markdown(f"**{config['icon']} {description}**")

            with col2:
                value = order.get("value", 0)
                st.markdown(f"`¥{value:,.0f}`")
                ex = order.get("executable")
                if isinstance(ex, dict) and ex.get("status") == "success":
                    try:
                        qty = int(ex.get("quantity") or 0)
                    except Exception:
                        qty = 0
                    if qty > 0:
                        st.caption(f"{qty}股")

        # 详细信息(可展开)
        with st.expander("查看详情", expanded=False):
                col1, col2 = st.columns(2)

                with col1:
                    st.markdown("**基本信息**")
                    st.text(f"股票代码: {symbol}")
                    st.text(f"当前仓位: {order.get('current_position', 0):.1%}")
                    st.text(f"目标仓位: {order.get('target_position', 0):.1%}")
                    st.text(f"仓位变化: {order.get('position_change', 0):.1%}")

                with col2:
                    st.markdown("**风控信息**")
                    st.text(f"止损: {order.get('stop_loss', '待定')}")
                    st.text(f"止盈: {order.get('target_profit', '待定')}")
                    st.text(f"持仓周期: {order.get('holding_period', '待定')}")

                if "reason" in order and order["reason"]:
                    st.markdown("**操作理由**")
                    st.info(order["reason"])

                # 技术指标
                st.markdown("**技术指标**")
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.text(f"信号强度: {order.get('signal_strength', 0):.2f}")
                with col2:
                    st.text(f"优先级: {order.get('priority', 0):.2f}")
                with col3:
                    st.text(f"交易成本: ¥{order.get('transaction_cost', 0):.2f}")

        st.markdown("---")

    def _render_export_options(self, full_plan: dict[str, Any]):
        """渲染导出选项

        Args:
            full_plan: 完整计划
        """
        st.subheader("📤 导出计划")

        col1, col2 = st.columns(2)

        with col1:
            if st.button("📄 导出为文本", use_container_width=True):
                text_content = self._export_as_text(full_plan)
                st.download_button(
                    label="⬇️ 下载文本文件",
                    data=text_content,
                    file_name=f"trading_plan_{full_plan['date']}.txt",
                    mime="text/plain",
                    use_container_width=True,
                )

        with col2:
            if st.button("📊 导出为CSV", use_container_width=True):
                csv_content = self._export_as_csv(full_plan)
                st.download_button(
                    label="⬇️ 下载CSV文件",
                    data=csv_content,
                    file_name=f"trading_plan_{full_plan['date']}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

    def _export_as_text(self, full_plan: dict[str, Any]) -> str:
        """导出为文本格式

        Args:
            full_plan: 完整计划

        Returns:
            文本格式的计划内容
        """
        lines = []
        lines.append("=" * 60)
        lines.append("交易计划")
        lines.append("=" * 60)
        lines.append(f"计划日期: {full_plan['date']}")
        lines.append(f"生成时间: {full_plan['generated_at']}")
        lines.append("")

        # 市场环境
        lines.append("【市场环境】")
        market_env = full_plan.get("market_env", {})
        for key, value in market_env.items():
            lines.append(f"  {key}: {value}")
        lines.append("")

        # 资金状况
        lines.append("【资金状况】")
        portfolio = full_plan.get("portfolio", {})
        lines.append(f"  总资产: ¥{portfolio.get('total_value', 0):,.2f}")
        lines.append(f"  可用现金: ¥{portfolio.get('available_cash', 0):,.2f}")
        lines.append(f"  持仓市值: ¥{portfolio.get('position_value', 0):,.2f}")
        lines.append(f"  当前仓位: {portfolio.get('current_position_ratio', 0):.1%}")
        lines.append("")

        # 操作建议
        lines.append("【操作建议】")
        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        if orders:
            for i, order in enumerate(orders, 1):
                lines.append(f"\n{i}. {order.get('description', '无描述')}")
                lines.append(f"   止损: {order.get('stop_loss', '待定')}")
                lines.append(f"   止盈: {order.get('target_profit', '待定')}")
                lines.append(f"   持仓周期: {order.get('holding_period', '待定')}")
                if "reason" in order and order["reason"]:
                    lines.append(f"   理由: {order['reason']}")
        else:
            lines.append("  无操作建议")

        lines.append("")
        lines.append("=" * 60)
        lines.append("本计划仅供参考,不构成投资建议")
        lines.append("=" * 60)

        return "\n".join(lines)

    def _export_as_csv(self, full_plan: dict[str, Any]) -> str:
        """导出为CSV格式

        Args:
            full_plan: 完整计划

        Returns:
            CSV格式的计划内容
        """
        import io

        output = io.StringIO()

        # CSV标题
        headers = [
            "股票代码",
            "操作类型",
            "当前仓位",
            "目标仓位",
            "仓位变化",
            "交易金额",
            "止损",
            "止盈",
            "持仓周期",
            "操作理由",
        ]
        output.write(",".join(headers) + "\n")

        # 数据行
        trading_plan = full_plan.get("trading_plan", {})
        orders = trading_plan.get("orders", [])

        for order in orders:
            action_type = order.get("action_type")
            if isinstance(action_type, TradingActionType):
                action_str = action_type.get_description()
            else:
                action_str = order.get("action", "unknown")

            row = [
                order.get("symbol", ""),
                action_str,
                f"{order.get('current_position', 0):.2%}",
                f"{order.get('target_position', 0):.2%}",
                f"{order.get('position_change', 0):.2%}",
                f"{order.get('value', 0):.2f}",
                order.get("stop_loss", "待定"),
                order.get("target_profit", "待定"),
                order.get("holding_period", "待定"),
                order.get("reason", "").replace(",", ";"),  # 避免逗号干扰CSV
            ]
            output.write(",".join(row) + "\n")

        return output.getvalue()

    def _save_to_history(self, full_plan: dict[str, Any]) -> None:
        """保存“手动生成”的计划到会话历史（session_state）。

        说明：
        - 本页点击按钮生成的计划属于“手动计划”；
        - 每日工作流生成的计划属于“落盘计划”，位于 reports/trader_plans/（在历史Tab单独展示）。
        """
        try:
            # backward compat: 如果旧键存在且新键不存在，迁移一次
            if "manual_trading_plan_history" not in st.session_state and "trading_plan_history" in st.session_state:
                st.session_state.manual_trading_plan_history = list(st.session_state.trading_plan_history)

            if "manual_trading_plan_history" not in st.session_state:
                st.session_state.manual_trading_plan_history = []

            st.session_state.manual_trading_plan_history.insert(0, full_plan)
            if len(st.session_state.manual_trading_plan_history) > 30:
                st.session_state.manual_trading_plan_history = st.session_state.manual_trading_plan_history[:30]

            logger.info(
                "手动计划已保存到历史记录，当前共%d条",
                len(st.session_state.manual_trading_plan_history),
            )
        except Exception as e:
            logger.error(f"保存计划到历史记录失败: {e}", exc_info=True)

    def _render_history_tab(self) -> None:
        """渲染历史计划tab（手动生成 vs 每日工作流落盘分别展示）。"""
        st.markdown("### 📚 历史交易计划")

        tab_manual, tab_workflow = st.tabs(["🧑‍💻 手动生成（本页）", "🤖 每日工作流（落盘）"])

        with tab_manual:
            history = st.session_state.get("manual_trading_plan_history", st.session_state.get("trading_plan_history", []))
            if not history:
                st.info("暂无手动生成的历史计划记录。")
            else:
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("历史记录数", f"{len(history)}条")
                with col2:
                    latest_date = history[0].get("date", "无")
                    st.metric("最新计划日期", str(latest_date))
                with col3:
                    avg_orders = sum(len(plan.get("trading_plan", {}).get("orders", [])) for plan in history) / len(history)
                    st.metric("平均操作数", f"{avg_orders:.1f}只")

                st.markdown("---")
                all_dates = [plan.get("date", "") for plan in history if plan.get("date")]
                selected_date = st.selectbox("选择日期", options=["全部"] + all_dates)

                if st.button("🗑️ 清空手动历史记录", use_container_width=True):
                    st.session_state.manual_trading_plan_history = []
                    st.session_state.trading_plan_history = []
                    st.success("✅ 已清空")
                    st.rerun()

                filtered = history if selected_date == "全部" else [p for p in history if p.get("date") == selected_date]
                if not filtered:
                    st.warning("没有找到符合条件的手动计划")
                else:
                    for i, plan in enumerate(filtered):
                        with st.expander(
                            f"📋 {plan.get('date','未知日期')}（生成于 {plan.get('generated_at','未知')}）",
                            expanded=(i == 0),
                        ):
                            self._render_plan(plan)

        with tab_workflow:
            with st.expander("TradeGate (pre-execution) summary", expanded=False):
                self._render_trade_gate_pre_execution_summary()

            with st.expander("🎯 最近一次每日工作流选股落盘摘要（按 trader）", expanded=False):
                self._render_latest_stock_selection_summary()

            st.caption("数据来源：reports/trader_plans/YYYY-MM-DD/trading_plan_*.json（每日工作流落盘）。")
            plans = self._load_workflow_plans_index()
            if not plans:
                st.info("暂无落盘交易计划文件。")
                return

            available_dates = sorted({p["date"] for p in plans if p.get("date")})
            preferred_date = st.session_state.get("workflow_plan_selected_date")
            if isinstance(preferred_date, str) and preferred_date in available_dates:
                date_index = available_dates.index(preferred_date)
            else:
                date_index = len(available_dates) - 1
            selected_date = st.selectbox(
                "选择日期（落盘）",
                options=available_dates,
                index=date_index,
                key="workflow_plan_selected_date",
            )
            date_plans = [p for p in plans if p.get("date") == selected_date]
            if not date_plans:
                st.info("该日期下没有落盘计划文件。")
                return

            file_options = [p.get("file_name", "") for p in date_plans]
            preferred_file = st.session_state.get("workflow_plan_selected_file")
            if isinstance(preferred_file, str) and preferred_file in file_options:
                file_index = file_options.index(preferred_file)
            else:
                file_index = 0
            file_choice = st.selectbox(
                "选择计划文件",
                options=file_options,
                index=file_index,
                key="workflow_plan_selected_file",
            )
            selected = next((p for p in date_plans if p.get("file_name") == file_choice), None)
            if selected is None:
                st.error("选择的计划文件不存在（索引异常）。")
                return

            full_plan = self._load_workflow_plan(selected)
            if not full_plan:
                st.error("计划文件读取失败或内容为空。")
                return

            with st.expander("查看计划详情", expanded=True):
                view_plan = _build_view_plan_from_raw_plan(
                    as_of_date=str(selected_date),
                    raw_plan=full_plan,
                    plan_path=str(selected.get("path") or ""),
                )
                self._render_plan(view_plan)

    def _render_trade_gate_pre_execution_summary(self) -> None:
        """Render latest TradeGate pre-execution snapshot (facts-only)."""
        snapshot = _load_trade_gate_pre_execution_snapshot()
        st.subheader("TradeGate（执行前门禁快照）")
        st.caption("数据来源：runtime_data/trade_gate_pre_execution.json（只读事实 / facts-only）。")

        if snapshot is None:
            st.info(
                "暂无门禁快照（尚未落盘）。它会由 daily_workflow -> TRADER_PLAN_EXPORT 生成并写入。"
            )
            return

        decision_raw = snapshot.get("trade_gate_pre_execution")
        decision: dict[str, Any] = decision_raw if isinstance(decision_raw, dict) else {}

        as_of_date = snapshot.get("as_of_date")
        workflow_id = snapshot.get("workflow_id")
        snapshot_path = snapshot.get("_snapshot_path")

        gate_version_id = decision.get("gate_version_id")
        trade_enabled = decision.get("trade_enabled")
        decision_code = decision.get("decision")
        reason = decision.get("reason")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("as_of_date（计划日）", str(as_of_date) if as_of_date else "N/A")
        with c2:
            st.metric("gate_version_id（门禁版本）", str(gate_version_id) if gate_version_id else "N/A")
        with c3:
            st.metric("decision（决策）", str(decision_code) if decision_code else "N/A")
        with c4:
            st.metric("trade_enabled（是否允许交易）", str(bool(trade_enabled)))

        if workflow_id:
            st.caption(f"workflow_id：{workflow_id}")
        if snapshot_path:
            st.caption(f"文件：{snapshot_path}")
        if reason:
            st.write(f"原因：{reason}")

        evidence_raw = decision.get("evidence")
        evidence: dict[str, Any] = evidence_raw if isinstance(evidence_raw, dict) else {}
        rec_raw = evidence.get("recommendation")
        rec: dict[str, Any] = rec_raw if isinstance(rec_raw, dict) else {}
        if rec:
            st.markdown("**建议（仅作为证据展示，不直接绑定执行）**")
            st.json(rec)

        with st.expander("原始快照（raw snapshot）", expanded=False):
            st.json(snapshot)

    def _render_latest_stock_selection_summary(self) -> None:
        """展示“最近一次每日工作流选股落盘摘要”（只读，不触发计算）。"""
        snapshot = _load_latest_stock_selection_snapshot()
        st.subheader("🎯 每日工作流选股落盘摘要（最近一次）")
        st.caption("数据来源：runtime_data/stock_selection_history/*_stock_selection_by_trader.json（只读事实）。")

        if snapshot is None:
            st.info("暂无选股落盘事实文件。")
            return

        as_of_date = snapshot.get("as_of_date")
        generated_at = snapshot.get("generated_at")
        trace_id = snapshot.get("trace_id")
        snapshot_path = snapshot.get("_snapshot_path")

        by_trader_raw = snapshot.get("stock_selection_by_trader")
        by_trader: dict[str, Any] = by_trader_raw if isinstance(by_trader_raw, dict) else {}

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.metric("as_of_date（快照日）", str(as_of_date) if as_of_date else "N/A")
        with c2:
            st.metric("generated_at（生成时间）", str(generated_at) if generated_at else "N/A")
        with c3:
            st.metric("trader 数", str(len(by_trader)) if by_trader else "0")
        with c4:
            total_selected = 0
            for tt in _EXPECTED_TRADER_TYPES:
                item = by_trader.get(tt)
                if not isinstance(item, dict):
                    continue
                cnt = item.get("selection_count")
                if isinstance(cnt, int):
                    total_selected += cnt
            st.metric("总选中数", str(total_selected))

        if snapshot_path:
            st.caption(f"文件：{snapshot_path}")
        if trace_id:
            st.caption(f"trace_id：{trace_id}")

        rows: list[dict[str, Any]] = []
        for tt in _EXPECTED_TRADER_TYPES:
            item = by_trader.get(tt)
            if not isinstance(item, dict):
                rows.append({"trader_type": tt, "selected_count": 0, "used_moe": False, "selection_kind": ""})
                continue

            sel = item.get("selected_symbols")
            count = item.get("selection_count")
            selected_count = count if isinstance(count, int) else (len(sel) if isinstance(sel, list) else 0)

            diagnostics = item.get("diagnostics")
            selection_kind = ""
            if isinstance(diagnostics, dict):
                selection_kind = str(diagnostics.get("selection_kind") or "")

            rows.append(
                {
                    "trader_type": str(item.get("trader_type") or tt),
                    "selected_count": int(selected_count),
                    "used_moe": bool(item.get("used_moe", False)),
                    "selection_kind": selection_kind,
                }
            )

        cols = st.columns(4)
        for i, row in enumerate(rows[:4]):
            with cols[i]:
                st.metric(label=str(row.get("trader_type") or ""), value=str(row.get("selected_count") or 0))
                if row.get("selection_kind"):
                    st.caption(f"选股口径：{row['selection_kind']}")
                st.caption(f"是否使用 MoE：{row.get('used_moe', False)}")

        if all(int(r.get("selected_count") or 0) == 0 for r in rows):
            st.warning("本次快照中所有 trader 的选股结果均为空（可能是数据缺失/过滤过严/尚未跑通该日期数据链路）。")

        with st.expander("查看摘要表格与样例（只读）", expanded=False):
            st.table(rows)

            for tt in _EXPECTED_TRADER_TYPES:
                item = by_trader.get(tt)
                if not isinstance(item, dict):
                    continue
                sel = item.get("selected_symbols")
                if not isinstance(sel, list) or not sel:
                    continue
                sample = ", ".join(str(x) for x in sel[:10])
                st.caption(f"{tt} 样例(前10): `{sample}`")



# 页面工厂函数
def create_trading_plan_page() -> TradingPlanPage:
    """创建交易计划页面实例

    Returns:
        TradingPlanPage实例
    """
    return TradingPlanPage()
