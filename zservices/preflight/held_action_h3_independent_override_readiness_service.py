"""
文件路径：zservices/preflight/held_action_h3_independent_override_readiness_service.py
文件名：held_action_h3_independent_override_readiness_service.py
文件职责：
- 生成 held_action_score `H3 independent_override` 只读准入研究卡；
- 固定 4 个 trader 一齐启用或一齐不启用的契约；
- 不改变正式持仓裁决、订单、Team Gate 正式权重或 RL 训练标签。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import get_held_action_rl_feedback_policy_contract


SCHEMA_VERSION = "held_action_h3_independent_override_readiness_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")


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
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _resolve_repo_path(*, input_root: Path, raw_path: str | Path | None) -> Path | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return path
    candidates = [input_root / path, input_root.parent / path, path]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _load_shadow_manifest(*, input_root: Path, training_summary: dict[str, Any]) -> tuple[dict[str, Any], str]:
    meta = (
        training_summary.get("resolved_shadow_metadata")
        if isinstance(training_summary.get("resolved_shadow_metadata"), dict)
        else {}
    )
    raw_path = (
        str(meta.get("held_action_shadow_artifact_path") or "").strip()
        or str(training_summary.get("artifact_manifest_path") or "").strip()
    )
    manifest_path = _resolve_repo_path(input_root=input_root, raw_path=raw_path)
    manifest = _try_read_json(manifest_path) if manifest_path is not None else None
    return (manifest if isinstance(manifest, dict) else {}, manifest_path.as_posix() if manifest_path is not None else "")


def _dict_str_map(raw: Any) -> dict[str, Any]:
    return {str(key): value for key, value in raw.items()} if isinstance(raw, dict) else {}


def _list_str(raw: Any) -> list[str]:
    return [str(item) for item in list(raw or []) if str(item).strip()]


def _feature_scope(feature_cols_by_trader: dict[str, list[str]]) -> tuple[list[str], dict[str, list[str]]]:
    ordered_lists = [feature_cols_by_trader.get(trader, []) for trader in TRADERS]
    non_empty = [cols for cols in ordered_lists if cols]
    if not non_empty:
        return [], {trader: [] for trader in TRADERS}
    shared_set = set(non_empty[0])
    for cols in non_empty[1:]:
        shared_set &= set(cols)
    first_order = non_empty[0]
    shared = [col for col in first_order if col in shared_set]
    independent = {
        trader: [col for col in feature_cols_by_trader.get(trader, []) if col not in shared_set]
        for trader in TRADERS
    }
    return shared, independent


def _promotion_capital_blocker(promotion: dict[str, Any]) -> str:
    recommendation = promotion.get("recommendation") if isinstance(promotion.get("recommendation"), dict) else {}
    profitability_gate = promotion.get("profitability_gate") if isinstance(promotion.get("profitability_gate"), dict) else {}
    if str(recommendation.get("decision") or "") == "propose_pause_and_investigate":
        return "promotion_recommendation_blocked"
    if bool(profitability_gate.get("blocks_formal_capital_action")):
        return "profitability_gate_blocks_formal_capital_action"
    return ""


def _build_trader_readiness(
    *,
    trader: str,
    h2_candidate_by_trader: dict[str, Any],
    h2_reason_by_trader: dict[str, Any],
    sample_count_by_trader: dict[str, Any],
    model_readiness_by_trader: dict[str, Any],
    feature_cols_by_trader: dict[str, list[str]],
    capital_blocker: str,
) -> dict[str, Any]:
    sample_count = int(sample_count_by_trader.get(trader) or 0)
    model_readiness = str(model_readiness_by_trader.get(trader) or "insufficient_samples")
    h2_candidate = bool(h2_candidate_by_trader.get(trader))
    feature_cols = list(feature_cols_by_trader.get(trader) or [])
    blockers: list[str] = []
    if sample_count <= 0:
        blockers.append("no_training_samples")
    if model_readiness != "trained":
        blockers.append("model_not_trained")
    if not feature_cols:
        blockers.append("feature_cols_missing")
    if not h2_candidate:
        reason = str(h2_reason_by_trader.get(trader) or "h2_same_direction_candidate_not_ready")
        blockers.append(reason if reason else "h2_same_direction_candidate_not_ready")
    blockers.append("h3_compare_not_ready")
    if capital_blocker:
        blockers.append(capital_blocker)
    deduped_blockers: list[str] = []
    for item in blockers:
        if item and item not in deduped_blockers:
            deduped_blockers.append(item)
    return {
        "trader_type": trader,
        "h3_candidate": False,
        "readiness_status": "blocked",
        "h2_candidate": h2_candidate,
        "model_readiness": model_readiness,
        "sample_count": sample_count,
        "feature_count": int(len(feature_cols)),
        "readiness_block_reasons": deduped_blockers,
        "primary_block_reason": deduped_blockers[0] if deduped_blockers else "",
    }


def build_h3_independent_override_readiness_summary(raw: dict[str, Any] | None) -> dict[str, Any]:
    payload = raw if isinstance(raw, dict) else {}
    by_trader_raw = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    by_trader: dict[str, Any] = {}
    for trader in TRADERS:
        item = by_trader_raw.get(trader) if isinstance(by_trader_raw.get(trader), dict) else {}
        by_trader[trader] = {
            "h3_candidate": bool(item.get("h3_candidate")),
            "readiness_status": str(item.get("readiness_status") or "missing"),
            "h2_candidate": bool(item.get("h2_candidate")),
            "model_readiness": str(item.get("model_readiness") or ""),
            "sample_count": int(item.get("sample_count") or 0),
            "feature_count": int(item.get("feature_count") or 0),
            "primary_block_reason": str(item.get("primary_block_reason") or ""),
            "readiness_block_reasons": [
                str(reason) for reason in list(item.get("readiness_block_reasons") or []) if str(reason)
            ],
        }
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    return {
        "status": str(payload.get("status") or "missing"),
        "current_stage": str(payload.get("current_stage") or ""),
        "apply_path": str(payload.get("apply_path") or ""),
        "rl_feedback_policy": str(payload.get("rl_feedback_policy") or ""),
        "default_rl_feedback_allowed": bool(payload.get("default_rl_feedback_allowed")),
        "global_h3_enable_allowed": bool(payload.get("global_h3_enable_allowed")),
        "formal_apply_allowed": bool(payload.get("formal_apply_allowed")),
        "behavior_changed": bool(payload.get("behavior_changed")),
        "formal_holding_decision_override": bool(payload.get("formal_holding_decision_override")),
        "all_trader_enable_policy": str(payload.get("all_trader_enable_policy") or ""),
        "headline": str(summary.get("headline") or ""),
        "ready_trader_count": int(summary.get("ready_trader_count") or 0),
        "blocked_trader_count": int(summary.get("blocked_trader_count") or 0),
        "global_blockers": [str(item) for item in list(payload.get("global_blockers") or []) if str(item)],
        "shared_feature_count": len(list(payload.get("shared_feature_cols") or [])),
        "feature_scope_mode": str(payload.get("feature_scope_mode") or ""),
        "by_trader": by_trader,
        "artifacts": dict(payload.get("artifacts") or {}) if isinstance(payload.get("artifacts"), dict) else {},
    }


def generate_held_action_h3_independent_override_readiness(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    generated_at = _utc_now_iso()
    held_evidence = _try_read_json(input_root / "tmp" / "held_action_formal_candidate_evidence_last.json") or {}
    training_summary = _try_read_json(input_root / "tmp" / "held_action_shadow_training_last.json") or {}
    promotion = _try_read_json(input_root / "promotion_evidence_last.json") or {}
    profit_path = _try_read_json(input_root / "profit_path_diagnostics_last.json") or {}
    manifest, manifest_path = _load_shadow_manifest(input_root=input_root, training_summary=training_summary)

    h2_candidate_by_trader = _dict_str_map(held_evidence.get("h2_candidate_by_trader"))
    h2_reason_by_trader = _dict_str_map(held_evidence.get("formal_disabled_with_reason_by_trader"))
    sample_stats = training_summary.get("sample_stats") if isinstance(training_summary.get("sample_stats"), dict) else {}
    sample_count_by_trader = _dict_str_map(
        manifest.get("sample_count_by_trader")
        if isinstance(manifest.get("sample_count_by_trader"), dict)
        else sample_stats.get("by_trader_counts")
    )
    model_readiness_by_trader = _dict_str_map(
        manifest.get("model_readiness_by_trader")
        if isinstance(manifest.get("model_readiness_by_trader"), dict)
        else training_summary.get("model_readiness_by_trader")
    )
    raw_features = manifest.get("feature_cols_by_trader") if isinstance(manifest.get("feature_cols_by_trader"), dict) else {}
    feature_cols_by_trader = {
        trader: _list_str(raw_features.get(trader))
        for trader in TRADERS
    }
    shared_feature_cols, independent_feature_cols_by_trader = _feature_scope(feature_cols_by_trader)
    capital_blocker = _promotion_capital_blocker(promotion)
    by_trader = {
        trader: _build_trader_readiness(
            trader=trader,
            h2_candidate_by_trader=h2_candidate_by_trader,
            h2_reason_by_trader=h2_reason_by_trader,
            sample_count_by_trader=sample_count_by_trader,
            model_readiness_by_trader=model_readiness_by_trader,
            feature_cols_by_trader=feature_cols_by_trader,
            capital_blocker=capital_blocker,
        )
        for trader in TRADERS
    }
    h3_candidate_by_trader = {trader: bool(item.get("h3_candidate")) for trader, item in by_trader.items()}
    readiness_block_reason_by_trader = {
        trader: list(item.get("readiness_block_reasons") or [])
        for trader, item in by_trader.items()
    }
    ready_traders = [trader for trader, item in by_trader.items() if bool(item.get("h3_candidate"))]
    blocked_traders = [trader for trader in TRADERS if trader not in ready_traders]
    global_blockers = [
        "formal_h3_disabled_by_contract",
        "h3_compare_not_ready",
        "not_all_traders_h3_candidate",
    ]
    if capital_blocker:
        global_blockers.append(capital_blocker)
    if not held_evidence:
        global_blockers.append("held_action_formal_candidate_evidence_missing")
    if not training_summary:
        global_blockers.append("held_action_shadow_training_summary_missing")
    if not manifest:
        global_blockers.append("held_action_shadow_manifest_missing")
    deduped_global_blockers: list[str] = []
    for item in global_blockers:
        if item not in deduped_global_blockers:
            deduped_global_blockers.append(item)
    rl_feedback_contract = get_held_action_rl_feedback_policy_contract()

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "status": "blocked_h3_frozen",
        "producer_task_type": "held_action_h3_independent_override_readiness_refresh",
        "current_stage": "h3_research_readiness",
        "apply_path": "capital_behavior_change",
        "rl_feedback_policy": str(rl_feedback_contract.get("policy_id") or ""),
        "default_rl_feedback_allowed": bool(rl_feedback_contract.get("default_rl_feedback_allowed")),
        "formal_rl_feedback_allowed": bool(rl_feedback_contract.get("formal_rl_feedback_allowed")),
        "allowed_rl_research_mode": str(rl_feedback_contract.get("allowed_research_mode") or ""),
        "forbidden_rl_feedback_surfaces": list(rl_feedback_contract.get("forbidden_surfaces") or []),
        "global_h3_enable_allowed": False,
        "formal_apply_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "all_trader_enable_policy": "all_or_none",
        "feature_scope_mode": "shared_held_factors_plus_trader_specific_features",
        "summary": {
            "headline": (
                "H3 independent_override 当前保持全局冻结：4 个 trader 必须一齐启用或一齐不启用；"
                f"ready={len(ready_traders)}/4，blocked={len(blocked_traders)}/4。"
            ),
            "ready_trader_count": int(len(ready_traders)),
            "blocked_trader_count": int(len(blocked_traders)),
            "ready_traders": ready_traders,
            "blocked_traders": blocked_traders,
            "primary_global_blocker": deduped_global_blockers[0] if deduped_global_blockers else "",
        },
        "global_blockers": deduped_global_blockers,
        "h3_candidate_by_trader": h3_candidate_by_trader,
        "readiness_block_reason_by_trader": readiness_block_reason_by_trader,
        "sample_count_by_trader": {
            trader: int(sample_count_by_trader.get(trader) or 0)
            for trader in TRADERS
        },
        "model_readiness_by_trader": {
            trader: str(model_readiness_by_trader.get(trader) or "")
            for trader in TRADERS
        },
        "h2_candidate_by_trader": {
            trader: bool(h2_candidate_by_trader.get(trader))
            for trader in TRADERS
        },
        "shared_feature_cols": shared_feature_cols,
        "feature_cols_by_trader": feature_cols_by_trader,
        "independent_feature_cols_by_trader": independent_feature_cols_by_trader,
        "allowed_override_scope": [],
        "forbidden_override_scope": [
            "formal_holding_decision",
            "order_generation",
            "target_position",
            "accounting_ledger",
            "team_gate_formal_weight",
            "rl_training_label",
            "rl_reward",
            "rl_observation",
            "rl_serving",
        ],
        "rollback_plan": "删除/忽略本只读 H3 readiness latest/history；正式交易链继续读取 H0-H2 既有产物。",
        "evidence_refs": {
            "held_action_formal_candidate_evidence": (
                (input_root / "tmp" / "held_action_formal_candidate_evidence_last.json").as_posix()
                if held_evidence
                else ""
            ),
            "held_action_shadow_training": (
                (input_root / "tmp" / "held_action_shadow_training_last.json").as_posix()
                if training_summary
                else ""
            ),
            "held_action_shadow_manifest": manifest_path if manifest else "",
            "promotion_evidence": (input_root / "promotion_evidence_last.json").as_posix() if promotion else "",
            "profit_path_diagnostics": (input_root / "profit_path_diagnostics_last.json").as_posix() if profit_path else "",
        },
        "by_trader": by_trader,
        "consumer_boundaries": {
            "allowed": ["formal_evidence_summary", "trading_plan_brief", "review_case_pack", "cloud_review", "manual diagnosis"],
            "forbidden": ["formal holding decision", "order generation", "Team Gate formal weight", "RL training label"],
        },
    }
    if write:
        last_path = output_root / "tmp" / "held_action_h3_independent_override_readiness_last.json"
        history_dir = output_root / "tmp" / "held_action_h3_independent_override_readiness_history"
        history_name = f"{generated_at.replace(':', '').replace('+', '_')}_held_action_h3_independent_override_readiness.json"
        payload["artifacts"] = {
            "last_path": last_path.as_posix(),
            "history_dir": history_dir.as_posix(),
        }
        _safe_write_json(last_path, payload)
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, int(history_keep))
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "SCHEMA_VERSION",
    "build_h3_independent_override_readiness_summary",
    "generate_held_action_h3_independent_override_readiness",
]
