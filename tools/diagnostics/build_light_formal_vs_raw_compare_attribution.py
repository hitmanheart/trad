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

EPSILON = 1e-12


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _try_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    preferred = (
        "trading_plan_final.json",
        "trading_plan_default.json",
        "trading_plan_baseline.json",
    )
    for name in preferred:
        candidate = day_dir / name
        if candidate.exists():
            return candidate
    matches = sorted(day_dir.glob("trading_plan*.json"))
    return matches[0] if matches else None


def _load_signal_map(day_dir: Path) -> dict[str, dict[str, Any]]:
    plan_path = _resolve_plan_file(day_dir)
    payload = _read_json_dict(plan_path) if isinstance(plan_path, Path) else None
    rows = payload.get("signals") if isinstance(payload, dict) and isinstance(payload.get("signals"), list) else []
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        out[symbol] = dict(row)
    return out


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
    seats = payload.get("seats") if isinstance(payload, dict) and isinstance(payload.get("seats"), dict) else {}
    lots_by_symbol: dict[str, list[dict[str, Any]]] = {}
    for seat_row in seats.values():
        positions = seat_row.get("positions") if isinstance(seat_row, dict) and isinstance(seat_row.get("positions"), dict) else {}
        for symbol, pos_row in positions.items():
            if not isinstance(pos_row, dict):
                continue
            symbol_text = str(symbol or "").strip()
            if not symbol_text:
                continue
            purchase_lots = pos_row.get("purchase_lots") if isinstance(pos_row.get("purchase_lots"), list) else []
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

    compare_plan_roots = compare_payload.get("compare_plan_roots") if isinstance(compare_payload.get("compare_plan_roots"), dict) else {}
    formal_root = Path(str(compare_plan_roots.get("formal_resolved_root") or "").strip())
    raw_root = Path(str(compare_plan_roots.get("raw_root") or "").strip())
    seat_ledger_history_dir = Path(
        str(
            (
                ((compare_payload.get("round2") or {}).get("snapshot_build") or {})
                .get("seat_ledger_history_dir")
                or ""
            )
        ).strip()
    )
    sandbox_root = compare_last_path.parent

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
    delta_pattern_by_reason: dict[str, Counter[str]] = {}
    carry_forward_age_samples: list[dict[str, Any]] = []
    sample_diffs: list[dict[str, Any]] = []

    for plan_day in plan_days:
        formal_map = _load_signal_map(formal_root / plan_day)
        raw_map = _load_signal_map(raw_root / plan_day)
        symbols = sorted(set(formal_map.keys()) | set(raw_map.keys()))
        seat_ledger_path = seat_ledger_history_dir / f"{plan_day}_seat_ledger.json"
        for symbol in symbols:
            formal_row = formal_map.get(symbol) if isinstance(formal_map.get(symbol), dict) else {}
            raw_row = raw_map.get(symbol) if isinstance(raw_map.get(symbol), dict) else {}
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

            source_traders = [
                str(item).strip()
                for item in list(formal_row.get("source_traders") or [])
                if str(item).strip()
            ]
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

    payload = {
        "status": "ok",
        "generated_from": compare_last_path.as_posix(),
        "sandbox_root": sandbox_root.as_posix(),
        "formal_root": formal_root.as_posix(),
        "raw_root": raw_root.as_posix(),
        "plan_day_count": int(len(plan_days)),
        "compare_headline": str(((compare_payload.get("compare") or {}).get("headline") or "")),
        "compare_metrics": {
            "formal_total_return": ((compare_payload.get("formal") or {}).get("metrics") or {}).get("total_return"),
            "raw_total_return": ((compare_payload.get("raw") or {}).get("metrics") or {}).get("total_return"),
            "formal_max_drawdown": ((compare_payload.get("formal") or {}).get("metrics") or {}).get("max_drawdown"),
            "raw_max_drawdown": ((compare_payload.get("raw") or {}).get("metrics") or {}).get("max_drawdown"),
            "formal_trade_count": ((compare_payload.get("formal") or {}).get("metrics") or {}).get("trade_count"),
            "raw_trade_count": ((compare_payload.get("raw") or {}).get("metrics") or {}).get("trade_count"),
        },
        "constraint_attribution": {
            "delta_pattern_counts": dict(sorted(delta_pattern_counts.items())),
            "override_reason_counts": dict(sorted(override_reason_counts.items())),
            "delta_pattern_by_reason": {
                key: dict(sorted(bucket.items()))
                for key, bucket in sorted(delta_pattern_by_reason.items())
            },
            "sample_differences": sample_diffs,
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
        aging = payload.get("carry_forward_aging") if isinstance(payload.get("carry_forward_aging"), dict) else {}
        summary = aging.get("latest_buy_threshold_counts") if isinstance(aging.get("latest_buy_threshold_counts"), dict) else {}
        print(f"carry_forward_sample_count {int(aging.get('sample_count') or 0)}")
        print(f"carry_forward_latest_buy_gt_5 {int(summary.get('gt_5') or 0)}")
        print("说明 reads=compare_sandbox_only writes=compare_sandbox_only local_only=true")
        return 0
    print(f"status={status}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
