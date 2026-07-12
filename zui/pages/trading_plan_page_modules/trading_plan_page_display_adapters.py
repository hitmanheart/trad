"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_display_adapters.py
文件名：trading_plan_page_display_adapters.py
文件职责：
- 将 trading_plan 的 diagnostics（facts-only SSOT 证据）转换为 UI 展示口径；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

from typing import Protocol, SupportsFloat, SupportsIndex, runtime_checkable

CONTINUATION_POLICY_DIAGNOSTIC_KEY = "continuation_policy_v1"
CONTINUATION_POLICY_LEGACY_DIAGNOSTIC_KEY = "continuation_shadow_v1"

JsonDict = dict[str, object]


@runtime_checkable
class _TradingPolicyParamsLike(Protocol):
    risk_level: str
    policy_version: str
    target_cash_ratio: float
    max_daily_turnover_buy: float
    max_daily_turnover_sell: float
    entry_delta_score: float
    take_profit_ladder: list[object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _dict_or_none(value: object) -> JsonDict | None:
    return _dict_or_empty(value) if isinstance(value, dict) else None


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_or_zero(value: object) -> int:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsIndex)):
            return int(value)
        if isinstance(value, SupportsFloat):
            return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return 0
    return 0


def _to_float_or_none(value: object) -> float | None:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _market_env_display_from_diagnostics(diagnostics: JsonDict | None) -> JsonDict:
    """将 diagnostics.market_env（SSOT证据）转换为交易计划页的展示口径。

    关键语义：
    - neutral = "震荡/无明显趋势"，不是"没数据"
    - 缺数据/未接入/异常：用 status!=success + reason 表达，并展示为"未知"
    """
    d = diagnostics or {}
    me_raw = d.get("market_env")
    me = _dict_or_empty(me_raw)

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
        # neutral 是合法市场状态：表示"震荡/无明显趋势"，不是"缺数据/未接入"。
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

    # 兜底：保留原始 key，避免 UI 静默"看起来像真的"。
    env_label = env_map.get(env_key, f"未知({env_key})" if env_key else "未知")
    vol_label = vol_map.get(vol_key, "未知")
    trend_label = trend_map.get(trend_key, f"未知({trend_key})" if trend_key else "未知")

    confidence = _to_float_or_none(me.get("confidence"))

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
            except (TypeError, ValueError, OverflowError):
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


def _get_trading_policy_continuation_diagnostic(pol: JsonDict) -> JsonDict:
    continuation = pol.get(CONTINUATION_POLICY_DIAGNOSTIC_KEY)
    if not isinstance(continuation, dict):
        # Historical plan artifacts may still carry the old top-level alias.
        continuation = pol.get(CONTINUATION_POLICY_LEGACY_DIAGNOSTIC_KEY)
    return _dict_or_empty(continuation)


def _trading_policy_display_from_diagnostics(diagnostics: JsonDict | None) -> JsonDict:
    """将 diagnostics.trading_policy（facts-only）转换为交易计划页的展示口径。"""
    d = diagnostics or {}
    raw = d.get("trading_policy")
    pol = _dict_or_empty(raw)
    status = str(pol.get("status") or "").strip().lower()
    if not pol:
        # Backward-compat: old plans may not embed trading_policy. For display only,
        # derive deterministically from market_env + config to avoid operator confusion.
        me_raw = d.get("market_env")
        me = _dict_or_empty(me_raw)
        if str(me.get("status") or "").strip().lower() == "success":
            try:
                from zui.services.trading_plan_operations import derive_policy_params

                derived = derive_policy_params(market_env_evidence=dict(me))
                if not isinstance(derived, tuple) or len(derived) != 3:
                    return {"status": "missing", "source": "diagnostics.trading_policy"}
                params = derived[0]
                if not isinstance(params, _TradingPolicyParamsLike):
                    return {"status": "missing", "source": "diagnostics.trading_policy"}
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
            except (ImportError, AttributeError, TypeError, ValueError, RuntimeError):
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
    budgets_raw = pol.get("budgets")
    budgets = _dict_or_empty(budgets_raw)
    thresholds_raw = pol.get("thresholds")
    thresholds = _dict_or_empty(thresholds_raw)
    continuation = _get_trading_policy_continuation_diagnostic(pol)
    continuation_summary_raw = continuation.get("summary")
    continuation_summary = _dict_or_empty(continuation_summary_raw)
    continuation_effects_raw = pol.get("effects")
    continuation_effects = _dict_or_empty(continuation_effects_raw)
    held_symbol_count = _int_or_zero(continuation_summary.get("held_symbol_count"))
    strong_count = _int_or_zero(continuation_summary.get("strong_confirmed_count"))
    watch_count = _int_or_zero(continuation_summary.get("candidate_watch_count"))
    slowdown_applied = _int_or_zero(continuation_effects.get("take_profit_slowdown_applied_symbols"))
    slowdown_symbols = [
        str(item)
        for item in _list_or_empty(continuation_effects.get("take_profit_slowdown_symbol_list"))
        if str(item).strip()
    ]
    continuation_summary_line = None
    if continuation or continuation_effects:
        continuation_summary_line = (
            f"v3.2续航摘要：held={held_symbol_count}｜strong={strong_count}｜watch={watch_count}"
            f"｜slowdown_applied={slowdown_applied}"
        )
        if slowdown_symbols:
            continuation_summary_line += f"｜symbols={','.join(slowdown_symbols)}"
    return {
        "status": "success",
        "policy_version": pol.get("policy_version"),
        "risk_level": rl_map.get(rl, f"未知({rl})" if rl else "未知"),
        "risk_level_raw": rl,
        "target_cash_ratio": budgets.get("target_cash_ratio"),
        "max_daily_turnover_buy": budgets.get("max_daily_turnover_buy"),
        "max_daily_turnover_sell": budgets.get("max_daily_turnover_sell"),
        "entry_delta_score": thresholds.get("entry_delta_score"),
        "take_profit_ladder": thresholds.get("take_profit_ladder"),
        "continuation_summary_line": continuation_summary_line,
        "continuation_summary": continuation_summary,
        "continuation_effects": continuation_effects,
        "source": "diagnostics.trading_policy",
    }


def _local_market_data_preflight_display_from_diagnostics(diagnostics: JsonDict | None) -> JsonDict:
    """将 diagnostics.local_market_data_preflight（facts-only）转换为交易计划页展示口径。

    关键语义（赚钱语义的底座）：
    - 这是"本地 SSOT 覆盖预检"，用于保证计划生成/离线评估可回放、可解释；不触发任何下载。
    - status=error 通常意味着：本地数据缺口过大（缺文件/落后/短股超阈值）-> 计划生成链路应 fail-fast。
    """
    d = diagnostics or {}
    raw = d.get("local_market_data_preflight")
    pf = _dict_or_empty(raw)
    artifacts_raw = d.get("local_market_data_preflight_artifacts")
    artifacts = _dict_or_empty(artifacts_raw)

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
    pre = _dict_or_none(pre_obj)
    pfe_obj = pf.get("preflight_error")
    pfe = _dict_or_none(pfe_obj)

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
