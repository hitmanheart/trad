"""
文件路径：zservices/preflight/ai_trading_decision_exchange_service.py
文件名：ai_trading_decision_exchange_service.py
文件职责：
- 在唯一研究根发布不可变 AI 决策 outbox。
- 将主机侧不可信 inbox 与 receipt 做 Docker 侧身份、schema 和业务约束校验。
- 仅发布隔离 validated history/target/manifest，不写正式计划、订单、账户或 registry。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
)
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import ProcessLockBusy, acquire_process_lock
from zservices.preflight.ai_event_risk_ledger import (
    DEFAULT_LEDGER_RELATIVE_PATH,
    record_scan_receipt,
    upsert_events,
)
from zservices.preflight.ai_trading_decision_request_service import (
    AI_INPUT_ALLOWLIST_VERSION,
    AI_INPUT_SCHEMA_VERSION,
    AI_REQUEST_SCHEMA_VERSION,
    calculate_ai_input_fingerprint,
    validate_ai_model_input_allowlist,
)
from zservices.preflight.ai_trading_decision_tool_activity import (
    validate_runner_tool_activity_summary,
)
from zservices.trading.ai_trading_decision_plan_compiler import (
    compile_ai_trading_decision_target_plan,
    validate_external_ai_decision_evidence,
)

JsonDict = dict[str, object]

AI_EXCHANGE_SCHEMA_VERSION = "ai_trading_decision_exchange_v1"
AI_VALIDATOR_RECEIPT_SCHEMA_VERSION = "ai_trading_decision_validator_receipt_v1"
AI_RESEARCH_MANIFEST_SCHEMA_VERSION = "ai_trading_decision_research_manifest_v1"
AI_INCIDENT_RECOVERY_MODE = "authorized_rerun"
DEFAULT_POLICY_PATH = Path("config/ai_trading_decision_policy.json")
DEFAULT_RESEARCH_ROOT = Path("ai_trading/runtime")
AI_TEST_ROOT = Path("ai_trading/test")

_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_REQUEST_ID_PATTERN = re.compile(r"^atd_[0-9a-f]{32}$")
_COMPACT_REQUEST_KEYS = frozenset(
    {
        "schema_version",
        "input_schema_version",
        "track_id",
        "research_only",
        "write_performed",
        "status",
        "ai_input_fingerprint",
        "decision_clock",
        "upstream_identity_refs",
        "model_input",
        "preflight",
        "leakage_guard",
        "source_paths",
    }
)
_POLICY_KEYS = frozenset(
    {
        "schema_version",
        "enabled",
        "policy_version",
        "transport",
        "provider",
        "provider_base_url",
        "provider_wire_api",
        "provider_env_key",
        "provider_requires_openai_auth",
        "model",
        "reasoning_effort",
        "tested_cli_version",
        "timeout_seconds",
        "max_attempts",
        "premarket_timezone",
        "premarket_window_start",
        "premarket_deadline",
        "skill_paths",
        "reference_paths",
        "mcp_server",
        "output_schema_path",
        "max_targets_per_seat",
        "portfolio_max_position_account",
        "portfolio_gross_exposure_account",
    }
)
_POLICY_SNAPSHOT_KEYS = tuple(sorted(_POLICY_KEYS - {"enabled"}))
_DAILY_SKILL_PATHS = (
    "ai_trading/skills/stock-discovery/SKILL.md",
    "ai_trading/skills/market-research/SKILL.md",
    "ai_trading/skills/trading-decision/SKILL.md",
)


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


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    content = json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)


def _project_file(*, project_root: Path, relative_path: object) -> Path:
    raw = str(relative_path or "").strip().replace("\\", "/")
    if not raw:
        raise ValueError("project_file_path_missing")
    candidate = Path(raw)
    path = candidate if candidate.is_absolute() else project_root / candidate
    resolved_root = project_root.resolve()
    resolved = path.resolve()
    try:
        _ = resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"project_file_outside_root:{raw}") from exc
    if not resolved.is_file():
        raise ValueError(f"project_file_missing:{raw}")
    return resolved


def current_formal_plan_source_errors(
    *,
    request: Mapping[str, object],
    project_root: Path,
) -> list[str]:
    """Check that the request still identifies the on-disk formal plan."""
    source_paths_raw = request.get("source_paths")
    source_paths = (
        dict(source_paths_raw) if isinstance(source_paths_raw, Mapping) else {}
    )
    upstream_raw = request.get("upstream_identity_refs")
    upstream = dict(upstream_raw) if isinstance(upstream_raw, Mapping) else {}
    formal_plan_path = str(source_paths.get("formal_plan") or "").strip()
    expected_digest = str(upstream.get("formal_plan_content_digest") or "").strip()
    if not formal_plan_path:
        return ["current_formal_plan_path_missing"]
    if not _SHA256_PATTERN.fullmatch(expected_digest):
        return ["current_formal_plan_digest_invalid"]
    try:
        current_path = _project_file(
            project_root=project_root,
            relative_path=formal_plan_path,
        )
        current_digest = _file_digest(current_path)
    except (OSError, ValueError):
        return ["current_formal_plan_source_missing_or_invalid"]
    if current_digest != expected_digest:
        return ["current_formal_plan_digest_mismatch"]
    return []


def _path_label(path: Path, *, project_root: Path) -> str:
    return path.resolve().relative_to(project_root.resolve()).as_posix()


def _resolve_research_root(*, project_root: Path, research_root: str | Path) -> Path:
    candidate = Path(research_root)
    resolved = (candidate if candidate.is_absolute() else project_root / candidate).resolve()
    project = project_root.resolve()
    default_root = (project / DEFAULT_RESEARCH_ROOT).resolve()
    test_root = (project / AI_TEST_ROOT).resolve()
    try:
        relative = resolved.relative_to(project)
    except ValueError as exc:
        raise ValueError(f"ai_research_root_outside_project:{resolved.as_posix()}") from exc
    if resolved == default_root:
        return resolved
    try:
        _ = resolved.relative_to(test_root)
    except ValueError as exc:
        raise ValueError(f"ai_research_root_not_isolated:{relative.as_posix()}") from exc
    return resolved


def _positive_int(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"policy_{field}_invalid")
    return int(value)


def _bounded_float(value: object, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"policy_{field}_invalid")
    number = float(value)
    if not 0.0 < number <= 1.0:
        raise ValueError(f"policy_{field}_invalid")
    return number


def _parse_policy_time(value: object, *, field: str) -> time:
    raw = str(value or "").strip()
    try:
        parsed = time.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"policy_{field}_invalid") from exc
    if parsed.second or parsed.microsecond or parsed.tzinfo is not None:
        raise ValueError(f"policy_{field}_invalid")
    return parsed


def _premarket_window(
    *,
    policy: Mapping[str, object],
    execution_date: object,
) -> tuple[datetime, datetime]:
    execution_day = _strict_iso_date(execution_date)
    if execution_day is None:
        raise ValueError("premarket_execution_date_invalid")
    timezone_name = str(policy.get("premarket_timezone") or "").strip()
    try:
        timezone_info = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("policy_premarket_timezone_invalid") from exc
    window_start = _parse_policy_time(
        policy.get("premarket_window_start"),
        field="premarket_window_start",
    )
    deadline = _parse_policy_time(
        policy.get("premarket_deadline"),
        field="premarket_deadline",
    )
    execution = date.fromisoformat(execution_day)
    return (
        datetime.combine(execution, window_start, tzinfo=timezone_info),
        datetime.combine(execution, deadline, tzinfo=timezone_info),
    )


def _incident_recovery_errors(
    *,
    envelope: Mapping[str, object],
    compact: Mapping[str, object],
) -> list[str]:
    raw = envelope.get("incident_recovery")
    if raw is None:
        return []
    if not isinstance(raw, Mapping):
        return ["incident_recovery_identity_invalid"]
    recovery = dict(raw)
    required = {
        "schema_version",
        "mode",
        "incident_id",
        "incident_sha256",
        "incident_path",
        "failure_stage",
        "failure_reason",
        "failure_observed_at",
        "as_of_date",
        "alpha_eligible",
    }
    if set(recovery) != required:
        return ["incident_recovery_identity_invalid"]
    clock = compact.get("decision_clock")
    decision_clock = dict(clock) if isinstance(clock, Mapping) else {}
    failure_stage = str(recovery.get("failure_stage") or "")
    path_prefix = {
        "shadow_prepare": "incidents/prepare/",
        "shadow_validation": "incidents/validation/",
    }.get(failure_stage)
    if (
        str(recovery.get("schema_version") or "")
        != "ai_trading_decision_incident_recovery_v1"
        or str(recovery.get("mode") or "") != AI_INCIDENT_RECOVERY_MODE
        or path_prefix is None
        or recovery.get("alpha_eligible") is not False
        or str(recovery.get("as_of_date") or "")
        != str(decision_clock.get("as_of_date") or "")
        or not _SHA256_PATTERN.fullmatch(str(recovery.get("incident_id") or ""))
        or not _SHA256_PATTERN.fullmatch(str(recovery.get("incident_sha256") or ""))
        or not str(recovery.get("incident_path") or "").startswith(path_prefix)
        or _aware_iso_datetime(recovery.get("failure_observed_at")) is None
        or not str(recovery.get("failure_reason") or "").strip()
    ):
        return ["incident_recovery_identity_invalid"]
    return []


def _incident_recovery_file_errors(
    *,
    research_root: Path,
    envelope: Mapping[str, object],
) -> list[str]:
    raw = envelope.get("incident_recovery")
    if raw is None:
        return []
    if not isinstance(raw, Mapping):
        return ["incident_recovery_evidence_invalid"]
    recovery = dict(raw)
    relative = Path(str(recovery.get("incident_path") or ""))
    if relative.is_absolute() or ".." in relative.parts:
        return ["incident_recovery_evidence_path_invalid"]
    path = research_root / relative
    incident = _read_json_dict(path)
    if incident is None:
        return ["incident_recovery_evidence_missing_or_invalid"]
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
        if stage == "shadow_prepare"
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
    incident_id = str(recovery.get("incident_id") or "")
    schema_valid = (
        stage == "shadow_prepare"
        and str(incident.get("schema_version") or "")
        == "ai_trading_decision_prepare_incident_v1"
        and relative.parts[:2] == ("incidents", "prepare")
    ) or (
        stage == "shadow_validation"
        and str(incident.get("schema_version") or "")
        == "ai_trading_decision_validation_incident_v1"
        and relative.parts[:2] == ("incidents", "validation")
    )
    if (
        not schema_valid
        or str(incident.get("status") or "") != "failed"
        or incident.get("research_only") is not True
        or stage != str(recovery.get("failure_stage") or "")
        or str(incident.get("incident_id") or "") != incident_id
        or str(incident.get("as_of_date") or "")
        != str(recovery.get("as_of_date") or "")
        or str(incident.get("error") or "")
        != str(recovery.get("failure_reason") or "")
        or str(incident.get("observed_at") or "")
        != str(recovery.get("failure_observed_at") or "")
        or _content_digest(stable_content) != incident_id
        or _file_digest(path) != str(recovery.get("incident_sha256") or "")
    ):
        return ["incident_recovery_evidence_identity_invalid"]
    if stage == "shadow_validation":
        original_request_id = str(incident.get("original_request_id") or "")
        original_outbox_path = research_root / "outbox" / f"{original_request_id}.json"
        original_response_path = (
            research_root / "inbox" / original_request_id / "response.raw.json"
        )
        original_outbox = _read_json_dict(original_outbox_path)
        envelope_compact = envelope.get("compact_request")
        original_bundle_raw = (
            original_outbox.get("bundle") if original_outbox is not None else None
        )
        current_bundle_raw = envelope.get("bundle")
        original_bundle = (
            dict(original_bundle_raw)
            if isinstance(original_bundle_raw, Mapping)
            else {}
        )
        current_bundle = (
            dict(current_bundle_raw)
            if isinstance(current_bundle_raw, Mapping)
            else {}
        )
        if (
            original_outbox is None
            or not original_response_path.is_file()
            or _file_digest(original_outbox_path)
            != str(incident.get("original_outbox_sha256") or "")
            or _file_digest(original_response_path)
            != str(incident.get("original_response_sha256") or "")
            or _canonical_json(original_outbox.get("compact_request"))
            != _canonical_json(envelope_compact)
            or original_outbox.get("policy_sha256")
            != envelope.get("policy_sha256")
            or original_bundle.get("bundle_sha256")
            != current_bundle.get("bundle_sha256")
        ):
            return ["incident_recovery_source_identity_invalid"]
    return []


def load_ai_trading_decision_policy(
    *,
    project_root: str | Path = ".",
    policy_path: str | Path = DEFAULT_POLICY_PATH,
) -> JsonDict:
    """Load and strictly validate the credential-free P1 policy SSOT."""
    root = Path(project_root)
    path = _project_file(project_root=root, relative_path=policy_path)
    policy = _read_json_dict(path)
    if policy is None:
        raise ValueError("ai_trading_decision_policy_invalid_json")
    if set(policy) != _POLICY_KEYS:
        raise ValueError("ai_trading_decision_policy_keys_invalid")
    if str(policy.get("schema_version") or "") != "ai_trading_decision_policy_v4":
        raise ValueError("ai_trading_decision_policy_schema_invalid")
    if not isinstance(policy.get("enabled"), bool):
        raise ValueError("ai_trading_decision_policy_enabled_invalid")
    for field in (
        "policy_version",
        "provider",
        "provider_base_url",
        "provider_wire_api",
        "provider_env_key",
        "model",
        "reasoning_effort",
        "tested_cli_version",
        "output_schema_path",
        "premarket_timezone",
        "premarket_window_start",
        "premarket_deadline",
    ):
        if not str(policy.get(field) or "").strip():
            raise ValueError(f"ai_trading_decision_policy_{field}_missing")
    if str(policy.get("transport") or "") != "codex_cli":
        raise ValueError("ai_trading_decision_policy_transport_invalid")
    if str(policy.get("provider_wire_api") or "") != "responses":
        raise ValueError("ai_trading_decision_policy_provider_wire_api_invalid")
    if not isinstance(policy.get("provider_requires_openai_auth"), bool):
        raise ValueError("ai_trading_decision_policy_provider_auth_mode_invalid")
    _positive_int(policy.get("timeout_seconds"), field="timeout_seconds")
    attempts = _positive_int(policy.get("max_attempts"), field="max_attempts")
    if attempts > 3:
        raise ValueError("policy_max_attempts_too_large")
    if str(policy.get("premarket_timezone") or "") != "Asia/Shanghai":
        raise ValueError("policy_premarket_timezone_invalid")
    window_start, deadline = _premarket_window(
        policy=policy,
        execution_date="2000-01-03",
    )
    if deadline <= window_start:
        raise ValueError("policy_premarket_window_invalid")
    if (deadline - window_start).total_seconds() < _positive_int(
        policy.get("timeout_seconds"),
        field="timeout_seconds",
    ):
        raise ValueError("policy_premarket_window_shorter_than_timeout")
    _positive_int(policy.get("max_targets_per_seat"), field="max_targets_per_seat")
    _bounded_float(
        policy.get("portfolio_max_position_account"),
        field="portfolio_max_position_account",
    )
    _bounded_float(
        policy.get("portfolio_gross_exposure_account"),
        field="portfolio_gross_exposure_account",
    )
    skills = policy.get("skill_paths")
    if (
        not isinstance(skills, list)
        or tuple(skills) != _DAILY_SKILL_PATHS
        or any(not isinstance(item, str) or not item.strip() for item in skills)
    ):
        raise ValueError("ai_trading_decision_policy_skill_paths_invalid")
    if len(set(skills)) != len(skills):
        raise ValueError("ai_trading_decision_policy_skill_paths_duplicate")
    references = policy.get("reference_paths")
    if not isinstance(references, list) or not references or any(
        not isinstance(item, str) or not item.strip() for item in references
    ):
        raise ValueError("ai_trading_decision_policy_reference_paths_invalid")
    mcp_raw = policy.get("mcp_server")
    mcp = dict(mcp_raw) if isinstance(mcp_raw, Mapping) else {}
    if set(mcp) != {
        "name",
        "required",
        "url_env_key",
        "allowed_host",
        "default_tools_approval_mode",
        "enabled_tools",
    }:
        raise ValueError("ai_trading_decision_policy_mcp_server_keys_invalid")
    if not isinstance(mcp.get("required"), bool):
        raise ValueError("ai_trading_decision_policy_mcp_required_invalid")
    for field in ("name", "url_env_key", "allowed_host"):
        if not str(mcp.get(field) or "").strip():
            raise ValueError(f"ai_trading_decision_policy_mcp_{field}_missing")
    if not re.fullmatch(r"[a-z0-9.-]+", str(mcp.get("allowed_host") or "")):
        raise ValueError("ai_trading_decision_policy_mcp_allowed_host_invalid")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(mcp.get("url_env_key") or "")):
        raise ValueError("ai_trading_decision_policy_mcp_url_env_key_invalid")
    if str(mcp.get("default_tools_approval_mode") or "") != "approve":
        raise ValueError("ai_trading_decision_policy_mcp_approval_mode_invalid")
    enabled_tools = mcp.get("enabled_tools")
    if (
        not isinstance(enabled_tools, list)
        or not enabled_tools
        or len(enabled_tools) > 40
        or any(
            not isinstance(item, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item)
            for item in enabled_tools
        )
        or len(set(enabled_tools)) != len(enabled_tools)
    ):
        raise ValueError("ai_trading_decision_policy_mcp_enabled_tools_invalid")
    return policy


def _artifact_identity(
    path: Path,
    *,
    project_root: Path,
    workspace_path: str | None = None,
) -> JsonDict:
    identity: JsonDict = {
        "path": _path_label(path, project_root=project_root),
        "sha256": _file_digest(path),
        "size_bytes": path.stat().st_size,
    }
    if workspace_path is not None:
        identity["workspace_path"] = workspace_path
    return identity


def _bundle_workspace_path(relative_path: str) -> str:
    prefix = "ai_trading/skills/"
    normalized = relative_path.replace("\\", "/")
    if normalized == "ai_trading/system/trading_system.md":
        return ".agents/system/trading_system.md"
    if not normalized.startswith(prefix):
        raise ValueError(f"ai_bundle_path_outside_workspace:{relative_path}")
    return f".agents/skills/{normalized.removeprefix(prefix)}"


def _policy_bundle(
    *,
    policy: Mapping[str, object],
    project_root: Path,
) -> JsonDict:
    skills_raw = policy.get("skill_paths")
    skills = skills_raw if isinstance(skills_raw, list) else []
    skill_identities = []
    for item in skills:
        relative_path = str(item)
        skill_identities.append(
            _artifact_identity(
                _project_file(project_root=project_root, relative_path=relative_path),
                project_root=project_root,
                workspace_path=_bundle_workspace_path(relative_path),
            )
        )
    schema_path = _project_file(
        project_root=project_root,
        relative_path=policy.get("output_schema_path"),
    )
    references_raw = policy.get("reference_paths")
    references = references_raw if isinstance(references_raw, list) else []
    reference_identities = []
    for item in references:
        relative_path = str(item)
        reference_identities.append(
            _artifact_identity(
                _project_file(project_root=project_root, relative_path=relative_path),
                project_root=project_root,
                workspace_path=_bundle_workspace_path(relative_path),
            )
        )
    bundle: JsonDict = {
        "skills": skill_identities,
        "references": reference_identities,
        "output_schema": _artifact_identity(schema_path, project_root=project_root),
    }
    bundle["bundle_sha256"] = _content_digest(bundle)
    return bundle


def build_ai_trading_decision_policy_identity(
    *,
    project_root: str | Path = ".",
    policy_path: str | Path = DEFAULT_POLICY_PATH,
) -> JsonDict:
    """Return the current policy and skill-bundle identity for read-only consumers."""
    root = Path(project_root)
    policy = load_ai_trading_decision_policy(project_root=root, policy_path=policy_path)
    bundle = _policy_bundle(policy=policy, project_root=root)
    return {
        "policy_version": str(policy.get("policy_version") or ""),
        "policy_sha256": _content_digest(policy),
        "bundle_sha256": str(bundle.get("bundle_sha256") or ""),
    }


def _policy_snapshot(policy: Mapping[str, object]) -> JsonDict:
    return {field: policy.get(field) for field in _POLICY_SNAPSHOT_KEYS}


def _strict_iso_date(value: object) -> str | None:
    raw = str(value or "").strip()
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    return raw if parsed.isoformat() == raw else None


def _aware_iso_datetime(value: object) -> datetime | None:
    raw = str(value or "").strip()
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.utcoffset() is not None else None


def _compact_request_errors(request: Mapping[str, object]) -> list[str]:
    errors: list[str] = []
    if set(request) != _COMPACT_REQUEST_KEYS:
        errors.append("compact_request_keys_invalid")
    if str(request.get("schema_version") or "") != AI_REQUEST_SCHEMA_VERSION:
        errors.append("compact_request_schema_invalid")
    if str(request.get("input_schema_version") or "") != AI_INPUT_SCHEMA_VERSION:
        errors.append("compact_request_input_schema_invalid")
    if request.get("research_only") is not True or str(request.get("track_id") or "") != "A":
        errors.append("compact_request_research_boundary_invalid")
    if request.get("write_performed") is not False:
        errors.append("compact_request_write_boundary_invalid")
    if str(request.get("status") or "") != "ready":
        errors.append("compact_request_not_ready")

    decision_clock_raw = request.get("decision_clock")
    decision_clock = dict(decision_clock_raw) if isinstance(decision_clock_raw, Mapping) else {}
    as_of_date = _strict_iso_date(decision_clock.get("as_of_date"))
    execution_date = _strict_iso_date(decision_clock.get("execution_date"))
    cutoff = _aware_iso_datetime(decision_clock.get("decision_cutoff"))
    if str(decision_clock.get("status") or "") != "ready":
        errors.append("compact_request_decision_clock_not_ready")
    if as_of_date is None:
        errors.append("compact_request_as_of_date_invalid")
    if execution_date is None:
        errors.append("compact_request_execution_date_invalid")
    elif as_of_date is not None and execution_date <= as_of_date:
        errors.append("compact_request_execution_date_not_after_as_of_date")
    if cutoff is None:
        errors.append("compact_request_decision_cutoff_invalid")
    elif as_of_date is not None and cutoff.date().isoformat() != as_of_date:
        errors.append("compact_request_decision_cutoff_date_mismatch")
    blockers = decision_clock.get("blockers")
    if not isinstance(blockers, list) or blockers:
        errors.append("compact_request_decision_clock_blocked")

    model_input_raw = request.get("model_input")
    model_input = dict(model_input_raw) if isinstance(model_input_raw, Mapping) else {}
    errors.extend(
        f"compact_request_allowlist:{item}"
        for item in validate_ai_model_input_allowlist(model_input_raw)
    )
    decision_context_raw = model_input.get("decision_context")
    decision_context = (
        dict(decision_context_raw) if isinstance(decision_context_raw, Mapping) else {}
    )
    for field in ("as_of_date", "decision_cutoff", "execution_date"):
        if decision_context.get(field) != decision_clock.get(field):
            errors.append(f"compact_request_decision_context_{field}_mismatch")

    upstream_raw = request.get("upstream_identity_refs")
    upstream = dict(upstream_raw) if isinstance(upstream_raw, Mapping) else None
    if upstream is None:
        errors.append("compact_request_upstream_identity_refs_invalid")
    fingerprint = str(request.get("ai_input_fingerprint") or "")
    if not _SHA256_PATTERN.fullmatch(fingerprint):
        errors.append("compact_request_fingerprint_invalid")
    elif upstream is not None and model_input:
        expected_fingerprint = calculate_ai_input_fingerprint(
            decision_clock=decision_clock,
            upstream_identity_refs=upstream,
            model_input=model_input,
        )
        if fingerprint != expected_fingerprint:
            errors.append("compact_request_fingerprint_mismatch")

    preflight_raw = request.get("preflight")
    preflight = dict(preflight_raw) if isinstance(preflight_raw, Mapping) else {}
    if str(preflight.get("status") or "") != "ready":
        errors.append("compact_request_preflight_not_ready")
    preflight_blockers = preflight.get("blockers")
    if not isinstance(preflight_blockers, list) or preflight_blockers:
        errors.append("compact_request_preflight_blocked")

    leakage_raw = request.get("leakage_guard")
    leakage = dict(leakage_raw) if isinstance(leakage_raw, Mapping) else {}
    if str(leakage.get("status") or "") != "passed":
        errors.append("compact_request_leakage_guard_not_passed")
    if str(leakage.get("allowlist_version") or "") != AI_INPUT_ALLOWLIST_VERSION:
        errors.append("compact_request_allowlist_version_mismatch")
    forbidden_paths = leakage.get("forbidden_paths")
    if not isinstance(forbidden_paths, list) or forbidden_paths:
        errors.append("compact_request_forbidden_paths_present")
    if not isinstance(request.get("source_paths"), Mapping):
        errors.append("compact_request_source_paths_invalid")
    return sorted(set(errors))


def build_ai_trading_decision_outbox_envelope(
    *,
    compact_request: Mapping[str, object],
    project_root: str | Path = ".",
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    incident_recovery: Mapping[str, object] | None = None,
) -> JsonDict:
    """Build one deterministic immutable exchange envelope without writing it."""
    root = Path(project_root)
    policy = load_ai_trading_decision_policy(project_root=root, policy_path=policy_path)
    if policy.get("enabled") is not True:
        raise ValueError("ai_trading_decision_disabled")
    request = dict(compact_request)
    request_errors = _compact_request_errors(request)
    if request_errors:
        raise ValueError(request_errors[0])
    fingerprint = str(request.get("ai_input_fingerprint") or "")

    bundle = _policy_bundle(policy=policy, project_root=root)
    policy_sha256 = _content_digest(policy)
    identity = {
        "ai_input_fingerprint": fingerprint,
        "policy_version": policy.get("policy_version"),
        "policy_sha256": policy_sha256,
        "bundle_sha256": bundle.get("bundle_sha256"),
        "incident_recovery": dict(incident_recovery or {}),
    }
    request_id = f"atd_{_content_digest(identity)[:32]}"
    decision_clock = request.get("decision_clock")
    decision_clock_value = dict(decision_clock) if isinstance(decision_clock, Mapping) else {}
    envelope: JsonDict = {
        "schema_version": AI_EXCHANGE_SCHEMA_VERSION,
        "request_id": request_id,
        "track_id": "A",
        "research_only": True,
        "as_of_date": str(decision_clock_value.get("as_of_date") or ""),
        "ai_input_fingerprint": fingerprint,
        "compact_request_sha256": _content_digest(request),
        "policy_sha256": policy_sha256,
        "policy": _policy_snapshot(policy),
        "bundle": bundle,
        "compact_request": request,
    }
    if incident_recovery is not None:
        envelope["incident_recovery"] = dict(incident_recovery)
        recovery_errors = _incident_recovery_errors(
            envelope=envelope,
            compact=request,
        )
        if recovery_errors:
            raise ValueError(recovery_errors[0])
    envelope["outbox_sha256"] = _content_digest(envelope)
    return envelope


def publish_ai_trading_decision_outbox(
    *,
    compact_request: Mapping[str, object],
    project_root: str | Path = ".",
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    incident_recovery: Mapping[str, object] | None = None,
) -> JsonDict:
    """Atomically publish a ready envelope; same id with different content is rejected."""
    envelope = build_ai_trading_decision_outbox_envelope(
        compact_request=compact_request,
        project_root=project_root,
        policy_path=policy_path,
        incident_recovery=incident_recovery,
    )
    root = _resolve_research_root(project_root=Path(project_root), research_root=research_root)
    path = root / "outbox" / f"{envelope['request_id']}.json"
    lock_path = root / "locks" / "publish_ai_trading_decision_outbox.lock"
    try:
        lock = acquire_process_lock(path=str(lock_path), timeout_seconds=5.0)
    except ProcessLockBusy as exc:
        raise ValueError("ai_trading_decision_outbox_publish_busy") from exc
    try:
        existing = _read_json_dict(path) if path.exists() else None
        if existing is not None:
            if _canonical_json(existing) != _canonical_json(envelope):
                raise ValueError("immutable_outbox_content_conflict")
            return {
                "status": "exists",
                "request_id": envelope["request_id"],
                "path": path.as_posix(),
            }
        if path.exists():
            raise ValueError("immutable_outbox_existing_invalid_json")
        _write_json_atomic(path, envelope)
        return {
            "status": "published",
            "request_id": envelope["request_id"],
            "path": path.as_posix(),
        }
    finally:
        lock.release()


def _validator_receipt(
    *,
    request_id: str,
    status: str,
    errors: Sequence[str],
    published_paths: Mapping[str, object] | None = None,
    validated_at: str | None = None,
) -> JsonDict:
    return {
        "schema_version": AI_VALIDATOR_RECEIPT_SCHEMA_VERSION,
        "request_id": request_id,
        "status": status,
        "validated_at": validated_at or datetime.now(tz=timezone.utc).isoformat(),
        "errors": sorted(set(str(item) for item in errors)),
        "published_paths": dict(published_paths or {}),
    }


def _runner_finished_after_premarket_deadline(
    *,
    runner_receipt: Mapping[str, object],
    policy: Mapping[str, object],
    compact_request: Mapping[str, object],
) -> bool:
    """Return whether a terminal runner result arrived after the AI cutoff.

    A semantic validator rejection before the cutoff is retryable.  The
    finalizer must not seal the RAW continuity selection in that interval,
    otherwise the next scheduled premarket attempt can never repair it.
    """
    finished_at = _aware_iso_datetime(runner_receipt.get("finished_at"))
    clock_raw = compact_request.get("decision_clock")
    clock = dict(clock_raw) if isinstance(clock_raw, Mapping) else {}
    try:
        _, deadline = _premarket_window(
            policy=policy,
            execution_date=clock.get("execution_date"),
        )
    except ValueError:
        return True
    return finished_at is None or finished_at >= deadline


def _mark_current_root_manifest_stale_after_rejection(
    *,
    research_root: Path,
    request_id: str,
    errors: Sequence[str],
    checked_at: str,
) -> None:
    """Keep latest and per-request history pointers from claiming rejection is valid."""
    normalized_errors = sorted(set(str(item) for item in errors))
    manifest_path = research_root / "manifest.json"
    current = _read_json_dict(manifest_path)
    if current is not None and str(current.get("latest_request_id") or "") == request_id:
        updated = dict(current)
        updated["status"] = "stale"
        updated["latest_validator_status"] = "rejected"
        updated["latest_validator_errors"] = normalized_errors
        updated["latest_validator_checked_at"] = str(checked_at or "")
        _write_json_atomic(manifest_path, updated)

    # A request can be revalidated after a previously published history
    # artifact has drifted (for example, a receipt was rewritten).  Mark that
    # artifact stale as well; otherwise history/manifest.json would continue
    # to look validated while the current validator receipt is rejected.
    history_root = research_root / "history"
    if not history_root.is_dir():
        return
    for history_manifest_path in history_root.glob(f"*/{request_id}/manifest.json"):
        history_manifest = _read_json_dict(history_manifest_path)
        if history_manifest is None or str(history_manifest.get("request_id") or "") != request_id:
            continue
        updated_history = dict(history_manifest)
        updated_history["status"] = "stale"
        updated_history["validator_status"] = "rejected"
        updated_history["validator_errors"] = normalized_errors
        updated_history["validator_checked_at"] = str(checked_at or "")
        _write_json_atomic(history_manifest_path, updated_history)


def _validate_response_schema(response: Mapping[str, object], schema: Mapping[str, object]) -> list[str]:
    validator = Draft202012Validator(dict(schema))
    return sorted(
        f"response_schema:{'/'.join(str(item) for item in error.absolute_path) or '<root>'}:{error.message}"
        for error in validator.iter_errors(dict(response))
    )


def _current_bundle_errors(
    *,
    envelope: Mapping[str, object],
    policy: Mapping[str, object],
    project_root: Path,
) -> list[str]:
    errors: list[str] = []
    if str(envelope.get("policy_sha256") or "") != _content_digest(policy):
        errors.append("policy_content_drift")
    expected_bundle = _policy_bundle(policy=policy, project_root=project_root)
    envelope_bundle = envelope.get("bundle")
    if not isinstance(envelope_bundle, Mapping) or _canonical_json(envelope_bundle) != _canonical_json(expected_bundle):
        errors.append("skill_or_schema_bundle_drift")
    return errors


def _compiled_target_publish_errors(target: Mapping[str, object]) -> list[str]:
    """Require a complete AI-owned account portfolio before validated publish."""
    errors: list[str] = []
    if str(target.get("status") or "") != "ready":
        errors.append("compiled_target_not_ready")
    seats_raw = target.get("seats")
    seats = dict(seats_raw) if isinstance(seats_raw, Mapping) else {}
    expected_traders = {str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
    if set(seats) != expected_traders:
        errors.append("compiled_target_trader_coverage_invalid")
    else:
        for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            seat_raw = seats.get(trader)
            seat = dict(seat_raw) if isinstance(seat_raw, Mapping) else {}
            if str(seat.get("status") or "") != "accepted":
                errors.append(f"compiled_target_seat_not_accepted:{trader}")
    if "portfolio_targets" not in target or not isinstance(
        target.get("portfolio_targets"),
        list,
    ):
        errors.append("compiled_target_portfolio_missing")
    diagnostics_raw = target.get("diagnostics")
    diagnostics = (
        dict(diagnostics_raw) if isinstance(diagnostics_raw, Mapping) else {}
    )
    semantic_errors = diagnostics.get("response_errors")
    if isinstance(semantic_errors, list):
        errors.extend(
            f"compiled_target_semantic:{item}"
            for item in semantic_errors
            if str(item).strip()
        )
    return errors


def _runner_receipt_errors(
    *,
    receipt: Mapping[str, object],
    envelope: Mapping[str, object],
    outbox_path: Path,
    response_path: Path,
) -> list[str]:
    errors: list[str] = []
    policy = envelope.get("policy")
    policy_snapshot = dict(policy) if isinstance(policy, Mapping) else {}
    mcp_snapshot_raw = policy_snapshot.get("mcp_server")
    mcp_snapshot = dict(mcp_snapshot_raw) if isinstance(mcp_snapshot_raw, Mapping) else {}
    mcp_enabled_tools_raw = mcp_snapshot.get("enabled_tools")
    mcp_enabled_tools = (
        list(mcp_enabled_tools_raw) if isinstance(mcp_enabled_tools_raw, list) else []
    )
    recovery_raw = envelope.get("incident_recovery")
    incident_recovery = (
        dict(recovery_raw) if isinstance(recovery_raw, Mapping) else None
    )
    expected = {
        "request_id": envelope.get("request_id"),
        "outbox_sha256": envelope.get("outbox_sha256"),
        "provider": policy_snapshot.get("provider"),
        "provider_base_url": policy_snapshot.get("provider_base_url"),
        "provider_wire_api": policy_snapshot.get("provider_wire_api"),
        "provider_requires_openai_auth": policy_snapshot.get(
            "provider_requires_openai_auth"
        ),
        "model": policy_snapshot.get("model"),
        "reasoning_effort": policy_snapshot.get("reasoning_effort"),
        "mcp_server": "" if incident_recovery is not None else mcp_snapshot.get("name"),
        "mcp_enabled_tools_count": (
            0 if incident_recovery is not None else len(mcp_enabled_tools)
        ),
        "mcp_enabled_tools_sha256": _content_digest(
            [] if incident_recovery is not None else mcp_enabled_tools
        ),
        "sandbox": "read-only",
        "workspace_mode": "minimal_request_bundle_v1",
    }
    if str(receipt.get("status") or "") != "success":
        errors.append(f"runner_status_not_success:{receipt.get('status')}")
    if str(receipt.get("schema_version") or "") != "ai_trading_decision_runner_receipt_v2":
        errors.append("runner_schema_version_mismatch")
    if receipt.get("historical_replay") is True:
        errors.append("runner_historical_replay_not_allowed")
    expected_mcp_statuses = (
        {"disabled_for_authorized_rerun"}
        if incident_recovery is not None
        else {"configured", "unavailable"}
    )
    if str(receipt.get("mcp_status") or "") not in expected_mcp_statuses:
        errors.append("runner_mcp_status_invalid")
    compact_raw = envelope.get("compact_request")
    compact = dict(compact_raw) if isinstance(compact_raw, Mapping) else {}
    decision_clock_raw = compact.get("decision_clock")
    decision_clock = (
        dict(decision_clock_raw) if isinstance(decision_clock_raw, Mapping) else {}
    )
    window_start: datetime | None = None
    deadline: datetime | None = None
    try:
        window_start, deadline = _premarket_window(
            policy=policy_snapshot,
            execution_date=decision_clock.get("execution_date"),
        )
    except ValueError as exc:
        errors.append(str(exc))
    started_at = _aware_iso_datetime(receipt.get("started_at"))
    finished_at = _aware_iso_datetime(receipt.get("finished_at"))
    if started_at is None:
        errors.append("runner_started_at_invalid")
    elif window_start is not None:
        if incident_recovery is None and (
            started_at < window_start
            or (deadline is not None and started_at > deadline)
        ):
            errors.append("runner_started_outside_premarket_window")
        elif incident_recovery is not None and (
            started_at < window_start
        ):
            errors.append("runner_started_outside_incident_recovery_window")
    if finished_at is None:
        errors.append("runner_finished_at_invalid")
    elif (
        started_at is not None
        and finished_at < started_at
    ):
        errors.append("runner_finished_before_started")
    elif incident_recovery is None and deadline is not None and finished_at > deadline:
        errors.append("runner_finished_after_premarket_deadline")
    if incident_recovery is not None:
        expected_kind = "authorized_rerun"
        if str(receipt.get("recovery_mode") or "") != AI_INCIDENT_RECOVERY_MODE:
            errors.append("runner_recovery_mode_mismatch")
        if str(receipt.get("recovery_kind") or "") != expected_kind:
            errors.append("runner_recovery_kind_mismatch")
        if receipt.get("incident_id") != incident_recovery.get("incident_id"):
            errors.append("runner_incident_id_mismatch")
        if receipt.get("incident_sha256") != incident_recovery.get("incident_sha256"):
            errors.append("runner_incident_sha256_mismatch")
    if not re.fullmatch(
        r"codex-cli [0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?",
        str(receipt.get("cli_version") or ""),
    ):
        errors.append("runner_cli_version_invalid")
    for field, value in expected.items():
        if receipt.get(field) != value:
            errors.append(f"runner_{field}_mismatch")
    if receipt.get("exit_code") != 0:
        errors.append("runner_exit_code_not_zero")
    tool_activity_status = str(receipt.get("tool_activity_status") or "")
    raw_tool_event_count = receipt.get("tool_event_count")
    if isinstance(raw_tool_event_count, bool) or not isinstance(raw_tool_event_count, int):
        errors.append("runner_tool_event_count_invalid")
        tool_event_count = -1
    else:
        tool_event_count = raw_tool_event_count
        if tool_event_count < 0:
            errors.append("runner_tool_event_count_invalid")
    errors.extend(
        validate_runner_tool_activity_summary(
            receipt=receipt,
            tool_activity_status=tool_activity_status,
            tool_event_count=tool_event_count,
            incident_recovery=incident_recovery,
        )
    )
    outbox_file_sha256 = str(receipt.get("outbox_file_sha256") or "")
    if (
        not _SHA256_PATTERN.fullmatch(outbox_file_sha256)
        or outbox_file_sha256 != _file_digest(outbox_path)
    ):
        errors.append("runner_outbox_file_sha256_mismatch")
    response_file_sha256 = str(receipt.get("response_file_sha256") or "")
    if (
        not _SHA256_PATTERN.fullmatch(response_file_sha256)
        or response_file_sha256 != _file_digest(response_path)
    ):
        errors.append("runner_response_file_sha256_mismatch")
    flags = receipt.get("required_flags")
    expected_flags = [
        "--json",
        "--disable",
        "plugins",
        "--disable",
        "remote_plugin",
        "--output-schema",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--ignore-rules",
        "--skip-git-repo-check",
    ]
    if flags != expected_flags:
        errors.append("runner_required_flags_mismatch")
    return errors


def _runner_workspace_errors(
    *,
    inbox_dir: Path,
    outbox_path: Path,
    envelope: Mapping[str, object],
) -> list[str]:
    errors: list[str] = []
    workspace_root = (inbox_dir / "runner_workspace").resolve()
    try:
        _ = workspace_root.relative_to(inbox_dir.resolve())
    except ValueError:
        return ["runner_workspace_outside_inbox"]
    if not workspace_root.is_dir():
        return ["runner_workspace_missing"]

    expected: dict[str, str] = {"outbox.json": _file_digest(outbox_path)}
    bundle_raw = envelope.get("bundle")
    bundle = dict(bundle_raw) if isinstance(bundle_raw, Mapping) else {}
    artifact_values: list[object] = [bundle.get("output_schema")]
    skills = bundle.get("skills")
    if isinstance(skills, list):
        artifact_values.extend(skills)
    else:
        errors.append("runner_workspace_bundle_skills_invalid")
    references = bundle.get("references")
    if isinstance(references, list):
        artifact_values.extend(references)
    else:
        errors.append("runner_workspace_bundle_references_invalid")
    for artifact_value in artifact_values:
        if not isinstance(artifact_value, Mapping):
            errors.append("runner_workspace_bundle_artifact_invalid")
            continue
        artifact_path = str(
            artifact_value.get("workspace_path") or artifact_value.get("path") or ""
        ).replace("\\", "/")
        sha256 = str(artifact_value.get("sha256") or "")
        candidate = Path(artifact_path)
        if (
            not artifact_path
            or candidate.is_absolute()
            or ".." in candidate.parts
            or not _SHA256_PATTERN.fullmatch(sha256)
        ):
            errors.append(
                f"runner_workspace_bundle_identity_invalid:{artifact_path or '<missing>'}"
            )
            continue
        if artifact_path in expected and expected[artifact_path] != sha256:
            errors.append(f"runner_workspace_duplicate_conflict:{artifact_path}")
            continue
        expected[artifact_path] = sha256

    actual: dict[str, Path] = {}
    for candidate_path in workspace_root.rglob("*"):
        if candidate_path.is_symlink():
            errors.append(
                "runner_workspace_symlink_forbidden:"
                f"{candidate_path.relative_to(workspace_root).as_posix()}"
            )
            continue
        if candidate_path.is_file():
            actual[candidate_path.relative_to(workspace_root).as_posix()] = candidate_path
    if set(actual) != set(expected):
        errors.append("runner_workspace_file_set_mismatch")
    for relative_path in sorted(set(actual) & set(expected)):
        if _file_digest(actual[relative_path]) != expected[relative_path]:
            errors.append(f"runner_workspace_file_sha256_mismatch:{relative_path}")
    return errors


def _publish_validated_history(
    *,
    research_root: Path,
    request_id: str,
    as_of_date: str,
    response: Mapping[str, object],
    target: Mapping[str, object],
    manifest: Mapping[str, object],
) -> JsonDict:
    history_root = (research_root / "history").resolve()
    target_dir = history_root / as_of_date / request_id
    try:
        _ = target_dir.resolve().relative_to(history_root)
    except ValueError as exc:
        raise ValueError("validated_history_target_outside_research_history") from exc
    expected = {
        "response.validated.json": dict(response),
        "target_portfolio.json": dict(target),
        "manifest.json": dict(manifest),
    }
    if target_dir.exists():
        for name, payload in expected.items():
            existing = _read_json_dict(target_dir / name)
            if existing is None or _canonical_json(existing) != _canonical_json(payload):
                raise ValueError(f"validated_history_content_conflict:{name}")
        return {name: (target_dir / name).as_posix() for name in expected}

    staging = target_dir.parent / f".{request_id}.staging"
    resolved_parent = target_dir.parent.resolve()
    resolved_staging = staging.resolve()
    try:
        _ = resolved_staging.relative_to(resolved_parent)
    except ValueError as exc:
        raise ValueError("validated_history_staging_outside_target") from exc
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=False)
    try:
        for name, payload in expected.items():
            _write_json_atomic(staging / name, payload)
        staging.replace(target_dir)
    except (OSError, RuntimeError, TypeError, ValueError):
        if staging.exists():
            shutil.rmtree(staging)
        raise
    return {name: (target_dir / name).as_posix() for name in expected}


def validate_and_publish_ai_trading_decision_response(
    *,
    request_id: str,
    project_root: str | Path = ".",
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
) -> JsonDict:
    """Validate one untrusted inbox and publish only isolated research artifacts."""
    if not _REQUEST_ID_PATTERN.fullmatch(request_id):
        raise ValueError("ai_trading_decision_request_id_invalid")
    root = Path(project_root)
    research = _resolve_research_root(project_root=root, research_root=research_root)
    outbox_path = research / "outbox" / f"{request_id}.json"
    inbox_dir = research / "inbox" / request_id
    receipt_path = inbox_dir / "runner_receipt.json"
    response_path = inbox_dir / "response.raw.json"
    validator_receipt_path = inbox_dir / "validator_receipt.json"
    envelope = _read_json_dict(outbox_path)
    runner_receipt = _read_json_dict(receipt_path)
    response = _read_json_dict(response_path)
    errors: list[str] = []
    if envelope is None:
        errors.append("outbox_missing_or_invalid")
    if runner_receipt is None:
        errors.append("runner_receipt_missing_or_invalid")
    if response is None:
        errors.append("response_missing_or_invalid")
    if envelope is None or runner_receipt is None or response is None:
        validation_receipt = _validator_receipt(
            request_id=request_id,
            status="rejected",
            errors=errors,
        )
        _write_json_atomic(validator_receipt_path, validation_receipt)
        _mark_current_root_manifest_stale_after_rejection(
            research_root=research,
            request_id=request_id,
            errors=errors,
            checked_at=str(validation_receipt.get("validated_at") or ""),
        )
        return validation_receipt

    if str(envelope.get("schema_version") or "") != AI_EXCHANGE_SCHEMA_VERSION:
        errors.append("outbox_schema_invalid")
    if str(envelope.get("request_id") or "") != request_id:
        errors.append("outbox_request_id_mismatch")
    outbox_without_digest = dict(envelope)
    recorded_outbox_digest = str(outbox_without_digest.pop("outbox_sha256", "") or "")
    if not _SHA256_PATTERN.fullmatch(recorded_outbox_digest) or recorded_outbox_digest != _content_digest(outbox_without_digest):
        errors.append("outbox_digest_invalid")
    compact_request = envelope.get("compact_request")
    compact = dict(compact_request) if isinstance(compact_request, Mapping) else {}
    incident_recovery_raw = envelope.get("incident_recovery")
    incident_recovery = (
        dict(incident_recovery_raw)
        if isinstance(incident_recovery_raw, Mapping)
        else None
    )
    if str(envelope.get("compact_request_sha256") or "") != _content_digest(compact):
        errors.append("compact_request_digest_mismatch")
    errors.extend(_compact_request_errors(compact))
    errors.extend(
        current_formal_plan_source_errors(
            request=compact,
            project_root=root,
        )
    )
    errors.extend(_incident_recovery_errors(envelope=envelope, compact=compact))
    errors.extend(
        _incident_recovery_file_errors(
            research_root=research,
            envelope=envelope,
        )
    )
    if str(compact.get("ai_input_fingerprint") or "") != str(envelope.get("ai_input_fingerprint") or ""):
        errors.append("compact_request_envelope_fingerprint_mismatch")

    policy = load_ai_trading_decision_policy(project_root=root, policy_path=policy_path)
    if policy.get("enabled") is not True:
        errors.append("ai_trading_decision_disabled")
    errors.extend(_current_bundle_errors(envelope=envelope, policy=policy, project_root=root))
    errors.extend(
        _runner_receipt_errors(
            receipt=runner_receipt,
            envelope=envelope,
            outbox_path=outbox_path,
            response_path=response_path,
        )
    )
    errors.extend(
        _runner_workspace_errors(
            inbox_dir=inbox_dir,
            outbox_path=outbox_path,
            envelope=envelope,
        )
    )
    external_evidence_cutoff: datetime | None = None
    compact_clock_raw = compact.get("decision_clock")
    compact_clock = (
        dict(compact_clock_raw) if isinstance(compact_clock_raw, Mapping) else {}
    )
    runner_finished_at = _aware_iso_datetime(runner_receipt.get("finished_at"))
    try:
        _, premarket_deadline = _premarket_window(
            policy=policy,
            execution_date=compact_clock.get("execution_date"),
        )
    except ValueError as exc:
        errors.append(str(exc))
    else:
        if runner_finished_at is not None:
            external_evidence_cutoff = min(
                runner_finished_at,
                premarket_deadline,
            )
    tool_activity_status = str(runner_receipt.get("tool_activity_status") or "")
    raw_tool_event_count = runner_receipt.get("tool_event_count")
    tool_event_count = (
        raw_tool_event_count
        if isinstance(raw_tool_event_count, int) and not isinstance(raw_tool_event_count, bool)
        else -1
    )
    external_evidence = response.get("external_evidence")
    if incident_recovery is not None and external_evidence:
        errors.append("authorized_rerun_external_evidence_forbidden")
    if isinstance(external_evidence, list) and external_evidence:
        if tool_activity_status != "observed" or tool_event_count <= 0:
            errors.append("external_evidence_without_observed_tool_activity")
    schema_path = _project_file(project_root=root, relative_path=policy.get("output_schema_path"))
    schema = _read_json_dict(schema_path)
    if schema is None:
        errors.append("output_schema_missing_or_invalid")
    else:
        errors.extend(_validate_response_schema(response, schema))
        errors.extend(
            validate_external_ai_decision_evidence(
                compact_request=compact,
                response=response,
                external_evidence_cutoff=external_evidence_cutoff,
            )
        )
    if str(response.get("ai_input_fingerprint") or "") != str(envelope.get("ai_input_fingerprint") or ""):
        errors.append("response_ai_input_fingerprint_mismatch")

    target: JsonDict = {}
    if not errors:
        target = compile_ai_trading_decision_target_plan(
            compact_request=compact,
            response=response,
            max_position_seat_local=_bounded_float(
                policy.get("portfolio_max_position_account"),
                field="portfolio_max_position_account",
            ),
            gross_exposure_seat_local=_bounded_float(
                policy.get("portfolio_gross_exposure_account"),
                field="portfolio_gross_exposure_account",
            ),
            external_evidence_cutoff=external_evidence_cutoff,
        )
        diagnostics = target.get("diagnostics")
        diagnostics_value = dict(diagnostics) if isinstance(diagnostics, Mapping) else {}
        request_errors = diagnostics_value.get("request_errors")
        if isinstance(request_errors, list) and request_errors:
            errors.append("compiled_target_request_invalid")
        errors.extend(_compiled_target_publish_errors(target))

    validated_at = str(runner_receipt.get("finished_at") or "") or datetime.now(
        tz=timezone.utc
    ).isoformat()
    if errors:
        validation_receipt = _validator_receipt(
            request_id=request_id,
            status="rejected",
            errors=errors,
            validated_at=validated_at,
        )
        _write_json_atomic(validator_receipt_path, validation_receipt)
        _mark_current_root_manifest_stale_after_rejection(
            research_root=research,
            request_id=request_id,
            errors=errors,
            checked_at=validated_at,
        )
        return validation_receipt

    as_of_date = str(envelope.get("as_of_date") or "")
    manifest: JsonDict = {
        "schema_version": AI_RESEARCH_MANIFEST_SCHEMA_VERSION,
        "status": "validated",
        "research_only": True,
        "request_id": request_id,
        "as_of_date": as_of_date,
        "validated_at": validated_at,
        "policy_version": policy.get("policy_version"),
        "ai_input_fingerprint": envelope.get("ai_input_fingerprint"),
        "outbox_sha256": envelope.get("outbox_sha256"),
        "response_sha256": _content_digest(response),
        "target_portfolio_sha256": _content_digest(target),
        "runner_identity": {
            "started_at": runner_receipt.get("started_at"),
            "finished_at": runner_receipt.get("finished_at"),
            "provider": runner_receipt.get("provider"),
            "model": runner_receipt.get("model"),
            "reasoning_effort": runner_receipt.get("reasoning_effort"),
            "cli_version": runner_receipt.get("cli_version"),
            "tool_activity_status": runner_receipt.get("tool_activity_status"),
            "tool_event_count": runner_receipt.get("tool_event_count"),
            "tool_call_count": runner_receipt.get("tool_call_count"),
            "tool_completed_count": runner_receipt.get("tool_completed_count"),
            "tool_failed_count": runner_receipt.get("tool_failed_count"),
            "tool_incomplete_count": runner_receipt.get("tool_incomplete_count"),
        },
        "research_evidence": {
            "status": "external_adopted"
            if isinstance(external_evidence, list) and external_evidence
            else "local_only",
            "external_evidence_count": len(external_evidence)
            if isinstance(external_evidence, list)
            else 0,
            "capture_time": runner_receipt.get("finished_at")
            if isinstance(external_evidence, list) and external_evidence
            else None,
            "capture_time_scope": "response_received"
            if isinstance(external_evidence, list) and external_evidence
            else None,
            "exact_tool_capture_time": "unavailable"
            if isinstance(external_evidence, list) and external_evidence
            else None,
        },
        "bundle": envelope.get("bundle"),
        "formal_write_performed": False,
        "account_write_performed": False,
        "decision_timing": "authorized_rerun" if incident_recovery is not None else "premarket",
        "incident_recovery": incident_recovery or {},
        "alpha_eligible": incident_recovery is None,
    }
    try:
        published_paths = _publish_validated_history(
            research_root=research,
            request_id=request_id,
            as_of_date=as_of_date,
            response=response,
            target=target,
            manifest=manifest,
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        rejection_errors = [f"validated_publish_failed:{type(exc).__name__}:{exc}"]
        validation_receipt = _validator_receipt(
            request_id=request_id,
            status="rejected",
            errors=rejection_errors,
            validated_at=validated_at,
        )
        _write_json_atomic(validator_receipt_path, validation_receipt)
        _mark_current_root_manifest_stale_after_rejection(
            research_root=research,
            request_id=request_id,
            errors=rejection_errors,
            checked_at=validated_at,
        )
        return validation_receipt

    # Only validated, point-in-time announcement evidence may enter the
    # persistent event ledger.  The ledger is facts-only and never feeds
    # orders/accounts directly; conflicts fail closed rather than overwriting.
    event_rows: list[Mapping[str, object]] = []
    if isinstance(external_evidence, list):
        for item in external_evidence:
            if not isinstance(item, Mapping) or str(item.get("category") or "") != "announcement":
                continue
            event = item.get("event")
            symbols = item.get("symbols")
            if isinstance(event, Mapping) and isinstance(symbols, list) and len(symbols) == 1:
                event_rows.append(
                    {
                        **dict(event),
                        "symbol": str(symbols[0]),
                        "source_url": item.get("source_url"),
                        "source_tier": item.get("source_tier"),
                        "source_published_at": item.get("evidence_time"),
                        "observed_at": validated_at,
                    }
                )
    if event_rows:
        try:
            upsert_events(ledger_path=root / DEFAULT_LEDGER_RELATIVE_PATH, events=event_rows, observed_at=validated_at)
        except (OSError, TypeError, ValueError) as exc:
            rejection_errors = [f"event_ledger_publish_failed:{type(exc).__name__}:{exc}"]
            validation_receipt = _validator_receipt(request_id=request_id, status="rejected", errors=rejection_errors, validated_at=validated_at)
            _write_json_atomic(validator_receipt_path, validation_receipt)
            return validation_receipt
    compact_model_input_raw = compact.get("model_input")
    compact_model_input = (
        dict(compact_model_input_raw)
        if isinstance(compact_model_input_raw, Mapping)
        else {}
    )
    compact_evidence_raw = compact_model_input.get("evidence")
    compact_evidence = (
        dict(compact_evidence_raw)
        if isinstance(compact_evidence_raw, Mapping)
        else {}
    )
    compact_event_risk_raw = compact_evidence.get("event_risk")
    compact_event_risk = (
        dict(compact_event_risk_raw)
        if isinstance(compact_event_risk_raw, Mapping)
        else {}
    )
    event_tool_names = {
        "share_float", "stk_holdertrade", "repurchase", "anns_d",
        "stk_shock", "stk_high_shock", "stk_alert", "forecast", "express",
        "cn_schedule", "news", "web_search",
    }
    tool_names = runner_receipt.get("tool_names")
    scan_was_observed = (
        compact_event_risk.get("scan_due") is True
        and tool_activity_status == "observed"
        and tool_event_count > 0
        and isinstance(tool_names, list)
        and any(
            isinstance(name, str)
            and (name == "web_search" or (
                name.startswith("tushareMcp.")
                and name.rsplit(".", 1)[-1] in event_tool_names
            ))
            for name in tool_names
        )
    )
    if scan_was_observed:
        try:
            record_scan_receipt(
                ledger_path=root / DEFAULT_LEDGER_RELATIVE_PATH,
                request_id=request_id,
                as_of_date=as_of_date,
                observed_at=validated_at,
                status="attempted",
                tool_activity_status=tool_activity_status,
            )
        except (OSError, TypeError, ValueError):
            # Scan receipt is observability only; never invalidate an otherwise
            # valid AI decision because this non-trading file cannot be written.
            pass
    elif compact_event_risk.get("scan_due") is True and not incident_recovery:
        try:
            record_scan_receipt(
                ledger_path=root / DEFAULT_LEDGER_RELATIVE_PATH,
                request_id=request_id,
                as_of_date=as_of_date,
                observed_at=validated_at,
                status="not_observed",
                tool_activity_status=tool_activity_status,
            )
        except (OSError, TypeError, ValueError):
            # A missing observability receipt must not invalidate a valid
            # decision, but scan_is_due will remain true until an observed
            # attempt is recorded.
            pass

    root_manifest = {
        "schema_version": AI_RESEARCH_MANIFEST_SCHEMA_VERSION,
        "status": "validated",
        "latest_request_id": request_id,
        "latest_as_of_date": as_of_date,
        "latest_manifest_path": published_paths["manifest.json"],
        "policy_version": policy.get("policy_version"),
    }
    current_root_manifest = _read_json_dict(research / "manifest.json")
    current_date = str((current_root_manifest or {}).get("latest_as_of_date") or "")
    if not current_date or as_of_date >= current_date:
        _write_json_atomic(research / "manifest.json", root_manifest)
    validation_receipt = _validator_receipt(
        request_id=request_id,
        status="validated",
        errors=[],
        published_paths=published_paths,
        validated_at=validated_at,
    )
    _write_json_atomic(validator_receipt_path, validation_receipt)
    return validation_receipt


__all__ = [
    "AI_EXCHANGE_SCHEMA_VERSION",
    "AI_RESEARCH_MANIFEST_SCHEMA_VERSION",
    "AI_VALIDATOR_RECEIPT_SCHEMA_VERSION",
    "DEFAULT_POLICY_PATH",
    "DEFAULT_RESEARCH_ROOT",
    "AI_TEST_ROOT",
    "build_ai_trading_decision_outbox_envelope",
    "build_ai_trading_decision_policy_identity",
    "current_formal_plan_source_errors",
    "load_ai_trading_decision_policy",
    "publish_ai_trading_decision_outbox",
    "validate_and_publish_ai_trading_decision_response",
]
