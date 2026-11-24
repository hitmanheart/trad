"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py
文件名：trading_plan_generation_service_arbitration_weights.py
- 解析并验证隔离研究链的 current-incumbents fair25d 证据；
- 为正式 Team Gate 返回固定四席等权预算，不读取研究报告改写正式资金。
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Protocol

from share.contracts.evaluation_contracts import (
    FORMAL_CURRENT_ORDER_REPLAY_MODE,
    POLICY_RAW_ORDER_REPLAY_MODE,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    NAMED_SEAT_EXECUTION_SEMANTICS,
)
from zservices.trading.offline_eval_history_source_policy import (
    resolve_offline_eval_artifact_path,
)

ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS = (
    ImportError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    json.JSONDecodeError,
)

JsonDict = dict[str, object]
FORMAL_CURRENT_EXECUTION_SEMANTICS = NAMED_SEAT_EXECUTION_SEMANTICS
FORMAL_CURRENT_TARGET_SOURCE = "formal_current"
POLICY_RAW_TARGET_SOURCE = "policy_raw_seat_local"

_CURRENT_FAIR25D_RUNTIME_FILENAME_PATTERNS = {
    FORMAL_CURRENT_TARGET_SOURCE: (
        re.compile(r"^production_aligned_replay_runtime__research_current_incumbents_fair25d_\d{8}(?:_r\d+)?_200kacct\.json$"),
    ),
    POLICY_RAW_TARGET_SOURCE: (
        re.compile(r"^production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_\d{8}(?:_r\d+)?_200kacct\.json$"),
    ),
}


def _is_supported_current_fair25d_runtime_filename(
    *,
    filename: str,
    target_source: str,
) -> bool:
    return any(
        pattern.fullmatch(filename)
        for pattern in _CURRENT_FAIR25D_RUNTIME_FILENAME_PATTERNS.get(target_source, ())
    )


def _research_fair25d_request_fingerprint(
    *,
    request: Mapping[str, object],
    current_incumbents_snapshot: Mapping[str, object],
) -> str | None:
    try:
        # Import lazily: the replay service depends on the public plan-generation
        # entrypoint that imports this module.
        from zservices.trading.production_aligned_replay_service import (
            build_request_fingerprint,
        )

        return build_request_fingerprint(
            request_payload=request,
            current_incumbents_snapshot=current_incumbents_snapshot,
        )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
        return None


def _current_research_fair25d_request_fingerprint(*, request: Mapping[str, object]) -> str | None:
    """Rebuild the replay fingerprint from the live selector and RL incumbent registry."""
    try:
        # Import lazily: the replay service depends on the public plan-generation
        # entrypoint that imports this module.
        from zservices.trading.production_aligned_replay_service import (
            _build_current_incumbents_snapshot,
        )

        requested_traders = request.get("trader_types")
        trader_list = [str(item) for item in requested_traders] if isinstance(requested_traders, list) else []
        if not trader_list:
            return None
        snapshot = _build_current_incumbents_snapshot(trader_types=trader_list)
        return _research_fair25d_request_fingerprint(
            request=request,
            current_incumbents_snapshot=snapshot,
        )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
        return None


def _classify_research_fair25d_fingerprint_mismatch(
    *,
    runtime_payload: Mapping[str, object],
    request: Mapping[str, object],
    recorded_fingerprint: str,
    expected_fingerprint: str,
) -> JsonDict:
    """Distinguish a stale fingerprint contract from changed live incumbents."""
    bound_replay = _read_bound_research_replay_report(runtime_payload)
    if bound_replay is None:
        return {
            "status": "rejected",
            "reason": "research_fair25d_bound_replay_report_unavailable",
            "recorded_fingerprint": recorded_fingerprint or None,
            "expected_fingerprint": expected_fingerprint or None,
            "current_incumbents_match_frozen": False,
        }
    replay_payload = bound_replay[1]
    replay_results = _dict_or_empty(
        replay_payload.get("results") if replay_payload else None
    )
    frozen_snapshot = _dict_or_empty(replay_results.get("current_incumbents_snapshot"))
    frozen_expected_fingerprint = (
        _research_fair25d_request_fingerprint(
            request=request,
            current_incumbents_snapshot=frozen_snapshot,
        )
        if frozen_snapshot
        else None
    )
    current_incumbents_match_frozen = bool(
        frozen_expected_fingerprint
        and expected_fingerprint
        and frozen_expected_fingerprint == expected_fingerprint
    )
    return {
        "status": "rejected",
        "reason": (
            "research_fair25d_request_fingerprint_contract_mismatch"
            if current_incumbents_match_frozen
            else "research_fair25d_current_incumbents_fingerprint_mismatch"
        ),
        "recorded_fingerprint": recorded_fingerprint or None,
        "expected_fingerprint": expected_fingerprint or None,
        "frozen_snapshot_expected_fingerprint": frozen_expected_fingerprint,
        "current_incumbents_match_frozen": current_incumbents_match_frozen,
    }


def _read_bound_research_replay_report(
    runtime_payload: Mapping[str, object],
) -> tuple[Path, JsonDict] | None:
    """Read the immutable replay report matching a completed runtime identity."""
    run_id = str(runtime_payload.get("run_id") or "").strip()
    fingerprint = str(runtime_payload.get("request_fingerprint") or "").strip()
    channel = str(runtime_payload.get("runtime_channel") or "").strip()
    trace_id = str(runtime_payload.get("trace_id") or "").strip()
    request = _dict_or_empty(runtime_payload.get("request"))
    end_date = str(request.get("end_date") or "").strip()
    history_dir = str(runtime_payload.get("report_history_dir") or "").strip()
    if not run_id or not fingerprint:
        return None

    history_path_text = str(runtime_payload.get("report_history_path") or "").strip()
    if not history_path_text and history_dir and end_date:
        history_path_text = str(
            Path(history_dir) / f"{end_date}_{fingerprint}_{run_id}.json"
        )
    candidate_paths = [Path(history_path_text)] if history_path_text else []
    if not candidate_paths and str(runtime_payload.get("report_last_path") or "").strip():
        candidate_paths.append(Path(str(runtime_payload.get("report_last_path"))))

    for path in candidate_paths:
        payload = _read_json_dict_readonly(path)
        if not payload:
            continue
        if (
            str(payload.get("run_id") or "").strip() != run_id
            or str(payload.get("request_fingerprint") or "").strip() != fingerprint
            or (channel and str(payload.get("runtime_channel") or "").strip() != channel)
            or (trace_id and str(payload.get("trace_id") or "").strip() != trace_id)
        ):
            continue
        return path, payload
    return None


class _SeatAllocationConfigLike(Protocol):
    @property
    def evaluation_seat_allocation_mode(self) -> str: ...


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return dict(value)


def _has_current_formal_execution_semantics(value: object) -> bool:
    candidate = _dict_or_empty(value)
    return (str(candidate.get("replay_mode") or "").strip() == FORMAL_CURRENT_ORDER_REPLAY_MODE
            and str(candidate.get("execution_semantics") or "").strip() == FORMAL_CURRENT_EXECUTION_SEMANTICS
            and candidate.get("buy_quantity_contract_version") == BUY_QUANTITY_CONTRACT_VERSION)


def _has_expected_order_execution_semantics(
    value: object,
    *,
    evaluation_target_source: str,
) -> bool:
    candidate = _dict_or_empty(value)
    expected_replay_mode = POLICY_RAW_ORDER_REPLAY_MODE if str(evaluation_target_source).strip().lower() == POLICY_RAW_TARGET_SOURCE else FORMAL_CURRENT_ORDER_REPLAY_MODE
    return (str(candidate.get("replay_mode") or "").strip() == expected_replay_mode
            and str(candidate.get("execution_semantics") or "").strip() == FORMAL_CURRENT_EXECUTION_SEMANTICS
            and candidate.get("buy_quantity_contract_version") == BUY_QUANTITY_CONTRACT_VERSION)


def _validate_current_v2_execution_identity(
    *,
    replay_results: Mapping[str, object],
    lane_id: str,
    expected_days: int,
) -> JsonDict:
    """Require a complete V2 execution identity for current evidence.

    Historical reports remain readable through the legacy reader, but they must
    not be selected as the current fair25d source after the order-scoped digest
    migration.  The replay producer already records this fact in the lane
    comparability evidence, so no historical artifact is rewritten here.
    """
    evidence = _dict_or_empty(replay_results.get("lane_comparability_evidence"))
    if str(evidence.get("lane_id") or "") != str(lane_id):
        return {"status": "rejected", "reason": "current_execution_lane_identity_missing"}
    alignment = _dict_or_empty(evidence.get("actual_execution_alignment"))
    if str(alignment.get("status") or "") != "ok":
        return {"status": "rejected", "reason": "current_execution_alignment_incomplete"}
    if _int_or_default(alignment.get("checked_execution_day_count"), -1) != int(expected_days):
        return {"status": "rejected", "reason": "current_execution_identity_day_count_mismatch"}
    scopes = alignment.get("execution_identity_scopes")
    if not isinstance(scopes, list) or scopes != [NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2]:
        return {
            "status": "rejected",
            "reason": "current_execution_identity_v2_required",
            "execution_identity_scopes": list(scopes) if isinstance(scopes, list) else None,
        }
    return {
        "status": "ok",
        "execution_identity_scopes": [NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2],
        "checked_execution_day_count": int(expected_days),
        "facts_only": True,
    }


def _as_yyyymmdd(v: object) -> str:
    """Best-effort: normalize date-like value into YYYYMMDD (facts-only helper)."""
    try:
        s = str(v or "").strip()
        if not s:
            return ""
        # Accept YYYY-MM-DD / ISO datetime; keep date part only.
        return s[:10].replace("-", "")
    except (TypeError, ValueError):
        return ""


def _int_or_default(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _read_json_dict_readonly(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return _dict_or_empty(payload) if isinstance(payload, dict) else None
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS:
        return None


def _validate_optional_report_content_identity(payload: Mapping[str, object]) -> JsonDict:
    """Validate optional content identities written for replay and scorecard reports."""
    artifacts = payload.get("artifacts")
    if not isinstance(artifacts, Mapping):
        return {"status": "legacy", "facts_only": True}
    raw_identity = artifacts.get("report_content_identity")
    if raw_identity is None:
        return {"status": "legacy", "facts_only": True}
    if not isinstance(raw_identity, Mapping):
        return {"status": "invalid", "reason": "report_content_identity_not_object", "facts_only": True}
    identity_scope = str(raw_identity.get("identity_scope") or "")
    if identity_scope == "production_aligned_replay_report_content_sha256_v1":
        try:
            from zservices.trading.production_aligned_replay_service import (
                PRODUCTION_ALIGNED_REPLAY_REPORT_REVISION,
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
            return {"status": "invalid", "reason": f"report_content_identity_revision_import_error:{type(exc).__name__}", "facts_only": True}
        expected_revision = PRODUCTION_ALIGNED_REPLAY_REPORT_REVISION
    elif identity_scope == "offline_eval_scorecard_content_sha256_v1":
        try:
            from zservices.trading.offline_eval_history_source_policy import (
                OFFLINE_EVAL_SCORECARD_CONTENT_REVISION,
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
            return {"status": "invalid", "reason": f"report_content_identity_revision_import_error:{type(exc).__name__}", "facts_only": True}
        expected_revision = OFFLINE_EVAL_SCORECARD_CONTENT_REVISION
    else:
        return {"status": "invalid", "reason": "report_content_identity_scope_invalid", "facts_only": True}
    if str(raw_identity.get("report_revision") or "") != expected_revision:
        return {"status": "invalid", "reason": "report_content_identity_revision_invalid", "facts_only": True}
    identity_payload = dict(payload)
    identity_payload.pop("report_provenance", None)
    identity_artifacts = dict(artifacts)
    identity_artifacts.pop("report_content_identity", None)
    identity_payload["artifacts"] = identity_artifacts
    encoded = json.dumps(identity_payload, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected_digest = hashlib.sha256(encoded).hexdigest()
    if str(raw_identity.get("content_digest") or "") != expected_digest:
        return {"status": "invalid", "reason": "report_content_identity_digest_mismatch", "facts_only": True}
    try:
        from zservices.trading.offline_eval_history_source_policy import (
            validate_report_provenance,
        )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        return {
            "status": "invalid",
            "reason": f"report_provenance_validator_import_error:{type(exc).__name__}",
            "facts_only": True,
        }
    provenance_validation = validate_report_provenance(payload)
    if str(provenance_validation.get("status") or "") == "invalid":
        return {
            "status": "invalid",
            "reason": str(
                provenance_validation.get("reason")
                or "report_provenance_invalid"
            ),
            "facts_only": True,
        }
    return {
        "status": "ok",
        "identity_scope": str(raw_identity.get("identity_scope") or ""),
        "report_revision": str(raw_identity.get("report_revision") or ""),
        "content_digest": expected_digest,
        "facts_only": True,
    }


def _validate_parent_scorecard_content_identity(
    *,
    parent_artifacts: Mapping[str, object],
    scorecard_payload: Mapping[str, object],
    parent_report: Mapping[str, object] | None = None,
) -> JsonDict:
    parent_identity = parent_artifacts.get("report_content_identity")
    child_validation = _validate_optional_report_content_identity(scorecard_payload)
    child_status = str(child_validation.get("status") or "")
    if parent_identity is None and child_status == "legacy":
        return {"status": "legacy", "facts_only": True}
    if not isinstance(parent_identity, Mapping) or child_status != "ok":
        return {
            "status": "invalid",
            "reason": "research_fair25d_scorecard_parent_identity_mismatch",
            "facts_only": True,
        }
    child_artifacts = scorecard_payload.get("artifacts")
    raw_child_identity = child_artifacts.get("report_content_identity") if isinstance(child_artifacts, Mapping) else None
    if not isinstance(raw_child_identity, Mapping):
        return {
            "status": "invalid",
            "reason": "research_fair25d_scorecard_parent_identity_mismatch",
            "facts_only": True,
        }
    expected_identity = {
        "identity_scope": str(child_validation.get("identity_scope") or ""),
        "report_revision": str(child_validation.get("report_revision") or ""),
        "content_digest": str(child_validation.get("content_digest") or ""),
        "facts_only": True,
    }
    if any(
        parent_identity.get(key) != expected_identity[key]
        or raw_child_identity.get(key) != expected_identity[key]
        for key in expected_identity
    ):
        return {
            "status": "invalid",
            "reason": "research_fair25d_scorecard_parent_identity_mismatch",
            "facts_only": True,
        }
    parent_provenance = (
        _dict_or_empty(parent_report).get("report_provenance")
        if parent_report is not None
        else parent_artifacts.get("report_provenance")
    )
    child_provenance = scorecard_payload.get("report_provenance")
    parent_has_provenance = isinstance(parent_provenance, Mapping)
    child_has_provenance = isinstance(child_provenance, Mapping)
    if parent_has_provenance != child_has_provenance:
        return {
            "status": "invalid",
            "reason": "research_fair25d_scorecard_provenance_mismatch",
            "facts_only": True,
        }
    if parent_has_provenance and child_has_provenance:
        parent_provenance_dict = _dict_or_empty(parent_provenance)
        child_provenance_dict = _dict_or_empty(child_provenance)
        for key in (
            "channel",
            "lane",
            "window_end",
            "request_fingerprint",
            "selector_content_digest",
            "policy_content_digest",
            "model_content_digest",
            "account_seed_content_digest",
            "account_seed_contract_version",
            "cost_profile",
            "execution_identity",
        ):
            if parent_provenance_dict.get(key) != child_provenance_dict.get(key):
                return {
                    "status": "invalid",
                    "reason": "research_fair25d_scorecard_provenance_mismatch",
                    "facts_only": True,
                }
        if child_provenance_dict.get("parent_run_id") != parent_provenance_dict.get("run_id"):
            return {
                "status": "invalid",
                "reason": "research_fair25d_scorecard_parent_run_mismatch",
                "facts_only": True,
            }
    return {"status": "ok", **expected_identity, "facts_only": True}


def validate_research_fair25d_plan_contracts(
    *,
    plan_root: Path,
    trader_types: list[str],
    horizon: int,
    window_end: str,
    require_seat_position_scale: bool = False,
) -> JsonDict:
    """Validate the durable plan facts required to reuse a fair25d research window.

    This is deliberately narrower than ``TradingPlanArtifact.validate_minimal``.
    A fair25d window is historical evidence, so it must not become unusable merely
    because a later live-plan/UI contract adds an explanatory field.  Financial
    evidence, coverage and replay-mode checks remain enforced by the paired
    replay/offline-eval readers.
    """
    required_days = max(1, int(horizon))
    window_end_ymd = _as_yyyymmdd(window_end)
    if not plan_root.is_dir():
        return {"status": "rejected", "reason": "research_plan_root_missing"}
    try:
        plan_days = sorted(
            day.name for day in plan_root.iterdir() if day.is_dir() and len(day.name) == 10 and _as_yyyymmdd(day.name) and (not window_end_ymd or _as_yyyymmdd(day.name) <= window_end_ymd)
        )
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        return {"status": "rejected", "reason": f"research_plan_contract_read_error:{type(exc).__name__}"}
    selected_days = plan_days[-required_days:]

    if len(selected_days) != required_days:
        return {
            "status": "rejected",
            "reason": "research_plan_contract_days_insufficient",
            "expected_days": int(required_days),
            "found_days": int(len(selected_days)),
        }

    issue_counts: Counter[str] = Counter()
    invalid_plan_count = 0
    for day in selected_days:
        for trader_type in trader_types:
            plan_path = plan_root / day / f"trading_plan_{trader_type}.json"
            try:
                payload = json.loads(plan_path.read_text(encoding="utf-8"))
                issues = _validate_research_fair25d_plan_payload(
                    payload=payload,
                    expected_day=day,
                    expected_trader_type=trader_type,
                    require_seat_position_scale=bool(require_seat_position_scale),
                )
            except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
                issues = [f"plan_contract_read_error:{type(exc).__name__}"]
            if issues:
                invalid_plan_count += 1
                issue_counts.update(str(issue) for issue in issues)
    expected_plan_count = int(len(selected_days) * len(trader_types))
    if invalid_plan_count:
        return {
            "status": "rejected",
            "reason": "research_plan_contract_invalid",
            "expected_plan_count": expected_plan_count,
            "invalid_plan_count": int(invalid_plan_count),
            "issue_counts": dict(issue_counts),
        }
    return {
        "status": "ok",
        "expected_plan_count": expected_plan_count,
        "validated_plan_count": expected_plan_count,
    }


def _has_effective_fair25d_evidence(*, results: Mapping[str, object], trader_types: list[str]) -> bool:
    for trader_type in trader_types:
        row = _dict_or_empty(results.get(f"{trader_type}__25"))
        gate = _dict_or_empty(row.get("effective_25d_evidence"))
        if str(gate.get("status") or "").strip().lower() != "ok":
            return False
    return bool(trader_types)


def has_required_rolling_account_evidence(
    *,
    rolling_account: Mapping[str, object],
    required_execution_days: int,
) -> bool:
    """Accept a resumed research replay only when its persisted account timeline is complete."""
    if str(rolling_account.get("status") or "").strip().lower() != "ok":
        return False
    if _int_or_default(rolling_account.get("execution_day_count")) >= int(required_execution_days):
        return True

    account_root_text = str(rolling_account.get("account_snapshot_root") or "").strip()
    if not account_root_text:
        return False
    account_root = Path(account_root_text)
    history_dir = account_root if account_root.name == "account_snapshot_history" else account_root / "account_snapshot_history"
    try:
        valid_snapshot_count = 0
        for snapshot_path in history_dir.glob("*_account_snapshot.json"):
            snapshot = _read_json_dict_readonly(snapshot_path)
            if isinstance(snapshot, dict) and str(snapshot.get("status") or "").strip().lower() == "ok":
                valid_snapshot_count += 1
    except (OSError, ValueError):
        return False
    return valid_snapshot_count >= int(required_execution_days) + 1


def resolve_current_research_fair25d_evidence(
    *,
    as_of_date: str,
    trader_types: list[str],
    evaluation_target_source: str,
    horizon: int = 25,
    primary_reason: str = "",
) -> JsonDict:
    """Resolve a fingerprinted current-incumbents fair25d evidence channel.

    Formal-current remains the production-weight/downstream channel. Policy RAW is
    the current champion capability readout. Both reuse the same replay engine and
    identity checks, but callers must choose the business semantic explicitly.
    """
    target_source = str(evaluation_target_source or "").strip().lower()
    if target_source not in {FORMAL_CURRENT_TARGET_SOURCE, POLICY_RAW_TARGET_SOURCE}:
        return {
            "status": "rejected",
            "reason": "research_fair25d_evaluation_target_source_unsupported",
            "evaluation_target_source": target_source,
        }
    runtime_root = Path("runtime_data")
    if not runtime_root.exists():
        return {"status": "missing", "reason": "research_fair25d_runtime_missing"}
    try:
        from zservices.trading.stock_selector_config_registry import (
            resolve_current_stock_selector_activation,
        )

        selector_activation = resolve_current_stock_selector_activation()
    except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
        return {
            "status": "rejected",
            "reason": f"current_selector_registry_activation_read_error:{type(exc).__name__}",
        }
    if str(selector_activation.get("status") or "") != "ok":
        return {
            "status": "rejected",
            "reason": "current_selector_registry_activation_unavailable",
            "selector_activation": selector_activation,
        }

    runtime_candidates: dict[Path, tuple[float, JsonDict]] = {}
    patterns = (
        (
            "production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*_200kacct.json",
        )
        if target_source == POLICY_RAW_TARGET_SOURCE
        else (
            "production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json",
            "production_aligned_replay_runtime__research_formal_current_fair25d_*.json",
        )
    )
    for pattern in patterns:
        try:
            for item in runtime_root.glob(pattern):
                if item.name.startswith("production_aligned_replay_runtime__research_current_incumbents") and not _is_supported_current_fair25d_runtime_filename(
                    filename=item.name,
                    target_source=target_source,
                ):
                    continue
                payload = _read_json_dict_readonly(item)
                if not payload:
                    continue
                finished_at = str(payload.get("finished_at") or "").strip()
                finished_timestamp = float("-inf")
                if finished_at:
                    try:
                        finished = datetime.fromisoformat(finished_at)
                        if finished.utcoffset() is not None:
                            finished_timestamp = finished.timestamp()
                    except (ValueError, OverflowError, OSError):
                        pass
                runtime_candidates[item] = (finished_timestamp, payload)
        except (OSError, ValueError):
            continue

    as_of_ymd = _as_yyyymmdd(as_of_date)
    first_rejection: JsonDict | None = None
    selected: JsonDict | None = None
    selected_window_ymd = ""
    # Within one evaluated window prefer the recorded completion time. Path
    # order breaks the remaining tie even after a backup or a copy.
    for runtime_path, (_, runtime_payload) in sorted(
        runtime_candidates.items(), key=lambda item: (item[1][0], item[0].as_posix()), reverse=True,
    ):
        if str(runtime_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
            continue
        if str(runtime_payload.get("phase") or "").strip().lower() not in {"finished", "done", ""}:
            continue
        request = _dict_or_empty(runtime_payload.get("request"))
        request_target_source = str(request.get("evaluation_target_source") or FORMAL_CURRENT_TARGET_SOURCE).strip().lower()
        if request_target_source != target_source:
            continue
        if str(runtime_payload.get("alignment_mode") or request.get("alignment_mode") or "").strip() != "formal-current":
            continue
        if str(request.get("evaluation_seat_allocation_mode") or "").strip() != "equal_seat":
            continue
        if str(request.get("replay_mode") or "").strip() != "rebuild_all_with_current_incumbents":
            continue
        horizons = request.get("horizons")
        if not isinstance(horizons, list) or int(horizon) not in [_int_or_default(item, -1) for item in horizons]:
            continue
        account_root = str(request.get("account_snapshot_root") or "").replace("\\", "/")
        if not account_root:
            continue
        bound_replay = _read_bound_research_replay_report(runtime_payload)
        replay_results = _dict_or_empty(bound_replay[1].get("results")) if bound_replay else {}
        raw_items = _dict_or_empty(replay_results.get("offline_eval_replay")).get("items")
        eligible_items: list[tuple[str, JsonDict]] = []
        if isinstance(raw_items, list):
            for item in raw_items:
                row = _dict_or_empty(item)
                if str(row.get("status") or "").strip().lower() not in {"ok", "success"}:
                    continue
                window_ymd = _as_yyyymmdd(row.get("window_end"))
                if window_ymd > selected_window_ymd and (not as_of_ymd or window_ymd <= as_of_ymd):
                    eligible_items.append((window_ymd, row))
        # After a result qualifies, examine only reports that could improve its window.
        if selected is not None and not eligible_items:
            continue
        recorded_fingerprint = str(runtime_payload.get("request_fingerprint") or "").strip()
        expected_fingerprint = _current_research_fair25d_request_fingerprint(request=request)
        if not recorded_fingerprint or not expected_fingerprint or recorded_fingerprint != expected_fingerprint:
            if first_rejection is None:
                first_rejection = _classify_research_fair25d_fingerprint_mismatch(
                    runtime_payload=runtime_payload,
                    request=request,
                    recorded_fingerprint=recorded_fingerprint,
                    expected_fingerprint=str(expected_fingerprint or ""),
                )
                first_rejection["runtime_path"] = runtime_path.as_posix()
            continue
        try:
            from zservices.trading.replay.index_service import (
                validate_stock_selection_snapshot_time_alignment,
            )

            required_snapshot_dates: list[str] | None = None
            for date_key in ("replay_trading_days", "evaluation_trading_days"):
                raw_dates = request.get(date_key)
                if isinstance(raw_dates, list):
                    required_snapshot_dates = [str(item) for item in raw_dates]
                    break
            candidate_alignment = validate_stock_selection_snapshot_time_alignment(
                snapshot_root=Path(str(request.get("snapshot_root") or "")),
                current_selector_activation=selector_activation,
                required_as_of_dates=required_snapshot_dates,
            )
        except ARBITRATION_WEIGHTS_READONLY_EXCEPTIONS as exc:
            candidate_alignment = {
                "status": "rejected",
                "reason": f"candidate_pool_time_alignment_read_error:{type(exc).__name__}",
            }
        if str(candidate_alignment.get("status") or "") != "ok":
            if first_rejection is None:
                first_rejection = {
                    "status": "rejected",
                    "reason": str(
                        candidate_alignment.get("reason")
                        or "candidate_pool_time_alignment_invalid"
                    ),
                    "runtime_path": runtime_path.as_posix(),
                    "candidate_pool_time_alignment": candidate_alignment,
                }
            continue
        if bound_replay is None:
            if first_rejection is None:
                first_rejection = {
                    "status": "rejected",
                    "reason": "research_fair25d_bound_replay_report_unavailable",
                    "runtime_path": runtime_path.as_posix(),
                    "request_fingerprint": recorded_fingerprint,
                }
            continue
        replay_path, replay_payload = bound_replay
        if not replay_payload or str(replay_payload.get("status") or "").strip().lower() not in {"ok", "success"}:
            continue
        replay_content_identity = _validate_optional_report_content_identity(replay_payload)
        if str(replay_content_identity.get("status") or "") == "invalid":
            if first_rejection is None:
                first_rejection = {
                    "status": "rejected",
                    "reason": str(replay_content_identity.get("reason") or "research_fair25d_report_content_identity_invalid"),
                    "runtime_path": runtime_path.as_posix(),
                    "replay_report_path": replay_path.as_posix(),
                }
            continue
        from zservices.trading.replay.index_service import (
            resolve_replay_window_coverage_facts,
        )

        qualification = resolve_replay_window_coverage_facts(replay_results)
        identity = _dict_or_empty(replay_results.get("current_incumbents_plan_alignment"))
        if (
            str(qualification.get("status") or "") != "ok"
            or qualification.get("can_be_used_for_replace_decision") is not True
            or str(identity.get("status") or "") != "ok"
            or not bool(identity.get("can_be_used_for_replace_decision"))
        ):
            continue
        rolling_account = _dict_or_empty(_dict_or_empty(replay_results.get("backfill")).get("rolling_research_account"))
        if not has_required_rolling_account_evidence(
            rolling_account=rolling_account,
            required_execution_days=max(0, int(horizon) - 1),
        ):
            continue
        effective_plan_root = str(replay_results.get("effective_plan_root") or "").strip()
        if not effective_plan_root:
            continue
        for window_ymd, row in sorted(eligible_items, key=lambda item: item[0], reverse=True):
            window_end = str(row.get("window_end") or "").strip()
            artifacts = _dict_or_empty(row.get("artifacts"))
            report_path_text, report_payload, artifact_view = resolve_offline_eval_artifact_path(
                artifacts, view="active"
            )
            if str(artifact_view.get("status") or "") != "ok" or not report_path_text:
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": str(artifact_view.get("reason") or "offline_eval_artifact_for_view_missing"),
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": "",
                    }
                continue
            report_path = Path(report_path_text)
            parent_scorecard_identity = _validate_parent_scorecard_content_identity(
                parent_artifacts=artifacts,
                scorecard_payload=report_payload or {},
                parent_report=replay_payload,
            )
            report_content_identity = _validate_optional_report_content_identity(report_payload or {})
            if str(report_content_identity.get("status") or "") == "invalid":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": str(report_content_identity.get("reason") or "research_fair25d_report_content_identity_invalid"),
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": report_path.as_posix() if report_path is not None else "",
                    }
                continue
            if str(parent_scorecard_identity.get("status") or "") == "invalid":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": str(parent_scorecard_identity.get("reason") or "research_fair25d_scorecard_parent_identity_mismatch"),
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": report_path.as_posix() if report_path is not None else "",
                    }
                continue
            results = _dict_or_empty(report_payload.get("results") if report_payload else None)
            if not _has_effective_fair25d_evidence(results=results, trader_types=trader_types):
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_effective_25d_evidence_insufficient",
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": report_path.as_posix() if report_path is not None else "",
                    }
                continue
            if not report_payload or any(
                not _has_expected_order_execution_semantics(
                    _dict_or_empty(results.get(f"{trader}__{int(horizon)}")).get("candidate"),
                    evaluation_target_source=target_source,
                )
                for trader in trader_types
            ):
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": "research_fair25d_execution_semantics_stale",
                        "runtime_path": runtime_path.as_posix(),
                        "offline_eval_report_path": report_path.as_posix() if report_path is not None else "",
                    }
                continue
            current_execution_identity = _validate_current_v2_execution_identity(
                replay_results=replay_results,
                lane_id="R" if target_source == POLICY_RAW_TARGET_SOURCE else "F",
                expected_days=max(0, int(horizon)),
            )
            if str(current_execution_identity.get("status") or "") != "ok":
                if first_rejection is None:
                    first_rejection = {
                        "status": "rejected",
                        "reason": str(
                            current_execution_identity.get("reason")
                            or "current_execution_identity_v2_required"
                        ),
                        "runtime_path": runtime_path.as_posix(),
                        "execution_identity": current_execution_identity,
                    }
                continue
            plan_contract = validate_research_fair25d_plan_contracts(
                plan_root=Path(effective_plan_root),
                trader_types=list(trader_types),
                horizon=int(horizon),
                window_end=window_end,
                require_seat_position_scale=True,
            )
            if str(plan_contract.get("status") or "") != "ok":
                continue
            selected = {
                "status": "ok",
                "primary_reason": str(primary_reason),
                "runtime_path": runtime_path.as_posix(),
                "replay_last_path": replay_path.as_posix(),
                "offline_eval_report_path": report_path.as_posix() if report_path is not None else "",
                "offline_eval_payload": dict(report_payload),
                "window_end": window_end,
                "alignment_mode": "formal-current",
                "evaluation_target_source": target_source,
                "account_snapshot_root": str(rolling_account.get("account_snapshot_root") or account_root),
                "account_seed_root": account_root,
                "rolling_execution_day_count": _int_or_default(rolling_account.get("execution_day_count")),
                "replay_mode": (POLICY_RAW_ORDER_REPLAY_MODE if target_source == POLICY_RAW_TARGET_SOURCE else FORMAL_CURRENT_ORDER_REPLAY_MODE),
                "execution_semantics": FORMAL_CURRENT_EXECUTION_SEMANTICS,
                "plan_contract": plan_contract,
                "replay_window_coverage_facts": dict(qualification),
                "request_fingerprint": recorded_fingerprint,
            }
            selected_window_ymd = window_ymd
            break
    if selected is not None:
        return selected
    missing_reason = "research_current_incumbents_policy_raw_fair25d_missing" if target_source == POLICY_RAW_TARGET_SOURCE else "research_current_incumbents_fair25d_missing"
    return first_rejection or {
        "status": "missing",
        "reason": missing_reason,
        "evaluation_target_source": target_source,
    }


def _validate_research_fair25d_plan_payload(
    *,
    payload: object,
    expected_day: str,
    expected_trader_type: str,
    require_seat_position_scale: bool = False,
) -> list[str]:
    """Check only immutable plan identity and replayable order/signal containers."""
    if not isinstance(payload, Mapping):
        return ["plan_payload_missing_or_invalid"]

    issues: list[str] = []
    metadata = payload.get("plan_metadata")
    if not isinstance(metadata, Mapping):
        return ["missing_plan_metadata"]
    if str(metadata.get("as_of_date") or "") != expected_day:
        issues.append("plan_metadata_as_of_date_mismatch")
    if str(metadata.get("trader_type") or "") != expected_trader_type:
        issues.append("plan_metadata_trader_type_mismatch")
    if not str(metadata.get("generator_id") or "").strip():
        issues.append("plan_metadata_missing:generator_id")

    trading_plan = payload.get("trading_plan")
    if not isinstance(trading_plan, Mapping):
        issues.append("trading_plan_not_dict")
    else:
        if "status" not in trading_plan:
            issues.append("trading_plan_missing:status")
        if not isinstance(trading_plan.get("orders"), list):
            issues.append("trading_plan_orders_not_list")

    signals = payload.get("signals")
    if not isinstance(signals, list):
        issues.append("signals_not_list")
    else:
        for index, signal in enumerate(signals):
            if not isinstance(signal, Mapping):
                issues.append(f"signals_row_not_dict:{index}")
                continue
            if not str(signal.get("symbol") or "").strip():
                issues.append(f"signals_missing:symbol:{index}")
            if "target_position" not in signal:
                issues.append(f"signals_missing:target_position:{index}")
            if require_seat_position_scale:
                if "rl_target_position_seat_local" not in signal:
                    issues.append(f"signals_missing:rl_target_position_seat_local:{index}")
                scale = signal.get("seat_to_account_position_scale")
                if not isinstance(scale, (int, float)) or not 0.0 < float(scale) <= 1.0:
                    issues.append(f"signals_invalid:seat_to_account_position_scale:{index}")
    return issues


def build_fixed_equal_seat_weights(
    *,
    cfg: _SeatAllocationConfigLike,
    trader_types: list[str],
) -> tuple[dict[str, float], JsonDict]:
    """Return fixed seat budgets; research evidence never changes production capital."""
    seat_count = int(len(trader_types))
    weights = {str(trader): 1.0 / float(seat_count) for trader in trader_types} if seat_count else {}
    research_equal_seat = str(cfg.evaluation_seat_allocation_mode or "production") == "equal_seat"
    out_diag: JsonDict = {
        "mode": "research_equal_seat" if research_equal_seat else "production_equal_seat",
        "reason": "fixed_equal_seat_budget",
        "weights": dict(weights),
        "persisted": False,
        "production_budget_version": "production_equal_seat_budget_v1",
        "evaluation_seat_allocation_mode": "equal_seat" if research_equal_seat else "production",
    }
    return weights, out_diag
