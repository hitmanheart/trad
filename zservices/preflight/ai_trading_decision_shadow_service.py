"""
文件路径：zservices/preflight/ai_trading_decision_shadow_service.py
文件名：ai_trading_decision_shadow_service.py
文件职责：编排隔离的 A AI 业务轨与 R 对照轨日级计划、连续账户和 A 计划封存。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import try_acquire_process_lock
from zservices.preflight.ai_stock_watch_service import run_ai_stock_watch_maintenance
from zservices.preflight.ai_trading_decision_exchange_service import (
    AI_TEST_ROOT,
    DEFAULT_POLICY_PATH,
    DEFAULT_RESEARCH_ROOT,
    _premarket_window,
    _runner_finished_after_premarket_deadline,
    build_ai_trading_decision_outbox_envelope,
    load_ai_trading_decision_policy,
    publish_ai_trading_decision_outbox,
    validate_and_publish_ai_trading_decision_response,
)
from zservices.preflight.ai_trading_decision_request_service import (
    AI_REQUEST_SCHEMA_VERSION,
    TradingCalendarLike,
    _resolve_next_trading_day,
    build_ai_trading_decision_account_input,
    build_ai_trading_decision_request,
)
from zservices.preflight.ai_trading_decision_selection_contract import (
    validate_ai_execution_selection_open_timing,
    validate_ai_execution_selection_revision_commit,
)
from zservices.trading.ai_trading_decision_fallback_compiler import (
    AI_TRADING_DECISION_FALLBACK_COMPILER_VERSION,
    _sum_positive_order_values,
    compile_f_raw_unified_a_fallback_payloads,
)
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import (
    build_named_seat_execution_market_snapshot,
    missing_execution_order_limits,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    _unified_a_receipt_summary,
    append_prior_plan_fills_and_build_next_account_config,
    build_account_config_from_rolling_snapshot,
    carry_forward_research_account_snapshot,
    load_unified_a_execution_receipt,
    prepare_rolling_research_account,
    validate_rolling_research_account_snapshot_provenance,
)
from zservices.trading.replay.index_service import build_replay_plan_generation_config
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    build_executable_orders_from_signals,
    build_plan_summary,
    build_signals_summary,
    build_trade_gate_fact,
    build_trader_evidence_snapshot,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_SHADOW_PLAN_SCHEMA_VERSION = "ai_trading_decision_shadow_plan_v1"
AI_EXECUTION_SELECTION_SCHEMA_VERSION = "ai_trading_decision_execution_selection_v1"
AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION = "ai_trading_decision_shadow_finalize_receipt_v1"
AI_SHADOW_PREPARE_INCIDENT_SCHEMA_VERSION = "ai_trading_decision_prepare_incident_v1"
AI_SHADOW_PREPARE_STAGE = "shadow_prepare"
AI_SHADOW_VALIDATION_INCIDENT_SCHEMA_VERSION = (
    "ai_trading_decision_validation_incident_v1"
)
AI_SHADOW_VALIDATION_STAGE = "shadow_validation"
AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE = "pre_execution_selection"
AI_TRACK_ID = "A"
RAW_TRACK_ID = "R"
_TRADERS = tuple(str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_REQUEST_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{7,127}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _selection_source(selection: Mapping[str, object]) -> str:
    return str(selection.get("selection_source") or "")


def _selection_allows_execution(
    selection: Mapping[str, object], *, research_root: Path | None = None
) -> bool:
    """Return whether an immutable A selection may advance the account.

    ``alpha_eligible`` is deliberately not part of this predicate: a timely
    authorized rerun may execute while remaining excluded from unbiased alpha
    attribution.  The execution boundary is fail-closed: a validated
    selection must explicitly carry ``execution_allowed=true``, and rerun
    receipts must prove the model response finished before the market open.
    Historical selections without this evidence remain audit-only.
    """
    if _selection_source(selection) != "validated" or selection.get("execution_allowed") is not True:
        return False
    if (
        str(selection.get("decision_timing") or "") == "authorized_rerun"
        or str(selection.get("revision_scope") or "") == AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE
    ):
        return research_root is not None and validate_ai_execution_selection_open_timing(
            research_root=research_root, selection=selection
        ) is None
    return True


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, dict) else None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _content_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    content = json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)


def _write_immutable_json(path: Path, payload: Mapping[str, object]) -> str:
    existing = _read_json_dict(path) if path.exists() else None
    if existing is not None:
        if _canonical_json(existing) != _canonical_json(payload):
            raise ValueError(f"immutable_json_content_conflict:{path.as_posix()}")
        return "exists"
    if path.exists():
        raise ValueError(f"immutable_json_existing_invalid:{path.as_posix()}")
    _write_json_atomic(path, payload)
    return "published"


def persist_ai_trading_decision_prepare_incident(
    *,
    project_root: str | Path,
    research_root: str | Path,
    as_of_date: str,
    stage: str,
    error: BaseException,
    source: str,
    formal_plan_path: str | Path | None,
    trace_id: str,
) -> JsonDict:
    """Persist an immutable, idempotent shadow-prepare failure event."""
    project = Path(project_root)
    research = _resolve_research_root(
        project_root=project,
        research_root=research_root,
    )
    day = _validate_iso_date(as_of_date, field="as_of_date")
    stable_content: JsonDict = {
        "schema_version": AI_SHADOW_PREPARE_INCIDENT_SCHEMA_VERSION,
        "status": "failed",
        "research_only": True,
        "stage": str(stage),
        "as_of_date": day,
        "error_type": type(error).__name__,
        "error": str(error),
        "source": str(source),
        "formal_plan_path": str(formal_plan_path or ""),
        "trace_id": str(trace_id),
    }
    incident_id = _content_digest(stable_content)
    path = research / "incidents" / "prepare" / day / f"{incident_id}.json"
    existing = _read_json_dict(path) if path.exists() else None
    if existing is not None:
        return {
            "incident_id": incident_id,
            "incident_path": path.as_posix(),
            "incident_sha256": _file_digest(path),
            "write_status": "exists",
        }
    payload: JsonDict = {
        **stable_content,
        "incident_id": incident_id,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    write_status = _write_immutable_json(path, payload)
    return {
        "incident_id": incident_id,
        "incident_path": path.as_posix(),
        "incident_sha256": _file_digest(path),
        "write_status": write_status,
    }


def persist_ai_trading_decision_validation_incident(
    *,
    project_root: str | Path,
    research_root: str | Path,
    original_request_id: str,
    error: BaseException,
    source: str,
) -> JsonDict:
    """Persist one immutable validation failure bound to its frozen request."""
    project = Path(project_root)
    research = _resolve_research_root(
        project_root=project,
        research_root=research_root,
    )
    if not _REQUEST_ID_PATTERN.fullmatch(str(original_request_id)):
        raise ValueError("ai_validation_incident_request_id_invalid")
    outbox_path = research / "outbox" / f"{original_request_id}.json"
    inbox_root = research / "inbox" / original_request_id
    response_path = inbox_root / "response.raw.json"
    receipt = _read_json_dict(inbox_root / "runner_receipt.json")
    outbox = _read_json_dict(outbox_path)
    if outbox is None or not response_path.is_file() or receipt is None:
        raise ValueError("ai_validation_incident_source_evidence_missing")
    compact_request = _dict_or_empty(outbox.get("compact_request"))
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    day = _validate_iso_date(
        str(decision_clock.get("as_of_date") or ""),
        field="as_of_date",
    )
    response_sha256 = _file_digest(response_path)
    if (
        str(outbox.get("request_id") or "") != original_request_id
        or str(outbox.get("as_of_date") or "") != day
        or str(receipt.get("request_id") or "") != original_request_id
        or str(receipt.get("status") or "") != "success"
        or str(receipt.get("response_file_sha256") or "") != response_sha256
    ):
        raise ValueError("ai_validation_incident_source_identity_invalid")
    if not str(error).strip() or not str(source).strip():
        raise ValueError("ai_validation_incident_reason_invalid")
    stable_content: JsonDict = {
        "schema_version": AI_SHADOW_VALIDATION_INCIDENT_SCHEMA_VERSION,
        "status": "failed",
        "research_only": True,
        "stage": AI_SHADOW_VALIDATION_STAGE,
        "as_of_date": day,
        "original_request_id": original_request_id,
        "error_type": type(error).__name__,
        "error": str(error),
        "source": str(source),
        "original_outbox_sha256": _file_digest(outbox_path),
        "original_response_sha256": response_sha256,
    }
    incident_id = _content_digest(stable_content)
    path = research / "incidents" / "validation" / day / f"{incident_id}.json"
    existing = _read_json_dict(path) if path.exists() else None
    if existing is not None:
        return {
            "incident_id": incident_id,
            "incident_path": path.as_posix(),
            "incident_sha256": _file_digest(path),
            "write_status": "exists",
        }
    payload: JsonDict = {
        **stable_content,
        "incident_id": incident_id,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    write_status = _write_immutable_json(path, payload)
    return {
        "incident_id": incident_id,
        "incident_path": path.as_posix(),
        "incident_sha256": _file_digest(path),
        "write_status": write_status,
    }


def _load_incident_recovery_context(
    *,
    research_root: Path,
    as_of_date: str,
    incident_id: str,
) -> JsonDict:
    if not _SHA256_PATTERN.fullmatch(str(incident_id)):
        raise ValueError("ai_incident_recovery_id_invalid")
    candidates = (
        Path("incidents") / "prepare" / as_of_date / f"{incident_id}.json",
        Path("incidents") / "validation" / as_of_date / f"{incident_id}.json",
    )
    matches = [
        (relative, _read_json_dict(research_root / relative))
        for relative in candidates
        if (research_root / relative).is_file()
    ]
    if len(matches) != 1 or matches[0][1] is None:
        raise ValueError("ai_incident_recovery_evidence_missing_or_invalid")
    relative_path, incident_value = matches[0]
    incident = dict(incident_value or {})
    stage = str(incident.get("stage") or "")
    stable_fields = (
        (
            "schema_version",
            "status",
            "research_only",
            "stage",
            "as_of_date",
            "error_type",
            "error",
            "source",
            "formal_plan_path",
            "trace_id",
        )
        if stage == AI_SHADOW_PREPARE_STAGE
        else (
            "schema_version",
            "status",
            "research_only",
            "stage",
            "as_of_date",
            "original_request_id",
            "error_type",
            "error",
            "source",
            "original_outbox_sha256",
            "original_response_sha256",
        )
    )
    stable_content = {field: incident.get(field) for field in stable_fields}
    schema_valid = (
        stage == AI_SHADOW_PREPARE_STAGE
        and str(incident.get("schema_version") or "")
        == AI_SHADOW_PREPARE_INCIDENT_SCHEMA_VERSION
        and relative_path.parts[1] == "prepare"
    ) or (
        stage == AI_SHADOW_VALIDATION_STAGE
        and str(incident.get("schema_version") or "")
        == AI_SHADOW_VALIDATION_INCIDENT_SCHEMA_VERSION
        and relative_path.parts[1] == "validation"
        and _REQUEST_ID_PATTERN.fullmatch(
            str(incident.get("original_request_id") or "")
        )
        is not None
        and _SHA256_PATTERN.fullmatch(
            str(incident.get("original_outbox_sha256") or "")
        )
        is not None
        and _SHA256_PATTERN.fullmatch(
            str(incident.get("original_response_sha256") or "")
        )
        is not None
    )
    path = research_root / relative_path
    if (
        not schema_valid
        or str(incident.get("status") or "") != "failed"
        or incident.get("research_only") is not True
        or str(incident.get("as_of_date") or "") != as_of_date
        or str(incident.get("incident_id") or "") != incident_id
        or _content_digest(stable_content) != incident_id
        or not str(incident.get("error") or "").strip()
        or not str(incident.get("observed_at") or "").strip()
    ):
        raise ValueError("ai_incident_recovery_evidence_identity_invalid")
    return {
        "schema_version": "ai_trading_decision_incident_recovery_v1",
        "mode": "authorized_rerun",
        "incident_id": incident_id,
        "incident_sha256": _file_digest(path),
        "incident_path": relative_path.as_posix(),
        "failure_stage": stage,
        "failure_reason": str(incident.get("error") or ""),
        "failure_observed_at": str(incident.get("observed_at") or ""),
        "as_of_date": as_of_date,
        "alpha_eligible": False,
    }


def prepare_ai_trading_decision_validation_rerun(
    *,
    original_request_id: str,
    error: BaseException,
    source: str,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
) -> JsonDict:
    """Create a validation incident and publish one recovery outbox."""
    project = Path(project_root)
    research = _resolve_research_root(
        project_root=project,
        research_root=research_root,
    )
    original_path = research / "outbox" / f"{original_request_id}.json"
    original = _read_json_dict(original_path)
    if original is None:
        raise ValueError("ai_validation_rerun_original_outbox_missing")
    compact_request = _dict_or_empty(original.get("compact_request"))
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    as_of_date = _validate_iso_date(
        str(decision_clock.get("as_of_date") or ""),
        field="as_of_date",
    )
    incident = persist_ai_trading_decision_validation_incident(
        project_root=project,
        research_root=research,
        original_request_id=original_request_id,
        error=error,
        source=source,
    )
    recovery = _load_incident_recovery_context(
        research_root=research,
        as_of_date=as_of_date,
        incident_id=str(incident.get("incident_id") or ""),
    )
    candidate = build_ai_trading_decision_outbox_envelope(
        compact_request=compact_request,
        project_root=project,
        policy_path=policy_path,
        incident_recovery=recovery,
    )
    original_bundle = _dict_or_empty(original.get("bundle"))
    candidate_bundle = _dict_or_empty(candidate.get("bundle"))
    if (
        candidate.get("compact_request_sha256")
        != original.get("compact_request_sha256")
        or candidate.get("policy_sha256") != original.get("policy_sha256")
        or candidate_bundle.get("bundle_sha256")
        != original_bundle.get("bundle_sha256")
    ):
        raise ValueError("ai_validation_rerun_frozen_identity_changed")
    outbox = publish_ai_trading_decision_outbox(
        compact_request=compact_request,
        project_root=project,
        policy_path=policy_path,
        research_root=research,
        incident_recovery=recovery,
    )
    return {
        "status": "prepared",
        "research_only": True,
        "original_request_id": original_request_id,
        "incident": incident,
        "incident_recovery": recovery,
        "outbox": outbox,
    }


def _resolve_path(*, project_root: Path, value: str | Path) -> Path:
    raw = str(value).strip().replace("\\", "/")
    if raw == "/app":
        return project_root
    if raw.startswith("/app/"):
        return project_root / raw[len("/app/") :]
    path = Path(value)
    return path if path.is_absolute() else project_root / path


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(parent.resolve(strict=False))
    except ValueError:
        return False
    return True


def _resolve_research_root(*, project_root: Path, research_root: str | Path) -> Path:
    root = _resolve_path(project_root=project_root, value=research_root)
    default_root = project_root / DEFAULT_RESEARCH_ROOT
    test_root = project_root / AI_TEST_ROOT
    if root.resolve(strict=False) != default_root.resolve(strict=False) and not _is_relative_to(root, test_root):
        raise ValueError("ai_shadow_research_root_outside_allowed_roots")
    forbidden = (
        project_root / "runtime_data" / "accounting",
        project_root / "reports" / "trader_plans",
        project_root / "runtime_data" / "stock_selection_history",
    )
    if any(_is_relative_to(root, item) for item in forbidden):
        raise ValueError("ai_shadow_research_root_overlaps_formal_state")
    return root


def _resolve_seed_account_root(
    *,
    project_root: Path,
    research_root: Path,
    seed_account_root: str | Path,
) -> Path:
    seed_root = _resolve_path(project_root=project_root, value=seed_account_root)
    formal_account_root = project_root / "runtime_data" / "accounting"
    if seed_root.resolve(strict=False) == formal_account_root.resolve(strict=False):
        return seed_root
    test_root = project_root / AI_TEST_ROOT
    if _is_relative_to(research_root, test_root):
        return seed_root
    raise ValueError("ai_shadow_canonical_seed_account_root_invalid")


def _validate_iso_date(value: str, *, field: str) -> str:
    text = str(value).strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field}_invalid") from exc
    return parsed.isoformat()


def _account_snapshot_path(account_root: Path, as_of_date: str) -> Path:
    return account_root / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json"


def _account_history_days(*, research_root: Path, lane_id: str, before_date: str) -> list[str]:
    history_root = research_root / "accounts" / lane_id / "account_snapshot_history"
    days: list[str] = []
    for path in history_root.glob("*_account_snapshot.json"):
        day_text = path.name[:10]
        try:
            parsed = date.fromisoformat(day_text)
        except ValueError:
            continue
        if parsed.isoformat() < before_date:
            days.append(parsed.isoformat())
    return sorted(set(days))


def _resolve_previous_as_of_date(
    *,
    research_root: Path,
    as_of_date: str,
    explicit_previous_as_of_date: str | None,
) -> str | None:
    """Advance only the current A epoch; R is a plan projection, not an account."""
    epoch = _read_json_dict(research_root / "accounts" / AI_TRACK_ID / "account_epoch.json") or {}
    seed_day = str(epoch.get("seed_as_of_date") or "")
    if seed_day and as_of_date < seed_day:
        raise ValueError("a_plan_date_before_account_epoch")
    days = _account_history_days(
        research_root=research_root,
        lane_id=AI_TRACK_ID,
        before_date=as_of_date,
    )
    if seed_day:
        days = [day for day in days if day >= seed_day]
    resolved = days[-1] if days else None
    if seed_day == as_of_date:
        if explicit_previous_as_of_date is not None:
            raise ValueError("a_seed_day_cannot_advance_previous_epoch")
        return None
    if explicit_previous_as_of_date is not None and resolved is not None and explicit_previous_as_of_date != resolved:
        raise ValueError(f"explicit_previous_as_of_date_mismatch:explicit={explicit_previous_as_of_date}:automatic={resolved}")
    if epoch and resolved is None:
        raise ValueError("a_account_history_missing_for_existing_epoch")
    return explicit_previous_as_of_date if resolved is None else resolved


def _plan_files(plan_root: Path) -> list[Path]:
    return sorted(path for path in plan_root.glob("trading_plan_*.json") if path.is_file())


def _plan_root_digest(plan_root: Path) -> str:
    files = _plan_files(plan_root)
    required = {f"trading_plan_{trader}.json" for trader in _TRADERS}
    observed = {path.name for path in files}
    missing = sorted(required - observed)
    if missing:
        raise ValueError(f"shadow_plan_files_missing:{','.join(missing)}")
    return _content_digest({path.name: _file_digest(path) for path in files})


def _plan_root_allows_execution(plan_root: Path) -> bool:
    """Return whether the selected final A plan explicitly permits execution.

    Selection receipts and plan artifacts are separate immutable boundaries.
    The receipt may be valid while the selected final payload is old or
    malformed, so the account executor must require the final payload's own
    affirmative execution flag as well.
    """
    final_payload = _read_json_dict(plan_root / "trading_plan_final.json")
    return final_payload is not None and final_payload.get("execution_allowed") is True


def _plan_order_symbols(plan_root: Path) -> list[str]:
    symbols: set[str] = set()
    for path in _plan_files(plan_root):
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"shadow_plan_invalid_json:{path.name}")
        trading_plan = _dict_or_empty(payload.get("trading_plan"))
        for row_raw in _list_or_empty(trading_plan.get("orders")):
            row = _dict_or_empty(row_raw)
            symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
            if symbol:
                symbols.add(symbol)
    return sorted(symbols)


def _formal_decision_cutoff(*, formal_plan_path: Path, as_of_date: str) -> str:
    payload = _read_json_dict(formal_plan_path)
    if payload is None:
        raise ValueError("formal_plan_missing_or_invalid")
    metadata = _dict_or_empty(payload.get("plan_metadata"))
    if str(metadata.get("as_of_date") or "") != as_of_date:
        raise ValueError("formal_plan_as_of_date_mismatch")
    cutoff = str(metadata.get("generated_at") or "").strip()
    if not cutoff:
        raise ValueError("formal_plan_decision_cutoff_missing")
    return cutoff


def _formal_market_env_evidence(*, formal_plan_path: Path, as_of_date: str) -> JsonDict:
    """Read only the formal day's already-recorded MarketEnv evidence.

    Returning an explicit unavailable payload is intentional: daily A preparation must
    use the formal plan's evidence rather than a possibly newer current pointer.
    """
    payload = _read_json_dict(formal_plan_path)
    diagnostics = _dict_or_empty(payload.get("diagnostics")) if payload is not None else {}
    evidence = _dict_or_empty(diagnostics.get("market_env"))
    evidence_date = str(evidence.get("as_of_date") or "").strip()
    if evidence and evidence_date == str(as_of_date):
        evidence = dict(evidence)
        evidence["replay_bound"] = True
        return evidence
    metadata = _dict_or_empty(payload.get("plan_metadata")) if payload is not None else {}
    metadata_evidence = _dict_or_empty(metadata.get("market_env"))
    if metadata_evidence and str(metadata_evidence.get("as_of_date") or "").strip() == str(as_of_date):
        metadata_evidence = dict(metadata_evidence)
        metadata_evidence["replay_bound"] = True
        return metadata_evidence
    return {
        "status": "unavailable",
        "as_of_date": str(as_of_date),
        "source": "formal_plan_market_env_evidence_missing",
        "replay_bound": True,
    }


def _load_policy_if_enabled(*, project_root: Path, policy_path: str | Path) -> JsonDict | None:
    policy = load_ai_trading_decision_policy(
        project_root=project_root,
        policy_path=policy_path,
    )
    return policy if policy.get("enabled") is True else None


def _current_request_account_errors(
    *,
    compact_request: Mapping[str, object],
    project_root: Path,
    research_root: Path,
) -> list[str]:
    """Check live applicability without changing the frozen request or history."""
    refs = _dict_or_empty(compact_request.get("upstream_identity_refs"))
    frozen = _dict_or_empty(refs.get("account_state"))
    if not frozen:
        return ["a_request_account_identity_missing"]
    clock = _dict_or_empty(compact_request.get("decision_clock"))
    try:
        plan_day = _validate_iso_date(str(clock.get("as_of_date") or ""), field="plan_date")
    except ValueError:
        return ["a_request_account_plan_date_invalid"]
    account_root = research_root / "accounts" / AI_TRACK_ID
    snapshot_path = _account_snapshot_path(account_root, plan_day)
    try:
        _, current, blockers = build_ai_trading_decision_account_input(
            project_root=project_root,
            a_track_account_root=account_root,
            a_track_account_snapshot_path=snapshot_path,
            as_of_date=plan_day,
        )
    except (OSError, RuntimeError, TypeError, ValueError):
        return ["a_request_account_input_unavailable"]
    if blockers:
        return blockers
    errors: list[str] = []
    # Compare the frozen exact-date state, not the entire live event log or
    # administrative epoch metadata.  Later days may append legitimate events.
    for field in (
        "epoch_id", "seed_state_digest", "snapshot_content_digest",
        "seat_state_content_digest", "source_events_sha256",
    ):
        value = frozen.get(field)
        if not isinstance(value, str) or not value or value != current.get(field):
            errors.append(f"a_request_account_identity_mismatch:{field}")
    count = frozen.get("source_event_count")
    if type(count) is not int or count < 0 or count != current.get("source_event_count"):
        errors.append("a_request_account_identity_mismatch:source_event_count")
    for field, expected in (
        ("account_root", account_root),
        ("account_snapshot_path", snapshot_path),
    ):
        value = frozen.get(field)
        try:
            matches = (
                isinstance(value, str) and bool(value.strip())
                and _resolve_path(project_root=project_root, value=value).resolve()
                == expected.resolve()
            )
        except (OSError, RuntimeError, ValueError):
            matches = False
        if not matches:
            errors.append(f"a_request_account_identity_mismatch:{field}")
    return errors


def _outbox_matches_current_policy(
    *,
    envelope: Mapping[str, object],
    project_root: Path,
    policy_path: str | Path,
) -> bool:
    """Return whether an immutable outbox is reusable by the current policy.

    The execution date alone is not an identity boundary: a policy or skill
    bundle can change after an outbox was prepared but before the premarket
    runner claims it.  Rebuild the deterministic envelope in memory and compare
    its identity fields without writing or mutating the existing outbox.
    """
    compact_request = _dict_or_empty(envelope.get("compact_request"))
    if not compact_request:
        return False
    try:
        expected = build_ai_trading_decision_outbox_envelope(
            compact_request=compact_request,
            project_root=project_root,
            policy_path=policy_path,
        )
    except (OSError, TypeError, ValueError):
        return False
    expected_bundle = _dict_or_empty(expected.get("bundle"))
    actual_bundle = _dict_or_empty(envelope.get("bundle"))
    return (
        str(envelope.get("request_id") or "")
        == str(expected.get("request_id") or "")
        and str(envelope.get("policy_sha256") or "")
        == str(expected.get("policy_sha256") or "")
        and str(actual_bundle.get("bundle_sha256") or "")
        == str(expected_bundle.get("bundle_sha256") or "")
    )


def _validate_existing_plan_root(
    *,
    plan_root: Path,
    lane_id: str,
    as_of_date: str,
    plan_kind: str,
) -> None:
    _plan_root_digest(plan_root)
    for path in _plan_files(plan_root):
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"shadow_plan_invalid_json:{path.name}")
        shadow = _dict_or_empty(payload.get("shadow_plan"))
        if (
            payload.get("research_only") is not True
            or str(payload.get("track_id") or "") != lane_id
            or str(shadow.get("as_of_date") or "") != as_of_date
            or str(shadow.get("plan_kind") or "") != plan_kind
        ):
            raise ValueError(f"shadow_plan_identity_invalid:{path.name}")


def _tag_generated_plan_root(
    *,
    plan_root: Path,
    lane_id: str,
    as_of_date: str,
    plan_kind: str,
    decision_cutoff: str,
    account_identity: Mapping[str, object],
) -> None:
    files = _plan_files(plan_root)
    required = {"trading_plan_final.json", *{f"trading_plan_{item}.json" for item in _TRADERS}}
    missing = sorted(required - {path.name for path in files})
    if missing:
        raise ValueError(f"generated_shadow_plan_files_missing:{','.join(missing)}")
    for path in files:
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"generated_shadow_plan_invalid_json:{path.name}")
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        metadata.update(
            {
                "as_of_date": as_of_date,
                "decision_cutoff": decision_cutoff,
                "plan_type": "research_shadow",
                "evaluation_track_id": lane_id,
                "account_epoch_id": str(account_identity.get("epoch_id") or ""),
            }
        )
        payload.update(
            {
                "research_only": True,
                "track_id": lane_id,
                "account_identity": dict(account_identity),
                "shadow_plan": {
                    "schema_version": AI_SHADOW_PLAN_SCHEMA_VERSION,
                    "as_of_date": as_of_date,
                    "lane_id": lane_id,
                    "plan_kind": plan_kind,
                    "immutable": True,
                },
                "plan_metadata": metadata,
            }
        )
        _write_json_atomic(path, payload)


def _publish_staged_directory(*, staging_root: Path, target_root: Path) -> None:
    if target_root.exists():
        raise ValueError(f"immutable_plan_root_conflict:{target_root.as_posix()}")
    target_root.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staging_root, target_root)


def _remove_abandoned_staging_directory(*, staging_root: Path, target_root: Path) -> None:
    if not staging_root.exists():
        return
    if target_root.exists() or staging_root.parent != target_root.parent:
        raise ValueError(f"shadow_staging_recovery_identity_invalid:{staging_root.as_posix()}")
    if not staging_root.is_dir() or not staging_root.name.startswith("."):
        raise ValueError(f"shadow_staging_recovery_path_invalid:{staging_root.as_posix()}")
    shutil.rmtree(staging_root)


def _export_formal_f_raw_plan(*, formal_plan_path: Path, target_root: Path, as_of_date: str, decision_cutoff: str) -> JsonDict:
    """Freeze the production plan payload as the research F_RAW source.

    The payload already contains diagnostics/per_trader/rl_serving_summary,
    including complete policy_raw_target_rows. No research-account generation
    is performed here; this is an immutable, provenance-preserving export.
    """
    payload = _read_json_dict(formal_plan_path)
    if payload is None:
        raise ValueError("formal_f_raw_source_missing_or_invalid")
    source_formal_plan_sha256 = _file_digest(formal_plan_path)
    source_metadata = _dict_or_empty(payload.get("plan_metadata"))
    source_date = str(source_metadata.get("as_of_date") or "")
    if source_date and source_date != as_of_date:
        raise ValueError("formal_f_raw_source_date_mismatch")
    source_cutoff = str(source_metadata.get("decision_cutoff") or "")
    if source_cutoff and source_cutoff != decision_cutoff:
        raise ValueError("formal_f_raw_source_cutoff_mismatch")
    source_shadow = _dict_or_empty(payload.get("shadow_plan"))
    source_shadow_date = str(source_shadow.get("as_of_date") or "")
    if source_shadow_date and source_shadow_date != as_of_date:
        raise ValueError("formal_f_raw_source_shadow_date_mismatch")
    if target_root.exists():
        try:
            _validate_existing_plan_root(
                plan_root=target_root,
                lane_id=RAW_TRACK_ID,
                as_of_date=as_of_date,
                plan_kind="f_raw",
            )
            for path in _plan_files(target_root):
                existing = _read_json_dict(path)
                metadata = _dict_or_empty(
                    _dict_or_empty(existing).get("plan_metadata")
                )
                if (
                    str(metadata.get("decision_cutoff") or "") != decision_cutoff
                    or str(metadata.get("source_formal_plan_sha256") or "")
                    != source_formal_plan_sha256
                ):
                    raise ValueError("formal_f_raw_source_identity_changed")
        except ValueError:
            # 旧/半成品目录不是本日事实，不能复用，也不能覆盖删除。
            # 将其保留为只读隔离证据，再原子重建同日 F_RAW。
            quarantine = target_root.with_name(f".{target_root.name}.invalid")
            suffix = 1
            while quarantine.exists():
                quarantine = target_root.with_name(f".{target_root.name}.invalid.{suffix}")
                suffix += 1
            os.replace(target_root, quarantine)
        else:
            return {
                "status": "exists",
                "path": target_root.as_posix(),
                "content_digest": _plan_root_digest(target_root),
            }
    staging_root = target_root.with_name(f".{target_root.name}.FRAW.staging")
    _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    staging_root.mkdir(parents=True, exist_ok=False)
    try:
        for name in ["trading_plan_final.json", *[f"trading_plan_{trader}.json" for trader in _TRADERS]]:
            exported = dict(payload)
            trader_name = name.removeprefix("trading_plan_").removesuffix(".json")
            diagnostics = _dict_or_empty(exported.get("diagnostics"))
            per_trader = _dict_or_empty(diagnostics.get("per_trader"))
            if trader_name in per_trader:
                diagnostics["trader"] = per_trader[trader_name]
            if trader_name in _TRADERS:
                serving = _dict_or_empty(per_trader.get(trader_name)).get("rl_serving_summary")
                serving = _dict_or_empty(serving)
                if not isinstance(serving.get("policy_raw_target_rows"), list) or not isinstance(serving.get("active_symbols"), list):
                    raise ValueError(f"formal_f_raw_rows_missing:{trader_name}")
            exported["diagnostics"] = diagnostics
            metadata = _dict_or_empty(exported.get("plan_metadata"))
            metadata.update(
                {
                    "source_lane": "F_RAW",
                    "source_formal_plan": formal_plan_path.as_posix(),
                    "source_formal_plan_sha256": source_formal_plan_sha256,
                    "as_of_date": as_of_date,
                    "decision_cutoff": decision_cutoff,
                }
            )
            exported.update(
                {
                    "research_only": True,
                    "track_id": RAW_TRACK_ID,
                    "plan_metadata": metadata,
                    "shadow_plan": {
                        "schema_version": AI_SHADOW_PLAN_SCHEMA_VERSION,
                        "as_of_date": as_of_date,
                        "lane_id": RAW_TRACK_ID,
                        "plan_kind": "f_raw",
                        "immutable": True,
                    },
                }
            )
            _write_json_atomic(staging_root / name, exported)
        _publish_staged_directory(staging_root=staging_root, target_root=target_root)
    finally:
        if staging_root.exists() and not target_root.exists():
            _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    return {"status": "published", "path": target_root.as_posix(), "content_digest": _plan_root_digest(target_root)}


def _validate_deadline_fallback_source_identity(
    *,
    research_root: Path,
    formal_plan_path: Path,
    plan_date: str,
) -> None:
    decision_cutoff = _formal_decision_cutoff(
        formal_plan_path=formal_plan_path,
        as_of_date=plan_date,
    )
    formal_sha256 = _file_digest(formal_plan_path)
    raw_root = research_root / "plans" / RAW_TRACK_ID / plan_date
    _validate_existing_plan_root(
        plan_root=raw_root,
        lane_id=RAW_TRACK_ID,
        as_of_date=plan_date,
        plan_kind="f_raw",
    )
    for path in _plan_files(raw_root):
        metadata = _dict_or_empty(_dict_or_empty(_read_json_dict(path)).get("plan_metadata"))
        if (
            str(metadata.get("decision_cutoff") or "") != decision_cutoff
            or str(metadata.get("source_formal_plan_sha256") or "") != formal_sha256
        ):
            raise ValueError("deadline_f_raw_source_identity_invalid")
    fallback_root = research_root / "plans" / AI_TRACK_ID / "fallback" / plan_date
    _validate_existing_plan_root(
        plan_root=fallback_root,
        lane_id=AI_TRACK_ID,
        as_of_date=plan_date,
        plan_kind="a_fallback",
    )
    final = _read_json_dict(fallback_root / "trading_plan_final.json")
    metadata = _dict_or_empty(_dict_or_empty(final).get("plan_metadata"))
    if (
        str(metadata.get("decision_cutoff") or "") != decision_cutoff
        or str(metadata.get("source_plan_content_digest") or "")
        != _plan_root_digest(raw_root)
    ):
        raise ValueError("deadline_a_fallback_source_identity_invalid")


def _project_raw_plan_to_ai_fallback(
    *,
    source_root: Path,
    target_root: Path,
    as_of_date: str,
    decision_cutoff: str,
    account_config: Mapping[str, object],
    account_identity: Mapping[str, object],
    account_root: Path,
    research_root: Path,
    base_generation_config: TradingPlanGenerationConfig | None,
    max_position_account: float,
    gross_exposure_account: float,
) -> JsonDict:
    """Project the production-aligned R RAW plan onto the A account.

    This deliberately reuses the frozen R RAW/trader outputs and only rebuilds
    executable orders against A's independent cash/holdings/T+1 state.
    """
    if not source_root.exists():
        raise ValueError("a_fallback_raw_source_missing")
    generation_config = base_generation_config or TradingPlanGenerationConfig()
    fallback_compiler_identity = {
        "compiler_version": AI_TRADING_DECISION_FALLBACK_COMPILER_VERSION,
        "merge_semantics": "max_by_symbol_v1",
        "generation_config_sha256": _content_digest(asdict(generation_config)),
        "max_position_account": float(max_position_account),
        "gross_exposure_account": float(gross_exposure_account),
    }
    source_plan_content_digest = _plan_root_digest(source_root)
    if target_root.exists():
        try:
            _validate_existing_plan_root(
                plan_root=target_root,
                lane_id=AI_TRACK_ID,
                as_of_date=as_of_date,
                plan_kind="a_fallback",
            )
            final = _read_json_dict(target_root / "trading_plan_final.json")
            final_payload = _dict_or_empty(final)
            final_plan = _dict_or_empty(final_payload.get("trading_plan"))
            final_metadata = _dict_or_empty(final_payload.get("plan_metadata"))
            if (
                str(final_plan.get("source") or "") != "f_raw_unified_a_account_projection_v1"
                or final_payload.get("execution_allowed") is not False
                or final_payload.get("alpha_eligible") is not False
                or _dict_or_empty(final_payload.get("account_identity")) != dict(account_identity)
                or str(final_metadata.get("decision_cutoff") or "") != decision_cutoff
                or str(final_metadata.get("source_plan_content_digest") or "") != source_plan_content_digest
                or _dict_or_empty(final_metadata.get("fallback_compiler_identity"))
                != fallback_compiler_identity
                or not _plan_root_uses_unified_a_snapshot(
                    target_root,
                    as_of_date=as_of_date,
                )
            ):
                raise ValueError("a_fallback_projection_identity_invalid")
        except ValueError:
            quarantine = target_root.with_name(f".{target_root.name}.invalid")
            suffix = 1
            while quarantine.exists():
                quarantine = target_root.with_name(f".{target_root.name}.invalid.{suffix}")
                suffix += 1
            os.replace(target_root, quarantine)
        else:
            return {
                "status": "exists",
                "path": target_root.as_posix(),
                "content_digest": _plan_root_digest(target_root),
            }
    staging_root = target_root.with_name(f".{target_root.name}.A.staging")
    _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    shutil.copytree(source_root, staging_root)
    try:
        payloads: dict[str, JsonDict] = {}
        for path in _plan_files(staging_root):
            payload = _read_json_dict(path)
            if payload is None:
                raise ValueError(f"a_fallback_raw_plan_invalid:{path.name}")
            payloads[path.name] = payload
        compiled = compile_f_raw_unified_a_fallback_payloads(
            payloads=payloads,
            traders=_TRADERS,
            as_of_date=as_of_date,
            account_config=account_config,
            generation_config=generation_config,
            max_position_account=max_position_account,
            gross_exposure_account=gross_exposure_account,
        )
        unified_a_snapshot = _build_unified_a_plan_input_seat_state_snapshot(
            account_config=account_config,
            account_root=account_root,
            research_root=research_root,
            as_of_date=as_of_date,
        )
        for filename, payload in compiled.items():
            _replace_plan_input_with_a_account_snapshot(
                payload,
                account_snapshot=unified_a_snapshot,
            )
            _write_json_atomic(staging_root / filename, payload)
        for path in _plan_files(staging_root):
            payload = _read_json_dict(path)
            if payload is None:
                raise ValueError(f"a_fallback_raw_plan_invalid:{path.name}")
            metadata = _dict_or_empty(payload.get("plan_metadata"))
            metadata.update(
                {
                    "source_lane": "F_RAW",
                    "base_plan_source": "formal_F_raw_projection",
                    "source_plan_root": source_root.as_posix(),
                    "source_plan_content_digest": source_plan_content_digest,
                    "fallback_compiler_identity": fallback_compiler_identity,
                }
            )
            payload["plan_metadata"] = metadata
            _write_json_atomic(path, payload)
        _tag_generated_plan_root(
            plan_root=staging_root,
            lane_id=AI_TRACK_ID,
            as_of_date=as_of_date,
            plan_kind="a_fallback",
            decision_cutoff=decision_cutoff,
            account_identity=account_identity,
        )
        _publish_staged_directory(staging_root=staging_root, target_root=target_root)
    finally:
        if staging_root.exists() and not target_root.exists():
            _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    return {"status": "published", "path": target_root.as_posix(), "content_digest": _plan_root_digest(target_root)}


def _selection_path(*, research_root: Path, execution_date: str) -> Path:
    return research_root / "execution_selections" / AI_TRACK_ID / f"{execution_date}.json"


def _execution_market_snapshot_path(*, research_root: Path, execution_date: str) -> Path:
    return research_root / "execution_market_snapshots" / f"{execution_date}.json"


def _research_relative_path(*, research_root: Path, path: Path) -> str:
    try:
        relative = path.resolve(strict=False).relative_to(research_root.resolve(strict=False))
    except ValueError as exc:
        raise ValueError("shadow_plan_path_outside_research_root") from exc
    return relative.as_posix()


def _validated_plan_identity(plan_root: Path) -> JsonDict:
    payload = _read_json_dict(plan_root / "trading_plan_final.json")
    if payload is None:
        raise ValueError("validated_shadow_final_plan_missing")
    shadow = _dict_or_empty(payload.get("shadow_plan"))
    request_id = str(shadow.get("request_id") or "").strip()
    fingerprint = str(shadow.get("ai_input_fingerprint") or "").strip()
    policy_version = str(shadow.get("policy_version") or "").strip()
    if (
        payload.get("research_only") is not True
        or str(payload.get("track_id") or "") != AI_TRACK_ID
        or str(shadow.get("plan_kind") or "") != "a_validated"
        or not _REQUEST_ID_PATTERN.fullmatch(request_id)
        or not _SHA256_PATTERN.fullmatch(fingerprint)
        or not policy_version
    ):
        raise ValueError("validated_shadow_plan_identity_invalid")
    return shadow


def _validated_artifact_errors(
    *,
    research_root: Path,
    plan_date: str,
    request_id: str,
) -> list[str]:
    """Require the plan's current validation evidence before A can consume it."""
    errors: list[str] = []
    manifest = _read_json_dict(research_root / "history" / plan_date / request_id / "manifest.json")
    if manifest is None:
        errors.append("history_manifest_missing_or_invalid")
    else:
        if str(manifest.get("status") or "") != "validated":
            errors.append("history_manifest_not_validated")
        if manifest.get("research_only") is not True:
            errors.append("history_manifest_not_research_only")
        if str(manifest.get("request_id") or "") != request_id:
            errors.append("history_manifest_request_id_mismatch")
        if str(manifest.get("as_of_date") or "") != plan_date:
            errors.append("history_manifest_date_mismatch")
    validator = _read_json_dict(research_root / "inbox" / request_id / "validator_receipt.json")
    if validator is None:
        errors.append("validator_receipt_missing_or_invalid")
    else:
        if str(validator.get("status") or "") != "validated":
            errors.append("validator_receipt_not_validated")
        if str(validator.get("request_id") or "") != request_id:
            errors.append("validator_receipt_request_id_mismatch")
    return errors


def _request_identity_from_outbox(
    *,
    research_root: Path,
    request_id: str,
) -> JsonDict:
    if not _REQUEST_ID_PATTERN.fullmatch(request_id):
        raise ValueError("ai_trading_decision_request_id_invalid")
    envelope = _read_json_dict(research_root / "outbox" / f"{request_id}.json")
    if envelope is None or str(envelope.get("request_id") or "") != request_id:
        raise ValueError("a_execution_selection_outbox_missing_or_invalid")
    compact = _dict_or_empty(envelope.get("compact_request"))
    clock = _dict_or_empty(compact.get("decision_clock"))
    policy = _dict_or_empty(envelope.get("policy"))
    fingerprint = str(compact.get("ai_input_fingerprint") or "")
    policy_version = str(policy.get("policy_version") or "")
    if not fingerprint or not policy_version:
        raise ValueError("a_execution_selection_outbox_identity_invalid")
    return {
        "request_id": request_id,
        "ai_input_fingerprint": fingerprint,
        "policy_version": policy_version,
        "plan_date": str(clock.get("as_of_date") or ""),
        "execution_date": str(clock.get("execution_date") or ""),
    }


def seal_ai_trading_decision_execution_selection(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    plan_date: str,
    execution_date: str,
    request_id: str | None = None,
    use_validated: bool = True,
) -> JsonDict:
    """Choose exactly one immutable A plan before advancing the A account."""
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    plan_day = _validate_iso_date(plan_date, field="plan_date")
    execution_day = _validate_iso_date(execution_date, field="execution_date")
    if execution_day <= plan_day:
        raise ValueError("execution_date_must_follow_plan_date")
    selection_path = _selection_path(research_root=research, execution_date=execution_day)
    a_epoch = _read_json_dict(research / "accounts" / AI_TRACK_ID / "account_epoch.json")
    a_epoch_id = str(_dict_or_empty(a_epoch).get("epoch_id") or "").strip()
    existing = _read_json_dict(selection_path)
    if (
        request_id is None
        and existing is not None
        and str(existing.get("decision_timing") or "") == "authorized_rerun"
        and str(existing.get("revision_scope") or "") == AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE
    ):
        # Deadline polling consumes a committed recovery, never republishes it.
        _load_sealed_selection_plan_root(
            research_root=research,
            plan_date=plan_day,
            execution_date=execution_day,
        )
        return {**existing, "write_status": "exists", "selection_path": selection_path.as_posix()}

    fallback_root = research / "plans" / AI_TRACK_ID / "fallback" / plan_day
    _validate_existing_plan_root(
        plan_root=fallback_root,
        lane_id=AI_TRACK_ID,
        as_of_date=plan_day,
        plan_kind="a_fallback",
    )
    candidate_rows: list[tuple[Path, JsonDict]] = []
    request_identity: JsonDict = {}
    if request_id is not None:
        request_identity = _request_identity_from_outbox(
            research_root=research,
            request_id=request_id,
        )
        if str(request_identity.get("plan_date") or "") != plan_day or str(request_identity.get("execution_date") or "") != execution_day:
            raise ValueError("a_execution_selection_request_clock_mismatch")
        exact_candidate = research / "plans" / AI_TRACK_ID / "validated" / plan_day / request_id
        if use_validated and exact_candidate.is_dir():
            _validate_existing_plan_root(
                plan_root=exact_candidate,
                lane_id=AI_TRACK_ID,
                as_of_date=plan_day,
                plan_kind="a_validated",
            )
            artifact_errors = _validated_artifact_errors(
                research_root=research,
                plan_date=plan_day,
                request_id=request_id,
            )
            # A rejected or stale validated artifact must never outrank the
            # deterministic fallback plan.
            if not artifact_errors:
                exact_identity = _validated_plan_identity(exact_candidate)
                if (
                    str(exact_identity.get("request_id") or "") != request_id
                    or str(exact_identity.get("ai_input_fingerprint") or "") != str(request_identity.get("ai_input_fingerprint") or "")
                    or str(exact_identity.get("policy_version") or "") != str(request_identity.get("policy_version") or "")
                ):
                    raise ValueError("validated_shadow_plan_request_identity_mismatch")
                envelope = _read_json_dict(research / "outbox" / f"{request_id}.json")
                account_errors = _current_request_account_errors(
                    compact_request=_dict_or_empty(_dict_or_empty(envelope).get("compact_request")),
                    project_root=project,
                    research_root=research,
                )
                if account_errors:
                    raise ValueError("a_execution_selection_request_account_invalid:" + ",".join(account_errors))
                candidate_rows.append((exact_candidate, exact_identity))
    elif use_validated:
        validated_day_root = research / "plans" / AI_TRACK_ID / "validated" / plan_day
        candidates = sorted(path for path in validated_day_root.iterdir() if path.is_dir()) if validated_day_root.is_dir() else []
        for candidate in candidates:
            _validate_existing_plan_root(
                plan_root=candidate,
                lane_id=AI_TRACK_ID,
                as_of_date=plan_day,
                plan_kind="a_validated",
            )
            candidate_identity = _validated_plan_identity(candidate)
            candidate_request_id = str(candidate_identity.get("request_id") or "")
            if not candidate_request_id or _validated_artifact_errors(
                research_root=research,
                plan_date=plan_day,
                request_id=candidate_request_id,
            ):
                continue
            candidate_manifest = _read_json_dict(
                research / "history" / plan_day / candidate_request_id / "manifest.json"
            ) or {}
            candidate_recovery = _dict_or_empty(candidate_manifest.get("incident_recovery"))
            if (
                str(candidate_manifest.get("decision_timing") or "") == "authorized_rerun"
                or str(candidate_recovery.get("mode") or "") == "authorized_rerun"
            ):
                # Recovery needs its own authorized revision commit; ordinary
                # deadline scans must not bypass that submission boundary.
                continue
            envelope = _read_json_dict(research / "outbox" / f"{candidate_request_id}.json")
            if _current_request_account_errors(
                compact_request=_dict_or_empty(_dict_or_empty(envelope).get("compact_request")),
                project_root=project,
                research_root=research,
            ):
                continue
            candidate_rows.append((candidate, candidate_identity))
        if len(candidate_rows) > 1:
            identities = {
                (
                    str(row.get("ai_input_fingerprint") or ""),
                    str(row.get("policy_version") or ""),
                    _plan_root_digest(path),
                )
                for path, row in candidate_rows
            }
            if len(identities) != 1:
                raise ValueError("validated_shadow_plan_candidates_conflict")
    selected_root = candidate_rows[0][0] if candidate_rows else fallback_root
    selected_identity = candidate_rows[0][1] if candidate_rows else request_identity
    source = "validated" if candidate_rows else "fallback"
    selected_manifest = _read_json_dict(
        research / "history" / plan_day / str(selected_identity.get("request_id") or "") / "manifest.json"
    ) or {}
    receipt: JsonDict = {
        "schema_version": AI_EXECUTION_SELECTION_SCHEMA_VERSION,
        "status": "sealed",
        "research_only": True,
        "track_id": AI_TRACK_ID,
        "plan_date": plan_day,
        "execution_date": execution_day,
        "selection_source": source,
        "selected_plan_path": _research_relative_path(
            research_root=research,
            path=selected_root,
        ),
        "selected_plan_content_digest": _plan_root_digest(selected_root),
        "request_id": selected_identity.get("request_id"),
        "ai_input_fingerprint": selected_identity.get("ai_input_fingerprint"),
        "policy_version": selected_identity.get("policy_version"),
        # A fallback is a continuity plan, not an AI-valid decision.  Persist
        # the distinction in every new immutable selection so downstream
        # attribution cannot infer eligibility from a missing field.
        "alpha_eligible": source == "validated" and selected_manifest.get("alpha_eligible") is not False,
        "execution_allowed": source == "validated",
        "immutable": True,
    }
    if a_epoch_id:
        receipt["account_epoch_id"] = a_epoch_id
    # A prior finalizer may have sealed the same fallback before the next
    # prepare call advances the rolling account.  The prepare-side seal has
    # no request id, while the finalizer's immutable receipt does.  Treat
    # that exact fallback identity as idempotent; a changed plan still fails
    # through the normal immutable-content check below.
    if (
        existing is not None
        and request_id is not None
        and str(existing.get("decision_timing") or "") == "authorized_rerun"
        and str(existing.get("revision_scope") or "") == AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE
        and all(existing.get(key) == value for key, value in receipt.items())
    ):
        # The committed recovery receipt is a strict superset of the normal
        # receipt. Preserve its revision provenance on exact-request retries.
        _load_sealed_selection_plan_root(
            research_root=research,
            plan_date=plan_day,
            execution_date=execution_day,
        )
        return {**existing, "write_status": "exists", "selection_path": selection_path.as_posix()}
    selected_recovery = _dict_or_empty(selected_manifest.get("incident_recovery"))
    if source == "validated" and (
        str(selected_manifest.get("decision_timing") or "") == "authorized_rerun"
        or str(selected_recovery.get("mode") or "") == "authorized_rerun"
    ):
        raise ValueError("a_execution_selection_revision_not_committed")
    if (
        request_id is None
        and existing is not None
        and str(existing.get("selection_source") or "") == "fallback"
        and all(
            existing.get(field) == receipt.get(field)
            for field in (
                "schema_version",
                "status",
                "research_only",
                "track_id",
                "plan_date",
                "execution_date",
                "selection_source",
                "selected_plan_path",
                "selected_plan_content_digest",
                "immutable",
            )
        )
    ):
        return {
            **existing,
            "write_status": "exists",
            "selection_path": selection_path.as_posix(),
        }
    write_status = _write_immutable_json(selection_path, receipt)
    return {**receipt, "write_status": write_status, "selection_path": selection_path.as_posix()}


def _validate_selection_account_epoch(
    *, research_root: Path, receipt: Mapping[str, object],
) -> None:
    epoch = _read_json_dict(research_root / "accounts" / AI_TRACK_ID / "account_epoch.json")
    expected_epoch_id = str(_dict_or_empty(epoch).get("epoch_id") or "").strip()
    seed_day = str(_dict_or_empty(epoch).get("seed_as_of_date") or "")
    receipt_epoch = str(receipt.get("account_epoch_id") or "")
    # A snapshot-seeded epoch originally published its selection receipt before
    # the ``_snapshot_v1`` suffix was added to the epoch identity.  The receipt
    # is immutable evidence and must not be rewritten; accept only that exact,
    # one-way legacy spelling while keeping every other epoch mismatch fail
    # closed.  New selections always write the full epoch id.
    legacy_snapshot_epoch_id = expected_epoch_id.removesuffix("_snapshot_v1") if expected_epoch_id.endswith("_snapshot_v1") else ""
    compatible_epoch_ids = {"", expected_epoch_id}
    if legacy_snapshot_epoch_id:
        compatible_epoch_ids.add(legacy_snapshot_epoch_id)
    if expected_epoch_id and (receipt_epoch not in compatible_epoch_ids or (not receipt_epoch and seed_day and str(receipt.get("plan_date") or "") >= seed_day)):
        raise ValueError("a_execution_selection_account_epoch_mismatch")


def _load_sealed_selection_plan_root(
    *,
    research_root: Path,
    plan_date: str,
    execution_date: str,
) -> Path:
    path = _selection_path(research_root=research_root, execution_date=execution_date)
    receipt = _read_json_dict(path)
    if receipt is None:
        raise ValueError("a_execution_selection_missing_or_invalid")
    _validate_selection_account_epoch(research_root=research_root, receipt=receipt)
    if (
        str(receipt.get("status") or "") != "sealed"
        or receipt.get("research_only") is not True
        or str(receipt.get("track_id") or "") != AI_TRACK_ID
        or str(receipt.get("plan_date") or "") != plan_date
        or str(receipt.get("execution_date") or "") != execution_date
    ):
        raise ValueError("a_execution_selection_identity_invalid")
    revision_error = validate_ai_execution_selection_revision_commit(
        research_root=research_root,
        selection=receipt,
    )
    if revision_error is not None:
        raise ValueError(revision_error)
    selected_relative = Path(str(receipt.get("selected_plan_path") or ""))
    if not selected_relative.as_posix() or selected_relative.is_absolute() or ".." in selected_relative.parts:
        raise ValueError("a_execution_selection_plan_path_invalid")
    selected = research_root / selected_relative
    if not _is_relative_to(selected, research_root):
        raise ValueError("a_execution_selection_plan_path_invalid")
    source = _selection_source(receipt)
    if source == "validated":
        request_id = str(receipt.get("request_id") or "")
        expected = research_root / "plans" / AI_TRACK_ID / "validated" / plan_date / request_id
    elif source == "fallback":
        expected = research_root / "plans" / AI_TRACK_ID / "fallback" / plan_date
    else:
        raise ValueError("a_execution_selection_source_invalid")
    if selected.resolve(strict=False) != expected.resolve(strict=False):
        raise ValueError("a_execution_selection_plan_path_invalid")
    actual_digest = _plan_root_digest(selected)
    if actual_digest != str(receipt.get("selected_plan_content_digest") or ""):
        raise ValueError("a_execution_selection_plan_content_changed")
    if source == "validated":
        errors = _validated_artifact_errors(
            research_root=research_root,
            plan_date=plan_date,
            request_id=request_id,
        )
        if errors:
            raise ValueError("a_execution_selection_validated_artifact_invalid:" + ",".join(errors))
    return selected


def _ensure_selection_for_account_advance(
    *,
    project_root: Path,
    research_root: Path,
    plan_date: str,
    execution_date: str,
) -> JsonDict:
    """Reuse a valid immutable selection before creating a new fallback."""
    selection_path = _selection_path(
        research_root=research_root,
        execution_date=execution_date,
    )
    if selection_path.is_file():
        selected_root = _load_sealed_selection_plan_root(
            research_root=research_root,
            plan_date=plan_date,
            execution_date=execution_date,
        )
        existing = _read_json_dict(selection_path)
        if existing is None:
            raise ValueError("a_execution_selection_missing_or_invalid")
        return {
            **existing,
            "selected_plan_path": _research_relative_path(
                research_root=research_root,
                path=selected_root,
            ),
            "write_status": "exists",
            "selection_resolution": "already_sealed",
            "selection_path": selection_path.as_posix(),
        }
    return seal_ai_trading_decision_execution_selection(
        project_root=project_root,
        research_root=research_root,
        plan_date=plan_date,
        execution_date=execution_date,
        request_id=None,
        use_validated=False,
    )


def _ensure_lane_account_for_day(
    *,
    project_root: Path,
    research_root: Path,
    seed_account_root: Path,
    lane_id: str,
    as_of_date: str,
    previous_as_of_date: str | None,
    execution_market_snapshot: Mapping[str, object] | None,
) -> tuple[JsonDict, JsonDict]:
    account_root = research_root / "accounts" / lane_id
    snapshot_path = _account_snapshot_path(account_root, as_of_date)
    epoch_path = account_root / "account_epoch.json"
    snapshot_complete = snapshot_path.is_file()
    receipt: JsonDict | None = None
    if snapshot_complete and lane_id == AI_TRACK_ID and previous_as_of_date is not None:
        selected_root = _load_sealed_selection_plan_root(
            research_root=research_root,
            plan_date=previous_as_of_date,
            execution_date=as_of_date,
        )
        receipt = load_unified_a_execution_receipt(
            account_root=account_root, plan_root=selected_root,
            plan_date=previous_as_of_date, execution_date=as_of_date,
        )
        if receipt is not None:
            persisted = _dict_or_empty(_read_json_dict(snapshot_path))
            evidence = _dict_or_empty(persisted.get("evidence"))
            snapshot_complete = (
                evidence.get("research_only") is True
                and evidence.get("lane_id") == AI_TRACK_ID
                and bool(persisted.get("seats"))
            )
    existing_account_config: JsonDict | None = None
    if epoch_path.is_file():
        identity_day = as_of_date if snapshot_complete else previous_as_of_date
        if identity_day is None:
            raise ValueError(f"research_account_resume_snapshot_missing:{lane_id}")
        existing_account_config = build_account_config_from_rolling_snapshot(
            account_root=account_root,
            as_of_date=identity_day,
            lane_id=lane_id,
        )
        prepared: JsonDict = {
            "status": "existing_epoch",
            "account_snapshot_root": account_root.as_posix(),
            "research_account_identity": _dict_or_empty(existing_account_config.get("research_account_identity")),
            "resumed": True,
            "facts_only": True,
        }
    else:
        prepared = prepare_rolling_research_account(
            seed_account_root=seed_account_root,
            output_root=account_root,
            first_day=as_of_date if previous_as_of_date is None else previous_as_of_date,
            lane_id=lane_id,
            # Architecture migration starts A from one verified formal snapshot;
            # it must not copy the formal event prefix into the independent A ledger.
            copy_event_prefix=False,
        )
    if snapshot_complete:
        return (
            existing_account_config or build_account_config_from_rolling_snapshot(account_root=account_root, as_of_date=as_of_date, lane_id=lane_id),
            {"status": "already_advanced", "prepared": prepared,
             **({"execution": _unified_a_receipt_summary(receipt, appended_fill_count=0)} if receipt is not None else {})},
        )
    if previous_as_of_date is None:
        raise ValueError(f"initial_research_account_snapshot_missing:{lane_id}")
    if lane_id == RAW_TRACK_ID:
        prior_plan_root = research_root / "plans" / RAW_TRACK_ID / previous_as_of_date
    else:
        _ensure_selection_for_account_advance(
            project_root=project_root,
            research_root=research_root,
            plan_date=previous_as_of_date,
            execution_date=as_of_date,
        )
        selection_path = _selection_path(
            research_root=research_root,
            execution_date=as_of_date,
        )
        selection = _read_json_dict(selection_path)
        if selection is None:
            raise ValueError("a_execution_selection_missing_or_invalid")
        # Only an explicitly validated and executable selection may advance the
        # A account.  Fallbacks and historical/incomplete validated receipts
        # are audit-only continuity artifacts; carrying the prior snapshot is
        # safer than interpreting a missing execution flag as permission.
        if not _selection_allows_execution(selection, research_root=research_root):
            account_config, execution = carry_forward_research_account_snapshot(
                account_root=research_root / "accounts" / lane_id,
                prior_snapshot_date=previous_as_of_date,
                execution_date=as_of_date,
                lane_id=lane_id,
            )
            status = (
                "carried_forward_no_ai_plan"
                if _selection_source(selection) == "fallback"
                else "carried_forward_non_executable_selection"
            )
            return account_config, {
                "status": status,
                "prepared": prepared,
                "execution": execution,
                "selection_source": _selection_source(selection),
                "execution_allowed": selection.get("execution_allowed"),
            }
        prior_plan_root = _load_sealed_selection_plan_root(
            research_root=research_root,
            plan_date=previous_as_of_date,
            execution_date=as_of_date,
        )
        if not _plan_root_allows_execution(prior_plan_root):
            account_config, execution = carry_forward_research_account_snapshot(
                account_root=research_root / "accounts" / lane_id,
                prior_snapshot_date=previous_as_of_date,
                execution_date=as_of_date,
                lane_id=lane_id,
            )
            return account_config, {
                "status": "carried_forward_non_executable_selection",
                "prepared": prepared,
                "execution": execution,
                "selection_source": _selection_source(selection),
                "execution_allowed": selection.get("execution_allowed"),
                "plan_execution_allowed": False,
            }
    account_config, execution = append_prior_plan_fills_and_build_next_account_config(
        account_root=account_root,
        prior_plan_day_root=prior_plan_root,
        prior_snapshot_date=previous_as_of_date,
        execution_date=as_of_date,
        trader_types=_TRADERS,
        lane_id=lane_id,
        execution_market_snapshot=execution_market_snapshot,
    )
    return account_config, {"status": "advanced", "prepared": prepared, "execution": execution}


def _prepare_ai_trading_decision_shadow_day_unlocked(
    *,
    as_of_date: str,
    selector_snapshot_path: str | Path,
    seed_account_root: str | Path,
    previous_as_of_date: str | None = None,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    formal_plan_path: str | Path | None = None,
    market_breadth_path: str | Path | None = None,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
    calendar_service: TradingCalendarLike | None = None,
    incident_recovery_id: str | None = None,
) -> JsonDict:
    """Prepare one F_RAW plus A day and publish the A outbox without touching formal state.

    The public wrapper below owns the per-research-root process lock.  Keeping
    the implementation unlocked makes the lock boundary explicit and keeps all
    existing data/identity validation in one place.
    """
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    day = _validate_iso_date(as_of_date, field="as_of_date")
    explicit_previous_day = _validate_iso_date(previous_as_of_date, field="previous_as_of_date") if previous_as_of_date is not None else None
    if explicit_previous_day is not None and explicit_previous_day >= day:
        raise ValueError("previous_as_of_date_must_precede_as_of_date")
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "as_of_date": day,
            "research_only": True,
            "write_performed": False,
        }
    max_position_account = _finite_float(
        policy.get("portfolio_max_position_account")
    )
    gross_exposure_account = _finite_float(
        policy.get("portfolio_gross_exposure_account")
    )
    if max_position_account is None or not 0.0 < max_position_account <= 1.0 or gross_exposure_account is None or not 0.0 < gross_exposure_account <= 1.0:
        raise ValueError("ai_policy_unified_account_limits_invalid")
    previous_day = _resolve_previous_as_of_date(
        research_root=research,
        as_of_date=day,
        explicit_previous_as_of_date=explicit_previous_day,
    )
    seed_root = _resolve_seed_account_root(
        project_root=project,
        research_root=research,
        seed_account_root=seed_account_root,
    )
    a_account_root = research / "accounts" / AI_TRACK_ID
    a_current_snapshot_present = _account_snapshot_path(a_account_root, day).is_file()
    if (a_account_root / "account_epoch.json").is_file():
        identity_day = day if a_current_snapshot_present else previous_day
        if identity_day is None:
            raise ValueError("shadow_lane_account_epoch_presence_misaligned")
        existing_config = build_account_config_from_rolling_snapshot(
            account_root=a_account_root,
            as_of_date=identity_day,
            lane_id=AI_TRACK_ID,
        )
        identity = _dict_or_empty(existing_config.get("research_account_identity"))
        if (
            identity.get("research_only") is not True
            or str(identity.get("lane_id") or "") != AI_TRACK_ID
            or not str(identity.get("seed_state_digest") or "")
        ):
            raise ValueError(
                "shadow_account_input_invalid:A:research_identity_invalid"
            )
    selector_path = _resolve_path(project_root=project, value=selector_snapshot_path)
    if not selector_path.is_file():
        raise ValueError("canonical_selector_snapshot_missing")
    formal_path = _resolve_path(
        project_root=project,
        value=formal_plan_path or f"reports/trader_plans/{day}/trading_plan_final.json",
    )
    cutoff = _formal_decision_cutoff(formal_plan_path=formal_path, as_of_date=day)
    shared_execution_market_snapshot: JsonDict | None = None
    a_prior_plan_root: Path | None = None
    # Only the A account advances from its prior A selection.  R is a
    # read-only F_RAW projection and must never be an execution dependency.
    if previous_day is not None and not a_current_snapshot_present:
        next_day = _resolve_next_trading_day(
            as_of_date=previous_day,
            calendar_service=calendar_service or get_calendar_service(),
            through_date=day,
        )
        if next_day is None:
            raise ValueError("shadow_a_trading_calendar_unavailable")
        if next_day != day:
            raise ValueError(f"shadow_a_previous_trading_day_missing:{next_day}")
        _ensure_selection_for_account_advance(
            project_root=project,
            research_root=research,
            plan_date=previous_day,
            execution_date=day,
        )
        selection = _read_json_dict(
            _selection_path(research_root=research, execution_date=day)
        )
        if selection is None:
            raise ValueError("a_execution_selection_missing_or_invalid")
        execution_allowed = _selection_allows_execution(
            selection, research_root=research
        )
        if execution_allowed:
            a_prior_plan_root = _load_sealed_selection_plan_root(
                research_root=research,
                plan_date=previous_day,
                execution_date=day,
            )

    if previous_day is not None and a_prior_plan_root is not None and _plan_root_allows_execution(a_prior_plan_root):
        prior_a_snapshot = _read_json_dict(_account_snapshot_path(a_account_root, previous_day))
        if prior_a_snapshot is None or prior_a_snapshot.get("status") != "ok":
            raise ValueError("shadow_a_prior_snapshot_not_ready")
        holding_symbols = {
            str(symbol) for symbol, raw in _dict_or_empty(prior_a_snapshot.get("positions")).items()
            if (_finite_float(_dict_or_empty(raw).get("shares")) or 0.0) > 0.0
        }
        order_symbols = set(_plan_order_symbols(a_prior_plan_root))
        execution_symbols = sorted(order_symbols | holding_symbols)
        market_snapshot_path = _execution_market_snapshot_path(
            research_root=research,
            execution_date=day,
        )
        shared_execution_market_snapshot = _read_json_dict(market_snapshot_path)
        if shared_execution_market_snapshot is None:
            if market_snapshot_path.exists():
                raise ValueError("shadow_execution_market_snapshot_invalid")
            completed_receipt = load_unified_a_execution_receipt(
                account_root=a_account_root, plan_root=a_prior_plan_root,
                plan_date=previous_day, execution_date=day,
            )
            if completed_receipt is not None:
                raise ValueError("unified_a_execution_receipt_market_snapshot_missing")
            shared_execution_market_snapshot = build_named_seat_execution_market_snapshot(
                symbols=execution_symbols,
                plan_date=previous_day,
                execution_date=day,
            )
            missing_limits = missing_execution_order_limits(
                order_symbols=order_symbols, market_snapshot=shared_execution_market_snapshot,
            )
            if missing_limits:
                raise ValueError(f"shadow_a_execution_order_limits_missing:{day}:{','.join(missing_limits)}")
            _write_immutable_json(
                market_snapshot_path,
                shared_execution_market_snapshot,
            )

    config, account_step = _ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=seed_root,
        lane_id=AI_TRACK_ID,
        as_of_date=day,
        previous_as_of_date=previous_day,
        execution_market_snapshot=shared_execution_market_snapshot,
    )
    account_configs: dict[str, JsonDict] = {
        RAW_TRACK_ID: {"research_only": True, "source_lane": "F_RAW"},
        AI_TRACK_ID: config,
    }
    account_steps: dict[str, JsonDict] = {
        RAW_TRACK_ID: {"status": "f_raw_only", "source_lane": "F_RAW"},
        AI_TRACK_ID: account_step,
    }
    _, identity, blockers = build_ai_trading_decision_account_input(
        project_root=project,
        a_track_account_root=a_account_root,
        a_track_account_snapshot_path=_account_snapshot_path(
            a_account_root,
            day,
        ),
        as_of_date=day,
    )
    if blockers:
        raise ValueError(
            f"shadow_account_input_invalid:A:{','.join(sorted(set(blockers)))}"
        )
    account_identities: dict[str, JsonDict] = {
        RAW_TRACK_ID: {
            "research_only": True,
            "lane_id": RAW_TRACK_ID,
            "epoch_id": "formal_f_raw",
            "seed_state_digest": "formal_f_raw",
        },
        AI_TRACK_ID: identity,
    }
    if not _account_snapshot_path(a_account_root, day).is_file():
        raise ValueError("shadow_lane_current_account_snapshot_misaligned")
    if shared_execution_market_snapshot is not None:
        market_snapshot_digests = {
            str(_dict_or_empty(_dict_or_empty(account_steps[lane_id].get("execution")).get("execution_input_identity")).get("market_snapshot_digest") or "")
            for lane_id in (AI_TRACK_ID,)
            if str(account_steps[lane_id].get("status") or "") == "advanced"
        }
        if market_snapshot_digests and ("" in market_snapshot_digests or market_snapshot_digests != {_content_digest(shared_execution_market_snapshot)}):
            raise ValueError("shadow_lane_execution_market_snapshot_identity_mismatch")
    # R has no account seed; only A owns a rolling account after migration.

    stock_watch_root = research / "watchlist"
    try:
        stock_watch_maintenance = run_ai_stock_watch_maintenance(
            project_root=project,
            as_of_date=day,
            account_path=_account_snapshot_path(
                research / "accounts" / AI_TRACK_ID,
                day,
            ),
            watch_root=stock_watch_root,
        )
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
        stock_watch_maintenance = {
            "status": "failed_nonblocking",
            "as_of_date": day,
            "research_only": True,
            "automatic_buy": False,
            "reason": f"{type(exc).__name__}:{exc}",
        }

    r_plan = _export_formal_f_raw_plan(
        formal_plan_path=formal_path,
        target_root=research / "plans" / RAW_TRACK_ID / day,
        as_of_date=day,
        decision_cutoff=cutoff,
    )
    a_fallback = _project_raw_plan_to_ai_fallback(
        source_root=research / "plans" / RAW_TRACK_ID / day,
        target_root=research / "plans" / AI_TRACK_ID / "fallback" / day,
        as_of_date=day,
        decision_cutoff=cutoff,
        account_config=account_configs[AI_TRACK_ID],
        account_identity=account_identities[AI_TRACK_ID],
        account_root=research / "accounts" / AI_TRACK_ID,
        research_root=research,
        base_generation_config=base_generation_config,
        max_position_account=max_position_account,
        gross_exposure_account=gross_exposure_account,
    )
    compact_request = build_ai_trading_decision_request(
        as_of_date=day,
        project_root=project,
        formal_plan_path=formal_path,
        raw_plan_path=research / "plans" / AI_TRACK_ID / "fallback" / day / "trading_plan_final.json",
        selector_snapshot_path=selector_path,
        a_track_account_root=research / "accounts" / AI_TRACK_ID,
        a_track_account_snapshot_path=_account_snapshot_path(
            research / "accounts" / AI_TRACK_ID,
            day,
        ),
        market_breadth_path=market_breadth_path,
        stock_watch_root=stock_watch_root,
        calendar_service=calendar_service,
    )
    if str(compact_request.get("status") or "") != "ready":
        preflight = _dict_or_empty(compact_request.get("preflight"))
        return {
            "status": "input_unavailable",
            "as_of_date": day,
            "research_only": True,
            "account_steps": account_steps,
            "stock_watch_maintenance": stock_watch_maintenance,
            "plans": {RAW_TRACK_ID: r_plan, AI_TRACK_ID: a_fallback},
            "blockers": _list_or_empty(preflight.get("blockers")),
        }
    incident_recovery = (
        _load_incident_recovery_context(
            research_root=research,
            as_of_date=day,
            incident_id=incident_recovery_id,
        )
        if incident_recovery_id is not None
        else None
    )
    outbox = publish_ai_trading_decision_outbox(
        compact_request=compact_request,
        project_root=project,
        policy_path=policy_path,
        research_root=research,
        incident_recovery=incident_recovery,
    )
    return {
        "status": "prepared",
        "as_of_date": day,
        "research_only": True,
        "policy_version": policy.get("policy_version"),
        "ai_input_fingerprint": compact_request.get("ai_input_fingerprint"),
        "account_steps": account_steps,
        "stock_watch_maintenance": stock_watch_maintenance,
        "plans": {RAW_TRACK_ID: r_plan, AI_TRACK_ID: a_fallback},
        "outbox": outbox,
        "incident_recovery": incident_recovery or {},
    }


def prepare_ai_trading_decision_shadow_day(
    *,
    as_of_date: str,
    selector_snapshot_path: str | Path,
    seed_account_root: str | Path,
    previous_as_of_date: str | None = None,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    formal_plan_path: str | Path | None = None,
    market_breadth_path: str | Path | None = None,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
    calendar_service: TradingCalendarLike | None = None,
    incident_recovery_id: str | None = None,
) -> JsonDict:
    """Prepare one F_RAW plus A day under a per-research-root cross-process lock.

    The lock serializes daily shadow preparation and an authorized latest-day
    A-account revision.  It is not a business fact or a new SSOT; callers
    receive an explicit ``busy`` result and may retry through the existing
    scheduler policy.
    """
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    lock_path = research / "locks" / "prepare_ai_trading_decision_shadow.lock"
    lock = try_acquire_process_lock(path=str(lock_path))
    if lock is None:
        return {
            "status": "busy",
            "as_of_date": str(as_of_date),
            "research_only": True,
            "reason": "shadow_prepare_process_lock_busy",
            "lock_path": lock_path.as_posix(),
        }
    try:
        return _prepare_ai_trading_decision_shadow_day_unlocked(
            as_of_date=as_of_date,
            selector_snapshot_path=selector_snapshot_path,
            seed_account_root=seed_account_root,
            previous_as_of_date=previous_as_of_date,
            project_root=project_root,
            research_root=research_root,
            policy_path=policy_path,
            formal_plan_path=formal_plan_path,
            market_breadth_path=market_breadth_path,
            trader_rl_serving_registry_path=trader_rl_serving_registry_path,
            base_generation_config=base_generation_config,
            calendar_service=calendar_service,
            incident_recovery_id=incident_recovery_id,
        )
    finally:
        lock.release()


def ensure_current_ai_trading_decision_outbox(
    *,
    execution_date: str,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    seed_account_root: str | Path = "runtime_data/accounting",
    trader_rl_serving_registry_path: str | None = None,
    calendar_service: TradingCalendarLike | None = None,
    now: datetime | None = None,
) -> JsonDict:
    """Ensure the current premarket execution has a current-policy outbox."""
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    execution_day = _validate_iso_date(execution_date, field="execution_date")
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "execution_date": execution_day,
            "research_only": True,
            "write_performed": False,
        }
    timezone_name = str(policy.get("premarket_timezone") or "").strip()
    try:
        local_timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("premarket_timezone_invalid") from exc
    observed = now or datetime.now(timezone.utc)
    if observed.tzinfo is None:
        raise ValueError("ensure_current_outbox_now_timezone_missing")
    observed_local = observed.astimezone(local_timezone)
    if observed_local.date().isoformat() != execution_day:
        return {
            "status": "idle",
            "reason": "execution_date_not_current_local_day",
            "execution_date": execution_day,
            "observed_at": observed_local.isoformat(),
            "research_only": True,
            "write_performed": False,
        }
    try:
        window_start = datetime.strptime(str(policy.get("premarket_window_start") or ""), "%H:%M").time()
        deadline = datetime.strptime(str(policy.get("premarket_deadline") or ""), "%H:%M").time()
    except ValueError as exc:
        raise ValueError("premarket_window_invalid") from exc
    if observed_local.time() < window_start:
        return {
            "status": "idle",
            "reason": "premarket_window_not_open",
            "execution_date": execution_day,
            "observed_at": observed_local.isoformat(),
            "research_only": True,
            "write_performed": False,
        }
    calendar = calendar_service or get_calendar_service()
    start_day = (date.fromisoformat(execution_day) - timedelta(days=31)).isoformat()
    trading_days = sorted({_validate_iso_date(str(item), field="trading_calendar_date") for item in calendar.get_trading_dates(start_day, execution_day)})
    if execution_day not in trading_days:
        return {
            "status": "idle",
            "reason": "execution_date_not_trading_day",
            "execution_date": execution_day,
            "research_only": True,
            "write_performed": False,
        }
    prior_days = [item for item in trading_days if item < execution_day]
    if not prior_days:
        raise ValueError("current_execution_previous_trading_day_missing")
    plan_day = prior_days[-1]
    # The selection for the execution day is the prior day's immutable choice.
    # It must not suppress preparation of the *new* plan for that same
    # execution day: preparation consumes the prior selection to advance the A
    # account, then publishes the next outbox.  Only an already-advanced A
    # snapshot (or an existing outbox for this exact execution date) makes the
    # ensure operation idempotently complete.
    selection_path = _selection_path(
        research_root=research,
        execution_date=execution_day,
    )
    if selection_path.is_file():
        selection = _read_json_dict(selection_path)
        if (
            selection is None
            or str(selection.get("status") or "") != "sealed"
            or selection.get("research_only") is not True
            or str(selection.get("track_id") or "") != AI_TRACK_ID
            or str(selection.get("plan_date") or "") != plan_day
            or str(selection.get("execution_date") or "") != execution_day
        ):
            raise ValueError("current_execution_selection_invalid")
        _validate_selection_account_epoch(research_root=research, receipt=selection)
        current_account_snapshot = _account_snapshot_path(
            research / "accounts" / AI_TRACK_ID,
            execution_day,
        )
        matching_outboxes = []
        stale_account_errors: list[str] = []
        for candidate in sorted((research / "outbox").glob("atd_*.json")):
            envelope = _read_json_dict(candidate)
            compact = _dict_or_empty(_dict_or_empty(envelope or {}).get("compact_request"))
            clock = _dict_or_empty(compact.get("decision_clock"))
            if (
                str(clock.get("execution_date") or "") == execution_day
                and envelope is not None
                and _outbox_matches_current_policy(
                    envelope=envelope,
                    project_root=project,
                    policy_path=policy_path,
                )
            ):
                account_errors = _current_request_account_errors(
                    compact_request=compact,
                    project_root=project,
                    research_root=research,
                )
                if account_errors:
                    stale_account_errors.extend(account_errors)
                    continue
                matching_outboxes.append(candidate)
        if current_account_snapshot.is_file() or matching_outboxes:
            return {
                "status": "idle",
                "reason": (
                    "execution_day_account_already_advanced"
                    if current_account_snapshot.is_file()
                    else "execution_day_outbox_already_prepared"
                ),
                "execution_date": execution_day,
                "as_of_date": plan_day,
                "research_only": True,
                "write_performed": False,
            }
        if stale_account_errors:
            return {
                "status": "input_unavailable",
                "execution_date": execution_day,
                "as_of_date": plan_day,
                "blockers": sorted(set(stale_account_errors)),
                "research_only": True,
                "write_performed": False,
            }
    formal_plan_path = project / "reports" / "trader_plans" / plan_day / "trading_plan_final.json"
    selector_snapshot_path = project / "runtime_data" / "stock_selection_history" / f"{plan_day}_stock_selection_by_trader.json"
    if observed_local.time() >= deadline:
        fallback_root = research / "plans" / AI_TRACK_ID / "fallback" / plan_day
        if not fallback_root.is_dir():
            return {
                "status": "idle",
                "reason": "premarket_deadline_elapsed",
                "execution_date": execution_day,
                "as_of_date": plan_day,
                "observed_at": observed_local.isoformat(),
                "research_only": True,
                "write_performed": False,
            }
        _validate_deadline_fallback_source_identity(
            research_root=research,
            formal_plan_path=formal_plan_path,
            plan_date=plan_day,
        )
        lock_path = research / "locks" / "prepare_ai_trading_decision_shadow.lock"
        lock = try_acquire_process_lock(path=str(lock_path))
        if lock is None:
            return {
                "status": "busy",
                "reason": "shadow_prepare_process_lock_busy",
                "execution_date": execution_day,
                "as_of_date": plan_day,
                "research_only": True,
                "write_performed": False,
            }
        try:
            selection = seal_ai_trading_decision_execution_selection(
                project_root=project,
                research_root=research,
                plan_date=plan_day,
                execution_date=execution_day,
                request_id=None,
                # A validated plan may have been published while the
                # finalizer task was still between history publication and
                # selection sealing.  Resolve it before considering the
                # non-executable continuity fallback; otherwise the fallback
                # would permanently win the immutable selection race.
                use_validated=True,
            )
        finally:
            lock.release()
        selection_source = _selection_source(selection)
        return {
            "status": "idle",
            "reason": (
                "premarket_deadline_validated_sealed"
                if selection_source == "validated"
                else "premarket_deadline_fallback_sealed"
            ),
            "execution_date": execution_day,
            "as_of_date": plan_day,
            "observed_at": observed_local.isoformat(),
            "research_only": True,
            "write_performed": str(selection.get("write_status") or "") == "published",
            "selection": selection,
        }
    blockers = [
        label
        for label, path in (
            ("formal_plan_missing_or_invalid", formal_plan_path),
            ("canonical_selector_snapshot_missing", selector_snapshot_path),
        )
        if not path.is_file()
    ]
    if blockers:
        return {
            "status": "input_unavailable",
            "execution_date": execution_day,
            "as_of_date": plan_day,
            "research_only": True,
            "write_performed": False,
            "blockers": blockers,
        }
    prepared = prepare_ai_trading_decision_shadow_day(
        as_of_date=plan_day,
        selector_snapshot_path=selector_snapshot_path,
        seed_account_root=seed_account_root,
        project_root=project,
        research_root=research,
        policy_path=policy_path,
        formal_plan_path=formal_plan_path,
        trader_rl_serving_registry_path=trader_rl_serving_registry_path,
        calendar_service=calendar,
    )
    outbox = _dict_or_empty(prepared.get("outbox"))
    request_id = str(outbox.get("request_id") or "")
    envelope = _read_json_dict(research / "outbox" / f"{request_id}.json")
    compact_request = _dict_or_empty(_dict_or_empty(envelope or {}).get("compact_request"))
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    if str(prepared.get("status") or "") == "prepared" and (not request_id or str(decision_clock.get("execution_date") or "") != execution_day):
        raise ValueError("ensured_outbox_execution_date_mismatch")
    return {
        **prepared,
        "execution_date": execution_day,
        "ensure_current_outbox": True,
    }


def _finite_float(value: object) -> float | None:
    if not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _account_shares(*, account_config: Mapping[str, object]) -> dict[str, float]:
    """Return aggregate A-account shares, independent of seat attribution."""
    shares: dict[str, float] = {}
    for symbol, value in _dict_or_empty(account_config.get("positions")).items():
        row = _dict_or_empty(value)
        quantity = _finite_float(row.get("shares"))
        if quantity is not None and quantity > 0.0:
            shares[str(symbol)] = float(quantity)
    return shares


def _account_order_builder_snapshot(*, account_config: Mapping[str, object]) -> JsonDict:
    """Build the single synthetic seat context consumed by the existing order builder."""
    total_value = max(0.0, _finite_float(account_config.get("total_value")) or 0.0)
    cash = max(0.0, _finite_float(account_config.get("cash")) or 0.0)
    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(account_config.get("as_of_date") or ""),
        "seats": {
            "A": {
                "owner_trader": "A",
                "status": "active",
                "cash": cash,
                "deployable_cash": cash,
                "reserved_cash": 0.0,
                "approved_buying_power": cash,
                "feature_snapshot": {
                    "total_capital_estimate": total_value,
                },
            }
        },
    }


def _build_unified_a_plan_input_seat_state_snapshot(
    *,
    account_config: Mapping[str, object],
    account_root: Path,
    research_root: Path,
    as_of_date: str,
) -> JsonDict:
    """Build the A-account-only evidence snapshot used by sealed A plans.

    The source F_RAW payload may carry a four-seat budget snapshot for its own
    attribution.  That snapshot must not survive into an A artifact, where the
    only account is the unified A account.  Keep the existing plan-input shape
    so validators and read-only consumers remain compatible, but use one
    synthetic ``A`` row and exact-date A paths.
    """
    positions = _dict_or_empty(account_config.get("positions"))
    committed_capital = 0.0
    symbol_count = 0
    sellable_symbol_count = 0
    locked_symbol_count = 0
    for raw_position in positions.values():
        position = _dict_or_empty(raw_position)
        shares = _finite_float(position.get("shares")) or 0.0
        if shares <= 0.0:
            continue
        symbol_count += 1
        sellable = _finite_float(position.get("sellable_shares")) or 0.0
        locked = _finite_float(position.get("locked_shares_today")) or 0.0
        sellable_symbol_count += int(sellable > 0.0)
        locked_symbol_count += int(locked > 0.0)
        committed_capital += max(0.0, shares * (_finite_float(position.get("cost_price")) or 0.0))

    cash = max(0.0, _finite_float(account_config.get("cash")) or 0.0)
    total_value = max(1.0, _finite_float(account_config.get("total_value")) or (cash + committed_capital))
    account_snapshot_path = _research_relative_path(
        research_root=research_root,
        path=_account_snapshot_path(account_root, as_of_date),
    )
    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(as_of_date),
        "account_scope": "unified_a_account",
        "source_versions": {
            "account_snapshot_version": None,
            "exposure_version": None,
            "budget_version": None,
        },
        "artifacts": {
            "account_snapshot_last_path": account_snapshot_path,
            "team_account_exposure_last_path": None,
            "team_seat_budget_last_path": None,
        },
        "seats": {
            "A": {
                "owner_trader": "A",
                "status": "active",
                "cash": float(cash),
                "deployable_cash": float(cash),
                "reserved_cash": 0.0,
                "committed_capital": float(committed_capital),
                "approved_buying_power": float(cash),
                "constraints_applied": [],
                "override_reason": "",
                "performance_evidence_status": "not_applicable",
                "evidence_source_summary": {
                    "account_snapshot_status": "ok",
                    "account_exposure_status": "not_applicable",
                    "performance_evidence_status": "not_applicable",
                    "risk_hard_limits_status": "not_applicable",
                    "deployable_cash_source": "a_unified_account_snapshot",
                },
                "positions_summary": {
                    "symbol_count": int(symbol_count),
                    "sellable_symbol_count": int(sellable_symbol_count),
                    "locked_symbol_count": int(locked_symbol_count),
                },
                "feature_snapshot": {
                    "status": "active",
                    "total_capital_estimate": float(total_value),
                    "deployable_cash_ratio": float(min(1.0, max(0.0, cash / total_value))),
                    "reserved_cash_ratio": 0.0,
                    "committed_capital_ratio": float(min(1.0, max(0.0, committed_capital / total_value))),
                    "approved_buying_power_ratio": float(min(1.0, max(0.0, cash / total_value))),
                    "symbol_count": int(symbol_count),
                    "sellable_symbol_count": int(sellable_symbol_count),
                    "locked_symbol_count": int(locked_symbol_count),
                },
            }
        },
    }


def _replace_plan_input_with_a_account_snapshot(
    payload: JsonDict,
    *,
    account_snapshot: Mapping[str, object],
) -> None:
    plan_inputs = _dict_or_empty(payload.get("plan_inputs"))
    default_payload = _dict_or_empty(plan_inputs.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    portfolio_context["seat_state_snapshot"] = dict(account_snapshot)
    default_payload["portfolio_context"] = portfolio_context
    plan_inputs["default"] = default_payload
    payload["plan_inputs"] = plan_inputs


def _plan_payload_uses_unified_a_snapshot(
    payload: Mapping[str, object],
    *,
    as_of_date: str,
) -> bool:
    plan_inputs = _dict_or_empty(payload.get("plan_inputs"))
    default_payload = _dict_or_empty(plan_inputs.get("default"))
    portfolio_context = _dict_or_empty(default_payload.get("portfolio_context"))
    snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    artifacts = _dict_or_empty(snapshot.get("artifacts"))
    seats = snapshot.get("seats")
    account_path = str(artifacts.get("account_snapshot_last_path") or "")
    return (
        str(snapshot.get("as_of_date") or "") == str(as_of_date)
        and str(snapshot.get("account_scope") or "") == "unified_a_account"
        and isinstance(seats, Mapping)
        and set(str(key) for key in seats) == {"A"}
        and account_path.endswith(
            f"accounts/A/account_snapshot_history/{as_of_date}_account_snapshot.json"
        )
        and artifacts.get("team_account_exposure_last_path") is None
        and artifacts.get("team_seat_budget_last_path") is None
    )


def _plan_root_uses_unified_a_snapshot(
    plan_root: Path,
    *,
    as_of_date: str,
) -> bool:
    files = _plan_files(plan_root)
    if not files:
        return False
    for path in files:
        payload = _read_json_dict(path)
        if payload is None or not _plan_payload_uses_unified_a_snapshot(
            payload,
            as_of_date=as_of_date,
        ):
            return False
    return True


def _frozen_plan_prices(*, compact_request: Mapping[str, object]) -> dict[str, float]:
    model_input = _dict_or_empty(compact_request.get("model_input"))
    evidence = _dict_or_empty(model_input.get("evidence"))
    symbols = _dict_or_empty(evidence.get("symbols"))
    prices: dict[str, float] = {}
    for symbol, raw in symbols.items():
        price_position = _dict_or_empty(_dict_or_empty(raw).get("price_position"))
        price = _finite_float(price_position.get("last_close"))
        if price is not None and price > 0.0:
            prices[str(symbol)] = price
    return prices


def _build_validated_plan_payloads(
    *,
    request_id: str,
    compact_request: Mapping[str, object],
    target_plan: Mapping[str, object],
    fallback_root: Path,
    account_config: Mapping[str, object],
    account_root: Path,
    research_root: Path,
    generation_config: TradingPlanGenerationConfig,
    policy_version: str,
    plan_kind: str = "a_validated",
    decision_timing: str = "premarket",
    alpha_eligible: bool = True,
) -> dict[str, JsonDict]:
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    as_of_date = str(decision_clock.get("as_of_date") or "")
    fingerprint = str(compact_request.get("ai_input_fingerprint") or "")
    target_seats = _dict_or_empty(target_plan.get("seats"))
    request_schema_version = str(compact_request.get("schema_version") or "")
    is_current_request = request_schema_version == AI_REQUEST_SCHEMA_VERSION
    legacy_request_versions = {
        "",
        "ai_trading_decision_compact_request_v1",
        "ai_trading_decision_compact_request_v2",
        "ai_trading_decision_compact_request_v3",
    }
    if not is_current_request and request_schema_version not in legacy_request_versions:
        raise ValueError("validated_request_schema_unsupported")
    portfolio_value = target_plan.get("portfolio_targets")
    if is_current_request and not isinstance(portfolio_value, list):
        raise ValueError("validated_portfolio_targets_missing")
    if is_current_request and str(target_plan.get("status") or "") != "ready":
        raise ValueError("validated_target_plan_not_ready")
    portfolio_targets = [
        _dict_or_empty(item) for item in _list_or_empty(portfolio_value)
    ]
    portfolio_target_source = (
        "ai_account_portfolio_v2"
        if is_current_request
        else "max_by_symbol_legacy_v1"
    )
    if not isinstance(portfolio_value, list):
        # Older validated target artifacts predate the unified field.  Derive
        # the same max-by-symbol view once at the boundary so history remains
        # readable without reviving seat-scaled execution.
        merged: dict[str, JsonDict] = {}
        for trader in _TRADERS:
            seat = _dict_or_empty(target_seats.get(trader))
            if str(seat.get("status") or "") not in {"accepted", "fallback"}:
                continue
            for item in _list_or_empty(seat.get("targets")):
                row = _dict_or_empty(item)
                symbol = str(row.get("symbol") or "").strip()
                position = _finite_float(row.get("target_position_seat_local"))
                if not symbol or position is None:
                    continue
                existing = merged.get(symbol)
                existing_position = _finite_float(existing.get("target_position_account")) if existing else None
                if existing is None or position > float(existing_position or 0.0):
                    merged[symbol] = {
                        "symbol": symbol,
                        "target_position_account": float(position),
                        "source_traders": [trader],
                    }
                elif position == float(existing_position or 0.0):
                    sources = existing.setdefault("source_traders", [])
                    if isinstance(sources, list) and trader not in sources:
                        sources.append(trader)
        portfolio_targets = sorted(merged.values(), key=lambda row: str(row.get("symbol") or ""))
    payloads: dict[str, JsonDict] = {}
    for path in _plan_files(fallback_root):
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"fallback_plan_invalid_json:{path.name}")
        payloads[path.name] = payload
    unified_a_snapshot = _build_unified_a_plan_input_seat_state_snapshot(
        account_config=account_config,
        account_root=account_root,
        research_root=research_root,
        as_of_date=as_of_date,
    )
    for payload in payloads.values():
        _replace_plan_input_with_a_account_snapshot(
            payload,
            account_snapshot=unified_a_snapshot,
        )
    for trader in _TRADERS:
        filename = f"trading_plan_{trader}.json"
        payload = payloads.get(filename)
        if payload is None:
            raise ValueError(f"fallback_trader_plan_missing:{trader}")
        seat_plan = _dict_or_empty(target_seats.get(trader))
        targets = [_dict_or_empty(item) for item in _list_or_empty(seat_plan.get("targets"))]
        allowed_seat_statuses = {"accepted"} if is_current_request else {
            "accepted",
            "fallback",
        }
        if str(seat_plan.get("status") or "") not in allowed_seat_statuses:
            raise ValueError(f"validated_target_seat_unavailable:{trader}")
        signals: dict[str, JsonDict] = {}
        for target in targets:
            symbol = str(target.get("symbol") or "").strip()
            local_target = _finite_float(target.get("target_position_seat_local"))
            if not symbol or local_target is None or not 0.0 <= local_target <= 1.0:
                raise ValueError(f"validated_target_row_invalid:{trader}")
            signals[symbol] = {
                **target,
                "symbol": symbol,
                "target_position": float(local_target),
                "target_position_seat_local": float(local_target),
                "target_position_semantic": "ai_seat_signal_for_attribution_only_v1",
                "owner_trader": trader,
                "seat_id": trader,
                "policy_scope": "source_signal",
            }
        trading_plan = _dict_or_empty(payload.get("trading_plan"))
        trading_plan.update(
            {
                "orders": [],
                "status": "source_signals_only",
                "source": "ai_trading_decision_source_signals_v1",
            }
        )
        payload["trading_plan"] = trading_plan
        payload["signals"] = list(signals.values())
        diagnostics_root: JsonDict = {
            "ai_target_order_adapter": {
                "status": "ok",
                "decision_source": seat_plan.get("decision_source"),
                "execution_role": "source_attribution_only",
                "order_count": 0,
            }
        }
        payload["diagnostics"] = diagnostics_root
        payload.pop("trade_gate", None)
        # Per-trader files are source signals only.  They are part of a
        # validated AI decision, but are never the executable A plan.
        payload["execution_allowed"] = False
        payload["alpha_eligible"] = alpha_eligible
        payload["trader_evidence"] = build_trader_evidence_snapshot(
            as_of_date=as_of_date,
            trader_type=trader,
            plan_inputs=_dict_or_empty(payload.get("plan_inputs")),
            diagnostics=diagnostics_root,
            signals_list=list(signals.values()),
            trading_plan=trading_plan,
            governance=_dict_or_empty(payload.get("governance")),
        )
    final_payload = payloads.get("trading_plan_final.json")
    if final_payload is None:
        raise ValueError("fallback_final_plan_missing")
    cost_model = _dict_or_empty(_dict_or_empty(final_payload.get("plan_metadata")).get("cost_model"))
    commission = _finite_float(cost_model.get("commission"))
    slippage = _finite_float(cost_model.get("slippage"))
    if commission is None or commission < 0.0 or slippage is None or slippage < 0.0:
        raise ValueError("validated_plan_frozen_cost_model_invalid")
    frozen_generation_config = replace(
        generation_config,
        commission=commission,
        slippage=slippage,
    )
    unified_signals: dict[str, JsonDict] = {}
    for target in portfolio_targets:
        symbol = str(target.get("symbol") or "").strip()
        position = _finite_float(target.get("target_position_account"))
        if not symbol or position is None or not 0.0 <= position <= 1.0:
            raise ValueError("validated_portfolio_target_row_invalid")
        unified_signals[symbol] = {
            **target,
            "symbol": symbol,
            "target_position": float(position),
            "target_position_account": float(position),
            "target_position_semantic": "ai_unified_account_target_v1",
            "owner_trader": "A",
            "seat_id": "A",
            # Account-level ownership uses the existing ledger vocabulary.
            # ``execution_scope`` carries the A unified-account meaning without
            # introducing a new policy_scope enum value.
            "policy_scope": "global",
            "execution_scope": "unified_a_account",
        }
    frozen_prices = _frozen_plan_prices(compact_request=compact_request)
    account_shares = _account_shares(account_config=account_config)
    # Explicit zero targets remain in the audit plan. An unheld zero target
    # has no order or valuation duty and needs no execution price.
    order_signals = {
        symbol: signal
        for symbol, signal in unified_signals.items()
        if symbol in account_shares or (_finite_float(signal.get("target_position")) or 0.0) > 0.0
    }
    required_price_symbols = set(order_signals) | set(account_shares)
    missing_price_symbols = sorted(required_price_symbols - set(frozen_prices))
    if missing_price_symbols:
        raise ValueError("validated_plan_frozen_price_missing:" + ",".join(missing_price_symbols))
    aggregate_orders, aggregate_diagnostics = build_executable_orders_from_signals(
        as_of_date=as_of_date,
        cfg=replace(
            frozen_generation_config,
            max_position_size=1.0,
            max_orders_per_trader=max(16, int(generation_config.max_orders_per_trader)),
            max_orders_per_trader_cap=max(16, int(generation_config.max_orders_per_trader_cap)),
            rebalance_scheduler_mode_requested_override="off",
            rebalance_scheduler_apply_mode_requested_override="shadow",
        ),
        portfolio={
            "total_value": account_config.get("total_value"),
            "cash": account_config.get("cash"),
        },
        shares_by_symbol=account_shares,
        signals=order_signals,
        seat_state_snapshot=_account_order_builder_snapshot(account_config=account_config),
        risk_hard_limits=None,
        enable_rebalance=False,
        frozen_price_by_symbol=frozen_prices,
    )
    final_trading_plan = _dict_or_empty(final_payload.get("trading_plan"))
    final_trading_plan.update(
        {
            "orders": aggregate_orders,
            # A 的 total_value 是订单金额合计，不是 F 源计划或账户净值。
            # 重新编译订单后必须同步重算，避免沿用 F payload 的旧金额。
            "total_value": _sum_positive_order_values(
                aggregate_orders,
                error_code="validated_a_order_value_invalid",
            ),
            "status": "success" if aggregate_orders else "no_orders",
            "source": "ai_trading_decision_target_converter_v1",
        }
    )
    final_payload["trading_plan"] = final_trading_plan
    final_payload["signals"] = list(unified_signals.values())
    # Keep the artifact's own execution boundary aligned with the immutable
    # selection/manifest.  Authorized reruns remain executable but are marked
    # alpha-ineligible by the caller; fallback artifacts are produced by a
    # separate compiler and stay explicitly non-executable.
    final_payload["execution_allowed"] = True
    final_payload["alpha_eligible"] = alpha_eligible
    executable_orders_diagnostics = dict(aggregate_diagnostics)
    executable_orders_diagnostics["order_count"] = len(aggregate_orders)
    final_diagnostics: JsonDict = {
        "executable_orders": executable_orders_diagnostics,
        "ai_target_order_adapter": {
            "status": "ok",
            "order_builder": "build_executable_orders_from_signals",
            "execution_scope": "unified_a_account",
            "source_trader_plan_count": len(_TRADERS),
            "order_count": len(aggregate_orders),
            "order_diagnostics": dict(aggregate_diagnostics),
        },
    }
    final_payload["diagnostics"] = final_diagnostics
    final_trader_type = str(
        _dict_or_empty(final_payload.get("plan_metadata")).get("trader_type")
        or "default"
    )
    final_plan_summary = build_plan_summary(final_trading_plan)
    final_payload["trade_gate"] = build_trade_gate_fact(
        as_of_date=as_of_date,
        trader_type=final_trader_type,
        selected_symbols=list(unified_signals),
        signals_summary=build_signals_summary(unified_signals),
        plan_summary=final_plan_summary,
    )
    final_payload["trader_evidence"] = build_trader_evidence_snapshot(
        as_of_date=as_of_date,
        trader_type=final_trader_type,
        plan_inputs=_dict_or_empty(final_payload.get("plan_inputs")),
        diagnostics=final_diagnostics,
        signals_list=list(unified_signals.values()),
        trading_plan=final_trading_plan,
        governance=_dict_or_empty(final_payload.get("governance")),
    )
    shadow_identity: JsonDict = {
        "schema_version": AI_SHADOW_PLAN_SCHEMA_VERSION,
        "as_of_date": as_of_date,
        "lane_id": AI_TRACK_ID,
        "plan_kind": plan_kind,
        "request_id": request_id,
        "ai_input_fingerprint": fingerprint,
        "policy_version": policy_version,
        "portfolio_target_source": portfolio_target_source,
        "immutable": True,
    }
    for payload in payloads.values():
        payload["research_only"] = True
        payload["track_id"] = AI_TRACK_ID
        payload["shadow_plan"] = dict(shadow_identity)
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        metadata.update(
            {
                "plan_type": "research_shadow",
                "evaluation_track_id": AI_TRACK_ID,
                "evaluation_target_source": "ai_trading_decision_unified_account_target",
                "portfolio_target_source": portfolio_target_source,
                "decision_timing": decision_timing,
                "alpha_eligible": alpha_eligible,
            }
        )
        payload["plan_metadata"] = metadata
    return payloads


def _write_finalize_receipt(
    *,
    research_root: Path,
    request_id: str,
    payload: Mapping[str, object],
) -> JsonDict:
    path = research_root / "inbox" / request_id / "shadow_finalize_receipt.json"
    write_status = _write_immutable_json(path, payload)
    return {**dict(payload), "write_status": write_status, "path": path.as_posix()}


def _seal_selection_for_finalize(
    *,
    project_root: Path,
    research_root: Path,
    plan_date: str,
    execution_date: str,
    request_id: str | None,
    use_validated: bool,
    reuse_existing: bool = False,
) -> JsonDict:
    """Seal a request or resolve an already sealed selection without rewriting it."""

    selection_path = _selection_path(
        research_root=research_root,
        execution_date=execution_date,
    )
    if reuse_existing and selection_path.exists():
        # Rejection paths must not compete with a selection already chosen for
        # this execution date.  Validate the immutable receipt and referenced
        # plan before returning it; malformed or changed content remains a
        # hard failure.
        _load_sealed_selection_plan_root(
            research_root=research_root,
            plan_date=plan_date,
            execution_date=execution_date,
        )
        existing = _read_json_dict(selection_path)
        if existing is None:
            raise ValueError("a_execution_selection_missing_or_invalid")
        return {
            **existing,
            "write_status": "exists",
            "selection_resolution": "already_sealed",
            "selection_path": selection_path.as_posix(),
        }

    try:
        return seal_ai_trading_decision_execution_selection(
            project_root=project_root,
            research_root=research_root,
            plan_date=plan_date,
            execution_date=execution_date,
            request_id=request_id,
            use_validated=use_validated,
        )
    except ValueError as exc:
        error = str(exc)
        prefix = "immutable_json_content_conflict:"
        if not error.startswith(prefix):
            raise
        existing = _read_json_dict(selection_path)
        if existing is None:
            # Preserve the original fail-closed behavior if the conflict is
            # not backed by a readable immutable selection.
            raise
        return {
            "status": "conflict",
            "reason": "execution_date_already_sealed",
            "error": "immutable_json_content_conflict",
            "selection_path": selection_path.as_posix(),
            "request_id": request_id,
            "existing_selection": existing,
        }


def _execution_facts_exist(
    *,
    research_root: Path,
    execution_date: str,
) -> bool:
    account_root = research_root / "accounts" / AI_TRACK_ID
    history_root = account_root / "account_snapshot_history"
    if any(
        path.name[:10] >= execution_date
        for path in history_root.glob("*_account_snapshot.json")
    ):
        return True
    snapshot_last_path = account_root / "account_snapshot_last.json"
    if snapshot_last_path.exists():
        snapshot_last = _read_json_dict(snapshot_last_path)
        if snapshot_last is None:
            return True
        if str(snapshot_last.get("as_of_date") or "") >= execution_date:
            return True
    ledger_path = account_root / "account_events.jsonl"
    if not ledger_path.exists():
        return False
    try:
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if not isinstance(event, Mapping):
                return True
            event_time_text = str(event.get("event_time") or "").strip()
            event_time = datetime.fromisoformat(
                event_time_text.replace("Z", "+00:00")
            )
            event_day = (
                event_time.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
                if event_time.tzinfo is not None
                else event_time.date().isoformat()
            )
            if event_day >= execution_date:
                return True
            payload = _dict_or_empty(event.get("payload"))
            if str(payload.get("source_execution_date") or "") >= execution_date:
                return True
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return True
    return False


def _apply_authorized_rerun_before_execution(
    *,
    research_root: Path,
    plan_date: str,
    execution_date: str,
    request_id: str,
    target_root: Path,
    compact_request: Mapping[str, object],
    policy_version: str,
    incident_recovery: Mapping[str, object],
    selection_path: Path,
    existing: Mapping[str, object],
    account_root: Path,
    history_root: Path,
    prior_snapshot_path: Path,
    snapshot_last_path: Path,
    market_snapshot_path: Path,
    archive_root: Path,
    prior_manifest: Mapping[str, object] | None,
) -> JsonDict:
    """Replace a fallback selection before the execution day is advanced."""
    archive_manifest_path = archive_root / "manifest.json"
    archived_selection_path = archive_root / "execution_selection.json"
    if prior_manifest is not None:
        if (
            str(prior_manifest.get("schema_version") or "")
            != "ai_trading_decision_authorized_rerun_archive_v1"
            or prior_manifest.get("research_only") is not True
            or str(prior_manifest.get("revision_scope") or "")
            != AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE
            or str(prior_manifest.get("request_id") or "") != request_id
            or str(prior_manifest.get("plan_date") or "") != plan_date
            or str(prior_manifest.get("execution_date") or "") != execution_date
            or str(prior_manifest.get("incident_id") or "")
            != str(incident_recovery.get("incident_id") or "")
        ):
            raise ValueError("authorized_rerun_archive_identity_invalid")
        archived_hashes = _dict_or_empty(prior_manifest.get("original_file_sha256"))
        expected_sha256 = str(archived_hashes.get("execution_selection.json") or "")
        if (
            not archived_selection_path.is_file()
            or not _SHA256_PATTERN.fullmatch(expected_sha256)
            or _file_digest(archived_selection_path) != expected_sha256
        ):
            raise ValueError("authorized_rerun_archive_originals_incomplete")
        archive_status = str(prior_manifest.get("status") or "")
        if archive_status == "prepared":
            if _execution_facts_exist(
                research_root=research_root,
                execution_date=execution_date,
            ) or market_snapshot_path.exists():
                raise ValueError("authorized_rerun_pre_execution_recovery_too_late")
            AtomicFileWriter.write_bytes(
                selection_path,
                archived_selection_path.read_bytes(),
                backup=False,
            )
            recovered_manifest = dict(prior_manifest)
            recovered_manifest["status"] = "rolled_back"
            _write_json_atomic(archive_manifest_path, recovered_manifest)
            existing = _read_json_dict(selection_path) or {}
            prior_manifest = recovered_manifest
            archive_status = "rolled_back"
        if archive_status == "applied":
            selected_root = _load_sealed_selection_plan_root(
                research_root=research_root,
                plan_date=plan_date,
                execution_date=execution_date,
            )
            current = _read_json_dict(selection_path) or {}
            if (
                str(current.get("selection_source") or "") != "validated"
                or str(current.get("request_id") or "") != request_id
                or str(current.get("decision_timing") or "") != "authorized_rerun"
                or current.get("alpha_eligible") is not False
                or str(current.get("revision_scope") or "")
                != AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE
                or str(current.get("incident_id") or "")
                != str(incident_recovery.get("incident_id") or "")
                or selected_root.resolve() != target_root.resolve()
                or str(current.get("selected_plan_content_digest") or "")
                != _plan_root_digest(target_root)
            ):
                raise ValueError("authorized_rerun_applied_state_invalid")
            return {
                **current,
                "write_status": "exists",
                "archive_status": "exists",
                "account_write_performed": False,
                "selection_path": selection_path.as_posix(),
            }
        if archive_status != "rolled_back":
            raise ValueError("authorized_rerun_archive_status_invalid")

    _load_sealed_selection_plan_root(
        research_root=research_root,
        plan_date=plan_date,
        execution_date=execution_date,
    )
    if str(existing.get("selection_source") or "") != "fallback":
        raise ValueError("authorized_rerun_selection_not_fallback")
    if _execution_facts_exist(
        research_root=research_root,
        execution_date=execution_date,
    ) or market_snapshot_path.exists():
        raise ValueError("authorized_rerun_pre_execution_facts_exist")
    history_days = sorted(
        path.name[:10] for path in history_root.glob("*_account_snapshot.json")
    )
    if not history_days or history_days[-1] != plan_date:
        raise ValueError("authorized_rerun_pre_execution_requires_latest_plan_day")
    prior_snapshot = _read_json_dict(prior_snapshot_path)
    if prior_snapshot is None or not snapshot_last_path.is_file():
        raise ValueError("authorized_rerun_pre_execution_account_state_incomplete")
    provenance_error = validate_rolling_research_account_snapshot_provenance(
        account_root=account_root,
        snapshot=prior_snapshot,
        as_of_date=plan_date,
        lane_id=AI_TRACK_ID,
    )
    if provenance_error is not None:
        raise ValueError(
            "authorized_rerun_pre_execution_snapshot_provenance_invalid:"
            f"{provenance_error}"
        )

    original_selection = selection_path.read_bytes()
    original_selection_sha256 = hashlib.sha256(original_selection).hexdigest()
    archive_manifest: JsonDict = {
        "schema_version": "ai_trading_decision_authorized_rerun_archive_v1",
        "status": "prepared",
        "research_only": True,
        "revision_scope": AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE,
        "request_id": request_id,
        "plan_date": plan_date,
        "execution_date": execution_date,
        "incident_id": incident_recovery.get("incident_id"),
        "original_selection_sha256": original_selection_sha256,
        "original_selected_plan_content_digest": existing.get(
            "selected_plan_content_digest"
        ),
        "original_file_sha256": {
            "execution_selection.json": original_selection_sha256,
        },
        "replaced_event_count": 0,
    }
    if archive_root.exists():
        if (
            prior_manifest is None
            or str(prior_manifest.get("status") or "") != "rolled_back"
            or archived_selection_path.read_bytes() != original_selection
        ):
            raise ValueError("authorized_rerun_rollback_state_mismatch")
        _write_json_atomic(archive_manifest_path, archive_manifest)
    else:
        staging_root = archive_root.with_name(f".{request_id}.staging")
        _remove_abandoned_staging_directory(
            staging_root=staging_root,
            target_root=archive_root,
        )
        staging_root.mkdir(parents=True, exist_ok=False)
        try:
            AtomicFileWriter.write_bytes(
                staging_root / "execution_selection.json",
                original_selection,
                backup=False,
            )
            _write_json_atomic(staging_root / "manifest.json", archive_manifest)
            _publish_staged_directory(
                staging_root=staging_root,
                target_root=archive_root,
            )
        finally:
            if staging_root.exists() and not archive_root.exists():
                _remove_abandoned_staging_directory(
                    staging_root=staging_root,
                    target_root=archive_root,
                )

    epoch = _read_json_dict(account_root / "account_epoch.json") or {}
    existing_revision = _finite_float(existing.get("revision"))
    receipt: JsonDict = {
        "schema_version": AI_EXECUTION_SELECTION_SCHEMA_VERSION,
        "status": "sealed",
        "research_only": True,
        "track_id": AI_TRACK_ID,
        "plan_date": plan_date,
        "execution_date": execution_date,
        "selection_source": "validated",
        "selected_plan_path": _research_relative_path(
            research_root=research_root,
            path=target_root,
        ),
        "selected_plan_content_digest": _plan_root_digest(target_root),
        "request_id": request_id,
        "ai_input_fingerprint": compact_request.get("ai_input_fingerprint"),
        "policy_version": policy_version,
        "account_epoch_id": str(epoch.get("epoch_id") or ""),
        "immutable": True,
        "revision": int(existing_revision if existing_revision is not None else 1.0)
        + 1,
        "revision_scope": AI_AUTHORIZED_RERUN_PRE_EXECUTION_SCOPE,
        "decision_timing": "authorized_rerun",
        "alpha_eligible": False,
        "execution_allowed": True,
        "incident_id": incident_recovery.get("incident_id"),
        "supersedes_selection_file_sha256": original_selection_sha256,
        "supersedes_selected_plan_content_digest": existing.get(
            "selected_plan_content_digest"
        ),
        "superseded_account_archive_path": _research_relative_path(
            research_root=research_root,
            path=archive_root,
        ),
    }
    try:
        _write_json_atomic(selection_path, receipt)
        archive_manifest["status"] = "applied"
        _write_json_atomic(archive_manifest_path, archive_manifest)
    except Exception:
        AtomicFileWriter.write_bytes(
            selection_path,
            original_selection,
            backup=False,
        )
        archive_manifest["status"] = "rolled_back"
        _write_json_atomic(archive_manifest_path, archive_manifest)
        raise
    return {
        **receipt,
        "write_status": "superseded_fallback",
        "archive_status": "published",
        "account_write_performed": False,
        "selection_path": selection_path.as_posix(),
    }


def _apply_authorized_rerun_unlocked(
    *,
    research_root: Path,
    plan_date: str,
    execution_date: str,
    request_id: str,
    target_root: Path,
    compact_request: Mapping[str, object],
    policy_version: str,
    incident_recovery: Mapping[str, object],
) -> JsonDict:
    """Replace an A fallback selection only before account advancement."""
    selection_path = _selection_path(
        research_root=research_root,
        execution_date=execution_date,
    )
    existing = _read_json_dict(selection_path)
    if not target_root.is_dir():
        raise ValueError("authorized_rerun_validated_plan_missing")
    if existing is None:
        raise ValueError("authorized_rerun_fallback_selection_missing")

    account_root = research_root / "accounts" / AI_TRACK_ID
    history_root = account_root / "account_snapshot_history"
    prior_snapshot_path = history_root / f"{plan_date}_account_snapshot.json"
    snapshot_last_path = account_root / "account_snapshot_last.json"
    market_snapshot_path = _execution_market_snapshot_path(
        research_root=research_root,
        execution_date=execution_date,
    )
    archive_root = account_root / "revision_history" / execution_date / request_id
    archive_manifest_path = archive_root / "manifest.json"
    prior_manifest = (
        _read_json_dict(archive_manifest_path) if archive_root.exists() else None
    )
    if _execution_facts_exist(
        research_root=research_root,
        execution_date=execution_date,
    ) or market_snapshot_path.exists():
        raise ValueError("authorized_rerun_after_account_advance_forbidden")
    if str(_dict_or_empty(prior_manifest).get("status") or "") != "applied":
        timing_error = validate_ai_execution_selection_open_timing(
            research_root=research_root,
            selection={
                "decision_timing": "authorized_rerun",
                "request_id": request_id,
                "plan_date": plan_date,
                "execution_date": execution_date,
            },
        )
        if timing_error is not None:
            raise ValueError(timing_error)

    return _apply_authorized_rerun_before_execution(
        research_root=research_root,
        plan_date=plan_date,
        execution_date=execution_date,
        request_id=request_id,
        target_root=target_root,
        compact_request=compact_request,
        policy_version=policy_version,
        incident_recovery=incident_recovery,
        selection_path=selection_path,
        existing=existing,
        account_root=account_root,
        history_root=history_root,
        prior_snapshot_path=prior_snapshot_path,
        snapshot_last_path=snapshot_last_path,
        market_snapshot_path=market_snapshot_path,
        archive_root=archive_root,
        prior_manifest=prior_manifest,
    )


def _apply_authorized_rerun(
    *,
    research_root: Path,
    plan_date: str,
    execution_date: str,
    request_id: str,
    target_root: Path,
    compact_request: Mapping[str, object],
    policy_version: str,
    incident_recovery: Mapping[str, object],
) -> JsonDict:
    """Serialize one authorized rerun while preserving the public lock guard."""
    lock_path = research_root / "locks" / "prepare_ai_trading_decision_shadow.lock"
    lock = try_acquire_process_lock(path=str(lock_path))
    if lock is None:
        raise ValueError("authorized_rerun_account_lock_busy")
    try:
        return _apply_authorized_rerun_unlocked(
            research_root=research_root,
            plan_date=plan_date,
            execution_date=execution_date,
            request_id=request_id,
            target_root=target_root,
            compact_request=compact_request,
            policy_version=policy_version,
            incident_recovery=incident_recovery,
        )
    finally:
        lock.release()


def _normal_execution_window_closed(
    *,
    outbox: Mapping[str, object],
    policy: Mapping[str, object],
    now: datetime,
) -> bool:
    """Close only today's normal window, without rewriting runner evidence."""
    if outbox.get("incident_recovery") is not None:
        return False
    compact = _dict_or_empty(outbox.get("compact_request"))
    clock = _dict_or_empty(compact.get("decision_clock"))
    if str(clock.get("decision_timing") or "") == "authorized_rerun":
        return False
    try:
        _, deadline = _premarket_window(
            policy=policy,
            execution_date=clock.get("execution_date"),
        )
    except ValueError:
        return False
    observed_local = now.astimezone(deadline.tzinfo)
    return observed_local.date() == deadline.date() and observed_local >= deadline


def _finalize_ai_trading_decision_shadow_plan_unlocked(
    *,
    request_id: str,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
    now: datetime | None = None,
) -> JsonDict:
    """Validate one inbox and materialize an immutable A plan unless execution is sealed."""
    if not _REQUEST_ID_PATTERN.fullmatch(str(request_id)):
        raise ValueError("ai_trading_decision_request_id_invalid")
    observed = now or datetime.now(timezone.utc)
    if observed.tzinfo is None:
        raise ValueError("shadow_finalize_now_timezone_missing")
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "request_id": request_id,
            "research_only": True,
            "write_performed": False,
        }
    pending_outbox = _read_json_dict(research / "outbox" / f"{request_id}.json")
    if pending_outbox is not None:
        account_errors = _current_request_account_errors(
            compact_request=_dict_or_empty(pending_outbox.get("compact_request")),
            project_root=project,
            research_root=research,
        )
        if account_errors:
            # Current applicability is separate from historical validation.
            # Preserve prior receipts and never seal a new-epoch fallback on
            # behalf of a request frozen against a different account.
            return {
                "status": "input_unavailable",
                "request_id": request_id,
                "blockers": account_errors,
                "research_only": True,
                "track_id": AI_TRACK_ID,
                "write_performed": False,
                "account_write_performed": False,
            }
    existing_finalize_receipt = _read_json_dict(research / "inbox" / request_id / "shadow_finalize_receipt.json")
    if existing_finalize_receipt is not None:
        if str(existing_finalize_receipt.get("request_id") or "") != request_id:
            raise ValueError("shadow_finalize_receipt_identity_invalid")
        # Finalizer receipts are immutable, but the inputs they attest to can
        # be re-checked as the validator contract evolves.  Do not let an old
        # materialized status mask a now-invalid runner receipt (for example,
        # a receipt produced before the required --json flag was recorded).
        validation_recheck = validate_and_publish_ai_trading_decision_response(
            request_id=request_id,
            project_root=project,
            policy_path=policy_path,
            research_root=research,
        )
        if str(validation_recheck.get("status") or "") != "validated":
            return {
                "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
                "status": "validation_rejected",
                "request_id": request_id,
                "research_only": True,
                "track_id": AI_TRACK_ID,
                "account_write_performed": False,
                "validation": validation_recheck,
                "existing_finalize_receipt": existing_finalize_receipt,
                "write_status": "exists",
                "path": (research / "inbox" / request_id / "shadow_finalize_receipt.json").as_posix(),
            }
        return {
            **existing_finalize_receipt,
            "write_status": "exists",
            "validation_recheck": {"status": "validated"},
            "path": (research / "inbox" / request_id / "shadow_finalize_receipt.json").as_posix(),
        }
    validation = validate_and_publish_ai_trading_decision_response(
        request_id=request_id,
        project_root=project,
        policy_path=policy_path,
        research_root=research,
    )
    if str(validation.get("status") or "") != "validated":
        runner_receipt = _read_json_dict(research / "inbox" / request_id / "runner_receipt.json")
        selection: JsonDict = {}
        request_identity: JsonDict = {}
        if runner_receipt is not None:
            request_identity = _request_identity_from_outbox(
                research_root=research,
                request_id=request_id,
            )
        # A semantic/schema rejection during the open premarket window is
        # retryable.  Sealing fallback here made later scheduled attempts
        # return ``execution_selection_already_sealed`` and turned one bad
        # model response into an avoidable no-AI day.
        rejected_outbox = _dict_or_empty(
            _read_json_dict(research / "outbox" / f"{request_id}.json") or {}
        )
        normal_window_closed = _normal_execution_window_closed(
            outbox=rejected_outbox,
            policy=policy,
            now=observed,
        )
        terminal_after_deadline = (
            runner_receipt is not None
            and str(runner_receipt.get("status") or "") in {"success", "failed"}
            and (
                _runner_finished_after_premarket_deadline(
                    runner_receipt=runner_receipt,
                    policy=policy,
                    compact_request=_dict_or_empty(rejected_outbox.get("compact_request")),
                )
                or normal_window_closed
            )
        )
        if terminal_after_deadline:
            selection = _seal_selection_for_finalize(
                project_root=project,
                research_root=research,
                plan_date=str(request_identity.get("plan_date") or ""),
                execution_date=str(request_identity.get("execution_date") or ""),
                request_id=None if normal_window_closed else request_id,
                use_validated=normal_window_closed,
                reuse_existing=True,
            )
            if str(selection.get("status") or "") == "conflict":
                return _write_finalize_receipt(
                    research_root=research,
                    request_id=request_id,
                    payload={
                        "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
                        "status": "execution_selection_conflict",
                        "request_id": request_id,
                        "research_only": True,
                        "track_id": AI_TRACK_ID,
                        "account_write_performed": False,
                        "validation": validation,
                        "execution_selection": selection,
                    },
                )
        rejected_payload: JsonDict = {
                "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
                "status": "validation_rejected",
                "request_id": request_id,
                "research_only": True,
                "track_id": AI_TRACK_ID,
                "account_write_performed": False,
                "validation": validation,
                "execution_selection": selection,
        }
        if not terminal_after_deadline:
            # The validator receipt is the durable rejection evidence.  Do
            # not create an immutable finalizer receipt before the retry
            # window closes; that would prevent a later validated response
            # from being materialized under the same request.
            return {**rejected_payload, "write_status": "retryable_before_deadline"}
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload=rejected_payload,
        )
    outbox_value = _read_json_dict(research / "outbox" / f"{request_id}.json")
    if outbox_value is None:
        raise ValueError("validated_shadow_outbox_missing")
    outbox: JsonDict = outbox_value
    compact_request = _dict_or_empty(outbox.get("compact_request"))
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    plan_day = _validate_iso_date(str(decision_clock.get("as_of_date") or ""), field="plan_date")
    execution_day = _validate_iso_date(
        str(decision_clock.get("execution_date") or ""),
        field="execution_date",
    )
    selection_path = _selection_path(research_root=research, execution_date=execution_day)
    execution_snapshot = _account_snapshot_path(research / "accounts" / AI_TRACK_ID, execution_day)
    history_root = research / "history" / plan_day / request_id
    manifest_value = _read_json_dict(history_root / "manifest.json")
    target_plan_value = _read_json_dict(history_root / "target_portfolio.json")
    if manifest_value is None or target_plan_value is None:
        raise ValueError("validated_shadow_history_incomplete")
    manifest: JsonDict = manifest_value
    target_plan: JsonDict = target_plan_value
    if (
        str(manifest.get("status") or "") != "validated"
        or manifest.get("research_only") is not True
        or str(manifest.get("request_id") or "") != request_id
        or str(manifest.get("as_of_date") or "") != plan_day
        or str(manifest.get("ai_input_fingerprint") or "") != str(compact_request.get("ai_input_fingerprint") or "")
        or str(manifest.get("target_portfolio_sha256") or "") != _content_digest(target_plan)
    ):
        raise ValueError("validated_shadow_history_identity_invalid")
    decision_timing = str(manifest.get("decision_timing") or "premarket")
    incident_recovery = _dict_or_empty(manifest.get("incident_recovery"))
    is_authorized_rerun = decision_timing == "authorized_rerun"
    if is_authorized_rerun and (manifest.get("alpha_eligible") is not False or str(incident_recovery.get("mode") or "") != "authorized_rerun"):
        raise ValueError("validated_shadow_authorized_rerun_identity_invalid")
    late = selection_path.exists() or execution_snapshot.exists()
    existing_selection = _read_json_dict(selection_path)
    authorized_rerun_can_supersede = (
        is_authorized_rerun
        and existing_selection is not None
        and str(existing_selection.get("selection_source") or "") == "fallback"
        and not _execution_facts_exist(
            research_root=research,
            execution_date=execution_day,
        )
        and not _execution_market_snapshot_path(
            research_root=research,
            execution_date=execution_day,
        ).exists()
    )
    receipt_base: JsonDict = {
        "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
        "research_only": True,
        "track_id": AI_TRACK_ID,
        "request_id": request_id,
        "as_of_date": plan_day,
        "execution_date": execution_day,
        "ai_input_fingerprint": compact_request.get("ai_input_fingerprint"),
        "policy_version": policy.get("policy_version"),
        "decision_timing": decision_timing,
        "alpha_eligible": manifest.get("alpha_eligible") is not False,
        "incident_recovery": incident_recovery,
    }
    if is_authorized_rerun:
        timing_error = validate_ai_execution_selection_open_timing(
            research_root=research,
            selection={
                "decision_timing": decision_timing,
                "request_id": request_id,
                "plan_date": plan_day,
                "execution_date": execution_day,
            },
        )
        if timing_error is not None:
            return _write_finalize_receipt(
                research_root=research,
                request_id=request_id,
                payload={
                    **receipt_base,
                    "status": "late_after_execution_seal",
                    "reason": timing_error,
                    "account_write_performed": False,
                },
            )
    if late and not authorized_rerun_can_supersede:
        if (
            not execution_snapshot.exists()
            and existing_selection is not None
            and str(existing_selection.get("selection_source") or "") == "validated"
            and str(existing_selection.get("request_id") or "") == request_id
        ):
            # Recover a crash after sealing this exact plan but before the
            # finalizer receipt was written; never replace an execution choice.
            selected_root = _load_sealed_selection_plan_root(
                research_root=research,
                plan_date=plan_day,
                execution_date=execution_day,
            )
            selection = _seal_selection_for_finalize(
                project_root=project,
                research_root=research,
                plan_date=plan_day,
                execution_date=execution_day,
                request_id=request_id,
                use_validated=True,
            )
            if str(selection.get("status") or "") != "conflict":
                return _write_finalize_receipt(
                    research_root=research,
                    request_id=request_id,
                    payload={
                        **receipt_base,
                        "status": "materialized",
                        "validated_plan_path": selected_root.as_posix(),
                        "validated_plan_content_digest": _plan_root_digest(selected_root),
                        "execution_selection": selection,
                        "account_write_performed": False,
                    },
                )
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                **receipt_base,
                "status": "late_after_execution_seal",
                "selection_exists": selection_path.exists(),
                "execution_snapshot_exists": execution_snapshot.exists(),
                "account_write_performed": False,
            },
        )

    target_seats = _dict_or_empty(target_plan.get("seats"))
    request_schema_version = str(compact_request.get("schema_version") or "")
    is_current_request = request_schema_version == AI_REQUEST_SCHEMA_VERSION
    known_legacy_request = request_schema_version in {
        "",
        "ai_trading_decision_compact_request_v1",
        "ai_trading_decision_compact_request_v2",
        "ai_trading_decision_compact_request_v3",
    }
    acceptable_seat_statuses = (
        {"accepted"}
        if is_current_request or is_authorized_rerun
        else {"accepted", "fallback"}
    )
    unavailable_seats = sorted(
        trader
        for trader in _TRADERS
        if str(_dict_or_empty(target_seats.get(trader)).get("status") or "")
        not in acceptable_seat_statuses
    )
    target_errors = [
        f"validated_target_seat_unavailable:{trader}"
        for trader in unavailable_seats
    ]
    if is_current_request and str(target_plan.get("status") or "") != "ready":
        target_errors.append("validated_target_plan_not_ready")
    if is_current_request and not isinstance(target_plan.get("portfolio_targets"), list):
        target_errors.append("validated_portfolio_targets_missing")
    if not is_current_request and not known_legacy_request:
        target_errors.append("validated_request_schema_unsupported")
    if target_errors:
        selection = _seal_selection_for_finalize(
            project_root=project,
            research_root=research,
            plan_date=plan_day,
            execution_date=execution_day,
            request_id=request_id,
            use_validated=False,
            reuse_existing=True,
        )
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                **receipt_base,
                "status": "materialization_rejected",
                "errors": target_errors,
                "execution_selection": selection,
                "account_write_performed": False,
            },
        )
    account_root = research / "accounts" / AI_TRACK_ID
    account_config = build_account_config_from_rolling_snapshot(
        account_root=account_root,
        as_of_date=plan_day,
        lane_id=AI_TRACK_ID,
    )
    fallback_root = research / "plans" / AI_TRACK_ID / "fallback" / plan_day
    _validate_existing_plan_root(
        plan_root=fallback_root,
        lane_id=AI_TRACK_ID,
        as_of_date=plan_day,
        plan_kind="a_fallback",
    )
    generation_config = build_replay_plan_generation_config(
        generated_plan_root=research / "plans" / AI_TRACK_ID / "validated",
        trader_rl_serving_registry_path=trader_rl_serving_registry_path,
        evaluation_seat_allocation_mode="equal_seat",
        evaluation_target_source="policy_raw_seat_local",
        base_config=base_generation_config,
    )
    payloads = _build_validated_plan_payloads(
        request_id=request_id,
        compact_request=compact_request,
        target_plan=target_plan,
        fallback_root=fallback_root,
        account_config=account_config,
        account_root=account_root,
        research_root=research,
        generation_config=generation_config,
        policy_version=str(policy.get("policy_version") or ""),
        plan_kind="a_validated",
        decision_timing=decision_timing,
        alpha_eligible=manifest.get("alpha_eligible") is not False,
    )
    target_root = research / "plans" / AI_TRACK_ID / "validated" / plan_day / request_id
    if target_root.exists():
        _validate_existing_plan_root(
            plan_root=target_root,
            lane_id=AI_TRACK_ID,
            as_of_date=plan_day,
            plan_kind="a_validated",
        )
        status = "materialized"
    else:
        staging_root = target_root.with_name(f".{request_id}.staging")
        _remove_abandoned_staging_directory(
            staging_root=staging_root,
            target_root=target_root,
        )
        staging_root.mkdir(parents=True, exist_ok=False)
        try:
            for filename, payload in payloads.items():
                _write_json_atomic(staging_root / filename, payload)
            if not authorized_rerun_can_supersede and (selection_path.exists() or execution_snapshot.exists()):
                return _write_finalize_receipt(
                    research_root=research,
                    request_id=request_id,
                    payload={
                        **receipt_base,
                        "status": "late_after_execution_seal",
                        "selection_exists": selection_path.exists(),
                        "execution_snapshot_exists": execution_snapshot.exists(),
                        "account_write_performed": False,
                    },
                )
            _publish_staged_directory(staging_root=staging_root, target_root=target_root)
        finally:
            if staging_root.exists() and not target_root.exists():
                _remove_abandoned_staging_directory(
                    staging_root=staging_root,
                    target_root=target_root,
                )
        status = "materialized"
    selection = (
        _apply_authorized_rerun_unlocked(
            research_root=research,
            plan_date=plan_day,
            execution_date=execution_day,
            request_id=request_id,
            target_root=target_root,
            compact_request=compact_request,
            policy_version=str(policy.get("policy_version") or ""),
            incident_recovery=incident_recovery,
        )
        if is_authorized_rerun
        else _seal_selection_for_finalize(
            project_root=project,
            research_root=research,
            plan_date=plan_day,
            execution_date=execution_day,
            request_id=request_id,
            use_validated=True,
        )
    )
    if str(selection.get("status") or "") == "conflict":
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                **receipt_base,
                "status": "execution_selection_conflict",
                "validated_plan_path": target_root.as_posix(),
                "validated_plan_content_digest": _plan_root_digest(target_root),
                "execution_selection": selection,
                "account_write_performed": False,
            },
        )
    return _write_finalize_receipt(
        research_root=research,
        request_id=request_id,
        payload={
            **receipt_base,
            "status": status,
            "validated_plan_path": target_root.as_posix(),
            "validated_plan_content_digest": _plan_root_digest(target_root),
            "execution_selection": selection,
            "account_write_performed": False,
        },
    )


def finalize_ai_trading_decision_shadow_plan(
    *,
    request_id: str,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
    now: datetime | None = None,
) -> JsonDict:
    """Serialize finalization with the same lock used by A preparation/recovery."""
    if not _REQUEST_ID_PATTERN.fullmatch(str(request_id)):
        raise ValueError("ai_trading_decision_request_id_invalid")
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return _finalize_ai_trading_decision_shadow_plan_unlocked(
            request_id=request_id,
            project_root=project,
            research_root=research,
            policy_path=policy_path,
            trader_rl_serving_registry_path=trader_rl_serving_registry_path,
            base_generation_config=base_generation_config,
            now=now,
        )
    lock_path = research / "locks" / "prepare_ai_trading_decision_shadow.lock"
    lock = try_acquire_process_lock(path=str(lock_path))
    if lock is None:
        return {
            "status": "busy",
            "request_id": request_id,
            "research_only": True,
            "write_performed": False,
            "reason": "shadow_finalize_process_lock_busy",
            "lock_path": lock_path.as_posix(),
        }
    try:
        return _finalize_ai_trading_decision_shadow_plan_unlocked(
            request_id=request_id,
            project_root=project,
            research_root=research,
            policy_path=policy_path,
            trader_rl_serving_registry_path=trader_rl_serving_registry_path,
            base_generation_config=base_generation_config,
            now=now,
        )
    finally:
        lock.release()


def finalize_pending_ai_trading_decision_shadow_plans(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    max_requests: int = 20,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
) -> JsonDict:
    """Finalize a bounded set of immutable runner receipts awaiting Docker validation."""
    if max_requests <= 0:
        raise ValueError("ai_shadow_finalize_max_requests_invalid")
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "research_only": True,
            "write_performed": False,
            "processed_count": 0,
            "results": [],
        }
    inbox_root = research / "inbox"
    request_ids = (
        sorted(
            path.name
            for path in inbox_root.iterdir()
            if path.is_dir() and _REQUEST_ID_PATTERN.fullmatch(path.name) and (path / "runner_receipt.json").is_file() and not (path / "shadow_finalize_receipt.json").exists()
        )
        if inbox_root.is_dir()
        else []
    )
    selected = request_ids[:max_requests]
    results: JsonRows = []
    for request_id in selected:
        try:
            results.append(
                finalize_ai_trading_decision_shadow_plan(
                    request_id=request_id,
                    project_root=project,
                    research_root=research,
                    policy_path=policy_path,
                    trader_rl_serving_registry_path=trader_rl_serving_registry_path,
                    base_generation_config=base_generation_config,
                )
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            results.append(
                {
                    "status": "failed",
                    "request_id": request_id,
                    "research_only": True,
                    "error": f"{type(exc).__name__}:{exc}",
                }
            )
    failed_count = sum(1 for row in results if str(row.get("status") or "") == "failed")
    return {
        "status": "failed" if failed_count else "processed" if results else "idle",
        "research_only": True,
        "processed_count": len(results),
        "failed_count": failed_count,
        "remaining_count": max(0, len(request_ids) - len(selected)),
        "results": results,
    }


__all__ = [
    "AI_EXECUTION_SELECTION_SCHEMA_VERSION",
    "AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION",
    "AI_SHADOW_PLAN_SCHEMA_VERSION",
    "AI_SHADOW_PREPARE_STAGE",
    "AI_SHADOW_VALIDATION_STAGE",
    "ensure_current_ai_trading_decision_outbox",
    "finalize_ai_trading_decision_shadow_plan",
    "finalize_pending_ai_trading_decision_shadow_plans",
    "prepare_ai_trading_decision_shadow_day",
    "prepare_ai_trading_decision_validation_rerun",
    "persist_ai_trading_decision_prepare_incident",
    "persist_ai_trading_decision_validation_incident",
    "seal_ai_trading_decision_execution_selection",
]
