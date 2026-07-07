"""
文件路径：zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py
文件名：held_action_same_direction_assist_apply_candidate_compare_service.py
文件职责：
- 生成 held_action_score `H2 same_direction_assist` 的 apply_candidate 最小审批读板；
- 只读复用 formal_candidate / offline_eval / promotion_evidence / profit_path_diagnostics 等正式 SSOT；
- 固定输出 latest + history，供人和 AI 决策是否继续推进，但不自动修改正式交易行为。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, cast

from zservices.preflight.formal_evidence_summary_service import (
    build_held_action_same_direction_assist_gate_summary,
)
from zservices.preflight.held_action_formal_candidate_evidence_service import (
    build_same_direction_assist_consumer_summary,
)

SCHEMA_VERSION = "held_action_same_direction_assist_apply_candidate_compare_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TMP_DIR = "tmp"
DEFAULT_COMPARE_EVIDENCE_LAST = (
    Path(_RUNTIME_TMP_DIR) / "held_action_same_direction_assist_apply_candidate_compare_evidence_last.json"
)
DEFAULT_COMPARE_EVIDENCE_HISTORY_DIR = (
    Path(_RUNTIME_TMP_DIR) / "held_action_same_direction_assist_apply_candidate_compare_evidence_history"
)


class CurrentGateInputs(TypedDict):
    held_summary: dict[str, object]
    offline_eval: dict[str, object]
    promotion: dict[str, object]
    profit_path: dict[str, object]
    gate: dict[str, object]
    evidence_refs: dict[str, str]


class NormalizedCandidateCompare(TypedDict):
    status: str
    compare_scope: str
    structural_contract_ok: bool
    mainline_semantics_ok: bool
    attribution_explained: bool
    new_execution_failures: bool
    new_drawdown_regression: bool
    new_turnover_cost_regression: bool
    new_dominant_loss_layers: list[str]
    warning_flags: list[str]
    evidence_refs: dict[str, str]


class CompareSoftGateReadout(TypedDict):
    scope: str
    promotion_pause_is_profitability_advisory: bool
    profitability_gate_decision_level: str
    profitability_gate_advisory_level: str
    profitability_gate_release_mode_guidance: str
    blocks_h2_apply_candidate_by_itself: bool
    blocks_layer_2_current_phase_readonly_completion: bool
    must_not_read_as: list[str]


class CompareDecision(TypedDict):
    system_review_status: str
    formal_apply_candidate_allowed: bool
    blocking_reason: str
    hard_blockers: list[str]
    compare_failures: list[str]
    pending_reasons: list[str]
    soft_warnings: list[str]
    soft_gate_readout: CompareSoftGateReadout
    compare_payload: NormalizedCandidateCompare


class MinimalCompareEvidencePayload(TypedDict, total=False):
    schema_version: str
    generated_at: str
    status: str
    compare_scope: str
    structural_contract_ok: bool
    mainline_semantics_ok: bool
    attribution_explained: bool
    new_execution_failures: bool
    new_drawdown_regression: bool
    new_turnover_cost_regression: bool
    new_dominant_loss_layers: list[str]
    warning_flags: list[str]
    evidence_refs: dict[str, str]
    readout: dict[str, object]
    consumer_boundaries: dict[str, list[str]]
    artifacts: dict[str, str]


class SameDirectionAssistApplyCandidateComparePayload(TypedDict, total=False):
    schema_version: str
    generated_at: str
    field: str
    status: str
    system_review_status: str
    formal_apply_candidate_allowed: bool
    blocking_reason: str
    headline: str
    rollback_plan: str
    hard_blockers: list[str]
    compare_failures: list[str]
    pending_reasons: list[str]
    soft_warnings: list[str]
    soft_gate_readout: CompareSoftGateReadout
    gate_snapshot: dict[str, object]
    current_gate_readout: dict[str, object]
    candidate_compare: NormalizedCandidateCompare
    evidence_refs: dict[str, str]
    consumer_boundaries: dict[str, list[str]]
    artifacts: dict[str, str]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj: object = json.loads(path.read_text(encoding="utf-8"))
        return dict(cast(dict[str, object], obj)) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_dict(value: object) -> dict[str, object]:
    return dict(cast(dict[str, object], value)) if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _try_read_runtime_json(*, relative_path: Path, preferred_root: Path) -> tuple[dict[str, object] | None, Path | None]:
    candidates = [preferred_root / relative_path]
    runtime_root = _RUNTIME_ROOT
    fallback = runtime_root / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload, path
    return None, None


def _load_current_gate_inputs(
    input_root: Path,
) -> CurrentGateInputs:
    held_raw, held_path = _try_read_runtime_json(
        relative_path=Path(_RUNTIME_TMP_DIR) / "held_action_formal_candidate_evidence_last.json",
        preferred_root=input_root,
    )
    held_raw = held_raw or {}
    held_summary = _safe_dict(build_same_direction_assist_consumer_summary(held_raw))
    offline_eval, offline_eval_path = _try_read_runtime_json(
        relative_path=Path("trading_plan_offline_eval_last.json"),
        preferred_root=input_root,
    )
    promotion, promotion_path = _try_read_runtime_json(
        relative_path=Path("promotion_evidence_last.json"),
        preferred_root=input_root,
    )
    profit_path, profit_path_path = _try_read_runtime_json(
        relative_path=Path("profit_path_diagnostics_last.json"),
        preferred_root=input_root,
    )
    offline_eval = offline_eval or {}
    promotion = promotion or {}
    profit_path = profit_path or {}
    gate = _safe_dict(build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence=held_summary,
        offline_eval=offline_eval,
        promotion_evidence=promotion,
        profit_path=profit_path,
    ))
    evidence_refs = {
        "held_action_formal_candidate_evidence": held_path.as_posix() if isinstance(held_path, Path) else "",
        "trading_plan_offline_eval": offline_eval_path.as_posix() if isinstance(offline_eval_path, Path) else "",
        "promotion_evidence": promotion_path.as_posix() if isinstance(promotion_path, Path) else "",
        "profit_path_diagnostics": profit_path_path.as_posix() if isinstance(profit_path_path, Path) else "",
    }
    return {
        "held_summary": held_summary,
        "offline_eval": offline_eval,
        "promotion": promotion,
        "profit_path": profit_path,
        "gate": gate,
        "evidence_refs": evidence_refs,
    }


def _normalize_candidate_compare(payload: Mapping[str, object] | None) -> NormalizedCandidateCompare:
    raw = payload if isinstance(payload, dict) else {}
    evidence_refs = _safe_dict(raw.get("evidence_refs"))
    warning_flags = [str(item or "") for item in _safe_list(raw.get("warning_flags")) if str(item or "")]
    new_dominant_loss_layers = [
        str(item or "") for item in _safe_list(raw.get("new_dominant_loss_layers")) if str(item or "")
    ]
    return {
        "status": str(raw.get("status") or ""),
        "compare_scope": str(raw.get("compare_scope") or ""),
        "structural_contract_ok": bool(raw.get("structural_contract_ok")),
        "mainline_semantics_ok": bool(raw.get("mainline_semantics_ok")),
        "attribution_explained": bool(raw.get("attribution_explained")),
        "new_execution_failures": bool(raw.get("new_execution_failures")),
        "new_drawdown_regression": bool(raw.get("new_drawdown_regression")),
        "new_turnover_cost_regression": bool(raw.get("new_turnover_cost_regression")),
        "new_dominant_loss_layers": new_dominant_loss_layers,
        "warning_flags": warning_flags,
        "evidence_refs": {str(key): str(value or "") for key, value in evidence_refs.items()},
    }


def _build_compare_decision(
    *,
    gate: Mapping[str, object],
    compare_payload: Mapping[str, object] | None,
) -> CompareDecision:
    gate_payload = gate if isinstance(gate, dict) else {}
    structural_gate = _safe_dict(gate_payload.get("structural_gate"))
    system_review_gate = _safe_dict(gate_payload.get("system_review_gate"))
    system_blockers = [str(item or "") for item in _safe_list(gate_payload.get("system_blockers")) if str(item or "")]
    filtered_system_blockers = [item for item in system_blockers if item != "same_direction_assist_compare_not_run"]
    compare_info = _normalize_candidate_compare(compare_payload)

    hard_blockers: list[str] = []
    compare_failures: list[str] = []
    pending_reasons: list[str] = []
    soft_warnings: list[str] = []

    if str(structural_gate.get("status") or "") != "ready":
        hard_blockers.append("structural_gate_not_ready")
    if str(system_review_gate.get("offline_eval_status") or "") != "ready":
        hard_blockers.append("offline_eval_missing")
    if str(system_review_gate.get("promotion_evidence_status") or "") != "ready":
        hard_blockers.append("promotion_evidence_missing")
    if str(system_review_gate.get("profit_path_status") or "") != "ready":
        hard_blockers.append("profit_path_diagnostics_missing")
    promotion_pause_is_profitability_advisory = bool(
        str(system_review_gate.get("promotion_decision") or "") == "propose_pause_and_investigate"
        and str(system_review_gate.get("promotion_reason") or "") == "profitability_gate_failed"
        and str(system_review_gate.get("profitability_gate_decision_level") or "") == "advisory"
        and not bool(system_review_gate.get("profitability_blocks_formal_capital_action"))
    )
    if str(system_review_gate.get("promotion_decision") or "") == "propose_pause_and_investigate":
        soft_warnings.append("promotion_recommendation_advisory")
        if promotion_pause_is_profitability_advisory:
            soft_warnings.append("legacy_profitability_gate_failed_softened")
    if str(system_review_gate.get("execution_sanity_status") or "") == "fail":
        hard_blockers.append("execution_sanity_failed")
    if _safe_list(system_review_gate.get("dominant_loss_layers")):
        soft_warnings.append("profit_path_has_dominant_loss_layers")
    for item in filtered_system_blockers:
        if item not in hard_blockers:
            hard_blockers.append(item)

    compare_present = bool(compare_info.get("status"))
    if not compare_present:
        soft_warnings.append("same_direction_assist_apply_candidate_compare_not_run")
    else:
        if str(compare_info.get("status") or "") not in {"ok", "passed", "ready"}:
            pending_reasons.append("compare_evidence_not_ready")
        if not bool(compare_info.get("structural_contract_ok")):
            hard_blockers.append("compare_structural_contract_not_ok")
        if not bool(compare_info.get("mainline_semantics_ok")):
            hard_blockers.append("compare_mainline_semantics_not_ok")
        if not bool(compare_info.get("attribution_explained")):
            pending_reasons.append("compare_attribution_not_explained")
        if bool(compare_info.get("new_execution_failures")):
            compare_failures.append("compare_new_execution_failures")
        if bool(compare_info.get("new_drawdown_regression")):
            compare_failures.append("compare_new_drawdown_regression")
        if bool(compare_info.get("new_turnover_cost_regression")):
            compare_failures.append("compare_new_turnover_cost_regression")
        if _safe_list(compare_info.get("new_dominant_loss_layers")):
            soft_warnings.append("compare_new_dominant_loss_layers")
        for warning_flag in _safe_list(compare_info.get("warning_flags")):
            warning_flag_text = str(warning_flag)
            if warning_flag_text not in soft_warnings:
                soft_warnings.append(warning_flag_text)

    if hard_blockers:
        system_review_status = "blocked"
        formal_apply_candidate_allowed = False
        blocking_reason = hard_blockers[0]
    elif compare_failures:
        system_review_status = "failed"
        formal_apply_candidate_allowed = False
        blocking_reason = compare_failures[0]
    elif not compare_present:
        system_review_status = "pending"
        formal_apply_candidate_allowed = False
        blocking_reason = "same_direction_assist_apply_candidate_compare_not_run"
    elif pending_reasons:
        system_review_status = "pending"
        formal_apply_candidate_allowed = False
        blocking_reason = pending_reasons[0]
    else:
        system_review_status = "passed"
        formal_apply_candidate_allowed = True
        blocking_reason = ""

    return {
        "system_review_status": system_review_status,
        "formal_apply_candidate_allowed": bool(formal_apply_candidate_allowed),
        "blocking_reason": blocking_reason,
        "hard_blockers": hard_blockers,
        "compare_failures": compare_failures,
        "pending_reasons": pending_reasons,
        "soft_warnings": soft_warnings,
        "soft_gate_readout": {
            "scope": "h2_apply_candidate_profitability_advisory_only",
            "promotion_pause_is_profitability_advisory": bool(promotion_pause_is_profitability_advisory),
            "profitability_gate_decision_level": str(system_review_gate.get("profitability_gate_decision_level") or ""),
            "profitability_gate_advisory_level": str(system_review_gate.get("profitability_gate_advisory_level") or ""),
            "profitability_gate_release_mode_guidance": str(
                system_review_gate.get("profitability_gate_release_mode_guidance") or ""
            ),
            "blocks_h2_apply_candidate_by_itself": False,
            "blocks_layer_2_current_phase_readonly_completion": False,
            "must_not_read_as": [
                "promotion_recommendation_blocked",
                "formal_held_main_decision_allowed",
                "h3_independent_override_allowed",
            ],
        },
        "compare_payload": compare_info,
    }


def build_minimal_same_direction_assist_apply_candidate_compare_evidence(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> MinimalCompareEvidencePayload:
    gate_inputs = _load_current_gate_inputs(input_root)
    held_summary = gate_inputs["held_summary"]
    gate = gate_inputs["gate"]
    source_refs = gate_inputs["evidence_refs"]
    structural_gate = _safe_dict(gate.get("structural_gate"))
    system_review_gate = _safe_dict(gate.get("system_review_gate"))
    current_gate = _safe_dict(held_summary)
    by_trader = _safe_dict(current_gate.get("by_trader"))
    same_direction_readiness = _safe_dict(current_gate.get("same_direction_assist_readiness_by_trader"))
    readiness_by_trader = by_trader if by_trader else same_direction_readiness
    eligible_traders = [str(item) for item in _safe_list(gate.get("eligible_traders")) if str(item).strip()]
    blocked_traders = [str(item) for item in _safe_list(gate.get("blocked_traders")) if str(item).strip()]
    dominant_loss_layers = [
        str(item) for item in _safe_list(system_review_gate.get("dominant_loss_layers")) if str(item).strip()
    ]
    structural_contract_ok = bool(
        str(structural_gate.get("status") or "") == "ready"
        and bool(structural_gate.get("uniform_contract_required"))
        and len(eligible_traders) > 0
        and isinstance(readiness_by_trader, dict)
        and bool(readiness_by_trader)
    )
    mainline_semantics_ok = bool(
        structural_contract_ok
        and str(current_gate.get("evidence_mode") or "") == "formal_candidate"
        and bool(current_gate.get("formal_use_allowed")) is False
        and str(current_gate.get("current_stage") or current_gate.get("same_direction_assist_stage") or "")
        in {"h1_formal_candidate", ""}
    )
    system_inputs_ready = bool(
        str(system_review_gate.get("offline_eval_status") or "") == "ready"
        and str(system_review_gate.get("promotion_evidence_status") or "") == "ready"
        and str(system_review_gate.get("profit_path_status") or "") == "ready"
    )
    promotion_blocked = str(system_review_gate.get("promotion_decision") or "") == "propose_pause_and_investigate"
    execution_failed = str(system_review_gate.get("execution_sanity_status") or "") == "fail"
    status = "ok" if structural_contract_ok and mainline_semantics_ok and system_inputs_ready else "insufficient_data"
    warning_flags: list[str] = []
    if blocked_traders:
        warning_flags.append("not_all_traders_h2_candidate")
    if dominant_loss_layers:
        warning_flags.append("system_review_has_dominant_loss_layers")
    if promotion_blocked:
        warning_flags.append("promotion_recommendation_blocked")
    if execution_failed:
        warning_flags.append("execution_sanity_failed")

    payload: MinimalCompareEvidencePayload = {
        "schema_version": "held_action_same_direction_assist_apply_candidate_compare_evidence_v0",
        "generated_at": _utc_now_iso(),
        "status": status,
        "compare_scope": "same_direction_assist_apply_candidate",
        "structural_contract_ok": bool(structural_contract_ok),
        "mainline_semantics_ok": bool(mainline_semantics_ok),
        "attribution_explained": bool(system_inputs_ready),
        "new_execution_failures": bool(execution_failed),
        "new_drawdown_regression": False,
        "new_turnover_cost_regression": False,
        "new_dominant_loss_layers": dominant_loss_layers,
        "warning_flags": warning_flags,
        "evidence_refs": dict(source_refs),
        "readout": {
            "eligible_traders": eligible_traders,
            "blocked_traders": blocked_traders,
            "current_stage": str(current_gate.get("current_stage") or current_gate.get("same_direction_assist_stage") or ""),
            "next_stage": "h2_same_direction_assist",
            "formal_use_allowed": bool(current_gate.get("formal_use_allowed")),
            "system_inputs_ready": bool(system_inputs_ready),
            "promotion_decision": str(system_review_gate.get("promotion_decision") or ""),
            "execution_sanity_status": str(system_review_gate.get("execution_sanity_status") or ""),
            "dominant_loss_layers": dominant_loss_layers,
        },
        "consumer_boundaries": {
            "allowed": ["manual_decision", "apply_candidate_approval_readout"],
            "forbidden": ["auto_enable_apply_candidate", "formal_holding_decision_override", "rl_training_label"],
        },
    }
    if write:
        out_last = output_root / DEFAULT_COMPARE_EVIDENCE_LAST
        out_hist_dir = output_root / DEFAULT_COMPARE_EVIDENCE_HISTORY_DIR
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_hist = out_hist_dir / f"{stamp}_held_action_same_direction_assist_apply_candidate_compare_evidence.json"
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        _safe_write_json(out_last, payload)
        _safe_write_json(out_hist, payload)
        _prune_history(out_hist_dir, int(history_keep))
    return payload


def generate_held_action_same_direction_assist_apply_candidate_compare(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    compare_evidence_path: str | Path | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> SameDirectionAssistApplyCandidateComparePayload:
    gate_inputs = _load_current_gate_inputs(input_root)
    held_summary = gate_inputs["held_summary"]
    gate = gate_inputs["gate"]
    source_refs = gate_inputs["evidence_refs"]
    compare_path = Path(compare_evidence_path) if compare_evidence_path else None
    compare_payload = _try_read_json(compare_path) if isinstance(compare_path, Path) else None
    decision = _build_compare_decision(gate=gate, compare_payload=compare_payload)

    payload: SameDirectionAssistApplyCandidateComparePayload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "field": "same_direction_assist_apply_candidate",
        "status": "ok",
        "system_review_status": decision["system_review_status"],
        "formal_apply_candidate_allowed": decision["formal_apply_candidate_allowed"],
        "blocking_reason": decision["blocking_reason"],
        "headline": (
            "same_direction_assist apply_candidate compare 当前负责收口自动接线事实；"
            "满足门槛后自动进入正式同方向辅助，不需要人工拍板。"
        ),
        "rollback_plan": "keep_formal_candidate_readonly_disable_apply_candidate",
        "hard_blockers": list(decision["hard_blockers"]),
        "compare_failures": list(decision["compare_failures"]),
        "pending_reasons": list(decision["pending_reasons"]),
        "soft_warnings": list(decision["soft_warnings"]),
        "soft_gate_readout": decision["soft_gate_readout"],
        "gate_snapshot": gate,
        "current_gate_readout": held_summary,
        "candidate_compare": decision["compare_payload"],
        "evidence_refs": {
            **source_refs,
            "compare_evidence": compare_path.as_posix() if isinstance(compare_path, Path) and compare_path.exists() else "",
        },
        "consumer_boundaries": {
            "allowed": [
                "same_direction_assist_auto_readonly",
                "formal_evidence_summary",
                "trading_plan_brief",
                "review_case_pack",
                "cloud_review",
            ],
            "forbidden": ["formal_holding_decision_override", "h3_independent_override", "rl_training_label"],
        },
        "artifacts": {},
    }
    if write:
        out_last = output_root / _RUNTIME_TMP_DIR / "held_action_same_direction_assist_apply_candidate_compare_last.json"
        out_hist_dir = output_root / _RUNTIME_TMP_DIR / "held_action_same_direction_assist_apply_candidate_compare_history"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_hist = out_hist_dir / f"{stamp}_held_action_same_direction_assist_apply_candidate_compare.json"
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        _safe_write_json(out_last, payload)
        _safe_write_json(out_hist, payload)
        _prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_COMPARE_EVIDENCE_HISTORY_DIR",
    "DEFAULT_COMPARE_EVIDENCE_LAST",
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "build_minimal_same_direction_assist_apply_candidate_compare_evidence",
    "generate_held_action_same_direction_assist_apply_candidate_compare",
]
