"""
文件路径：zservices/preflight/held_action_formal_candidate_evidence_service.py
文件名：held_action_formal_candidate_evidence_service.py
文件职责：
- 扫描 official/reset archive/replay 计划目录中的 held_action_score formal_candidate 读板；
- 只汇总 `same_direction_with_formal_plan` 与 `formal_candidate_allowed` 证据；
- 不改变正式持仓裁决、订单、Team Gate 权重或 RL 标签。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.preflight.held_action_score_report_service import generate_held_action_score_report


SCHEMA_VERSION = "held_action_formal_candidate_evidence_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_HISTORY_KEEP = 10
DEFAULT_MAX_DATES_PER_ROOT = 60
_TRADERS = ("stable", "trend", "opportunistic", "explorer")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _root_kind(root: Path) -> str:
    text = root.as_posix()
    if "reset_archives/" in text:
        return "reset_archive"
    if "production_aligned_replay" in text:
        return "production_aligned_replay"
    if text.rstrip("/").endswith("reports/trader_plans"):
        return "official"
    return "unknown"


def _date_dirs(root: Path, max_dates: int) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    rows: list[Path] = []
    for item in root.iterdir():
        if not item.is_dir():
            continue
        try:
            datetime.fromisoformat(item.name)
        except Exception:
            continue
        rows.append(item)
    return sorted(rows, key=lambda item: item.name, reverse=True)[: int(max(1, max_dates))]


def _empty_trader_row() -> dict[str, Any]:
    return {
        "held_action_count": 0,
        "supervised_action_count": 0,
        "same_direction_count": 0,
        "formal_candidate_allowed_count": 0,
        "rule_fallback_count": 0,
    }


def _inc(row: dict[str, Any], key: str, amount: int = 1) -> None:
    row[key] = int(row.get(key) or 0) + int(amount)


def generate_held_action_formal_candidate_evidence(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_roots: list[Path] | None = None,
    reports_root_contexts: dict[str, dict[str, Any]] | None = None,
    max_dates_per_root: int = DEFAULT_MAX_DATES_PER_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    example_limit: int = 20,
) -> dict[str, Any]:
    generated_at = _utc_now_iso()
    resolved_roots = list(reports_roots or [DEFAULT_REPORTS_ROOT])
    by_trader = {trader: _empty_trader_row() for trader in _TRADERS}
    by_root: list[dict[str, Any]] = []
    examples: list[dict[str, Any]] = []
    totals = {
        "dates_scanned": 0,
        "dates_with_held_actions": 0,
        "held_action_count": 0,
        "supervised_action_count": 0,
        "same_direction_count": 0,
        "formal_candidate_allowed_count": 0,
        "rule_fallback_count": 0,
    }

    for root in resolved_roots:
        root_context = (
            reports_root_contexts.get(root.as_posix(), {})
            if isinstance(reports_root_contexts, dict)
            else {}
        )
        root_dates = _date_dirs(root, int(max_dates_per_root))
        root_row = {
            "reports_root": root.as_posix(),
            "source_kind": _root_kind(root),
            "source_lane": str(root_context.get("source_lane") or _root_kind(root)),
            "trace_id": str(root_context.get("trace_id") or ""),
            "effective_plan_root": str(root_context.get("effective_plan_root") or root.as_posix()),
            "dates_scanned": 0,
            "dates_with_held_actions": 0,
            "held_action_count": 0,
            "formal_candidate_allowed_count": 0,
            "status": "ok" if root.exists() else "missing_reports_root",
        }
        for date_dir in root_dates:
            totals["dates_scanned"] += 1
            root_row["dates_scanned"] = int(root_row.get("dates_scanned") or 0) + 1
            report = generate_held_action_score_report(
                input_root=input_root,
                output_root=output_root,
                reports_root=root,
                as_of_date=date_dir.name,
                write=False,
                action_preview_limit=None,
                evidence_mode="formal_candidate",
            )
            per_trader = report.get("per_trader") if isinstance(report.get("per_trader"), dict) else {}
            date_held_count = 0
            for trader, trader_payload in per_trader.items():
                if not isinstance(trader_payload, dict):
                    continue
                trader_key = str(trader).strip().lower()
                if trader_key not in by_trader:
                    by_trader[trader_key] = _empty_trader_row()
                actions = trader_payload.get("actions") if isinstance(trader_payload.get("actions"), list) else []
                for action in actions:
                    if not isinstance(action, dict):
                        continue
                    date_held_count += 1
                    _inc(totals, "held_action_count")
                    _inc(root_row, "held_action_count")
                    _inc(by_trader[trader_key], "held_action_count")
                    score_source = str(action.get("score_source") or "")
                    if score_source == "supervised_shadow_model":
                        _inc(totals, "supervised_action_count")
                        _inc(by_trader[trader_key], "supervised_action_count")
                    else:
                        _inc(totals, "rule_fallback_count")
                        _inc(by_trader[trader_key], "rule_fallback_count")
                    if action.get("same_direction_with_formal_plan") is True:
                        _inc(totals, "same_direction_count")
                        _inc(by_trader[trader_key], "same_direction_count")
                    if bool(action.get("formal_candidate_allowed")):
                        _inc(totals, "formal_candidate_allowed_count")
                        _inc(root_row, "formal_candidate_allowed_count")
                        _inc(by_trader[trader_key], "formal_candidate_allowed_count")
                    if len(examples) < int(max(0, example_limit)):
                        examples.append(
                            {
                                "source_kind": root_row["source_kind"],
                                "reports_root": root.as_posix(),
                                "as_of_date": date_dir.name,
                                "trader_type": trader_key,
                                "symbol": str(action.get("symbol") or ""),
                                "formal_plan_action_hint": str(action.get("formal_plan_action_hint") or ""),
                                "model_action_hint": str(action.get("action_hint") or ""),
                                "same_direction_with_formal_plan": action.get("same_direction_with_formal_plan"),
                                "formal_candidate_allowed": bool(action.get("formal_candidate_allowed")),
                                "score_source": score_source,
                                "model_readiness": str(action.get("model_readiness") or ""),
                                "fallback_reason": str(action.get("fallback_reason") or ""),
                                "source_lane": str(root_row.get("source_lane") or ""),
                                "trace_id": str(root_row.get("trace_id") or ""),
                                "effective_plan_root": str(root_row.get("effective_plan_root") or ""),
                            }
                        )
            if date_held_count > 0:
                totals["dates_with_held_actions"] += 1
                root_row["dates_with_held_actions"] = int(root_row.get("dates_with_held_actions") or 0) + 1
        by_root.append(root_row)

    held_total = int(totals.get("held_action_count") or 0)
    summary = {
        "headline": (
            f"扫描 {int(totals['dates_scanned'])} 个交易日，held 动作 {held_total} 条，"
            f"同向候选 {int(totals['formal_candidate_allowed_count'])} 条"
            if held_total
            else f"扫描 {int(totals['dates_scanned'])} 个交易日，暂未发现可汇总 held 动作"
        ),
        "formal_candidate_allowed_rate": (
            round(float(totals["formal_candidate_allowed_count"]) / float(held_total), 6) if held_total else None
        ),
        "same_direction_rate": (
            round(float(totals["same_direction_count"]) / float(held_total), 6) if held_total else None
        ),
        "supervised_action_rate": (
            round(float(totals["supervised_action_count"]) / float(held_total), 6) if held_total else None
        ),
    }
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "status": "ok" if held_total else "no_held_actions_found",
        "evidence_mode": "formal_candidate",
        "formal_use_allowed": False,
        "producer_task_type": "held_action_formal_candidate_evidence_refresh",
        "inputs": {
            "reports_roots": [root.as_posix() for root in resolved_roots],
            "max_dates_per_root": int(max_dates_per_root),
        },
        "summary": summary,
        "totals": totals,
        "by_trader": by_trader,
        "by_root": by_root,
        "examples": examples,
        "consumer_boundaries": {
            "allowed": ["AI review", "review_case_pack", "context_hub", "manual diagnosis"],
            "forbidden": ["formal holding decision", "order generation", "Team Gate formal weight", "RL training label"],
        },
    }
    if write:
        last_path = output_root / "tmp" / "held_action_formal_candidate_evidence_last.json"
        history_dir = output_root / "tmp" / "held_action_formal_candidate_evidence_history"
        history_name = f"{generated_at.replace(':', '').replace('+', '_')}_held_action_formal_candidate_evidence.json"
        _safe_write_json(last_path, payload)
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, int(history_keep))
        payload["artifacts"] = {
            "last_path": (output_root / "tmp" / "held_action_formal_candidate_evidence_last.json").as_posix(),
            "history_dir": (output_root / "tmp" / "held_action_formal_candidate_evidence_history").as_posix(),
        }
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_MAX_DATES_PER_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPORTS_ROOT",
    "generate_held_action_formal_candidate_evidence",
]
