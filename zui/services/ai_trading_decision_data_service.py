"""
文件路径：zui/services/ai_trading_decision_data_service.py
文件名：ai_trading_decision_data_service.py
文件职责：按页面精确日期解析 validated A 轨 AI 业务目标和技术差异，只读且不跨日回退。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.preflight.ai_trading_decision_exchange_service import (
    build_ai_trading_decision_policy_identity,
    current_formal_plan_source_errors,
)
from zservices.preflight.ai_trading_decision_selection_contract import (
    validate_ai_execution_selection_open_timing,
    validate_ai_execution_selection_revision_commit,
)
from zui.services.ai_trading_decision_read_model import (
    build_ai_trading_decision_technical_difference_view_model,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

DEFAULT_AI_POLICY_PATH = Path("config/ai_trading_decision_policy.json")
DEFAULT_AI_RESEARCH_ROOT = Path("ai_trading/runtime")

# Explicit historical reference registration; never discover arbitrary test outputs.
_LATE_REFERENCE_SAMPLES = {
    ("2026-10-09", "2026-10-12"): "late-decision-20261012-1305",
}

_TRADERS = tuple(str(value) for value in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_REQUEST_ID_PATTERN = re.compile(r"^atd_[0-9a-f]{32}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_LEGACY_VALIDATED_DIAGNOSTIC_KEYS = frozenset(
    {"fallback_mode", "a_fallback_order_adapter"}
)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _mapping_rows(value: object) -> JsonRows | None:
    if not isinstance(value, list):
        return None
    rows: JsonRows = []
    for item in value:
        if not isinstance(item, Mapping):
            return None
        rows.append(dict(item))
    return rows


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return None
    return [str(item) for item in value]


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _content_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _file_digest(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _plan_root_digest(plan_root: Path) -> str:
    files = sorted(path for path in plan_root.glob("trading_plan_*.json") if path.is_file())
    required = {f"trading_plan_{trader}.json" for trader in _TRADERS}
    required.add("trading_plan_final.json")
    if not required.issubset({path.name for path in files}):
        return ""
    digests = {path.name: _file_digest(path) for path in files}
    if any(not digest for digest in digests.values()):
        return ""
    return _content_digest(digests)


def _project_validated_plan_read_model(plan: JsonDict) -> JsonDict:
    """Return a read-only projection without historical fallback diagnostics.

    Older validated A artifacts were created by copying the RAW continuity
    plan and retained fallback-only diagnostics.  Those artifacts are
    immutable evidence: rewriting them would invalidate their sealed digest.
    The page therefore projects only the known stale keys away and aligns
    order-count readouts with the selected plan's actual orders.  No file is
    written and no selection/account semantics are changed.
    """
    projected = _strip_legacy_validated_diagnostics(plan)
    plan_inputs = _dict_or_empty(projected.get("plan_inputs"))
    default_inputs = _dict_or_empty(plan_inputs.get("default"))
    portfolio_context = _dict_or_empty(default_inputs.get("portfolio_context"))
    account_snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    if account_snapshot and not _is_unified_a_account_snapshot(account_snapshot):
        safe_snapshot = _legacy_account_snapshot_read_model(account_snapshot)
        portfolio_context["seat_state_snapshot"] = safe_snapshot
        default_inputs["portfolio_context"] = portfolio_context
        plan_inputs["default"] = default_inputs
        projected["plan_inputs"] = plan_inputs

        trader_evidence = _dict_or_empty(projected.get("trader_evidence"))
        summary = _dict_or_empty(trader_evidence.get("seat_state_snapshot_summary"))
        summary.update(
            {
                "account_evidence_status": "legacy_inconsistent",
                "seat_count": 0,
                "seats_preview": [],
                "source_versions": {
                    "account_snapshot_version": None,
                    "budget_version": None,
                    "exposure_version": None,
                },
                "warning": (
                    "历史封存计划沿用了 F_RAW 席位快照；该证据不代表 A 统一账户事实，"
                    "仅供历史审计。"
                ),
            }
        )
        trader_evidence["seat_state_snapshot_summary"] = summary
        trader_evidence["seat_state_snapshot_summary_by_trader"] = {}
        projected["trader_evidence"] = trader_evidence
        projected["account_evidence_status"] = "legacy_inconsistent"

    diagnostics = _dict_or_empty(projected.get("diagnostics"))

    trading_plan = _dict_or_empty(projected.get("trading_plan"))
    orders = trading_plan.get("orders")
    order_rows = orders if isinstance(orders, list) else []
    order_count = len(order_rows)

    executable_orders = _dict_or_empty(diagnostics.get("executable_orders"))
    if executable_orders:
        executable_orders["order_count"] = order_count
        summary = _dict_or_empty(executable_orders.get("summary"))
        if summary:
            summary["order_count"] = order_count
            executable_orders["summary"] = summary
        diagnostics["executable_orders"] = executable_orders

    ai_adapter = _dict_or_empty(diagnostics.get("ai_target_order_adapter"))
    if ai_adapter:
        ai_adapter["order_count"] = order_count
        nested = _dict_or_empty(ai_adapter.get("order_diagnostics"))
        if nested:
            nested["order_count"] = order_count
            nested_summary = _dict_or_empty(nested.get("summary"))
            if nested_summary:
                nested_summary["order_count"] = order_count
                nested["summary"] = nested_summary
            ai_adapter["order_diagnostics"] = nested
        diagnostics["ai_target_order_adapter"] = ai_adapter

    for root_key in ("trade_gate", "trader_evidence"):
        root = _dict_or_empty(projected.get(root_key))
        summary_parent = _dict_or_empty(root.get("evidence")) if root_key == "trade_gate" else root
        summary = _dict_or_empty(summary_parent.get("plan_summary"))
        if summary:
            summary["order_count"] = order_count
            summary_parent["plan_summary"] = summary
            if root_key == "trade_gate":
                root["evidence"] = summary_parent
            projected[root_key] = root

    projected["diagnostics"] = diagnostics
    return projected


def _is_unified_a_account_snapshot(snapshot: Mapping[str, object]) -> bool:
    artifacts = _dict_or_empty(snapshot.get("artifacts"))
    seats = snapshot.get("seats")
    return (
        str(snapshot.get("account_scope") or "") == "unified_a_account"
        and isinstance(seats, Mapping)
        and set(str(key) for key in seats) == {"A"}
        and artifacts.get("team_account_exposure_last_path") is None
        and artifacts.get("team_seat_budget_last_path") is None
    )


def _legacy_account_snapshot_read_model(snapshot: Mapping[str, object]) -> JsonDict:
    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "account_scope": "legacy_inconsistent",
        "seats": {},
        "artifacts": {
            "account_snapshot_last_path": None,
            "team_account_exposure_last_path": None,
            "team_seat_budget_last_path": None,
        },
    }


def _strip_legacy_validated_diagnostics(value: object) -> JsonDict:
    """Project a validated A plan without historical fallback-only keys.

    Historical bundles may contain the old keys below at different nesting
    levels because the former RAW-copy path assembled several diagnostic
    payloads independently.  This helper is deliberately a read-only deep
    projection: it never mutates the loaded object and never writes the
    projected value back to the sealed artifact.
    """

    def project(node: object) -> object:
        if isinstance(node, Mapping):
            return {
                str(key): project(child)
                for key, child in node.items()
                if str(key) not in _LEGACY_VALIDATED_DIAGNOSTIC_KEYS
            }
        if isinstance(node, list):
            return [project(child) for child in node]
        return node

    projected = project(value)
    return dict(projected) if isinstance(projected, Mapping) else {}


def _load_selected_plan(
    *,
    research_root: Path,
    plan_date: str,
    execution_date: str,
    selection_source: str,
    request_id: str,
    ai_input_fingerprint: str,
    policy_version: str,
    validated_alpha_eligible: bool | None = None,
) -> tuple[JsonDict | None, JsonDict, list[str]]:
    selection_path = research_root / "execution_selections" / "A" / f"{execution_date}.json"
    selection = _read_json_dict(selection_path)
    if selection is None:
        return None, {}, ["ai_execution_selection_missing_or_invalid"]
    errors: list[str] = []
    if str(selection.get("schema_version") or "") != "ai_trading_decision_execution_selection_v1":
        errors.append("ai_execution_selection_schema_invalid")
    if (
        str(selection.get("status") or "") != "sealed"
        or selection.get("research_only") is not True
        or str(selection.get("track_id") or "") != "A"
        or selection.get("immutable") is not True
    ):
        errors.append("ai_execution_selection_boundary_invalid")
    if str(selection.get("plan_date") or "") != plan_date:
        errors.append("ai_execution_selection_plan_date_mismatch")
    if str(selection.get("execution_date") or "") != execution_date:
        errors.append("ai_execution_selection_execution_date_mismatch")
    if str(selection.get("selection_source") or "") != selection_source:
        errors.append("ai_execution_selection_source_mismatch")
    epoch_payload = _read_json_dict(research_root / "accounts" / "A" / "account_epoch.json")
    expected_epoch_id = str(_dict_or_empty(epoch_payload).get("epoch_id") or "").strip()
    selection_epoch_id = str(selection.get("account_epoch_id") or "").strip()
    seed_date = str(_dict_or_empty(epoch_payload).get("seed_as_of_date") or "").strip()
    if expected_epoch_id and (
        seed_date
        and plan_date >= seed_date
        and selection_epoch_id
        not in {
            expected_epoch_id,
            (
                expected_epoch_id.removesuffix("_snapshot_v1")
                if expected_epoch_id.endswith("_snapshot_v1")
                else "__no_legacy_snapshot_epoch__"
            ),
        }
    ):
        errors.append("ai_execution_selection_account_epoch_mismatch")
    if request_id and str(selection.get("request_id") or "") != request_id:
        errors.append("ai_execution_selection_request_id_mismatch")
    if ai_input_fingerprint and str(selection.get("ai_input_fingerprint") or "") != ai_input_fingerprint:
        errors.append("ai_execution_selection_fingerprint_mismatch")
    if policy_version and str(selection.get("policy_version") or "") != policy_version:
        errors.append("ai_execution_selection_policy_version_mismatch")
    revision_error = validate_ai_execution_selection_revision_commit(
        research_root=research_root,
        selection=selection,
    )
    if revision_error is not None:
        errors.append(revision_error)

    selected_relative = Path(str(selection.get("selected_plan_path") or ""))
    expected_relative = (
        Path("plans") / "A" / "validated" / plan_date / request_id
        if selection_source == "validated"
        else Path("plans") / "A" / "fallback" / plan_date
    )
    if (
        not selected_relative.as_posix()
        or selected_relative.is_absolute()
        or ".." in selected_relative.parts
        or selected_relative != expected_relative
    ):
        errors.append("ai_execution_selection_plan_path_invalid")
    plan_root = research_root / expected_relative
    root_digest = _plan_root_digest(plan_root)
    if not root_digest or root_digest != str(selection.get("selected_plan_content_digest") or ""):
        errors.append("ai_execution_selection_plan_content_changed")
    selected_plan = _read_json_dict(plan_root / "trading_plan_final.json")
    if selected_plan is None:
        errors.append("ai_selected_plan_missing_or_invalid")
    else:
        shadow = _dict_or_empty(selected_plan.get("shadow_plan"))
        metadata = _dict_or_empty(selected_plan.get("plan_metadata"))
        trading_plan = _dict_or_empty(selected_plan.get("trading_plan"))
        expected_kind = "a_validated" if selection_source == "validated" else "a_fallback"
        if (
            selected_plan.get("research_only") is not True
            or str(selected_plan.get("track_id") or "") != "A"
            or str(shadow.get("schema_version") or "") != "ai_trading_decision_shadow_plan_v1"
            or str(shadow.get("as_of_date") or "") != plan_date
            or str(shadow.get("plan_kind") or "") != expected_kind
            or str(metadata.get("as_of_date") or "") != plan_date
            or not isinstance(trading_plan.get("orders"), list)
            or not isinstance(selected_plan.get("signals"), list)
        ):
            errors.append("ai_selected_plan_contract_invalid")
        if selection_source == "validated" and (
            str(shadow.get("request_id") or "") != request_id
            or str(shadow.get("ai_input_fingerprint") or "") != ai_input_fingerprint
            or str(shadow.get("policy_version") or "") != policy_version
        ):
            errors.append("ai_selected_plan_identity_mismatch")
    if errors:
        return None, selection, errors
    if selected_plan is None:
        return None, selection, ["ai_selected_plan_missing_or_invalid"]
    if selection_source == "validated":
        # Historical diagnostics can be projected, but execution permission
        # requires both the sealed selection and the final plan, as in accounting.
        selected_plan = _project_validated_plan_read_model(selected_plan)
        selected_plan["alpha_eligible"] = (
            validated_alpha_eligible
            if validated_alpha_eligible is not None
            else selection.get("alpha_eligible") is not False
        )
    return selected_plan, selection, []


def _valid_iso_date(value: str) -> bool:
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _unavailable(*, as_of_date: str, blockers: list[str]) -> JsonDict:
    return {
        "status": "unavailable",
        "enabled": False,
        "as_of_date": as_of_date,
        "research_only": True,
        "blockers": sorted(set(blockers)),
        "target_rows": [],
        "technical_difference": {},
        "source_paths": {},
    }


def _current_policy_identity(
    *,
    policy: Mapping[str, object],
    policy_path: Path,
) -> JsonDict:
    """Resolve current policy identity; bundle identity is best-effort and fail-closed."""
    identity: JsonDict = {
        "policy_version": str(policy.get("policy_version") or ""),
        "policy_sha256": _content_digest(policy),
        "bundle_sha256": None,
    }
    if policy_path.parent.name != "config":
        return identity
    try:
        bundle_identity = build_ai_trading_decision_policy_identity(
            project_root=policy_path.parent.parent,
            policy_path=policy_path,
        )
    except (OSError, ValueError, TypeError):
        return identity
    identity["bundle_sha256"] = bundle_identity.get("bundle_sha256")
    return identity


def _outbox_matches_current_policy(
    *,
    envelope: Mapping[str, object],
    current_identity: Mapping[str, object],
) -> bool:
    frozen_policy = _dict_or_empty(envelope.get("policy"))
    if str(frozen_policy.get("policy_version") or "") != str(
        current_identity.get("policy_version") or ""
    ):
        return False
    if str(envelope.get("policy_sha256") or "") != str(
        current_identity.get("policy_sha256") or ""
    ):
        return False
    frozen_bundle = _dict_or_empty(envelope.get("bundle"))
    frozen_bundle_sha = str(frozen_bundle.get("bundle_sha256") or "")
    expected_bundle_sha = str(current_identity.get("bundle_sha256") or "")
    if frozen_bundle_sha:
        return bool(expected_bundle_sha) and frozen_bundle_sha == expected_bundle_sha
    return not expected_bundle_sha


def _verified_outbox_digest(envelope: Mapping[str, object]) -> str | None:
    content = dict(envelope)
    recorded_digest = str(content.pop("outbox_sha256", None) or "")
    if _SHA256_PATTERN.fullmatch(recorded_digest) and recorded_digest == _content_digest(content):
        return recorded_digest
    return None


def _build_no_ai_plan_failure_audit(
    *, research_root: Path, plan_date: str, execution_date: str
) -> JsonRows:
    """Read exact-clock request results without assigning an anonymous selection."""
    rows: JsonRows = []
    for path in sorted((research_root / "outbox").glob("atd_*.json")):
        envelope = _dict_or_empty(_read_json_dict(path))
        request_id = str(envelope.get("request_id") or "")
        compact = _dict_or_empty(envelope.get("compact_request"))
        clock = _dict_or_empty(compact.get("decision_clock"))
        if (
            not _REQUEST_ID_PATTERN.fullmatch(request_id)
            or request_id != path.stem
            or envelope.get("as_of_date") != plan_date
            or clock.get("as_of_date") != plan_date
            or clock.get("execution_date") != execution_date
        ):
            continue
        recorded_digest = _verified_outbox_digest(envelope)
        if recorded_digest is None:
            continue
        inbox = research_root / "inbox" / request_id
        runner = _dict_or_empty(_read_json_dict(inbox / "runner_receipt.json"))
        runner_bound = (
            runner.get("request_id") == request_id
            and runner.get("outbox_sha256") == recorded_digest
            and runner.get("outbox_file_sha256") == _file_digest(path)
        )
        validator = _dict_or_empty(_read_json_dict(inbox / "validator_receipt.json"))
        validator_bound = validator.get("request_id") == request_id
        rows.append({
            "request_id": request_id,
            "runner_status": str(runner.get("status") or "unknown") if runner_bound else "unknown",
            "failure_reason": str(runner.get("failure_reason") or "") if runner_bound else "",
            "validator_status": str(validator.get("status") or "unknown") if validator_bound else "unknown",
            "validator_errors": (_string_list(validator.get("errors")) or []) if validator_bound else [],
        })
    return rows


def _read_late_reference(
    *, research_root: Path, plan_date: str, execution_date: str
) -> JsonDict:
    """Read one registered diagnostic without upgrading the daily selection."""
    sample_name = _LATE_REFERENCE_SAMPLES.get((plan_date, execution_date))
    if sample_name is None:
        return {}
    sample_root = research_root.parent / "test" / sample_name
    provenance = _dict_or_empty(_read_json_dict(sample_root / "sample_provenance.json"))
    receipt = _dict_or_empty(_read_json_dict(sample_root / "sample_receipt.json"))
    validation = _dict_or_empty(_read_json_dict(sample_root / "sample_validation.json"))
    response = _dict_or_empty(_read_json_dict(sample_root / "response.raw.json"))
    original_id = str(provenance.get("original_request_id") or "")
    request_id = str(provenance.get("new_request_id") or "")
    if not _REQUEST_ID_PATTERN.fullmatch(original_id) or not _REQUEST_ID_PATTERN.fullmatch(request_id):
        return {}
    original_path = research_root / "outbox" / f"{original_id}.json"
    original = _dict_or_empty(_read_json_dict(original_path))
    original_clock = _dict_or_empty(_dict_or_empty(original.get("compact_request")).get("decision_clock"))
    hashes = _dict_or_empty(provenance.get("runtime_hashes_before"))
    original_hash = hashes.get(f"ai_trading/runtime/outbox/{original_id}.json")
    if (
        provenance.get("original_input_date") != plan_date
        or provenance.get("original_execution_date") != execution_date
        or original.get("request_id") != original_id
        or original.get("as_of_date") != plan_date
        or original_clock.get("as_of_date") != plan_date
        or original_clock.get("execution_date") != execution_date
        or not original_hash
        or original_hash != _file_digest(original_path)
        or not _SHA256_PATTERN.fullmatch(str(response.get("ai_input_fingerprint") or ""))
        or response.get("ai_input_fingerprint") != original.get("ai_input_fingerprint")
        or receipt.get("original_request_id") != original_id
        or receipt.get("request_id") != request_id
        or receipt.get("completed") is not True
        or receipt.get("exit_code") != 0
        or response.get("status") != "ready"
        or validation.get("schema_and_business_valid") is not True
        or validation.get("errors") != []
        or validation.get("response_status") != "ready"
        or any(
            item.get("sample_kind") != "late_frozen_input_reference"
            or item.get("research_only") is not True
            or item.get("execution_allowed") is not False
            or item.get("alpha_eligible") is not False
            for item in (provenance, receipt, validation)
        )
    ):
        return {}
    try:
        started = datetime.fromisoformat(str(receipt.get("started_at") or ""))
        finished = datetime.fromisoformat(str(receipt.get("finished_at") or ""))
        if started.utcoffset() is None or finished.utcoffset() is None or started > finished:
            return {}
        finished_beijing = finished.astimezone(timezone(timedelta(hours=8)))
        if finished_beijing.date().isoformat() != execution_date or (finished_beijing.hour, finished_beijing.minute) < (9, 30):
            return {}
        if validation.get("generated_at") != receipt.get("finished_at"):
            return {}
        report_path = sample_root / "今日A轨补跑参考结果.md"
        report = report_path.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return {}
    if not report:
        return {}
    return {
        "finished_at_beijing": finished_beijing.strftime("%Y-%m-%d %H:%M:%S"),
        "request_id": request_id,
        "original_request_id": original_id,
        "report_markdown": report,
        "source_path": report_path.as_posix(),
    }


def _resolve_fallback_selection_status(
    *,
    as_of_date: str,
    research_root: Path,
) -> JsonDict | None:
    """Expose sealed failure as no plan; preserve immutable storage identities."""
    selection_root = research_root / "execution_selections" / "A"
    if not selection_root.is_dir():
        return None
    matches: list[tuple[Path, JsonDict]] = []
    for path in sorted(selection_root.glob("*.json")):
        payload = _read_json_dict(path)
        if payload is None:
            continue
        if (
            str(payload.get("plan_date") or "") == as_of_date
            and str(payload.get("selection_source") or "") == "fallback"
            and str(payload.get("track_id") or "") == "A"
            and payload.get("research_only") is True
            and payload.get("immutable") is True
        ):
            matches.append((path, payload))
    if not matches:
        return None
    if len(matches) > 1:
        return _unavailable(
            as_of_date=as_of_date,
            blockers=["ai_fallback_selection_conflict"],
        )
    path, payload = matches[0]
    selected_plan, selection, plan_errors = _load_selected_plan(
        research_root=research_root,
        plan_date=as_of_date,
        execution_date=str(payload.get("execution_date") or ""),
        selection_source="fallback",
        request_id=str(payload.get("request_id") or ""),
        ai_input_fingerprint=str(payload.get("ai_input_fingerprint") or ""),
        policy_version=str(payload.get("policy_version") or ""),
    )
    if selected_plan is None:
        return _unavailable(as_of_date=as_of_date, blockers=plan_errors)
    return {
        "status": "no_ai_plan",
        "enabled": False,
        "as_of_date": as_of_date,
        "research_only": True,
        "selection_source": "fallback",
        "source_lane": "F_RAW",
        "base_plan_source": "formal_F_raw_projection",
        "ai_call_valid": False,
        "alpha_eligible": False,
        "execution_allowed": False,
        "fallback_used": False,
        "blockers": ["ai_plan_not_generated"],
        "failure_audit": _build_no_ai_plan_failure_audit(
            research_root=research_root,
            plan_date=as_of_date,
            execution_date=str(payload.get("execution_date") or ""),
        ),
        "late_reference": _read_late_reference(
            research_root=research_root,
            plan_date=as_of_date,
            execution_date=str(payload.get("execution_date") or ""),
        ),
        "target_rows": [],
        "technical_difference": {},
        "source_paths": {
            "execution_selection": path.as_posix(),
            "selected_plan": str(selection.get("selected_plan_path") or ""),
        },
        "execution_date": payload.get("execution_date"),
        "request_id": payload.get("request_id"),
    }


def _resolve_unsealed_fallback_status(
    *,
    as_of_date: str,
    research_root: Path,
    current_policy_identity: Mapping[str, object],
    project_root: Path,
) -> JsonDict | None:
    """Expose a prepared fallback without presenting it as an executable plan."""
    fallback_root = research_root / "plans" / "A" / "fallback" / as_of_date
    final = _read_json_dict(fallback_root / "trading_plan_final.json")
    shadow = _dict_or_empty(_dict_or_empty(final).get("shadow_plan"))
    plan = _dict_or_empty(_dict_or_empty(final).get("trading_plan"))
    if (
        str(shadow.get("as_of_date") or "") != as_of_date
        or str(shadow.get("lane_id") or "") != "A"
        or str(shadow.get("plan_kind") or "") != "a_fallback"
        or str(plan.get("source") or "")
        != "f_raw_unified_a_account_projection_v1"
    ):
        return None
    matching_outboxes: list[tuple[Path, JsonDict, datetime | None]] = []
    for path in sorted((research_root / "outbox").glob("atd_*.json")):
        envelope = _read_json_dict(path)
        if envelope is None:
            continue
        request_id = str(envelope.get("request_id") or "").strip()
        if not _REQUEST_ID_PATTERN.fullmatch(request_id) or request_id != path.stem:
            continue
        if not _outbox_matches_current_policy(
            envelope=envelope,
            current_identity=current_policy_identity,
        ):
            continue
        compact = _dict_or_empty(envelope.get("compact_request"))
        clock = _dict_or_empty(compact.get("decision_clock"))
        execution_date = str(clock.get("execution_date") or "").strip()
        if (
            str(clock.get("as_of_date") or "") == as_of_date
            and _valid_iso_date(execution_date)
            and execution_date > as_of_date
            and _verified_outbox_digest(envelope) is not None
        ):
            cutoff: datetime | None = None
            raw_cutoff = str(clock.get("decision_cutoff") or "").strip()
            if raw_cutoff:
                try:
                    parsed = datetime.fromisoformat(raw_cutoff)
                except ValueError:
                    parsed = None
                if parsed is not None and parsed.tzinfo is not None:
                    cutoff = parsed
            matching_outboxes.append((path, _dict_or_empty(envelope), cutoff))
    if not matching_outboxes:
        return None
    execution_dates = {
        str(
            _dict_or_empty(
                _dict_or_empty(item[1].get("compact_request")).get("decision_clock")
            ).get("execution_date")
            or ""
        )
        for item in matching_outboxes
    }
    if len(execution_dates) != 1:
        return None
    # A plan may be frozen more than once when the formal plan is revised.
    # Keep every immutable outbox as audit evidence, but use the latest
    # timezone-aware cutoff as the sole unsealed diagnostic source.  Equal
    # cutoffs remain ambiguous and therefore fail closed.
    if len(matching_outboxes) == 1:
        selected = matching_outboxes[0]
    else:
        timed = [item for item in matching_outboxes if item[2] is not None]
        if len(timed) != len(matching_outboxes):
            return None
        latest_cutoff = max(item[2] for item in timed if item[2] is not None)
        latest = [item for item in timed if item[2] == latest_cutoff]
        if len(latest) != 1:
            return None
        selected = latest[0]
    outbox_path, outbox, _ = selected
    compact = _dict_or_empty(outbox.get("compact_request"))
    clock = _dict_or_empty(compact.get("decision_clock"))
    execution_date = str(clock.get("execution_date") or "").strip()
    selection_path = research_root / "execution_selections" / "A" / f"{execution_date}.json"
    if selection_path.exists():
        return {
            **_unavailable(
                as_of_date=as_of_date,
                blockers=["ai_execution_selection_missing_or_invalid"],
            ),
            "execution_date": execution_date,
        }
    source_errors = current_formal_plan_source_errors(
        request=compact, project_root=project_root,
    )
    if source_errors:
        return {
            **_unavailable(as_of_date=as_of_date, blockers=source_errors),
            "execution_date": execution_date,
        }
    outbox_audit = [
        {
            "request_id": str(item[1].get("request_id") or item[0].stem),
            "outbox": item[0].as_posix(),
            "decision_cutoff": str(_dict_or_empty(_dict_or_empty(item[1].get("compact_request")).get("decision_clock")).get("decision_cutoff") or ""),
            "selected_for_diagnostic": item[0] == outbox_path,
        }
        for item in matching_outboxes
    ]
    return {
        "status": "prepared_unsealed",
        "enabled": False,
        "as_of_date": as_of_date,
        "execution_date": execution_date,
        "research_only": True,
        "source_lane": "F_RAW",
        "base_plan_source": "formal_F_raw_projection",
        "ai_call_valid": False,
        "alpha_eligible": False,
        "execution_allowed": False,
        "fallback_used": False,
        "blockers": ["ai_fallback_prepared_selection_unsealed"],
        "target_rows": [],
        "technical_difference": {},
        "request_id": str(outbox.get("request_id") or ""),
        "same_day_outbox_audit": outbox_audit,
        "source_paths": {
            "fallback_plan": fallback_root.as_posix(),
            "outbox": outbox_path.as_posix(),
        },
    }


def _load_enabled_policy(path: Path) -> tuple[JsonDict | None, list[str]]:
    policy = _read_json_dict(path)
    if policy is None:
        return None, ["ai_policy_missing_or_invalid"]
    if policy.get("enabled") is not True:
        return None, ["ai_policy_disabled"]
    if str(policy.get("schema_version") or "") != "ai_trading_decision_policy_v4":
        return None, ["ai_policy_schema_invalid"]
    if not str(policy.get("policy_version") or "").strip():
        return None, ["ai_policy_version_missing"]
    return policy, []


def _outbox_compact_request(
    *,
    path: Path,
    request_id: str,
    as_of_date: str,
    fingerprint: str,
    expected_outbox_sha256: str,
    expected_policy_version: str,
) -> tuple[JsonDict | None, list[str]]:
    envelope = _read_json_dict(path)
    if envelope is None:
        return None, ["ai_outbox_missing_or_invalid"]
    errors: list[str] = []
    recorded_digest = str(envelope.get("outbox_sha256") or "")
    if _verified_outbox_digest(envelope) is None:
        errors.append("ai_outbox_digest_invalid")
    if (
        not _SHA256_PATTERN.fullmatch(expected_outbox_sha256)
        or recorded_digest != expected_outbox_sha256
    ):
        errors.append("ai_manifest_outbox_digest_mismatch")
    if str(envelope.get("request_id") or "") != request_id:
        errors.append("ai_outbox_request_id_mismatch")
    if str(envelope.get("as_of_date") or "") != as_of_date:
        errors.append("ai_outbox_as_of_date_mismatch")
    if str(envelope.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_outbox_fingerprint_mismatch")
    frozen_policy = _dict_or_empty(envelope.get("policy"))
    frozen_policy_sha256 = str(envelope.get("policy_sha256") or "")
    if str(frozen_policy.get("policy_version") or "") != expected_policy_version:
        errors.append("ai_outbox_policy_version_mismatch")
    if not _SHA256_PATTERN.fullmatch(frozen_policy_sha256):
        errors.append("ai_outbox_policy_sha256_invalid")
    compact = _dict_or_empty(envelope.get("compact_request"))
    clock = _dict_or_empty(compact.get("decision_clock"))
    if str(compact.get("status") or "") != "ready":
        errors.append("ai_compact_request_not_ready")
    if compact.get("research_only") is not True or str(compact.get("track_id") or "") != "A":
        errors.append("ai_compact_request_boundary_invalid")
    if str(clock.get("as_of_date") or "") != as_of_date:
        errors.append("ai_compact_request_as_of_date_mismatch")
    if str(compact.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_compact_request_fingerprint_mismatch")
    return (None, errors) if errors else (compact, [])


def _build_target_rows(target: Mapping[str, object]) -> tuple[JsonRows, list[str]]:
    errors: list[str] = []
    result: JsonRows = []
    seats = _dict_or_empty(target.get("seats"))
    if set(seats) != set(_TRADERS):
        return [], ["ai_target_trader_coverage_invalid"]
    for trader in _TRADERS:
        seat = _dict_or_empty(seats.get(trader))
        source = str(seat.get("decision_source") or "")
        status = str(seat.get("status") or "")
        rejection_reasons = _string_list(seat.get("rejection_reasons"))
        rows = _mapping_rows(seat.get("targets"))
        if rejection_reasons is None or rows is None:
            errors.append(f"ai_target_seat_invalid:{trader}")
            continue
        observed: set[str] = set()
        for index, row in enumerate(rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("target_position_seat_local"))
            if (
                not symbol
                or symbol in observed
                or position is None
                or not 0.0 <= position <= 1.0
            ):
                errors.append(f"ai_target_row_invalid:{trader}:{index}")
                continue
            observed.add(symbol)
            result.append(
                {
                    "trader": trader,
                    "symbol": symbol,
                    "target_position_seat_local": position,
                    "compiler_status": status,
                    "decision_source": source,
                    "not_adopted_reasons": list(rejection_reasons),
                }
            )
    return result, errors


def _resolve_candidate(
    *,
    candidate_dir: Path,
    as_of_date: str,
    research_root: Path,
    formal_plan: Mapping[str, object],
) -> tuple[JsonDict | None, list[str]]:
    request_id = candidate_dir.name
    if not _REQUEST_ID_PATTERN.fullmatch(request_id):
        return None, ["ai_request_id_invalid"]
    manifest_path = candidate_dir / "manifest.json"
    target_path = candidate_dir / "target_portfolio.json"
    response_path = candidate_dir / "response.validated.json"
    validator_receipt_path = research_root / "inbox" / request_id / "validator_receipt.json"
    manifest = _read_json_dict(manifest_path)
    target = _read_json_dict(target_path)
    response = _read_json_dict(response_path)
    validator_receipt = _read_json_dict(validator_receipt_path)
    if manifest is None or target is None or response is None:
        return None, ["ai_validated_bundle_missing_or_invalid"]

    errors: list[str] = []
    if str(manifest.get("schema_version") or "") != "ai_trading_decision_research_manifest_v1":
        errors.append("ai_manifest_schema_invalid")
    if str(manifest.get("status") or "") != "validated" or manifest.get("research_only") is not True:
        errors.append("ai_manifest_not_validated_research")
    if str(manifest.get("request_id") or "") != request_id:
        errors.append("ai_manifest_request_id_mismatch")
    if str(manifest.get("as_of_date") or "") != as_of_date:
        errors.append("ai_manifest_as_of_date_mismatch")
    historical_policy_version = str(manifest.get("policy_version") or "").strip()
    if not historical_policy_version:
        errors.append("ai_manifest_policy_version_missing")
    if str(manifest.get("target_portfolio_sha256") or "") != _content_digest(target):
        errors.append("ai_target_digest_mismatch")
    if str(manifest.get("response_sha256") or "") != _content_digest(response):
        errors.append("ai_response_digest_mismatch")

    fingerprint = str(manifest.get("ai_input_fingerprint") or "")
    manifest_outbox_sha256 = str(manifest.get("outbox_sha256") or "")
    if not _SHA256_PATTERN.fullmatch(fingerprint):
        errors.append("ai_manifest_fingerprint_invalid")
    if not _SHA256_PATTERN.fullmatch(manifest_outbox_sha256):
        errors.append("ai_manifest_outbox_digest_invalid")
    if str(target.get("schema_version") or "") != "ai_research_target_plan_v1":
        errors.append("ai_target_schema_invalid")
    if str(target.get("track_id") or "") != "A" or target.get("research_only") is not True:
        errors.append("ai_target_boundary_invalid")
    if str(target.get("status") or "") not in {"ready", "partial"}:
        errors.append("ai_target_status_not_displayable")
    target_clock = _dict_or_empty(target.get("decision_clock"))
    if str(target_clock.get("as_of_date") or "") != as_of_date:
        errors.append("ai_target_as_of_date_mismatch")
    if str(target.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_target_fingerprint_mismatch")
    if str(response.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_response_fingerprint_mismatch")
    if validator_receipt is None:
        errors.append("ai_validator_receipt_missing_or_invalid")
    else:
        if str(validator_receipt.get("status") or "") != "validated":
            errors.append("ai_validator_receipt_not_validated")
        if str(validator_receipt.get("request_id") or "") != request_id:
            errors.append("ai_validator_receipt_request_id_mismatch")
    if errors:
        return None, errors

    compact, outbox_errors = _outbox_compact_request(
        path=research_root / "outbox" / f"{request_id}.json",
        request_id=request_id,
        as_of_date=as_of_date,
        fingerprint=fingerprint,
        expected_outbox_sha256=manifest_outbox_sha256,
        expected_policy_version=historical_policy_version,
    )
    if compact is None:
        return None, outbox_errors
    compact_clock = _dict_or_empty(compact.get("decision_clock"))
    execution_date = str(compact_clock.get("execution_date") or "")
    if not _valid_iso_date(execution_date) or execution_date <= as_of_date:
        return None, ["ai_compact_request_execution_date_invalid"]
    decision_timing = str(manifest.get("decision_timing") or "premarket")
    alpha_eligible = manifest.get("alpha_eligible")
    selected_plan, selection, selected_plan_errors = _load_selected_plan(
        research_root=research_root,
        plan_date=as_of_date,
        execution_date=execution_date,
        selection_source="validated",
        request_id=request_id,
        ai_input_fingerprint=fingerprint,
        policy_version=historical_policy_version,
        validated_alpha_eligible=alpha_eligible is not False,
    )
    if selected_plan is None:
        return None, selected_plan_errors
    if str(selection.get("decision_timing") or "") == "authorized_rerun":
        decision_timing = "authorized_rerun"
    execution_timing_error = validate_ai_execution_selection_open_timing(
        research_root=research_root,
        selection={**selection, "decision_timing": decision_timing},
    )
    execution_allowed = (
        selection.get("execution_allowed") is True
        and selected_plan.get("execution_allowed") is True
        and execution_timing_error is None
    )
    evidence = _dict_or_empty(manifest.get("research_evidence"))
    runner = _dict_or_empty(manifest.get("runner_identity"))
    model_input = _dict_or_empty(compact.get("model_input"))
    supplied_evidence = _dict_or_empty(model_input.get("evidence"))
    event_risk = _dict_or_empty(supplied_evidence.get("event_risk"))
    runner_receipt = _read_json_dict(
        research_root / "inbox" / request_id / "runner_receipt.json"
    )
    event_scan_status = None
    if (
        event_risk.get("scan_due") is True
        and runner_receipt is not None
        and runner_receipt.get("request_id") == request_id
        and runner_receipt.get("status") == "success"
        and runner_receipt.get("schema_version") == "ai_trading_decision_runner_receipt_v2"
    ):
        tool_names = runner_receipt.get("tool_names")
        activity_status = runner_receipt.get("tool_activity_status")
        if activity_status == "none_observed" and tool_names == []:
            event_scan_status = "not_observed"
        elif activity_status == "observed" and isinstance(tool_names, list):
            if all(isinstance(name, str) for name in tool_names):
                event_tools = {
                    "share_float", "stk_holdertrade", "repurchase", "anns_d",
                    "stk_shock", "stk_high_shock", "stk_alert", "forecast",
                    "express", "cn_schedule", "news",
                }
                event_scan_status = "attempted" if any(
                    name == "web_search" or (
                        name.startswith("tushareMcp.")
                        and name.rsplit(".", 1)[-1] in event_tools
                    )
                    for name in tool_names
                ) else "not_observed"
    external_count = evidence.get("external_evidence_count")
    tool_count = runner.get("tool_call_count")
    research_activity: JsonDict = {
        "external_evidence_count": external_count
        if isinstance(external_count, int) and not isinstance(external_count, bool) and external_count >= 0
        else None,
        "capture_time": str(evidence.get("capture_time") or "").strip() or None,
        "capture_time_scope": str(evidence.get("capture_time_scope") or "").strip()
        or None,
        "exact_tool_capture_time": str(
            evidence.get("exact_tool_capture_time") or ""
        ).strip()
        or None,
        "tool_call_count": tool_count
        if isinstance(tool_count, int) and not isinstance(tool_count, bool) and tool_count >= 0
        else None,
        "event_scan_due": event_risk.get("scan_due")
        if isinstance(event_risk.get("scan_due"), bool)
        else None,
        "event_scan_status": event_scan_status,
    }
    technical = build_ai_trading_decision_technical_difference_view_model(
        formal_plan=formal_plan,
        compact_request=compact,
        validated_ai_response=response,
        compiler_target=target,
    )
    # Technical difference is a nested, no-write research diagnostic. Its gaps
    # remain visible to the page without invalidating the already validated AI
    # target, sealed selection, or execution plan.
    target_rows, target_errors = _build_target_rows(target)
    if target_errors:
        return None, target_errors
    return {
        "status": "ready",
        "enabled": True,
        "as_of_date": as_of_date,
        "request_id": request_id,
        "research_only": True,
        "policy_version": historical_policy_version,
        "validated_at": manifest.get("validated_at"),
        "execution_date": execution_date,
        "selection_source": selection.get("selection_source"),
        # ``status=ready`` means the historical AI material is internally
        # readable.  It does not by itself grant execution permission.  Keep
        # that boundary explicit for read-only consumers so legacy sealed
        # selections cannot be mistaken for executable plans.
        "execution_allowed": execution_allowed,
        "execution_boundary_status": (
            "allowed"
            if execution_allowed
            else execution_timing_error
            if execution_timing_error is not None
            else "missing"
            if "execution_allowed" not in selection
            or "execution_allowed" not in selected_plan
            else "denied"
        ),
        "decision_timing": decision_timing,
        "alpha_eligible": alpha_eligible is not False,
        "incident_recovery": _dict_or_empty(manifest.get("incident_recovery")),
        "ai_input_fingerprint": fingerprint,
        "diagnostics": _dict_or_empty(target.get("diagnostics")),
        "target_rows": target_rows,
        "selected_plan": selected_plan,
        "technical_difference": technical,
        "research_activity": research_activity,
        "source_paths": {
            "manifest": manifest_path.as_posix(),
            "target": target_path.as_posix(),
            "response": response_path.as_posix(),
            "execution_selection": (
                research_root / "execution_selections" / "A" / f"{execution_date}.json"
            ).as_posix(),
            "selected_plan": str(selection.get("selected_plan_path") or ""),
        },
    }, []


def resolve_ai_trading_decision_research_view_for_date(
    *,
    as_of_date: str,
    formal_plan: Mapping[str, object],
    policy_path: str | Path = DEFAULT_AI_POLICY_PATH,
    research_root: str | Path = DEFAULT_AI_RESEARCH_ROOT,
    project_root: str | Path = Path("."),
) -> JsonDict:
    """Resolve one exact-date validated A view; never use a latest or cross-date fallback."""
    requested_date = str(as_of_date or "").strip()
    if not _valid_iso_date(requested_date):
        return _unavailable(as_of_date=requested_date, blockers=["ai_as_of_date_invalid"])
    policy, policy_errors = _load_enabled_policy(Path(policy_path))
    if policy is None:
        return _unavailable(as_of_date=requested_date, blockers=policy_errors)
    formal_metadata = _dict_or_empty(formal_plan.get("plan_metadata"))
    if str(formal_metadata.get("as_of_date") or "") != requested_date:
        return _unavailable(
            as_of_date=requested_date,
            blockers=["formal_plan_as_of_date_mismatch"],
        )

    root = Path(research_root)
    current_policy_identity = _current_policy_identity(
        policy=policy,
        policy_path=Path(policy_path),
    )
    fallback = _resolve_fallback_selection_status(
        as_of_date=requested_date,
        research_root=root,
    )
    unsealed_fallback = _resolve_unsealed_fallback_status(
        as_of_date=requested_date,
        research_root=root,
        current_policy_identity=current_policy_identity,
        project_root=Path(project_root),
    )
    date_root = root / "history" / requested_date
    if not date_root.is_dir():
        if fallback is not None:
            return fallback
        if unsealed_fallback is not None:
            return unsealed_fallback
        return _unavailable(
            as_of_date=requested_date,
            blockers=["ai_exact_date_history_missing"],
        )
    candidates: list[JsonDict] = []
    observed_errors: list[str] = []
    for candidate_dir in sorted(path for path in date_root.iterdir() if path.is_dir()):
        candidate, errors = _resolve_candidate(
            candidate_dir=candidate_dir,
            as_of_date=requested_date,
            research_root=root,
            formal_plan=formal_plan,
        )
        if candidate is not None:
            candidates.append(candidate)
        else:
            observed_errors.extend(errors)
    if not candidates:
        if fallback is not None:
            return fallback
        if unsealed_fallback is not None:
            return unsealed_fallback
        return _unavailable(
            as_of_date=requested_date,
            blockers=observed_errors or ["ai_exact_date_validated_target_missing"],
        )
    candidates.sort(
        key=lambda item: (
            str(item.get("validated_at") or ""),
            str(item.get("request_id") or ""),
        )
    )
    return candidates[-1]


__all__ = [
    "DEFAULT_AI_POLICY_PATH",
    "DEFAULT_AI_RESEARCH_ROOT",
    "resolve_ai_trading_decision_research_view_for_date",
]
