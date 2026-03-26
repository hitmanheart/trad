"""
文件路径：share/utils/stock_selection_moe_weekly_compare_service_helpers.py
文件名：stock_selection_moe_weekly_compare_service_helpers.py
文件职责：
- 收口 `stock_selection_moe_weekly_compare_service.py` 的低风险纯 helper；
- 保持主服务文件作为稳定入口，不改变周对照报告的业务语义。
"""

from __future__ import annotations

from typing import Any


def safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def stable_int_seed(parts: list[str]) -> int:
    import hashlib

    raw = "|".join([str(x) for x in (parts or [])]).encode("utf-8", errors="ignore")
    h = hashlib.md5(raw).hexdigest()
    return int(h[:8], 16)


def pick_random_topk(*, symbols: list[str], k: int, seed: int) -> list[str]:
    import random

    syms = [str(s) for s in (symbols or []) if str(s).strip()]
    if k <= 0 or not syms:
        return []
    r = random.Random(int(seed))
    return list(r.sample(syms, int(min(int(k), len(syms)))))


def topk_ssot_stage1(*, trader_type: str) -> int:
    tt = str(trader_type or "").lower().strip()
    if tt == "stable":
        return 12
    if tt == "trend":
        return 18
    if tt == "opportunistic":
        return 25
    if tt == "explorer":
        return 30
    return 20


def calc_equal_weight_turnover(prev: list[str] | None, curr: list[str] | None) -> dict[str, Any]:
    prev_set = {str(s) for s in (prev or []) if str(s).strip()}
    curr_set = {str(s) for s in (curr or []) if str(s).strip()}
    entered = sorted(curr_set - prev_set)
    exited = sorted(prev_set - curr_set)
    union = len(prev_set | curr_set)
    turnover = float((len(entered) + len(exited)) / union) if union > 0 else 0.0
    return {
        "turnover": float(turnover),
        "entered": entered,
        "exited": exited,
        "prev_count": int(len(prev_set)),
        "curr_count": int(len(curr_set)),
    }


def equal_weight(symbols: list[str]) -> dict[str, float]:
    syms = [str(s) for s in (symbols or []) if str(s).strip()]
    if not syms:
        return {}
    weight = 1.0 / float(len(syms))
    return {str(s): float(weight) for s in syms}


def extract_engine_facts(v: Any) -> dict[str, Any]:
    if isinstance(v, dict):
        return dict(v)
    facts = getattr(v, "facts", None)
    if isinstance(facts, dict):
        return dict(facts)
    metadata = getattr(v, "metadata", None)
    if isinstance(metadata, dict):
        engine_facts = metadata.get("engine_facts")
        if isinstance(engine_facts, dict):
            merged = dict(engine_facts)
            engine = metadata.get("engine")
            if engine is not None and "engine" not in merged:
                merged["engine"] = engine
            return merged
    result = getattr(v, "result", None)
    if isinstance(result, dict):
        return dict(result)
    return {}


def extract_engine_name(v: Any) -> str:
    if isinstance(v, dict):
        name = v.get("engine")
    else:
        name = getattr(v, "engine", None)
    return str(name or extract_engine_facts(v).get("engine") or "").strip()


def extract_last_portfolio_value(raw: Any) -> float | None:
    facts = extract_engine_facts(raw)
    for key in ("last_portfolio_value", "portfolio_value", "final_capital", "ending_capital"):
        try:
            value = facts.get(key)
            if value is not None:
                return float(value)
        except Exception:
            continue
    portfolio_history = getattr(raw, "portfolio_history", None)
    if isinstance(portfolio_history, list):
        for row in reversed(portfolio_history):
            if not isinstance(row, dict):
                continue
            try:
                value = row.get("portfolio_value")
                if value is not None:
                    return float(value)
            except Exception:
                continue
    return None


def summarize_order_rejections(raw: Any) -> dict[str, Any]:
    orders = raw.get("order_history") if isinstance(raw, dict) else extract_engine_facts(raw).get("order_history")
    if not isinstance(orders, list):
        trade_history = getattr(raw, "trade_history", None)
        if isinstance(trade_history, list):
            orders = trade_history
    rows = orders if isinstance(orders, list) else []
    rejected = 0
    reject_reasons: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        status = str(row.get("status") or "").strip().lower()
        if status not in {"rejected", "reject", "failed"}:
            continue
        rejected += 1
        reason = str(row.get("reason") or row.get("reject_reason") or "unknown").strip() or "unknown"
        reject_reasons[reason] = int(reject_reasons.get(reason, 0) + 1)
    return {
        "rejected_count": int(rejected),
        "reject_reason_counts": reject_reasons,
    }
