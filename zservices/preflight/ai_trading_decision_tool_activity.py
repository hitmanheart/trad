"""
文件路径：zservices/preflight/ai_trading_decision_tool_activity.py
文件名：ai_trading_decision_tool_activity.py
文件职责：校验 AI runner receipt 中工具调用汇总与事件计数的一致性。
"""

from __future__ import annotations

import re
from collections.abc import Mapping

_TOOL_SUMMARY_FIELDS = (
    "tool_call_count",
    "tool_completed_count",
    "tool_failed_count",
    "tool_incomplete_count",
)
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def validate_runner_tool_activity_summary(
    *,
    receipt: Mapping[str, object],
    tool_activity_status: str,
    tool_event_count: int,
    incident_recovery: Mapping[str, object] | None,
) -> list[str]:
    """Return receipt errors for the optional tool-call state summary."""

    errors: list[str] = []
    if tool_activity_status not in {"observed", "none_observed"}:
        errors.append("runner_tool_activity_status_invalid")
    tool_names = receipt.get("tool_names")
    if not isinstance(tool_names, list) or any(not isinstance(item, str) for item in tool_names):
        errors.append("runner_tool_names_invalid")
    if tool_activity_status == "observed" and tool_event_count <= 0:
        errors.append("runner_tool_activity_count_mismatch")
    if tool_activity_status == "none_observed" and tool_event_count != 0:
        errors.append("runner_tool_activity_count_mismatch")

    summary_present = any(field in receipt for field in _TOOL_SUMMARY_FIELDS)
    if not summary_present:
        return errors

    summary: dict[str, int] = {}
    for field in _TOOL_SUMMARY_FIELDS:
        value = receipt.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            errors.append(f"runner_{field}_invalid")
            continue
        summary[field] = value

    if len(summary) == len(_TOOL_SUMMARY_FIELDS):
        call_count = summary["tool_call_count"]
        terminal_and_open_count = (
            summary["tool_completed_count"]
            + summary["tool_failed_count"]
            + summary["tool_incomplete_count"]
        )
        if call_count != terminal_and_open_count:
            errors.append("runner_tool_call_summary_mismatch")
        if call_count > tool_event_count:
            errors.append("runner_tool_call_event_count_mismatch")
        if tool_activity_status == "observed" and call_count <= 0:
            errors.append("runner_tool_call_activity_mismatch")
        if tool_activity_status == "none_observed" and call_count != 0:
            errors.append("runner_tool_call_activity_mismatch")

    if incident_recovery is not None:
        if (
            str(receipt.get("mcp_server") or "")
            or str(receipt.get("mcp_status") or "") != "disabled_for_authorized_rerun"
            or receipt.get("mcp_enabled_tools_count") != 0
        ):
            errors.append("authorized_rerun_mcp_not_disabled")
        if tool_event_count != 0 or summary.get("tool_call_count") != 0:
            errors.append("authorized_rerun_external_tool_activity_forbidden")
    tool_events_sha256 = str(receipt.get("tool_events_sha256") or "")
    if tool_event_count > 0 and not _SHA256_PATTERN.fullmatch(tool_events_sha256):
        errors.append("runner_tool_events_digest_invalid")
    return errors


__all__ = ["validate_runner_tool_activity_summary"]
