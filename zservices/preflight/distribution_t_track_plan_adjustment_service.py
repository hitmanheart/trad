"""
文件路径：zservices/preflight/distribution_t_track_plan_adjustment_service.py
文件名：distribution_t_track_plan_adjustment_service.py
文件职责：
- 为 `fix-yj-1 -> P2-T1 / P3-M1` 生成 `T轨` 盘前修订结果；
- 读取 baseline/workflow visible 计划、`distribution_risk_fact` 与龙虎榜到齐状态，生成 `final`；
- 正式语义只保留 `baseline -> final` 两层：baseline 保留原稿，final 表示今日最终计划；
- 若 baseline 缺失但已有 workflow visible 正式计划，则只做一次性复制到 baseline，避免正式读法分叉。
"""

from __future__ import annotations

import csv
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Literal, TypeGuard, cast

from share.contracts.distribution_risk_contracts import (
    DistributionAdjustmentStatus,
    DistributionPlanAdjustment,
    DistributionRiskFact,
)
from zservices.preflight.distribution_risk_shared_loader import (
    compact_to_iso,
    iso_to_compact,
    normalize_iso_date,
    prune_history,
    resolve_previous_open_day,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)
from zservices.trading.contracts.trading_plan_contracts import TradingPlanArtifact
from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_DEFAULT_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    resolve_workflow_visible_formal_team_plan_path,
)

SCHEMA_VERSION = "distribution_t_track_adjustment_report_v1"
PRODUCER_VERSION = "distribution_t_track_plan_adjustment_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_PLAN_ROOT = Path("reports/trader_plans")
DEFAULT_REPO_ROOT = Path(".")
DEFAULT_HISTORY_KEEP = 30
DEFAULT_CALENDAR_PATH = Path("trad_data/unified/trading_calendar.csv")
DEFAULT_INPUT_SNAPSHOT_DIRNAME = "distribution_plan_adjustment_input_snapshots"

_HELD_REDUCTION_BY_LEVEL = {
    "critical": 0.30,
    "high": 0.15,
    "medium": 0.05,
}
_BLOCK_NEW_BUY_LEVELS = {"critical", "high"}
_ADJUSTMENT_USAGE_BOUNDARIES = {"research_only", "formal_candidate", "formal_active"}
DistributionAdjustmentUsageBoundary = Literal["research_only", "formal_candidate", "formal_active"]
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
JsonDictBySymbol = dict[str, JsonDict]


def _is_adjustment_usage_boundary(value: str) -> TypeGuard[DistributionAdjustmentUsageBoundary]:
    return value in _ADJUSTMENT_USAGE_BOUNDARIES


def _coerce_float(value: object, *, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return float(default)
        if isinstance(value, int | float | str):
            return float(value)
        return float(default)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _as_dict(value: object) -> JsonDict:
    return cast(JsonDict, value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _dedup_keep_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        item = str(raw or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _resolve_plan_dir(plan_root: Path, as_of_date: str) -> Path:
    return plan_root / normalize_iso_date(as_of_date)


def _normalize_adjustment_usage_boundary(value: str | None) -> DistributionAdjustmentUsageBoundary:
    normalized = str(value or "research_only").strip().lower()
    if _is_adjustment_usage_boundary(normalized):
        return normalized
    return "research_only"


def _resolve_baseline_paths(plan_dir: Path) -> tuple[Path | None, Path | None]:
    baseline = plan_dir / FORMAL_BASELINE_PLAN_FILE
    visible_formal = resolve_workflow_visible_formal_team_plan_path(plan_dir)
    if visible_formal is None:
        default_plan = plan_dir / FORMAL_DEFAULT_PLAN_FILE
        if default_plan.exists():
            return default_plan, baseline
        return None, baseline
    if visible_formal.name == FORMAL_BASELINE_PLAN_FILE:
        return visible_formal, None
    return visible_formal, baseline

def _load_plan(path: Path | None) -> JsonDict | None:
    if path is None:
        return None
    return try_read_json(path)


def _resolve_dragon_tiger_snapshot_status(*, repo_root: Path, trade_date: str) -> JsonDict:
    expected_trade_date = normalize_iso_date(trade_date)
    trade_compact = iso_to_compact(trade_date)
    snapshot_path = repo_root / "trad_data" / "unified" / "raw" / "dragon_tiger" / f"{trade_compact}_dragon_tiger.csv"
    cache_path = repo_root / "trad_data" / "metadata" / "dragon_tiger_list" / "cache.json"
    cache_payload = try_read_json(cache_path)
    cache_meta = _as_dict(_as_dict(cache_payload).get("metadata"))
    cache_end = normalize_iso_date(_as_dict(cache_meta.get("date_range")).get("end_date"))

    result: JsonDict = {
        "trade_date": expected_trade_date,
        "snapshot_path": snapshot_path.as_posix(),
        "cache_path": cache_path.as_posix(),
        "snapshot_exists": bool(snapshot_path.exists()),
        "snapshot_nonzero": False,
        "row_count": 0,
        "header_columns": [],
        "file_max_trade_date": "",
        "empty_snapshot_completed": False,
        "cache_end_date": cache_end,
        "cache_matches_trade_date": cache_end == expected_trade_date,
        "ready": False,
        "reason": "",
    }
    if not snapshot_path.exists():
        result["reason"] = "dragon_tiger_snapshot_missing"
        return result
    try:
        stat = snapshot_path.stat()
        result["snapshot_nonzero"] = bool(stat.st_size > 0)
        if stat.st_size <= 0:
            result["reason"] = "dragon_tiger_snapshot_zero_byte"
            return result
        with snapshot_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            headers = list(reader.fieldnames or [])
            result["header_columns"] = headers
            has_required_columns = {"trade_date", "ts_code"}.issubset(headers)
            max_trade = ""
            row_count = 0
            unexpected_trade_date = False
            for row in reader:
                row_count += 1
                trade_raw = str(row.get("trade_date") or "").strip()
                if trade_raw not in (trade_compact, expected_trade_date):
                    unexpected_trade_date = True
                trade_val = compact_to_iso(trade_raw) or normalize_iso_date(trade_raw)
                if trade_val and trade_val > max_trade:
                    max_trade = trade_val
            result["row_count"] = int(row_count)
            result["file_max_trade_date"] = max_trade
            result["empty_snapshot_completed"] = row_count == 0 and has_required_columns
        if row_count > 0 and not has_required_columns:
            result["reason"] = "dragon_tiger_snapshot_columns_missing"
            return result
        if unexpected_trade_date:
            result["reason"] = "dragon_tiger_snapshot_trade_date_mismatch"
            return result
        if row_count == 0 and not bool(result["empty_snapshot_completed"]):
            result["reason"] = "dragon_tiger_snapshot_empty_without_stable_header"
            return result
        result["ready"] = True
        result["reason"] = "snapshot_ready" if row_count > 0 else "empty_snapshot_ready"
        return result
    except (OSError, csv.Error, TypeError, ValueError):
        result["reason"] = "dragon_tiger_snapshot_read_error"
        return result


def _resolve_watch_symbols(
    *,
    baseline_plan: Mapping[str, object],
    watch_list_symbols: list[str] | None,
) -> list[str]:
    explicit = _dedup_keep_order([str(item) for item in (watch_list_symbols or []) if str(item or "").strip()])
    if explicit:
        return explicit
    signals = baseline_plan.get("signals")
    if not isinstance(signals, list):
        return []
    return _dedup_keep_order([str(row.get("symbol") or "") for row in signals if isinstance(row, dict)])


def _load_fact_map(
    *,
    runtime_root: Path,
    fact_as_of_date: str | None,
    explicit_fact_path: str | Path | None = None,
    repo_root: Path | None = None,
) -> tuple[JsonDictBySymbol, str | None, JsonDict | None]:
    if not fact_as_of_date:
        return {}, None, None
    explicit_path_str = str(explicit_fact_path or "").strip()
    if explicit_path_str:
        explicit_path = Path(explicit_path_str)
        if not explicit_path.is_absolute() and isinstance(repo_root, Path):
            explicit_path = repo_root / explicit_path
        payload = try_read_json(explicit_path)
        payload_dict = _as_dict(payload)
        if normalize_iso_date(payload_dict.get("as_of_date")) != fact_as_of_date:
            return {}, None, None
        fact_map = _as_dict(payload_dict.get("fact_map"))
        return {
            str(k): _as_dict(v) for k, v in fact_map.items() if isinstance(v, dict)
        }, explicit_path.as_posix(), payload_dict if payload_dict else None
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date=fact_as_of_date,
    )
    payload_dict = _as_dict(payload)
    fact_map = _as_dict(payload_dict.get("fact_map"))
    return {str(k): _as_dict(v) for k, v in fact_map.items() if isinstance(v, dict)}, path, payload_dict if payload_dict else None


def _freeze_distribution_risk_fact_snapshot(
    *,
    runtime_root: Path,
    as_of_date: str,
    history_stamp: str,
    fact_payload: Mapping[str, object] | None,
    history_keep: int,
) -> str:
    if not isinstance(fact_payload, dict) or not fact_payload:
        return ""
    snapshot_dir = runtime_root / DEFAULT_INPUT_SNAPSHOT_DIRNAME / "distribution_risk_fact"
    snapshot_path = snapshot_dir / f"{normalize_iso_date(as_of_date) or 'unknown'}__{history_stamp}.json"
    safe_write_json(snapshot_path, fact_payload)
    prune_history(snapshot_dir, int(history_keep))
    return snapshot_path.as_posix()


def _signal_has_position(row: Mapping[str, object]) -> bool:
    if bool(row.get("has_position")):
        return True
    if _coerce_float(row.get("current_position"), default=0.0) > 0.0:
        return True
    if _coerce_float(row.get("sellable_shares"), default=0.0) > 0.0:
        return True
    current_symbol_position = row.get("current_symbol_position")
    if isinstance(current_symbol_position, dict):
        if bool(current_symbol_position.get("has_position")):
            return True
        if _coerce_float(current_symbol_position.get("shares_total"), default=0.0) > 0.0:
            return True
    return False


def _build_risk_reason(fact: DistributionRiskFact) -> str:
    score = fact.risk_score
    if score is None:
        return f"distribution_risk:{fact.risk_level}"
    return f"distribution_risk:{fact.risk_level}:{float(score):.1f}"


def _risk_snapshot_entry(fact: DistributionRiskFact) -> JsonDict:
    return {
        "risk_level": fact.risk_level,
        "risk_score": fact.risk_score,
        "confidence_level": fact.confidence_level,
        "confidence_score": fact.confidence_score,
        "hit_reasons": list(fact.hit_reasons),
        "source_dates": dict(fact.source_dates),
    }


def _init_no_adjustment_diagnostics() -> dict[str, int]:
    return {
        "watched_signal_count": 0,
        "fact_hit_count": 0,
        "positive_target_signal_count": 0,
        "zero_target_signal_count": 0,
        "low_risk_count": 0,
        "medium_risk_count": 0,
        "high_or_critical_count": 0,
        "positive_target_low_risk_count": 0,
        "positive_target_medium_count": 0,
        "positive_target_high_or_critical_count": 0,
        "zero_target_medium_or_higher_count": 0,
    }


def _build_no_adjustment_reason_codes(stats: dict[str, int]) -> list[str]:
    reasons: list[str] = []
    if int(stats.get("positive_target_signal_count") or 0) <= 0:
        reasons.append("no_positive_target_signals_in_watch_list")
    elif int(stats.get("positive_target_high_or_critical_count") or 0) > 0:
        reasons.append("high_or_critical_signals_present_but_no_adjustment")
    elif int(stats.get("positive_target_medium_count") or 0) > 0:
        reasons.append("only_medium_risk_positive_targets_present")
    else:
        reasons.append("no_positive_target_with_medium_or_higher_risk")
    if int(stats.get("zero_target_medium_or_higher_count") or 0) > 0:
        reasons.append("medium_or_higher_risk_only_on_zero_target_signals")
    return reasons


def _apply_signal_adjustments(
    *,
    baseline_plan: JsonDict,
    fact_map: JsonDictBySymbol,
    watch_symbols: list[str],
    usage_boundary: DistributionAdjustmentUsageBoundary,
) -> tuple[JsonDict, JsonDict]:
    final_plan = deepcopy(baseline_plan)
    raw_signals = final_plan.get("signals")
    signals = raw_signals if isinstance(raw_signals, list) else []
    watch_set = set(watch_symbols)

    adjusted_symbols: list[str] = []
    blocked_symbols: list[str] = []
    reduced_rows: JsonRows = []
    blocked_rows: JsonRows = []
    affected_order_symbols: set[str] = set()
    risk_snapshot: JsonDict = {}
    no_adjustment_stats = _init_no_adjustment_diagnostics()

    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol or (watch_set and symbol not in watch_set):
            continue
        no_adjustment_stats["watched_signal_count"] += 1
        raw_fact = fact_map.get(symbol)
        if not isinstance(raw_fact, dict):
            continue
        no_adjustment_stats["fact_hit_count"] += 1
        fact = DistributionRiskFact.from_dict(raw_fact)
        level = str(fact.risk_level or "low")
        before = max(0.0, _coerce_float(row.get("target_position"), default=0.0))
        if before > 0.0:
            no_adjustment_stats["positive_target_signal_count"] += 1
        else:
            no_adjustment_stats["zero_target_signal_count"] += 1
        if level in {"high", "critical"}:
            no_adjustment_stats["high_or_critical_count"] += 1
            if before > 0.0:
                no_adjustment_stats["positive_target_high_or_critical_count"] += 1
            else:
                no_adjustment_stats["zero_target_medium_or_higher_count"] += 1
        elif level == "medium":
            no_adjustment_stats["medium_risk_count"] += 1
            if before > 0.0:
                no_adjustment_stats["positive_target_medium_count"] += 1
            else:
                no_adjustment_stats["zero_target_medium_or_higher_count"] += 1
        else:
            no_adjustment_stats["low_risk_count"] += 1
            if before > 0.0:
                no_adjustment_stats["positive_target_low_risk_count"] += 1
        if level not in {"medium", "high", "critical"}:
            continue
        if before <= 0.0:
            continue
        risk_snapshot[symbol] = _risk_snapshot_entry(fact)
        has_position = _signal_has_position(row)
        current_position = max(0.0, _coerce_float(row.get("current_position"), default=0.0))

        if (not has_position) and level in _BLOCK_NEW_BUY_LEVELS:
            row["target_position"] = 0.0
            row["delta_target_position"] = float(0.0 - current_position)
            if row.get("local_intended_target_position_before_position_sizing") is not None:
                row["local_intended_target_position_before_position_sizing"] = 0.0
            row["reasoning"] = f"{str(row.get('reasoning') or '').strip()} | distribution_risk_blocked_new_buy".strip(" |")
            row["distribution_risk_adjustment"] = {
                "mode": "blocked_new_buy",
                "risk_level": level,
                "risk_score": fact.risk_score,
                "before_target_position": float(before),
                "after_target_position": 0.0,
                "reason": _build_risk_reason(fact),
            }
            adjusted_symbols.append(symbol)
            blocked_symbols.append(symbol)
            blocked_rows.append(
                {
                    "symbol": symbol,
                    "before_target_position": float(before),
                    "after_target_position": 0.0,
                    "risk_level": level,
                }
            )
            affected_order_symbols.add(symbol)
            continue

        reduction = _HELD_REDUCTION_BY_LEVEL.get(level)
        if reduction is None:
            continue
        after = max(0.0, round(before * (1.0 - float(reduction)), 6))
        if after >= before:
            continue
        row["target_position"] = float(after)
        row["delta_target_position"] = float(after - current_position)
        if row.get("local_intended_target_position_before_position_sizing") is not None:
            row["local_intended_target_position_before_position_sizing"] = float(after)
        row["reasoning"] = f"{str(row.get('reasoning') or '').strip()} | distribution_risk_reduce".strip(" |")
        row["distribution_risk_adjustment"] = {
            "mode": "reduce_held_target",
            "risk_level": level,
            "risk_score": fact.risk_score,
            "before_target_position": float(before),
            "after_target_position": float(after),
            "reduction_ratio": float(reduction),
            "reason": _build_risk_reason(fact),
        }
        adjusted_symbols.append(symbol)
        reduced_rows.append(
            {
                "symbol": symbol,
                "before_target_position": float(before),
                "after_target_position": float(after),
                "risk_level": level,
                "reduction_ratio": float(reduction),
            }
        )
        affected_order_symbols.add(symbol)

    trading_plan = final_plan.get("trading_plan")
    trading_plan_dict = trading_plan if isinstance(trading_plan, dict) else {}
    orders = trading_plan_dict.get("orders")
    kept_orders: JsonRows = []
    removed_orders: JsonRows = []
    if isinstance(orders, list):
        for order in orders:
            if not isinstance(order, dict):
                continue
            symbol = str(order.get("symbol") or "").strip()
            if symbol and symbol in blocked_symbols:
                removed_orders.append(_as_dict(order))
                continue
            kept_orders.append(_as_dict(order))
    if isinstance(trading_plan_dict, dict):
        trading_plan_dict["orders"] = kept_orders
        trading_plan_dict["total_value"] = float(
            sum(max(0.0, _coerce_float(order.get("value"), default=0.0)) for order in kept_orders)
        )
        if adjusted_symbols:
            trading_plan_dict["status"] = "research_only_distribution_risk_adjusted"
            trading_plan_dict["reason"] = "distribution_risk_t_track_research_only"
            trading_plan_dict["source"] = PRODUCER_VERSION
    final_plan["trading_plan"] = trading_plan_dict

    diagnostics = final_plan.get("diagnostics")
    diagnostics_dict = diagnostics if isinstance(diagnostics, dict) else {}
    diagnostics_dict["distribution_plan_adjustment"] = {
        "status": "adjusted" if adjusted_symbols else "baseline_only",
        "research_only": True,
        "blocked_buy_count": int(len(blocked_rows)),
        "reduced_held_count": int(len(reduced_rows)),
        "removed_order_count": int(len(removed_orders)),
        "order_rebuild_required_symbols": sorted(
            symbol for symbol in affected_order_symbols if symbol not in set(blocked_symbols)
        ),
        "blocked_rows": blocked_rows[:20],
        "reduced_rows": reduced_rows[:20],
        "no_adjustment_diagnostics": {
            **no_adjustment_stats,
            "reason_codes": _build_no_adjustment_reason_codes(no_adjustment_stats),
        },
    }
    final_plan["diagnostics"] = diagnostics_dict

    plan_metadata = final_plan.get("plan_metadata")
    metadata_dict = plan_metadata if isinstance(plan_metadata, dict) else {}
    metadata_dict["generated_at"] = utc_now_iso()
    metadata_dict["generator_id"] = f"zservices.preflight.distribution_t_track_plan_adjustment_service:{PRODUCER_VERSION}"
    metadata_dict["plan_type"] = _final_plan_type_for_usage_boundary(usage_boundary)
    metadata_dict["usage_boundary"] = usage_boundary
    final_plan["plan_metadata"] = metadata_dict

    summary = {
        "adjusted_symbols": _dedup_keep_order(adjusted_symbols),
        "blocked_symbols": _dedup_keep_order(blocked_symbols),
        "blocked_buy_rows": blocked_rows,
        "reduced_held_rows": reduced_rows,
        "removed_order_symbols": _dedup_keep_order([str(row.get("symbol") or "") for row in removed_orders]),
        "risk_snapshot": risk_snapshot,
        "no_adjustment_diagnostics": {
            **no_adjustment_stats,
            "reason_codes": _build_no_adjustment_reason_codes(no_adjustment_stats),
        },
    }
    return final_plan, summary


def _build_reason_summary(
    *,
    dragon_tiger_ready: bool,
    changed: bool,
    blocked_symbols: list[str],
    reduced_rows: JsonRows,
    no_adjustment_diagnostics: Mapping[str, object] | None,
) -> list[str]:
    reasons: list[str] = []
    reasons.append("dragon_tiger_data_ready" if dragon_tiger_ready else "dragon_tiger_data_not_ready")
    if blocked_symbols:
        reasons.append(f"blocked_new_buy_symbols:{len(blocked_symbols)}")
    if reduced_rows:
        reasons.append(f"reduced_held_symbols:{len(reduced_rows)}")
    if not changed:
        reasons.append("no_distribution_risk_adjustment_triggered")
        codes = [
            str(item)
            for item in _as_list((no_adjustment_diagnostics or {}).get("reason_codes"))
            if str(item).strip()
        ]
        reasons.extend(codes[:3])
    return reasons


def _build_runtime_boundary_flags(
    usage_boundary: DistributionAdjustmentUsageBoundary,
) -> dict[str, bool]:
    return {
        "research_only": usage_boundary == "research_only",
        "formal_use_allowed": usage_boundary == "formal_active",
        "apply_formal_path_switch": False,
    }


def _final_plan_type_for_usage_boundary(usage_boundary: DistributionAdjustmentUsageBoundary) -> str:
    if usage_boundary == "formal_active":
        return "formal_final_applied_source"
    if usage_boundary == "formal_candidate":
        return "formal_candidate_final"
    return "research_final_candidate"


def _attach_contract_validation(plan: JsonDict) -> list[str]:
    try:
        return TradingPlanArtifact.from_dict(plan).validate_minimal()
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return [f"contract_validation_error:{exc}"]


def generate_distribution_t_track_plan_adjustment(
    *,
    as_of_date: str,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    plan_root: str | Path = DEFAULT_PLAN_ROOT,
    repo_root: str | Path = DEFAULT_REPO_ROOT,
    distribution_risk_fact_path: str | Path | None = None,
    watch_list_symbols: list[str] | None = None,
    usage_boundary: DistributionAdjustmentUsageBoundary = "research_only",
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> JsonDict:
    runtime_root_path = Path(runtime_root)
    plan_root_path = Path(plan_root)
    repo_root_path = Path(repo_root)
    generated_at = utc_now_iso()
    plan_date = normalize_iso_date(as_of_date)
    plan_dir = _resolve_plan_dir(plan_root_path, plan_date)
    resolved_usage_boundary = _normalize_adjustment_usage_boundary(usage_boundary)
    boundary_flags = _build_runtime_boundary_flags(resolved_usage_boundary)
    baseline_source_path, baseline_copy_path = _resolve_baseline_paths(plan_dir)
    baseline_plan = _load_plan(baseline_source_path)
    baseline_effective_path = baseline_copy_path or baseline_source_path
    baseline_plan_path = baseline_effective_path.as_posix() if baseline_effective_path is not None else ""
    output_filename = (
        FORMAL_FINAL_PLAN_FILE
        if resolved_usage_boundary == "formal_active"
        else "distribution_t_track_preview.json"
    )
    final_plan_path = (plan_dir / output_filename).as_posix()
    adopted_formal_plan_path = baseline_plan_path
    adjustment_last = runtime_root_path / "distribution_plan_adjustment_last.json"
    adjustment_hist_dir = runtime_root_path / "distribution_plan_adjustment_history"
    history_stamp = utc_now_stamp()

    previous_open_day = resolve_previous_open_day(
        calendar_path=repo_root_path / DEFAULT_CALENDAR_PATH,
        as_of_date=plan_date,
    )
    dragon_tiger = _resolve_dragon_tiger_snapshot_status(
        repo_root=repo_root_path,
        trade_date=previous_open_day,
    ) if previous_open_day else {
        "trade_date": "",
        "ready": False,
        "reason": "previous_open_day_unavailable",
    }
    fact_map, fact_path, fact_payload = _load_fact_map(
        runtime_root=runtime_root_path,
        fact_as_of_date=previous_open_day or None,
        explicit_fact_path=distribution_risk_fact_path,
        repo_root=repo_root_path,
    )
    fact_snapshot_path = ""

    if not isinstance(baseline_plan, dict):
        adjustment = DistributionPlanAdjustment(
            as_of_date=plan_date,
            baseline_plan_path=baseline_plan_path,
            final_plan_path="",
            adopted_formal_plan_path=adopted_formal_plan_path,
            adjustment_status="failed_closed_to_baseline",
            generated_at=generated_at,
            dragon_tiger_data_ready=bool(dragon_tiger.get("ready")),
            adjusted_symbols=[],
            blocked_symbols=[],
            diff_summary={"reason": "baseline_plan_missing"},
            reason_summary=["baseline_plan_missing"],
            risk_snapshot={},
            usage_boundary=resolved_usage_boundary,
            metadata={
                "track_id": "t_track",
                "producer_version": PRODUCER_VERSION,
                "dragon_tiger_status": dragon_tiger,
                "distribution_risk_fact_path": fact_path,
            },
        )
        payload = {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": generated_at,
            "status": "baseline_plan_missing",
            "as_of_date": plan_date,
            "previous_open_day": previous_open_day,
            "research_only": boundary_flags["research_only"],
            "formal_use_allowed": boundary_flags["formal_use_allowed"],
            "usage_boundary": resolved_usage_boundary,
            "plan_paths": {
                "baseline_plan_path": baseline_plan_path,
                "final_plan_path": "",
                "adopted_formal_plan_path": adopted_formal_plan_path,
            },
            "dragon_tiger_readiness": dragon_tiger,
            "input_sources": {
                "distribution_risk_fact": fact_path,
            },
            "input_artifacts": {
                "distribution_risk_fact_snapshot": "",
            },
            "summary": {
                "adjusted_count": 0,
                "blocked_count": 0,
            },
            "distribution_plan_adjustment": adjustment.to_dict(),
            "artifacts": {},
        }
        if write:
            fact_snapshot_path = _freeze_distribution_risk_fact_snapshot(
                runtime_root=runtime_root_path,
                as_of_date=plan_date,
                history_stamp=history_stamp,
                fact_payload=fact_payload,
                history_keep=history_keep,
            )
            payload["input_artifacts"] = {
                "distribution_risk_fact_snapshot": fact_snapshot_path,
            }
            adjustment.metadata["distribution_risk_fact_snapshot_path"] = fact_snapshot_path
            payload["distribution_plan_adjustment"] = adjustment.to_dict()
            payload["artifacts"] = {
                "last_path": adjustment_last.as_posix(),
                "history_dir": adjustment_hist_dir.as_posix(),
            }
            safe_write_json(adjustment_last, payload)
            safe_write_json(adjustment_hist_dir / f"{plan_date or 'unknown'}__{history_stamp}.json", payload)
            prune_history(adjustment_hist_dir, int(history_keep))
        return payload

    watch_symbols = _resolve_watch_symbols(baseline_plan=baseline_plan, watch_list_symbols=watch_list_symbols)

    if write and baseline_copy_path is not None and not baseline_copy_path.exists():
        safe_write_json(baseline_copy_path, baseline_plan)

    if not bool(dragon_tiger.get("ready")) or (not fact_map and watch_symbols):
        reason = str(dragon_tiger.get("reason") or "distribution_risk_fact_missing")
        if not fact_map and watch_symbols:
            reason = "distribution_risk_fact_missing"
        adjustment = DistributionPlanAdjustment(
            as_of_date=plan_date,
            baseline_plan_path=baseline_plan_path,
            final_plan_path="",
            adopted_formal_plan_path=adopted_formal_plan_path,
            adjustment_status="failed_closed_to_baseline",
            generated_at=generated_at,
            dragon_tiger_data_ready=bool(dragon_tiger.get("ready")),
            adjusted_symbols=[],
            blocked_symbols=[],
            diff_summary={"reason": reason},
            reason_summary=[reason],
            risk_snapshot={},
            usage_boundary=resolved_usage_boundary,
            metadata={
                "track_id": "t_track",
                "producer_version": PRODUCER_VERSION,
                "dragon_tiger_status": dragon_tiger,
                "distribution_risk_fact_path": fact_path,
            },
        )
        payload = {
            "schema_version": SCHEMA_VERSION,
            "producer_version": PRODUCER_VERSION,
            "generated_at": generated_at,
            "status": "failed_closed_to_baseline",
            "as_of_date": plan_date,
            "previous_open_day": previous_open_day,
            "research_only": boundary_flags["research_only"],
            "formal_use_allowed": boundary_flags["formal_use_allowed"],
            "usage_boundary": resolved_usage_boundary,
            "plan_paths": {
                "baseline_plan_path": baseline_plan_path,
                "final_plan_path": "",
                "adopted_formal_plan_path": adopted_formal_plan_path,
            },
            "dragon_tiger_readiness": dragon_tiger,
            "input_sources": {
                "distribution_risk_fact": fact_path,
            },
            "input_artifacts": {
                "distribution_risk_fact_snapshot": "",
            },
            "summary": {
                "adjusted_count": 0,
                "blocked_count": 0,
            },
            "distribution_plan_adjustment": adjustment.to_dict(),
            "artifacts": {},
        }
        if write:
            fact_snapshot_path = _freeze_distribution_risk_fact_snapshot(
                runtime_root=runtime_root_path,
                as_of_date=plan_date,
                history_stamp=history_stamp,
                fact_payload=fact_payload,
                history_keep=history_keep,
            )
            payload["input_artifacts"] = {
                "distribution_risk_fact_snapshot": fact_snapshot_path,
            }
            adjustment.metadata["distribution_risk_fact_snapshot_path"] = fact_snapshot_path
            payload["distribution_plan_adjustment"] = adjustment.to_dict()
            payload["artifacts"] = {
                "last_path": adjustment_last.as_posix(),
                "history_dir": adjustment_hist_dir.as_posix(),
            }
            safe_write_json(adjustment_last, payload)
            safe_write_json(adjustment_hist_dir / f"{plan_date or 'unknown'}__{history_stamp}.json", payload)
            prune_history(adjustment_hist_dir, int(history_keep))
        return payload

    final_plan, summary = _apply_signal_adjustments(
        baseline_plan=baseline_plan,
        fact_map=fact_map,
        watch_symbols=watch_symbols,
        usage_boundary=resolved_usage_boundary,
    )
    blocked_symbols = [str(item) for item in _as_list(summary.get("blocked_symbols"))]
    reduced_rows = [_as_dict(item) for item in _as_list(summary.get("reduced_held_rows"))]
    adjusted_symbols = [str(item) for item in _as_list(summary.get("adjusted_symbols"))]
    no_adjustment_diagnostics = _as_dict(summary.get("no_adjustment_diagnostics"))
    changed = bool(adjusted_symbols)
    contract_issues = _attach_contract_validation(final_plan)
    adjustment_status: DistributionAdjustmentStatus = (
        "final_applied_formal"
        if resolved_usage_boundary == "formal_active"
        else "final_generated_research_only"
    )
    written_final_plan_path = final_plan_path if changed else ""
    effective_adopted_formal_plan_path = (
        final_plan_path if resolved_usage_boundary == "formal_active" and changed else baseline_plan_path
    )
    if not changed:
        adjustment_status = "baseline_only"
    if write and changed:
        safe_write_json(Path(final_plan_path), final_plan)
    adjustment = DistributionPlanAdjustment(
        as_of_date=plan_date,
        baseline_plan_path=baseline_plan_path,
        final_plan_path=written_final_plan_path,
        adopted_formal_plan_path=effective_adopted_formal_plan_path,
        adjustment_status=adjustment_status,
        generated_at=generated_at,
        dragon_tiger_data_ready=True,
        adjusted_symbols=adjusted_symbols,
        blocked_symbols=blocked_symbols,
        diff_summary={
            "blocked_buy_rows": [_as_dict(item) for item in _as_list(summary.get("blocked_buy_rows"))],
            "reduced_held_rows": reduced_rows,
            "removed_order_symbols": [str(item) for item in _as_list(summary.get("removed_order_symbols"))],
            "contract_validation_issues": contract_issues,
            "no_adjustment_diagnostics": no_adjustment_diagnostics,
        },
        reason_summary=_build_reason_summary(
            dragon_tiger_ready=True,
            changed=changed,
            blocked_symbols=blocked_symbols,
            reduced_rows=reduced_rows,
            no_adjustment_diagnostics=no_adjustment_diagnostics,
        ),
        risk_snapshot=_as_dict(summary.get("risk_snapshot")),
        usage_boundary=resolved_usage_boundary,
        metadata={
            "track_id": "t_track",
            "producer_version": PRODUCER_VERSION,
            "watch_list_count": int(len(watch_symbols)),
            "distribution_risk_fact_path": fact_path,
            "dragon_tiger_status": dragon_tiger,
            "baseline_source_role": "baseline" if baseline_copy_path is None else "workflow_visible_copied_to_baseline",
            "adopted_formal_path_switched": False,
        },
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": generated_at,
        "status": "ready" if changed else "baseline_only",
        "as_of_date": plan_date,
        "previous_open_day": previous_open_day,
        "research_only": boundary_flags["research_only"],
        "formal_use_allowed": boundary_flags["formal_use_allowed"],
        "usage_boundary": resolved_usage_boundary,
        "plan_paths": {
            "baseline_plan_path": baseline_plan_path,
            "final_plan_path": written_final_plan_path,
            "adopted_formal_plan_path": effective_adopted_formal_plan_path,
        },
        "dragon_tiger_readiness": dragon_tiger,
        "input_sources": {
            "distribution_risk_fact": fact_path,
        },
        "input_artifacts": {
            "distribution_risk_fact_snapshot": "",
        },
        "summary": {
            "watch_list_count": int(len(watch_symbols)),
            "adjusted_count": int(len(adjusted_symbols)),
            "blocked_count": int(len(blocked_symbols)),
            "reduced_held_count": int(len(reduced_rows)),
            "contract_issue_count": int(len(contract_issues)),
        },
        "distribution_plan_adjustment": adjustment.to_dict(),
        "artifacts": {},
    }
    if write:
        fact_snapshot_path = _freeze_distribution_risk_fact_snapshot(
            runtime_root=runtime_root_path,
            as_of_date=plan_date,
            history_stamp=history_stamp,
            fact_payload=fact_payload,
            history_keep=history_keep,
        )
        payload["input_artifacts"] = {
            "distribution_risk_fact_snapshot": fact_snapshot_path,
        }
        adjustment.metadata["distribution_risk_fact_snapshot_path"] = fact_snapshot_path
        payload["distribution_plan_adjustment"] = adjustment.to_dict()
        payload["artifacts"] = {
            "last_path": adjustment_last.as_posix(),
            "history_dir": adjustment_hist_dir.as_posix(),
        }
        safe_write_json(adjustment_last, payload)
        safe_write_json(adjustment_hist_dir / f"{plan_date or 'unknown'}__{history_stamp}.json", payload)
        prune_history(adjustment_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_PLAN_ROOT",
    "DEFAULT_REPO_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_t_track_plan_adjustment",
]
