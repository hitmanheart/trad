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
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import SupportsInt

from zservices.preflight.held_action_score_report_service import generate_held_action_score_report
from zservices.training.held_action_shadow_shared import (
    HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
    HELD_ACTION_MODEL_READINESS_PENDING,
    HELD_ACTION_MODEL_READINESS_STALE,
    HELD_ACTION_MODEL_READINESS_TRAINED,
)

SCHEMA_VERSION = "held_action_formal_candidate_evidence_v0"
JsonDict = dict[str, object]
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_HISTORY_KEEP = 10
DEFAULT_MAX_DATES_PER_ROOT = 60
DEFAULT_INCLUDE_REPLAY_ROOTS = False
_RUNTIME_TMP_DIR = "tmp"
_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_READINESS_PRIORITY = (
    HELD_ACTION_MODEL_READINESS_TRAINED,
    HELD_ACTION_MODEL_READINESS_STALE,
    HELD_ACTION_MODEL_READINESS_PENDING,
    HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _safe_int(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float, SupportsInt, bool)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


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
    if "held_action_replay_sandboxes/" in text:
        return "held_action_replay_sandbox"
    if "production_aligned_replay" in text:
        return "production_aligned_replay"
    if text.rstrip("/").endswith("reports/trader_plans"):
        return "official"
    return "unknown"


def _normalize_plan_root(*, repo_root: Path, candidate: str) -> Path | None:
    normalized = str(candidate or "").strip()
    if not normalized:
        return None
    if normalized == "/app":
        root = repo_root
    elif normalized.startswith("/app/"):
        root = repo_root / normalized.removeprefix("/app/")
    else:
        root = Path(normalized)
        if not root.is_absolute():
            root = repo_root / root
    return root if root.exists() and root.is_dir() else None


def _candidate_effective_plan_roots(payload: Mapping[str, object]) -> list[str]:
    candidates: list[str] = []
    artifacts = _safe_dict(payload.get("artifacts"))
    results = _safe_dict(payload.get("results"))
    round1 = _safe_dict(payload.get("round1"))
    round2 = _safe_dict(payload.get("round2"))
    round1_artifacts = _safe_dict(round1.get("artifacts"))
    round1_results = _safe_dict(round1.get("results"))
    round2_artifacts = _safe_dict(round2.get("artifacts"))
    round2_results = _safe_dict(round2.get("results"))

    for value in (
        artifacts.get("round2_plan_root"),
        round2_results.get("effective_plan_root"),
        round2_artifacts.get("round2_plan_root"),
        results.get("effective_plan_root"),
        artifacts.get("round1_plan_root"),
        round1_results.get("effective_plan_root"),
        round1_artifacts.get("round1_plan_root"),
    ):
        text = str(value or "").strip()
        if text:
            candidates.append(text)
    return candidates


def _resolve_effective_plan_root(*, repo_root: Path, payload: Mapping[str, object]) -> Path | None:
    for candidate in _candidate_effective_plan_roots(payload):
        root = _normalize_plan_root(repo_root=repo_root, candidate=candidate)
        if root is not None:
            return root
    return None


def _payload_has_replay_account_context(payload: Mapping[str, object]) -> bool:
    request = _safe_dict(payload.get("request"))
    account_snapshot_root = str(request.get("account_snapshot_root") or "").strip()
    if account_snapshot_root:
        return True
    artifacts = _safe_dict(payload.get("artifacts"))
    if str(artifacts.get("account_snapshot_root") or "").strip():
        return True
    round2 = _safe_dict(payload.get("round2"))
    round2_request = _safe_dict(round2.get("request"))
    if str(round2_request.get("account_snapshot_root") or "").strip():
        return True
    round2_artifacts = _safe_dict(round2.get("artifacts"))
    if str(round2_artifacts.get("account_snapshot_root") or "").strip():
        return True
    results = _safe_dict(payload.get("results"))
    backfill = _safe_dict(results.get("backfill"))
    if str(backfill.get("status") or "") != "ok":
        return False
    considered_days = _safe_int(backfill.get("considered_days"))
    missing_snapshot_days = _safe_int(backfill.get("days_with_missing_account_snapshot"))
    return considered_days > 0 and missing_snapshot_days < considered_days


def _production_replay_has_v2_execution_alignment(
    *, candidate_path: Path, payload: Mapping[str, object]
) -> bool:
    """Keep legacy production replay out of held-action research inputs.

    Sandboxed held-action replays have their own isolated contract and are
    intentionally handled separately.  Production-aligned replay roots may be
    used as training/diagnostic samples only when their persisted report proves
    the order-scoped V2 execution identity.
    """
    candidate_text = candidate_path.as_posix()
    if "held_action_replay_sandboxes/" in candidate_text:
        return True
    if "production_aligned_replay" not in candidate_text:
        return True
    results = _safe_dict(payload.get("results"))
    alignment = _safe_dict(_safe_dict(results.get("lane_comparability_evidence")).get("actual_execution_alignment"))
    return (
        str(alignment.get("status") or "") == "ok"
        and alignment.get("execution_identity_scopes")
        == ["named_seat_execution_input_sha256_v2"]
    )


def _discover_replay_payload_files(runtime_dir: Path) -> list[Path]:
    candidates: list[Path] = []

    for last_path in sorted(runtime_dir.glob("production_aligned_replay_last*.json"), reverse=True):
        if last_path.is_file():
            candidates.append(last_path)

    history_dirs = [
        path
        for path in sorted(runtime_dir.glob("production_aligned_replay_history*"), reverse=True)
        if path.is_dir()
    ]
    for history_dir in history_dirs:
        candidates.extend(
            [
                path
                for path in sorted(history_dir.glob("*.json"), reverse=True)[:20]
                if path.is_file()
            ]
        )

    sandbox_root = runtime_dir / "held_action_replay_sandboxes"
    if sandbox_root.exists():
        candidates.extend(
            [
                path
                for path in sorted(sandbox_root.glob("*/held_action_replay_sandbox_last.json"), reverse=True)
                if path.is_file()
            ]
        )

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = candidate.as_posix()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


def discover_formal_candidate_reports_roots(
    *,
    repo_root: Path,
    runtime_dir: Path,
    include_replay: bool = DEFAULT_INCLUDE_REPLAY_ROOTS,
) -> list[Path]:
    roots: list[Path] = []
    official = repo_root / DEFAULT_REPORTS_ROOT
    if official.exists():
        roots.append(official)

    reset_archives_root = runtime_dir / "reset_archives"
    if reset_archives_root.exists():
        for candidate in sorted(reset_archives_root.glob("trading_reset_*/reports__trader_plans")):
            if candidate.is_dir():
                roots.append(candidate)

    if bool(include_replay):
        replay_candidates = _discover_replay_payload_files(runtime_dir)
        for candidate in replay_candidates:
            try:
                payload = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            if not _payload_has_replay_account_context(payload):
                continue
            if not _production_replay_has_v2_execution_alignment(
                candidate_path=candidate,
                payload=payload,
            ):
                continue
            resolved_root = _resolve_effective_plan_root(repo_root=repo_root, payload=payload)
            if resolved_root is not None:
                roots.append(resolved_root)

    deduped: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = root.as_posix()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(root)
    return deduped


def _date_dirs(root: Path, max_dates: int) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    rows: list[Path] = []
    for item in root.iterdir():
        if not item.is_dir():
            continue
        try:
            datetime.fromisoformat(item.name)
        except ValueError:
            continue
        rows.append(item)
    return sorted(rows, key=lambda item: item.name, reverse=True)[: int(max(1, max_dates))]


def _empty_trader_row() -> JsonDict:
    return {
        "held_action_count": 0,
        "supervised_action_count": 0,
        "same_direction_count": 0,
        "formal_candidate_allowed_count": 0,
        "rule_fallback_count": 0,
        "model_readiness_counts": {},
    }


def _inc(row: JsonDict, key: str, amount: int = 1) -> None:
    row[key] = _safe_int(row.get(key)) + int(amount)


def _inc_nested_count(row: JsonDict, key: str, nested_key: str, amount: int = 1) -> None:
    bucket = row.get(key)
    if not isinstance(bucket, dict):
        bucket = {}
        row[key] = bucket
    normalized_key = str(nested_key or "").strip() or "unknown"
    bucket[normalized_key] = _safe_int(bucket.get(normalized_key)) + int(amount)


def _resolve_model_readiness(model_readiness_counts: Mapping[str, object]) -> str:
    if not isinstance(model_readiness_counts, dict) or not model_readiness_counts:
        return HELD_ACTION_MODEL_READINESS_INSUFFICIENT
    for candidate in _READINESS_PRIORITY:
        if _safe_int(model_readiness_counts.get(candidate)) > 0:
            return candidate
    rows = sorted(
        ((str(key), _safe_int(value)) for key, value in model_readiness_counts.items()),
        key=lambda item: (-item[1], item[0]),
    )
    return rows[0][0] if rows else HELD_ACTION_MODEL_READINESS_INSUFFICIENT


def _build_same_direction_assist_readiness(
    *,
    trader_type: str,
    row: Mapping[str, object],
) -> JsonDict:
    held_action_count = _safe_int(row.get("held_action_count"))
    supervised_action_count = _safe_int(row.get("supervised_action_count"))
    same_direction_count = _safe_int(row.get("same_direction_count"))
    formal_candidate_allowed_count = _safe_int(row.get("formal_candidate_allowed_count"))
    rule_fallback_count = _safe_int(row.get("rule_fallback_count"))
    model_readiness_counts = _safe_dict(row.get("model_readiness_counts"))
    model_readiness = _resolve_model_readiness(model_readiness_counts)
    if held_action_count <= 0:
        reason = "no_held_actions_in_window"
        stage = "h1_formal_candidate"
        eligible = False
    elif model_readiness == HELD_ACTION_MODEL_READINESS_INSUFFICIENT:
        reason = "insufficient_samples"
        stage = "h1_formal_candidate"
        eligible = False
    elif model_readiness == HELD_ACTION_MODEL_READINESS_PENDING:
        reason = "pending_training"
        stage = "h1_formal_candidate"
        eligible = False
    elif model_readiness == HELD_ACTION_MODEL_READINESS_STALE:
        reason = "stale_previous_version_kept"
        stage = "h1_formal_candidate"
        eligible = False
    elif supervised_action_count <= 0:
        reason = "supervised_actions_missing"
        stage = "h1_formal_candidate"
        eligible = False
    elif same_direction_count <= 0:
        reason = "same_direction_evidence_missing"
        stage = "h1_formal_candidate"
        eligible = False
    elif formal_candidate_allowed_count <= 0:
        reason = "formal_candidate_allowed_missing"
        stage = "h1_formal_candidate"
        eligible = False
    else:
        reason = "system_level_apply_not_requested"
        stage = "h2_candidate"
        eligible = True
    return {
        "trader_type": trader_type,
        "same_direction_assist_stage": stage,
        "h2_candidate": bool(eligible),
        "formal_disabled_with_reason": reason,
        "model_readiness": model_readiness,
        "held_action_count": held_action_count,
        "supervised_action_count": supervised_action_count,
        "same_direction_count": same_direction_count,
        "formal_candidate_allowed_count": formal_candidate_allowed_count,
        "rule_fallback_count": rule_fallback_count,
        "same_direction_rate": round(float(same_direction_count) / float(held_action_count), 6) if held_action_count else None,
        "formal_candidate_allowed_rate": (
            round(float(formal_candidate_allowed_count) / float(held_action_count), 6) if held_action_count else None
        ),
        "supervised_action_rate": (
            round(float(supervised_action_count) / float(held_action_count), 6) if held_action_count else None
        ),
        "rule_fallback_rate": round(float(rule_fallback_count) / float(held_action_count), 6) if held_action_count else None,
    }


def build_same_direction_assist_consumer_summary(raw: Mapping[str, object] | None) -> JsonDict:
    payload = raw if isinstance(raw, dict) else {}
    summary = _safe_dict(payload.get("summary"))
    h2_readiness_summary = _safe_dict(payload.get("h2_readiness_summary"))
    readiness_by_trader = _safe_dict(payload.get("same_direction_assist_readiness_by_trader"))
    by_trader: dict[str, JsonDict] = {}
    for trader in _TRADERS:
        item = _safe_dict(readiness_by_trader.get(trader))
        by_trader[str(trader)] = {
            "same_direction_assist_stage": str(item.get("same_direction_assist_stage") or "h1_formal_candidate"),
            "h2_candidate": bool(item.get("h2_candidate")),
            "formal_disabled_with_reason": str(item.get("formal_disabled_with_reason") or ""),
            "model_readiness": str(item.get("model_readiness") or ""),
            "held_action_count": _safe_int(item.get("held_action_count")),
            "same_direction_count": _safe_int(item.get("same_direction_count")),
            "formal_candidate_allowed_count": _safe_int(item.get("formal_candidate_allowed_count")),
            "same_direction_rate": item.get("same_direction_rate"),
            "formal_candidate_allowed_rate": item.get("formal_candidate_allowed_rate"),
        }
    examples: list[JsonDict] = []
    for example_item in _safe_list(payload.get("examples")):
        if not isinstance(example_item, dict):
            continue
        item = example_item
        examples.append(
            {
                "source_kind": str(item.get("source_kind") or ""),
                "as_of_date": str(item.get("as_of_date") or ""),
                "trader_type": str(item.get("trader_type") or ""),
                "symbol": str(item.get("symbol") or ""),
                "formal_plan_action_hint": str(item.get("formal_plan_action_hint") or ""),
                "model_action_hint": str(item.get("model_action_hint") or ""),
                "same_direction_with_formal_plan": bool(item.get("same_direction_with_formal_plan")),
                "formal_candidate_allowed": bool(item.get("formal_candidate_allowed")),
                "score_source": str(item.get("score_source") or ""),
                "score_source_semantics": str(item.get("score_source_semantics") or ""),
                "score_source_human_read": str(item.get("score_source_human_read") or ""),
                "model_readiness": str(item.get("model_readiness") or ""),
            }
        )
        if len(examples) >= 3:
            break
    return {
        "status": str(payload.get("status") or "missing"),
        "evidence_mode": str(payload.get("evidence_mode") or ""),
        "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        "current_stage": str(payload.get("same_direction_assist_stage") or ""),
        "next_stage": str(h2_readiness_summary.get("next_stage") or ""),
        "headline": str(summary.get("headline") or ""),
        "uniform_contract_required": bool(h2_readiness_summary.get("uniform_contract_required")),
        "apply_mode": str(h2_readiness_summary.get("apply_mode") or ""),
        "eligible_trader_count": _safe_int(h2_readiness_summary.get("eligible_trader_count")),
        "eligible_traders": [
            str(item or "") for item in _safe_list(h2_readiness_summary.get("eligible_traders")) if str(item or "")
        ],
        "blocked_traders": [
            str(item or "") for item in _safe_list(h2_readiness_summary.get("blocked_traders")) if str(item or "")
        ],
        "by_trader": by_trader,
        "examples": examples,
    }


def generate_held_action_formal_candidate_evidence(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_roots: list[Path] | None = None,
    reports_root_contexts: Mapping[str, Mapping[str, object]] | None = None,
    max_dates_per_root: int = DEFAULT_MAX_DATES_PER_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    example_limit: int = 20,
) -> JsonDict:
    generated_at = _utc_now_iso()
    resolved_roots = list(reports_roots or [DEFAULT_REPORTS_ROOT])
    by_trader = {trader: _empty_trader_row() for trader in _TRADERS}
    by_root: list[JsonDict] = []
    examples: list[JsonDict] = []
    totals: JsonDict = {
        "dates_scanned": 0,
        "dates_with_held_actions": 0,
        "held_action_count": 0,
        "supervised_action_count": 0,
        "same_direction_count": 0,
        "formal_candidate_allowed_count": 0,
        "rule_fallback_count": 0,
    }

    for root in resolved_roots:
        root_context = _safe_dict(reports_root_contexts.get(root.as_posix()) if isinstance(reports_root_contexts, dict) else {})
        root_dates = _date_dirs(root, int(max_dates_per_root))
        root_row: JsonDict = {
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
            _inc(totals, "dates_scanned")
            root_row["dates_scanned"] = _safe_int(root_row.get("dates_scanned")) + 1
            report = generate_held_action_score_report(
                input_root=input_root,
                output_root=output_root,
                reports_root=root,
                as_of_date=date_dir.name,
                write=False,
                action_preview_limit=None,
                evidence_mode="formal_candidate",
            )
            per_trader = _safe_dict(report.get("per_trader"))
            date_held_count = 0
            for trader, trader_payload in per_trader.items():
                if not isinstance(trader_payload, dict):
                    continue
                trader_key = str(trader).strip().lower()
                if trader_key not in by_trader:
                    by_trader[trader_key] = _empty_trader_row()
                actions = _safe_list(trader_payload.get("actions"))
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
                    _inc_nested_count(
                        by_trader[trader_key],
                        "model_readiness_counts",
                        str(action.get("model_readiness") or ""),
                    )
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
                                "score_source_semantics": str(action.get("score_source_semantics") or ""),
                                "score_source_human_read": str(action.get("score_source_human_read") or ""),
                                "model_readiness": str(action.get("model_readiness") or ""),
                                "fallback_reason": str(action.get("fallback_reason") or ""),
                                "source_lane": str(root_row.get("source_lane") or ""),
                                "trace_id": str(root_row.get("trace_id") or ""),
                                "effective_plan_root": str(root_row.get("effective_plan_root") or ""),
                            }
                        )
            if date_held_count > 0:
                _inc(totals, "dates_with_held_actions")
            root_row["dates_with_held_actions"] = _safe_int(root_row.get("dates_with_held_actions")) + 1
        by_root.append(root_row)

    held_total = _safe_int(totals.get("held_action_count"))
    dates_scanned = _safe_int(totals.get("dates_scanned"))
    same_direction_count = _safe_int(totals.get("same_direction_count"))
    formal_candidate_allowed_count = _safe_int(totals.get("formal_candidate_allowed_count"))
    supervised_action_count = _safe_int(totals.get("supervised_action_count"))
    summary = {
        "headline": (
            f"扫描 {dates_scanned} 个交易日，held 动作 {held_total} 条，"
            f"同向候选 {formal_candidate_allowed_count} 条"
            if held_total
            else f"扫描 {dates_scanned} 个交易日，暂未发现可汇总 held 动作"
        ),
        "formal_candidate_allowed_rate": (
            round(float(formal_candidate_allowed_count) / float(held_total), 6) if held_total else None
        ),
        "same_direction_rate": (
            round(float(same_direction_count) / float(held_total), 6) if held_total else None
        ),
        "supervised_action_rate": (
            round(float(supervised_action_count) / float(held_total), 6) if held_total else None
        ),
    }
    same_direction_assist_by_trader = {
        trader: _build_same_direction_assist_readiness(trader_type=trader, row=row)
        for trader, row in by_trader.items()
    }
    h2_candidate_by_trader = {
        trader: bool(item.get("h2_candidate"))
        for trader, item in same_direction_assist_by_trader.items()
    }
    formal_disabled_with_reason_by_trader = {
        trader: str(item.get("formal_disabled_with_reason") or "")
        for trader, item in same_direction_assist_by_trader.items()
    }
    eligible_traders = [trader for trader, ready in h2_candidate_by_trader.items() if ready]
    blocked_traders = [trader for trader in _TRADERS if trader not in eligible_traders]
    payload: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "status": "ok" if held_total else "no_held_actions_found",
        "evidence_mode": "formal_candidate",
        "formal_use_allowed": False,
        "same_direction_assist_stage": "h1_formal_candidate",
        "producer_task_type": "held_action_formal_candidate_evidence_refresh",
        "inputs": {
            "reports_roots": [root.as_posix() for root in resolved_roots],
            "max_dates_per_root": int(max_dates_per_root),
        },
        "summary": summary,
        "totals": totals,
        "by_trader": by_trader,
        "same_direction_assist_stage_by_trader": {
            trader: str(item.get("same_direction_assist_stage") or "h1_formal_candidate")
            for trader, item in same_direction_assist_by_trader.items()
        },
        "h2_candidate_by_trader": h2_candidate_by_trader,
        "formal_disabled_with_reason_by_trader": formal_disabled_with_reason_by_trader,
        "h2_readiness_summary": {
            "current_stage": "h1_formal_candidate",
            "next_stage": "h2_same_direction_assist",
            "uniform_contract_required": True,
            "apply_mode": "auto_when_compare_passed",
            "eligible_trader_count": int(len(eligible_traders)),
            "eligible_traders": eligible_traders,
            "blocked_traders": blocked_traders,
            "reason_by_trader": formal_disabled_with_reason_by_trader,
        },
        "same_direction_assist_readiness_by_trader": same_direction_assist_by_trader,
        "by_root": by_root,
        "examples": examples,
        "consumer_boundaries": {
            "allowed": ["AI review", "review_case_pack", "context_hub", "manual diagnosis"],
            "forbidden": ["formal holding decision", "order generation", "Team Gate formal weight", "RL training label"],
        },
    }
    if write:
        last_path = output_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json"
        history_dir = output_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_history"
        history_name = f"{generated_at.replace(':', '').replace('+', '_')}_held_action_formal_candidate_evidence.json"
        _safe_write_json(last_path, payload)
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, int(history_keep))
        payload["artifacts"] = {
            "last_path": (output_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json").as_posix(),
            "history_dir": (output_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_history").as_posix(),
        }
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INCLUDE_REPLAY_ROOTS",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_MAX_DATES_PER_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPORTS_ROOT",
    "build_same_direction_assist_consumer_summary",
    "discover_formal_candidate_reports_roots",
    "generate_held_action_formal_candidate_evidence",
]
