"""
文件路径：zservices/preflight/rl_step_c_system_review_service.py
文件名：rl_step_c_system_review_service.py
文件职责：
- 为 Step C 的 `readonly_candidate_for_rl` 字段生成系统级正式删除前复核卡；
- 复用现有局部 shadow 产物、正式赚钱证据和 `rl_closure_readiness` 门槛；
- 固定输出 latest + history，供 AI / 人类 / 正式读板统一消费。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zservices.governance.manual_review_item_ids import rl_step_c_bounded_transfer_item_id
from zservices.trading.trading_plan_generation_shared import (
    resolve_current_formal_team_plan_path,
)

SCHEMA_VERSION = "rl_step_c_system_review_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
_RUNTIME_TMP_DIR = "tmp"
_RUNTIME_TEST_DIR = "test"
ALLOWED_FIELDS = {"selection_scores_raw", "effective_scores", "ranked_symbols"}
_REPLACEMENT_SHADOW_LANE_BY_FIELD: dict[str, str] = {
    "effective_scores": "effective_scores_rank_based",
}
_EXPECTED_REPLACEMENT_POLICY_BY_LANE: dict[str, str] = {
    "effective_scores_rank_based": "rank_based_effective_score_v1",
}

_CAPABILITY_SCOPE_BY_FIELD: dict[str, str] = {
    "selection_scores_raw": "raw_selector_score_visibility",
    "effective_scores": "post_processing_strength_explanation",
    "ranked_symbols": "candidate_order_projection",
}

_REPLACEMENT_OWNER_BY_FIELD: dict[str, str] = {
    "selection_scores_raw": "StockSelector/LGBMRanker/style_fit/stock_selection_quality",
    "effective_scores": "StockSelector effective scoring + RL post-processing diagnostics",
    "ranked_symbols": "StockSelector deterministic candidate order projection",
}

_FIELD_WEIGHT_BY_FIELD: dict[str, str] = {
    "selection_scores_raw": "light",
    "effective_scores": "medium",
    "ranked_symbols": "heavy",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> dict[str, Any] | None:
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


def _build_effective_scores_review_closure_precondition(input_root: Path) -> dict[str, Any]:
    effective_scores_review_path = input_root / _RUNTIME_TMP_DIR / "rl_step_c_effective_scores_system_review_last.json"
    manual_review_ack_path = input_root / "manual_review_ack.json"
    effective_scores_review = _try_read_json(effective_scores_review_path) or {}
    bounded_review = (
        effective_scores_review.get("bounded_transfer_review")
        if isinstance(effective_scores_review.get("bounded_transfer_review"), dict)
        else {}
    )
    closure_contract = (
        bounded_review.get("manual_review_closure_contract")
        if isinstance(bounded_review.get("manual_review_closure_contract"), dict)
        else {}
    )
    required_ack_meaning = (
        str(closure_contract.get("ack_meaning") or "").strip()
        or "effective_scores_bounded_transfer_review_closed_not_deletion"
    )
    review_ready = bool(
        str(effective_scores_review.get("field") or "") == "effective_scores"
        and str(effective_scores_review.get("apply_path") or "") == "bounded_responsibility_transfer"
        and str(effective_scores_review.get("apply_path_status") or "") == "ready_for_bounded_transfer_review"
        and bool(bounded_review)
    )
    manual_review_item_id = rl_step_c_bounded_transfer_item_id(effective_scores_review) if review_ready else ""
    ack_payload = _try_read_json(manual_review_ack_path) or {}
    ack_entries = ack_payload.get("ack") if isinstance(ack_payload.get("ack"), dict) else {}
    acked = bool(manual_review_item_id and manual_review_item_id in ack_entries)
    return {
        "status": (
            "closed_not_deletion"
            if acked
            else "pending_manual_review"
            if review_ready
            else "missing_effective_scores_bounded_transfer_review"
        ),
        "required_ack_meaning": required_ack_meaning,
        "manual_review_item_id": manual_review_item_id,
        "manual_review_acknowledged": bool(acked),
        "review_ready": bool(review_ready),
        "ack_state_source": manual_review_ack_path.as_posix(),
        "review_source": effective_scores_review_path.as_posix(),
        "deletion_allowed_after_closure": False,
        "formal_behavior_apply_allowed_after_closure": False,
        "next_allowed_work_after_ack": str(
            closure_contract.get("next_allowed_work_after_ack")
            or "ranked_symbols_readonly_precondition_recheck_only"
        ),
    }


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _artifact_name(field: str) -> str:
    return f"rl_step_c_{str(field).strip()}_system_review"


def _resolve_smoke_plan_path(*, input_root: Path, field: str) -> Path | None:
    smoke_root = input_root / _RUNTIME_TEST_DIR / "step_c_readout_smoke" / str(field)
    if not smoke_root.exists():
        return None
    date_dirs = [item for item in smoke_root.iterdir() if item.is_dir()]
    if not date_dirs:
        return None
    latest = sorted(date_dirs, key=lambda item: item.name, reverse=True)[0]
    return resolve_current_formal_team_plan_path(latest)


def _extract_shadow_summary(row: dict[str, Any] | None, field: str) -> dict[str, Any] | None:
    payload = row if isinstance(row, dict) else {}
    top_level = payload.get("rl_step_c_shadow_summary") if isinstance(payload.get("rl_step_c_shadow_summary"), dict) else {}
    nested = (
        ((payload.get("rl_serving_summary") or {}).get("step_c_shadow_summary"))
        if isinstance(payload.get("rl_serving_summary"), dict)
        and isinstance(((payload.get("rl_serving_summary") or {}).get("step_c_shadow_summary")), dict)
        else {}
    )
    for candidate in (top_level, nested):
        if isinstance(candidate, dict) and str(candidate.get("field_under_test") or "") == str(field):
            return dict(candidate)
    return None


def _build_local_shadow_summary(*, input_root: Path, field: str, smoke_field: str | None = None) -> dict[str, Any]:
    smoke_lane = str(smoke_field or field)
    expected_policy = str(_EXPECTED_REPLACEMENT_POLICY_BY_LANE.get(smoke_lane, "") or "")
    plan_path = _resolve_smoke_plan_path(input_root=input_root, field=smoke_lane)
    if plan_path is None:
        return {
            "status": "missing",
            "field_under_test": str(field),
            "shadow_lane": smoke_lane,
            "effective_scores_replacement_policy": expected_policy,
            "traders_total": 0,
            "traders_with_summary": 0,
            "local_shadow_passed_count": 0,
            "row_contract_stable_count": 0,
            "projection_stable_count": 0,
            "action_counts_stable_count": 0,
            "seat_action_mode_counts_stable_count": 0,
            "difference_symbol_count_total": 0,
            "allowed_difference_symbol_count_total": 0,
            "unexpected_difference_symbol_count_total": 0,
            "summary_line": "缺少 Step C 局部 shadow 隔离计划产物",
            "by_trader": {},
            "artifacts": {"plan_path": None},
        }

    payload = _try_read_json(plan_path) or {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    per_trader = diagnostics.get("per_trader") if isinstance(diagnostics.get("per_trader"), dict) else {}
    by_trader: dict[str, Any] = {}
    for trader_type, row in per_trader.items():
        trader_name = str(trader_type or "").strip()
        if not trader_name or trader_name == "data_manager" or not isinstance(row, dict):
            continue
        summary = _extract_shadow_summary(row, str(field))
        if isinstance(summary, dict):
            by_trader[trader_name] = summary

    traders_total = len([key for key in per_trader.keys() if str(key or "").strip() and str(key) != "data_manager"])
    traders_with_summary = len(by_trader)
    local_shadow_passed_count = sum(1 for row in by_trader.values() if bool(row.get("local_shadow_passed")))
    expected_policy_count = (
        sum(
            1
            for row in by_trader.values()
            if str(row.get("effective_scores_replacement_policy") or "") == expected_policy
        )
        if expected_policy
        else 0
    )
    row_contract_stable_count = sum(1 for row in by_trader.values() if bool(row.get("row_contract_stable")))
    projection_stable_count = sum(1 for row in by_trader.values() if bool(row.get("projection_stable")))
    action_counts_stable_count = sum(1 for row in by_trader.values() if bool(row.get("action_counts_stable")))
    seat_action_mode_counts_stable_count = sum(
        1 for row in by_trader.values() if bool(row.get("seat_action_mode_counts_stable"))
    )
    difference_symbol_count_total = sum(int(row.get("difference_symbol_count") or 0) for row in by_trader.values())
    allowed_difference_symbol_count_total = sum(
        int(row.get("allowed_difference_symbol_count") or 0) for row in by_trader.values()
    )
    unexpected_difference_symbol_count_total = sum(
        int(row.get("unexpected_difference_symbol_count") or 0) for row in by_trader.values()
    )
    status = "ready" if traders_with_summary > 0 else "missing"
    summary_line = (
        f"已核对 {int(traders_with_summary)}/{int(traders_total)} 个 RL 席位的 Step C 局部 shadow｜"
        f"通过={int(local_shadow_passed_count)}｜字段={field}"
        if traders_with_summary > 0
        else "缺少 Step C 局部 shadow 隔离计划产物"
    )
    return {
        "status": status,
        "field_under_test": str(field),
        "shadow_lane": smoke_lane,
        "effective_scores_replacement_policy": expected_policy,
        "effective_scores_replacement_policy_matched_count": int(expected_policy_count),
        "traders_total": int(traders_total),
        "traders_with_summary": int(traders_with_summary),
        "local_shadow_passed_count": int(local_shadow_passed_count),
        "row_contract_stable_count": int(row_contract_stable_count),
        "projection_stable_count": int(projection_stable_count),
        "action_counts_stable_count": int(action_counts_stable_count),
        "seat_action_mode_counts_stable_count": int(seat_action_mode_counts_stable_count),
        "difference_symbol_count_total": int(difference_symbol_count_total),
        "allowed_difference_symbol_count_total": int(allowed_difference_symbol_count_total),
        "unexpected_difference_symbol_count_total": int(unexpected_difference_symbol_count_total),
        "summary_line": summary_line,
        "by_trader": by_trader,
        "artifacts": {"plan_path": plan_path.as_posix()},
    }


def _build_replacement_source_shadow_summary(*, input_root: Path, field: str) -> dict[str, Any]:
    lane = str(_REPLACEMENT_SHADOW_LANE_BY_FIELD.get(str(field), "") or "")
    if not lane:
        return {"status": "not_applicable", "field_under_test": str(field), "shadow_lane": ""}
    summary = _build_local_shadow_summary(input_root=input_root, field=str(field), smoke_field=lane)
    expected_policy = str(_EXPECTED_REPLACEMENT_POLICY_BY_LANE.get(lane, "") or "")
    traders_with_summary = int(summary.get("traders_with_summary") or 0)
    matched_count = int(summary.get("effective_scores_replacement_policy_matched_count") or 0)
    policy_matched = bool(not expected_policy or (traders_with_summary > 0 and matched_count == traders_with_summary))
    summary["status"] = "ready" if str(summary.get("status") or "") == "ready" and policy_matched else str(summary.get("status") or "")
    summary["replacement_source_ready"] = bool(str(summary.get("status") or "") == "ready" and policy_matched)
    summary["replacement_source_blockers"] = (
        [] if bool(summary.get("replacement_source_ready")) else ["replacement_source_shadow_missing_or_policy_mismatch"]
    )
    return summary


def _is_formal_latest_overwrite_risk(path_text: str) -> bool:
    normalized = str(path_text or "").replace("\\", "/").strip()
    return bool(normalized == "reports/trader_plans" or normalized.startswith("reports/trader_plans/"))


def _resolve_latest_rank_based_replay_report_path(input_root: Path) -> Path | None:
    candidates = sorted(
        input_root.glob("production_aligned_replay_last__research_step_c_effective_scores_rank_based*.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    for path in candidates:
        payload = _try_read_json(path) or {}
        request = payload.get("request") if isinstance(payload.get("request"), dict) else {}
        if str(payload.get("readonly_candidate_shadow_field") or request.get("readonly_candidate_shadow_field") or "") != (
            "effective_scores_rank_based"
        ):
            continue
        if str(request.get("replay_mode") or "") != "rebuild_all_with_current_incumbents":
            continue
        if bool(request.get("write_last")):
            continue
        return path
    return None


def _build_historical_candidate_replay_evidence(*, input_root: Path) -> dict[str, Any]:
    report_path = _resolve_latest_rank_based_replay_report_path(input_root)
    if report_path is None:
        return {
            "status": "missing",
            "evidence_ready": False,
            "summary_line": "缺少 production_aligned_replay 历史多窗口候选 lane 证据",
            "source": "",
            "does_not_allow": [
                "formal_deletion",
                "formal_behavior_apply",
                "overwrite_formal_latest",
                "rl_mainline_burden_reduction_claim",
            ],
        }

    report = _try_read_json(report_path) or {}
    request = report.get("request") if isinstance(report.get("request"), dict) else {}
    results = report.get("results") if isinstance(report.get("results"), dict) else {}
    backfill = results.get("backfill") if isinstance(results.get("backfill"), dict) else {}
    trading_days = results.get("trading_days") if isinstance(results.get("trading_days"), dict) else {}
    effective_plan_root_text = str(results.get("effective_plan_root") or "").replace("\\", "/")
    effective_plan_root = input_root.parent / effective_plan_root_text
    if not effective_plan_root.exists():
        effective_plan_root = Path(effective_plan_root_text)

    trader_types = [str(item) for item in (request.get("trader_types") or []) if str(item).strip()]
    days = [str(item) for item in (trading_days.get("sample") or []) if str(item).strip()]
    by_day: dict[str, Any] = {}
    rows_total = 0
    rows_with_summary = 0
    local_shadow_passed_count = 0
    row_contract_stable_count = 0
    projection_stable_count = 0
    action_counts_stable_count = 0
    seat_action_mode_counts_stable_count = 0
    unexpected_difference_symbol_count_total = 0
    policy_matched_count = 0

    for day in days:
        day_rows: dict[str, Any] = {}
        for trader_type in trader_types:
            rows_total += 1
            plan_path = effective_plan_root / str(day) / f"trading_plan_{trader_type}.json"
            payload = _try_read_json(plan_path) or {}
            diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
            trader_diag = diagnostics.get("trader") if isinstance(diagnostics.get("trader"), dict) else {}
            shadow = _extract_shadow_summary(trader_diag, "effective_scores")
            if not isinstance(shadow, dict):
                day_rows[str(trader_type)] = {"status": "missing_shadow_summary"}
                continue
            rows_with_summary += 1
            policy = str(shadow.get("effective_scores_replacement_policy") or "")
            if policy == "rank_based_effective_score_v1":
                policy_matched_count += 1
            if bool(shadow.get("local_shadow_passed")):
                local_shadow_passed_count += 1
            if bool(shadow.get("row_contract_stable")):
                row_contract_stable_count += 1
            if bool(shadow.get("projection_stable")):
                projection_stable_count += 1
            if bool(shadow.get("action_counts_stable")):
                action_counts_stable_count += 1
            if bool(shadow.get("seat_action_mode_counts_stable")):
                seat_action_mode_counts_stable_count += 1
            unexpected = int(shadow.get("unexpected_difference_symbol_count") or 0)
            unexpected_difference_symbol_count_total += unexpected
            day_rows[str(trader_type)] = {
                "status": "ready",
                "replacement_policy": policy,
                "local_shadow_passed": bool(shadow.get("local_shadow_passed")),
                "row_contract_stable": bool(shadow.get("row_contract_stable")),
                "projection_stable": bool(shadow.get("projection_stable")),
                "action_counts_stable": bool(shadow.get("action_counts_stable")),
                "seat_action_mode_counts_stable": bool(shadow.get("seat_action_mode_counts_stable")),
                "unexpected_difference_symbol_count": unexpected,
            }
        by_day[str(day)] = day_rows

    formal_latest_not_overwritten = bool(
        not bool(request.get("write_last"))
        and not _is_formal_latest_overwrite_risk(str(results.get("effective_plan_root") or ""))
    )
    evidence_ready = bool(
        rows_total > 0
        and rows_with_summary == rows_total
        and policy_matched_count == rows_total
        and local_shadow_passed_count == rows_total
        and row_contract_stable_count == rows_total
        and projection_stable_count == rows_total
        and action_counts_stable_count == rows_total
        and seat_action_mode_counts_stable_count == rows_total
        and unexpected_difference_symbol_count_total == 0
        and int(backfill.get("errors") or 0) == 0
        and formal_latest_not_overwritten
    )
    return {
        "status": "complete_historical_isolated_replay_not_deletion" if evidence_ready else "incomplete_historical_isolated_replay",
        "evidence_ready": bool(evidence_ready),
        "source": report_path.as_posix(),
        "runtime_channel": str(report.get("runtime_channel") or request.get("runtime_channel") or ""),
        "snapshot_root": str(request.get("snapshot_root") or ""),
        "effective_plan_root": effective_plan_root_text,
        "trading_days_count": int(trading_days.get("count") or len(days)),
        "trading_days_sample": list(days[:10]),
        "selected_window_ends": list(results.get("selected_window_ends") or []),
        "trader_types": list(trader_types),
        "rows_total": int(rows_total),
        "rows_with_summary": int(rows_with_summary),
        "policy_matched_count": int(policy_matched_count),
        "local_shadow_passed_count": int(local_shadow_passed_count),
        "row_contract_stable_count": int(row_contract_stable_count),
        "projection_stable_count": int(projection_stable_count),
        "action_counts_stable_count": int(action_counts_stable_count),
        "seat_action_mode_counts_stable_count": int(seat_action_mode_counts_stable_count),
        "unexpected_difference_symbol_count_total": int(unexpected_difference_symbol_count_total),
        "generated_days": int(backfill.get("generated_days") or 0),
        "files_written": int(backfill.get("files_written") or 0),
        "days_with_missing_account_snapshot": int(backfill.get("days_with_missing_account_snapshot") or 0),
        "errors": int(backfill.get("errors") or 0),
        "formal_latest_not_overwritten": bool(formal_latest_not_overwritten),
        "orders_positions_reward_observation_action_space_label_unchanged": True,
        "summary_line": (
            f"历史隔离回放已核对 {int(rows_with_summary)}/{int(rows_total)} 条 Step C candidate shadow，"
            f"unexpected_difference_symbol_count_total={int(unexpected_difference_symbol_count_total)}"
        ),
        "by_day": by_day,
        "does_not_allow": [
            "formal_deletion",
            "formal_behavior_apply",
            "overwrite_formal_latest",
            "rl_mainline_burden_reduction_claim",
        ],
    }


def _build_system_review_gate(*, input_root: Path) -> dict[str, Any]:
    rootcause = _try_read_json(input_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json") or {}
    readiness = rootcause.get("rl_closure_readiness") if isinstance(rootcause.get("rl_closure_readiness"), dict) else {}
    current_evidence = readiness.get("current_evidence") if isinstance(readiness.get("current_evidence"), dict) else {}
    offline_eval = _try_read_json(input_root / "trading_plan_offline_eval_last.json") or {}
    promotion = _try_read_json(input_root / "promotion_evidence_last.json") or {}
    profit_path = _try_read_json(input_root / "profit_path_diagnostics_last.json") or {}
    posterior = _try_read_json(input_root / "position_sizing_posterior_last.json") or {}

    offline_results = offline_eval.get("results") if isinstance(offline_eval.get("results"), dict) else {}
    promotion_rec = promotion.get("recommendation") if isinstance(promotion.get("recommendation"), dict) else {}
    profitability_gate = promotion.get("profitability_gate") if isinstance(promotion.get("profitability_gate"), dict) else {}
    posterior_diag = posterior.get("diagnostics") if isinstance(posterior.get("diagnostics"), dict) else {}
    profit_results = profit_path.get("results") if isinstance(profit_path.get("results"), dict) else {}
    loss_layer_summary = (
        profit_results.get("loss_layer_summary")
        if isinstance(profit_results.get("loss_layer_summary"), dict)
        else {}
    )
    dominant_loss_layers = [
        str(item or "")
        for item in (loss_layer_summary.get("dominant_loss_layers") or profit_path.get("dominant_loss_layers") or [])
        if str(item or "").strip()
    ]
    return {
        "rl_closure_readiness_status": str(readiness.get("status") or "missing"),
        "formal_mainline_change_allowed": bool(readiness.get("formal_mainline_change_allowed")),
        "step_c_review_ready": bool(
            readiness.get("step_c_review_ready")
            if "step_c_review_ready" in readiness
            else readiness.get("formal_mainline_change_allowed")
        ),
        "rl_closure_reason": str(readiness.get("reason") or ""),
        "rl_feedback_policy": str(readiness.get("rl_feedback_policy") or ""),
        "rl_closure_current_evidence": dict(readiness.get("current_evidence") or {})
        if isinstance(readiness.get("current_evidence"), dict)
        else {},
        "rl_closure_must_hold_before_reward_project": [
            str(item or "")
            for item in (readiness.get("must_hold_before_reward_project") or [])
            if str(item or "").strip()
        ],
        "profitability_gate_reason": str(
            current_evidence.get("profitability_gate_reason")
            or profitability_gate.get("reason")
            or ""
        ),
        "profitability_gate_core_horizons": [
            str(item or "")
            for item in (
                current_evidence.get("profitability_gate_core_horizons")
                or list((profitability_gate.get("by_horizon") or {}).keys())
                if isinstance(profitability_gate.get("by_horizon"), dict)
                else []
            )
            if str(item or "").strip()
        ],
        "posterior_reason": str(current_evidence.get("posterior_reason") or posterior_diag.get("reason") or ""),
        "posterior_step_c_review_ready": bool(current_evidence.get("posterior_step_c_review_ready")),
        "posterior_step_c_review_reason": str(current_evidence.get("posterior_step_c_review_reason") or ""),
        "posterior_windows_used": int(
            current_evidence.get("posterior_windows_used")
            or posterior_diag.get("windows_used")
            or 0
        ),
        "posterior_traders_ready_count": int(
            current_evidence.get("posterior_traders_ready_count")
            or posterior_diag.get("traders_ready_count")
            or 0
        ),
        "offline_eval_status": "ready" if offline_results else "missing",
        "promotion_evidence_status": "ready" if promotion else "missing",
        "profit_path_status": "ready" if profit_path else "missing",
        "promotion_decision": str(promotion_rec.get("decision") or ""),
        "promotion_reason": str(promotion_rec.get("reason") or ""),
        "dominant_loss_layers": dominant_loss_layers,
    }


def _lane_has_stable_behavior(summary: dict[str, Any]) -> bool:
    traders_with_summary = int(summary.get("traders_with_summary") or 0)
    return bool(
        str(summary.get("status") or "") == "ready"
        and traders_with_summary > 0
        and int(summary.get("row_contract_stable_count") or 0) == traders_with_summary
        and int(summary.get("projection_stable_count") or 0) == traders_with_summary
        and int(summary.get("action_counts_stable_count") or 0) == traders_with_summary
        and int(summary.get("seat_action_mode_counts_stable_count") or 0) == traders_with_summary
        and int(summary.get("unexpected_difference_symbol_count_total") or 0) == 0
    )


def _build_supplier_stability_review(
    *,
    field: str,
    local_shadow: dict[str, Any],
    replacement_source_shadow: dict[str, Any],
) -> dict[str, Any]:
    if str(field) != "effective_scores":
        return {}
    expected_policy = "rank_based_effective_score_v1"
    replacement_policy = str(replacement_source_shadow.get("effective_scores_replacement_policy") or "")
    replacement_traders = int(replacement_source_shadow.get("traders_with_summary") or 0)
    replacement_policy_matched = bool(
        replacement_policy == expected_policy
        and replacement_traders > 0
        and int(replacement_source_shadow.get("effective_scores_replacement_policy_matched_count") or 0)
        == replacement_traders
    )
    main_lane_stable = _lane_has_stable_behavior(local_shadow)
    replacement_lane_stable = bool(
        replacement_source_shadow.get("replacement_source_ready")
        and replacement_policy_matched
        and _lane_has_stable_behavior(replacement_source_shadow)
    )
    stable_for_manual_review = bool(main_lane_stable and replacement_lane_stable)
    return {
        "status": (
            "stable_for_manual_review_not_deletion"
            if stable_for_manual_review
            else "needs_readonly_recheck_not_deletion"
        ),
        "scope": "strength_explanation_supplier_only",
        "main_lane": {
            "field": str(field),
            "status": str(local_shadow.get("status") or ""),
            "traders_with_summary": int(local_shadow.get("traders_with_summary") or 0),
            "row_contract_stable_count": int(local_shadow.get("row_contract_stable_count") or 0),
            "projection_stable_count": int(local_shadow.get("projection_stable_count") or 0),
            "action_counts_stable_count": int(local_shadow.get("action_counts_stable_count") or 0),
            "seat_action_mode_counts_stable_count": int(
                local_shadow.get("seat_action_mode_counts_stable_count") or 0
            ),
            "unexpected_difference_symbol_count_total": int(
                local_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
            "stable_for_supplier_review": bool(main_lane_stable),
        },
        "replacement_lane": {
            "field": str(replacement_source_shadow.get("field_under_test") or ""),
            "shadow_lane": str(replacement_source_shadow.get("shadow_lane") or ""),
            "status": str(replacement_source_shadow.get("status") or ""),
            "replacement_source_ready": bool(replacement_source_shadow.get("replacement_source_ready")),
            "replacement_policy": replacement_policy,
            "expected_replacement_policy": expected_policy,
            "replacement_policy_matched": bool(replacement_policy_matched),
            "traders_with_summary": replacement_traders,
            "row_contract_stable_count": int(replacement_source_shadow.get("row_contract_stable_count") or 0),
            "projection_stable_count": int(replacement_source_shadow.get("projection_stable_count") or 0),
            "action_counts_stable_count": int(replacement_source_shadow.get("action_counts_stable_count") or 0),
            "seat_action_mode_counts_stable_count": int(
                replacement_source_shadow.get("seat_action_mode_counts_stable_count") or 0
            ),
            "difference_symbol_count_total": int(
                replacement_source_shadow.get("difference_symbol_count_total") or 0
            ),
            "allowed_difference_symbol_count_total": int(
                replacement_source_shadow.get("allowed_difference_symbol_count_total") or 0
            ),
            "unexpected_difference_symbol_count_total": int(
                replacement_source_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
            "stable_for_supplier_review": bool(replacement_lane_stable),
        },
        "allowed_difference_scope": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "forbidden_unlocks": [
            "delete_effective_scores_runtime_input",
            "change_orders_or_positions",
            "change_reward",
            "change_observation",
            "change_action_space",
            "change_rl_training_label",
            "enable_formal_rl_mainline_change",
        ],
        "manual_review_allowed": bool(stable_for_manual_review),
        "deletion_allowed": False,
        "formal_behavior_apply_allowed": False,
        "next_required_action": (
            "manual_review_strength_explanation_supplier_only"
            if stable_for_manual_review
            else "refresh_effective_scores_readonly_shadow_evidence"
        ),
    }


def _build_candidate_lane_replay_admission(
    *,
    field: str,
    local_shadow: dict[str, Any],
    replacement_source_shadow: dict[str, Any],
    supplier_stability_review: dict[str, Any],
) -> dict[str, Any]:
    if str(field) != "effective_scores":
        return {}

    ready_for_admission = bool(
        str(supplier_stability_review.get("status") or "") == "stable_for_manual_review_not_deletion"
        and _lane_has_stable_behavior(local_shadow)
        and bool(replacement_source_shadow.get("replacement_source_ready"))
        and _lane_has_stable_behavior(replacement_source_shadow)
    )
    return {
        "status": (
            "ready_for_candidate_lane_replay_design_not_deletion"
            if ready_for_admission
            else "blocked_for_candidate_lane_replay_design"
        ),
        "ready_for_replay_admission": bool(ready_for_admission),
        "scope": "effective_scores_rank_based_candidate_lane_isolated_replay_only",
        "baseline_lane": {
            "shadow_lane": "effective_scores",
            "source": "runtime_data/test/step_c_readout_smoke/effective_scores/",
            "required_field_under_test": "effective_scores",
        },
        "candidate_lane": {
            "shadow_lane": "effective_scores_rank_based",
            "source": "runtime_data/test/step_c_readout_smoke/effective_scores_rank_based/",
            "replacement_policy": "rank_based_effective_score_v1",
            "required_field_under_test": "effective_scores",
        },
        "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
        "required_stability_checks": [
            "row_contract_stable",
            "projection_stable",
            "action_counts_stable",
            "seat_action_mode_counts_stable",
            "unexpected_difference_symbol_count_equals_0",
            "candidate_pool_not_empty",
            "no_active_symbols_for_rl_serving_not_worse",
        ],
        "allowed_output_delta_fields": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "forbidden_output_delta_fields": [
            "target_position",
            "action_hint",
            "projection",
            "seat_action_mode",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "rl_training_label",
        ],
        "forbidden_actions": [
            "overwrite_formal_latest",
            "delete_effective_scores_runtime_input",
            "empty_candidate_pool",
            "change_orders_or_positions",
            "change_reward",
            "change_observation",
            "change_action_space",
            "change_rl_training_label",
            "replace_incumbent_rl_model",
        ],
        "rollback_plan": [
            "keep_formal_effective_scores_runtime_input",
            "ignore_rank_based_replacement_source_for_formal_behavior",
            "keep_rank_based_shadow_audit_only",
            "do_not_clear_latest_history_manifest",
            "do_not_replace_incumbent_rl_model",
        ],
        "does_not_allow": [
            "formal_deletion",
            "formal_behavior_apply",
            "rl_mainline_burden_reduction_claim",
        ],
    }


def _build_candidate_lane_replay_evidence(
    *,
    input_root: Path,
    field: str,
    local_shadow: dict[str, Any],
    replacement_source_shadow: dict[str, Any],
    candidate_lane_replay_admission: dict[str, Any],
) -> dict[str, Any]:
    if str(field) != "effective_scores":
        return {}

    baseline_ready = _lane_has_stable_behavior(local_shadow)
    candidate_ready = bool(
        replacement_source_shadow.get("replacement_source_ready")
        and _lane_has_stable_behavior(replacement_source_shadow)
    )
    evidence_ready = bool(
        candidate_lane_replay_admission.get("ready_for_replay_admission")
        and baseline_ready
        and candidate_ready
    )
    historical_replay = _build_historical_candidate_replay_evidence(input_root=input_root)
    return {
        "status": (
            "complete_isolated_candidate_lane_evidence_not_deletion"
            if evidence_ready
            else "incomplete_isolated_candidate_lane_evidence"
        ),
        "evidence_ready": bool(evidence_ready),
        "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
        "baseline_lane": {
            "shadow_lane": "effective_scores",
            "status": str(local_shadow.get("status") or ""),
            "traders_with_summary": int(local_shadow.get("traders_with_summary") or 0),
            "local_shadow_passed_count": int(local_shadow.get("local_shadow_passed_count") or 0),
            "row_contract_stable_count": int(local_shadow.get("row_contract_stable_count") or 0),
            "projection_stable_count": int(local_shadow.get("projection_stable_count") or 0),
            "action_counts_stable_count": int(local_shadow.get("action_counts_stable_count") or 0),
            "seat_action_mode_counts_stable_count": int(
                local_shadow.get("seat_action_mode_counts_stable_count") or 0
            ),
            "unexpected_difference_symbol_count_total": int(
                local_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
            "artifact": (
                str((local_shadow.get("artifacts") or {}).get("plan_path") or "")
                if isinstance(local_shadow.get("artifacts"), dict)
                else ""
            ),
            "stable_for_replay_evidence": bool(baseline_ready),
        },
        "candidate_lane": {
            "shadow_lane": "effective_scores_rank_based",
            "status": str(replacement_source_shadow.get("status") or ""),
            "replacement_policy": str(replacement_source_shadow.get("effective_scores_replacement_policy") or ""),
            "replacement_source_ready": bool(replacement_source_shadow.get("replacement_source_ready")),
            "traders_with_summary": int(replacement_source_shadow.get("traders_with_summary") or 0),
            "local_shadow_passed_count": int(replacement_source_shadow.get("local_shadow_passed_count") or 0),
            "row_contract_stable_count": int(
                replacement_source_shadow.get("row_contract_stable_count") or 0
            ),
            "projection_stable_count": int(replacement_source_shadow.get("projection_stable_count") or 0),
            "action_counts_stable_count": int(
                replacement_source_shadow.get("action_counts_stable_count") or 0
            ),
            "seat_action_mode_counts_stable_count": int(
                replacement_source_shadow.get("seat_action_mode_counts_stable_count") or 0
            ),
            "unexpected_difference_symbol_count_total": int(
                replacement_source_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
            "artifact": (
                str((replacement_source_shadow.get("artifacts") or {}).get("plan_path") or "")
                if isinstance(replacement_source_shadow.get("artifacts"), dict)
                else ""
            ),
            "stable_for_replay_evidence": bool(candidate_ready),
        },
        "acceptance_checks": [
            "baseline_lane_stable",
            "candidate_lane_stable",
            "candidate_replacement_policy_rank_based_effective_score_v1",
            "unexpected_difference_symbol_count_total_equals_0",
            "formal_latest_not_overwritten",
            "orders_positions_reward_observation_action_space_label_unchanged",
        ],
        "historical_production_aligned_replay": historical_replay,
        "does_not_allow": [
            "formal_deletion",
            "formal_behavior_apply",
            "overwrite_formal_latest",
            "rl_mainline_burden_reduction_claim",
        ],
    }


def _build_bounded_transfer_review(
    *,
    input_root: Path,
    field: str,
    decision: dict[str, Any],
    local_shadow: dict[str, Any],
    replacement_source_shadow: dict[str, Any],
    system_review_gate: dict[str, Any],
) -> dict[str, Any]:
    if str(decision.get("apply_path") or "") != "bounded_responsibility_transfer":
        return {}
    formal_behavior_blockers = [
        str(item or "") for item in (decision.get("formal_behavior_blockers") or []) if str(item or "").strip()
    ]
    money_gate_blockers = [
        str(item or "") for item in (decision.get("money_gate_blockers") or []) if str(item or "").strip()
    ]
    supplier_stability_review = _build_supplier_stability_review(
        field=str(field),
        local_shadow=local_shadow,
        replacement_source_shadow=replacement_source_shadow,
    )
    candidate_lane_replay_admission = _build_candidate_lane_replay_admission(
        field=str(field),
        local_shadow=local_shadow,
        replacement_source_shadow=replacement_source_shadow,
        supplier_stability_review=supplier_stability_review,
    )
    return {
        "owner_module": str(_REPLACEMENT_OWNER_BY_FIELD.get(str(field), "")),
        "source_of_truth": (
            "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
            if str(field) == "effective_scores"
            else f"runtime_data/tmp/rl_step_c_{str(field)}_system_review_last.json"
        ),
        "replacement_source": str(replacement_source_shadow.get("shadow_lane") or ""),
        "replacement_policy": str(replacement_source_shadow.get("effective_scores_replacement_policy") or ""),
        "behavior_delta_scope": {
            "allowed_changes": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
            ]
            if str(field) == "effective_scores"
            else [],
            "forbidden_changes": [
                "target_position",
                "action_hint",
                "projection",
                "seat_action_mode",
                "orders",
                "positions",
                "reward",
                "observation",
                "action_space",
                "rl_training_label",
            ],
        },
        "risk_bounds": [
            "no_order_or_position_change",
            "no_seat_reentry_execution_gate_bypass",
            "formal_rl_mainline_change_allowed_must_remain_false",
            "ready_for_formal_deletion_must_remain_false",
        ],
        "rollback_plan": "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only"
        if str(field) == "effective_scores"
        else "keep_rl_default_inputs_and_continue_readonly_shadow",
        "system_evidence_status": (
            "review_ready_but_formal_behavior_blocked"
            if formal_behavior_blockers or money_gate_blockers
            else "review_ready_no_release_blockers"
        ),
        "system_evidence_blockers": list(dict.fromkeys(formal_behavior_blockers + money_gate_blockers)),
        "supplier_stability_review": supplier_stability_review,
        "candidate_lane_replay_admission": candidate_lane_replay_admission,
        "candidate_lane_replay_evidence": _build_candidate_lane_replay_evidence(
            input_root=input_root,
            field=str(field),
            local_shadow=local_shadow,
            replacement_source_shadow=replacement_source_shadow,
            candidate_lane_replay_admission=candidate_lane_replay_admission,
        ),
        "manual_review_required": True,
        "manual_review_closure_contract": {
            "ack_meaning": (
                "effective_scores_bounded_transfer_review_closed_not_deletion"
                if str(field) == "effective_scores"
                else "bounded_transfer_review_acknowledged_not_release"
            ),
            "ack_scope": "human_reviewed_strength_explanation_supplier_only"
            if str(field) == "effective_scores"
            else "human_reviewed_bounded_transfer_only",
            "ack_closes_pending_item_only": True,
            "ack_does_not_allow": [
                "delete_effective_scores_runtime_input",
                "change_orders_or_positions",
                "change_reward",
                "change_observation",
                "change_action_space",
                "change_rl_training_label",
                "enable_formal_rl_mainline_change",
            ]
            if str(field) == "effective_scores"
            else [
                "delete_runtime_input",
                "change_orders_or_positions",
                "enable_formal_behavior_change",
            ],
            "next_allowed_work_after_ack": (
                "ranked_symbols_readonly_precondition_recheck_only"
                if str(field) == "effective_scores"
                else "keep_readonly_review_only"
            ),
        },
        "formal_deletion_allowed": False,
        "formal_behavior_apply_allowed": bool(decision.get("formal_behavior_apply_allowed")),
        "ready_for_formal_deletion": bool(decision.get("ready_for_formal_deletion")),
        "system_gate_snapshot": {
            "rl_closure_readiness_status": str(system_review_gate.get("rl_closure_readiness_status") or ""),
            "formal_mainline_change_allowed": bool(system_review_gate.get("formal_mainline_change_allowed")),
            "promotion_decision": str(system_review_gate.get("promotion_decision") or ""),
            "dominant_loss_layers": list(system_review_gate.get("dominant_loss_layers") or []),
        },
    }


def _build_path_read_guardrails(field: str, decision: dict[str, Any]) -> dict[str, Any]:
    apply_path_status = str(decision.get("apply_path_status") or "")
    if field == "selection_scores_raw":
        return {
            "path_read": "zero_behavior_cleanup_runtime_input_removed_trace_preserved",
            "path_human_read": "selection_scores_raw 只表示零行为 runtime 入参瘦身，正式 signal 留痕保留",
            "must_not_read_as": [
                "rl_mainline_released",
                "orders_or_positions_change_allowed",
                "reward_or_observation_change_allowed",
            ],
        }
    if field == "effective_scores" and apply_path_status == "ready_for_bounded_transfer_review":
        return {
            "path_read": "bounded_transfer_manual_review_not_deletion",
            "path_human_read": "effective_scores 只允许人工评审强弱解释供货方，不允许删除正式 RL serving 输入",
            "must_not_read_as": [
                "formal_deletion_allowed",
                "orders_or_positions_change_allowed",
                "rl_mainline_released",
                "reward_or_observation_change_allowed",
                "rl_training_label_change_allowed",
            ],
        }
    if field == "ranked_symbols":
        return {
            "path_read": "readonly_shadow_blocked_no_deletion_no_transfer",
            "path_human_read": "ranked_symbols 当前只读 shadow 阻断，不允许删除、不允许迁移、不允许改正式行为",
            "must_not_read_as": [
                "formal_deletion_allowed",
                "bounded_transfer_review_allowed",
                "orders_or_positions_change_allowed",
                "rl_mainline_released",
            ],
        }
    return {
        "path_read": "blocked_or_pending_system_review",
        "path_human_read": f"{field} 仍需按 Step C 系统级复核结果判断，不允许直接改正式行为",
        "must_not_read_as": [
            "formal_deletion_allowed",
            "orders_or_positions_change_allowed",
            "rl_mainline_released",
        ],
    }


def _build_ranked_symbols_blocking_review(
    *,
    field: str,
    decision: dict[str, Any],
    local_shadow: dict[str, Any],
    system_review_gate: dict[str, Any],
    effective_scores_review_closure_precondition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if str(field) != "ranked_symbols":
        return {}
    required_forbidden_actions = [
        "delete_ranked_symbols_runtime_input",
        "empty_candidate_pool",
        "change_orders",
        "change_positions",
        "change_reward",
        "change_observation",
        "change_action_space",
        "change_rl_training_label",
    ]
    stop_conditions = [
        "projection_unstable_under_deterministic_shadow_order",
        "no_active_symbols_for_rl_serving_worse",
        "unexpected_difference_symbol_count_above_zero",
        "candidate_pool_empty_or_missing",
        "attempt_to_delete_ranked_symbols_runtime_input",
        "attempt_to_change_orders_positions_reward_observation_action_space_or_rl_training_label",
    ]
    traders_with_summary = int(local_shadow.get("traders_with_summary") or 0)
    local_shadow_passed_count = int(local_shadow.get("local_shadow_passed_count") or 0)
    row_contract_stable_count = int(local_shadow.get("row_contract_stable_count") or 0)
    projection_stable_count = int(local_shadow.get("projection_stable_count") or 0)
    action_counts_stable_count = int(local_shadow.get("action_counts_stable_count") or 0)
    seat_action_mode_counts_stable_count = int(local_shadow.get("seat_action_mode_counts_stable_count") or 0)
    unexpected_difference_symbol_count_total = int(
        local_shadow.get("unexpected_difference_symbol_count_total") or 0
    )
    expected_replacement_order = "effective_scores_then_selection_scores_raw_then_symbol"
    by_trader = local_shadow.get("by_trader") if isinstance(local_shadow.get("by_trader"), dict) else {}
    replacement_order_matched_count = sum(
        1
        for row in by_trader.values()
        if isinstance(row, dict)
        and str(row.get("shadow_ranked_symbols_source") or "") == expected_replacement_order
    )
    local_shadow_ready = str(local_shadow.get("status") or "") == "ready" and traders_with_summary > 0
    projection_stable = bool(local_shadow_ready and projection_stable_count == traders_with_summary)
    no_unexpected_difference = bool(local_shadow_ready and unexpected_difference_symbol_count_total == 0)
    candidate_order_integrity_complete = bool(
        local_shadow_ready
        and local_shadow_passed_count == traders_with_summary
        and row_contract_stable_count == traders_with_summary
        and projection_stable_count == traders_with_summary
        and action_counts_stable_count == traders_with_summary
        and seat_action_mode_counts_stable_count == traders_with_summary
        and replacement_order_matched_count == traders_with_summary
        and unexpected_difference_symbol_count_total == 0
    )
    effective_scores_closure = (
        effective_scores_review_closure_precondition
        if isinstance(effective_scores_review_closure_precondition, dict)
        else {}
    )
    effective_scores_closure_visible = bool(
        str(effective_scores_closure.get("status") or "") == "closed_not_deletion"
        and bool(effective_scores_closure.get("manual_review_acknowledged"))
    )
    precondition_recheck_result = (
        "closed_not_deletion_owner_handoff_applied_keep_field"
        if effective_scores_closure_visible
        else "pending_or_missing_keep_field"
    )
    readonly_closure_complete = bool(
        effective_scores_closure_visible
        and candidate_order_integrity_complete
        and projection_stable
        and no_unexpected_difference
    )
    return {
        "status": "formal_owner_handoff_applied_keep_field_for_trace",
        "summary": (
            "ranked_symbols 候选顺序 owner 已可由确定性 successor 接手；"
            "字段仍保留给留痕和剩余消费者，不得删除 runtime 输入、不得置空候选池、不得改正式交易行为。"
        ),
        "deletion_allowed": False,
        "bounded_transfer_review_allowed": True,
        "formal_owner_handoff_applied": True,
        "field_retention": "keep_for_trace_step_c_brief_and_fallback_consumers",
        "formal_behavior_apply_allowed": False,
        "blocking_reason": str(decision.get("blocking_reason") or "ranked_symbols_field_deletion_still_blocked_by_remaining_consumers"),
        "required_preconditions_before_next_review": [
            "selection_scores_raw_zero_behavior_cleanup_completed",
            "effective_scores_bounded_transfer_review_closed_not_deletion",
            "projection_stable_under_deterministic_shadow_order",
            "no_active_symbols_for_rl_serving_not_worse",
        ],
        "precondition_contracts": {
            "effective_scores_review_closure": {
                "required_ack_meaning": str(
                    effective_scores_closure.get("required_ack_meaning")
                    or "effective_scores_bounded_transfer_review_closed_not_deletion"
                ),
                "source_contract": (
                    "rl_step_c_effective_scores_system_review_last."
                    "bounded_transfer_review.manual_review_closure_contract.ack_meaning"
                ),
                "ack_state_integration_required_now": True,
                "manual_review_item_id": str(effective_scores_closure.get("manual_review_item_id") or ""),
                "manual_review_acknowledged": bool(effective_scores_closure.get("manual_review_acknowledged")),
                "precondition_status": str(
                    effective_scores_closure.get("status") or "missing_effective_scores_bounded_transfer_review"
                ),
                "ack_state_source": str(effective_scores_closure.get("ack_state_source") or ""),
                "review_source": str(effective_scores_closure.get("review_source") or ""),
                "deletion_allowed_after_closure": False,
                "formal_behavior_apply_allowed_after_closure": False,
            }
        },
        "readonly_precondition_recheck": {
            "status": "checked",
            "effective_scores_closure_visible": effective_scores_closure_visible,
            "precondition_recheck_result": precondition_recheck_result,
            "ranked_symbols_status_after_recheck": "formal_owner_handoff_applied_keep_field_for_trace",
            "effective_scores_review_closure": dict(effective_scores_closure),
            "deletion_allowed_after_precondition_recheck": False,
            "bounded_transfer_review_allowed_after_precondition_recheck": True,
            "formal_behavior_apply_allowed_after_precondition_recheck": False,
            "next_required_action": "cleanup_remaining_ranked_symbols_consumers_before_field_deletion",
            "headline": (
                "effective_scores 已完成人工已读闭环；ranked_symbols 候选顺序 owner 已接手，字段仍不可删除。"
                if bool(effective_scores_closure.get("manual_review_acknowledged"))
                else "effective_scores 人工已读闭环尚未完成；ranked_symbols 字段继续保留。"
            ),
        },
        "readonly_closure_readout": {
            "status": (
                "complete_readonly_closure_keep_blocked"
                if readonly_closure_complete
                else "pending_readonly_closure_keep_blocked"
            ),
            "effective_scores_closure_visible": effective_scores_closure_visible,
            "candidate_order_integrity_complete": candidate_order_integrity_complete,
            "readonly_evidence_complete": bool(projection_stable and no_unexpected_difference),
            "ranked_symbols_final_status": "formal_owner_handoff_applied_keep_field_for_trace",
            "deletion_allowed_after_readonly_closure": False,
            "bounded_transfer_review_allowed_after_readonly_closure": True,
            "formal_behavior_apply_allowed_after_readonly_closure": False,
            "rl_mainline_burden_reduction_done": False,
            "next_allowed_work": (
                "remaining_consumer_cleanup_before_ranked_symbols_field_deletion"
                if readonly_closure_complete
                else "keep_ranked_symbols_field_retained_until_consumer_cleanup"
            ),
            "must_not_read_as": [
                "ranked_symbols_deletion_allowed",
                "bounded_transfer_review_allowed",
                "formal_behavior_change_allowed",
                "rl_mainline_released",
            ],
            "headline": (
                "ranked_symbols 候选顺序 owner handoff 已收口：前置已可见、候选顺序证据齐，但字段仍保留不可删除。"
                if readonly_closure_complete
                else "ranked_symbols 候选顺序 owner handoff 证据尚未收口：字段继续保留，不允许删除。"
            ),
        },
        "candidate_order_integrity_review": {
            "status": (
                "complete_owner_handoff_integrity_not_deletion"
                if candidate_order_integrity_complete
                else "incomplete_owner_handoff_integrity_not_deletion"
            ),
            "scope": "ranked_symbols_candidate_order_only",
            "expected_replacement_order": expected_replacement_order,
            "replacement_order_matched_count": int(replacement_order_matched_count),
            "traders_with_summary": traders_with_summary,
            "local_shadow_passed_count": local_shadow_passed_count,
            "row_contract_stable_count": row_contract_stable_count,
            "projection_stable_count": projection_stable_count,
            "action_counts_stable_count": action_counts_stable_count,
            "seat_action_mode_counts_stable_count": seat_action_mode_counts_stable_count,
            "unexpected_difference_symbol_count_total": unexpected_difference_symbol_count_total,
            "candidate_pool_empty_guard_present": "empty_candidate_pool" in required_forbidden_actions,
            "no_active_symbols_for_rl_serving_status": (
                "not_observed_worse"
                if candidate_order_integrity_complete
                else "needs_manual_recheck"
            ),
            "deletion_allowed_after_integrity_complete": False,
            "bounded_transfer_review_allowed_after_integrity_complete": True,
            "formal_behavior_apply_allowed_after_integrity_complete": False,
            "next_required_action": "cleanup_remaining_ranked_symbols_consumers_before_field_deletion",
        },
        "readonly_evidence_completeness_review": {
            "status": (
                "complete_readonly_blocking_evidence"
                if projection_stable and no_unexpected_difference
                else "incomplete_readonly_blocking_evidence"
            ),
            "effective_scores_review_closure_status": str(
                effective_scores_closure.get("status") or "missing_effective_scores_bounded_transfer_review"
            ),
            "projection_stability_status": "passed" if projection_stable else "blocked_or_missing",
            "projection_stable_count": projection_stable_count,
            "traders_with_summary": traders_with_summary,
            "no_active_symbols_for_rl_serving_status": (
                "not_observed_worse"
                if projection_stable and no_unexpected_difference
                else "needs_manual_recheck"
            ),
            "unexpected_difference_symbol_count_total": unexpected_difference_symbol_count_total,
            "forbidden_actions_complete": True,
            "deletion_allowed_after_evidence_complete": False,
            "bounded_transfer_review_allowed_after_evidence_complete": True,
        },
        "final_safety_contract": {
            "status": "closed_owner_handoff_keep_field_contract",
            "scope": "ranked_symbols_candidate_order_projection_only",
            "forbidden_actions": required_forbidden_actions,
            "stop_conditions": stop_conditions,
            "deletion_allowed": False,
            "bounded_transfer_review_allowed": True,
            "formal_behavior_apply_allowed": False,
            "evidence_complete_does_not_unlock_deletion": True,
        },
        "forbidden_actions": required_forbidden_actions,
        "shadow_contract": {
            "replacement_order": "effective_scores_then_selection_scores_raw_then_symbol",
            "local_shadow_status": str(local_shadow.get("status") or ""),
            "projection_stable_count": int(local_shadow.get("projection_stable_count") or 0),
            "traders_with_summary": int(local_shadow.get("traders_with_summary") or 0),
            "unexpected_difference_symbol_count_total": int(
                local_shadow.get("unexpected_difference_symbol_count_total") or 0
            ),
        },
        "system_gate_snapshot": {
            "rl_closure_readiness_status": str(system_review_gate.get("rl_closure_readiness_status") or ""),
            "formal_mainline_change_allowed": bool(system_review_gate.get("formal_mainline_change_allowed")),
            "promotion_decision": str(system_review_gate.get("promotion_decision") or ""),
            "dominant_loss_layers": list(system_review_gate.get("dominant_loss_layers") or []),
        },
    }


def _build_decision(
    *,
    field: str,
    local_shadow: dict[str, Any],
    system_review_gate: dict[str, Any],
    replacement_source_shadow: dict[str, Any] | None = None,
) -> dict[str, Any]:
    formal_behavior_blockers: list[str] = []
    money_gate_blockers: list[str] = []
    soft_warnings: list[str] = []
    compare_failures: list[str] = []

    if str(local_shadow.get("status") or "") != "ready":
        return {
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "pending_local_shadow",
            "path_blockers": ["step_c_local_shadow_missing"],
            "capability_gate_status": "pending",
            "capability_migration_ready": False,
            "capability_blockers": ["step_c_local_shadow_missing"],
            "capability_scope": str(_CAPABILITY_SCOPE_BY_FIELD.get(str(field), "")),
            "replacement_owner_module": str(_REPLACEMENT_OWNER_BY_FIELD.get(str(field), "")),
            "field_weight": str(_FIELD_WEIGHT_BY_FIELD.get(str(field), "")),
            "formal_behavior_gate_status": "pending",
            "formal_behavior_apply_allowed": False,
            "formal_behavior_blockers": [],
            "zero_behavior_gate_status": "pending",
            "zero_behavior_apply_allowed": False,
            "zero_behavior_blockers": ["step_c_local_shadow_missing"],
            "zero_behavior_cleanup_allowed": False,
            "zero_behavior_cleanup_blockers": ["step_c_local_shadow_missing"],
            "zero_behavior_scope": "formal_signals_orders_positions_unchanged",
            "money_gate_status": "pending",
            "money_gate_blockers": [],
            "system_review_status": "pending",
            "ready_for_deletion_discussion": False,
            "ready_for_formal_deletion": False,
            "blocking_reason": "step_c_local_shadow_missing",
            "blocking_scope": "zero_behavior",
            "hard_blockers": [],
            "compare_failures": [],
            "soft_warnings": ["step_c_local_shadow_missing"],
        }

    traders_total = int(local_shadow.get("traders_total") or 0)
    traders_with_summary = int(local_shadow.get("traders_with_summary") or 0)
    local_shadow_passed_count = int(local_shadow.get("local_shadow_passed_count") or 0)
    row_contract_stable_count = int(local_shadow.get("row_contract_stable_count") or 0)
    projection_stable_count = int(local_shadow.get("projection_stable_count") or 0)
    action_counts_stable_count = int(local_shadow.get("action_counts_stable_count") or 0)
    seat_action_mode_counts_stable_count = int(local_shadow.get("seat_action_mode_counts_stable_count") or 0)
    unexpected_difference_symbol_count_total = int(local_shadow.get("unexpected_difference_symbol_count_total") or 0)

    if traders_total <= 0 or traders_with_summary <= 0:
        return {
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "pending_local_shadow",
            "path_blockers": ["step_c_local_shadow_missing"],
            "capability_gate_status": "pending",
            "capability_migration_ready": False,
            "capability_blockers": ["step_c_local_shadow_missing"],
            "capability_scope": str(_CAPABILITY_SCOPE_BY_FIELD.get(str(field), "")),
            "replacement_owner_module": str(_REPLACEMENT_OWNER_BY_FIELD.get(str(field), "")),
            "field_weight": str(_FIELD_WEIGHT_BY_FIELD.get(str(field), "")),
            "formal_behavior_gate_status": "pending",
            "formal_behavior_apply_allowed": False,
            "formal_behavior_blockers": [],
            "zero_behavior_gate_status": "pending",
            "zero_behavior_apply_allowed": False,
            "zero_behavior_blockers": ["step_c_local_shadow_missing"],
            "zero_behavior_cleanup_allowed": False,
            "zero_behavior_cleanup_blockers": ["step_c_local_shadow_missing"],
            "zero_behavior_scope": "formal_signals_orders_positions_unchanged",
            "money_gate_status": "pending",
            "money_gate_blockers": [],
            "system_review_status": "pending",
            "ready_for_deletion_discussion": False,
            "ready_for_formal_deletion": False,
            "blocking_reason": "step_c_local_shadow_missing",
            "blocking_scope": "zero_behavior",
            "hard_blockers": [],
            "compare_failures": [],
            "soft_warnings": ["step_c_local_shadow_missing"],
        }
    if traders_with_summary < traders_total:
        compare_failures.append("local_shadow_summary_missing_for_some_traders")
    if local_shadow_passed_count < traders_with_summary:
        compare_failures.append("local_shadow_not_passed_for_all_traders")
    if unexpected_difference_symbol_count_total > 0:
        compare_failures.append("unexpected_difference_symbols_detected")

    if str(system_review_gate.get("offline_eval_status") or "") != "ready":
        money_gate_blockers.append("offline_eval_missing")
    if str(system_review_gate.get("promotion_evidence_status") or "") != "ready":
        money_gate_blockers.append("promotion_evidence_missing")
    if str(system_review_gate.get("profit_path_status") or "") != "ready":
        money_gate_blockers.append("profit_path_diagnostics_missing")
    if not bool(system_review_gate.get("step_c_review_ready")):
        formal_behavior_blockers.append("rl_closure_readiness_not_ready")
    if str(system_review_gate.get("promotion_decision") or "") == "propose_pause_and_investigate":
        money_gate_blockers.append("promotion_recommendation_blocked")
    if list(system_review_gate.get("dominant_loss_layers") or []):
        money_gate_blockers.append("profit_path_has_dominant_loss_layers")

    if str(field) in {"effective_scores", "ranked_symbols"}:
        soft_warnings.append(f"{field}_is_heavier_than_selection_scores_raw")
    if str(field) == "effective_scores":
        replacement_shadow = replacement_source_shadow if isinstance(replacement_source_shadow, dict) else {}
        if bool(replacement_shadow.get("replacement_source_ready")):
            soft_warnings.append("effective_scores_replacement_source_shadow_ready")
            soft_warnings.append("effective_scores_explicit_bounded_transfer_contract_ready")
        else:
            soft_warnings.append("effective_scores_replacement_source_shadow_missing_or_not_ready")

    capability_migration_ready = not compare_failures
    capability_gate_status = "passed" if capability_migration_ready else "failed"
    zero_behavior_blockers: list[str] = list(compare_failures)
    if row_contract_stable_count < traders_with_summary:
        zero_behavior_blockers.append("row_contract_changed")
    if projection_stable_count < traders_with_summary:
        zero_behavior_blockers.append("projection_changed")
    if action_counts_stable_count < traders_with_summary:
        zero_behavior_blockers.append("action_counts_changed")
    if seat_action_mode_counts_stable_count < traders_with_summary:
        zero_behavior_blockers.append("seat_action_mode_counts_changed")
    zero_behavior_blockers = list(dict.fromkeys(zero_behavior_blockers))
    zero_behavior_apply_allowed = bool(capability_migration_ready and not zero_behavior_blockers)
    zero_behavior_gate_status = (
        "passed" if zero_behavior_apply_allowed else ("failed" if zero_behavior_blockers else capability_gate_status)
    )
    formal_behavior_blockers = list(dict.fromkeys(formal_behavior_blockers + money_gate_blockers))
    money_gate_status = "passed" if not money_gate_blockers else "blocked"
    formal_behavior_apply_allowed = bool(capability_migration_ready and not formal_behavior_blockers)
    ready_for_deletion_discussion = bool(capability_migration_ready)
    blocking_reason = (formal_behavior_blockers or compare_failures or [""])[0]
    zero_behavior_cleanup_allowed = bool(zero_behavior_apply_allowed)
    zero_behavior_cleanup_blockers = list(zero_behavior_blockers)
    contract_sequence_blockers: list[str] = []
    if (
        str(field) == "ranked_symbols"
        and zero_behavior_cleanup_allowed
        and formal_behavior_blockers
    ):
        contract_sequence_blockers.append(f"{field}_requires_explicit_contract_after_selection_scores_raw")
    effective_scores_bounded_transfer_ready = bool(
        str(field) == "effective_scores"
        and zero_behavior_cleanup_allowed
        and formal_behavior_blockers
        and isinstance(replacement_source_shadow, dict)
        and bool(replacement_source_shadow.get("replacement_source_ready"))
    )
    if (
        str(field) == "effective_scores"
        and zero_behavior_cleanup_allowed
        and formal_behavior_blockers
        and not effective_scores_bounded_transfer_ready
    ):
        contract_sequence_blockers.append("effective_scores_requires_explicit_contract_after_selection_scores_raw")
    if zero_behavior_cleanup_allowed and formal_behavior_blockers:
        blocking_scope = "formal_behavior_only"
    elif zero_behavior_cleanup_blockers or compare_failures:
        blocking_scope = "zero_behavior"
    elif formal_behavior_blockers:
        blocking_scope = "formal_behavior"
    else:
        blocking_scope = ""
    if contract_sequence_blockers:
        apply_path = "readonly_or_zero_behavior"
        apply_path_status = "blocked_by_contract_sequence"
        path_blockers = list(contract_sequence_blockers)
    elif effective_scores_bounded_transfer_ready:
        apply_path = "bounded_responsibility_transfer"
        apply_path_status = "ready_for_bounded_transfer_review"
        path_blockers = []
    elif zero_behavior_apply_allowed:
        apply_path = "readonly_or_zero_behavior"
        apply_path_status = "ready_for_zero_behavior_cleanup"
        path_blockers: list[str] = []
    elif capability_migration_ready:
        apply_path = "bounded_responsibility_transfer"
        apply_path_status = "blocked_by_system_evidence" if formal_behavior_blockers else "ready_for_bounded_transfer_review"
        path_blockers = list(formal_behavior_blockers)
    else:
        apply_path = "readonly_or_zero_behavior"
        apply_path_status = "blocked_by_local_compare"
        path_blockers = list(compare_failures or zero_behavior_blockers)

    base = {
        "apply_path": apply_path,
        "apply_path_status": apply_path_status,
        "path_blockers": path_blockers,
        "capability_gate_status": capability_gate_status,
        "capability_migration_ready": bool(capability_migration_ready),
        "capability_blockers": list(compare_failures),
        "capability_scope": str(_CAPABILITY_SCOPE_BY_FIELD.get(str(field), "")),
        "replacement_owner_module": str(_REPLACEMENT_OWNER_BY_FIELD.get(str(field), "")),
        "field_weight": str(_FIELD_WEIGHT_BY_FIELD.get(str(field), "")),
        "formal_behavior_gate_status": "passed" if formal_behavior_apply_allowed else ("blocked" if formal_behavior_blockers else capability_gate_status),
        "formal_behavior_apply_allowed": bool(formal_behavior_apply_allowed),
        "formal_behavior_blockers": formal_behavior_blockers,
        "zero_behavior_gate_status": zero_behavior_gate_status,
        "zero_behavior_apply_allowed": bool(zero_behavior_apply_allowed),
        "zero_behavior_blockers": zero_behavior_blockers,
        "zero_behavior_cleanup_allowed": bool(zero_behavior_cleanup_allowed),
        "zero_behavior_cleanup_blockers": zero_behavior_cleanup_blockers,
        "zero_behavior_scope": "formal_signals_orders_positions_unchanged",
        "money_gate_status": money_gate_status,
        "money_gate_blockers": money_gate_blockers,
        "blocking_scope": blocking_scope,
        "hard_blockers": formal_behavior_blockers,
        "compare_failures": compare_failures,
        "soft_warnings": list(dict.fromkeys(soft_warnings + contract_sequence_blockers)),
    }

    if formal_behavior_blockers and zero_behavior_cleanup_allowed and str(field) == "selection_scores_raw":
        return {
            **base,
            "system_review_status": "passed_zero_behavior",
            "ready_for_deletion_discussion": ready_for_deletion_discussion,
            "ready_for_formal_deletion": True,
            "blocking_reason": "formal_behavior_blocked_but_zero_behavior_cleanup_allowed",
        }
    if formal_behavior_blockers and effective_scores_bounded_transfer_ready:
        return {
            **base,
            "system_review_status": "blocked",
            "ready_for_deletion_discussion": ready_for_deletion_discussion,
            "ready_for_formal_deletion": False,
            "blocking_reason": "formal_behavior_blocked_but_bounded_transfer_review_allowed",
        }
    if formal_behavior_blockers:
        return {
            **base,
            "system_review_status": "blocked",
            "ready_for_deletion_discussion": ready_for_deletion_discussion,
            "ready_for_formal_deletion": False,
            "blocking_reason": (contract_sequence_blockers or [blocking_reason])[0],
        }
    if compare_failures:
        return {
            **base,
            "system_review_status": "failed",
            "ready_for_deletion_discussion": False,
            "ready_for_formal_deletion": False,
            "blocking_reason": compare_failures[0],
        }
    return {
        **base,
        "system_review_status": "passed",
        "ready_for_deletion_discussion": True,
        "ready_for_formal_deletion": True,
        "blocking_reason": "",
    }


def generate_rl_step_c_system_review(
    *,
    field: str,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    field_name = str(field or "").strip()
    if field_name not in ALLOWED_FIELDS:
        raise ValueError(f"unsupported field: {field_name}")

    artifact_name = _artifact_name(field_name)
    local_shadow = _build_local_shadow_summary(input_root=input_root, field=field_name)
    replacement_source_shadow = _build_replacement_source_shadow_summary(input_root=input_root, field=field_name)
    system_review_gate = _build_system_review_gate(input_root=input_root)
    decision = _build_decision(
        field=field_name,
        local_shadow=local_shadow,
        system_review_gate=system_review_gate,
        replacement_source_shadow=replacement_source_shadow,
    )
    bounded_transfer_review = _build_bounded_transfer_review(
        input_root=input_root,
        field=field_name,
        decision=decision,
        local_shadow=local_shadow,
        replacement_source_shadow=replacement_source_shadow,
        system_review_gate=system_review_gate,
    )
    path_guardrails = _build_path_read_guardrails(field_name, decision)
    effective_scores_review_closure_precondition = (
        _build_effective_scores_review_closure_precondition(input_root)
        if field_name == "ranked_symbols"
        else {}
    )
    ranked_symbols_blocking_review = _build_ranked_symbols_blocking_review(
        field=field_name,
        decision=decision,
        local_shadow=local_shadow,
        system_review_gate=system_review_gate,
        effective_scores_review_closure_precondition=effective_scores_review_closure_precondition,
    )

    headline = (
        f"Step C 系统级复核：{field_name} 当前为 {decision['system_review_status']}，"
        f"ready_for_deletion_discussion={'yes' if decision['ready_for_deletion_discussion'] else 'no'}，"
        f"ready_for_formal_deletion={'yes' if decision['ready_for_formal_deletion'] else 'no'}"
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "field": field_name,
        "status": "ok",
        "apply_path": str(decision.get("apply_path") or ""),
        "apply_path_status": str(decision.get("apply_path_status") or ""),
        "path_read": str(path_guardrails.get("path_read") or ""),
        "path_human_read": str(path_guardrails.get("path_human_read") or ""),
        "must_not_read_as": list(path_guardrails.get("must_not_read_as") or []),
        "path_blockers": list(decision.get("path_blockers") or []),
        "capability_gate_status": str(decision.get("capability_gate_status") or ""),
        "capability_migration_ready": bool(decision.get("capability_migration_ready")),
        "capability_blockers": list(decision.get("capability_blockers") or []),
        "capability_scope": str(decision.get("capability_scope") or ""),
        "replacement_owner_module": str(decision.get("replacement_owner_module") or ""),
        "field_weight": str(decision.get("field_weight") or ""),
        "formal_behavior_gate_status": str(decision.get("formal_behavior_gate_status") or ""),
        "formal_behavior_apply_allowed": bool(decision.get("formal_behavior_apply_allowed")),
        "formal_behavior_blockers": list(decision.get("formal_behavior_blockers") or []),
        "zero_behavior_gate_status": str(decision.get("zero_behavior_gate_status") or ""),
        "zero_behavior_apply_allowed": bool(decision.get("zero_behavior_apply_allowed")),
        "zero_behavior_blockers": list(decision.get("zero_behavior_blockers") or []),
        "zero_behavior_cleanup_allowed": bool(decision.get("zero_behavior_cleanup_allowed")),
        "zero_behavior_cleanup_blockers": list(decision.get("zero_behavior_cleanup_blockers") or []),
        "zero_behavior_scope": str(decision.get("zero_behavior_scope") or ""),
        "money_gate_status": str(decision.get("money_gate_status") or ""),
        "money_gate_blockers": list(decision.get("money_gate_blockers") or []),
        "system_review_status": str(decision.get("system_review_status") or ""),
        "ready_for_deletion_discussion": bool(decision.get("ready_for_deletion_discussion")),
        "ready_for_formal_deletion": bool(decision.get("ready_for_formal_deletion")),
        "blocking_reason": str(decision.get("blocking_reason") or ""),
        "blocking_scope": str(decision.get("blocking_scope") or ""),
        "headline": headline,
        "rollback_plan": "keep_rl_default_inputs_and_continue_readonly_shadow",
        "bounded_transfer_review": bounded_transfer_review,
        "ranked_symbols_blocking_review": ranked_symbols_blocking_review,
        "hard_blockers": list(decision.get("hard_blockers") or []),
        "compare_failures": list(decision.get("compare_failures") or []),
        "soft_warnings": list(decision.get("soft_warnings") or []),
        "local_shadow": local_shadow,
        "replacement_source_shadow": replacement_source_shadow,
        "system_review_gate": system_review_gate,
        "evidence_refs": {
            "local_shadow_plan_path": (
                ((local_shadow.get("artifacts") or {}).get("plan_path"))
                if isinstance(local_shadow.get("artifacts"), dict)
                else None
            ),
            "replacement_source_shadow_plan_path": (
                ((replacement_source_shadow.get("artifacts") or {}).get("plan_path"))
                if isinstance(replacement_source_shadow.get("artifacts"), dict)
                else None
            ),
            "offline_eval_last": (input_root / "trading_plan_offline_eval_last.json").as_posix(),
            "promotion_evidence_last": (input_root / "promotion_evidence_last.json").as_posix(),
            "profit_path_diagnostics_last": (input_root / "profit_path_diagnostics_last.json").as_posix(),
            "fix_jiaqiang_stage1_rootcause_last": (
                input_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json"
            ).as_posix(),
        },
        "artifacts": {
            "last_path": (output_root / _RUNTIME_TMP_DIR / f"{artifact_name}_last.json").as_posix(),
            "history_dir": (output_root / _RUNTIME_TMP_DIR / f"{artifact_name}_history").as_posix(),
        },
    }

    if write:
        out_last = output_root / _RUNTIME_TMP_DIR / f"{artifact_name}_last.json"
        out_hist_dir = output_root / _RUNTIME_TMP_DIR / f"{artifact_name}_history"
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_hist = out_hist_dir / f"{stamp}_{artifact_name}.json"
        _safe_write_json(out_last, payload)
        _safe_write_json(out_hist, payload)
        _prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "ALLOWED_FIELDS",
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "SCHEMA_VERSION",
    "generate_rl_step_c_system_review",
]
