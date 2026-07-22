#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py
文件名：build_light_formal_vs_raw_compare_attribution.py
文件职责：读取 light formal vs raw 长窗 compare 产物，生成只读约束归因摘要与 carry-forward 年龄分布摘要。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_generation_shared import (
    formal_team_plan_file_candidates,
)

EPSILON = 1e-12
_FLOAT_COMPAT_TYPES = (str, bytes, int, float)


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _safe_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, _FLOAT_COMPAT_TYPES):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _try_float(value: object) -> float | None:
    if not isinstance(value, _FLOAT_COMPAT_TYPES):
        return None
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _dict_or_empty(value: object) -> dict[str, Any]:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _string_list(value: object) -> list[str]:
    return [str(item).strip() for item in _list_or_empty(value) if str(item).strip()]


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_readonly_formal_plan_path(day_dir: Path, *, include_baseline: bool = False) -> Path | None:
    for name in formal_team_plan_file_candidates(include_baseline=include_baseline):
        candidate = day_dir / name
        if candidate.exists():
            return candidate
    return None


def _quantile(sorted_values: list[int], p: float) -> int | None:
    if not sorted_values:
        return None
    idx = int(round((len(sorted_values) - 1) * float(p)))
    idx = max(0, min(len(sorted_values) - 1, idx))
    return int(sorted_values[idx])


def _summarize_int_distribution(values: list[int]) -> dict[str, Any]:
    ordered = sorted(int(v) for v in values)
    if not ordered:
        return {"count": 0}
    return {
        "count": int(len(ordered)),
        "min": int(ordered[0]),
        "p50": _quantile(ordered, 0.50),
        "p80": _quantile(ordered, 0.80),
        "p90": _quantile(ordered, 0.90),
        "max": int(ordered[-1]),
        "mean": float(sum(ordered) / len(ordered)),
    }


def _sorted_counter_dict(counter: Counter[str]) -> dict[str, int]:
    return {str(key): int(counter[key]) for key in sorted(counter.keys())}


def _summarize_float_distribution(values: list[float]) -> dict[str, Any]:
    ordered = sorted(float(v) for v in values)
    if not ordered:
        return {"count": 0}
    return {
        "count": int(len(ordered)),
        "min": float(ordered[0]),
        "p50": float(ordered[int(round((len(ordered) - 1) * 0.50))]),
        "p80": float(ordered[int(round((len(ordered) - 1) * 0.80))]),
        "p90": float(ordered[int(round((len(ordered) - 1) * 0.90))]),
        "max": float(ordered[-1]),
        "mean": float(sum(ordered) / len(ordered)),
    }


def _build_day_level_delta_summary(
    *,
    day_segment_delta_map: dict[str, float],
    day_value_delta_map: dict[str, float],
) -> dict[str, Any]:
    unique_day_segment_deltas = list(day_segment_delta_map.values())
    unique_day_value_deltas = list(day_value_delta_map.values())
    unique_day_win_counts = Counter[str]()
    for delta in unique_day_segment_deltas:
        if delta > EPSILON:
            unique_day_win_counts["raw_better"] += 1
        elif delta < -EPSILON:
            unique_day_win_counts["formal_better"] += 1
        else:
            unique_day_win_counts["flat"] += 1
    return {
        "unique_day_count": int(len(day_value_delta_map)),
        "unique_day_segment_return_delta_raw_minus_formal": _summarize_float_distribution(
            unique_day_segment_deltas
        ),
        "unique_day_value_delta_raw_minus_formal": _summarize_float_distribution(unique_day_value_deltas),
        "unique_day_win_counts": _sorted_counter_dict(unique_day_win_counts),
    }


def _build_effect_summary(
    *,
    effect_counts: Counter[str],
    owner_counts_by_effect: dict[str, Counter[str]],
    source_counts_by_effect: dict[str, Counter[str]],
    day_segment_delta_by_effect: dict[str, dict[str, float]],
    day_value_delta_by_effect: dict[str, dict[str, float]],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for effect, count in sorted(effect_counts.items()):
        out[effect] = {
            "count": int(count),
            "owner_counts": _sorted_counter_dict(owner_counts_by_effect.get(effect, Counter())),
            "source_trader_counts": _sorted_counter_dict(source_counts_by_effect.get(effect, Counter())),
            **_build_day_level_delta_summary(
                day_segment_delta_map=day_segment_delta_by_effect.get(effect, {}),
                day_value_delta_map=day_value_delta_by_effect.get(effect, {}),
            ),
        }
    return out


def _parse_day(value: str) -> str | None:
    text = str(value or "").strip()
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None
    return text


@lru_cache(maxsize=4096)
def _trading_day_gap(start_day: str, end_day: str) -> int | None:
    start_text = _parse_day(start_day)
    end_text = _parse_day(end_day)
    if start_text is None or end_text is None:
        return None
    if start_text > end_text:
        return 0
    try:
        from zservices.trading.calendar_service import get_calendar_service

        result = get_calendar_service().get_trading_days(start_date=start_text, end_date=end_text)
        trading_days = [str(day).strip() for day in (result.trading_days or []) if str(day).strip()]
        if trading_days:
            return max(0, int(len(trading_days) - 1))
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        pass
    try:
        start_dt = datetime.strptime(start_text, "%Y-%m-%d")
        end_dt = datetime.strptime(end_text, "%Y-%m-%d")
    except ValueError:
        return None
    return max(0, int((end_dt - start_dt).days))


def _resolve_plan_file(day_dir: Path) -> Path | None:
    resolved = _resolve_readonly_formal_plan_path(day_dir, include_baseline=True)
    if resolved is not None:
        return resolved
    matches = sorted(day_dir.glob("trading_plan*.json"))
    return matches[0] if matches else None


def _load_signal_map(day_dir: Path) -> dict[str, dict[str, Any]]:
    plan_path = _resolve_plan_file(day_dir)
    payload = _read_json_dict(plan_path) if isinstance(plan_path, Path) else None
    rows = _list_or_empty(_dict_or_empty(payload).get("signals"))
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        out[symbol] = dict(row)
    return out


def _load_order_actions_by_symbol(day_dir: Path) -> dict[str, list[str]]:
    plan_path = _resolve_plan_file(day_dir)
    payload = _read_json_dict(plan_path) if isinstance(plan_path, Path) else None
    trading_plan = _dict_or_empty(_dict_or_empty(payload).get("trading_plan"))
    rows = _list_or_empty(trading_plan.get("orders"))
    out: dict[str, list[str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        action = str(row.get("action_type") or row.get("action") or "").strip().lower()
        if not symbol or not action:
            continue
        out.setdefault(symbol, []).append(action)
    return out


def _classify_local_action(row: dict[str, Any]) -> str:
    action = str(row.get("local_action_intent_before_h3_team_gate_orders") or "").strip().lower()
    if action:
        return action
    current = _safe_float(row.get("current_position"), 0.0)
    local_target = _try_float(row.get("local_intended_target_position_before_position_sizing"))
    if local_target is None:
        return "missing"
    if current <= EPSILON and local_target > EPSILON:
        return "increase"
    if current > EPSILON and local_target <= EPSILON:
        return "exit"
    if local_target > current + EPSILON:
        return "increase"
    if local_target + EPSILON < current:
        return "reduce"
    return "hold"


def _classify_local_to_formal_target_effect(row: dict[str, Any]) -> str:
    local_target = _try_float(row.get("local_intended_target_position_before_position_sizing"))
    formal_target = _try_float(row.get("target_position"))
    if local_target is None or formal_target is None:
        return "missing_local_or_formal_target"
    if formal_target <= EPSILON and local_target > EPSILON:
        return "formal_zeroes_positive_local"
    if formal_target + EPSILON < local_target:
        return "formal_trims_below_local"
    if formal_target > local_target + EPSILON:
        return "formal_above_local"
    return "formal_equals_local"


def _classify_order_outcome(actions: list[str]) -> str:
    normalized = sorted({str(action).strip().lower() for action in actions if str(action).strip()})
    if not normalized:
        return "no_formal_order"
    return "|".join(normalized)


def _resolve_source_formal_root_from_raw_root(raw_root: Path) -> Path | None:
    try:
        candidate = raw_root.parent / "formal_resolved"
    except (AttributeError, TypeError, ValueError):
        return None
    return candidate if candidate.exists() else None


def _classify_source_formal_alignment(
    *,
    source_formal_row: dict[str, Any] | None,
    raw_row: dict[str, Any] | None,
) -> str:
    if not isinstance(source_formal_row, dict):
        return "source_formal_missing"
    if not isinstance(raw_row, dict):
        return "raw_missing_but_source_formal_exists"
    raw_target = _try_float(raw_row.get("target_position"))
    source_target = _try_float(source_formal_row.get("target_position"))
    source_local = _try_float(source_formal_row.get("local_intended_target_position_before_position_sizing"))
    source_policy_original = _try_float(source_formal_row.get("policy_original_target_position"))
    raw_sources = _string_list(raw_row.get("source_traders"))
    if (
        raw_target is not None
        and source_local is not None
        and abs(float(raw_target) - float(source_local)) <= EPSILON
    ):
        return "raw_equals_source_formal_local_intended"
    if (
        raw_target is not None
        and source_policy_original is not None
        and abs(float(raw_target) - float(source_policy_original)) <= EPSILON
    ):
        return "raw_equals_source_formal_policy_original"
    if (
        raw_target is not None
        and source_target is not None
        and abs(float(raw_target) - float(source_target)) <= EPSILON
    ):
        return "raw_equals_source_formal_target"
    if raw_target is not None and abs(float(raw_target)) <= EPSILON and raw_sources == ["policy_hold_carry_forward"]:
        return "raw_zero_carry_forward_vs_source_formal"
    return "raw_differs_from_source_formal_other"


def _bucket_turnover_current_position(value: object) -> str:
    current_position = _try_float(value)
    if current_position is None:
        return "missing"
    return "eq0" if abs(float(current_position)) <= EPSILON else "gt0"


def _bucket_turnover_policy_original(value: object) -> str:
    policy_original = _try_float(value)
    if policy_original is None:
        return "missing"
    if abs(float(policy_original) - 0.3) <= 1e-9:
        return "eq_0.3"
    if abs(float(policy_original)) <= EPSILON:
        return "eq0"
    return "gt0_other"


def _bucket_turnover_local_intended(value: object) -> str:
    local_intended = _try_float(value)
    if local_intended is None:
        return "missing"
    if abs(float(local_intended) - 0.2) <= 1e-9:
        return "eq_0.2"
    if abs(float(local_intended)) <= EPSILON:
        return "eq0"
    return "gt0_other"


def _load_segment_metrics_by_plan_day(compare_report: object) -> dict[str, dict[str, float]]:
    segments = _list_or_empty(_dict_or_empty(compare_report).get("segments"))
    out: dict[str, dict[str, float]] = {}
    for row in segments:
        if not isinstance(row, dict):
            continue
        plan_day = _parse_day(str(row.get("plan_day") or ""))
        if plan_day is None:
            continue
        out[plan_day] = {
            "segment_return": _safe_float(row.get("segment_return"), 0.0),
            "value_delta": _safe_float(row.get("value_delta"), 0.0),
        }
    return out


def _infer_same_source_raw_target_with_source(formal_row: dict[str, Any]) -> tuple[float | None, str]:
    raw_target = _try_float(formal_row.get("local_intended_target_position_before_position_sizing"))
    if raw_target is not None:
        return float(max(0.0, raw_target)), "from_local_intended"
    raw_target = _try_float(formal_row.get("policy_original_target_position"))
    if raw_target is not None:
        return float(max(0.0, raw_target)), "from_policy_original_target_position"
    raw_target = _try_float(formal_row.get("target_position"))
    if raw_target is not None:
        return float(max(0.0, raw_target)), "from_target_position_fallback"
    return None, "missing"


def _infer_same_source_raw_target(formal_row: dict[str, Any]) -> float | None:
    raw_target, _source = _infer_same_source_raw_target_with_source(formal_row)
    return raw_target


def _classify_actual_raw_adapter_source(raw_row: dict[str, Any]) -> str:
    target = _try_float(raw_row.get("target_position"))
    local = _try_float(raw_row.get("local_intended_target_position_before_position_sizing"))
    policy_original = _try_float(raw_row.get("policy_original_target_position"))
    if local is not None and target is not None and abs(float(target) - float(local)) <= EPSILON:
        return "from_local_intended"
    if local is not None:
        return "local_intended_present_target_mismatch"
    if policy_original is not None and target is not None and abs(float(target) - float(policy_original)) <= EPSILON:
        return "from_policy_original_target_position"
    if policy_original is not None:
        return "policy_original_present_target_mismatch"
    if target is not None:
        return "from_target_position_fallback"
    return "missing_target_position"


def _classify_from_local_intended_constraint_effect(
    *,
    formal_row: dict[str, Any],
    raw_row: dict[str, Any],
) -> str | None:
    if _classify_actual_raw_adapter_source(raw_row) != "from_local_intended":
        return None
    local_target = _try_float(raw_row.get("target_position"))
    formal_target = _try_float(formal_row.get("target_position"))
    if local_target is None or formal_target is None:
        return None
    policy_original = _try_float(formal_row.get("policy_original_target_position"))
    if float(formal_target) > float(local_target) + EPSILON:
        if policy_original is not None and float(policy_original) > float(formal_target) + EPSILON:
            return "upstream_high_target_capped_but_still_above_local"
        if policy_original is not None and abs(float(policy_original) - float(formal_target)) <= EPSILON:
            return "formal_kept_at_policy_original_above_local"
        return "formal_above_local_without_higher_policy_original"
    if float(formal_target) + EPSILON < float(local_target):
        if float(formal_target) <= EPSILON:
            return "local_alpha_zeroed"
        return "local_alpha_trimmed_below_local"
    return "equal_local"


def _resolve_formal_override_reason(*, formal_row: dict[str, Any], raw_row: dict[str, Any]) -> str:
    explicit_reason = str(formal_row.get("override_reason") or "").strip()
    if explicit_reason:
        return explicit_reason
    raw_reason = str(raw_row.get("override_reason") or "").strip()
    formal_target = _safe_float(formal_row.get("target_position"), 0.0)
    raw_target = _safe_float(raw_row.get("target_position"), 0.0)
    local_candidate = _try_float(formal_row.get("local_intended_target_position_before_position_sizing"))
    policy_original = _try_float(formal_row.get("policy_original_target_position"))
    if (
        raw_reason == "raw_trader_adapter_no_formal_downstream_constraints"
        and bool(formal_row.get("policy_applied"))
        and local_candidate is not None
        and abs(float(raw_target) - float(local_candidate)) <= EPSILON
    ):
        policy_reference = (
            float(max(0.0, min(1.0, float(policy_original))))
            if policy_original is not None
            else float(formal_target)
        )
        if abs(float(formal_target) - float(policy_reference)) <= EPSILON:
            return "position_sizing_formal_boundary_keep_policy_target"
        return "position_sizing_formal_boundary_keep_upstream_target"
    return "missing_override_reason"


def _classify_delta(*, raw_target: float, formal_target: float) -> str:
    if abs(float(formal_target) - float(raw_target)) <= EPSILON:
        return "equal"
    if raw_target <= EPSILON and formal_target > EPSILON:
        return "raw_zero_formal_positive"
    if raw_target > EPSILON and formal_target <= EPSILON:
        return "raw_positive_formal_zero"
    if formal_target > raw_target + EPSILON:
        return "formal_above_raw"
    if formal_target + EPSILON < raw_target:
        return "formal_below_raw"
    return "mixed_delta"


def _load_seat_ledger_purchase_lots(seat_ledger_path: Path) -> dict[str, list[dict[str, Any]]]:
    payload = _read_json_dict(seat_ledger_path)
    seats = _dict_or_empty(_dict_or_empty(payload).get("seats"))
    lots_by_symbol: dict[str, list[dict[str, Any]]] = {}
    for seat_row in seats.values():
        positions = _dict_or_empty(_dict_or_empty(seat_row).get("positions"))
        for symbol, pos_row in positions.items():
            if not isinstance(pos_row, dict):
                continue
            symbol_text = str(symbol or "").strip()
            if not symbol_text:
                continue
            purchase_lots = _list_or_empty(pos_row.get("purchase_lots"))
            rows = lots_by_symbol.setdefault(symbol_text, [])
            for lot in purchase_lots:
                if not isinstance(lot, dict):
                    continue
                qty = _safe_float(lot.get("quantity"), 0.0)
                if qty <= 0.0:
                    continue
                buy_date = _parse_day(str(lot.get("buy_date") or ""))
                if buy_date is None:
                    continue
                rows.append(
                    {
                        "buy_date": buy_date,
                        "quantity": float(qty),
                        "cost_price": _safe_float(lot.get("cost_price"), 0.0),
                    }
                )
    return lots_by_symbol


def _build_carry_forward_age_sample(
    *,
    plan_day: str,
    symbol: str,
    seat_ledger_path: Path,
) -> dict[str, Any]:
    lots_by_symbol = _load_seat_ledger_purchase_lots(seat_ledger_path)
    lots = lots_by_symbol.get(str(symbol)) or []
    if not lots:
        return {
            "plan_day": str(plan_day),
            "symbol": str(symbol),
            "status": "missing_purchase_lots",
            "seat_ledger_path": seat_ledger_path.as_posix(),
        }
    buy_dates = sorted({str(lot.get("buy_date") or "") for lot in lots if str(lot.get("buy_date") or "").strip()})
    oldest_buy_date = buy_dates[0] if buy_dates else ""
    latest_buy_date = buy_dates[-1] if buy_dates else ""
    oldest_gap = _trading_day_gap(oldest_buy_date, plan_day) if oldest_buy_date else None
    latest_gap = _trading_day_gap(latest_buy_date, plan_day) if latest_buy_date else None
    return {
        "plan_day": str(plan_day),
        "symbol": str(symbol),
        "status": "ok",
        "seat_ledger_path": seat_ledger_path.as_posix(),
        "oldest_buy_date": oldest_buy_date,
        "latest_buy_date": latest_buy_date,
        "oldest_lot_trading_day_age": oldest_gap,
        "latest_buy_trading_day_age": latest_gap,
        "purchase_lot_count": int(len(lots)),
        "shares_total": float(sum(_safe_float(lot.get("quantity"), 0.0) for lot in lots)),
    }


def generate_light_formal_vs_raw_compare_attribution(
    *,
    compare_last_path: Path,
    output_path: Path | None = None,
    write: bool = False,
) -> dict[str, Any]:
    compare_payload = _read_json_dict(compare_last_path)
    if not isinstance(compare_payload, dict):
        return {
            "status": "missing_compare_payload",
            "compare_last_path": compare_last_path.as_posix(),
        }

    compare_plan_roots = _dict_or_empty(compare_payload.get("compare_plan_roots"))
    formal_root = Path(str(compare_plan_roots.get("formal_resolved_root") or "").strip())
    raw_root = Path(str(compare_plan_roots.get("raw_root") or "").strip())
    round2 = _dict_or_empty(compare_payload.get("round2"))
    snapshot_build = _dict_or_empty(round2.get("snapshot_build"))
    seat_ledger_history_dir = Path(
        str(
            snapshot_build.get("seat_ledger_history_dir") or ""
        ).strip()
    )
    sandbox_root = compare_last_path.parent
    source_formal_root = _resolve_source_formal_root_from_raw_root(raw_root)
    formal_payload = _dict_or_empty(compare_payload.get("formal"))
    raw_payload = _dict_or_empty(compare_payload.get("raw"))
    compare_section = _dict_or_empty(compare_payload.get("compare"))
    formal_metrics = _dict_or_empty(formal_payload.get("metrics"))
    raw_metrics = _dict_or_empty(raw_payload.get("metrics"))
    formal_segment_metrics = _load_segment_metrics_by_plan_day(formal_payload.get("report"))
    raw_segment_metrics = _load_segment_metrics_by_plan_day(raw_payload.get("report"))

    if not formal_root.exists() or not raw_root.exists():
        return {
            "status": "missing_compare_plan_roots",
            "compare_last_path": compare_last_path.as_posix(),
            "formal_root": formal_root.as_posix(),
            "raw_root": raw_root.as_posix(),
        }

    formal_days = {path.name for path in formal_root.iterdir() if path.is_dir() and _parse_day(path.name)}
    raw_days = {path.name for path in raw_root.iterdir() if path.is_dir() and _parse_day(path.name)}
    plan_days = sorted(formal_days & raw_days)

    delta_pattern_counts: Counter[str] = Counter()
    override_reason_counts: Counter[str] = Counter()
    override_reason_owner_counts: dict[str, Counter[str]] = {}
    override_reason_source_trader_counts: dict[str, Counter[str]] = {}
    override_reason_day_value_delta: dict[str, dict[str, float]] = {}
    override_reason_day_segment_delta: dict[str, dict[str, float]] = {}
    delta_pattern_by_reason: dict[str, Counter[str]] = {}
    delta_pattern_by_actual_raw_source: dict[str, Counter[str]] = {}
    override_reason_counts_by_actual_raw_source: dict[str, Counter[str]] = {}
    delta_pattern_by_actual_raw_source_and_reason: dict[str, dict[str, Counter[str]]] = {}
    from_local_intended_constraint_effect_counts_by_reason: dict[str, Counter[str]] = {}
    surface_mismatch_counts: Counter[str] = Counter()
    surface_mismatch_reason_counts_by_type: dict[str, Counter[str]] = {}
    surface_mismatch_owner_counts_by_type: dict[str, Counter[str]] = {}
    surface_mismatch_source_trader_counts_by_type: dict[str, Counter[str]] = {}
    surface_mismatch_day_value_delta_by_type: dict[str, dict[str, float]] = {}
    surface_mismatch_day_segment_return_delta_by_type: dict[str, dict[str, float]] = {}
    surface_mismatch_reason_day_value_delta_by_type: dict[str, dict[str, dict[str, float]]] = {}
    surface_mismatch_reason_day_segment_delta_by_type: dict[str, dict[str, dict[str, float]]] = {}
    surface_mismatch_owner_counts_by_reason_and_type: dict[str, dict[str, Counter[str]]] = {}
    surface_mismatch_source_counts_by_reason_and_type: dict[str, dict[str, Counter[str]]] = {}
    upstream_target_delta_pattern_counts: Counter[str] = Counter()
    upstream_target_override_reason_counts: Counter[str] = Counter()
    upstream_target_delta_pattern_by_reason: dict[str, Counter[str]] = {}
    same_source_delta_pattern_counts: Counter[str] = Counter()
    same_source_override_reason_counts: Counter[str] = Counter()
    same_source_delta_pattern_by_reason: dict[str, Counter[str]] = {}
    same_source_inferred_raw_target_source_counts: Counter[str] = Counter()
    same_source_delta_pattern_by_inferred_source: dict[str, Counter[str]] = {}
    actual_raw_root_source_counts: Counter[str] = Counter()
    actual_raw_root_source_by_owner: dict[str, Counter[str]] = {}
    turnover_source_formal_alignment_counts: Counter[str] = Counter()
    turnover_source_formal_owner_counts: Counter[str] = Counter()
    turnover_source_formal_owner_by_alignment: dict[str, Counter[str]] = {}
    turnover_source_formal_source_traders_by_alignment: dict[str, Counter[str]] = {}
    turnover_source_formal_current_position_bucket_by_alignment: dict[str, Counter[str]] = {}
    turnover_source_formal_policy_original_bucket_by_alignment: dict[str, Counter[str]] = {}
    turnover_source_formal_local_intended_bucket_by_alignment: dict[str, Counter[str]] = {}
    turnover_source_formal_unique_days_by_alignment: dict[str, set[str]] = {}
    carry_forward_age_samples: list[dict[str, Any]] = []
    sample_diffs: list[dict[str, Any]] = []
    surface_mismatch_samples: list[dict[str, Any]] = []
    upstream_target_sample_diffs: list[dict[str, Any]] = []
    same_source_sample_diffs: list[dict[str, Any]] = []
    turnover_source_formal_alignment_samples: list[dict[str, Any]] = []
    turnover_local_effect_counts: Counter[str] = Counter()
    turnover_local_effect_owner_counts: dict[str, Counter[str]] = {}
    turnover_local_effect_source_counts: dict[str, Counter[str]] = {}
    turnover_local_effect_day_value_delta: dict[str, dict[str, float]] = {}
    turnover_local_effect_day_segment_delta: dict[str, dict[str, float]] = {}
    behavior_path_local_action_counts: Counter[str] = Counter()
    behavior_path_formal_seat_action_counts: Counter[str] = Counter()
    behavior_path_formal_signal_action_counts: Counter[str] = Counter()
    behavior_path_local_target_source_counts: Counter[str] = Counter()
    behavior_path_local_action_source_counts: Counter[str] = Counter()
    behavior_path_order_outcome_counts: Counter[str] = Counter()
    behavior_path_target_effect_counts: Counter[str] = Counter()
    behavior_path_local_to_formal_seat_action_counts: dict[str, Counter[str]] = {}
    behavior_path_local_to_target_effect_counts: dict[str, Counter[str]] = {}
    behavior_path_target_effect_owner_counts: dict[str, Counter[str]] = {}
    behavior_path_target_effect_source_counts: dict[str, Counter[str]] = {}
    behavior_path_target_effect_day_value_delta: dict[str, dict[str, float]] = {}
    behavior_path_target_effect_day_segment_delta: dict[str, dict[str, float]] = {}
    behavior_path_target_effect_order_outcome_counts: dict[str, Counter[str]] = {}
    behavior_path_target_effect_samples: list[dict[str, Any]] = []

    for plan_day in plan_days:
        formal_map = _load_signal_map(formal_root / plan_day)
        raw_map = _load_signal_map(raw_root / plan_day)
        formal_order_actions_by_symbol = _load_order_actions_by_symbol(formal_root / plan_day)
        source_formal_map = (
            _load_signal_map(source_formal_root / plan_day)
            if isinstance(source_formal_root, Path)
            else {}
        )
        formal_symbols = set(formal_map.keys())
        raw_symbols = set(raw_map.keys())
        symbols = sorted(formal_symbols & raw_symbols)
        seat_ledger_path = seat_ledger_history_dir / f"{plan_day}_seat_ledger.json"
        formal_segment = formal_segment_metrics.get(plan_day, {})
        raw_segment = raw_segment_metrics.get(plan_day, {})
        segment_return_delta_raw_minus_formal = _safe_float(raw_segment.get("segment_return"), 0.0) - _safe_float(
            formal_segment.get("segment_return"), 0.0
        )
        value_delta_raw_minus_formal = _safe_float(raw_segment.get("value_delta"), 0.0) - _safe_float(
            formal_segment.get("value_delta"), 0.0
        )

        for raw_row in raw_map.values():
            raw_source = _classify_actual_raw_adapter_source(raw_row)
            actual_raw_root_source_counts[raw_source] += 1
            owner = str(raw_row.get("owner_trader") or "").strip() or "unknown"
            actual_raw_root_source_by_owner.setdefault(owner, Counter())[raw_source] += 1

        # This uses the source formal row rather than the raw adapter row so that
        # local intent, formal target, and executable order share one owner.
        for symbol, formal_row in sorted(formal_map.items()):
            if not isinstance(formal_row, dict):
                continue
            local_action = _classify_local_action(formal_row)
            formal_seat_action = str(formal_row.get("seat_action_mode") or "missing").strip().lower() or "missing"
            formal_signal_action = str(formal_row.get("signal_action") or "missing").strip().lower() or "missing"
            local_target_source = (
                str(formal_row.get("local_intended_target_position_source") or "missing").strip()
                or "missing"
            )
            local_action_source = (
                str(formal_row.get("local_action_intent_source") or "missing").strip() or "missing"
            )
            target_effect = _classify_local_to_formal_target_effect(formal_row)
            order_outcome = _classify_order_outcome(formal_order_actions_by_symbol.get(symbol, []))
            owner_trader = str(formal_row.get("owner_trader") or "unknown").strip() or "unknown"
            source_traders = "|".join(_string_list(formal_row.get("source_traders"))) or "unknown"

            behavior_path_local_action_counts[local_action] += 1
            behavior_path_formal_seat_action_counts[formal_seat_action] += 1
            behavior_path_formal_signal_action_counts[formal_signal_action] += 1
            behavior_path_local_target_source_counts[local_target_source] += 1
            behavior_path_local_action_source_counts[local_action_source] += 1
            behavior_path_order_outcome_counts[order_outcome] += 1
            behavior_path_target_effect_counts[target_effect] += 1
            behavior_path_local_to_formal_seat_action_counts.setdefault(local_action, Counter())[formal_seat_action] += 1
            behavior_path_local_to_target_effect_counts.setdefault(local_action, Counter())[target_effect] += 1
            behavior_path_target_effect_owner_counts.setdefault(target_effect, Counter())[owner_trader] += 1
            behavior_path_target_effect_source_counts.setdefault(target_effect, Counter())[source_traders] += 1
            behavior_path_target_effect_day_value_delta.setdefault(target_effect, {})[plan_day] = (
                value_delta_raw_minus_formal
            )
            behavior_path_target_effect_day_segment_delta.setdefault(target_effect, {})[plan_day] = (
                segment_return_delta_raw_minus_formal
            )
            behavior_path_target_effect_order_outcome_counts.setdefault(target_effect, Counter())[order_outcome] += 1
            if target_effect != "formal_equals_local" and len(behavior_path_target_effect_samples) < 40:
                behavior_path_target_effect_samples.append(
                    {
                        "plan_day": plan_day,
                        "symbol": symbol,
                        "owner_trader": owner_trader,
                        "local_action": local_action,
                        "formal_seat_action": formal_seat_action,
                        "formal_signal_action": formal_signal_action,
                        "local_target_position": _try_float(
                            formal_row.get("local_intended_target_position_before_position_sizing")
                        ),
                        "upstream_target_position": _try_float(formal_row.get("policy_original_target_position")),
                        "formal_target_position": _try_float(formal_row.get("target_position")),
                        "target_effect": target_effect,
                        "override_reason": str(formal_row.get("override_reason") or "").strip(),
                        "formal_order_outcome": order_outcome,
                    }
                )

        for symbol, formal_row in sorted(formal_map.items()):
            if not isinstance(formal_row, dict):
                continue
            if str(formal_row.get("override_reason") or "").strip() != "trading_policy_turnover_buy_budget_cap":
                continue
            raw_row_for_turnover = raw_map.get(symbol) if isinstance(raw_map.get(symbol), dict) else None
            alignment_key = _classify_source_formal_alignment(
                source_formal_row=source_formal_map.get(symbol),
                raw_row=raw_row_for_turnover,
            )
            turnover_source_formal_alignment_counts[alignment_key] += 1
            turnover_owner = str(formal_row.get("owner_trader") or "").strip() or "unknown"
            turnover_source_formal_owner_counts[turnover_owner] += 1
            turnover_source_formal_owner_by_alignment.setdefault(alignment_key, Counter())[turnover_owner] += 1
            turnover_sources = ",".join(
                str(item).strip()
                for item in list(formal_row.get("source_traders") or [])
                if str(item).strip()
            ) or "(empty)"
            turnover_source_formal_source_traders_by_alignment.setdefault(alignment_key, Counter())[turnover_sources] += 1
            turnover_source_formal_current_position_bucket_by_alignment.setdefault(alignment_key, Counter())[
                _bucket_turnover_current_position(formal_row.get("current_position"))
            ] += 1
            turnover_source_formal_policy_original_bucket_by_alignment.setdefault(alignment_key, Counter())[
                _bucket_turnover_policy_original(formal_row.get("policy_original_target_position"))
            ] += 1
            turnover_source_formal_local_intended_bucket_by_alignment.setdefault(alignment_key, Counter())[
                _bucket_turnover_local_intended(
                    formal_row.get("local_intended_target_position_before_position_sizing")
                )
            ] += 1
            turnover_source_formal_unique_days_by_alignment.setdefault(alignment_key, set()).add(plan_day)
            if len(turnover_source_formal_alignment_samples) < 40:
                source_formal_row = (
                    source_formal_map.get(symbol)
                    if isinstance(source_formal_map.get(symbol), dict)
                    else {}
                )
                source_formal_row = _dict_or_empty(source_formal_row)
                turnover_source_formal_alignment_samples.append(
                    {
                        "plan_day": plan_day,
                        "symbol": symbol,
                        "alignment_type": alignment_key,
                        "formal_target_position": _try_float(formal_row.get("target_position")),
                        "formal_policy_original_target_position": _try_float(
                            formal_row.get("policy_original_target_position")
                        ),
                        "formal_local_intended_target_position_before_position_sizing": _try_float(
                            formal_row.get("local_intended_target_position_before_position_sizing")
                        ),
                        "raw_target_position": None
                        if raw_row_for_turnover is None
                        else _try_float(raw_row_for_turnover.get("target_position")),
                        "raw_source_traders": []
                        if raw_row_for_turnover is None
                        else [
                            str(item).strip()
                            for item in list(raw_row_for_turnover.get("source_traders") or [])
                            if str(item).strip()
                        ],
                        "source_formal_target_position": _try_float(source_formal_row.get("target_position")),
                        "source_formal_policy_original_target_position": _try_float(
                            source_formal_row.get("policy_original_target_position")
                        ),
                        "source_formal_local_intended_target_position_before_position_sizing": _try_float(
                            source_formal_row.get("local_intended_target_position_before_position_sizing")
                        ),
                    }
                )

        for symbol in sorted(formal_symbols - raw_symbols):
            surface_mismatch_counts["formal_only_symbol"] += 1
            formal_row = _dict_or_empty(formal_map.get(symbol))
            mismatch_type = "formal_only_symbol"
            formal_reason = str(formal_row.get("override_reason") or "").strip() or "missing_override_reason"
            formal_owner = str(formal_row.get("owner_trader") or "").strip() or "unknown"
            formal_sources = ",".join(
                str(item)
                for item in _string_list(formal_row.get("source_traders"))
            ) or "(empty)"
            surface_mismatch_reason_counts_by_type.setdefault(mismatch_type, Counter())[formal_reason] += 1
            surface_mismatch_owner_counts_by_type.setdefault(mismatch_type, Counter())[formal_owner] += 1
            surface_mismatch_source_trader_counts_by_type.setdefault(mismatch_type, Counter())[formal_sources] += 1
            surface_mismatch_day_value_delta_by_type.setdefault(mismatch_type, {})[plan_day] = value_delta_raw_minus_formal
            surface_mismatch_day_segment_return_delta_by_type.setdefault(mismatch_type, {})[plan_day] = (
                segment_return_delta_raw_minus_formal
            )
            surface_mismatch_reason_day_value_delta_by_type.setdefault(mismatch_type, {}).setdefault(formal_reason, {})[
                plan_day
            ] = value_delta_raw_minus_formal
            surface_mismatch_reason_day_segment_delta_by_type.setdefault(mismatch_type, {}).setdefault(
                formal_reason, {}
            )[plan_day] = segment_return_delta_raw_minus_formal
            surface_mismatch_owner_counts_by_reason_and_type.setdefault(mismatch_type, {}).setdefault(
                formal_reason, Counter()
            )[formal_owner] += 1
            surface_mismatch_source_counts_by_reason_and_type.setdefault(mismatch_type, {}).setdefault(
                formal_reason, Counter()
            )[formal_sources] += 1
            if len(surface_mismatch_samples) < 50:
                surface_mismatch_samples.append(
                    {
                        "plan_day": plan_day,
                        "symbol": symbol,
                        "surface_mismatch_type": "formal_only_symbol",
                        "formal_target_position": _safe_float(formal_row.get("target_position"), 0.0),
                        "formal_override_reason": str(formal_row.get("override_reason") or "").strip(),
                        "formal_source_traders": [
                            str(item)
                            for item in _string_list(formal_row.get("source_traders"))
                        ],
                    }
                )

        for symbol in sorted(raw_symbols - formal_symbols):
            surface_mismatch_counts["raw_only_symbol"] += 1
            raw_row = _dict_or_empty(raw_map.get(symbol))
            mismatch_type = "raw_only_symbol"
            raw_reason = str(raw_row.get("override_reason") or "").strip() or "missing_override_reason"
            raw_owner = str(raw_row.get("owner_trader") or "").strip() or "unknown"
            raw_sources = ",".join(
                str(item)
                for item in _string_list(raw_row.get("source_traders"))
            ) or "(empty)"
            surface_mismatch_reason_counts_by_type.setdefault(mismatch_type, Counter())[raw_reason] += 1
            surface_mismatch_owner_counts_by_type.setdefault(mismatch_type, Counter())[raw_owner] += 1
            surface_mismatch_source_trader_counts_by_type.setdefault(mismatch_type, Counter())[raw_sources] += 1
            surface_mismatch_day_value_delta_by_type.setdefault(mismatch_type, {})[plan_day] = value_delta_raw_minus_formal
            surface_mismatch_day_segment_return_delta_by_type.setdefault(mismatch_type, {})[plan_day] = (
                segment_return_delta_raw_minus_formal
            )
            surface_mismatch_reason_day_value_delta_by_type.setdefault(mismatch_type, {}).setdefault(raw_reason, {})[
                plan_day
            ] = value_delta_raw_minus_formal
            surface_mismatch_reason_day_segment_delta_by_type.setdefault(mismatch_type, {}).setdefault(
                raw_reason, {}
            )[plan_day] = segment_return_delta_raw_minus_formal
            surface_mismatch_owner_counts_by_reason_and_type.setdefault(mismatch_type, {}).setdefault(
                raw_reason, Counter()
            )[raw_owner] += 1
            surface_mismatch_source_counts_by_reason_and_type.setdefault(mismatch_type, {}).setdefault(
                raw_reason, Counter()
            )[raw_sources] += 1
            if len(surface_mismatch_samples) < 50:
                surface_mismatch_samples.append(
                    {
                        "plan_day": plan_day,
                        "symbol": symbol,
                        "surface_mismatch_type": "raw_only_symbol",
                        "raw_target_position": _safe_float(raw_row.get("target_position"), 0.0),
                        "raw_override_reason": str(raw_row.get("override_reason") or "").strip(),
                        "raw_source_traders": [
                            str(item)
                            for item in _string_list(raw_row.get("source_traders"))
                        ],
                    }
                )

        for symbol in symbols:
            formal_row = _dict_or_empty(formal_map.get(symbol))
            raw_row = _dict_or_empty(raw_map.get(symbol))
            formal_target = _safe_float(formal_row.get("target_position"), 0.0)
            raw_target = _safe_float(raw_row.get("target_position"), 0.0)
            pattern = _classify_delta(raw_target=raw_target, formal_target=formal_target)
            if pattern == "equal":
                continue

            delta_pattern_counts[pattern] += 1
            override_reason = _resolve_formal_override_reason(
                formal_row=formal_row,
                raw_row=raw_row,
            )
            override_reason_counts[override_reason] += 1
            delta_pattern_by_reason.setdefault(pattern, Counter())[override_reason] += 1
            actual_raw_source = _classify_actual_raw_adapter_source(raw_row)
            delta_pattern_by_actual_raw_source.setdefault(actual_raw_source, Counter())[pattern] += 1
            override_reason_counts_by_actual_raw_source.setdefault(actual_raw_source, Counter())[override_reason] += 1
            delta_pattern_by_actual_raw_source_and_reason.setdefault(actual_raw_source, {}).setdefault(
                override_reason,
                Counter(),
            )[pattern] += 1
            source_traders = [
                str(item).strip()
                for item in list(formal_row.get("source_traders") or [])
                if str(item).strip()
            ]
            owner_trader = str(formal_row.get("owner_trader") or "unknown").strip() or "unknown"
            source_traders_key = "|".join(source_traders) if source_traders else "unknown"
            local_effect = _classify_from_local_intended_constraint_effect(
                formal_row=formal_row,
                raw_row=raw_row,
            )
            if local_effect is not None:
                from_local_intended_constraint_effect_counts_by_reason.setdefault(
                    override_reason,
                    Counter(),
                )[local_effect] += 1
                if override_reason == "trading_policy_turnover_buy_budget_cap":
                    turnover_local_effect_counts[local_effect] += 1
                    turnover_local_effect_owner_counts.setdefault(local_effect, Counter())[owner_trader] += 1
                    turnover_local_effect_source_counts.setdefault(local_effect, Counter())[source_traders_key] += 1
                    turnover_local_effect_day_value_delta.setdefault(local_effect, {})[plan_day] = (
                        value_delta_raw_minus_formal
                    )
                    turnover_local_effect_day_segment_delta.setdefault(local_effect, {})[plan_day] = (
                        segment_return_delta_raw_minus_formal
                    )
            override_reason_owner_counts.setdefault(override_reason, Counter())[owner_trader] += 1
            override_reason_source_trader_counts.setdefault(override_reason, Counter())[source_traders_key] += 1
            override_reason_day_value_delta.setdefault(override_reason, {})[plan_day] = value_delta_raw_minus_formal
            override_reason_day_segment_delta.setdefault(override_reason, {})[
                plan_day
            ] = segment_return_delta_raw_minus_formal
            if "policy_hold_carry_forward" in source_traders:
                carry_forward_age_samples.append(
                    _build_carry_forward_age_sample(
                        plan_day=plan_day,
                        symbol=symbol,
                        seat_ledger_path=seat_ledger_path,
                    )
                )

            if len(sample_diffs) < 30:
                sample_diffs.append(
                    {
                        "plan_day": plan_day,
                        "symbol": symbol,
                        "raw_target_position": float(raw_target),
                        "formal_target_position": float(formal_target),
                        "delta_pattern": pattern,
                        "formal_override_reason": override_reason,
                        "formal_source_traders": source_traders,
                    }
                )

        for symbol in sorted(formal_symbols):
            formal_row = _dict_or_empty(formal_map.get(symbol))
            upstream_target = _try_float(formal_row.get("policy_original_target_position"))
            if upstream_target is None:
                upstream_target = _try_float(formal_row.get("target_position"))
            if upstream_target is not None:
                formal_target = _safe_float(formal_row.get("target_position"), 0.0)
                upstream_raw_row = {
                    "target_position": float(upstream_target),
                    "override_reason": "upstream_target_position_baseline",
                }
                upstream_pattern = _classify_delta(
                    raw_target=float(upstream_target),
                    formal_target=formal_target,
                )
                if upstream_pattern != "equal":
                    upstream_target_delta_pattern_counts[upstream_pattern] += 1
                    upstream_reason = _resolve_formal_override_reason(
                        formal_row=formal_row,
                        raw_row=upstream_raw_row,
                    )
                    upstream_target_override_reason_counts[upstream_reason] += 1
                    upstream_target_delta_pattern_by_reason.setdefault(
                        upstream_pattern, Counter()
                    )[upstream_reason] += 1
                    if len(upstream_target_sample_diffs) < 30:
                        upstream_target_sample_diffs.append(
                            {
                                "plan_day": plan_day,
                                "symbol": symbol,
                                "upstream_target_position": float(upstream_target),
                                "formal_target_position": float(formal_target),
                                "delta_pattern": upstream_pattern,
                                "formal_override_reason": upstream_reason,
                                "formal_source_traders": [
                                    str(item).strip()
                                    for item in list(formal_row.get("source_traders") or [])
                                    if str(item).strip()
                                ],
                            }
                        )

            inferred_raw_target, inferred_raw_target_source = _infer_same_source_raw_target_with_source(formal_row)
            if inferred_raw_target is None:
                continue
            formal_target = _safe_float(formal_row.get("target_position"), 0.0)
            inferred_raw_row = {
                "target_position": float(inferred_raw_target),
                "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
            }
            pattern = _classify_delta(raw_target=float(inferred_raw_target), formal_target=formal_target)
            if pattern == "equal":
                continue
            same_source_delta_pattern_counts[pattern] += 1
            same_source_inferred_raw_target_source_counts[inferred_raw_target_source] += 1
            same_source_delta_pattern_by_inferred_source.setdefault(
                inferred_raw_target_source, Counter()
            )[pattern] += 1
            same_source_reason = _resolve_formal_override_reason(
                formal_row=formal_row,
                raw_row=inferred_raw_row,
            )
            same_source_override_reason_counts[same_source_reason] += 1
            same_source_delta_pattern_by_reason.setdefault(pattern, Counter())[same_source_reason] += 1
            if len(same_source_sample_diffs) < 30:
                same_source_sample_diffs.append(
                    {
                        "plan_day": plan_day,
                        "symbol": symbol,
                        "same_source_inferred_raw_target_position": float(inferred_raw_target),
                        "same_source_inferred_raw_target_source": inferred_raw_target_source,
                        "formal_target_position": float(formal_target),
                        "delta_pattern": pattern,
                        "formal_override_reason": same_source_reason,
                        "formal_source_traders": [
                            str(item).strip()
                            for item in list(formal_row.get("source_traders") or [])
                            if str(item).strip()
                        ],
                    }
                )

    carry_forward_ok = [row for row in carry_forward_age_samples if str(row.get("status") or "") == "ok"]
    carry_forward_missing = [row for row in carry_forward_age_samples if str(row.get("status") or "") != "ok"]
    latest_buy_ages = [
        int(row["latest_buy_trading_day_age"])
        for row in carry_forward_ok
        if isinstance(row.get("latest_buy_trading_day_age"), int)
    ]
    oldest_lot_ages = [
        int(row["oldest_lot_trading_day_age"])
        for row in carry_forward_ok
        if isinstance(row.get("oldest_lot_trading_day_age"), int)
    ]
    latest_buy_threshold_counts = {
        "gt_5": int(sum(1 for value in latest_buy_ages if value > 5)),
        "gt_10": int(sum(1 for value in latest_buy_ages if value > 10)),
        "gt_20": int(sum(1 for value in latest_buy_ages if value > 20)),
    }
    surface_mismatch_summary_by_type: dict[str, dict[str, Any]] = {}
    for mismatch_type in sorted(surface_mismatch_counts.keys()):
        day_value_map = surface_mismatch_day_value_delta_by_type.get(mismatch_type, {})
        day_segment_map = surface_mismatch_day_segment_return_delta_by_type.get(mismatch_type, {})
        reason_summary: dict[str, Any] = {}
        for reason in sorted(surface_mismatch_reason_counts_by_type.get(mismatch_type, Counter()).keys()):
            reason_summary[reason] = {
                "count": int(surface_mismatch_reason_counts_by_type.get(mismatch_type, Counter())[reason]),
                "owner_counts": _sorted_counter_dict(
                    surface_mismatch_owner_counts_by_reason_and_type.get(mismatch_type, {}).get(reason, Counter())
                ),
                "source_trader_counts": _sorted_counter_dict(
                    surface_mismatch_source_counts_by_reason_and_type.get(mismatch_type, {}).get(reason, Counter())
                ),
                **_build_day_level_delta_summary(
                    day_segment_delta_map=surface_mismatch_reason_day_segment_delta_by_type.get(mismatch_type, {}).get(
                        reason, {}
                    ),
                    day_value_delta_map=surface_mismatch_reason_day_value_delta_by_type.get(mismatch_type, {}).get(
                        reason, {}
                    ),
                ),
            }
        surface_mismatch_summary_by_type[mismatch_type] = {
            "count": int(surface_mismatch_counts[mismatch_type]),
            "reason_counts": _sorted_counter_dict(surface_mismatch_reason_counts_by_type.get(mismatch_type, Counter())),
            "owner_counts": _sorted_counter_dict(surface_mismatch_owner_counts_by_type.get(mismatch_type, Counter())),
            "source_trader_counts": _sorted_counter_dict(
                surface_mismatch_source_trader_counts_by_type.get(mismatch_type, Counter())
            ),
            **_build_day_level_delta_summary(
                day_segment_delta_map=day_segment_map,
                day_value_delta_map=day_value_map,
            ),
            "reason_summary": reason_summary,
        }
    override_reason_summary: dict[str, dict[str, Any]] = {}
    for reason in sorted(override_reason_counts.keys()):
        override_reason_summary[reason] = {
            "count": int(override_reason_counts[reason]),
            "owner_counts": _sorted_counter_dict(override_reason_owner_counts.get(reason, Counter())),
            "source_trader_counts": _sorted_counter_dict(
                override_reason_source_trader_counts.get(reason, Counter())
            ),
            **_build_day_level_delta_summary(
                day_segment_delta_map=override_reason_day_segment_delta.get(reason, {}),
                day_value_delta_map=override_reason_day_value_delta.get(reason, {}),
            ),
        }

    payload = {
        "status": "ok",
        "generated_from": compare_last_path.as_posix(),
        "sandbox_root": sandbox_root.as_posix(),
        "formal_root": formal_root.as_posix(),
        "raw_root": raw_root.as_posix(),
        "plan_day_count": int(len(plan_days)),
        "compare_headline": str(compare_section.get("headline") or ""),
        "compare_metrics": {
            "formal_total_return": formal_metrics.get("total_return"),
            "raw_total_return": raw_metrics.get("total_return"),
            "formal_max_drawdown": formal_metrics.get("max_drawdown"),
            "raw_max_drawdown": raw_metrics.get("max_drawdown"),
            "formal_trade_count": formal_metrics.get("trade_count"),
            "raw_trade_count": raw_metrics.get("trade_count"),
        },
        "constraint_attribution": {
            "comparison_scope": "shared_symbol_rows_only",
            "surface_mismatch_excluded_from_override_attribution": True,
            "surface_mismatch_counts": dict(sorted(surface_mismatch_counts.items())),
            "surface_mismatch_summary_by_type": surface_mismatch_summary_by_type,
            "surface_mismatch_samples": surface_mismatch_samples,
            "delta_pattern_counts": dict(sorted(delta_pattern_counts.items())),
            "override_reason_counts": dict(sorted(override_reason_counts.items())),
            "override_reason_summary": override_reason_summary,
            "delta_pattern_by_reason": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(delta_pattern_by_reason.items())
            },
            "delta_pattern_by_actual_raw_source": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(delta_pattern_by_actual_raw_source.items())
            },
            "override_reason_counts_by_actual_raw_source": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(override_reason_counts_by_actual_raw_source.items())
            },
            "delta_pattern_by_actual_raw_source_and_reason": {
                source: {
                    reason: dict(sorted(bucket.items()))
                    for reason, bucket in sorted(reason_map.items())
                }
                for source, reason_map in sorted(delta_pattern_by_actual_raw_source_and_reason.items())
            },
            "from_local_intended_constraint_effect_counts_by_reason": {
                reason: dict(sorted(bucket.items()))
                for reason, bucket in sorted(from_local_intended_constraint_effect_counts_by_reason.items())
            },
            "sample_differences": sample_diffs,
        },
        "upstream_target_owner_attribution": {
            "comparison_scope": "formal_rows_vs_upstream_target_position",
            "delta_pattern_counts": dict(sorted(upstream_target_delta_pattern_counts.items())),
            "override_reason_counts": dict(sorted(upstream_target_override_reason_counts.items())),
            "delta_pattern_by_reason": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(upstream_target_delta_pattern_by_reason.items())
            },
            "sample_differences": upstream_target_sample_diffs,
        },
        "same_source_formal_row_attribution": {
            "comparison_scope": "formal_rows_reconstructed_to_same_source_raw",
            "delta_pattern_counts": dict(sorted(same_source_delta_pattern_counts.items())),
            "override_reason_counts": dict(sorted(same_source_override_reason_counts.items())),
            "inferred_raw_target_source_counts": dict(sorted(same_source_inferred_raw_target_source_counts.items())),
            "delta_pattern_by_inferred_raw_target_source": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(same_source_delta_pattern_by_inferred_source.items())
            },
            "delta_pattern_by_reason": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(same_source_delta_pattern_by_reason.items())
            },
            "sample_differences": same_source_sample_diffs,
        },
        "raw_adapter_source_breakdown": {
            "actual_raw_root_source_counts": dict(sorted(actual_raw_root_source_counts.items())),
            "actual_raw_root_source_counts_by_owner": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(actual_raw_root_source_by_owner.items())
            },
        },
        "behavior_path_attribution": {
            "comparison_scope": "source_formal_rows_with_local_intent_to_formal_order_trace",
            "semantic_boundary": (
                "local intent is a learning-layer diagnostic; formal target and orders remain downstream-owned"
            ),
            "formal_signal_row_count": int(sum(behavior_path_target_effect_counts.values())),
            "local_action_counts": _sorted_counter_dict(behavior_path_local_action_counts),
            "formal_seat_action_counts": _sorted_counter_dict(behavior_path_formal_seat_action_counts),
            "formal_signal_action_counts": _sorted_counter_dict(behavior_path_formal_signal_action_counts),
            "local_target_source_counts": _sorted_counter_dict(behavior_path_local_target_source_counts),
            "local_action_source_counts": _sorted_counter_dict(behavior_path_local_action_source_counts),
            "formal_order_outcome_counts": _sorted_counter_dict(behavior_path_order_outcome_counts),
            "local_to_formal_seat_action_counts": {
                key: _sorted_counter_dict(bucket)
                for key, bucket in sorted(behavior_path_local_to_formal_seat_action_counts.items())
            },
            "local_to_formal_target_effect_counts": {
                key: _sorted_counter_dict(bucket)
                for key, bucket in sorted(behavior_path_local_to_target_effect_counts.items())
            },
            "target_effect_counts": _sorted_counter_dict(behavior_path_target_effect_counts),
            "target_effect_summary": _build_effect_summary(
                effect_counts=behavior_path_target_effect_counts,
                owner_counts_by_effect=behavior_path_target_effect_owner_counts,
                source_counts_by_effect=behavior_path_target_effect_source_counts,
                day_segment_delta_by_effect=behavior_path_target_effect_day_segment_delta,
                day_value_delta_by_effect=behavior_path_target_effect_day_value_delta,
            ),
            "target_effect_formal_order_outcome_counts": {
                key: _sorted_counter_dict(bucket)
                for key, bucket in sorted(behavior_path_target_effect_order_outcome_counts.items())
            },
            "target_effect_samples": behavior_path_target_effect_samples,
        },
        "turnover_buy_budget_cap_source_formal_alignment": {
            "status": "ok" if isinstance(source_formal_root, Path) else "source_formal_root_missing",
            "comparison_scope": "current_formal_turnover_buy_budget_cap_rows_vs_raw_root_source_formal",
            "source_formal_root": source_formal_root.as_posix() if isinstance(source_formal_root, Path) else "",
            "alignment_counts": dict(sorted(turnover_source_formal_alignment_counts.items())),
            "owner_counts": dict(sorted(turnover_source_formal_owner_counts.items())),
            "alignment_owner_counts": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(turnover_source_formal_owner_by_alignment.items())
            },
            "alignment_source_trader_counts": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(turnover_source_formal_source_traders_by_alignment.items())
            },
            "alignment_current_position_buckets": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(turnover_source_formal_current_position_bucket_by_alignment.items())
            },
            "alignment_policy_original_buckets": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(turnover_source_formal_policy_original_bucket_by_alignment.items())
            },
            "alignment_local_intended_buckets": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(turnover_source_formal_local_intended_bucket_by_alignment.items())
            },
            "alignment_unique_day_counts": {
                key: int(len(days))
                for key, days in sorted(turnover_source_formal_unique_days_by_alignment.items())
            },
            "sample_differences": turnover_source_formal_alignment_samples,
        },
        "turnover_buy_budget_cap_local_intended_effect_summary": {
            "status": "ok",
            "comparison_scope": "shared_symbol_rows_only_actual_raw_source_from_local_intended",
            "effect_counts": dict(sorted(turnover_local_effect_counts.items())),
            "effect_summary": _build_effect_summary(
                effect_counts=turnover_local_effect_counts,
                owner_counts_by_effect=turnover_local_effect_owner_counts,
                source_counts_by_effect=turnover_local_effect_source_counts,
                day_segment_delta_by_effect=turnover_local_effect_day_segment_delta,
                day_value_delta_by_effect=turnover_local_effect_day_value_delta,
            ),
            "focus_effects": {
                key: _build_effect_summary(
                    effect_counts=Counter({key: turnover_local_effect_counts.get(key, 0)})
                    if turnover_local_effect_counts.get(key, 0) > 0
                    else Counter(),
                    owner_counts_by_effect=turnover_local_effect_owner_counts,
                    source_counts_by_effect=turnover_local_effect_source_counts,
                    day_segment_delta_by_effect=turnover_local_effect_day_segment_delta,
                    day_value_delta_by_effect=turnover_local_effect_day_value_delta,
                ).get(key, {"count": 0})
                for key in (
                    "local_alpha_trimmed_below_local",
                    "upstream_high_target_capped_but_still_above_local",
                )
            },
        },
        "carry_forward_aging": {
            "sample_count": int(len(carry_forward_age_samples)),
            "lot_metadata_ready_count": int(len(carry_forward_ok)),
            "lot_metadata_missing_count": int(len(carry_forward_missing)),
            "diagnostic_priority": "secondary",
            "not_primary_optimization_target": True,
            "latest_buy_trading_day_age": _summarize_int_distribution(latest_buy_ages),
            "oldest_lot_trading_day_age": _summarize_int_distribution(oldest_lot_ages),
            "latest_buy_threshold_counts": latest_buy_threshold_counts,
            "missing_lot_samples": carry_forward_missing[:20],
            "sample": carry_forward_age_samples[:30],
        },
        "facts_only": True,
    }
    if write:
        target_path = output_path or (sandbox_root / "light_formal_vs_raw_compare_attribution_last.json")
        _safe_write_json(target_path, payload)
        payload["artifact_path"] = target_path.as_posix()
    return payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构造 light formal vs raw 长窗 compare 的约束归因与 carry-forward 年龄摘要")
    parser.add_argument("--compare-last", required=True, help="compare 主产物路径")
    parser.add_argument(
        "--output-path",
        default="",
        help="归因摘要输出路径；为空则默认写到 compare sandbox 根目录",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    compare_last_path = Path(str(args.compare_last))
    output_path = Path(str(args.output_path)) if str(args.output_path).strip() else None
    payload = generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last_path,
        output_path=output_path,
        write=True,
    )
    status = str(payload.get("status") or "unknown")
    print("build_light_formal_vs_raw_compare_attribution ok" if status == "ok" else "build_light_formal_vs_raw_compare_attribution missing_inputs")
    print(f"compare_last {compare_last_path.as_posix()}")
    if output_path is not None:
        print(f"output_path {output_path.as_posix()}")
    if status == "ok":
        aging = _dict_or_empty(payload.get("carry_forward_aging"))
        summary = _dict_or_empty(aging.get("latest_buy_threshold_counts"))
        print(f"carry_forward_sample_count {int(aging.get('sample_count') or 0)}")
        print(f"carry_forward_latest_buy_gt_5 {int(summary.get('gt_5') or 0)}")
        print("说明 reads=compare_sandbox_only writes=compare_sandbox_only local_only=true")
        return 0
    print(f"status={status}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
