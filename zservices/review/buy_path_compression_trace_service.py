"""
文件路径：zservices/review/buy_path_compression_trace_service.py
文件名：buy_path_compression_trace_service.py
文件职责：生成 buy path compression 只读追踪结果，回答单票从学习意图到最终订单在哪一层被压缩。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_generation_shared import (
    formal_team_plan_file_candidates,
)

DEFAULT_INPUT_ROOT = Path("reports") / "trader_plans"
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "test"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_readonly_formal_plan_path(plan_dir: Path) -> Path | None:
    for name in formal_team_plan_file_candidates():
        candidate = plan_dir / name
        if candidate.exists():
            return candidate
    return None


def _f(value: object) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _signal_rows_by_symbol(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    out: dict[str, dict[str, Any]] = {}
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        out[symbol] = dict(row)
    return out


def _rebalance_rows_by_symbol(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    diag = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    root = diag.get("rebalance_scheduler") if isinstance(diag.get("rebalance_scheduler"), dict) else {}
    exec_diag = diag.get("executable_orders") if isinstance(diag.get("executable_orders"), dict) else {}
    if not root and isinstance(exec_diag.get("rebalance_scheduler"), dict):
        root = exec_diag.get("rebalance_scheduler")
    per_symbol = root.get("per_symbol") if isinstance(root.get("per_symbol"), dict) else {}
    out: dict[str, dict[str, Any]] = {}
    for symbol, row in per_symbol.items():
        if not isinstance(row, dict):
            continue
        out[str(symbol)] = dict(row)
    return out


def _orders_by_symbol(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    trading_plan = payload.get("trading_plan") if isinstance(payload.get("trading_plan"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    out: dict[str, list[dict[str, Any]]] = {}
    for row in orders:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        out.setdefault(symbol, []).append(dict(row))
    return out


def _preview_order_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    preview: list[dict[str, Any]] = []
    for row in rows[:5]:
        preview.append(
            {
                "action": str(row.get("action") or ""),
                "quantity": int(row.get("quantity") or 0),
                "value": _f(row.get("value")),
                "policy_scope": str(row.get("policy_scope") or ""),
                "seat_id": str(row.get("seat_id") or ""),
                "owner_trader": str(row.get("owner_trader") or ""),
                "override_reason": str(row.get("override_reason") or ""),
            }
        )
    return preview


def _build_symbol_trace(
    *,
    symbol: str,
    signal_row: dict[str, Any],
    rebalance_row: dict[str, Any] | None,
    order_rows: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    rebalance = rebalance_row if isinstance(rebalance_row, dict) else {}
    orders = list(order_rows or [])

    local_intended = _f(signal_row.get("local_intended_target_position_before_position_sizing"))
    policy_original = _f(signal_row.get("policy_original_target_position"))
    final_target = _f(signal_row.get("final_target_position"))
    if final_target is None:
        final_target = _f(signal_row.get("target_position"))
    desired_delta = _f(signal_row.get("desired_delta_position"))
    if desired_delta is None:
        desired_delta = _f(rebalance.get("desired_delta_position"))
    scheduled_target_today = _f(signal_row.get("scheduled_target_today"))
    if scheduled_target_today is None:
        scheduled_target_today = _f(rebalance.get("scheduled_target_today"))
    current_position = _f(signal_row.get("current_position"))
    if current_position is None:
        current_position = _f(rebalance.get("current_position"))

    policy_gap = None
    if local_intended is not None and policy_original is not None:
        policy_gap = float(policy_original - local_intended)

    sizing_gap = None
    if policy_original is not None and final_target is not None:
        sizing_gap = float(final_target - policy_original)

    scheduling_gap = None
    if final_target is not None and scheduled_target_today is not None:
        scheduling_gap = float(scheduled_target_today - final_target)

    requested_buy = bool((local_intended or 0.0) > 0.0 or (policy_original or 0.0) > 0.0 or (final_target or 0.0) > 0.0)
    has_buy_order = any(str(row.get("action") or "").strip().lower() == "buy" for row in orders)
    execution_status = "buy_order_found" if has_buy_order else ("no_buy_order" if requested_buy else "no_buy_requested")

    compression_layer = "none"
    if requested_buy and not has_buy_order:
        compression_layer = "order_builder_or_execution_constraint"
    elif scheduling_gap is not None and scheduling_gap < -1e-12:
        compression_layer = "rebalance_scheduler"
    elif sizing_gap is not None and sizing_gap < -1e-12:
        compression_layer = "position_sizing_or_trading_policy"
    elif policy_gap is not None and policy_gap < -1e-12:
        compression_layer = "team_or_upstream"

    return {
        "symbol": str(symbol),
        "owner_trader": str(signal_row.get("owner_trader") or signal_row.get("seat_id") or ""),
        "seat_id": str(signal_row.get("seat_id") or ""),
        "seat_action_mode": str(signal_row.get("seat_action_mode") or ""),
        "learning_intent": {
            "local_intended_target_position_before_position_sizing": local_intended,
            "policy_original_target_position": policy_original,
            "policy_gap_vs_local_intent": policy_gap,
            "source": str(signal_row.get("learning_intent_behavior_source") or ""),
        },
        "position_sizing": {
            "final_target_position": final_target,
            "sizing_gap_vs_policy_original": sizing_gap,
            "target_position_source": str(rebalance.get("target_position_source") or ""),
        },
        "rebalance_scheduler": {
            "current_position": current_position,
            "desired_delta_position": desired_delta,
            "scheduled_target_today": scheduled_target_today,
            "scheduling_gap_vs_final_target": scheduling_gap,
            "local_urgency_source": str(rebalance.get("local_urgency_source") or ""),
        },
        "execution": {
            "buy_order_found": bool(has_buy_order),
            "order_count_for_symbol": int(len(orders)),
            "orders_preview": _preview_order_rows(orders),
            "status": execution_status,
        },
        "compression_judgement": {
            "dominant_layer": compression_layer,
            "requested_buy": bool(requested_buy),
            "has_buy_order": bool(has_buy_order),
        },
    }


def generate_buy_path_compression_trace(
    *,
    as_of_date: str,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    symbols: list[str] | None = None,
    write: bool = True,
) -> dict[str, Any]:
    plan_dir = Path(input_root) / str(as_of_date)
    plan_path = _resolve_readonly_formal_plan_path(plan_dir) or (plan_dir / "trading_plan_final.json")
    payload = _load_json_dict(plan_path)

    result: dict[str, Any] = {
        "schema_version": 1,
        "schema_id": "buy_path_compression_trace_v1",
        "generated_at": _utc_now_iso(),
        "facts_only": True,
        "read_only": True,
        "usage_contract": {
            "result_usage_scope": "buy_path_readonly_trace_only",
            "must_not_read_as": [
                "formal_gate",
                "formal_order_override",
                "new_trading_semantics",
            ],
        },
        "inputs": {
            "as_of_date": str(as_of_date),
            "input_root": str(Path(input_root)).replace("\\", "/"),
            "output_root": str(Path(output_root)).replace("\\", "/"),
            "symbols": [str(s) for s in (symbols or []) if str(s).strip()],
        },
        "status": "missing_plan",
        "reason": "trading_plan_current_formal_missing",
        "summary": {},
        "rows": [],
        "artifacts": {},
    }

    if not isinstance(payload, dict):
        if write:
            out_path = Path(output_root) / "review" / "buy_path_compression_trace_last.json"
            result["artifacts"]["last_path"] = str(out_path).replace("\\", "/")
            _safe_write_json(out_path, result)
        return result

    signal_rows = _signal_rows_by_symbol(payload)
    rebalance_rows = _rebalance_rows_by_symbol(payload)
    order_rows = _orders_by_symbol(payload)
    wanted_symbols = [str(s).strip() for s in (symbols or []) if str(s).strip()]
    trace_symbols = wanted_symbols or sorted(signal_rows.keys())

    rows: list[dict[str, Any]] = []
    for symbol in trace_symbols:
        signal_row = signal_rows.get(symbol)
        if not isinstance(signal_row, dict):
            continue
        rows.append(
            _build_symbol_trace(
                symbol=symbol,
                signal_row=signal_row,
                rebalance_row=rebalance_rows.get(symbol),
                order_rows=order_rows.get(symbol),
            )
        )

    dominant_layer_counts: dict[str, int] = {}
    for row in rows:
        layer = str(((row.get("compression_judgement") or {}).get("dominant_layer")) or "unknown")
        dominant_layer_counts[layer] = int(dominant_layer_counts.get(layer) or 0) + 1

    result["status"] = "ok"
    result["reason"] = "trace_ready"
    result["summary"] = {
        "symbol_count": int(len(rows)),
        "dominant_layer_counts": dominant_layer_counts,
        "headline": (
            f"已生成 {len(rows)} 条 buy path compression 只读追踪。"
            if rows
            else "计划存在，但未找到可追踪 symbol。"
        ),
    }
    result["rows"] = rows

    if write:
        out_path = Path(output_root) / "review" / "buy_path_compression_trace_last.json"
        result["artifacts"]["last_path"] = str(out_path).replace("\\", "/")
        _safe_write_json(out_path, result)
    return result


__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "generate_buy_path_compression_trace"]
