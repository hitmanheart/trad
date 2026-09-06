"""
文件路径：zservices/preflight/ai_trading_decision_historical_replay_service.py
文件名：ai_trading_decision_historical_replay_service.py
文件职责：构建 AI 历史回放的严格 PIT 输入预检与隔离 manifest，不调用模型或写正式链。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from zservices.preflight.ai_trading_decision_exchange_service import (
    DEFAULT_REPLAY_RUNS_ROOT,
    _resolve_research_root,
)
from zservices.trading.calendar_service import get_calendar_service

JsonDict = dict[str, object]

HISTORICAL_REPLAY_SCHEMA_VERSION = "ai_trading_decision_historical_replay_manifest_v1"
HISTORICAL_REPLAY_AUDIT_SCHEMA_VERSION = "ai_trading_decision_historical_replay_audit_v1"
_REPLAY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REQUEST_ID_PATTERN = re.compile(r"^atd_[0-9a-f]{32}$")
_ISO_DATE_PATTERN = re.compile(r"^20\d{2}-\d{2}-\d{2}$")
_RUNNER_REQUIRED_FLAGS = [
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
_REPLAY_TRADERS = ("stable", "trend", "opportunistic", "explorer")


class TradingCalendarLike:
    def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:
        raise NotImplementedError


def _read_json(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    existing = _read_json(path) if path.is_file() else None
    if path.exists():
        if existing is None:
            raise ValueError(f"ai_historical_replay_existing_invalid:{path.as_posix()}")
        if _canonical_json(existing) != _canonical_json(payload):
            raise ValueError(f"ai_historical_replay_content_conflict:{path.as_posix()}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(dict(payload), ensure_ascii=True, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _validate_replay_id(replay_id: str) -> str:
    value = str(replay_id or "").strip()
    if _REPLAY_ID_PATTERN.fullmatch(value) is None:
        raise ValueError("ai_historical_replay_id_invalid")
    return value


def _validate_date_range(start_date: str, end_date: str) -> tuple[str, str]:
    try:
        start = date.fromisoformat(str(start_date))
        end = date.fromisoformat(str(end_date))
    except ValueError as exc:
        raise ValueError("ai_historical_replay_date_invalid") from exc
    if start > end:
        raise ValueError("ai_historical_replay_date_range_invalid")
    return start.isoformat(), end.isoformat()


def _replay_path_marker(*, project: Path, replay_root: Path) -> str:
    """Return the stable project-relative replay path used by container receipts."""

    return str(replay_root.relative_to(project)).replace("\\", "/").strip("/").lower()


def _path_is_under_replay_root(
    *, value: object, project: Path, replay_root: Path, allow_replay_relative: bool = False
) -> bool:
    """Accept absolute host/container paths only when they name this replay root."""

    text = str(value or "").strip().replace("\\", "/").lower()
    if text.startswith("ssot(") and text.endswith(")"):
        text = text[5:-1].strip()
    if not text or text in {"none", "null"}:
        return False
    marker = _replay_path_marker(project=project, replay_root=replay_root)
    if allow_replay_relative and not text.startswith("/"):
        # Receipts may use either a replay-root-relative shorthand (the
        # historical ``accounts/``/``reports/`` form) or the stable
        # project-relative path emitted by the runner.  Both are valid only
        # when traversal segments are absent and, for project-relative paths,
        # the exact replay marker is used.
        if any(part in {"..", "."} for part in text.split("/")):
            return False
        return text.startswith(("reports/", "accounts/")) or text.startswith(
            f"{marker}/"
        )
    # Receipts may be emitted by the host or /app container.  Both retain the
    # stable ``ai_trading/runtime/replay/runs/<id>`` suffix.
    bounded = f"/{text.strip('/')}"
    return f"/{marker}/" in bounded and not any(
        part in {"..", "."} for part in text.split("/")
    )


def _walk_mappings(value: object) -> list[Mapping[str, object]]:
    found: list[Mapping[str, object]] = []
    if isinstance(value, Mapping):
        found.append(value)
        for child in value.values():
            found.extend(_walk_mappings(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_walk_mappings(child))
    return found


def _plan_team_snapshot_errors(
    *, replay_root: Path, project: Path, day: str
) -> list[str]:
    """Find stale/out-of-root team snapshot references in plans for one day."""

    plans_root = replay_root / "plans"
    if not plans_root.is_dir():
        return []
    errors: set[str] = set()
    account_paths: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for plan_path in plans_root.rglob("*.json"):
        if day not in {part for part in plan_path.relative_to(plans_root).parts}:
            continue
        payload = _read_json(plan_path)
        if payload is None:
            continue
        for mapping in _walk_mappings(payload):
            for key in ("team_account_exposure", "team_seat_budget"):
                snapshot = mapping.get(key)
                if not isinstance(snapshot, Mapping):
                    continue
                inputs = snapshot.get("inputs")
                inputs_map = dict(inputs) if isinstance(inputs, Mapping) else {}
                source = str(inputs_map.get("account_source") or "")
                if source and not _path_is_under_replay_root(
                    value=source, project=project, replay_root=replay_root
                ):
                    errors.add(f"{key}_account_source_outside_replay_root")
                account = "unknown"
                source_for_parts = source.strip()
                if source_for_parts.startswith("ssot(") and source_for_parts.endswith(")"):
                    source_for_parts = source_for_parts[5:-1].strip()
                source_parts = source_for_parts.replace("\\", "/").rstrip("/").split("/")
                if "accounts" in source_parts:
                    index = source_parts.index("accounts")
                    if index + 1 < len(source_parts):
                        account = source_parts[index + 1].strip().lower()
                artifacts = snapshot.get("artifacts")
                artifacts_map = dict(artifacts) if isinstance(artifacts, Mapping) else {}
                for path_key in ("last_path", "history_path"):
                    path_value = artifacts_map.get(path_key)
                    if path_value in (None, "", "null", "None"):
                        continue
                    normalized = str(path_value).replace("\\", "/").lower()
                    if not _path_is_under_replay_root(
                        value=path_value,
                        project=project,
                        replay_root=replay_root,
                        allow_replay_relative=True,
                    ):
                        errors.add(f"{key}_{path_key}_outside_replay_root")
                        continue
                    path_parts = normalized.strip("/").split("/")
                    if "accounts" in path_parts and account != "unknown":
                        account_index = path_parts.index("accounts")
                        if account_index + 1 < len(path_parts):
                            path_account = path_parts[account_index + 1]
                            if path_account != account:
                                errors.add(f"{key}_{path_key}_account_mismatch")
                    account_paths.setdefault((key, path_key), set()).add(
                        (account, normalized)
                    )
    for (key, path_key), owners in account_paths.items():
        paths_by_value: dict[str, set[str]] = {}
        for account, path in owners:
            paths_by_value.setdefault(path, set()).add(account)
        if any(len(accounts) > 1 for accounts in paths_by_value.values()):
            errors.add(f"{key}_{path_key}_shared_across_accounts")
    return sorted(errors)


def _historical_runner_contract_errors(runner: Mapping[str, object]) -> list[str]:
    """Reject current-schema receipts that cannot prove the model phase."""
    if str(runner.get("schema_version") or "") != "ai_trading_decision_runner_receipt_v2":
        return []
    errors: list[str] = []
    if runner.get("required_flags") != _RUNNER_REQUIRED_FLAGS:
        errors.append("runner_required_flags_mismatch")
    activity = str(runner.get("tool_activity_status") or "")
    if activity not in {"observed", "none_observed"}:
        errors.append("runner_tool_activity_status_invalid")
    count = runner.get("tool_event_count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        errors.append("runner_tool_event_count_invalid")
        count_value = -1
    else:
        count_value = count
    if activity == "observed" and count_value <= 0:
        errors.append("runner_tool_activity_count_mismatch")
    if activity == "none_observed" and count_value != 0:
        errors.append("runner_tool_activity_count_mismatch")
    if runner.get("historical_replay") is True and activity == "observed":
        errors.append("historical_replay_tool_activity_forbidden")
    return errors


def _plan_and_selector_row(*, project: Path, day: str) -> JsonDict:
    plan_path = project / "reports" / "trader_plans" / day / "trading_plan_final.json"
    selector_path = project / "runtime_data" / "stock_selection_history" / f"{day}_stock_selection_by_trader.json"
    row: JsonDict = {
        "as_of_date": day,
        "status": "valid",
        "plan_path": str(plan_path.relative_to(project)).replace("\\", "/"),
        "selector_path": str(selector_path.relative_to(project)).replace("\\", "/"),
        "plan_sha256": "",
        "selector_sha256": "",
        "blockers": [],
    }
    blockers = row["blockers"]
    if not isinstance(blockers, list):
        blockers = []
        row["blockers"] = blockers
    plan = _read_json(plan_path)
    selector = _read_json(selector_path)
    if plan is None:
        blockers.append("formal_plan_missing_or_invalid")
    else:
        row["plan_sha256"] = _sha256(plan_path)
        metadata = plan.get("plan_metadata")
        metadata_map = dict(metadata) if isinstance(metadata, Mapping) else {}
        if str(metadata_map.get("as_of_date") or "") != day:
            blockers.append("formal_plan_as_of_date_mismatch")
        cutoff = str(
            metadata_map.get("decision_cutoff")
            or metadata_map.get("generated_at")
            or ""
        )
        if not cutoff.startswith(day + "T"):
            blockers.append("formal_plan_decision_cutoff_mismatch")
        if str(metadata_map.get("plan_type") or "") != "official":
            blockers.append("formal_plan_type_not_official")
        freshness = plan.get("diagnostics")
        freshness_map = dict(freshness) if isinstance(freshness, Mapping) else {}
        data_freshness = freshness_map.get("data_freshness")
        data_map = dict(data_freshness) if isinstance(data_freshness, Mapping) else {}
        max_global = str(data_map.get("max_date_global") or "")
        if max_global and max_global.replace("-", "") > day.replace("-", ""):
            blockers.append("formal_plan_future_data_max_date")
        row["decision_cutoff"] = cutoff
        row["decision_cutoff_source"] = (
            "decision_cutoff"
            if metadata_map.get("decision_cutoff")
            else "generated_at"
        )
    if selector is None:
        blockers.append("selector_snapshot_missing_or_invalid")
    else:
        row["selector_sha256"] = _sha256(selector_path)
        if str(selector.get("as_of_date") or "") != day:
            blockers.append("selector_snapshot_as_of_date_mismatch")
    row["status"] = "valid" if not blockers else "rejected"
    return row


def build_ai_historical_replay_preflight(
    *,
    replay_id: str,
    start_date: str,
    end_date: str,
    project_root: str | Path = ".",
    research_root: str | Path | None = None,
    calendar_service: TradingCalendarLike | None = None,
    write_manifest: bool = True,
    requested_days: list[str] | None = None,
) -> JsonDict:
    """Freeze PIT input identities for one isolated historical replay run."""
    project = Path(project_root).resolve()
    normalized_id = _validate_replay_id(replay_id)
    start, end = _validate_date_range(start_date, end_date)
    target_root = (
        Path(research_root)
        if research_root is not None
        else project / DEFAULT_REPLAY_RUNS_ROOT / normalized_id
    )
    target_root = target_root if target_root.is_absolute() else project / target_root
    target_root = _resolve_research_root(project_root=project, research_root=target_root)
    expected_root = (project / DEFAULT_REPLAY_RUNS_ROOT / normalized_id).resolve()
    if target_root.resolve() != expected_root:
        raise ValueError("ai_historical_replay_root_must_match_replay_id")
    calendar = calendar_service or get_calendar_service()
    calendar_days = [str(day) for day in calendar.get_trading_dates(start, end)]
    if requested_days is None:
        trading_days = calendar_days
    else:
        trading_days = [str(day).strip() for day in requested_days if str(day).strip()]
        # A replay is an account trajectory, not an arbitrary sample.  Do not
        # silently omit an open day and then reuse the previous selection on a
        # later date.  Callers needing fewer examples must choose a new
        # contiguous calendar window instead.
        if trading_days != calendar_days:
            raise ValueError("historical_replay_requested_days_must_match_contiguous_calendar")
    rows = [_plan_and_selector_row(project=project, day=str(day)) for day in trading_days]
    rejected = [row for row in rows if str(row.get("status")) != "valid"]
    status = "valid" if rows and not rejected else "partial" if rows else "rejected"
    manifest: JsonDict = {
        "schema_version": HISTORICAL_REPLAY_SCHEMA_VERSION,
        "replay_id": normalized_id,
        "status": status,
        "mode": "pit_preflight",
        "research_only": True,
        "write_performed": bool(write_manifest),
        "project_root": str(project).replace("\\", "/"),
        "replay_root": str(target_root).replace("\\", "/"),
        "window": {"start_date": start, "end_date": end, "trading_days": trading_days},
        "days": rows,
        "future_data_policy": "reject_known_future_max_date_and_non_pit_inputs",
        "model_call_performed": False,
        "formal_write_performed": False,
    }
    if write_manifest:
        _write_json(target_root / "manifest.json", manifest)
        for row in rows:
            day = str(row.get("as_of_date") or "")
            _write_json(target_root / "inputs" / day / "input_manifest.json", row)
    return manifest


def audit_ai_historical_replay_run(
    *,
    replay_id: str,
    project_root: str | Path = ".",
    research_root: str | Path | None = None,
) -> JsonDict:
    """Audit one replay root without changing any artifact.

    The root manifest is the run-level stage authority.  A validated child
    response is counted only when its current inbox validator and runner
    receipts agree with the immutable history manifest for the same date.
    This deliberately classifies old ``pit_preflight`` roots with later child
    artifacts as mixed-stage evidence instead of silently treating them as a
    complete replay.
    """

    project = Path(project_root).resolve()
    normalized_id = _validate_replay_id(replay_id)
    target_root = (
        Path(research_root)
        if research_root is not None
        else project / DEFAULT_REPLAY_RUNS_ROOT / normalized_id
    )
    target_root = target_root if target_root.is_absolute() else project / target_root
    target_root = _resolve_research_root(project_root=project, research_root=target_root)
    expected_root = (project / DEFAULT_REPLAY_RUNS_ROOT / normalized_id).resolve()
    if target_root.resolve() != expected_root:
        raise ValueError("ai_historical_replay_root_must_match_replay_id")

    root_manifest = _read_json(target_root / "manifest.json")
    base: JsonDict = {
        "schema_version": HISTORICAL_REPLAY_AUDIT_SCHEMA_VERSION,
        "replay_id": normalized_id,
        "research_only": True,
        "write_performed": False,
        "root_path": str(target_root.relative_to(project)).replace("\\", "/"),
        "root_manifest_status": "missing",
        "root_manifest_mode": None,
        "root_model_call_performed": False,
        "expected_day_count": 0,
        "validated_day_count": 0,
        "invalid_day_count": 0,
        "orphan_request_count": 0,
        "days": [],
    }
    if root_manifest is None:
        return {**base, "status": "rejected", "stage": "manifest_missing"}

    base["root_manifest_status"] = str(root_manifest.get("status") or "")
    base["root_manifest_mode"] = str(root_manifest.get("mode") or "")
    base["root_model_call_performed"] = root_manifest.get("model_call_performed") is True
    window_raw = root_manifest.get("window")
    window = dict(window_raw) if isinstance(window_raw, Mapping) else {}
    trading_days_raw = window.get("trading_days")
    trading_days = (
        [str(item) for item in trading_days_raw]
        if isinstance(trading_days_raw, list)
        else []
    )
    expected_days = set(trading_days)
    base["expected_day_count"] = len(expected_days)
    if (
        str(root_manifest.get("replay_id") or "") != normalized_id
        or root_manifest.get("research_only") is not True
        or str(root_manifest.get("status") or "") not in {"valid", "partial"}
        or not expected_days
    ):
        return {**base, "status": "rejected", "stage": "root_manifest_invalid"}

    history_root = target_root / "history"
    day_rows: list[JsonDict] = []
    validated_days: set[str] = set()
    invalid_days: set[str] = set()
    seen_request_ids: set[str] = set()
    if history_root.is_dir():
        for day_dir in sorted(path for path in history_root.iterdir() if path.is_dir()):
            day = day_dir.name
            for request_dir in sorted(path for path in day_dir.iterdir() if path.is_dir()):
                request_id = request_dir.name
                manifest = _read_json(request_dir / "manifest.json")
                validator = _read_json(
                    target_root / "inbox" / request_id / "validator_receipt.json"
                )
                runner = _read_json(
                    target_root / "inbox" / request_id / "runner_receipt.json"
                )
                errors: list[str] = []
                if day not in expected_days:
                    errors.append("history_day_not_in_root_manifest")
                if not _REQUEST_ID_PATTERN.fullmatch(request_id):
                    errors.append("request_id_invalid")
                if manifest is None:
                    errors.append("history_manifest_missing_or_invalid")
                else:
                    if str(manifest.get("status") or "") != "validated":
                        errors.append("history_manifest_not_validated")
                    if str(manifest.get("as_of_date") or "") != day:
                        errors.append("history_manifest_date_mismatch")
                    if manifest.get("formal_write_performed") is not False:
                        errors.append("history_formal_write_not_false")
                    if manifest.get("account_write_performed") is not False:
                        errors.append("history_account_write_not_false")
                    if manifest.get("cloud_historical_unblinded") is not True:
                        errors.append("history_cloud_replay_identity_missing")
                if validator is None:
                    errors.append("validator_receipt_missing_or_invalid")
                elif str(validator.get("status") or "") != "validated":
                    errors.append("validator_receipt_not_validated")
                if runner is None:
                    errors.append("runner_receipt_missing_or_invalid")
                else:
                    if runner.get("historical_replay") is not True:
                        errors.append("runner_historical_replay_flag_missing")
                    if str(runner.get("status") or "") != "success":
                        errors.append("runner_not_success")
                    errors.extend(_historical_runner_contract_errors(runner))
                # A successful runner/validator pair is not sufficient to
                # call a model day complete: the compiled target may be
                # partial and the finalizer may have fallen back.  Inspect
                # the target when present so those days cannot enter a
                # complete four-seat comparison unnoticed.
                target_path = request_dir / "target_portfolio.json"
                if target_path.exists():
                    target = _read_json(target_path)
                    if target is None:
                        errors.append("target_portfolio_missing_or_invalid")
                    else:
                        if str(target.get("status") or "") != "ready":
                            errors.append("target_portfolio_not_ready")
                        seats = target.get("seats")
                        if not isinstance(seats, Mapping):
                            errors.append("target_portfolio_seats_missing_or_invalid")
                        else:
                            for trader in _REPLAY_TRADERS:
                                seat = seats.get(trader)
                                if not isinstance(seat, Mapping) or str(
                                    seat.get("status") or ""
                                ) != "accepted":
                                    errors.append(f"target_seat_not_accepted:{trader}")
                    finalize = _read_json(
                        target_root / "inbox" / request_id / "shadow_finalize_receipt.json"
                    )
                    if finalize is None:
                        errors.append("shadow_finalize_receipt_missing_or_invalid")
                    else:
                        if finalize.get("research_only") is not True:
                            errors.append("shadow_finalize_not_research_only")
                        if finalize.get("account_write_performed") is not False:
                            errors.append("shadow_finalize_account_write_not_false")
                        if str(finalize.get("status") or "") != "materialized":
                            errors.append("shadow_finalize_not_materialized")
                        selection = finalize.get("execution_selection")
                        if not isinstance(selection, Mapping) or str(
                            selection.get("selection_source") or ""
                        ) != "validated":
                            errors.append("shadow_finalize_selection_not_validated")
                row_status = "valid" if not errors else "rejected"
                if row_status == "valid":
                    validated_days.add(day)
                else:
                    invalid_days.add(day)
                seen_request_ids.add(request_id)
                day_rows.append(
                    {
                        "as_of_date": day,
                        "request_id": request_id,
                        "status": row_status,
                        "errors": errors,
                    }
                )

    # Plans are retained outside history manifests.  Audit their embedded
    # team-snapshot provenance as well, otherwise an old plan can make a
    # replay look valid while pointing at the formal runtime_data snapshots.
    for expected_day in sorted(expected_days):
        plan_errors = _plan_team_snapshot_errors(
            replay_root=target_root, project=project, day=expected_day
        )
        if not plan_errors:
            continue
        matched = False
        for row in day_rows:
            if str(row.get("as_of_date") or "") != expected_day:
                continue
            matched = True
            row_errors = row.get("errors")
            if not isinstance(row_errors, list):
                row_errors = []
                row["errors"] = row_errors
            for error in plan_errors:
                if error not in row_errors:
                    row_errors.append(error)
            row["status"] = "rejected"
        if matched:
            invalid_days.add(expected_day)

    inbox_root = target_root / "inbox"
    orphan_count = 0
    if inbox_root.is_dir():
        for request_dir in inbox_root.iterdir():
            if not request_dir.is_dir() or not _REQUEST_ID_PATTERN.fullmatch(request_dir.name):
                continue
            if (request_dir / "runner_receipt.json").is_file() and request_dir.name not in seen_request_ids:
                orphan_count += 1

    base["validated_day_count"] = len(validated_days)
    base["invalid_day_count"] = len(invalid_days)
    base["orphan_request_count"] = orphan_count
    base["days"] = day_rows
    complete_days = expected_days and validated_days == expected_days and not invalid_days and orphan_count == 0
    mode = str(root_manifest.get("mode") or "")
    model_flag = root_manifest.get("model_call_performed") is True
    if complete_days and mode == "pit_model_replay_v1" and model_flag:
        return {**base, "status": "valid", "stage": "model_replay_valid"}
    if day_rows or model_flag:
        return {**base, "status": "partial", "stage": "mixed_stage_or_incomplete"}
    return {**base, "status": "valid", "stage": "pit_preflight_only"}


__all__ = [
    "HISTORICAL_REPLAY_AUDIT_SCHEMA_VERSION",
    "HISTORICAL_REPLAY_SCHEMA_VERSION",
    "audit_ai_historical_replay_run",
    "build_ai_historical_replay_preflight",
]
