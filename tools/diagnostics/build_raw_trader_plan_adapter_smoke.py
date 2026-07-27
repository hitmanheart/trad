"""
文件路径：tools/diagnostics/build_raw_trader_plan_adapter_smoke.py
文件名：build_raw_trader_plan_adapter_smoke.py
文件职责：
- 将正式历史团队计划样本中的本地学习意图影子导出为 sandbox 下可回放计划；
- 仅用于短窗 smoke / 隔离研究，不接正式主链、不覆盖正式产物；
- 不代表当前 RL 冠军进入下游前的同一动作，不能归因为下游损耗。
"""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_generation_shared import (
    describe_workflow_plan_file,
    formal_team_plan_file_candidates,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    _list_plan_days,
    _plan_path_for,
    _try_read_json_dict,
    generate_paper_trading_last_report,
)


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_readonly_formal_plan_path(
    plan_dir: Path,
    *,
    include_baseline: bool = False,
    source_trader_type: str = "default",
) -> Path | None:
    trader_type = str(source_trader_type or "default").strip()
    if trader_type and trader_type != "default":
        candidate = plan_dir / f"trading_plan_{trader_type}.json"
        return candidate if candidate.exists() else None
    for name in formal_team_plan_file_candidates(include_baseline=include_baseline):
        candidate = plan_dir / name
        if candidate.exists():
            return candidate
    return None


def _to_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_or_empty(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


_RAW_CAPITAL_SCOPES = frozenset({"shared", "seat_cap"})


def _raw_capital_scope_label(capital_scope: str) -> str:
    if capital_scope == "shared":
        return "local_learning_intent_shadow_shared_capital"
    return "local_learning_intent_shadow_frozen_seat_cap"


def _build_raw_signal_row(
    row: dict[str, Any],
    *,
    capital_scope: str = "shared",
) -> dict[str, Any] | None:
    symbol = str(row.get("symbol") or "").strip()
    if not symbol:
        return None

    raw_target = _to_float(row.get("local_intended_target_position_before_position_sizing"))
    if raw_target is None:
        raw_target = _to_float(row.get("policy_original_target_position"))
    if raw_target is None:
        raw_target = _to_float(row.get("target_position"))
    if raw_target is None:
        return None

    scope = str(capital_scope or "shared").strip().lower()
    if scope not in _RAW_CAPITAL_SCOPES:
        raise ValueError(f"raw_capital_scope_invalid:{scope}")

    target_scale = 1.0
    if scope == "seat_cap":
        target_scale = _to_float(row.get("seat_to_account_position_scale")) or 0.0
        if not 0.0 < target_scale <= 1.0:
            raise ValueError(f"raw_seat_cap_scale_invalid:{symbol}")

    scope_label = _raw_capital_scope_label(scope)
    out = deepcopy(row)
    out["target_position"] = float(max(0.0, raw_target * target_scale))
    out["signal_strength"] = float(max(0.0, _to_float(row.get("signal_strength")) or 0.0))
    out["confidence"] = float(max(0.0, min(1.0, _to_float(row.get("confidence")) or 0.0)))
    out["policy_scope"] = scope_label
    out["raw_target_position_before_capital_scope"] = float(max(0.0, raw_target))
    out["raw_capital_scope_scale"] = float(target_scale)
    out["override_reason"] = (
        "local_learning_intent_shadow_no_formal_downstream_constraints"
        if scope == "shared"
        else "local_learning_intent_shadow_frozen_seat_cap_no_formal_downstream_constraints"
    )
    out["raw_trader_adapter_applied"] = True
    return out


def _build_raw_order_previews(
    signals: list[dict[str, Any]],
    *,
    capital_scope: str,
) -> tuple[list[dict[str, Any]], int]:
    orders: list[dict[str, Any]] = []
    unresolved_action_count = 0
    for row in signals:
        intent = str(row.get("local_action_intent_before_h3_team_gate_orders") or "").strip().lower()
        if intent in {"increase", "buy"}:
            action = "buy"
        elif intent in {"reduce", "sell"}:
            action = "sell"
        else:
            unresolved_action_count += 1
            continue
        orders.append(
            {
                "symbol": str(row.get("symbol") or ""),
                "action": action,
                "action_type": action,
                "quantity": 0,
                "price": 0.0,
                "value": 0.0,
                "lot_size": 100,
                "transaction_cost_estimate": 0.0,
                "source": "local_learning_intent_shadow_adapter_direction_preview",
                "owner_trader": str(row.get("owner_trader") or ""),
                "seat_id": str(row.get("seat_id") or row.get("owner_trader") or ""),
                "policy_scope": _raw_capital_scope_label(capital_scope),
            }
        )
    return orders, unresolved_action_count


def _convert_one_plan(
    payload: dict[str, Any],
    *,
    capital_scope: str = "shared",
) -> dict[str, Any]:
    signals_in = _list_or_empty(payload.get("signals"))
    signals_out = []
    for item in signals_in:
        if not isinstance(item, dict):
            continue
        converted = _build_raw_signal_row(item, capital_scope=capital_scope)
        if isinstance(converted, dict):
            signals_out.append(converted)

    order_previews, unresolved_action_count = _build_raw_order_previews(
        signals_out,
        capital_scope=capital_scope,
    )

    out = deepcopy(payload)
    plan_metadata = _dict_or_empty(out.get("plan_metadata"))
    plan_metadata["plan_type"] = "local_learning_intent_shadow_adapter_default_plan"
    plan_metadata["generator_id"] = "local_learning_intent_shadow_adapter_v3"
    plan_metadata["raw_capital_scope"] = str(capital_scope)
    out["plan_metadata"] = plan_metadata

    out["signals"] = signals_out
    out["trading_plan"] = {
        "orders": order_previews,
        "total_value": 0.0,
        "status": "generated",
        "source": "local_learning_intent_shadow_adapter_direction_preview",
    }
    diagnostics = _dict_or_empty(out.get("diagnostics"))
    diagnostics["raw_trader_adapter"] = {
        "status": "ok",
        "scope": (
            "shared_total_capital_no_formal_team_gate_or_seat_budget"
            if capital_scope == "shared"
            else "frozen_seat_cap_no_formal_team_gate_or_seat_budget"
        ),
        "raw_capital_scope": str(capital_scope),
        "intent_producer": "learning_intent_independent_producer_shadow_v1",
        "is_rl_pre_downstream_action": False,
        "forbidden_interpretations": [
            "rl_raw_action",
            "formal_downstream_loss",
            "promotion_or_capital_decision",
        ],
        "raw_signal_count": int(len(signals_out)),
        "order_preview_count": int(len(order_previews)),
        "order_preview_unresolved_action_count": int(unresolved_action_count),
        "order_preview_execution_semantic": "non_executable_direction_preview_only",
        "facts_only": True,
    }
    out["diagnostics"] = diagnostics
    return out


def _copy_formal_plan_row(
    *,
    payload: dict[str, Any],
    src_path: Path,
    source_role: str,
) -> dict[str, Any]:
    formal_payload = deepcopy(payload)
    formal_metadata = _dict_or_empty(formal_payload.get("plan_metadata"))
    formal_metadata["normalized_formal_entry_source_file"] = str(src_path.name)
    formal_metadata["normalized_formal_entry_source_role"] = source_role
    formal_payload["plan_metadata"] = formal_metadata
    formal_diag = _dict_or_empty(formal_payload.get("diagnostics"))
    formal_diag["normalized_formal_entry_source"] = {
        "status": "ok",
        "source_plan_path": str(src_path).replace("\\", "/"),
        "source_plan_file": str(src_path.name),
        "source_plan_role": source_role,
        "facts_only": True,
    }
    formal_payload["diagnostics"] = formal_diag
    return formal_payload


def _iter_source_plan_payloads(
    *,
    source_plan_root: str,
    start_date: str,
    end_date: str,
) -> tuple[Path, list[date]]:
    src_root = Path(source_plan_root)
    d0 = date.fromisoformat(start_date)
    d1 = date.fromisoformat(end_date)
    source_days = [day for day in _list_plan_days(src_root) if d0 <= day <= d1]
    return src_root, source_days


def build_formal_resolved_plan_sandbox(
    *,
    source_plan_root: str,
    formal_resolved_plan_root: str,
    start_date: str,
    end_date: str,
    source_trader_type: str = "default",
) -> dict[str, Any]:
    src_root, source_days = _iter_source_plan_payloads(
        source_plan_root=source_plan_root,
        start_date=start_date,
        end_date=end_date,
    )
    dst_root = Path(formal_resolved_plan_root)
    d0 = date.fromisoformat(start_date)
    d1 = date.fromisoformat(end_date)
    requested_calendar_days = max(0, (d1.toordinal() - d0.toordinal()) + 1)
    counts = {
        "requested_calendar_days": int(requested_calendar_days),
        "available_formal_plan_days": int(len(source_days)),
        "formal_resolved_written": 0,
        "missing_source": 0,
    }
    source_role_counts: dict[str, int] = {}

    for cur in source_days:
        src_dir = src_root / cur.isoformat()
        src_path = _resolve_readonly_formal_plan_path(
            src_dir,
            include_baseline=True,
            source_trader_type=source_trader_type,
        )
        if src_path is None:
            counts["missing_source"] += 1
            continue
        payload = _try_read_json_dict(src_path)
        if not isinstance(payload, dict):
            counts["missing_source"] += 1
            continue
        source_role = (
            "per_trader_formal"
            if str(source_trader_type or "default") != "default"
            else str(describe_workflow_plan_file(src_path.name).get("role") or "unknown")
        )
        source_role_counts[source_role] = int(source_role_counts.get(source_role, 0)) + 1
        formal_payload = _copy_formal_plan_row(
            payload=payload,
            src_path=src_path,
            source_role=source_role,
        )
        formal_dst_path = _plan_path_for(plan_root=dst_root, as_of=cur, trader_type="default")
        _safe_write_json(formal_dst_path, formal_payload)
        counts["formal_resolved_written"] += 1

    return {
        "status": "ok",
        "source_plan_root": str(src_root).replace("\\", "/"),
        "formal_resolved_plan_root": str(dst_root).replace("\\", "/"),
        "start_date": start_date,
        "end_date": end_date,
        "source_trader_type": str(source_trader_type or "default"),
        "counts": counts,
        "source_role_counts": source_role_counts,
        "facts_only": True,
    }


def build_raw_trader_plan_sandbox(
    *,
    source_plan_root: str,
    sandbox_plan_root: str,
    start_date: str,
    end_date: str,
    formal_resolved_plan_root: str | None = None,
    source_trader_type: str = "default",
    capital_scope: str = "shared",
) -> dict[str, Any]:
    scope = str(capital_scope or "shared").strip().lower()
    if scope not in _RAW_CAPITAL_SCOPES:
        raise ValueError(f"raw_capital_scope_invalid:{scope}")
    src_root, source_days = _iter_source_plan_payloads(
        source_plan_root=source_plan_root,
        start_date=start_date,
        end_date=end_date,
    )
    dst_root = Path(sandbox_plan_root)
    formal_resolved_root_text = str(formal_resolved_plan_root or "").strip()
    formal_dst_root = Path(formal_resolved_root_text) if formal_resolved_root_text else None
    d0 = date.fromisoformat(start_date)
    d1 = date.fromisoformat(end_date)
    requested_calendar_days = max(0, (d1.toordinal() - d0.toordinal()) + 1)
    counts = {
        "requested_calendar_days": int(requested_calendar_days),
        "available_formal_plan_days": int(len(source_days)),
        "written": 0,
        "formal_resolved_written": 0,
        "missing_source": 0,
        "empty_signals": 0,
    }
    source_role_counts: dict[str, int] = {}

    for cur in source_days:
        src_dir = src_root / cur.isoformat()
        src_path = _resolve_readonly_formal_plan_path(
            src_dir,
            include_baseline=True,
            source_trader_type=source_trader_type,
        )
        if src_path is None:
            counts["missing_source"] += 1
            continue
        payload = _try_read_json_dict(src_path)
        if not isinstance(payload, dict):
            counts["missing_source"] += 1
            continue
        source_role = (
            "per_trader_formal"
            if str(source_trader_type or "default") != "default"
            else str(describe_workflow_plan_file(src_path.name).get("role") or "unknown")
        )
        source_role_counts[source_role] = int(source_role_counts.get(source_role, 0)) + 1
        converted = _convert_one_plan(payload, capital_scope=scope)
        converted_metadata = _dict_or_empty(converted.get("plan_metadata"))
        converted_metadata["source_formal_plan_file"] = str(src_path.name)
        converted_metadata["source_formal_plan_role"] = source_role
        converted["plan_metadata"] = converted_metadata
        converted_diag = _dict_or_empty(converted.get("diagnostics"))
        converted_diag["raw_trader_adapter_source"] = {
            "status": "ok",
            "source_plan_path": str(src_path).replace("\\", "/"),
            "source_plan_file": str(src_path.name),
            "source_plan_role": source_role,
            "facts_only": True,
        }
        converted["diagnostics"] = converted_diag
        if not (converted.get("signals") if isinstance(converted.get("signals"), list) else []):
            counts["empty_signals"] += 1
        dst_path = _plan_path_for(plan_root=dst_root, as_of=cur, trader_type="default")
        _safe_write_json(dst_path, converted)
        counts["written"] += 1
        if formal_dst_root is not None:
            formal_payload = _copy_formal_plan_row(
                payload=payload,
                src_path=src_path,
                source_role=source_role,
            )
            formal_dst_path = _plan_path_for(plan_root=formal_dst_root, as_of=cur, trader_type="default")
            _safe_write_json(formal_dst_path, formal_payload)
            counts["formal_resolved_written"] += 1

    return {
        "status": "ok",
        "source_plan_root": str(src_root).replace("\\", "/"),
        "sandbox_plan_root": str(dst_root).replace("\\", "/"),
        "formal_resolved_plan_root": str(formal_dst_root).replace("\\", "/") if formal_dst_root is not None else "",
        "start_date": start_date,
        "end_date": end_date,
        "source_trader_type": str(source_trader_type or "default"),
        "raw_capital_scope": scope,
        "counts": counts,
        "source_role_counts": source_role_counts,
        "facts_only": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-plan-root", default="reports/trader_plans")
    parser.add_argument("--sandbox-root", default="temp/raw_trader_plan_adapter_smoke")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--window-end", required=True)
    parser.add_argument("--horizon", type=int, default=5)
    args = parser.parse_args()

    sandbox_root = Path(str(args.sandbox_root))
    sandbox_plan_root = sandbox_root / "reports" / "trader_plans_raw"
    adapter_summary = build_raw_trader_plan_sandbox(
        source_plan_root=str(args.source_plan_root),
        sandbox_plan_root=str(sandbox_plan_root),
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )
    replay_report = generate_paper_trading_last_report(
        plan_root=str(sandbox_plan_root).replace("\\", "/"),
        trader_type="default",
        window_end=str(args.window_end),
        horizon=int(args.horizon),
        retention_days=9999,
        write=False,
        apply_epoch_reset=False,
    )
    out = {
        "status": "ok",
        "adapter_summary": adapter_summary,
        "replay_report": replay_report if isinstance(replay_report, dict) else {"status": "error", "reason": "invalid_replay_report"},
    }
    _safe_write_json(sandbox_root / "raw_trader_plan_adapter_smoke_last.json", out)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
