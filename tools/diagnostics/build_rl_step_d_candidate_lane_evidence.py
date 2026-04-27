#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py
文件名：build_rl_step_d_candidate_lane_evidence.py
文件职责：生成 RL Step D candidate lane 隔离证据包，只读汇总现有 Step C 复核与 historical replay，不改变正式交易行为。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_item_ids import rl_step_c_bounded_transfer_item_id
from zservices.preflight.rl_step_c_system_review_service import generate_rl_step_c_system_review


SCHEMA_VERSION = "rl_step_d_candidate_lane_evidence_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
DEFAULT_LAST_NAME = "rl_step_d_candidate_lane_evidence_last.json"
DEFAULT_HISTORY_DIR_NAME = "rl_step_d_candidate_lane_evidence_history"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _load_effective_scores_review(input_root: Path, *, refresh_step_c: bool) -> dict[str, Any]:
    last_path = input_root / "tmp" / "rl_step_c_effective_scores_system_review_last.json"
    if refresh_step_c:
        return generate_rl_step_c_system_review(
            field="effective_scores",
            input_root=input_root,
            output_root=input_root,
            write=True,
        )
    existing = _try_read_json(last_path)
    if isinstance(existing, dict) and existing:
        return existing
    return generate_rl_step_c_system_review(
        field="effective_scores",
        input_root=input_root,
        output_root=input_root,
        write=False,
    )


def _load_ranked_symbols_review(input_root: Path) -> dict[str, Any]:
    return _try_read_json(input_root / "tmp" / "rl_step_c_ranked_symbols_system_review_last.json") or {}


def _load_manual_ack(input_root: Path) -> dict[str, Any]:
    return _try_read_json(input_root / "manual_review_ack.json") or {}


def _get_nested(payload: dict[str, Any], *keys: str) -> Any:
    current: Any = payload
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _manual_ack_visible(effective_review: dict[str, Any], manual_ack: dict[str, Any]) -> bool:
    item_id = rl_step_c_bounded_transfer_item_id(effective_review)
    ack_entries = manual_ack.get("ack") if isinstance(manual_ack.get("ack"), dict) else {}
    if item_id and isinstance(ack_entries, dict) and item_id in ack_entries:
        return True
    contract = _get_nested(effective_review, "bounded_transfer_review", "manual_review_closure_contract")
    required_meaning = str((contract or {}).get("ack_meaning") or "").strip()
    if not required_meaning or not isinstance(ack_entries, dict):
        return False
    for row in ack_entries.values():
        if not isinstance(row, dict):
            continue
        if str(row.get("ack_meaning") or row.get("meaning") or "").strip() == required_meaning:
            return True
    return False


def build_rl_step_d_candidate_lane_evidence(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    refresh_step_c: bool = False,
) -> dict[str, Any]:
    input_root = Path(input_root)
    output_root = Path(output_root)
    effective_review = _load_effective_scores_review(input_root, refresh_step_c=refresh_step_c)
    ranked_review = _load_ranked_symbols_review(input_root)
    manual_ack = _load_manual_ack(input_root)

    bounded_review = (
        effective_review.get("bounded_transfer_review")
        if isinstance(effective_review.get("bounded_transfer_review"), dict)
        else {}
    )
    admission = (
        bounded_review.get("candidate_lane_replay_admission")
        if isinstance(bounded_review.get("candidate_lane_replay_admission"), dict)
        else {}
    )
    evidence = (
        bounded_review.get("candidate_lane_replay_evidence")
        if isinstance(bounded_review.get("candidate_lane_replay_evidence"), dict)
        else {}
    )
    historical = (
        evidence.get("historical_production_aligned_replay")
        if isinstance(evidence.get("historical_production_aligned_replay"), dict)
        else {}
    )
    supplier = (
        bounded_review.get("supplier_stability_review")
        if isinstance(bounded_review.get("supplier_stability_review"), dict)
        else {}
    )

    formal_behavior_apply_allowed = bool(effective_review.get("formal_behavior_apply_allowed"))
    ready_for_formal_deletion = bool(effective_review.get("ready_for_formal_deletion"))
    ranked_blocked = bool(
        str(ranked_review.get("system_review_status") or "") == "blocked"
        and not bool(ranked_review.get("formal_behavior_apply_allowed"))
        and not bool(ranked_review.get("ready_for_formal_deletion"))
    )
    ack_visible = _manual_ack_visible(effective_review, manual_ack)
    local_evidence_ready = bool(evidence.get("evidence_ready"))
    historical_ready = bool(historical.get("evidence_ready"))
    design_ready = bool(admission.get("ready_for_replay_admission"))
    readonly_pack_ready = bool(
        design_ready
        and local_evidence_ready
        and historical_ready
        and ack_visible
        and ranked_blocked
        and not formal_behavior_apply_allowed
        and not ready_for_formal_deletion
    )

    blockers: list[str] = []
    if not design_ready:
        blockers.append("candidate_lane_replay_admission_not_ready")
    if not local_evidence_ready:
        blockers.append("local_candidate_lane_evidence_not_ready")
    if not historical_ready:
        blockers.append("historical_isolated_replay_not_ready")
    if not ack_visible:
        blockers.append("effective_scores_manual_ack_not_visible")
    if not ranked_blocked:
        blockers.append("ranked_symbols_readonly_block_not_visible")
    if formal_behavior_apply_allowed:
        blockers.append("formal_behavior_apply_allowed_must_remain_false")
    if ready_for_formal_deletion:
        blockers.append("ready_for_formal_deletion_must_remain_false")

    generated_at = _utc_now_iso()
    last_path = output_root / "tmp" / DEFAULT_LAST_NAME
    history_dir = output_root / "tmp" / DEFAULT_HISTORY_DIR_NAME
    history_path = history_dir / f"rl_step_d_candidate_lane_evidence_{generated_at.replace(':', '').replace('+', 'Z')}.json"
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "status": (
            "complete_readonly_candidate_lane_evidence_not_deletion"
            if readonly_pack_ready
            else "blocked_readonly_candidate_lane_evidence"
        ),
        "field": "effective_scores",
        "candidate_lane": "effective_scores_rank_based",
        "replacement_policy": "rank_based_effective_score_v1",
        "implementation_admission": {
            "status": "blocked_formal_implementation",
            "reason": "readonly_evidence_pack_only_not_formal_release",
            "formal_behavior_apply_allowed": False,
            "ready_for_formal_deletion": False,
            "rl_mainline_burden_reduction_claim_allowed": False,
        },
        "readonly_evidence_pack_ready": bool(readonly_pack_ready),
        "readonly_evidence_blockers": blockers,
        "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
        "step_c_effective_scores_status": {
            "system_review_status": str(effective_review.get("system_review_status") or ""),
            "apply_path": str(effective_review.get("apply_path") or ""),
            "apply_path_status": str(effective_review.get("apply_path_status") or ""),
            "formal_behavior_apply_allowed": formal_behavior_apply_allowed,
            "ready_for_formal_deletion": ready_for_formal_deletion,
        },
        "manual_ack": {
            "source": "runtime_data/manual_review_ack.json",
            "effective_scores_manual_ack_visible": bool(ack_visible),
        },
        "ranked_symbols_precondition": {
            "source": "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json",
            "readonly_block_visible": bool(ranked_blocked),
            "system_review_status": str(ranked_review.get("system_review_status") or ""),
            "formal_behavior_apply_allowed": bool(ranked_review.get("formal_behavior_apply_allowed")),
            "ready_for_formal_deletion": bool(ranked_review.get("ready_for_formal_deletion")),
            "readonly_closure_status": str(
                _get_nested(ranked_review, "ranked_symbols_blocking_review", "readonly_closure_readout", "status")
                or ""
            ),
        },
        "supplier_stability_review": supplier,
        "candidate_lane_replay_admission": admission,
        "candidate_lane_replay_evidence": evidence,
        "historical_production_aligned_replay": historical,
        "acceptance_summary": {
            "required": [
                "candidate_lane_replay_admission_ready",
                "local_candidate_lane_evidence_ready",
                "historical_isolated_replay_ready",
                "effective_scores_manual_ack_visible",
                "ranked_symbols_readonly_block_visible",
                "formal_behavior_apply_allowed_false",
                "ready_for_formal_deletion_false",
            ],
            "passed": bool(readonly_pack_ready),
        },
        "does_not_allow": [
            "formal_deletion",
            "formal_behavior_apply",
            "overwrite_formal_latest",
            "change_orders_or_positions",
            "change_reward",
            "change_observation",
            "change_action_space",
            "change_rl_training_label",
            "rl_mainline_burden_reduction_claim",
        ],
        "artifacts": {
            "last_path": last_path.as_posix(),
            "history_path": history_path.as_posix(),
        },
    }

    if write:
        _safe_write_json(last_path, payload)
        _safe_write_json(history_path, payload)
        _prune_history(history_dir, int(history_keep))
    return payload


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="生成 RL Step D candidate lane 隔离证据包，只读汇总 Step C 复核与 historical replay"
    )
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT))
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT))
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP)
    parser.add_argument("--no-write", action="store_true", help="只打印摘要，不写 evidence last/history")
    parser.add_argument("--refresh-step-c", action="store_true", help="先刷新 effective_scores Step C 复核卡")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = build_rl_step_d_candidate_lane_evidence(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=not bool(args.no_write),
        history_keep=int(args.history_keep),
        refresh_step_c=bool(args.refresh_step_c),
    )
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), dict) else {}
    print(f"build_rl_step_d_candidate_lane_evidence {str(payload.get('status') or '')}")
    print(f"readonly_evidence_pack_ready {bool(payload.get('readonly_evidence_pack_ready'))}")
    print(f"implementation_admission_status {str((payload.get('implementation_admission') or {}).get('status') or '')}")
    print(f"formal_behavior_apply_allowed {bool((payload.get('implementation_admission') or {}).get('formal_behavior_apply_allowed'))}")
    print(f"ready_for_formal_deletion {bool((payload.get('implementation_admission') or {}).get('ready_for_formal_deletion'))}")
    print(f"blockers {','.join(str(item) for item in (payload.get('readonly_evidence_blockers') or []))}")
    print(f"last_path {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
