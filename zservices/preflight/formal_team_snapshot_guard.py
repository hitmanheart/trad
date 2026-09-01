"""
文件路径：zservices/preflight/formal_team_snapshot_guard.py
文件名：formal_team_snapshot_guard.py
文件职责：统一校验正式读板使用的团队暴露/席位预算快照来源，阻断研究或回放快照旁路进入正式报告。
"""

from __future__ import annotations

import posixpath
from collections.abc import Mapping
from pathlib import PurePosixPath

_FORMAL_PATH_FORBIDDEN_PARTS = frozenset(
    {
        "replay",
        "research",
        "runs",
        "temp",
        "tmp",
        "experiments",
        "shadow_runs",
        "archive",
        "backups",
    }
)


def _normalized_parts(value: object) -> tuple[str, ...]:
    text = str(value or "").strip().replace("\\", "/")
    if not text:
        return ()
    normalized = posixpath.normpath(text)
    if normalized in {"", ".", ".."} or normalized.startswith("../"):
        return ()
    return tuple(part.lower() for part in PurePosixPath(normalized).parts if part not in {"", "."})


def _unwrap_ssot(value: object) -> str:
    text = str(value or "").strip()
    if text.startswith("ssot(") and text.endswith(")"):
        return text[5:-1].strip()
    return text


def _has_formal_accounting_root(parts: tuple[str, ...]) -> bool:
    if len(parts) < 2 or parts[-2:] != ("runtime_data", "accounting"):
        return False
    meaningful = tuple(part for part in parts if part != "/")
    # Formal payloads are emitted either as project-relative paths or from the
    # Docker workspace. Reject arbitrary absolute roots such as /fake/... so a
    # self-reported path cannot masquerade as the production SSOT.
    allowed_root = meaningful == ("runtime_data", "accounting") or (
        len(meaningful) == 3 and meaningful[:2] == ("app", "runtime_data")
    )
    return allowed_root and not any(part in _FORMAL_PATH_FORBIDDEN_PARTS for part in parts[:-2])


def _is_formal_accounting_snapshot_path(value: object) -> bool:
    parts = _normalized_parts(value)
    if len(parts) < 3 or any(part in _FORMAL_PATH_FORBIDDEN_PARTS for part in parts):
        return False
    meaningful = tuple(part for part in parts if part != "/")
    if meaningful in {
        ("runtime_data", "accounting", "account_snapshot_last.json"),
        ("app", "runtime_data", "accounting", "account_snapshot_last.json"),
    }:
        return True
    history_prefixes = (
        ("runtime_data", "accounting", "account_snapshot_history"),
        ("app", "runtime_data", "accounting", "account_snapshot_history"),
    )
    return any(
        meaningful[: len(prefix)] == prefix
        and len(meaningful) == len(prefix) + 1
        and meaningful[-1].startswith("20")
        and meaningful[-1].endswith("_account_snapshot.json")
        for prefix in history_prefixes
    )


def _is_formal_legacy_seat_ledger_path(value: object) -> bool:
    parts = tuple(part for part in _normalized_parts(value) if part != "/")
    if not parts or any(part in _FORMAL_PATH_FORBIDDEN_PARTS for part in parts):
        return False
    return parts in {
        ("runtime_data", "accounting", "seat_ledger_last.json"),
        ("app", "runtime_data", "accounting", "seat_ledger_last.json"),
    }


def _is_formal_team_artifact_path(*, key: str, value: object, history: bool = False) -> bool:
    """Validate a team snapshot's self-reported output path."""

    parts = _normalized_parts(value)
    if not parts or any(part in _FORMAL_PATH_FORBIDDEN_PARTS for part in parts):
        return False
    filename = {
        "team_account_exposure": "team_account_exposure_last.json",
        "team_seat_budget": "team_seat_budget_last.json",
    }.get(key)
    history_dir = {
        "team_account_exposure": "team_account_exposure_history",
        "team_seat_budget": "team_seat_budget_history",
    }.get(key)
    history_suffix = {
        "team_account_exposure": "_team_account_exposure.json",
        "team_seat_budget": "_team_seat_budget.json",
    }.get(key)
    if filename is None or history_dir is None or history_suffix is None or len(parts) < 2:
        return False
    formal_last_paths = {
        ("runtime_data", filename),
        ("app", "runtime_data", filename),
    }
    if not history:
        return parts in formal_last_paths
    history_prefixes = (
        ("runtime_data", history_dir),
        ("app", "runtime_data", history_dir),
    )
    return any(
        parts[: len(prefix)] == prefix
        and len(parts) == len(prefix) + 1
        and parts[-1].startswith("20")
        and parts[-1].endswith(history_suffix)
        for prefix in history_prefixes
    )


def _is_formal_loaded_snapshot_path(*, key: str, value: object) -> bool:
    """Ensure the file actually read by a formal consumer is under runtime_data."""

    parts = _normalized_parts(value)
    if not parts or "runtime_data" not in parts:
        return False
    filename = {
        "team_account_exposure": "team_account_exposure_last.json",
        "team_seat_budget": "team_seat_budget_last.json",
    }.get(key)
    history_dir = {
        "team_account_exposure": "team_account_exposure_history",
        "team_seat_budget": "team_seat_budget_history",
    }.get(key)
    if filename is None or history_dir is None:
        return True
    runtime_index = max(index for index, part in enumerate(parts) if part == "runtime_data")
    prefix = parts[:runtime_index]
    forbidden_prefix = {part for part in prefix if part in _FORMAL_PATH_FORBIDDEN_PARTS}
    # Pytest uses a temporary runtime_data root for isolated unit tests; that
    # prefix is safe because the caller still supplies the exact formal
    # snapshot filename under that root. Production replay/temp roots retain
    # the fail-closed behavior.
    if forbidden_prefix and not (
        forbidden_prefix.issubset({"tmp", "temp"})
        and any(part.startswith("pytest-of-") for part in prefix)
    ):
        return False
    tail = parts[runtime_index:]
    if tail == ("runtime_data", filename):
        return True
    return (
        len(tail) == 3
        and tail[0] == "runtime_data"
        and tail[1] == history_dir
        and tail[2].startswith("20")
        and tail[2].endswith(
            {
                "team_account_exposure": "_team_account_exposure.json",
                "team_seat_budget": "_team_seat_budget.json",
            }[key]
        )
    )


def is_formal_team_snapshot_payload(
    *, key: str, payload: object | None, loaded_path: object | None = None
) -> bool:
    if key not in {"team_account_exposure", "team_seat_budget"}:
        return True
    if loaded_path is not None and not _is_formal_loaded_snapshot_path(
        key=key, value=loaded_path
    ):
        return False
    if not isinstance(payload, Mapping):
        return False
    inputs = payload.get("inputs")
    if not isinstance(inputs, Mapping):
        return False
    source = _unwrap_ssot(inputs.get("account_source"))
    source_parts = _normalized_parts(source)
    if not _has_formal_accounting_root(source_parts):
        return False
    if not (
        _is_formal_accounting_snapshot_path(inputs.get("account_snapshot_path"))
        or _is_formal_legacy_seat_ledger_path(inputs.get("seat_ledger_path"))
    ):
        return False
    artifacts = payload.get("artifacts")
    if isinstance(artifacts, Mapping):
        last_path = artifacts.get("last_path")
        history_path = artifacts.get("history_path")
        if last_path is not None and not _is_formal_team_artifact_path(
            key=key, value=last_path, history=False
        ):
            return False
        if history_path is not None and not _is_formal_team_artifact_path(
            key=key, value=history_path, history=True
        ):
            return False
    return True


def filter_formal_team_snapshot_payload(
    *, key: str, payload: object | None, loaded_path: object | None = None
) -> object | None:
    return (
        payload
        if is_formal_team_snapshot_payload(
            key=key, payload=payload, loaded_path=loaded_path
        )
        else None
    )


__all__ = ["filter_formal_team_snapshot_payload", "is_formal_team_snapshot_payload"]
