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
from collections import Counter, defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import TypedDict

from share.contracts.distribution_risk_contracts import (
    DistributionConfidenceLevel,
    DistributionRiskFactDict,
    DistributionRiskLevel,
)
from zservices.market_env.market_index_risk_facts_service import build_market_index_risk_facts
from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)
from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary

SCHEMA_VERSION = "distribution_risk_fact_report_v1"
FACT_SCHEMA_VERSION = "distribution_risk_fact_v1"
PRODUCER_VERSION = "distribution_risk_fact_service_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 30
DEFAULT_INCLUDE_L2_SECOND_STAGE_CANDIDATE_EVIDENCE = True
_DRAGON_TIGER_RELATIVE_DIR = Path("trad_data") / "unified" / "raw" / "dragon_tiger"
_L2_SECOND_STAGE_INDEX_SYMBOLS = ("000300.SH", "000905.SH", "000852.SH", "399006.SZ")

JsonDict = dict[str, object]


class DistributionRiskFactInputSources(TypedDict):
    distribution_risk_daily_snapshot: str | None
    dragon_tiger_daily: str | None
    market_breadth_daily: str | None
    sector_resonance_daily: str | None


class DistributionRiskFactWatchList(TypedDict):
    mode: str
    resolved_count: int
    symbols: list[str]


class DistributionRiskFactSummary(TypedDict):
    fact_count: int
    missing_from_snapshot_count: int
    snapshot_symbol_count: int
    dragon_tiger_score_ready_count: int
    market_confirmation_ready_count: int
    market_intraday_confirmation_ready_count: int


class DistributionRiskFactArtifacts(TypedDict, total=False):
    last_path: str
    history_dir: str


class DistributionRiskFactReport(TypedDict):
    schema_version: str
    producer_version: str
    generated_at: str
    status: str
    as_of_date: str
    research_only: bool
    formal_use_allowed: bool
    usage_boundary: str
    input_sources: DistributionRiskFactInputSources
    watch_list: DistributionRiskFactWatchList
    summary: DistributionRiskFactSummary
    l2_second_stage_candidate_evidence: JsonDict
    missing_symbols: list[str]
    fact_map: dict[str, DistributionRiskFactDict]
    artifacts: DistributionRiskFactArtifacts


def _coerce_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, str) and value == "":
            return None
        if not isinstance(value, (str, bytes, int, float)):
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _risk_level_from_score(score: float | None) -> DistributionRiskLevel:
    if score is None:
        return "low"
    if score < 30.0:
        return "low"
    if score < 60.0:
        return "medium"
    if score < 85.0:
        return "high"
    return "critical"


def _confidence_level_from_score(score: float | None) -> DistributionConfidenceLevel:
    if score is None:
        return "low"
    if score >= 0.70:
        return "high"
    if score >= 0.35:
        return "medium"
    return "low"


def _confidence_score_from_snapshot(row: Mapping[str, object]) -> float:
    diagnostics = _safe_dict(row.get("diagnostics"))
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


def _safe_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _extract_history_relative_isolation_state(payload: Mapping[str, object]) -> str:
    fact_map = _safe_dict(payload.get("fact_map"))
    counts: Counter[str] = Counter()
    for fact in fact_map.values():
        fact_dict = _safe_dict(fact)
        metadata = _safe_dict(fact_dict.get("metadata"))
        state = str(metadata.get("relative_isolation_check") or "").strip()
        if state:
            counts[state] += 1
    if not counts:
        return ""
    for preferred in ("confirmed", "mixed", "isolated"):
        if preferred in counts:
            return preferred
    return counts.most_common(1)[0][0]


def _build_l2_second_stage_candidate_evidence(
    *,
    output_root: Path,
    repo_root: Path,
) -> JsonDict:
    _ = (output_root, repo_root)
    return {
        "status": "retired",
        "review_status": "retired",
        "summary_line": "30分钟指数风格/日内确认候选已退役：idx_mins 权限不可用，后续不再作为研究或正式证据。",
        "candidate_name": "30分钟指数风格/日内确认",
        "candidate_scope": list(_L2_SECOND_STAGE_INDEX_SYMBOLS),
        "history_day_count": 0,
        "history_span": {"start_date": "", "end_date": ""},
        "coverage": {
            "index_ready_rate_mean": None,
            "full_coverage_day_count": 0,
            "history_day_count": 0,
        },
        "stability": {
            "state_same_rate_mean": None,
            "state_flip_rate_mean": None,
            "confirmed_next_day_same_rate_mean": None,
            "confirmed_next_day_reversal_rate_mean": None,
        },
        "false_positive_proxy": {
            "proxy_definition": "retired_idx_mins_permission_unavailable",
            "false_positive_proxy_rate": None,
            "alignment_rate": None,
            "intraday_confirmed_day_count": 0,
            "aligned_day_count": 0,
        },
        "state_distribution": {},
        "daily_state_distribution": {},
        "source_paths": {
            "distribution_risk_fact_history": "",
            "index_daily_dir": "",
            "index_minute_30m_dir": "",
        },
        "formal_use_allowed": False,
        "research_only": True,
        "usage_boundary": "retired/no_future_use",
        "next_actions": ["不要补 idx_mins；如需日内确认，必须另立数据源和新证据链。"],
    }
    hist_dir = output_root / "distribution_risk_fact_history"
    if not hist_dir.exists():
        return {
            "status": "missing_history",
            "review_status": "missing_history",
            "summary_line": "缺少 distribution_risk_fact_history，无法补 L2 第二阶段候选证据。",
            "candidate_name": "30分钟指数风格/日内确认",
            "candidate_scope": _L2_SECOND_STAGE_INDEX_SYMBOLS,
            "history_day_count": 0,
            "history_span": {"start_date": "", "end_date": ""},
            "coverage": {
                "index_ready_rate_mean": None,
                "full_coverage_day_count": 0,
                "history_day_count": 0,
            },
            "stability": {
                "state_same_rate_mean": None,
                "state_flip_rate_mean": None,
                "confirmed_next_day_same_rate_mean": None,
                "confirmed_next_day_reversal_rate_mean": None,
            },
            "false_positive_proxy": {
                "proxy_definition": "intraday_any_confirmed_and_daily_l2_not_confirmed",
                "false_positive_proxy_rate": None,
                "alignment_rate": None,
                "intraday_confirmed_day_count": 0,
                "aligned_day_count": 0,
            },
            "state_distribution": {},
            "daily_state_distribution": {},
            "source_paths": {
                "distribution_risk_fact_history": hist_dir.as_posix(),
                "index_daily_dir": (repo_root / "trad_data" / "unified" / "raw" / "index" / "daily").as_posix(),
                "index_minute_30m_dir": (repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m").as_posix(),
            },
            "formal_use_allowed": False,
            "research_only": True,
            "usage_boundary": "research_only/l2_second_stage_candidate",
            "next_actions": [
                "继续保留 research-only。",
                "若要讨论正式化，再补更长窗口稳定性和更严格的误报归因。",
            ],
        }

    history_entries: list[tuple[str, JsonDict]] = []
    for path in sorted(hist_dir.glob("*.json")):
        payload = try_read_json(path)
        if not isinstance(payload, dict):
            continue
        date_text = normalize_iso_date(payload.get("as_of_date") or path.name.split("__", 1)[0])
        if not date_text:
            continue
        history_entries.append((date_text, payload))

    if not history_entries:
        return {
            "status": "missing_history",
            "review_status": "missing_history",
            "summary_line": "distribution_risk_fact_history 为空，无法补 L2 第二阶段候选证据。",
            "candidate_name": "30分钟指数风格/日内确认",
            "candidate_scope": _L2_SECOND_STAGE_INDEX_SYMBOLS,
            "history_day_count": 0,
            "history_span": {"start_date": "", "end_date": ""},
            "coverage": {
                "index_ready_rate_mean": None,
                "full_coverage_day_count": 0,
                "history_day_count": 0,
            },
            "stability": {
                "state_same_rate_mean": None,
                "state_flip_rate_mean": None,
                "confirmed_next_day_same_rate_mean": None,
                "confirmed_next_day_reversal_rate_mean": None,
            },
            "false_positive_proxy": {
                "proxy_definition": "intraday_any_confirmed_and_daily_l2_not_confirmed",
                "false_positive_proxy_rate": None,
                "alignment_rate": None,
                "intraday_confirmed_day_count": 0,
                "aligned_day_count": 0,
            },
            "state_distribution": {},
            "daily_state_distribution": {},
            "source_paths": {
                "distribution_risk_fact_history": hist_dir.as_posix(),
                "index_daily_dir": (repo_root / "trad_data" / "unified" / "raw" / "index" / "daily").as_posix(),
                "index_minute_30m_dir": (repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m").as_posix(),
            },
            "formal_use_allowed": False,
            "research_only": True,
            "usage_boundary": "research_only/l2_second_stage_candidate",
            "next_actions": [
                "继续保留 research-only。",
                "若要讨论正式化，再补更长窗口稳定性和更严格的误报归因。",
            ],
        }

    history_entries.sort(key=lambda item: item[0])
    index_daily_dir = repo_root / "trad_data" / "unified" / "raw" / "index" / "daily"
    index_minute_30m_dir = repo_root / "trad_data" / "unified" / "raw" / "index" / "minute_30m"

    coverage_rates: list[float] = []
    state_counts: Counter[str] = Counter()
    daily_state_counts: Counter[str] = Counter()
    per_index_states: dict[str, list[str]] = defaultdict(list)
    intraday_confirmed_day_count = 0
    aligned_day_count = 0
    false_positive_proxy_count = 0

    for date_text, payload in history_entries:
        daily_state = _extract_history_relative_isolation_state(payload)
        if daily_state:
            daily_state_counts[daily_state] += 1

        try:
            market_facts = build_market_index_risk_facts(
                as_of_date=date_text,
                index_daily_dir=index_daily_dir,
                index_minute_30m_dir=index_minute_30m_dir,
            )
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            coverage_rates.append(0.0)
            continue

        minute_read = _safe_dict(market_facts.get("index_minute_30m_read"))
        index_facts = _safe_dict(minute_read.get("index_facts"))
        ready_count = 0
        day_states: list[str] = []
        for symbol in _L2_SECOND_STAGE_INDEX_SYMBOLS:
            payload_row = _safe_dict(index_facts.get(symbol))
            session_facts = _safe_dict(payload_row.get("session_facts"))
            state = str(session_facts.get("session_direction_state") or "unknown")
            if str(payload_row.get("status") or "") == "ready" and str(session_facts.get("status") or "") == "ready":
                ready_count += 1
            day_states.append(state)
            state_counts[state] += 1
            per_index_states[str(symbol)].append(state)

        coverage_rates.append(float(ready_count / len(_L2_SECOND_STAGE_INDEX_SYMBOLS)))
        any_confirmed = any(state in {"confirmed_up", "confirmed_down"} for state in day_states)
        if any_confirmed:
            intraday_confirmed_day_count += 1
            if daily_state == "confirmed":
                aligned_day_count += 1
            else:
                false_positive_proxy_count += 1

    per_index_same_rates: list[float] = []
    per_index_confirmed_same_rates: list[float] = []
    for states in per_index_states.values():
        if len(states) < 2:
            continue
        same_count = 0
        pair_count = 0
        confirmed_same_count = 0
        confirmed_pair_count = 0
        for idx in range(1, len(states)):
            prev_state = states[idx - 1]
            cur_state = states[idx]
            pair_count += 1
            if prev_state == cur_state:
                same_count += 1
            if prev_state in {"confirmed_up", "confirmed_down"}:
                confirmed_pair_count += 1
                if cur_state == prev_state:
                    confirmed_same_count += 1
        if pair_count > 0:
            per_index_same_rates.append(float(same_count / pair_count))
        if confirmed_pair_count > 0:
            per_index_confirmed_same_rates.append(float(confirmed_same_count / confirmed_pair_count))

    coverage_rate_mean = float(sum(coverage_rates) / len(coverage_rates)) if coverage_rates else None
    state_same_rate_mean = float(sum(per_index_same_rates) / len(per_index_same_rates)) if per_index_same_rates else None
    state_flip_rate_mean = float(1.0 - state_same_rate_mean) if state_same_rate_mean is not None else None
    confirmed_next_day_same_rate_mean = (
        float(sum(per_index_confirmed_same_rates) / len(per_index_confirmed_same_rates))
        if per_index_confirmed_same_rates
        else None
    )
    confirmed_next_day_reversal_rate_mean = (
        float(1.0 - confirmed_next_day_same_rate_mean)
        if confirmed_next_day_same_rate_mean is not None
        else None
    )
    alignment_rate = (
        float(aligned_day_count / intraday_confirmed_day_count)
        if intraday_confirmed_day_count > 0
        else None
    )
    false_positive_proxy_rate = (
        float(false_positive_proxy_count / intraday_confirmed_day_count)
        if intraday_confirmed_day_count > 0
        else None
    )
    history_dates = [item[0] for item in history_entries]
    summary_line = (
        "L2 第二阶段候选覆盖已补齐，但确认态持续性偏弱，误报代理仍偏高，暂不建议进入正式链。"
        if false_positive_proxy_rate is None or false_positive_proxy_rate >= 0.5 or (state_flip_rate_mean is not None and state_flip_rate_mean >= 0.45)
        else "L2 第二阶段候选已有研究证据，可继续做更长窗复核。"
    )
    status = "research_only_evidence_ready"
    review_status = "research_only_evidence_ready"
    if false_positive_proxy_rate is None:
        status = "research_only_evidence_partial"
        review_status = "research_only_evidence_partial"

    return {
        "status": status,
        "review_status": review_status,
        "summary_line": summary_line,
        "candidate_name": "30分钟指数风格/日内确认",
        "candidate_scope": list(_L2_SECOND_STAGE_INDEX_SYMBOLS),
        "history_day_count": int(len(history_entries)),
        "history_span": {
            "start_date": history_dates[0] if history_dates else "",
            "end_date": history_dates[-1] if history_dates else "",
        },
        "coverage": {
            "index_ready_rate_mean": coverage_rate_mean,
            "full_coverage_day_count": int(sum(1 for rate in coverage_rates if rate >= 1.0)),
            "history_day_count": int(len(history_entries)),
        },
        "stability": {
            "state_same_rate_mean": state_same_rate_mean,
            "state_flip_rate_mean": state_flip_rate_mean,
            "confirmed_next_day_same_rate_mean": confirmed_next_day_same_rate_mean,
            "confirmed_next_day_reversal_rate_mean": confirmed_next_day_reversal_rate_mean,
        },
        "false_positive_proxy": {
            "proxy_definition": "intraday_any_confirmed_and_daily_l2_not_confirmed",
            "false_positive_proxy_rate": false_positive_proxy_rate,
            "alignment_rate": alignment_rate,
            "intraday_confirmed_day_count": int(intraday_confirmed_day_count),
            "aligned_day_count": int(aligned_day_count),
        },
        "state_distribution": dict(state_counts),
        "daily_state_distribution": dict(daily_state_counts),
        "source_paths": {
            "distribution_risk_fact_history": hist_dir.as_posix(),
            "index_daily_dir": index_daily_dir.as_posix(),
            "index_minute_30m_dir": index_minute_30m_dir.as_posix(),
        },
        "formal_use_allowed": False,
        "research_only": True,
        "usage_boundary": "research_only/l2_second_stage_candidate",
        "next_actions": [
            "继续保留 research-only。",
            "若要讨论正式化，再补更长窗口稳定性和更严格的误报归因。",
        ],
    }


def _build_skipped_l2_second_stage_candidate_evidence() -> JsonDict:
    return {
        "status": "skipped_in_backfill_light_mode",
        "review_status": "skipped_in_backfill_light_mode",
        "summary_line": "当前为 backfill 轻量模式，逐窗跳过 L2 第二阶段候选证据重算；应在回放结束后补 1 次完整刷新。",
        "candidate_name": "30分钟指数风格/日内确认",
        "candidate_scope": list(_L2_SECOND_STAGE_INDEX_SYMBOLS),
        "history_day_count": 0,
        "history_span": {"start_date": "", "end_date": ""},
        "coverage": {
            "index_ready_rate_mean": None,
            "full_coverage_day_count": 0,
            "history_day_count": 0,
        },
        "stability": {
            "state_same_rate_mean": None,
            "state_flip_rate_mean": None,
            "confirmed_next_day_same_rate_mean": None,
            "confirmed_next_day_reversal_rate_mean": None,
        },
        "false_positive_proxy": {
            "proxy_definition": "intraday_any_confirmed_and_daily_l2_not_confirmed",
            "false_positive_proxy_rate": None,
            "alignment_rate": None,
            "intraday_confirmed_day_count": 0,
            "aligned_day_count": 0,
        },
        "state_distribution": {},
        "daily_state_distribution": {},
        "formal_use_allowed": False,
        "research_only": True,
        "usage_boundary": "research_only/l2_second_stage_candidate",
        "next_actions": [
            "结束 backfill 后补 1 次完整 L2 第二阶段候选证据刷新。",
        ],
    }


def _resolve_runtime_payload_allow_single_underscore(
    *,
    input_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[JsonDict | None, str | None]:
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


def _resolve_selection_snapshot(input_root: Path, as_of_date: str | None) -> JsonDict | None:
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


def _symbols_from_selection_snapshot(selection_snapshot: Mapping[str, object] | None) -> list[str]:
    if not isinstance(selection_snapshot, dict):
        return []
    root = _safe_dict(selection_snapshot.get("stock_selection_by_trader"))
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


def _build_dragon_tiger_component(*, row: Mapping[str, str] | None, structure_score: float | None) -> JsonDict:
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
    market_breadth_payload: Mapping[str, object] | None,
    market_breadth_path: str | None,
    sector_payload: Mapping[str, object] | None,
    sector_path: str | None,
) -> JsonDict:
    shadow = build_stable_env_shadow_summary(
        market_breadth_crosscheck=market_breadth_payload,
        sector_resonance_shadow=sector_payload,
        market_breadth_source_path=market_breadth_path,
        sector_resonance_source_path=sector_path,
    )
    market_breadth = _safe_dict(market_breadth_payload)
    sector = _safe_dict(sector_payload)
    latest_sector = _safe_dict(sector.get("latest"))
    resonance = _coerce_float(latest_sector.get("sector_heat_resonance_score"))
    breadth_ratio = _coerce_float(latest_sector.get("sector_breadth_ratio"))
    breadth = _coerce_float(market_breadth.get("breadth"))
    health_state = str(market_breadth.get("health_state") or "").strip().lower()
    crosscheck = _safe_dict(market_breadth.get("market_state_crosscheck"))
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
            market_breadth.get("source_trade_date")
            or market_breadth.get("as_of_date")
            or sector.get("source_trade_date")
            or sector.get("as_of_date")
        ),
    }


def _build_intraday_confirmation_component(*, as_of_date: str, repo_root: Path) -> JsonDict:
    required_symbols = ("000300.SH", "000905.SH", "000852.SH", "399006.SZ")
    _ = repo_root

    return {
        "status": "retired",
        "as_of_date": str(as_of_date),
        "trade_date": str(as_of_date),
        "score": None,
        "confidence": 0.0,
        "intraday_confirmation_state": "retired",
        "index_ready_count": 0,
        "index_required_count": len(required_symbols),
        "session_direction_states": {symbol: "retired" for symbol in required_symbols},
        "source_path": "",
        "reason": "idx_mins_permission_unavailable_retired",
        "facts_only": True,
        "no_behavior_change": True,
    }


def _merge_fact_scores(
    *,
    structure_score: float | None,
    structure_confidence: float,
    dragon_tiger_component: Mapping[str, object],
    market_component: Mapping[str, object],
) -> tuple[float | None, float]:
    if structure_score is None:
        return None, 0.0

    dragon_score = _coerce_float(dragon_tiger_component.get("score"))
    market_score = _coerce_float(market_component.get("score"))
    risk_score = float(structure_score)
    confidence_score = float(structure_confidence)

    if dragon_score is not None:
        confidence_score += (_coerce_float(dragon_tiger_component.get("confidence")) or 0.0) * 0.12
        if dragon_score >= 75.0 and structure_score >= 60.0:
            risk_score = max(risk_score, 76.0)
            if market_score is not None and market_score >= 50.0 and str(market_component.get("relative_isolation_check") or "") == "confirmed":
                risk_score = max(risk_score, 90.0)
        elif dragon_score >= 50.0 and structure_score >= 60.0:
            risk_score = max(risk_score, 68.0)
        elif dragon_score >= 50.0:
            risk_score = max(risk_score, 52.0)
    if market_score is not None:
        confidence_score += (_coerce_float(market_component.get("confidence")) or 0.0) * 0.08
        if market_score >= 35.0 and dragon_score is not None and dragon_score >= 50.0 and structure_score >= 60.0:
            risk_score = max(risk_score, 74.0)

    if dragon_score is None or dragon_score < 50.0:
        risk_score = min(risk_score, 82.0)
    return float(min(100.0, risk_score)), float(min(1.0, confidence_score))


def _build_fact_row(
    *,
    symbol: str,
    row: Mapping[str, object],
    dragon_tiger_row: dict[str, str] | None,
    market_breadth_payload: Mapping[str, object] | None,
    market_breadth_path: str | None,
    sector_payload: Mapping[str, object] | None,
    sector_path: str | None,
    intraday_confirmation_component: Mapping[str, object] | None,
) -> DistributionRiskFactDict:
    diagnostics = _safe_dict(row.get("diagnostics"))
    risk_flags_raw = diagnostics.get("risk_flags")
    risk_flags = list(risk_flags_raw) if isinstance(risk_flags_raw, list) else []
    context_tags_raw = diagnostics.get("context_tags")
    context_tags = list(context_tags_raw) if isinstance(context_tags_raw, list) else []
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
    dragon_hit_reasons_raw = dragon_tiger_component.get("hit_reasons")
    market_hit_reasons_raw = market_component.get("hit_reasons")
    dragon_hit_reasons = dragon_hit_reasons_raw if isinstance(dragon_hit_reasons_raw, list) else []
    market_hit_reasons = market_hit_reasons_raw if isinstance(market_hit_reasons_raw, list) else []
    hit_reasons = _dedup_keep_order(
        [
            *[str(item) for item in risk_flags if str(item).strip()],
            *dragon_hit_reasons,
            *market_hit_reasons,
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
            "market_intraday_confirmation_session_direction_states": _safe_dict(
                intraday_confirmation_component.get("session_direction_states")
                if isinstance(intraday_confirmation_component, dict)
                else None
            ),
            "stable_env_shadow_hint": str(market_component.get("stable_env_shadow_hint") or ""),
            "hit_reasons": hit_reasons,
        },
        "diagnostics": {
            "source_mode": str(diagnostics.get("source_mode") or ""),
            "risk_flags": [str(item) for item in risk_flags if str(item).strip()],
            "context_tags": [str(item) for item in context_tags if str(item).strip()],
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
    include_l2_second_stage_candidate_evidence: bool = DEFAULT_INCLUDE_L2_SECOND_STAGE_CANDIDATE_EVIDENCE,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> DistributionRiskFactReport:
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
    snapshot_payload_dict = _safe_dict(snapshot_payload)
    snapshot_map = _safe_dict(snapshot_payload_dict.get("symbol_snapshot_map"))
    snapshot_symbols = [str(symbol) for symbol in snapshot_map if str(symbol or "").strip()]
    watch_mode, resolved_symbols = _resolve_watch_list(
        input_root=input_root_path,
        as_of_date=target_date,
        watch_list_symbols=watch_list_symbols,
        snapshot_symbols=snapshot_symbols,
    )

    fact_map: dict[str, DistributionRiskFactDict] = {}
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
        or snapshot_payload_dict.get("as_of_date")
    )
    status = "ready" if fact_map else "missing_distribution_risk_daily_snapshot"
    payload: DistributionRiskFactReport = {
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
        "l2_second_stage_candidate_evidence": (
            _build_l2_second_stage_candidate_evidence(
                output_root=output_root_path,
                repo_root=repo_root_path,
            )
            if bool(include_l2_second_stage_candidate_evidence)
            else _build_skipped_l2_second_stage_candidate_evidence()
        ),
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
    "DistributionRiskFactReport",
    "generate_distribution_risk_fact_report",
]
