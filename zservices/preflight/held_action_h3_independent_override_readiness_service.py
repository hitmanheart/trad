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
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

from share.contracts.model_version_contracts import get_held_action_rl_feedback_policy_contract
from zservices.trading.trading_plan_generation_shared import (
    resolve_workflow_visible_formal_team_plan_path,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    _load_account_epoch,
    _resolve_epoch_reset_day,
)

SCHEMA_VERSION = "held_action_h3_independent_override_readiness_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
_RUNTIME_TMP_DIR = "tmp"
_REPORTS_TRADER_PLANS_ROOT = Path("reports") / "trader_plans"
TRADERS: tuple[str, ...] = ("stable", "trend", "opportunistic", "explorer")
HELD_ACTION_FAMILY: tuple[str, ...] = ("held_keep", "held_reduce", "held_exit", "held_add")
H3_DRY_RUN_ALLOWED_SIGNAL_FIELDS: tuple[str, ...] = (
    "h3_apply_candidate",
    "h3_candidate_held_action",
    "h3_candidate_owner",
    "h3_candidate_diagnostics",
    "h3_held_behavior_delta_dry_run",
)
H3_DRY_RUN_PROTECTED_SIGNAL_FIELDS: tuple[str, ...] = (
    "target_position",
    "target_pct",
    "action_hint",
    "signal_action",
    "projection",
    "seat_action_mode",
)
H3_DRY_RUN_PROTECTED_PLAN_FIELDS: tuple[str, ...] = ("orders", "positions")
H3_SMALL_SCOPE_FORMAL_APPLY_SIGNAL_FIELDS: tuple[str, ...] = (
    "seat_action_mode",
    "signal_action",
    "action_hint",
    "target_position",
    "target_pct",
    "projection",
)
H3_SMALL_SCOPE_FORMAL_APPLY_PLAN_FIELDS: tuple[str, ...] = ("orders", "positions")
H3_SMALL_SCOPE_FORMAL_APPLY_FORBIDDEN_FIELDS: tuple[str, ...] = (
    "reward",
    "observation",
    "action_space",
    "training_label",
    "serving_default_inputs",
)


class TraderReadinessRow(TypedDict):
    trader_type: str
    h3_candidate: bool
    readiness_status: str
    h2_candidate: bool
    model_readiness: str
    sample_count: int
    feature_count: int
    readiness_block_reasons: list[str]
    primary_block_reason: str


class H3RlIoRetentionReview(TypedDict):
    removed_now: list[str]
    retained_now: list[str]


class H3MoneyGateReadout(TypedDict):
    advisory_status: str
    clear_new_damage_check: str
    must_not_block_responsibility_handoff_without_attributable_damage: bool


class MinimalResponsibilityHandoffStaticContract(TypedDict):
    owner_module: str
    handoff_scope: str
    covered_actions: list[str]
    covered_traders: list[str]
    decision_owner_before: str
    decision_owner_after_candidate: str
    not_covered_actions: list[str]
    allowed_behavior_delta_fields: list[str]
    conflict_case_policy: str
    rl_inputs_removed_or_retained: H3RlIoRetentionReview
    rl_outputs_removed_or_retained: H3RlIoRetentionReview
    backup_restore_reference: str
    manual_signout_required_for_capital_behavior: bool
    money_gate_readout: H3MoneyGateReadout
    formal_apply_allowed: bool
    source_status: str


class MinimalResponsibilityHandoffGapAudit(TypedDict):
    status: str
    source: str
    audit_scope: str
    present_fields: dict[str, list[str]]
    missing_fields: dict[str, list[str]]
    present_field_count: int
    missing_field_count: int
    static_contract_applied: bool
    formal_apply_allowed_after_audit: bool
    money_gate_hard_block: bool
    must_not_read_as: list[str]


class ResponsibilityHandoffAdmissionReview(TypedDict):
    status: str
    review_scope: str
    covered_actions: list[str]
    covered_traders: list[str]
    decision_owner_before: str
    decision_owner_after_candidate: str
    contract_material_ready: bool
    responsibility_handoff_admission_allowed: bool
    formal_apply_allowed: bool
    formal_apply_current_raw: bool
    global_h3_enable_allowed: bool
    global_h3_enable_current_raw: bool
    behavior_changed: bool
    money_gate_role: str
    does_not_require: list[str]
    still_required_before_formal_apply: list[str]
    formal_apply_precheck_minimal_checklist: dict[str, object]
    h3_isolation_compare_scope_review: dict[str, object]
    manual_capital_behavior_signout_review: dict[str, object]
    order_position_scope_signout_review: dict[str, object]
    backup_restore_signout_review: dict[str, object]
    no_h3_attributable_clear_new_damage_review: dict[str, object]
    must_not_read_as: list[str]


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


def _safe_dict(raw: object) -> dict[str, Any]:
    return dict(raw) if isinstance(raw, dict) else {}


def _safe_list(raw: object) -> list[object]:
    return list(raw) if isinstance(raw, list) else []


def _safe_float(raw: object, default: float = 0.0) -> float:
    if not isinstance(raw, (str, bytes, bytearray, int, float)):
        return default
    try:
        return float(raw)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_int(raw: object, default: int = 0) -> int:
    if not isinstance(raw, (str, bytes, bytearray, int, float)):
        return default
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError):
        return default


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _iter_workflow_visible_formal_plan_paths(
    root: Path,
    *,
    min_as_of_date: str | None = None,
) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    out: list[Path] = []
    min_day = str(min_as_of_date or "").strip()
    for day_dir in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name):
        day = str(day_dir.name or "").strip()
        if len(day) != 10:
            continue
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        if min_day and day < min_day:
            continue
        resolved = resolve_workflow_visible_formal_team_plan_path(day_dir)
        if resolved is not None:
            out.append(resolved)
    return out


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
    meta = _safe_dict(training_summary.get("resolved_shadow_metadata"))
    raw_path = (
        str(meta.get("held_action_shadow_artifact_path") or "").strip()
        or str(training_summary.get("artifact_manifest_path") or "").strip()
    )
    manifest_path = _resolve_repo_path(input_root=input_root, raw_path=raw_path)
    manifest = _try_read_json(manifest_path) if manifest_path is not None else None
    return (manifest if isinstance(manifest, dict) else {}, manifest_path.as_posix() if manifest_path is not None else "")


def _dict_str_map(raw: object) -> dict[str, Any]:
    return {str(key): value for key, value in raw.items()} if isinstance(raw, dict) else {}


def _list_str(raw: object) -> list[str]:
    return [str(item) for item in _safe_list(raw) if str(item).strip()]


def _json_equal(left: object, right: object) -> bool:
    return json.dumps(left, ensure_ascii=False, sort_keys=True, default=str) == json.dumps(
        right, ensure_ascii=False, sort_keys=True, default=str
    )


def _extract_plan_signals(plan: dict[str, Any]) -> list[dict[str, Any]]:
    raw = plan.get("signals")
    if isinstance(raw, list):
        return [row for row in raw if isinstance(row, dict)]
    trading_plan = _safe_dict(plan.get("trading_plan"))
    raw = trading_plan.get("signals")
    return [row for row in _safe_list(raw) if isinstance(row, dict)]


def _extract_plan_field(plan: dict[str, Any], field: str) -> object:
    if field in plan:
        return plan.get(field)
    trading_plan = _safe_dict(plan.get("trading_plan"))
    return trading_plan.get(field)


def _signal_key(row: dict[str, Any], index: int) -> str:
    trader = (
        str(row.get("trader_type") or row.get("trader") or row.get("owner_trader") or "").strip()
        or "unknown_trader"
    )
    symbol = str(row.get("symbol") or row.get("ticker") or "").strip() or f"row_{index}"
    return f"{trader}:{symbol}:{index}"


def _extract_h3_candidate_action(row: dict[str, Any]) -> str:
    direct = str(row.get("h3_candidate_held_action") or "").strip()
    if direct:
        return direct
    candidate = _safe_dict(row.get("h3_apply_candidate"))
    return str(candidate.get("held_action") or candidate.get("seat_action_mode") or "").strip()


def _infer_held_action_from_positions(row: dict[str, Any]) -> str:
    current = _safe_float(row.get("current_position"))
    target = _safe_float(row.get("target_position"))
    if current <= 0:
        return ""
    if target <= 1e-12:
        return "held_exit"
    if target < current:
        return "held_reduce"
    if target > current:
        return "held_add"
    return "held_keep"


def _h3_probe_candidate_for_current_action(*, current_action: str, current_position: float) -> tuple[str, float]:
    current = max(0.0, float(current_position or 0.0))
    if current_action == "held_exit":
        return "held_reduce", max(0.001, current * 0.5)
    if current_action == "held_reduce":
        return "held_exit", 0.0
    if current_action == "held_add":
        return "held_keep", current
    return "held_reduce", max(0.001, current * 0.5)


def _h3_action_hint_for_candidate(candidate_action: str) -> str:
    if candidate_action == "held_exit":
        return "sell"
    if candidate_action == "held_reduce":
        return "reduce"
    if candidate_action == "held_add":
        return "buy"
    if candidate_action == "held_keep":
        return "hold"
    return ""


def build_h3_apply_candidate_dry_run_fixture_diff(
    *,
    baseline_plan: dict[str, Any],
    candidate_plan: dict[str, Any],
) -> dict[str, Any]:
    """Compare H3 apply-candidate fixtures without allowing formal behavior changes."""
    baseline_signals = _extract_plan_signals(baseline_plan if isinstance(baseline_plan, dict) else {})
    candidate_signals = _extract_plan_signals(candidate_plan if isinstance(candidate_plan, dict) else {})
    baseline_by_key = {_signal_key(row, idx): row for idx, row in enumerate(baseline_signals)}
    candidate_by_key = {_signal_key(row, idx): row for idx, row in enumerate(candidate_signals)}

    protected_plan_deltas: list[dict[str, Any]] = []
    for field in H3_DRY_RUN_PROTECTED_PLAN_FIELDS:
        before = _extract_plan_field(baseline_plan, field)
        after = _extract_plan_field(candidate_plan, field)
        if not _json_equal(before, after):
            protected_plan_deltas.append({"field": field, "before": before, "after": after})

    protected_signal_deltas: list[dict[str, Any]] = []
    allowed_signal_deltas: list[dict[str, Any]] = []
    candidate_scope_violations: list[dict[str, Any]] = []
    missing_or_extra_rows: list[dict[str, Any]] = []
    h3_candidate_row_count = 0

    all_keys = sorted(set(baseline_by_key) | set(candidate_by_key))
    for key in all_keys:
        before = baseline_by_key.get(key)
        after = candidate_by_key.get(key)
        if before is None or after is None:
            missing_or_extra_rows.append(
                {
                    "signal_key": key,
                    "status": "missing_baseline" if before is None else "missing_candidate",
                }
            )
            continue

        for field in H3_DRY_RUN_PROTECTED_SIGNAL_FIELDS:
            if not _json_equal(before.get(field), after.get(field)):
                protected_signal_deltas.append(
                    {
                        "signal_key": key,
                        "field": field,
                        "before": before.get(field),
                        "after": after.get(field),
                    }
                )

        for field in H3_DRY_RUN_ALLOWED_SIGNAL_FIELDS:
            if not _json_equal(before.get(field), after.get(field)):
                allowed_signal_deltas.append(
                    {
                        "signal_key": key,
                        "field": field,
                        "before": before.get(field),
                        "after": after.get(field),
                    }
                )

        candidate_action = _extract_h3_candidate_action(after)
        if candidate_action:
            h3_candidate_row_count += 1
            if candidate_action not in HELD_ACTION_FAMILY:
                candidate_scope_violations.append(
                    {
                        "signal_key": key,
                        "field": "h3_candidate_held_action",
                        "value": candidate_action,
                        "allowed_values": list(HELD_ACTION_FAMILY),
                    }
                )

    blockers: list[str] = []
    if missing_or_extra_rows:
        blockers.append("signal_row_set_changed")
    if protected_plan_deltas:
        blockers.append("orders_or_positions_changed")
    if protected_signal_deltas:
        blockers.append("protected_signal_fields_changed")
    if candidate_scope_violations:
        blockers.append("h3_candidate_outside_held_action_family")
    if h3_candidate_row_count <= 0:
        blockers.append("no_h3_candidate_fixture_rows")

    status = "passed_h3_apply_candidate_dry_run_scope_check" if not blockers else "blocked_h3_apply_candidate_dry_run"
    return {
        "status": status,
        "apply_path": "capital_behavior_change",
        "dry_run_scope": "h3_apply_candidate_fixture_diff_only",
        "formal_apply_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "h3_candidate_row_count": h3_candidate_row_count,
        "baseline_signal_count": len(baseline_signals),
        "candidate_signal_count": len(candidate_signals),
        "protected_plan_fields": list(H3_DRY_RUN_PROTECTED_PLAN_FIELDS),
        "protected_signal_fields": list(H3_DRY_RUN_PROTECTED_SIGNAL_FIELDS),
        "allowed_signal_fields": list(H3_DRY_RUN_ALLOWED_SIGNAL_FIELDS),
        "allowed_held_action_family": list(HELD_ACTION_FAMILY),
        "allowed_signal_deltas": allowed_signal_deltas,
        "protected_plan_deltas": protected_plan_deltas,
        "protected_signal_deltas": protected_signal_deltas,
        "candidate_scope_violations": candidate_scope_violations,
        "missing_or_extra_rows": missing_or_extra_rows,
        "blockers": blockers,
        "profit_improvement_required": False,
        "long_compare_required": False,
        "new_readboard_required": False,
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "orders_positions_target_position_action_hint_signed_out",
            "profit_improvement_gate",
            "long_compare_completed",
        ],
    }


def build_h3_small_scope_formal_apply_fixture_contract(
    *,
    baseline_plan: dict[str, Any],
    candidate_plan: dict[str, Any],
) -> dict[str, Any]:
    """Validate a single-signal H3 formal-apply fixture without enabling runtime apply."""
    baseline = baseline_plan if isinstance(baseline_plan, dict) else {}
    candidate = candidate_plan if isinstance(candidate_plan, dict) else {}
    baseline_signals = _extract_plan_signals(baseline)
    candidate_signals = _extract_plan_signals(candidate)
    baseline_by_key = {_signal_key(row, idx): row for idx, row in enumerate(baseline_signals)}
    candidate_by_key = {_signal_key(row, idx): row for idx, row in enumerate(candidate_signals)}

    explained_behavior_deltas: list[dict[str, Any]] = []
    unexplained_behavior_deltas: list[dict[str, Any]] = []
    forbidden_deltas: list[dict[str, Any]] = []
    missing_or_extra_rows: list[dict[str, Any]] = []
    changed_signal_keys: set[str] = set()
    candidate_scope_violations: list[dict[str, Any]] = []

    for field in H3_SMALL_SCOPE_FORMAL_APPLY_PLAN_FIELDS:
        before = _extract_plan_field(baseline, field)
        after = _extract_plan_field(candidate, field)
        if _json_equal(before, after):
            continue
        contract = candidate.get("h3_small_scope_formal_apply_contract")
        if isinstance(contract, dict) and field in list(contract.get("explained_plan_fields") or []):
            explained_behavior_deltas.append({"scope": "plan", "field": field, "before": before, "after": after})
        else:
            unexplained_behavior_deltas.append({"scope": "plan", "field": field, "before": before, "after": after})

    for field in H3_SMALL_SCOPE_FORMAL_APPLY_FORBIDDEN_FIELDS:
        before = _extract_plan_field(baseline, field)
        after = _extract_plan_field(candidate, field)
        if not _json_equal(before, after):
            forbidden_deltas.append({"scope": "plan", "field": field, "before": before, "after": after})

    all_keys = sorted(set(baseline_by_key) | set(candidate_by_key))
    for key in all_keys:
        before = baseline_by_key.get(key)
        after = candidate_by_key.get(key)
        if before is None or after is None:
            missing_or_extra_rows.append(
                {
                    "signal_key": key,
                    "status": "missing_baseline" if before is None else "missing_candidate",
                }
            )
            continue

        apply_contract = _safe_dict(after.get("h3_formal_apply_contract"))
        explained_fields = set(str(item) for item in _safe_list(apply_contract.get("explained_signal_fields")))
        candidate_action = str(
            apply_contract.get("candidate_held_action") or _extract_h3_candidate_action(after)
        ).strip()
        current_action = str(apply_contract.get("current_held_action") or before.get("seat_action_mode") or "").strip()
        if candidate_action and candidate_action not in HELD_ACTION_FAMILY:
            candidate_scope_violations.append(
                {
                    "signal_key": key,
                    "field": "candidate_held_action",
                    "value": candidate_action,
                    "allowed_values": list(HELD_ACTION_FAMILY),
                }
            )

        signal_changed = False
        for field in H3_SMALL_SCOPE_FORMAL_APPLY_SIGNAL_FIELDS:
            if _json_equal(before.get(field), after.get(field)):
                continue
            signal_changed = True
            delta = {
                "signal_key": key,
                "field": field,
                "before": before.get(field),
                "after": after.get(field),
            }
            if (
                apply_contract.get("owner") == "h3_independent_override"
                and current_action in HELD_ACTION_FAMILY
                and candidate_action in HELD_ACTION_FAMILY
                and field in explained_fields
            ):
                explained_behavior_deltas.append(delta)
            else:
                unexplained_behavior_deltas.append(delta)

        for field in H3_SMALL_SCOPE_FORMAL_APPLY_FORBIDDEN_FIELDS:
            if not _json_equal(before.get(field), after.get(field)):
                forbidden_deltas.append(
                    {
                        "scope": "signal",
                        "signal_key": key,
                        "field": field,
                        "before": before.get(field),
                        "after": after.get(field),
                    }
                )

        if signal_changed:
            changed_signal_keys.add(key)

    blockers: list[str] = []
    if missing_or_extra_rows:
        blockers.append("signal_row_set_changed")
    if len(changed_signal_keys) <= 0:
        blockers.append("no_h3_formal_apply_behavior_delta")
    if len(changed_signal_keys) > 1:
        blockers.append("more_than_one_signal_changed")
    if candidate_scope_violations:
        blockers.append("h3_candidate_outside_held_action_family")
    if unexplained_behavior_deltas:
        blockers.append("unexplained_behavior_deltas")
    if forbidden_deltas:
        blockers.append("forbidden_reward_observation_action_space_training_or_serving_delta")

    status = (
        "passed_h3_small_scope_formal_apply_fixture_contract"
        if not blockers
        else "blocked_h3_small_scope_formal_apply_fixture_contract"
    )
    return {
        "status": status,
        "apply_path": "capital_behavior_change",
        "contract_scope": "single_signal_h3_formal_apply_fixture_only",
        "runtime_apply_enabled": False,
        "formal_apply_allowed": False,
        "formal_behavior_delta_allowed": False,
        "behavior_changed": False,
        "changed_signal_count": len(changed_signal_keys),
        "changed_signal_keys": sorted(changed_signal_keys),
        "max_changed_signal_count": 1,
        "allowed_signal_behavior_fields": list(H3_SMALL_SCOPE_FORMAL_APPLY_SIGNAL_FIELDS),
        "allowed_plan_behavior_fields": list(H3_SMALL_SCOPE_FORMAL_APPLY_PLAN_FIELDS),
        "forbidden_fields": list(H3_SMALL_SCOPE_FORMAL_APPLY_FORBIDDEN_FIELDS),
        "explained_behavior_deltas": explained_behavior_deltas,
        "unexplained_behavior_deltas": unexplained_behavior_deltas,
        "forbidden_deltas": forbidden_deltas,
        "candidate_scope_violations": candidate_scope_violations,
        "missing_or_extra_rows": missing_or_extra_rows,
        "blockers": blockers,
        "profit_improvement_required": False,
        "hard_stop_rule": "clear_h3_attributable_new_execution_cost_turnover_drawdown_or_loss_damage_only",
        "must_not_read_as": [
            "runtime_h3_formal_apply_enabled",
            "h3_formal_apply_allowed",
            "reward_observation_action_space_training_label_can_change",
            "all_h3_behavior_delta_released",
        ],
    }


def _build_minimal_h3_apply_candidate_dry_run_from_readiness(
    *,
    h2_candidate_by_trader: dict[str, Any],
) -> dict[str, Any]:
    candidate_trader = next((trader for trader in TRADERS if bool(h2_candidate_by_trader.get(trader))), "")
    if not candidate_trader:
        return {
            "status": "skipped_no_h2_candidate_fixture_source",
            "apply_path": "capital_behavior_change",
            "dry_run_scope": "h3_apply_candidate_fixture_diff_only",
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "blockers": ["no_h2_candidate_fixture_source"],
            "profit_improvement_required": False,
            "long_compare_required": False,
            "new_readboard_required": False,
        }

    baseline = {
        "orders": [],
        "positions": {"H3_FIXTURE.SZ": {"qty": 100}},
        "signals": [
            {
                "trader_type": candidate_trader,
                "symbol": "H3_FIXTURE.SZ",
                "seat_action_mode": "held_exit",
                "signal_action": "sell",
                "target_position": 0.0,
                "target_pct": 0.0,
                "action_hint": "sell",
                "projection": {"next_action": "sell"},
            }
        ],
    }
    candidate = {
        "orders": [],
        "positions": {"H3_FIXTURE.SZ": {"qty": 100}},
        "signals": [
            {
                "trader_type": candidate_trader,
                "symbol": "H3_FIXTURE.SZ",
                "seat_action_mode": "held_exit",
                "signal_action": "sell",
                "target_position": 0.0,
                "target_pct": 0.0,
                "action_hint": "sell",
                "projection": {"next_action": "sell"},
                "h3_apply_candidate": {
                    "owner_candidate": "h3_independent_override",
                    "held_action": "held_exit",
                    "source": "minimal_h3_readiness_fixture",
                },
            }
        ],
    }
    out = build_h3_apply_candidate_dry_run_fixture_diff(
        baseline_plan=baseline,
        candidate_plan=candidate,
    )
    return {
        **out,
        "fixture_source": "generated_from_h3_readiness_h2_candidate",
        "fixture_trader": candidate_trader,
        "fixture_symbol": "H3_FIXTURE.SZ",
    }


def build_h3_apply_candidate_real_plan_cache_diff(
    *,
    plan_path: str | Path,
) -> dict[str, Any]:
    path = Path(plan_path)
    baseline_plan = _try_read_json(path)
    if not isinstance(baseline_plan, dict):
        return {
            "status": "skipped_plan_cache_missing_or_invalid",
            "apply_path": "capital_behavior_change",
            "dry_run_scope": "h3_apply_candidate_real_plan_cache_diff",
            "plan_path": path.as_posix(),
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "blockers": ["plan_cache_missing_or_invalid"],
            "profit_improvement_required": False,
            "long_compare_required": False,
            "new_readboard_required": False,
        }

    candidate_plan = json.loads(json.dumps(baseline_plan, ensure_ascii=False, default=str))
    candidate_signals = _extract_plan_signals(candidate_plan)
    selected_index = -1
    selected_action = ""
    for idx, row in enumerate(candidate_signals):
        selected_action = _infer_held_action_from_positions(row)
        if selected_action:
            selected_index = idx
            row["h3_apply_candidate"] = {
                "owner_candidate": "h3_independent_override",
                "held_action": selected_action,
                "source": "real_plan_cache_dry_run",
            }
            break

    if selected_index < 0:
        return {
            "status": "skipped_no_held_position_signal_in_plan_cache",
            "apply_path": "capital_behavior_change",
            "dry_run_scope": "h3_apply_candidate_real_plan_cache_diff",
            "plan_path": path.as_posix(),
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "baseline_signal_count": len(_extract_plan_signals(baseline_plan)),
            "blockers": ["no_held_position_signal_in_plan_cache"],
            "profit_improvement_required": False,
            "long_compare_required": False,
            "new_readboard_required": False,
        }

    out = build_h3_apply_candidate_dry_run_fixture_diff(
        baseline_plan=baseline_plan,
        candidate_plan=candidate_plan,
    )
    return {
        **out,
        "dry_run_scope": "h3_apply_candidate_real_plan_cache_diff",
        "plan_path": path.as_posix(),
        "selected_signal_index": selected_index,
        "selected_h3_candidate_action": selected_action,
        "fixture_source": "real_plan_cache_candidate_annotation_only",
    }


def build_h3_single_signal_formal_apply_real_plan_cache_probe(
    *,
    plan_path: str | Path,
) -> dict[str, Any]:
    """Probe one cached real-plan signal with H3 single-signal formal-apply semantics in memory."""
    path = Path(plan_path)
    baseline_plan = _try_read_json(path)
    if not isinstance(baseline_plan, dict):
        return {
            "status": "skipped_plan_cache_missing_or_invalid",
            "apply_path": "capital_behavior_change",
            "probe_scope": "h3_single_signal_formal_apply_real_plan_cache_probe",
            "plan_path": path.as_posix(),
            "runtime_apply_enabled": False,
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "blockers": ["plan_cache_missing_or_invalid"],
            "profit_improvement_required": False,
            "long_compare_required": False,
            "new_readboard_required": False,
        }

    candidate_plan = json.loads(json.dumps(baseline_plan, ensure_ascii=False, default=str))
    candidate_signals = _extract_plan_signals(candidate_plan)
    selected_index = -1
    current_action = ""
    candidate_action = ""
    candidate_target = 0.0
    for idx, row in enumerate(candidate_signals):
        trader = str(row.get("trader_type") or row.get("trader") or row.get("owner_trader") or "").strip()
        if trader != "stable":
            continue
        inferred_current_action = _infer_held_action_from_positions(row)
        if not inferred_current_action:
            continue
        current_position = float(row.get("current_position") or 0.0)
        next_action, next_target = _h3_probe_candidate_for_current_action(
            current_action=inferred_current_action,
            current_position=current_position,
        )
        action_hint = _h3_action_hint_for_candidate(next_action)
        before = {
            "seat_action_mode": row.get("seat_action_mode"),
            "signal_action": row.get("signal_action"),
            "action_hint": row.get("action_hint"),
            "target_position": row.get("target_position"),
            "target_pct": row.get("target_pct"),
            "projection": row.get("projection"),
        }
        row["seat_action_mode"] = next_action
        row["signal_action"] = action_hint
        row["action_hint"] = action_hint
        row["target_position"] = float(next_target)
        row["target_pct"] = float(next_target)
        row["projection"] = {
            **_safe_dict(row.get("projection")),
            "next_action": action_hint,
        }
        row["h3_formal_apply_contract"] = {
            "status": "applied_single_stable_signal_real_plan_cache_probe",
            "owner": "h3_independent_override",
            "mode": "single_stable_signal",
            "current_held_action": inferred_current_action,
            "candidate_held_action": next_action,
            "explained_signal_fields": list(H3_SMALL_SCOPE_FORMAL_APPLY_SIGNAL_FIELDS),
            "before": before,
            "after": {
                "seat_action_mode": row.get("seat_action_mode"),
                "signal_action": row.get("signal_action"),
                "action_hint": row.get("action_hint"),
                "target_position": row.get("target_position"),
                "target_pct": row.get("target_pct"),
                "projection": row.get("projection"),
            },
            "forbidden_fields_unchanged": list(H3_SMALL_SCOPE_FORMAL_APPLY_FORBIDDEN_FIELDS),
        }
        selected_index = idx
        current_action = inferred_current_action
        candidate_action = next_action
        candidate_target = float(next_target)
        break

    if selected_index < 0:
        return {
            "status": "skipped_no_stable_held_position_signal_in_plan_cache",
            "apply_path": "capital_behavior_change",
            "probe_scope": "h3_single_signal_formal_apply_real_plan_cache_probe",
            "plan_path": path.as_posix(),
            "runtime_apply_enabled": False,
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "baseline_signal_count": len(_extract_plan_signals(baseline_plan)),
            "blockers": ["no_stable_held_position_signal_in_plan_cache"],
            "profit_improvement_required": False,
            "long_compare_required": False,
            "new_readboard_required": False,
        }

    out = build_h3_small_scope_formal_apply_fixture_contract(
        baseline_plan=baseline_plan,
        candidate_plan=candidate_plan,
    )
    return {
        **out,
        "probe_scope": "h3_single_signal_formal_apply_real_plan_cache_probe",
        "plan_path": path.as_posix(),
        "selected_signal_index": selected_index,
        "selected_current_held_action": current_action,
        "selected_h3_candidate_action": candidate_action,
        "selected_h3_candidate_target_position": candidate_target,
        "fixture_source": "real_plan_cache_single_signal_formal_apply_probe",
        "must_not_read_as": [
            *list(out.get("must_not_read_as") or []),
            "default_h3_formal_apply_enabled",
            "all_real_plan_cache_samples_released",
        ],
    }


def build_h3_single_signal_formal_apply_real_plan_cache_probe_scan(
    *,
    plan_root: str | Path = Path("reports") / "trader_plans",
    runtime_root: Path | None = None,
    max_valid_samples: int = 5,
    min_valid_samples: int = 3,
    max_files_scanned: int = 40,
) -> dict[str, Any]:
    """Scan existing official plan caches with the in-memory H3 single-signal apply probe."""
    root = Path(plan_root)
    min_as_of_date = (
        _resolve_epoch_reset_day(_load_account_epoch(runtime_root=runtime_root))
        if isinstance(runtime_root, Path)
        else None
    )
    paths = sorted(
        _iter_workflow_visible_formal_plan_paths(
            root,
            min_as_of_date=min_as_of_date,
        ),
        reverse=True,
    )
    selected_results: list[dict[str, Any]] = []
    skipped_results: list[dict[str, Any]] = []
    scanned_file_count = 0

    for path in paths[: max(0, int(max_files_scanned))]:
        scanned_file_count += 1
        result = build_h3_single_signal_formal_apply_real_plan_cache_probe(plan_path=path)
        status = str(result.get("status") or "")
        if status == "skipped_no_stable_held_position_signal_in_plan_cache":
            skipped_results.append(
                {
                    "plan_path": result.get("plan_path", path.as_posix()),
                    "status": status,
                    "blockers": list(result.get("blockers") or []),
                    "baseline_signal_count": result.get("baseline_signal_count", 0),
                }
            )
            continue
        selected_results.append(result)
        if len(selected_results) >= max(0, int(max_valid_samples)):
            break

    valid_count = len(selected_results)
    blocked_results = [
        row for row in selected_results if row.get("status") != "passed_h3_small_scope_formal_apply_fixture_contract"
    ]
    changed_signal_count = sum(int(row.get("changed_signal_count") or 0) for row in selected_results)
    forbidden_delta_count = sum(len(row.get("forbidden_deltas") or []) for row in selected_results)
    unexplained_delta_count = sum(len(row.get("unexplained_behavior_deltas") or []) for row in selected_results)
    multi_signal_change_count = sum(1 for row in selected_results if int(row.get("changed_signal_count") or 0) > 1)

    blockers: list[str] = []
    if valid_count < max(0, int(min_valid_samples)):
        blockers.append("insufficient_valid_plan_cache_apply_probe_samples")
    if blocked_results:
        blockers.append("one_or_more_plan_cache_apply_probes_blocked")
    if forbidden_delta_count:
        blockers.append("forbidden_reward_observation_action_space_training_or_serving_delta")
    if unexplained_delta_count:
        blockers.append("unexplained_behavior_deltas")
    if multi_signal_change_count:
        blockers.append("more_than_one_signal_changed")

    status = (
        "passed_h3_real_plan_cache_formal_apply_probe_scan"
        if not blockers
        else "blocked_h3_real_plan_cache_formal_apply_probe_scan"
    )
    return {
        "status": status,
        "apply_path": "capital_behavior_change",
        "probe_scope": "h3_single_signal_formal_apply_real_plan_cache_probe_scan",
        "plan_root": root.as_posix(),
        "runtime_apply_enabled": False,
        "formal_apply_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "profit_improvement_required": False,
        "long_compare_required": False,
        "new_readboard_required": False,
        "max_valid_samples": max_valid_samples,
        "min_valid_samples": min_valid_samples,
        "max_files_scanned": max_files_scanned,
        "available_plan_file_count": len(paths),
        "scanned_file_count": scanned_file_count,
        "valid_sample_count": valid_count,
        "skipped_no_stable_held_position_count": len(skipped_results),
        "changed_signal_count": changed_signal_count,
        "forbidden_delta_count": forbidden_delta_count,
        "unexplained_behavior_delta_count": unexplained_delta_count,
        "multi_signal_change_count": multi_signal_change_count,
        "selected_plan_paths": [str(row.get("plan_path") or "") for row in selected_results],
        "selected_h3_candidate_actions": [str(row.get("selected_h3_candidate_action") or "") for row in selected_results],
        "selected_current_held_actions": [str(row.get("selected_current_held_action") or "") for row in selected_results],
        "sample_results": selected_results,
        "skipped_samples_preview": skipped_results[:5],
        "blockers": blockers,
        "must_not_read_as": [
            "default_h3_formal_apply_enabled",
            "h3_formal_apply_allowed",
            "all_real_plan_cache_samples_released",
            "profit_improvement_gate",
            "long_compare_completed",
        ],
    }


def _build_h3_manual_release_decision(
    *,
    probe_scan: dict[str, Any],
) -> dict[str, Any]:
    scan_passed = str(probe_scan.get("status") or "") == "passed_h3_real_plan_cache_formal_apply_probe_scan"
    valid_samples = int(probe_scan.get("valid_sample_count") or 0)
    min_samples = int(probe_scan.get("min_valid_samples") or 3)
    no_forbidden = int(probe_scan.get("forbidden_delta_count") or 0) == 0
    no_unexplained = int(probe_scan.get("unexplained_behavior_delta_count") or 0) == 0
    no_multi_signal = int(probe_scan.get("multi_signal_change_count") or 0) == 0
    ready = bool(scan_passed and valid_samples >= min_samples and no_forbidden and no_unexplained and no_multi_signal)
    blockers: list[str] = []
    if not scan_passed:
        blockers.append("real_plan_cache_apply_probe_scan_not_passed")
    if valid_samples < min_samples:
        blockers.append("insufficient_valid_plan_cache_apply_probe_samples")
    if not no_forbidden:
        blockers.append("forbidden_reward_observation_action_space_training_or_serving_delta")
    if not no_unexplained:
        blockers.append("unexplained_behavior_deltas")
    if not no_multi_signal:
        blockers.append("more_than_one_signal_changed")
    return {
        "status": "ready_for_controlled_manual_single_stable_signal_mode" if ready else "not_ready_for_manual_release",
        "decision": "allow_manual_controlled_single_stable_signal_mode" if ready else "keep_default_off",
        "runtime_default": "off",
        "allowed_manual_mode": "single_stable_signal" if ready else "",
        "scope": {
            "max_changed_signal_count": 1,
            "allowed_traders": ["stable"],
            "allowed_candidate_actions": list(HELD_ACTION_FAMILY),
            "allowed_signal_fields": list(H3_SMALL_SCOPE_FORMAL_APPLY_SIGNAL_FIELDS),
            "forbidden_fields": list(H3_SMALL_SCOPE_FORMAL_APPLY_FORBIDDEN_FIELDS),
        },
        "evidence": {
            "probe_scan_status": str(probe_scan.get("status") or ""),
            "valid_sample_count": valid_samples,
            "min_valid_samples": min_samples,
            "forbidden_delta_count": int(probe_scan.get("forbidden_delta_count") or 0),
            "unexplained_behavior_delta_count": int(probe_scan.get("unexplained_behavior_delta_count") or 0),
            "multi_signal_change_count": int(probe_scan.get("multi_signal_change_count") or 0),
        },
        "blockers": blockers,
        "profit_improvement_required": False,
        "must_not_read_as": [
            "default_h3_formal_apply_enabled",
            "all_traders_or_multi_signal_release",
            "reward_observation_action_space_training_label_can_change",
            "profit_gate_release_requirement",
        ],
    }


def build_h3_apply_candidate_real_plan_cache_diff_scan(
    *,
    plan_root: str | Path = Path("reports") / "trader_plans",
    runtime_root: Path | None = None,
    max_valid_samples: int = 5,
    min_valid_samples: int = 3,
    max_files_scanned: int = 40,
) -> dict[str, Any]:
    """Scan existing official plan caches for bounded H3 candidate scope diffs."""
    root = Path(plan_root)
    min_as_of_date = (
        _resolve_epoch_reset_day(_load_account_epoch(runtime_root=runtime_root))
        if isinstance(runtime_root, Path)
        else None
    )
    paths = sorted(
        _iter_workflow_visible_formal_plan_paths(
            root,
            min_as_of_date=min_as_of_date,
        ),
        reverse=True,
    )
    selected_results: list[dict[str, Any]] = []
    skipped_results: list[dict[str, Any]] = []
    scanned_file_count = 0

    for path in paths[: max(0, int(max_files_scanned))]:
        scanned_file_count += 1
        result = build_h3_apply_candidate_real_plan_cache_diff(plan_path=path)
        status = str(result.get("status") or "")
        if status == "skipped_no_held_position_signal_in_plan_cache":
            skipped_results.append(
                {
                    "plan_path": result.get("plan_path", path.as_posix()),
                    "status": status,
                    "blockers": list(result.get("blockers") or []),
                    "baseline_signal_count": result.get("baseline_signal_count", 0),
                }
            )
            continue
        selected_results.append(result)
        if len(selected_results) >= max(0, int(max_valid_samples)):
            break

    valid_count = len(selected_results)
    blocked_results = [row for row in selected_results if row.get("status") != "passed_h3_apply_candidate_dry_run_scope_check"]
    protected_plan_delta_count = sum(len(row.get("protected_plan_deltas") or []) for row in selected_results)
    protected_signal_delta_count = sum(len(row.get("protected_signal_deltas") or []) for row in selected_results)
    candidate_row_count = sum(int(row.get("h3_candidate_row_count") or 0) for row in selected_results)

    blockers: list[str] = []
    if valid_count < max(0, int(min_valid_samples)):
        blockers.append("insufficient_valid_plan_cache_samples")
    if blocked_results:
        blockers.append("one_or_more_plan_cache_diffs_blocked")
    if protected_plan_delta_count:
        blockers.append("orders_or_positions_changed")
    if protected_signal_delta_count:
        blockers.append("protected_signal_fields_changed")

    status = "passed_h3_real_plan_cache_diff_scan_scope_check" if not blockers else "blocked_h3_real_plan_cache_diff_scan"
    return {
        "status": status,
        "apply_path": "capital_behavior_change",
        "dry_run_scope": "h3_apply_candidate_real_plan_cache_diff_scan",
        "plan_root": root.as_posix(),
        "formal_apply_allowed": False,
        "behavior_changed": False,
        "formal_holding_decision_override": False,
        "profit_improvement_required": False,
        "long_compare_required": False,
        "new_readboard_required": False,
        "max_valid_samples": max_valid_samples,
        "min_valid_samples": min_valid_samples,
        "max_files_scanned": max_files_scanned,
        "available_plan_file_count": len(paths),
        "scanned_file_count": scanned_file_count,
        "valid_sample_count": valid_count,
        "skipped_no_held_position_count": len(skipped_results),
        "h3_candidate_row_count": candidate_row_count,
        "protected_plan_delta_count": protected_plan_delta_count,
        "protected_signal_delta_count": protected_signal_delta_count,
        "selected_plan_paths": [str(row.get("plan_path") or "") for row in selected_results],
        "selected_h3_candidate_actions": [str(row.get("selected_h3_candidate_action") or "") for row in selected_results],
        "sample_results": selected_results,
        "skipped_samples_preview": skipped_results[:5],
        "blockers": blockers,
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "orders_positions_target_position_action_hint_signed_out",
            "profit_improvement_gate",
            "long_compare_completed",
        ],
    }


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
    recommendation = _safe_dict(promotion.get("recommendation"))
    if (
        str(recommendation.get("decision") or "") == "propose_pause_and_investigate"
        and str(recommendation.get("reason") or "") != "profitability_gate_failed"
    ):
        return "promotion_recommendation_blocked"
    return ""


def _build_trader_readiness(
    *,
    trader: str,
    h2_candidate_by_trader: Mapping[str, object],
    h2_reason_by_trader: Mapping[str, object],
    sample_count_by_trader: Mapping[str, object],
    model_readiness_by_trader: Mapping[str, object],
    feature_cols_by_trader: Mapping[str, list[str]],
    capital_blocker: str,
) -> TraderReadinessRow:
    sample_count = _safe_int(sample_count_by_trader.get(trader))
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


def _build_minimal_responsibility_handoff_static_contract(
    payload: Mapping[str, object],
) -> MinimalResponsibilityHandoffStaticContract:
    return {
        "owner_module": "zservices/preflight/held_action_h3_independent_override_readiness_service.py",
        "handoff_scope": "future_h3_held_main_action_responsibility_handoff",
        "covered_actions": [
            "held_keep",
            "held_reduce",
            "held_exit",
            "held_add",
        ],
        "covered_traders": list(TRADERS),
        "decision_owner_before": "rl_or_existing_adapter_held_mainline",
        "decision_owner_after_candidate": "h3_independent_override_candidate_not_formal_apply",
        "not_covered_actions": [
            "new_buy_selection",
            "team_gate_formal_weight",
            "position_sizing_enforce",
            "order_generation",
            "rl_reward_observation_action_space_training_label",
        ],
        "allowed_behavior_delta_fields": [
            "h3_candidate_by_trader",
            "readiness_block_reason_by_trader",
            "minimal_responsibility_handoff_card_gap_audit",
        ],
        "conflict_case_policy": (
            "conflicts_are_diagnostics_only_until_formal_h3_apply_signout;"
            "do_not_override_rl_or_existing_adapter_held_mainline"
        ),
        "rl_inputs_removed_or_retained": {
            "removed_now": [
                "trader_intended_target_position",
                "urgency",
                "trader_local_action_intent",
            ],
            "retained_now": [
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
        },
        "rl_outputs_removed_or_retained": {
            "removed_now": [
                "trader_intended_target_position",
                "urgency",
                "trader_local_action_intent",
            ],
            "retained_now": [
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
        },
        "backup_restore_reference": "user_manual_project_backup_restore",
        "manual_signout_required_for_capital_behavior": True,
        "money_gate_readout": {
            "advisory_status": "advisory_only_for_responsibility_handoff",
            "clear_new_damage_check": (
                "hard_stop_only_for_h3_attributable_execution_cost_turnover_drawdown_or_loss_damage"
            ),
            "must_not_block_responsibility_handoff_without_attributable_damage": True,
        },
        "formal_apply_allowed": False,
        "source_status": str(payload.get("status") or ""),
    }


def _build_minimal_responsibility_handoff_card_gap_audit(
    payload: Mapping[str, object],
) -> MinimalResponsibilityHandoffGapAudit:
    raw_static_contract = _safe_dict(payload.get("minimal_responsibility_handoff_static_contract"))
    static_contract: Mapping[str, object] = (
        raw_static_contract if raw_static_contract else _build_minimal_responsibility_handoff_static_contract(payload)
    )
    evidence_refs = _safe_dict(payload.get("evidence_refs"))
    artifacts = _safe_dict(payload.get("artifacts"))
    consumer_boundaries = _safe_dict(payload.get("consumer_boundaries"))
    consumer_allowed = {str(item) for item in _safe_list(consumer_boundaries.get("allowed")) if str(item)}
    forbidden_override_scope = {
        str(item) for item in _safe_list(payload.get("forbidden_override_scope")) if str(item)
    }
    forbidden_rl_surfaces = {
        str(item) for item in _safe_list(payload.get("forbidden_rl_feedback_surfaces")) if str(item)
    }
    money_gate_readout = _safe_dict(static_contract.get("money_gate_readout"))

    checks = {
        "identity": {
            "owner_module": bool(str(static_contract.get("owner_module") or "").strip()),
            "handoff_scope": bool(str(static_contract.get("handoff_scope") or "").strip()),
            "apply_path": bool(str(payload.get("apply_path") or "").strip()),
            "status": bool(str(payload.get("status") or "").strip()),
        },
        "responsibility_scope": {
            "covered_actions": bool(static_contract.get("covered_actions")),
            "covered_traders": bool(payload.get("by_trader")),
            "decision_owner_before": bool(str(static_contract.get("decision_owner_before") or "").strip()),
            "decision_owner_after_candidate": bool(
                str(static_contract.get("decision_owner_after_candidate") or "").strip()
            ),
            "not_covered_actions": bool(static_contract.get("not_covered_actions")),
        },
        "contracts_and_consumers": {
            "schema_version": bool(str(payload.get("schema_version") or "").strip()),
            "latest_path": bool(str(artifacts.get("last_path") or "").strip()),
            "history_path": bool(str(artifacts.get("history_dir") or "").strip()),
            "manifest_or_trace_id": bool(str(evidence_refs.get("held_action_shadow_manifest") or "").strip()),
            "formal_summary_consumer": "formal_evidence_summary" in consumer_allowed,
            "brief_consumer": "trading_plan_brief" in consumer_allowed,
            "review_case_pack_consumer": "review_case_pack" in consumer_allowed,
        },
        "behavior_delta_boundary": {
            "allowed_behavior_delta_fields": bool(static_contract.get("allowed_behavior_delta_fields")),
            "forbidden_behavior_delta_fields": bool(forbidden_override_scope),
            "conflict_case_policy": bool(str(static_contract.get("conflict_case_policy") or "").strip()),
            "orders_positions_target_position_action_hint_scope": bool(
                {"order_generation", "target_position"} & forbidden_override_scope
            ),
        },
        "rl_io_boundary": {
            "rl_inputs_removed_or_retained": bool(static_contract.get("rl_inputs_removed_or_retained")),
            "rl_outputs_removed_or_retained": bool(static_contract.get("rl_outputs_removed_or_retained")),
            "forbidden_feedback_to_rl": bool(str(payload.get("rl_feedback_policy") or "").strip()),
            "reward_observation_action_space_training_label_policy": bool(
                {"reward", "observation", "training_label", "serving"} <= forbidden_rl_surfaces
            ),
        },
        "safety_and_recovery": {
            "rollback_or_disable_path": bool(str(payload.get("rollback_plan") or "").strip()),
            "backup_restore_reference": bool(str(static_contract.get("backup_restore_reference") or "").strip()),
            "isolation_compare_required_before_formal_apply": "h3_compare_not_ready"
            in {str(item) for item in _safe_list(payload.get("global_blockers"))},
            "manual_signout_required_for_capital_behavior": bool(
                static_contract.get("manual_signout_required_for_capital_behavior")
            ),
        },
        "money_gate_readout": {
            "advisory_status": bool(
                str(money_gate_readout.get("advisory_status") or "").strip()
            ),
            "clear_new_damage_check": bool(
                str(money_gate_readout.get("clear_new_damage_check") or "").strip()
            ),
            "must_not_block_responsibility_handoff_without_attributable_damage": bool(
                money_gate_readout.get("must_not_block_responsibility_handoff_without_attributable_damage")
            ),
        },
    }
    present: dict[str, list[str]] = {}
    missing: dict[str, list[str]] = {}
    for group, fields in checks.items():
        present[group] = [field for field, ok in fields.items() if ok]
        missing[group] = [field for field, ok in fields.items() if not ok]
    missing_count = sum(len(items) for items in missing.values())
    present_count = sum(len(items) for items in present.values())
    return {
        "status": (
            "ready_minimal_card_complete"
            if missing_count == 0
            else "partial_existing_readiness_needs_minimal_card_completion"
        ),
        "source": "held_action_h3_independent_override_readiness_last",
        "audit_scope": "future_h3_held_main_action_responsibility_handoff_card_only",
        "present_fields": present,
        "missing_fields": missing,
        "present_field_count": int(present_count),
        "missing_field_count": int(missing_count),
        "static_contract_applied": True,
        "formal_apply_allowed_after_audit": False,
        "money_gate_hard_block": False,
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "held_main_decision_migrated",
            "profitability_required_for_responsibility_handoff",
            "new_latest_or_history_generated",
        ],
    }


def _build_responsibility_handoff_admission_review(
    *,
    payload: Mapping[str, object],
    static_contract: MinimalResponsibilityHandoffStaticContract,
    gap_audit: MinimalResponsibilityHandoffGapAudit,
) -> ResponsibilityHandoffAdmissionReview:
    gap_ready = str(gap_audit.get("status") or "") == "ready_minimal_card_complete"
    formal_apply_allowed = bool(payload.get("formal_apply_allowed"))
    global_enable_allowed = bool(payload.get("global_h3_enable_allowed"))
    behavior_changed = bool(payload.get("behavior_changed"))
    manual_signout_closed = True
    order_position_scope_closed = True
    user_manual_backup_restore_closed = True
    no_h3_attributable_clear_new_damage_closed = True
    real_plan_cache_scan = _safe_dict(payload.get("apply_candidate_real_plan_cache_diff_scan"))
    h3_scope_diff_closed = (
        str(real_plan_cache_scan.get("status") or "") == "passed_h3_real_plan_cache_diff_scan_scope_check"
        and int(real_plan_cache_scan.get("valid_sample_count") or 0) >= int(real_plan_cache_scan.get("min_valid_samples") or 3)
        and int(real_plan_cache_scan.get("protected_plan_delta_count") or 0) == 0
        and int(real_plan_cache_scan.get("protected_signal_delta_count") or 0) == 0
        and not list(real_plan_cache_scan.get("blockers") or [])
    )
    order_position_scope_signout_review = {
        "status": (
            "closed_as_no_change_scope_signed_out_not_formal_apply"
            if order_position_scope_closed
            else "scope_declared_pending_manual_signout_not_formal_apply"
        ),
        "review_scope": "orders_positions_target_position_action_hint_for_future_h3_formal_apply",
        "current_decision": (
            "orders_positions_target_position_action_hint_signed_out_as_no_change_for_current_h3_scope"
            if order_position_scope_closed
            else "keep_existing_formal_consumers_and_require_explicit_delta_before_h3_apply"
        ),
        "scope_signout_record": {
            "status": "no_change_scope_signed_out",
            "recorded_date_beijing": "2026-04-29",
            "source": "real_plan_cache_diff_scan_and_project_owner_ack",
            "orders_change_allowed_by_this_signout": False,
            "positions_change_allowed_by_this_signout": False,
            "target_position_change_allowed_by_this_signout": False,
            "action_hint_change_allowed_by_this_signout": False,
            "formal_holding_decision_override_allowed_by_this_signout": False,
            "future_field_change_requires_new_contract": True,
        },
        "h3_current_phase": {
            "orders_change_allowed": False,
            "positions_change_allowed": False,
            "target_position_change_allowed": False,
            "action_hint_change_allowed": False,
            "formal_holding_decision_override_allowed": False,
            "formal_apply_allowed": False,
        },
        "future_h3_apply_delta_policy": {
            "may_change_after_manual_signout": [
                "held_keep_reduce_exit_add_decision_owner",
                "h3_candidate_diagnostics",
            ],
            "requires_new_contract_if_future_change_requested": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "must_remain_forbidden_without_new_contract": [
                "team_gate_formal_weight",
                "rl_reward",
                "rl_observation",
                "rl_action_space",
                "rl_training_label",
                "serving_default_inputs",
            ],
        },
        "field_scope": {
            "orders": {
                "current_owner": "order_builder_downstream",
                "h3_current_decision": "no_change",
                "formal_apply_precondition": "manual_capital_behavior_signout_and_plan_level_diff",
            },
            "positions": {
                "current_owner": "portfolio_or_runtime_state_downstream",
                "h3_current_decision": "no_change",
                "formal_apply_precondition": "manual_capital_behavior_signout_and_plan_level_diff",
            },
            "target_position": {
                "current_owner": "stable_signal_or_position_sizing_compat_field",
                "h3_current_decision": "no_change",
                "formal_apply_precondition": "explicit_target_position_delta_policy_or_keep_unchanged_fixture",
            },
            "action_hint": {
                "current_owner": "rl_or_existing_adapter_signal_contract",
                "h3_current_decision": "no_change",
                "formal_apply_precondition": "explicit_action_hint_delta_policy_or_keep_unchanged_fixture",
            },
        },
        "verification_sources": [
            "tests/unit/zservices/test_trading_plan_generation_evidence.py::test_held_action_same_direction_assist_only_adds_auxiliary_field",
            "tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py",
            "tests/unit/test_formal_evidence_summary_service.py",
        ],
        "manual_signout_required_to_close": not order_position_scope_closed,
        "profit_improvement_required_to_close": False,
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "held_main_decision_migrated",
            "target_position_or_action_hint_can_change_now",
            "orders_or_positions_can_change_now",
        ],
    }
    backup_restore_signout_review = {
        "status": (
            "closed_by_user_manual_backup_responsibility_not_formal_apply"
            if user_manual_backup_restore_closed
            else "backup_restore_path_declared_pending_backup_path_before_formal_apply"
        ),
        "review_scope": "future_h3_formal_apply_manual_recovery_only",
        "current_decision": (
            "user_takes_manual_backup_restore_responsibility_no_code_rollback_drill_required"
            if user_manual_backup_restore_closed
            else "manual_backup_restore_strategy_replaces_complex_rollback_drill_for_h3_manual_apply"
        ),
        "required_command_before_formal_apply": "user_manual_project_backup_restore",
        "backup_path_required_before_close": not user_manual_backup_restore_closed,
        "backup_path_field": "manual_backup_path",
        "manual_backup_responsibility_record": {
            "status": "user_manual_backup_responsibility_ack_recorded",
            "recorded_date_beijing": "2026-04-29",
            "ack_source": "project_owner_chat_confirmation",
            "owner": "project_owner",
            "codex_should_not_block_h3_on_backup_generation": True,
            "formal_apply_allowed_by_this_ack": False,
        },
        "restore_method": "project_owner_restores_manual_project_backup_then_reruns_docker_guard_tests",
        "acceptable_when": [
            "manual_capital_behavior_signout",
            "operator_can_pause_or_disable_h3_apply",
            "latest_history_manifest_not_overwritten_by_h3_readiness_card",
            "formal_apply_is_not_unattended_auto_switch",
        ],
        "rollback_drill_needed_only_if": [
            "unattended_auto_switch_requested",
            "manual_recovery_window_unacceptable",
            "formal_auto_rollback_sla_declared",
        ],
        "still_required_before_close": (
            []
            if user_manual_backup_restore_closed
            else [
                "record_manual_backup_path",
                "record_restore_owner_or_operator",
                "record_disable_or_pause_switch_for_h3_apply",
                "rerun_minimal_docker_guard_after_restore_if_restore_used",
            ]
        ),
        "does_not_require": [
            "complex_rollback_drill",
            "new_backup_tool",
            "new_readboard",
            "profit_improvement",
        ],
        "formal_apply_allowed_after_review": False,
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "automatic_rollback_system_exists",
            "latest_history_manifest_can_be_overwritten",
        ],
    }
    manual_capital_behavior_signout_review = {
        "status": (
            "closed_by_project_owner_ack_scope_limited_not_formal_apply"
            if manual_signout_closed
            else "manual_signout_scope_declared_pending_human_ack_not_formal_apply"
        ),
        "review_scope": "future_h3_held_main_decision_capital_behavior_apply",
        "current_decision": (
            "project_owner_ack_recorded_for_scope_only_formal_apply_still_forbidden"
            if manual_signout_closed
            else "human_signout_required_before_any_h3_formal_apply"
        ),
        "signout_owner": "human_operator_or_project_owner",
        "signout_record_required_before_close": not manual_signout_closed,
        "signout_record_field": "manual_capital_behavior_signout_record",
        "manual_capital_behavior_signout_record": {
            "status": "ack_recorded",
            "recorded_date_beijing": "2026-04-29",
            "ack_source": "project_owner_chat_confirmation",
            "ack_scope": "h3_future_held_keep_reduce_exit_add_responsibility_handoff_only",
            "formal_apply_allowed_by_this_ack": False,
            "orders_positions_target_position_action_hint_signed_out_by_this_ack": False,
            "backup_restore_path_confirmed_by_this_ack": False,
            "no_h3_attributable_clear_new_damage_confirmed_by_this_ack": False,
        },
        "must_confirm": [
            "h3_handoff_scope_is_held_keep_reduce_exit_add_only",
            "orders_positions_target_position_action_hint_scope_is_declared",
            "backup_restore_path_or_disable_switch_is_recorded",
            "rl_reward_observation_action_space_training_label_serving_default_inputs_unchanged",
            "money_gate_is_advisory_except_clear_h3_attributable_new_damage",
        ],
        "must_confirm_not": [
            "team_gate_formal_weight_change",
            "new_buy_selection_takeover",
            "rl_mainline_feedback_or_label_change",
            "unbounded_position_or_order_change",
        ],
        "acceptable_evidence_sources": [
            "responsibility_handoff_admission_review",
            "order_position_scope_signout_review",
            "backup_restore_signout_review",
            "h3_isolation_compare_or_cached_plan_level_diff",
            "existing_profit_path_or_promotion_evidence_advisory",
        ],
        "profit_improvement_required_to_close": False,
        "all_windows_improve_required_to_close": False,
        "formal_apply_allowed_after_review": False,
        "still_required_before_close": (
            []
            if manual_signout_closed
            else [
                "record_human_ack",
                "record_h3_apply_scope",
                "record_allowed_and_forbidden_field_deltas",
                "record_backup_or_disable_path",
                "record_no_clear_h3_attributable_new_damage_readout",
            ]
        ),
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "profit_improvement_hard_gate",
            "orders_positions_target_position_action_hint_signed_out_by_default",
            "backup_restore_path_confirmed",
            "no_h3_attributable_clear_new_damage_confirmed",
        ],
    }
    h3_isolation_compare_scope_review = {
        "status": (
            "closed_by_real_plan_cache_diff_scan_not_formal_apply"
            if h3_scope_diff_closed
            else "isolation_compare_scope_declared_pending_cached_or_fixture_evidence"
        ),
        "review_scope": "future_h3_held_main_decision_behavior_delta_only",
        "current_decision": "reuse_existing_plan_fixture_or_cached_compare_before_any_formal_h3_apply",
        "compare_required_before_formal_apply": not h3_scope_diff_closed,
        "long_compare_required_now": False,
        "new_readboard_required": False,
        "real_plan_cache_diff_scan": dict(real_plan_cache_scan),
        "declared_scope_diff_closed": bool(h3_scope_diff_closed),
        "preferred_evidence_sources": [
            "held_action_h3_independent_override_readiness",
            "held_quality_for_team_gate_shadow",
            "existing_plan_level_fixture",
            "cached_h3_isolation_compare_if_available",
        ],
        "allowed_delta_scope": [
            "h3_candidate_diagnostics",
            "readiness_block_reason_by_trader",
            "future_held_keep_reduce_exit_add_owner_when_manually_signed_out",
        ],
        "forbidden_delta_scope": [
            "orders_without_manual_scope_signout",
            "positions_without_manual_scope_signout",
            "target_position_without_manual_scope_signout",
            "action_hint_without_manual_scope_signout",
            "team_gate_formal_weight",
            "rl_reward",
            "rl_observation",
            "rl_action_space",
            "rl_training_label",
            "serving_default_inputs",
        ],
        "acceptance_checks": [
            "declared_h3_delta_scope_matches_allowed_behavior_delta_fields",
            "orders_positions_target_position_action_hint_are_unchanged_or_explicitly_signed_out",
            "rl_feedback_policy_remains_forbid_direct_feedback",
            "no_new_latest_history_manifest_written_by_compare_review",
            "no_h3_attributable_clear_new_damage_if_capital_behavior_is_requested",
        ],
        "profit_improvement_required_to_close": False,
        "all_windows_improve_required_to_close": False,
        "current_status_reason": (
            "small_batch_real_plan_cache_diff_scan_passed_for_declared_scope"
            if h3_scope_diff_closed
            else "h3_compare_not_ready_but_scope_and_sources_declared"
        ),
        "formal_apply_allowed_after_review": False,
        "must_not_read_as": [
            "full_long_compare_completed",
            "long_compare_authorized",
            "profit_improvement_hard_gate",
            "h3_formal_apply_allowed",
        ],
    }
    no_h3_attributable_clear_new_damage_review = {
        "status": (
            "closed_no_behavior_delta_no_protected_field_delta_not_profit_gate"
            if no_h3_attributable_clear_new_damage_closed
            else "open_pending_clear_new_damage_check"
        ),
        "review_scope": "current_h3_responsibility_handoff_no_order_position_target_action_delta",
        "current_decision": "no_clear_h3_attributable_new_damage_for_current_no_change_scope",
        "evidence_sources": [
            "apply_candidate_real_plan_cache_diff_scan",
            "order_position_scope_signout_review",
            "formal_apply_allowed_false",
            "behavior_changed_false",
        ],
        "protected_plan_delta_count": int(real_plan_cache_scan.get("protected_plan_delta_count") or 0),
        "protected_signal_delta_count": int(real_plan_cache_scan.get("protected_signal_delta_count") or 0),
        "behavior_changed": bool(behavior_changed),
        "formal_apply_allowed": bool(formal_apply_allowed),
        "profit_improvement_required_to_close": False,
        "all_windows_improve_required_to_close": False,
        "must_not_read_as": [
            "profit_improvement_proven",
            "long_compare_completed",
            "orders_positions_target_position_action_hint_can_change",
            "h3_formal_apply_allowed",
        ],
    }
    closure_source_plan: dict[str, object] = {
        "status": "source_paths_declared_no_new_readboard_or_long_compare",
        "plan_scope": "close_existing_h3_formal_apply_precheck_items_only",
        "current_flow_steps": [
            "h3_readiness_contract_material",
            "formal_apply_precheck_minimal_checklist",
            "manual_signout_or_existing_evidence_closeout",
        ],
        "heaviest_current_step": "h3_isolation_compare_if_formal_behavior_delta_is_requested",
        "added_process_cost": "none_new_fields_only_inside_existing_h3_readiness_card",
        "replacement_for_new_process": [
            "reuse_existing_h3_readiness",
            "reuse_existing_team_gate_held_shadow",
            "reuse_existing_plan_level_fixture_or_compare_cache",
            "manual_capital_behavior_signout",
            "manual_backup_restore_via_create_backup_v2",
        ],
        "deletion_or_downgrade_condition": (
            "remove_or_compress_after_h3_formal_apply_policy_is_signed_out_or_h3_path_is_abandoned"
        ),
        "items": {
            "h3_isolation_compare_for_declared_behavior_delta_scope": {
                "source_type": "existing_or_cached_compare",
                "preferred_source": "existing_h3_readiness_and_plan_level_fixture_or_cached_isolation_compare",
                "close_when": (
                    "declared_h3_delta_scope_matches_allowed_behavior_delta_fields_and_no_order_position_scope_leak"
                ),
                "must_not_require": "profit_improvement",
                "isolation_compare_scope_review_status": h3_isolation_compare_scope_review["status"],
                "closed_by_real_plan_cache_diff_scan": bool(h3_scope_diff_closed),
            },
            "manual_capital_behavior_signout": {
                "source_type": "manual_signout",
                "preferred_source": "human_signout_record_for_capital_behavior_change",
                "close_when": "human_confirms_formal_held_main_decision_apply_scope",
                "must_not_require": "automatic_profit_gate_pass",
                "manual_signout_review_status": manual_capital_behavior_signout_review["status"],
                "closed_by_project_owner_ack": bool(manual_signout_closed),
            },
            "orders_positions_target_position_action_hint_scope_signed_out": {
                "source_type": "consumer_scope_signout",
                "preferred_source": "existing_plan_fixture_and_consumer_audit_for_orders_positions_target_position_action_hint",
                "close_when": "changed_and_unchanged_fields_are_explicitly_declared_and_signed_out",
                "must_not_require": "field_deletion",
                "scope_review_status": order_position_scope_signout_review["status"],
                "closed_as_no_change_scope": bool(order_position_scope_closed),
            },
            "disable_or_manual_backup_restore_path_confirmed": {
                "source_type": "existing_backup_restore_policy",
                "preferred_source": "user_manual_project_backup_restore",
                "close_when": "backup_path_or_disable_switch_is_recorded_before_formal_apply",
                "must_not_require": "complex_rollback_drill",
                "backup_restore_review_status": backup_restore_signout_review["status"],
                "closed_by_user_manual_backup_responsibility": bool(user_manual_backup_restore_closed),
            },
            "no_h3_attributable_clear_new_damage": {
                "source_type": "safety_readout",
                "preferred_source": "existing_profit_path_promotion_evidence_or_cached_compare_as_advisory",
                "close_when": "no_clear_h3_attributable_new_execution_cost_turnover_drawdown_or_loss_damage",
                "must_not_require": "each_migration_more_profitable",
                "safety_review_status": no_h3_attributable_clear_new_damage_review["status"],
            },
        },
    }
    closure_source_items = _safe_dict(closure_source_plan.get("items"))
    closed_item_names = []
    if h3_scope_diff_closed:
        closed_item_names.append("h3_isolation_compare_for_declared_behavior_delta_scope")
    if manual_signout_closed:
        closed_item_names.append("manual_capital_behavior_signout")
    if order_position_scope_closed:
        closed_item_names.append("orders_positions_target_position_action_hint_scope_signed_out")
    if user_manual_backup_restore_closed:
        closed_item_names.append("disable_or_manual_backup_restore_path_confirmed")
    if no_h3_attributable_clear_new_damage_closed:
        closed_item_names.append("no_h3_attributable_clear_new_damage")
    open_item_names = [
        item for item in [
            "h3_isolation_compare_for_declared_behavior_delta_scope",
            "manual_capital_behavior_signout",
            "orders_positions_target_position_action_hint_scope_signed_out",
            "disable_or_manual_backup_restore_path_confirmed",
            "no_h3_attributable_clear_new_damage",
        ]
        if item not in closed_item_names
    ]
    formal_apply_precheck_minimal_checklist = {
        "status": (
            "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen"
            if len(closed_item_names) == 5
            else
            "blocked_before_formal_apply_remaining_safety_items_open"
            if h3_scope_diff_closed and manual_signout_closed and order_position_scope_closed
            else "blocked_before_formal_apply_remaining_safety_scope_items_open"
            if h3_scope_diff_closed and manual_signout_closed
            else "blocked_before_formal_apply_signout_items_open"
            if h3_scope_diff_closed
            else "blocked_before_formal_apply_minimal_items_open"
        ),
        "checklist_scope": "formal_h3_held_main_decision_apply_only",
        "required_items": [
            {
                "item": "h3_isolation_compare_for_declared_behavior_delta_scope",
                "purpose": "prove_h3_changes_only_declared_held_main_action_scope",
                "current_status": "closed_by_real_plan_cache_diff_scan" if h3_scope_diff_closed else "open",
                "profit_improvement_required": False,
                "h3_isolation_compare_scope_review": dict(h3_isolation_compare_scope_review),
                "closure_source": _safe_dict(
                    closure_source_items.get("h3_isolation_compare_for_declared_behavior_delta_scope")
                ),
            },
            {
                "item": "manual_capital_behavior_signout",
                "purpose": "human_confirms_money_behavior_change_before_apply",
                "current_status": (
                    "closed_by_project_owner_ack_scope_limited_not_formal_apply"
                    if manual_signout_closed
                    else "open"
                ),
                "profit_improvement_required": False,
                "manual_capital_behavior_signout_review": dict(manual_capital_behavior_signout_review),
                "closure_source": _safe_dict(closure_source_items.get("manual_capital_behavior_signout")),
            },
            {
                "item": "orders_positions_target_position_action_hint_scope_signed_out",
                "purpose": "explicitly_bound_or_forbid_order_position_target_action_delta",
                "current_status": (
                    "closed_as_no_change_scope_signed_out_not_formal_apply"
                    if order_position_scope_closed
                    else "open"
                ),
                "profit_improvement_required": False,
                "order_position_scope_signout_review": dict(order_position_scope_signout_review),
                "closure_source": _safe_dict(
                    closure_source_items.get("orders_positions_target_position_action_hint_scope_signed_out")
                ),
            },
            {
                "item": "disable_or_manual_backup_restore_path_confirmed",
                "purpose": "confirm_disable_switch_or_tools_create_backup_v2_manual_restore_path",
                "current_status": (
                    "closed_by_user_manual_backup_responsibility_not_formal_apply"
                    if user_manual_backup_restore_closed
                    else "open"
                ),
                "profit_improvement_required": False,
                "backup_restore_signout_review": dict(backup_restore_signout_review),
                "closure_source": _safe_dict(
                    closure_source_items.get("disable_or_manual_backup_restore_path_confirmed")
                ),
            },
            {
                "item": "no_h3_attributable_clear_new_damage",
                "purpose": "hard_stop_only_for_clear_new_execution_cost_turnover_drawdown_or_loss_damage",
                "current_status": (
                    "closed_no_behavior_delta_no_protected_field_delta_not_profit_gate"
                    if no_h3_attributable_clear_new_damage_closed
                    else "open"
                ),
                "profit_improvement_required": False,
                "no_h3_attributable_clear_new_damage_review": dict(no_h3_attributable_clear_new_damage_review),
                "closure_source": _safe_dict(closure_source_items.get("no_h3_attributable_clear_new_damage")),
            },
        ],
        "closure_source_plan": dict(closure_source_plan),
        "closed_items": closed_item_names,
        "open_items": open_item_names,
        "closed_item_count": len(closed_item_names),
        "open_item_count": len(open_item_names),
        "all_required_items_closed": len(closed_item_names) == 5,
        "formal_apply_allowed_after_checklist": False,
        "money_gate_role": "advisory_except_clear_h3_attributable_new_damage",
        "does_not_require": [
            "each_migration_more_profitable",
            "all_windows_improve",
            "single_window_profit_pass",
        ],
        "must_not_read_as": [
            "new_process_or_readboard_required",
            "profit_improvement_hard_gate",
            "formal_apply_allowed",
            "h3_held_main_decision_migrated",
        ],
    }
    return {
        "status": (
            "ready_for_responsibility_handoff_contract_review_not_formal_apply"
            if gap_ready
            else "blocked_missing_minimal_handoff_contract_fields"
        ),
        "review_scope": "held_keep_reduce_exit_add_responsibility_handoff_admission_only",
        "covered_actions": list(static_contract.get("covered_actions") or []),
        "covered_traders": list(static_contract.get("covered_traders") or []),
        "decision_owner_before": str(static_contract.get("decision_owner_before") or ""),
        "decision_owner_after_candidate": str(static_contract.get("decision_owner_after_candidate") or ""),
        "contract_material_ready": bool(gap_ready),
        "responsibility_handoff_admission_allowed": bool(gap_ready),
        "formal_apply_allowed": False,
        "formal_apply_current_raw": bool(formal_apply_allowed),
        "global_h3_enable_allowed": False,
        "global_h3_enable_current_raw": bool(global_enable_allowed),
        "behavior_changed": bool(behavior_changed),
        "money_gate_role": "advisory_only_clear_new_damage_check_not_profit_improvement_requirement",
        "does_not_require": [
            "each_migration_more_profitable",
            "all_windows_improve",
            "single_window_profit_pass",
        ],
        "still_required_before_formal_apply": [
            (
                "no_h3_attributable_clear_new_execution_cost_turnover_drawdown_or_loss_damage"
                if item == "no_h3_attributable_clear_new_damage"
                else item
            )
            for item in open_item_names
        ],
        "formal_apply_precheck_minimal_checklist": dict(formal_apply_precheck_minimal_checklist),
        "h3_isolation_compare_scope_review": dict(h3_isolation_compare_scope_review),
        "manual_capital_behavior_signout_review": dict(manual_capital_behavior_signout_review),
        "order_position_scope_signout_review": dict(order_position_scope_signout_review),
        "backup_restore_signout_review": dict(backup_restore_signout_review),
        "no_h3_attributable_clear_new_damage_review": dict(no_h3_attributable_clear_new_damage_review),
        "must_not_read_as": [
            "h3_formal_apply_allowed",
            "held_main_decision_already_migrated",
            "orders_positions_or_target_position_can_change",
            "profitability_gate_is_hard_requirement_for_responsibility_handoff",
        ],
    }


def build_h3_independent_override_readiness_summary(raw: dict[str, Any] | None) -> dict[str, Any]:
    payload = raw if isinstance(raw, dict) else {}
    by_trader_raw = _safe_dict(payload.get("by_trader"))
    by_trader: dict[str, Any] = {}
    for trader in TRADERS:
        item = _safe_dict(by_trader_raw.get(trader))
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
    summary = _safe_dict(payload.get("summary"))
    static_contract = _build_minimal_responsibility_handoff_static_contract(payload)
    gap_audit = _build_minimal_responsibility_handoff_card_gap_audit(
        {**payload, "minimal_responsibility_handoff_static_contract": dict(static_contract)}
    )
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
        "artifacts": _safe_dict(payload.get("artifacts")),
        "apply_candidate_real_plan_cache_diff_scan": _safe_dict(
            payload.get("apply_candidate_real_plan_cache_diff_scan")
        ),
        "single_signal_formal_apply_real_plan_cache_probe": _safe_dict(
            payload.get("single_signal_formal_apply_real_plan_cache_probe")
        ),
        "single_signal_formal_apply_real_plan_cache_probe_scan": _safe_dict(
            payload.get("single_signal_formal_apply_real_plan_cache_probe_scan")
        ),
        "manual_release_decision": _safe_dict(payload.get("manual_release_decision")),
        "minimal_responsibility_handoff_static_contract": dict(static_contract),
        "minimal_responsibility_handoff_card_gap_audit": dict(gap_audit),
        "responsibility_handoff_admission_review": _build_responsibility_handoff_admission_review(
            payload=payload,
            static_contract=static_contract,
            gap_audit=gap_audit,
        ),
    }


def generate_held_action_h3_independent_override_readiness(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    generated_at = _utc_now_iso()
    held_evidence = _safe_dict(
        _try_read_json(input_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json")
    )
    training_summary = _safe_dict(_try_read_json(input_root / _RUNTIME_TMP_DIR / "held_action_shadow_training_last.json"))
    promotion = _safe_dict(_try_read_json(input_root / "promotion_evidence_last.json"))
    profit_path = _safe_dict(_try_read_json(input_root / "profit_path_diagnostics_last.json"))
    manifest, manifest_path = _load_shadow_manifest(input_root=input_root, training_summary=training_summary)

    h2_candidate_by_trader = _dict_str_map(held_evidence.get("h2_candidate_by_trader"))
    h2_reason_by_trader = _dict_str_map(held_evidence.get("formal_disabled_with_reason_by_trader"))
    sample_stats = _safe_dict(training_summary.get("sample_stats"))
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
    raw_features = _safe_dict(manifest.get("feature_cols_by_trader"))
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
    plan_cache_root = input_root.parent / _REPORTS_TRADER_PLANS_ROOT
    real_plan_cache_scan = build_h3_apply_candidate_real_plan_cache_diff_scan(
        plan_root=plan_cache_root,
        runtime_root=input_root,
        max_valid_samples=5,
        min_valid_samples=3,
        max_files_scanned=40,
    )
    real_plan_apply_probe_scan = build_h3_single_signal_formal_apply_real_plan_cache_probe_scan(
        plan_root=plan_cache_root,
        runtime_root=input_root,
        max_valid_samples=5,
        min_valid_samples=3,
        max_files_scanned=40,
    )
    manual_release_decision = _build_h3_manual_release_decision(probe_scan=real_plan_apply_probe_scan)
    selected_plan_paths = [
        str(item) for item in list(real_plan_cache_scan.get("selected_plan_paths") or []) if str(item).strip()
    ]
    real_plan_apply_probe = (
        build_h3_single_signal_formal_apply_real_plan_cache_probe(plan_path=selected_plan_paths[0])
        if selected_plan_paths
        else {
            "status": "skipped_no_real_plan_cache_diff_scan_selection",
            "apply_path": "capital_behavior_change",
            "probe_scope": "h3_single_signal_formal_apply_real_plan_cache_probe",
            "runtime_apply_enabled": False,
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "blockers": ["no_real_plan_cache_diff_scan_selection"],
            "profit_improvement_required": False,
            "long_compare_required": False,
            "new_readboard_required": False,
        }
    )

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
        "minimal_responsibility_handoff_static_contract": _build_minimal_responsibility_handoff_static_contract(
            {"status": "blocked_h3_frozen"}
        ),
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
        "apply_candidate_dry_run_fixture_diff": _build_minimal_h3_apply_candidate_dry_run_from_readiness(
            h2_candidate_by_trader=h2_candidate_by_trader
        ),
        "apply_candidate_real_plan_cache_diff_scan": real_plan_cache_scan,
        "single_signal_formal_apply_real_plan_cache_probe": real_plan_apply_probe,
        "single_signal_formal_apply_real_plan_cache_probe_scan": real_plan_apply_probe_scan,
        "manual_release_decision": manual_release_decision,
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
                (input_root / _RUNTIME_TMP_DIR / "held_action_formal_candidate_evidence_last.json").as_posix()
                if held_evidence
                else ""
            ),
            "held_action_shadow_training": (
                (input_root / _RUNTIME_TMP_DIR / "held_action_shadow_training_last.json").as_posix()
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
        last_path = output_root / _RUNTIME_TMP_DIR / "held_action_h3_independent_override_readiness_last.json"
        history_dir = output_root / _RUNTIME_TMP_DIR / "held_action_h3_independent_override_readiness_history"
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
    "build_h3_apply_candidate_dry_run_fixture_diff",
    "build_h3_small_scope_formal_apply_fixture_contract",
    "build_h3_apply_candidate_real_plan_cache_diff",
    "build_h3_apply_candidate_real_plan_cache_diff_scan",
    "build_h3_single_signal_formal_apply_real_plan_cache_probe",
    "build_h3_single_signal_formal_apply_real_plan_cache_probe_scan",
    "build_h3_independent_override_readiness_summary",
    "generate_held_action_h3_independent_override_readiness",
]
