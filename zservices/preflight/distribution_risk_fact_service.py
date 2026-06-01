"""
文件路径：zservices/preflight/distribution_risk_fact_service.py
文件名：distribution_risk_fact_service.py
文件职责：
- 为 `fix-yj-1 -> P0-M2/P1-M1` 生成 research-only 的 `distribution_risk_fact` 共享事实层；
- 读取 `distribution_risk_daily_snapshot`，并保守接入 `L1 龙虎榜` 与 `L2 市场/板块确认`；
- 写 `runtime_data/distribution_risk_fact_last.json` 与 history，不接正式交易计划、订单、仓位、RL 或 selector 主链。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)
from zservices.market_env.market_index_risk_facts_service import build_market_index_risk_facts
from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary

SCHEMA_VERSION = "distribution_risk_fact_report_v1"
FACT_SCHEMA_VERSION = "distribution_risk_fact_v1"
PRODUCER_VERSION = "distribution_risk_fact_service_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 30
_DRAGON_TIGER_RELATIVE_DIR = Path("trad_data") / "unified" / "raw" / "dragon_tiger"


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _risk_level_from_score(score: float | None) -> str:
    if score is None:
        return "low"
    if score < 30.0:
        return "low"
    if score < 60.0:
        return "medium"
    if score < 85.0:
        return "high"
    return "critical"


def _confidence_level_from_score(score: float | None) -> str:
    if score is None:
        return "low"
    if score >= 0.70:
        return "high"
    if score >= 0.35:
        return "medium"
    return "low"


def _confidence_score_from_snapshot(row: dict[str, Any]) -> float:
    diagnostics = row.get("diagnostics") if isinstance(row.get("diagnostics"), dict) else {}
    base_score = _coerce_float(diagnostics.get("score_confidence"))
    if base_score is None:
        base_score = _coerce_float(diagnostics.get("label_confidence"))
    if base_score is None:
        base_score = 0.0
    freshness_days = _coerce_float(diagnostics.get("freshness_days")) or 0.0
    return float(max(0.0, min(1.0, base_score - 0.19 * max(0.0, freshness_days))))


def _dedup_keep_order(values: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = str(raw or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _safe_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _resolve_runtime_payload_allow_single_underscore(
    *,
    input_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    target_date = normalize_iso_date(as_of_date)
    hist_dir = input_root / f"{stem}_history"
    last_path = input_root / f"{stem}_last.json"
    if target_date and hist_dir.exists():
        candidates: list[Path] = []
        for pattern in (f"{target_date}__*.json", f"{target_date}_*.json"):
            candidates.extend(sorted(hist_dir.glob(pattern)))
        if candidates:
            payload = try_read_json(candidates[-1])
            if isinstance(payload, dict):
                return payload, candidates[-1].as_posix()
    payload = try_read_json(last_path)
    if isinstance(payload, dict):
        return payload, last_path.as_posix()
    return None, None


def _resolve_selection_snapshot(input_root: Path, as_of_date: str | None) -> dict[str, Any] | None:
    target_date = normalize_iso_date(as_of_date)
    if target_date:
        hist_path = input_root / "stock_selection_history" / f"{target_date}_stock_selection_by_trader.json"
        payload = try_read_json(hist_path)
        if isinstance(payload, dict):
            return payload
    latest = try_read_json(input_root / "stock_selection_by_trader.json")
    if isinstance(latest, dict):
        return latest
    hist_dir = input_root / "stock_selection_history"
    if hist_dir.exists():
        candidates = sorted(hist_dir.glob("*_stock_selection_by_trader.json"))
        if candidates:
            payload = try_read_json(candidates[-1])
            if isinstance(payload, dict):
                return payload
    return None


def _symbols_from_selection_snapshot(selection_snapshot: dict[str, Any] | None) -> list[str]:
    if not isinstance(selection_snapshot, dict):
        return []
    root = (
        selection_snapshot.get("stock_selection_by_trader")
        if isinstance(selection_snapshot.get("stock_selection_by_trader"), dict)
        else {}
    )
    symbols: list[str] = []
    for trader_payload in root.values():
        if not isinstance(trader_payload, dict):
            continue
        selected = trader_payload.get("selected_symbols")
        if not isinstance(selected, list):
            continue
        symbols.extend(str(item) for item in selected if str(item or "").strip())
    return _dedup_keep_order(symbols)


def _symbols_from_account_snapshot(input_root: Path) -> list[str]:
    payload = try_read_json(input_root / "accounting" / "account_snapshot_last.json")
    if not isinstance(payload, dict):
        return []
    positions = payload.get("positions")
    if isinstance(positions, dict):
        return _dedup_keep_order([str(symbol) for symbol in positions if str(symbol or "").strip()])
    if isinstance(positions, list):
        symbols: list[str] = []
        for row in positions:
            if not isinstance(row, dict):
                continue
            symbol = str(row.get("symbol") or row.get("ts_code") or "").strip()
            if symbol:
                symbols.append(symbol)
        return _dedup_keep_order(symbols)
    return []


def _resolve_watch_list(
    *,
    input_root: Path,
    as_of_date: str | None,
    watch_list_symbols: list[str] | None,
    snapshot_symbols: list[str],
) -> tuple[str, list[str]]:
    explicit = _dedup_keep_order([str(item) for item in (watch_list_symbols or []) if str(item or "").strip()])
    if explicit:
        return "explicit_watch_list", explicit
    auto_symbols = _dedup_keep_order(
        _symbols_from_selection_snapshot(_resolve_selection_snapshot(input_root, as_of_date))
        + _symbols_from_account_snapshot(input_root)
    )
    if auto_symbols:
        return "auto_candidate_plus_account", auto_symbols
    return "snapshot_all", _dedup_keep_order(snapshot_symbols)


def _resolve_dragon_tiger_rows(
    *,
    repo_root: Path,
    as_of_date: str | None,
) -> tuple[dict[str, dict[str, str]], str | None]:
    trade_date = normalize_iso_date(as_of_date).replace("-", "")
    if len(trade_date) != 8 or not trade_date.isdigit():
        return {}, None
    path = repo_root / _DRAGON_TIGER_RELATIVE_DIR / f"{trade_date}_dragon_tiger.csv"
    if not path.exists():
        return {}, path.as_posix()
    rows_by_symbol: dict[str, dict[str, str]] = {}
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                symbol = str((row or {}).get("ts_code") or "").strip()
                if not symbol:
                    continue
                rows_by_symbol[symbol] = {str(key): str(value) for key, value in (row or {}).items()}
    except (OSError, csv.Error):
        return {}, path.as_posix()
    return rows_by_symbol, path.as_posix()


def _build_dragon_tiger_component(*, row: dict[str, str] | None, structure_score: float | None) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {
            "score": None,
            "present": None,
            "confidence": 0.0,
            "net_sell_strength": "",
            "high_position_context": "",
            "hit_reasons": [],
            "trade_date": None,
        }

    net_rate = _coerce_float(row.get("net_rate")) or 0.0
    amount_rate = _coerce_float(row.get("amount_rate")) or 0.0
    turnover_rate = _coerce_float(row.get("turnover_rate")) or 0.0
    pct_change = _coerce_float(row.get("pct_change")) or 0.0

    if net_rate >= 0.5 or (net_rate >= 0.35 and amount_rate >= 0.5):
        net_sell_strength = "strong"
        score = 82.0
    elif net_rate >= 0.18 or amount_rate >= 0.25:
        net_sell_strength = "medium"
        score = 58.0
    else:
        net_sell_strength = "weak"
        score = 28.0

    if (structure_score or 0.0) >= 85.0 or ((structure_score or 0.0) >= 60.0 and turnover_rate >= 2.0 and pct_change <= 2.0):
        high_position_context = "high"
        score += 18.0
    elif (structure_score or 0.0) >= 60.0 or turnover_rate >= 1.2:
        high_position_context = "medium"
        score += 8.0
    else:
        high_position_context = "low"

    hit_reasons = ["dragon_tiger_present", f"dragon_tiger_net_sell:{net_sell_strength}"]
    if high_position_context in {"medium", "high"}:
        hit_reasons.append(f"dragon_tiger_high_position_context:{high_position_context}")
    confidence = 0.65
    if net_sell_strength == "strong":
        confidence += 0.12
    elif net_sell_strength == "medium":
        confidence += 0.06
    if high_position_context == "high":
        confidence += 0.08
    elif high_position_context == "medium":
        confidence += 0.03
    return {
        "score": float(min(100.0, score)),
        "present": True,
        "confidence": float(min(1.0, confidence)),
        "net_sell_strength": net_sell_strength,
        "high_position_context": high_position_context,
        "hit_reasons": hit_reasons,
        "trade_date": normalize_iso_date(row.get("trade_date")),
    }


def _build_market_component(
    *,
    market_breadth_payload: dict[str, Any] | None,
    market_breadth_path: str | None,
    sector_payload: dict[str, Any] | None,
    sector_path: str | None,
) -> dict[str, Any]:
    shadow = build_stable_env_shadow_summary(
        market_breadth_crosscheck=market_breadth_payload,
        sector_resonance_shadow=sector_payload,
        market_breadth_source_path=market_breadth_path,
        sector_resonance_source_path=sector_path,
    )
    latest_sector = sector_payload.get("latest") if isinstance(sector_payload, dict) and isinstance(sector_payload.get("latest"), dict) else {}
    resonance = _coerce_float(latest_sector.get("sector_heat_resonance_score"))
    breadth_ratio = _coerce_float(latest_sector.get("sector_breadth_ratio"))
    breadth = _coerce_float((market_breadth_payload or {}).get("breadth"))
    health_state = str((market_breadth_payload or {}).get("health_state") or "").strip().lower()
    crosscheck = (
        (market_breadth_payload or {}).get("market_state_crosscheck")
        if isinstance((market_breadth_payload or {}).get("market_state_crosscheck"), dict)
        else {}
    )
    signal = str(crosscheck.get("signal") or "").strip().upper()

    has_market = isinstance(market_breadth_payload, dict)
    has_sector = isinstance(sector_payload, dict)
    if not has_market and not has_sector:
        return {
            "score": None,
            "confidence": 0.0,
            "relative_isolation_check": "",
            "stable_env_shadow_hint": "",
            "hit_reasons": [],
            "trade_date": None,
        }

    market_strong = signal in {"RED", "DOWN"} or health_state in {"weak", "deteriorating"} or (breadth is not None and breadth <= 0.35)
    market_medium = signal in {"YELLOW", "DIVERGENT"} or (breadth is not None and breadth <= 0.5)
    sector_strong = (resonance is not None and resonance <= -0.2) or (breadth_ratio is not None and breadth_ratio <= 0.3)
    sector_medium = (resonance is not None and resonance < 0.0) or (breadth_ratio is not None and breadth_ratio < 0.45)

    if str(shadow.get("stable_env_shadow_hint") or "") == "risk_off_confirmed" or (market_strong and sector_strong):
        relative_isolation_check = "confirmed"
        score = 58.0
    elif (market_strong or market_medium) and (sector_strong or sector_medium):
        relative_isolation_check = "mixed"
        score = 37.0
    else:
        relative_isolation_check = "isolated"
        score = 10.0

    hit_reasons: list[str] = []
    if market_strong:
        hit_reasons.append("market_breadth_weakness:strong")
    elif market_medium:
        hit_reasons.append("market_breadth_weakness:medium")
    if sector_strong:
        hit_reasons.append("sector_resonance_weakness:strong")
    elif sector_medium:
        hit_reasons.append("sector_resonance_weakness:medium")
    if relative_isolation_check != "isolated":
        hit_reasons.append(f"environment_relative_isolation:{relative_isolation_check}")

    return {
        "score": score,
        "confidence": 0.62 if relative_isolation_check == "confirmed" else 0.56 if relative_isolation_check == "mixed" else 0.3,
        "relative_isolation_check": relative_isolation_check,
        "stable_env_shadow_hint": str(shadow.get("stable_env_shadow_hint") or ""),
        "hit_reasons": hit_reasons,
        "trade_date": normalize_iso_date(
            (market_breadth_payload or {}).get("source_trade_date")
            or (market_breadth_payload or {}).get("as_of_date")
            or (sector_payload or {}).get("source_trade_date")
            or (sector_payload or {}).get("as_of_date")
        ),
    }


def _build_intraday_confirmation_component(*, as_of_date: str, repo_root: Path) -> dict[str, Any]:
    try:
        market_facts = build_market_index_risk_facts(
            as_of_date=str(as_of_date),
            index_daily_dir=repo_root / "trad_data" / "unified" / "raw" / "index" / "daily",
            index_minute_30m_dir=repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m",
        )
    except (OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return {
            "status": "degraded",
            "as_of_date": str(as_of_date),
            "score": None,
            "confidence": 0.0,
            "intraday_confirmation_state": "unknown",
            "index_ready_count": 0,
            "index_required_count": 4,
            "source_path": "",
            "reason": f"market_index_risk_facts_unavailable:{exc}",
            "facts_only": True,
            "no_behavior_change": True,
        }

    minute_read = _safe_dict(market_facts.get("index_minute_30m_read"))
    index_facts = minute_read.get("index_facts") if isinstance(minute_read.get("index_facts"), dict) else {}
    required_symbols = ("000300.SH", "000905.SH", "000852.SH", "399006.SZ")
    ready_count = 0
    confirmed_down_count = 0
    confirmed_up_count = 0
    session_states: dict[str, str] = {}
    session_trade_date = ""
    for symbol in required_symbols:
        payload = _safe_dict(index_facts.get(symbol))
        session_facts = _safe_dict(payload.get("session_facts"))
        state = str(session_facts.get("session_direction_state") or "unknown")
        session_states[symbol] = state
        if str(payload.get("status") or "") == "ready" and str(session_facts.get("status") or "") == "ready":
            ready_count += 1
            session_trade_date = str(session_facts.get("session_date") or session_trade_date)
        if state == "confirmed_down":
            confirmed_down_count += 1
        elif state == "confirmed_up":
            confirmed_up_count += 1

    if ready_count < len(required_symbols):
        confirmation_state = "mixed" if ready_count >= 2 else "isolated"
        score = 36.0 if ready_count >= 2 else None
        confidence = 0.44 if ready_count >= 2 else 0.0
        reason = "index_minute_30m_coverage_partial"
    elif confirmed_down_count >= 3 and confirmed_up_count == 0:
        confirmation_state = "confirmed_risk_off"
        score = 72.0
        confidence = 0.78
        reason = "index_minute_30m_broad_down_bias"
    elif confirmed_up_count >= 3 and confirmed_down_count == 0:
        confirmation_state = "confirmed_risk_on"
        score = 68.0
        confidence = 0.78
        reason = "index_minute_30m_broad_up_bias"
    elif confirmed_down_count >= 2 or confirmed_up_count >= 2:
        confirmation_state = "mixed"
        score = 45.0
        confidence = 0.56
        reason = "index_minute_30m_direction_mixed"
    else:
        confirmation_state = "isolated"
        score = 22.0
        confidence = 0.32
        reason = "index_minute_30m_direction_isolated"

    return {
        "status": "ready" if ready_count == len(required_symbols) else "degraded",
        "as_of_date": str(as_of_date),
        "trade_date": session_trade_date or str(as_of_date),
        "score": score,
        "confidence": confidence,
        "intraday_confirmation_state": confirmation_state,
        "index_ready_count": ready_count,
        "index_required_count": len(required_symbols),
        "session_direction_states": session_states,
        "source_path": str((repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m").as_posix()),
        "reason": reason,
        "facts_only": True,
        "no_behavior_change": True,
    }


def _merge_fact_scores(
    *,
    structure_score: float | None,
    structure_confidence: float,
    dragon_tiger_component: dict[str, Any],
    market_component: dict[str, Any],
) -> tuple[float | None, float]:
    if structure_score is None:
        return None, 0.0

    dragon_score = _coerce_float(dragon_tiger_component.get("score"))
    market_score = _coerce_float(market_component.get("score"))
    risk_score = float(structure_score)
    confidence_score = float(structure_confidence)

    if dragon_score is not None:
        confidence_score += float(dragon_tiger_component.get("confidence") or 0.0) * 0.12
        if dragon_score >= 75.0 and structure_score >= 60.0:
            risk_score = max(risk_score, 76.0)
            if market_score is not None and market_score >= 50.0 and str(market_component.get("relative_isolation_check") or "") == "confirmed":
                risk_score = max(risk_score, 90.0)
        elif dragon_score >= 50.0 and structure_score >= 60.0:
            risk_score = max(risk_score, 68.0)
        elif dragon_score >= 50.0:
            risk_score = max(risk_score, 52.0)
    if market_score is not None:
        confidence_score += float(market_component.get("confidence") or 0.0) * 0.08
        if market_score >= 35.0 and dragon_score is not None and dragon_score >= 50.0 and structure_score >= 60.0:
            risk_score = max(risk_score, 74.0)

    if dragon_score is None or dragon_score < 50.0:
        risk_score = min(risk_score, 82.0)
    return float(min(100.0, risk_score)), float(min(1.0, confidence_score))


def _build_fact_row(
    *,
    symbol: str,
    row: dict[str, Any],
    dragon_tiger_row: dict[str, str] | None,
    market_breadth_payload: dict[str, Any] | None,
    market_breadth_path: str | None,
    sector_payload: dict[str, Any] | None,
    sector_path: str | None,
    intraday_confirmation_component: dict[str, Any] | None,
) -> dict[str, Any]:
    diagnostics = row.get("diagnostics") if isinstance(row.get("diagnostics"), dict) else {}
    structure_score = _coerce_float(row.get("structure_distribution_risk_score"))
    structure_confidence = _confidence_score_from_snapshot(row)
    dragon_tiger_component = _build_dragon_tiger_component(
        row=dragon_tiger_row,
        structure_score=structure_score,
    )
    market_component = _build_market_component(
        market_breadth_payload=market_breadth_payload,
        market_breadth_path=market_breadth_path,
        sector_payload=sector_payload,
        sector_path=sector_path,
    )
    risk_score, confidence_score = _merge_fact_scores(
        structure_score=structure_score,
        structure_confidence=structure_confidence,
        dragon_tiger_component=dragon_tiger_component,
        market_component=market_component,
    )
    hit_reasons = _dedup_keep_order(
        [
            *[str(item) for item in (diagnostics.get("risk_flags") or []) if str(item).strip()],
            *list(dragon_tiger_component.get("hit_reasons") or []),
            *list(market_component.get("hit_reasons") or []),
        ]
    )
    intraday_state = (
        str(intraday_confirmation_component.get("intraday_confirmation_state") or "")
        if isinstance(intraday_confirmation_component, dict)
        else ""
    )
    if intraday_state and intraday_state != "isolated":
        hit_reasons = _dedup_keep_order([*hit_reasons, f"market_intraday_confirmation:{intraday_state}"])
    freshness_days = _coerce_float(diagnostics.get("freshness_days"))
    return {
        "schema_version": FACT_SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "ts_code": str(symbol),
        "symbol": str(symbol),
        "risk_score": risk_score,
        "risk_level": _risk_level_from_score(risk_score),
        "confidence_score": confidence_score,
        "confidence_level": _confidence_level_from_score(confidence_score),
        "structure_distribution_risk_score": structure_score,
        "dragon_tiger_sell_pressure_score": _coerce_float(dragon_tiger_component.get("score")),
        "market_confirmation_score": _coerce_float(market_component.get("score")),
        "market_intraday_confirmation_score": _coerce_float(
            intraday_confirmation_component.get("score") if isinstance(intraday_confirmation_component, dict) else None
        ),
        "data_freshness": int(freshness_days) if freshness_days is not None else None,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "source_dates": {
            "structure_trade_date": normalize_iso_date(row.get("source_trade_date") or row.get("as_of_date")),
            "dragon_tiger_trade_date": normalize_iso_date(dragon_tiger_component.get("trade_date")),
            "market_trade_date": normalize_iso_date(market_component.get("trade_date")),
            "market_intraday_confirmation_trade_date": normalize_iso_date(
                intraday_confirmation_component.get("trade_date") if isinstance(intraday_confirmation_component, dict) else None
            ),
        },
        "metadata": {
            "fact_mode": "multi_source_research_only"
            if dragon_tiger_component.get("score") is not None
            or market_component.get("score") is not None
            or (isinstance(intraday_confirmation_component, dict) and intraday_confirmation_component.get("score") is not None)
            else "structure_only",
            "dragon_tiger_present": dragon_tiger_component.get("present"),
            "net_sell_strength": str(dragon_tiger_component.get("net_sell_strength") or ""),
            "high_position_context": str(dragon_tiger_component.get("high_position_context") or ""),
            "relative_isolation_check": str(market_component.get("relative_isolation_check") or ""),
            "market_intraday_confirmation_state": str(
                intraday_confirmation_component.get("intraday_confirmation_state") if isinstance(intraday_confirmation_component, dict) else ""
            ),
            "market_intraday_confirmation_reason": str(
                intraday_confirmation_component.get("reason") if isinstance(intraday_confirmation_component, dict) else ""
            ),
            "market_intraday_confirmation_session_direction_states": (
                dict(intraday_confirmation_component.get("session_direction_states") or {})
                if isinstance(intraday_confirmation_component, dict)
                and isinstance(intraday_confirmation_component.get("session_direction_states"), dict)
                else {}
            ),
            "stable_env_shadow_hint": str(market_component.get("stable_env_shadow_hint") or ""),
            "hit_reasons": hit_reasons,
        },
        "diagnostics": {
            "source_mode": str(diagnostics.get("source_mode") or ""),
            "risk_flags": [str(item) for item in (diagnostics.get("risk_flags") or []) if str(item).strip()],
            "context_tags": [str(item) for item in (diagnostics.get("context_tags") or []) if str(item).strip()],
            "score_confidence": diagnostics.get("score_confidence"),
            "label_confidence": diagnostics.get("label_confidence"),
            "freshness_days": diagnostics.get("freshness_days"),
        },
    }


def generate_distribution_risk_fact_report(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    watch_list_symbols: list[str] | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    repo_root_path = input_root_path.parent
    target_date = normalize_iso_date(as_of_date)
    snapshot_payload, snapshot_path = resolve_runtime_latest_or_history_payload(
        input_root=input_root_path,
        stem="distribution_risk_daily_snapshot",
        as_of_date=target_date,
    )
    market_breadth_payload, market_breadth_path = _resolve_runtime_payload_allow_single_underscore(
        input_root=input_root_path,
        stem="market_breadth_daily",
        as_of_date=target_date,
    )
    sector_payload, sector_path = _resolve_runtime_payload_allow_single_underscore(
        input_root=input_root_path,
        stem="sector_resonance_daily",
        as_of_date=target_date,
    )
    intraday_confirmation_component = _build_intraday_confirmation_component(
        as_of_date=target_date or "",
        repo_root=repo_root_path,
    )
    dragon_tiger_rows, dragon_tiger_path = _resolve_dragon_tiger_rows(
        repo_root=repo_root_path,
        as_of_date=target_date,
    )
    snapshot_map = (
        snapshot_payload.get("symbol_snapshot_map")
        if isinstance(snapshot_payload, dict) and isinstance(snapshot_payload.get("symbol_snapshot_map"), dict)
        else {}
    )
    snapshot_symbols = [str(symbol) for symbol in snapshot_map if str(symbol or "").strip()]
    watch_mode, resolved_symbols = _resolve_watch_list(
        input_root=input_root_path,
        as_of_date=target_date,
        watch_list_symbols=watch_list_symbols,
        snapshot_symbols=snapshot_symbols,
    )

    fact_map: dict[str, dict[str, Any]] = {}
    missing_symbols: list[str] = []
    for symbol in resolved_symbols:
        row = snapshot_map.get(symbol)
        if not isinstance(row, dict):
            missing_symbols.append(symbol)
            continue
        fact_map[symbol] = _build_fact_row(
            symbol=symbol,
            row=dict(row),
            dragon_tiger_row=dragon_tiger_rows.get(symbol),
            market_breadth_payload=market_breadth_payload,
            market_breadth_path=market_breadth_path,
            sector_payload=sector_payload,
            sector_path=sector_path,
            intraday_confirmation_component=intraday_confirmation_component,
        )

    effective_date = normalize_iso_date(
        target_date
        or ((snapshot_payload or {}).get("as_of_date") if isinstance(snapshot_payload, dict) else "")
    )
    status = "ready" if fact_map else "missing_distribution_risk_daily_snapshot"
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": status,
        "as_of_date": effective_date,
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only",
        "input_sources": {
            "distribution_risk_daily_snapshot": snapshot_path,
            "dragon_tiger_daily": dragon_tiger_path,
            "market_breadth_daily": market_breadth_path,
            "sector_resonance_daily": sector_path,
        },
        "watch_list": {
            "mode": watch_mode,
            "resolved_count": int(len(resolved_symbols)),
            "symbols": resolved_symbols,
        },
        "summary": {
            "fact_count": int(len(fact_map)),
            "missing_from_snapshot_count": int(len(missing_symbols)),
            "snapshot_symbol_count": int(len(snapshot_symbols)),
            "dragon_tiger_score_ready_count": int(
                sum(1 for fact in fact_map.values() if fact.get("dragon_tiger_sell_pressure_score") is not None)
            ),
            "market_confirmation_ready_count": int(
                sum(1 for fact in fact_map.values() if fact.get("market_confirmation_score") is not None)
            ),
            "market_intraday_confirmation_ready_count": int(
                sum(1 for fact in fact_map.values() if fact.get("market_intraday_confirmation_score") is not None)
            ),
        },
        "missing_symbols": missing_symbols,
        "fact_map": fact_map,
        "artifacts": {},
    }
    if write:
        out_last = output_root_path / "distribution_risk_fact_last.json"
        out_hist_dir = output_root_path / "distribution_risk_fact_history"
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        hist_name = f"{effective_date or 'unknown'}__{utc_now_stamp()}.json"
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / hist_name, payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "FACT_SCHEMA_VERSION",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_risk_fact_report",
]
