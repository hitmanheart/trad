"""
文件路径：zservices/preflight/held_action_score_report_service.py
文件名：held_action_score_report_service.py
文件职责：
- 只读复用正式交易计划里的 held_reasoning_snapshot 与 seat_state_action_summary；
- 生成 held_action_score 影子读板报告，帮助人和 AI 看懂已持仓动作原因；
- 默认只写 runtime_data/tmp/held_action_score_report_last.json，不改变正式持仓裁决、订单、RL 标签或 Team Gate 权重。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "held_action_score_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_HISTORY_KEEP = 10
DEFAULT_PRODUCER_TASK_TYPE = "held_action_score_report_refresh"
_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_ACTION_HINT_BY_REASON = {
    "held_keep_minimal": "keep",
    "held_reduce_minimal": "reduce",
    "held_exit_minimal": "exit",
    "held_add_minimal": "add_candidate",
}
_SCORE_BY_ACTION_HINT = {
    "keep": 0.55,
    "reduce": 0.7,
    "exit": 0.85,
    "add_candidate": 0.65,
    "unknown": 0.5,
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _clamp01(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(max(0.0, min(1.0, float(value))))
    except Exception:
        return None


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(float(sum(values) / float(len(values))), 6)


def _display_report_path(path: Path, *, reports_root: Path) -> str:
    try:
        relative = path.relative_to(reports_root)
        return (Path("reports") / "trader_plans" / relative).as_posix()
    except Exception:
        return path.as_posix()


def _resolve_plan_date_dir(reports_root: Path, as_of_date: str | None) -> Path | None:
    if as_of_date:
        candidate = reports_root / str(as_of_date)
        if candidate.exists():
            return candidate
    dirs = [path for path in reports_root.glob("*") if path.is_dir()]
    if not dirs:
        return None
    dirs.sort(key=lambda item: item.name, reverse=True)
    return dirs[0]


def _resolve_reasoning_key(*, signal: dict[str, Any], snapshot: dict[str, Any]) -> str:
    key = str(snapshot.get("reasoning_key") or "").strip()
    if key:
        return key
    reasoning = str(signal.get("reasoning") or "")
    for candidate in _ACTION_HINT_BY_REASON:
        if candidate in reasoning:
            return candidate
    return ""


def _action_hint_for(*, reason_key: str, seat_action_mode: str) -> str:
    if reason_key in _ACTION_HINT_BY_REASON:
        return _ACTION_HINT_BY_REASON[reason_key]
    if seat_action_mode == "held_exit":
        return "exit"
    if seat_action_mode == "held_reduce":
        return "reduce"
    if seat_action_mode == "held_keep":
        return "keep"
    if reason_key == "held_add_minimal" or seat_action_mode == "held_add":
        return "add_candidate"
    return "unknown"


def _extract_snapshot_metrics(snapshot: dict[str, Any]) -> dict[str, Any]:
    style_metrics = snapshot.get("style_metrics") if isinstance(snapshot.get("style_metrics"), dict) else {}
    out: dict[str, Any] = {}
    for key in (
        "current_position_ratio",
        "avg_cost",
        "sellable_shares",
        "locked_shares_today",
        "approved_buying_power",
        "deployable_cash",
    ):
        value = snapshot.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = float(value)
    compact_style_metrics: dict[str, float] = {}
    for key, value in style_metrics.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            compact_style_metrics[str(key)] = float(value)
    if compact_style_metrics:
        out["style_metrics"] = compact_style_metrics
    return out


def _build_action_row(
    *,
    signal: dict[str, Any],
    plan_display_path: str,
    trader_type: str,
    row_index: int,
) -> dict[str, Any] | None:
    snapshot = signal.get("held_reasoning_snapshot") if isinstance(signal.get("held_reasoning_snapshot"), dict) else {}
    seat_action_mode = str(signal.get("seat_action_mode") or "").strip()
    reasoning_key = _resolve_reasoning_key(signal=signal, snapshot=snapshot)
    if not snapshot and not seat_action_mode.startswith("held_") and "held_" not in str(signal.get("reasoning") or ""):
        return None
    action_hint = _action_hint_for(reason_key=reasoning_key, seat_action_mode=seat_action_mode)
    confidence = _clamp01(signal.get("confidence"))
    urgency = _clamp01(signal.get("urgency"))
    score_base = float(_SCORE_BY_ACTION_HINT.get(action_hint, _SCORE_BY_ACTION_HINT["unknown"]))
    confidence_for_score = confidence if confidence is not None else urgency
    score = round(float(0.7 * score_base + 0.3 * float(confidence_for_score if confidence_for_score is not None else score_base)), 6)
    reason_codes = [
        "held_reasoning_snapshot_present" if snapshot else "held_reasoning_snapshot_missing",
        f"action_hint_{action_hint}",
    ]
    if reasoning_key:
        reason_codes.append(f"reasoning_key_{reasoning_key}")
    if seat_action_mode:
        reason_codes.append(f"seat_action_mode_{seat_action_mode}")
    return {
        "symbol": str(signal.get("symbol") or ""),
        "trader_type": str(trader_type),
        "held_reasoning_snapshot_ref": f"{plan_display_path}::signals[{row_index}].held_reasoning_snapshot",
        "score_0_1": float(score),
        "action_hint": action_hint,
        "confidence_0_1": confidence,
        "urgency_0_1": urgency,
        "reasoning_key": reasoning_key,
        "reason_codes": reason_codes,
        "source_refs": {
            "trading_plan": plan_display_path,
            "signal_ref": f"{plan_display_path}::signals[{row_index}]",
            "held_reasoning_snapshot_ref": f"{plan_display_path}::signals[{row_index}].held_reasoning_snapshot",
        },
        "snapshot_metrics": _extract_snapshot_metrics(snapshot),
        "rl_visibility": "readonly_candidate",
        "formal_use_allowed": False,
    }


def _extract_summary(plan_payload: dict[str, Any]) -> dict[str, Any]:
    diagnostics = plan_payload.get("diagnostics") if isinstance(plan_payload.get("diagnostics"), dict) else {}
    trader_diag = diagnostics.get("trader") if isinstance(diagnostics.get("trader"), dict) else {}
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    if summary:
        return summary
    trader_evidence = plan_payload.get("trader_evidence") if isinstance(plan_payload.get("trader_evidence"), dict) else {}
    ev_diagnostics = trader_evidence.get("diagnostics") if isinstance(trader_evidence.get("diagnostics"), dict) else {}
    ev_trader = ev_diagnostics.get("trader") if isinstance(ev_diagnostics.get("trader"), dict) else {}
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    return ev_summary if isinstance(ev_summary, dict) else {}


def _build_trader_report(
    *,
    trader_type: str,
    plan_path: Path | None,
    reports_root: Path,
    plan_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    payload = plan_payload if isinstance(plan_payload, dict) else {}
    plan_display_path = _display_report_path(plan_path, reports_root=reports_root) if plan_path is not None else ""
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    action_rows: list[dict[str, Any]] = []
    for row_index, raw_signal in enumerate(signals):
        if not isinstance(raw_signal, dict):
            continue
        owner = str(raw_signal.get("owner_trader") or raw_signal.get("seat_id") or trader_type).strip()
        if owner and owner != trader_type:
            continue
        row = _build_action_row(
            signal=raw_signal,
            plan_display_path=plan_display_path,
            trader_type=trader_type,
            row_index=row_index,
        )
        if isinstance(row, dict):
            action_rows.append(row)

    action_counts = {"keep": 0, "reduce": 0, "exit": 0, "add_candidate": 0, "unknown": 0}
    for row in action_rows:
        hint = str(row.get("action_hint") or "unknown")
        action_counts[hint] = int(action_counts.get(hint) or 0) + 1
    seat_summary = _extract_summary(payload)
    status = "ok" if action_rows or seat_summary else "missing_held_action_inputs"
    scores = [float(row["score_0_1"]) for row in action_rows if isinstance(row.get("score_0_1"), (int, float))]
    return {
        "status": status,
        "trader_type": trader_type,
        "plan_path": plan_display_path,
        "held_action_count": int(len(action_rows)),
        "score_0_1_mean": _mean(scores),
        "action_hint_counts": action_counts,
        "seat_state_action_summary": {
            "seat_action_mode_counts": seat_summary.get("seat_action_mode_counts")
            if isinstance(seat_summary.get("seat_action_mode_counts"), dict)
            else {},
            "held_reasoning_snapshot_reason_counts": seat_summary.get("held_reasoning_snapshot_reason_counts")
            if isinstance(seat_summary.get("held_reasoning_snapshot_reason_counts"), dict)
            else {},
            "held_add_count": int(seat_summary.get("held_add_count") or 0) if seat_summary else 0,
        },
        "actions": action_rows[:20],
        "formal_use_allowed": False,
    }


def build_held_action_score_refresh_summary(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {
            "status": "missing_held_action_score_report",
            "formal_use_allowed": False,
        }
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    return {
        "status": str(raw.get("status") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "rl_visibility": str(raw.get("rl_visibility") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "held_action_count": int(summary.get("held_action_count") or 0),
        "latest_plan_dir": str(summary.get("latest_plan_dir") or ""),
    }


def generate_held_action_score_report(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_root: Path = DEFAULT_REPORTS_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    producer_task_type: str | None = None,
    producer_trace_id: str | None = None,
) -> dict[str, Any]:
    date_dir = _resolve_plan_date_dir(reports_root, as_of_date)
    resolved_as_of_date = str(as_of_date or (date_dir.name if date_dir is not None else ""))
    per_trader: dict[str, Any] = {}
    for trader_type in _TRADERS:
        plan_path = date_dir / f"trading_plan_{trader_type}.json" if date_dir is not None else None
        plan_payload = _try_read_json(plan_path) if plan_path is not None else None
        per_trader[trader_type] = _build_trader_report(
            trader_type=trader_type,
            plan_path=plan_path,
            reports_root=reports_root,
            plan_payload=plan_payload,
        )

    available_trader_count = sum(1 for row in per_trader.values() if str(row.get("status") or "") == "ok")
    held_action_count = sum(int(row.get("held_action_count") or 0) for row in per_trader.values())
    status = "ok" if available_trader_count > 0 else "missing_held_action_score_inputs"
    resolved_producer_task_type = str(producer_task_type or DEFAULT_PRODUCER_TASK_TYPE).strip() or DEFAULT_PRODUCER_TASK_TYPE
    resolved_producer_trace_id = str(producer_trace_id or "").strip() or (
        f"{resolved_producer_task_type}::{resolved_as_of_date or 'unknown'}"
    )
    latest_plan_dir = (
        _display_report_path(date_dir, reports_root=reports_root)
        if date_dir is not None
        else ""
    )
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "generated_at": _utc_now_iso(),
        "as_of_date": resolved_as_of_date,
        "evidence_mode": "shadow",
        "formal_use_allowed": False,
        "rl_visibility": "readonly_candidate",
        "producer_task_type": resolved_producer_task_type,
        "producer_trace_id": resolved_producer_trace_id,
        "summary": {
            "headline": (
                f"latest {available_trader_count}/4 个 trader 已有 held_action_score 影子读板；held_action_count={held_action_count}"
                if status == "ok"
                else "缺少正式交易计划或 held 结构化证据，暂时无法生成已持仓动作影子读板"
            ),
            "available_trader_count": int(available_trader_count),
            "held_action_count": int(held_action_count),
            "latest_plan_dir": latest_plan_dir,
        },
        "per_trader": per_trader,
        "source_refs": {
            "reports_root": reports_root.as_posix(),
            "latest_plan_dir": latest_plan_dir,
            "held_contract": "docs/architecture/PROJECT_CONTRACTS.md::held_action_score shadow",
        },
        "artifacts": {},
    }
    if write:
        out_last = output_root / "tmp" / "held_action_score_report_last.json"
        out_history = output_root / "tmp" / "held_action_score_report_history"
        history_name = f"{resolved_as_of_date or 'unknown'}_held_action_score_report.json"
        report["artifacts"] = {
            "last_path": (Path("runtime_data") / "tmp" / "held_action_score_report_last.json").as_posix(),
            "history_dir": (Path("runtime_data") / "tmp" / "held_action_score_report_history").as_posix(),
        }
        _safe_write_json(out_last, report)
        _safe_write_json(out_history / history_name, report)
        _prune_history(out_history, history_keep)
    return report


__all__ = [
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPORTS_ROOT",
    "build_held_action_score_refresh_summary",
    "generate_held_action_score_report",
]
