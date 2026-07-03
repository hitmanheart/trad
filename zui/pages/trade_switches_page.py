"""
文件路径：zui/pages/trade_switches_page.py
文件名：trade_switches_page.py
文件职责：交易「固定策略状态/关键阈值」面板（只读）。

设计约束：
- 只展示真实 SSOT 配置与落盘事实（facts-only）；缺失就空态，不做模拟。
- 不在 UI 中提供「写配置/改开关」的入口（避免误操作与脑裂）。
"""

from __future__ import annotations

import importlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import pandas as pd
import streamlit as st

from zinfra.logging import get_logger
from zui.base import ZBasePage
from zui.pages.trading_plan_page import (
    _build_formal_plan_status_for_as_of_date,
)


class _UnifiedConfigV2Like(Protocol):
    def get_raw_config_data(self) -> object: ...

    def get_config_value(self, key_path: str, default: object = None) -> object: ...

try:
    _unified_config_v2: object | None = importlib.import_module("config.unified_config_v2")
except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
    _unified_config_v2 = None

logger = get_logger(__name__)


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _get_raw_config() -> dict[str, Any]:
    """SSOT: config/config.json via unified_config manager (deepcopy)."""
    try:
        if _unified_config_v2 is None:
            raise ImportError("config.unified_config_v2 unavailable")

        config_module = cast(_UnifiedConfigV2Like, _unified_config_v2)
        raw = config_module.get_raw_config_data()
        return raw if isinstance(raw, dict) else {}
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        logger.warning("读取 raw config 失败: %s", exc)
        return {}


def _get_config_value(key_path: str, default: object = None) -> object:
    try:
        if _unified_config_v2 is None:
            raise ImportError("config.unified_config_v2 unavailable")

        config_module = cast(_UnifiedConfigV2Like, _unified_config_v2)
        return config_module.get_config_value(key_path, default)
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return default


def _has_key(raw: dict[str, Any], key_path: str) -> bool:
    cur: object = raw
    for part in str(key_path).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur.get(part)
    return True


@dataclass(frozen=True)
class SwitchRow:
    switch_id: str
    current_value: str
    configured: bool
    effect: str
    notes: str


def _build_switch_rows(raw_cfg: dict[str, Any]) -> list[SwitchRow]:
    def _v(key: str, default: object) -> object:
        return _get_config_value(key, default)

    rows: list[SwitchRow] = []

    # 交易融合/Team Gate（影响 default/team 的信号融合口径；不等于最终仓位/最终预算）
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_mode",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_mode", "shadow")),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_mode"),
            effect="是否将「市场环境 -> Trader 权重策略」应用到 default/team 的信号融合：off=不用；shadow=只记录诊断不改行为；apply=会影响默认团队计划的融合权重，但不直接等于最终仓位/席位预算",
            notes="当前生产固定路线=apply；off/shadow 仅保留给离线回放/测试对照。已内置门禁：样本不足/过旧会自动 no-op；仍建议周度治理报告关注长期是否变差。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_min_samples",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_min_samples", 5)),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_min_samples"),
            effect="policy 需要至少多少样本才允许 apply（样本不足时 multiplier=1.0）",
            notes="这是固定阈值，不是日常人工开关；数值越大越稳健但更难触发，过小可能受噪声影响。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_clip",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_clip", 0.25)),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_clip"),
            effect="apply 时 multiplier 偏离 1.0 的最大幅度（例如 0.25 => 0.75~1.25）",
            notes="这是固定阈值，不是日常人工开关；用于防极端权重导致过拟合/爆仓式倾斜。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.market_env_weight_policy_max_window_end_lag_days",
            current_value=str(_v("trading_plan_generation.market_env_weight_policy_max_window_end_lag_days", 21)),
            configured=_has_key(raw_cfg, "trading_plan_generation.market_env_weight_policy_max_window_end_lag_days"),
            effect="policy 最新 window_end 距离今天太久则不允许 apply（只做 no-op）",
            notes="这是固定阈值，不是日常人工开关；用于避免「旧环境-权重关系」被误用于新行情。",
        )
    )

    # 数据门禁（直接影响 plan 是否 fail-fast / 是否输出误导性计划）
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.enable_local_market_data_preflight",
            current_value=str(_v("trading_plan_generation.enable_local_market_data_preflight", True)),
            configured=_has_key(raw_cfg, "trading_plan_generation.enable_local_market_data_preflight"),
            effect="是否启用本地行情数据门禁：缺数据/短历史过多时 fail-fast，避免输出假计划",
            notes="当前生产固定路线=True；不建议关闭。否则会把「缺数据」问题静默吞掉。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.local_market_data_max_insufficient_history_symbols",
            current_value=str(_v("trading_plan_generation.local_market_data_max_insufficient_history_symbols", 2)),
            configured=_has_key(raw_cfg, "trading_plan_generation.local_market_data_max_insufficient_history_symbols"),
            effect="最多允许剔除多少只「历史不足」的股票；超出则 fail-fast",
            notes="这是固定阈值，不是日常人工开关；值越小越严格，过小可能导致计划生成中断更频繁。",
        )
    )
    rows.append(
        SwitchRow(
            switch_id="trading_plan_generation.local_market_data_max_behind_symbols",
            current_value=str(_v("trading_plan_generation.local_market_data_max_behind_symbols", 2)),
            configured=_has_key(raw_cfg, "trading_plan_generation.local_market_data_max_behind_symbols"),
            effect="最多允许剔除多少只「行情落后于 as_of_date」的股票；超出则 fail-fast",
            notes="这是固定阈值，不是日常人工开关；与每日数据补齐/一致性校验联动使用更有效。",
        )
    )

    # 选股层（影响 trader signals 的输入质量；间接影响交易）
    rows.append(
        SwitchRow(
            switch_id="stock_selector.lgbm_ranker_enabled",
            current_value=str(_v("stock_selector.lgbm_ranker_enabled", False)),
            configured=_has_key(raw_cfg, "stock_selector.lgbm_ranker_enabled"),
            effect="选股是否启用 LGBM Ranker（会影响 stock_selection_snapshot 与下游 Trader 的候选输入）",
            notes="选股对比/冻结由 fix-xuangu-2/3 管理；不作为交易计划生产运行时开关，此处只展示当前配置。",
        )
    )

    return rows


def _load_latest_default_plan() -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]:
    """Load latest reports/trader_plans/<day>/formal team plan (facts-only)."""
    from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path

    root = Path("reports") / "trader_plans"
    if not root.exists():
        return None, None, None
    days = sorted([p for p in root.iterdir() if p.is_dir() and len(p.name) == 10 and p.name[4] == "-" and p.name[7] == "-"])
    if not days:
        return None, None, None
    latest = None
    plan_path = None
    for candidate in reversed(days):
        resolved = resolve_current_formal_team_plan_path(candidate)
        if resolved is None:
            continue
        latest = candidate
        plan_path = resolved
        break
    if latest is None:
        return None, None, None
    payload = _try_read_json_dict(plan_path) if plan_path is not None else None
    plan_status = _build_formal_plan_status_for_as_of_date(
        plan_root=root,
        as_of_date=latest.name,
    )
    return latest.name, payload, plan_status


def _load_stock_name_map_for_ui() -> dict[str, str]:
    """Best-effort load stock code -> Chinese name for read-only UI display."""
    basic_dir = Path("trad_data") / "unified" / "raw" / "stock" / "basic"
    candidates = sorted(basic_dir.glob("stock_basic_*.csv"), reverse=True) if basic_dir.exists() else []
    if not candidates:
        fallback = Path("trad_data") / "unified" / "stock_basic.csv"
        candidates = [fallback] if fallback.exists() else []
    for path in candidates:
        try:
            df = pd.read_csv(path, usecols=lambda col: str(col) in {"ts_code", "symbol", "name"})
        except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError):
            continue
        if df is None or df.empty or "name" not in df.columns:
            continue
        code_col = "ts_code" if "ts_code" in df.columns else "symbol" if "symbol" in df.columns else ""
        if not code_col:
            continue
        out: dict[str, str] = {}
        for row in df[[code_col, "name"]].dropna(subset=[code_col]).itertuples(index=False):
            code = str(getattr(row, code_col) or "").strip()
            name = str(row.name or "").strip()
            if code:
                out[code] = name
        if out:
            return out
    return {}


def _format_money(value: object) -> str:
    number = _to_float(value)
    if number is None:
        number = 0.0
    return f"{number:,.2f}"


def _format_pct(value: object) -> str:
    number = _to_float(value)
    if number is None:
        return "-"
    return f"{number * 100:.1f}%"


def _to_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, (str, bytes, int, float)):
            return float(value)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def _dict_or_empty(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _humanize_plan_status(status: object) -> str:
    mapping = {
        "ready": "已生成可读计划",
        "success": "已生成可读计划",
        "ok": "已生成可读计划",
        "no_signals": "没有新的交易信号",
        "risk_blocked": "被风险规则阻止",
        "failed": "生成失败",
        "error": "生成失败",
    }
    text = str(status or "").strip()
    return mapping.get(text, text or "未知")


def _humanize_runtime_status(status: object) -> str:
    mapping = {
        "ok": "正常",
        "ready": "已就绪",
        "success": "成功",
        "completed": "已完成",
        "applied": "已应用",
        "apply": "已应用",
        "pass": "通过",
        "passed": "通过",
        "skip": "已跳过",
        "skipped": "已跳过",
        "noop": "未生效（保持原样）",
        "blocked": "被阻止",
        "warning": "需关注",
        "missing": "缺失",
        "failed": "失败",
        "error": "错误",
    }
    text = str(status or "").strip()
    return mapping.get(text, text or "未知")


def _humanize_team_scope(scope: object) -> str:
    mapping = {
        "default_team": "默认团队计划",
        "default": "默认团队计划",
        "team": "团队计划",
        "formal_team": "正式团队计划",
    }
    text = str(scope or "").strip()
    return mapping.get(text, text or "-")


def _humanize_weights_source_mode(mode: object) -> str:
    mapping = {
        "offline_eval_applied": "离线评估权重已接入",
        "market_env_policy": "市场环境权重策略",
        "static": "固定权重",
        "fallback": "回退权重",
        "default": "默认权重",
    }
    text = str(mode or "").strip()
    return mapping.get(text, text or "-")


def _humanize_market_env_mode(mode: object) -> str:
    mapping = {
        "apply": "正式应用",
        "shadow": "只记诊断，不改计划",
        "off": "关闭",
    }
    text = str(mode or "").strip()
    return mapping.get(text, text or "-")


def _build_runtime_fact_rows(
    *,
    policy: dict[str, Any] | None,
    offline_eval: dict[str, Any] | None,
    weights: dict[str, Any] | None,
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if isinstance(policy, dict):
        rows.append(
            {
                "事实项": "MarketEnv 权重策略",
                "状态": _humanize_runtime_status(policy.get("status")),
                "关键日期/窗口": str(policy.get("window_end_latest") or policy.get("window_end") or "-"),
                "生成时间": str(policy.get("generated_at") or "-"),
                "人话说明": "市场环境对各 Trader 融合权重的建议来源；过旧或样本不足时应自动 no-op。",
                "SSOT": "runtime_data/market_env_trader_weight_policy_last.json",
            }
        )
    else:
        rows.append(
            {
                "事实项": "MarketEnv 权重策略",
                "状态": "未生成",
                "关键日期/窗口": "-",
                "生成时间": "-",
                "人话说明": "未找到 policy_last，说明该辅助证据当前不可用或尚未生成。",
                "SSOT": "runtime_data/market_env_trader_weight_policy_last.json",
            }
        )

    if isinstance(offline_eval, dict):
        rows.append(
            {
                "事实项": "离线评估",
                "状态": _humanize_runtime_status(offline_eval.get("status")),
                "关键日期/窗口": str(offline_eval.get("window_end") or offline_eval.get("as_of_date") or "-"),
                "生成时间": str(offline_eval.get("generated_at") or "-"),
                "人话说明": "用于回看交易计划在历史窗口中的表现；不是实时下单指令。",
                "SSOT": "runtime_data/trading_plan_offline_eval_last.json",
            }
        )
    else:
        rows.append(
            {
                "事实项": "离线评估",
                "状态": "未生成",
                "关键日期/窗口": "-",
                "生成时间": "-",
                "人话说明": "未找到 offline_eval_last，说明近期没有可展示的离线评估摘要。",
                "SSOT": "runtime_data/trading_plan_offline_eval_last.json",
            }
        )

    if isinstance(weights, dict):
        rows.append(
            {
                "事实项": "当前融合权重",
                "状态": _humanize_runtime_status(weights.get("status")),
                "关键日期/窗口": str(weights.get("window_end") or weights.get("as_of_date") or "-"),
                "生成时间": str(weights.get("generated_at") or "-"),
                "人话说明": "展示最近一次团队融合权重快照；用于解释正式团队计划的信号融合口径。",
                "SSOT": "runtime_data/trading_plan_arbitration_weights_last.json",
            }
        )
    else:
        rows.append(
            {
                "事实项": "当前融合权重",
                "状态": "未生成",
                "关键日期/窗口": "-",
                "生成时间": "-",
                "人话说明": "未找到 weights_last，页面只能显示配置和计划文件里已有的权重字段。",
                "SSOT": "runtime_data/trading_plan_arbitration_weights_last.json",
            }
        )
    return rows


def _build_default_plan_readable_snapshot(
    day: str,
    plan: dict[str, Any],
    *,
    stock_name_map: dict[str, str] | None = None,
    formal_plan_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    formal_status = formal_plan_status if isinstance(formal_plan_status, dict) else {}
    trading_plan = _dict_or_empty(plan.get("trading_plan"))
    diagnostics = _dict_or_empty(plan.get("diagnostics"))
    team_gate = _dict_or_empty(diagnostics.get("team_gate"))
    trade_gate = _dict_or_empty(plan.get("trade_gate"))
    orders = _list_or_empty(trading_plan.get("orders"))

    status_raw = trading_plan.get("status", plan.get("status"))
    total_value = trading_plan.get("total_value", plan.get("total_value", 0))
    weights = _dict_or_empty(team_gate.get("weights_by_trader"))
    weights_text = "；".join([f"{str(k)}={_format_pct(v)}" for k, v in sorted(weights.items())]) if weights else "-"

    summary_rows = [
        {
            "项目": "计划日期",
            "当前事实": day,
            "人话说明": "最近一次落盘的正式团队计划日期。",
        },
        {
            "项目": "正式状态",
            "当前事实": str(formal_status.get("today_formal_plan_status_kind") or "unknown"),
            "人话说明": "这里同时结合正式计划文件与 trader_plan_export 任务历史读取；用于区分正常存在、后补恢复和真正缺失。",
        },
        {
            "项目": "计划状态",
                "当前事实": _humanize_plan_status(status_raw),
                "人话说明": f"原始状态码：{status_raw or '-'}。",
            },
        {
            "项目": "订单数量",
            "当前事实": f"{len([row for row in orders if isinstance(row, dict)])} 条",
            "人话说明": "本次计划真正准备执行/展示的订单条数。",
        },
        {
            "项目": "计划金额",
            "当前事实": _format_money(total_value),
            "人话说明": "计划内订单金额合计；不是账户总资产。",
        },
        {
            "项目": "Team Gate 作用范围",
            "当前事实": _humanize_team_scope(team_gate.get("scope")),
            "人话说明": f"Team Gate 主要约束团队席位和信号融合口径；原始字段：{team_gate.get('scope') or '-'}。",
        },
        {
            "项目": "权重来源模式",
            "当前事实": _humanize_weights_source_mode(team_gate.get("weights_source_mode")),
            "人话说明": f"说明本次正式团队计划融合权重的主来源；原始字段：{team_gate.get('weights_source_mode') or '-'}。",
        },
        {
            "项目": "Trader 权重",
            "当前事实": weights_text,
            "人话说明": "各 Trader 在正式团队计划信号融合中的相对权重；当前权重先由离线评估表现生成，再做平滑和单次变化上限约束。",
        },
        {
            "项目": "Trade Gate",
            "当前事实": _humanize_runtime_status(trade_gate.get("status") or trade_gate.get("decision")),
            "人话说明": f"交易执行前的门禁状态；原始字段：{trade_gate.get('status') or trade_gate.get('decision') or '-'}。",
        },
    ]
    market_env_bias = _dict_or_empty(team_gate.get("market_env_bias"))
    if market_env_bias:
        mode = str(market_env_bias.get("mode") or "-")
        status = str(market_env_bias.get("status") or "-")
        reason = str(market_env_bias.get("reason") or market_env_bias.get("apply_candidate_reason") or "-")
        summary_rows.append(
            {
                "项目": "MarketEnv 是否改权重",
                "当前事实": f"{_humanize_market_env_mode(mode)}；{_humanize_runtime_status(status)}",
                "人话说明": (
                    "MarketEnv 权重策略只有在正式应用且门禁通过时才会改权重；"
                    f"原始字段：mode={mode or '-'}，status={status or '-'}；本次原因：{reason}。"
                ),
            }
        )

    order_rows: list[dict[str, Any]] = []
    name_map = stock_name_map if isinstance(stock_name_map, dict) else {}
    for row in orders[:12]:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or row.get("code") or "-")
        order_rows.append(
            {
                "股票代码": symbol,
                "股票名称": name_map.get(symbol, ""),
                "动作": str(row.get("action") or row.get("side") or "-"),
                "数量": row.get("quantity") or row.get("shares") or "-",
                "价格": row.get("price") or row.get("limit_price") or "-",
                "金额": _format_money(row.get("value") or row.get("amount") or row.get("order_value")),
                "原因": str(row.get("reason") or row.get("note") or row.get("signal_reason") or "-"),
            }
        )

    raw_snapshot = {
        "plan_status": status_raw,
        "team_gate": {
            k: team_gate.get(k)
            for k in [
                "scope",
                "weights_source_mode",
                "weights_by_trader",
                "market_env_bias",
            ]
            if k in team_gate
        },
        "trade_gate": trade_gate if trade_gate else plan.get("trade_gate"),
    }
    return {
        "summary_rows": summary_rows,
        "order_rows": order_rows,
        "raw_snapshot": raw_snapshot,
    }


class TradeSwitchesPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="trade_switches", title="🎛️ 交易固定策略状态（只读）")

    def _initialize_impl(self) -> None:  # noqa: D401
        return None

    def _start_impl(self) -> None:
        return None

    def _stop_impl(self) -> None:
        return None

    def render_content(self) -> None:
        st.info("这是只读页面：展示真实 SSOT 配置与运行落盘事实，避免靠人记开关；这里只展示当前固定策略状态，不是人工日常切换入口。")
        st.info(
            "当前固定路线：`market_env_weight_policy_mode=apply`、`enable_local_market_data_preflight=True`；"
            "其余阈值项是固定配置，不是给人每天开/关的操作项。`off/shadow` 仅保留给离线回放/测试对照。"
        )

        raw_cfg = _get_raw_config()
        rows = _build_switch_rows(raw_cfg)
        df = pd.DataFrame(
            [
                {
                    "配置路径（底层字段）": r.switch_id,
                    "当前值": r.current_value,
                    "是否显式配置": "是" if r.configured else "否（使用默认值）",
                    "作用范围（人话）": r.effect,
                    "备注/风险": r.notes,
                }
                for r in rows
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.subheader("运行时事实（用来判断开关是否真在起作用）")

        pol = _try_read_json_dict(Path("runtime_data") / "market_env_trader_weight_policy_last.json")
        off = _try_read_json_dict(Path("runtime_data") / "trading_plan_offline_eval_last.json")
        w = _try_read_json_dict(Path("runtime_data") / "trading_plan_arbitration_weights_last.json")
        pol_payload = pol if isinstance(pol, dict) else {}
        off_payload = off if isinstance(off, dict) else {}
        weights_payload = w if isinstance(w, dict) else {}
        runtime_rows = _build_runtime_fact_rows(policy=pol, offline_eval=off, weights=w)
        st.dataframe(pd.DataFrame(runtime_rows), use_container_width=True, hide_index=True)
        with st.expander("开发用原始运行时字段（保留事实追溯）", expanded=False):
            st.json(
                {
                    "market_env_trader_weight_policy_last": {
                        k: pol_payload.get(k)
                        for k in ["generated_at", "window_end_latest", "window_end", "status", "facts_only"]
                        if k in pol_payload
                    },
                    "trading_plan_offline_eval_last": {
                        k: off_payload.get(k)
                        for k in ["generated_at", "window_end", "as_of_date", "status", "facts_only"]
                        if k in off_payload
                    },
                    "trading_plan_arbitration_weights_last": {
                        k: weights_payload.get(k)
                        for k in ["generated_at", "window_end", "as_of_date", "status", "facts_only"]
                        if k in weights_payload
                    },
                }
            )

        st.markdown("---")
        st.subheader("🧾 最近一次正式团队计划（事实快照）")
        st.write("这里主要用来核对 Team Gate / Trade Gate 是否真的落到正式团队计划；团队席位预算与总账户拥挤度请结合交易计划页或系统概览页的人话读板查看。")
        day, plan, formal_plan_status = _load_latest_default_plan()
        if day is None or plan is None:
            st.info("未找到 reports/trader_plans/<day>/正式团队计划（final / 正式入口 default 兼容）")
            return

        st.write(f"最近计划日期：{day}")
        formal_status = formal_plan_status if isinstance(formal_plan_status, dict) else {}
        banner_text = str(formal_status.get("today_formal_plan_banner_text") or "").strip()
        banner_level = str(formal_status.get("today_formal_plan_banner_level") or "").strip().lower()
        if banner_text:
            if banner_level == "warning":
                st.warning(banner_text)
            elif banner_level == "error":
                st.error(banner_text)
            else:
                st.success(banner_text)

        readable = _build_default_plan_readable_snapshot(
            day,
            plan,
            stock_name_map=_load_stock_name_map_for_ui(),
            formal_plan_status=formal_plan_status,
        )
        st.dataframe(pd.DataFrame(readable["summary_rows"]), use_container_width=True, hide_index=True)
        order_rows = readable.get("order_rows") if isinstance(readable.get("order_rows"), list) else []
        if order_rows:
            st.markdown("**订单预览（最多 12 条）**")
            st.dataframe(pd.DataFrame(order_rows), use_container_width=True, hide_index=True)
        else:
            st.info("本次正式团队计划没有可展示订单，可能是没有新信号、被门禁阻止，或计划字段未包含订单明细。")
        with st.expander("开发用原始字段（保留事实追溯）", expanded=False):
            st.json(readable["raw_snapshot"])
