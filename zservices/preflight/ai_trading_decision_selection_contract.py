"""
文件路径：zservices/preflight/ai_trading_decision_selection_contract.py
文件名：ai_trading_decision_selection_contract.py
文件职责：只读校验 A 轨补跑 selection 的事务提交身份，供所有消费者复用。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

AUTHORIZED_RERUN_ARCHIVE_SCHEMA_VERSION = (
    "ai_trading_decision_authorized_rerun_archive_v1"
)
AUTHORIZED_RERUN_REVISION_SCOPES = frozenset(
    {"pre_execution_selection", "post_execution_replay"}
)


def _read_mapping(path: Path) -> dict[str, object] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def validate_ai_execution_selection_revision_commit(
    *,
    research_root: Path,
    selection: Mapping[str, object],
) -> str | None:
    """Return an error when a revision selection is not durably committed."""
    scope = str(selection.get("revision_scope") or "").strip()
    if not scope:
        return None
    if scope not in AUTHORIZED_RERUN_REVISION_SCOPES:
        return "a_execution_selection_revision_scope_invalid"

    request_id = str(selection.get("request_id") or "").strip()
    plan_date = str(selection.get("plan_date") or "").strip()
    execution_date = str(selection.get("execution_date") or "").strip()
    incident_id = str(selection.get("incident_id") or "").strip()
    archive_relative = Path(
        str(selection.get("superseded_account_archive_path") or "").strip()
    )
    expected_archive = (
        research_root
        / "accounts"
        / "A"
        / "revision_history"
        / execution_date
        / request_id
    )
    if (
        not request_id
        or not plan_date
        or not execution_date
        or not incident_id
        or not archive_relative.as_posix()
        or archive_relative.is_absolute()
        or ".." in archive_relative.parts
        or (research_root / archive_relative).resolve(strict=False)
        != expected_archive.resolve(strict=False)
    ):
        return "a_execution_selection_revision_archive_invalid"

    manifest = _read_mapping(expected_archive / "manifest.json")
    if (
        manifest is None
        or str(manifest.get("schema_version") or "")
        != AUTHORIZED_RERUN_ARCHIVE_SCHEMA_VERSION
        or manifest.get("research_only") is not True
        or str(manifest.get("status") or "") != "applied"
        or str(manifest.get("revision_scope") or "") != scope
        or str(manifest.get("request_id") or "") != request_id
        or str(manifest.get("plan_date") or "") != plan_date
        or str(manifest.get("execution_date") or "") != execution_date
        or str(manifest.get("incident_id") or "") != incident_id
    ):
        return "a_execution_selection_revision_not_committed"
    return None
