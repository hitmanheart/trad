"""
文件路径：zservices/preflight/ai_trading_decision_epoch_recovery_service.py
文件名：ai_trading_decision_epoch_recovery_service.py
文件职责：以一次性、可回滚的方式切换隔离 A 轨 research-only 账户纪元。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path

from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import try_acquire_process_lock
from zservices.trading.production_aligned_replay_account_timeline import (
    _seed_state_digest,
    _validated_seed_event_prefix,
    build_account_config_from_rolling_snapshot,
    prepare_rolling_research_account,
)

JsonDict = dict[str, object]
_RECOVERY_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{3,63}$")
_LANE_ID = "A"
_DEFAULT_RESEARCH_ROOT = Path("ai_trading") / "runtime"
_DEFAULT_FORMAL_ROOT = Path("runtime_data") / "accounting"


def _read_json(path: Path) -> JsonDict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return {}
    return dict(value) if isinstance(value, Mapping) else {}


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    AtomicFileWriter.write_text(
        path,
        json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        backup=False,
    )


def _rebind_snapshot_ledger_source(*, account_root: Path, seed_date: str) -> None:
    """Rebind the staged snapshot's ledger path after the final directory move."""
    snapshot_path = account_root / "account_snapshot_history" / f"{seed_date}_account_snapshot.json"
    snapshot = _read_json(snapshot_path)
    if not snapshot:
        return
    evidence = snapshot.get("evidence")
    if not isinstance(evidence, Mapping):
        return
    rebound = dict(snapshot)
    rebound_evidence = dict(evidence)
    rebound_evidence["source"] = f"ssot({(account_root / 'account_events.jsonl').as_posix()})"
    rebound["evidence"] = rebound_evidence
    _write_json(snapshot_path, rebound)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if not path.is_dir():
        return []
    return sorted(item for item in path.rglob("*") if item.is_file())


def _tree_digest(path: Path) -> str:
    rows = [
        {
            "relative": file.relative_to(path).as_posix() if path.is_dir() else file.name,
            "size": file.stat().st_size,
            "sha256": _sha256_file(file),
        }
        for file in _tree_files(path)
    ]
    canonical = json.dumps(rows, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve(project_root: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else project_root / path


def _resolve_research_root(project_root: Path, value: str | Path) -> Path:
    root = _resolve(project_root, value).resolve(strict=False)
    default = (project_root / _DEFAULT_RESEARCH_ROOT).resolve(strict=False)
    test_root = (project_root / "ai_trading" / "test").resolve(strict=False)
    if root != default and test_root not in root.parents:
        raise ValueError("ai_epoch_recovery_research_root_invalid")
    return root


def _safe_relative(root: Path, path: Path) -> str:
    try:
        return path.resolve(strict=False).relative_to(root.resolve(strict=False)).as_posix()
    except ValueError as exc:
        raise ValueError("ai_epoch_recovery_path_outside_research_root") from exc


def _remove_path(path: Path, *, root: Path) -> None:
    if not path.exists():
        return
    _safe_relative(root, path)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def _copy_to_archive(*, source: Path, root: Path, archive_root: Path) -> JsonDict:
    relative = _safe_relative(root, source)
    source_digest = _tree_digest(source)
    destination = archive_root / "original" / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=False)
        kind = "directory"
    else:
        shutil.copy2(source, destination)
        kind = "file"
    if source_digest != _tree_digest(source) or source_digest != _tree_digest(destination):
        raise ValueError(f"ai_epoch_recovery_archive_digest_mismatch:{relative}")
    return {
        "relative_path": relative,
        "archive_relative_path": (Path("original") / relative).as_posix(),
        "kind": kind,
        "tree_sha256": source_digest,
    }


def _archive_sources(*, root: Path, archive_root: Path, sources: list[Path]) -> list[JsonDict]:
    archived: list[JsonDict] = []
    for source in sources:
        if source.exists():
            archived.append(_copy_to_archive(source=source, root=root, archive_root=archive_root))
    return archived


def _pending_inboxes(research_root: Path) -> list[Path]:
    inbox_root = research_root / "inbox"
    if not inbox_root.is_dir():
        return []
    return sorted(
        path
        for path in inbox_root.iterdir()
        if path.is_dir()
        and (path / "runner_receipt.json").is_file()
        and not (path / "shadow_finalize_receipt.json").exists()
    )


def _validate_seed(*, formal_root: Path, seed_date: str) -> tuple[JsonDict, str]:
    snapshot_path = formal_root / "account_snapshot_history" / f"{seed_date}_account_snapshot.json"
    snapshot = _read_json(snapshot_path)
    epoch = _read_json(formal_root / "account_epoch.json")
    if str(snapshot.get("status") or "") != "ok" or str(snapshot.get("as_of_date") or "") != seed_date:
        raise ValueError("ai_epoch_recovery_formal_seed_snapshot_invalid")
    if epoch.get("research_only") is True or str(epoch.get("lane_id") or ""):
        raise ValueError("ai_epoch_recovery_formal_seed_identity_invalid")
    _validated_seed_event_prefix(
        seed_account_root=formal_root,
        source_snapshot=snapshot,
        first_day=seed_date,
    )
    return snapshot, _seed_state_digest(snapshot)


def _validate_staged_seed_identity(*, plan: Mapping[str, object], staging_root: Path) -> None:
    """Reject a seed that differs from the no-write plan identity."""
    expected_snapshot_sha = str(plan.get("formal_snapshot_sha256") or "").strip()
    expected_seed_digest = str(plan.get("seed_state_digest") or "").strip()
    if not expected_snapshot_sha or not expected_seed_digest:
        raise ValueError("ai_epoch_recovery_plan_identity_missing")
    epoch = _read_json(staging_root / "account_epoch.json")
    source = epoch.get("initial_state_source")
    if not isinstance(source, Mapping):
        raise ValueError("ai_epoch_recovery_staged_seed_identity_missing")
    actual_snapshot_sha = str(source.get("snapshot_sha256") or "").strip()
    actual_seed_digest = str(epoch.get("seed_state_digest") or "").strip()
    if actual_snapshot_sha != expected_snapshot_sha or actual_seed_digest != expected_seed_digest:
        raise ValueError("ai_epoch_recovery_seed_identity_mismatch")


def _validate_formal_seed_identity_against_plan(
    *, plan: Mapping[str, object], formal_root: Path, seed_date: str
) -> None:
    """Re-read both formal seed identities immediately before staging."""
    snapshot_path = formal_root / "account_snapshot_history" / f"{seed_date}_account_snapshot.json"
    snapshot = _read_json(snapshot_path)
    if (
        str(snapshot.get("status") or "") != "ok"
        or str(snapshot.get("as_of_date") or "") != seed_date
    ):
        raise ValueError("ai_epoch_recovery_formal_seed_changed_after_plan")
    actual_seed_digest = _seed_state_digest(snapshot)
    actual_snapshot_sha = _sha256_file(snapshot_path)
    expected_snapshot_sha = str(plan.get("formal_snapshot_sha256") or "").strip()
    expected_seed_digest = str(plan.get("seed_state_digest") or "").strip()
    if (
        actual_snapshot_sha != expected_snapshot_sha
        or actual_seed_digest != expected_seed_digest
    ):
        raise ValueError("ai_epoch_recovery_formal_seed_changed_after_plan")


def _normalise_inputs(
    *,
    project_root: str | Path,
    research_root: str | Path,
    formal_account_root: str | Path,
    seed_date: str,
    execution_date: str,
    recovery_id: str,
) -> tuple[Path, Path, Path, str, str, str]:
    project = Path(project_root).resolve()
    try:
        seed = date.fromisoformat(str(seed_date)).isoformat()
        execution = date.fromisoformat(str(execution_date)).isoformat()
    except ValueError as exc:
        raise ValueError("ai_epoch_recovery_date_invalid") from exc
    if not seed < execution:
        raise ValueError("ai_epoch_recovery_execution_date_must_follow_seed")
    recovery = str(recovery_id or "").strip().lower()
    if _RECOVERY_ID.fullmatch(recovery) is None:
        raise ValueError("ai_epoch_recovery_id_invalid")
    research = _resolve_research_root(project, research_root)
    formal = _resolve(project, formal_account_root).resolve(strict=False)
    if research == formal or research in formal.parents or formal in research.parents:
        raise ValueError("ai_epoch_recovery_account_roots_overlap")
    return project, research, formal, seed, execution, recovery


def plan_ai_trading_decision_epoch_recovery(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = _DEFAULT_RESEARCH_ROOT,
    formal_account_root: str | Path = _DEFAULT_FORMAL_ROOT,
    seed_date: str,
    execution_date: str,
    recovery_id: str,
) -> JsonDict:
    """Build a no-write recovery plan from an exact formal snapshot."""
    _, research, formal, seed, execution, recovery = _normalise_inputs(
        project_root=project_root,
        research_root=research_root,
        formal_account_root=formal_account_root,
        seed_date=seed_date,
        execution_date=execution_date,
        recovery_id=recovery_id,
    )
    snapshot, seed_digest = _validate_seed(formal_root=formal, seed_date=seed)
    account_root = research / "accounts" / _LANE_ID
    selection_path = research / "execution_selections" / _LANE_ID / f"{execution}.json"
    if selection_path.exists():
        raise ValueError("ai_epoch_recovery_execution_selection_already_exists")
    archive_root = research / "epoch_recovery_archives" / recovery
    if archive_root.exists():
        raise FileExistsError(f"ai_epoch_recovery_archive_exists:{archive_root.as_posix()}")
    fallback_root = research / "plans" / _LANE_ID / "fallback" / seed
    sources = [account_root, fallback_root, *_pending_inboxes(research)]
    return {
        "schema_version": "ai_trading_decision_epoch_recovery_plan_v1",
        "status": "ready",
        "research_only": True,
        "write_performed": False,
        "recovery_id": recovery,
        "seed_date": seed,
        "execution_date": execution,
        "formal_snapshot_path": (formal / "account_snapshot_history" / f"{seed}_account_snapshot.json").as_posix(),
        "formal_snapshot_sha256": _sha256_file(formal / "account_snapshot_history" / f"{seed}_account_snapshot.json"),
        "seed_state_digest": seed_digest,
        "seed_has_positions": bool(snapshot.get("positions")),
        "research_account_path": account_root.as_posix(),
        "archive_root": archive_root.as_posix(),
        "sources": [
            {
                "relative_path": _safe_relative(research, source),
                "exists": source.exists(),
                "tree_sha256": _tree_digest(source) if source.exists() else None,
            }
            for source in sources
        ],
    }


def execute_ai_trading_decision_epoch_recovery(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = _DEFAULT_RESEARCH_ROOT,
    formal_account_root: str | Path = _DEFAULT_FORMAL_ROOT,
    seed_date: str,
    execution_date: str,
    recovery_id: str,
) -> JsonDict:
    """Apply one recovery plan under the existing shadow-prepare lock."""
    project, research, formal, seed, execution, recovery = _normalise_inputs(
        project_root=project_root,
        research_root=research_root,
        formal_account_root=formal_account_root,
        seed_date=seed_date,
        execution_date=execution_date,
        recovery_id=recovery_id,
    )
    lock = try_acquire_process_lock(path=str(research / "locks" / "prepare_ai_trading_decision_shadow.lock"))
    if lock is None:
        return {"status": "busy", "research_only": True, "write_performed": False}
    archive_root = research / "epoch_recovery_archives" / recovery
    staging_root = research / "accounts" / f".{_LANE_ID}.epoch_recovery_{recovery}.staging"
    old_account_root = research / "accounts" / _LANE_ID
    fallback_root = research / "plans" / _LANE_ID / "fallback" / seed
    pending = _pending_inboxes(research)
    sources = [old_account_root, fallback_root, *pending]
    archived: list[JsonDict] = []
    removed: list[Path] = []
    deletion_started: set[Path] = set()
    swapped = False
    archive_owned = False
    staging_owned = False
    try:
        plan = plan_ai_trading_decision_epoch_recovery(
            project_root=project,
            research_root=research,
            formal_account_root=formal,
            seed_date=seed,
            execution_date=execution,
            recovery_id=recovery,
        )
        _validate_formal_seed_identity_against_plan(
            plan=plan,
            formal_root=formal,
            seed_date=seed,
        )
        archive_root.mkdir(parents=True, exist_ok=False)
        archive_owned = True
        if staging_root.exists():
            raise FileExistsError(f"ai_epoch_recovery_staging_exists:{staging_root.as_posix()}")
        staging_owned = True
        prepare_rolling_research_account(
            seed_account_root=formal,
            output_root=staging_root,
            first_day=seed,
            lane_id=_LANE_ID,
            copy_event_prefix=False,
        )
        build_account_config_from_rolling_snapshot(
            account_root=staging_root,
            as_of_date=seed,
            lane_id=_LANE_ID,
        )
        _validate_staged_seed_identity(plan=plan, staging_root=staging_root)
        archived = _archive_sources(root=research, archive_root=archive_root, sources=sources)
        for item in archived:
            relative = str(item.get("relative_path") or "")
            if _tree_digest(research / relative) != item["tree_sha256"]:
                raise ValueError(f"ai_epoch_recovery_source_changed:{relative}")
        for source in sources:
            if source.exists():
                deletion_started.add(source)
                _remove_path(source, root=research)
                removed.append(source)
        staging_root.rename(old_account_root)
        staging_owned = False
        swapped = True
        _rebind_snapshot_ledger_source(account_root=old_account_root, seed_date=seed)
        post = build_account_config_from_rolling_snapshot(
            account_root=old_account_root,
            as_of_date=seed,
            lane_id=_LANE_ID,
        )
        manifest: JsonDict = {
            **plan,
            "status": "completed",
            "write_performed": True,
            "archive_root": archive_root.as_posix(),
            "archived": archived,
            "removed_relative_paths": [_safe_relative(research, item) for item in removed],
            "new_epoch": post.get("research_account_identity"),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _write_json(archive_root / "epoch_recovery_manifest.json", manifest)
        return manifest
    except Exception as exc:
        rollback_errors: list[str] = []
        try:
            if swapped and old_account_root.exists():
                failed_new = archive_root / "failed_new_accounts_A"
                old_account_root.rename(failed_new)
            if staging_owned and staging_root.exists():
                _remove_path(staging_root, root=research)
        except Exception as rollback_exc:
            rollback_errors.append(str(rollback_exc))
        for item in reversed(archived):
            try:
                relative = str(item.get("relative_path") or "")
                source = research / relative
                if source not in deletion_started:
                    continue
                archived_path = archive_root / str(item.get("archive_relative_path") or "")
                expected_digest = str(item.get("tree_sha256") or "")
                if not archived_path.exists() or _tree_digest(archived_path) != expected_digest:
                    raise ValueError(f"ai_epoch_recovery_rollback_archive_invalid:{relative}")
                if source.exists() and _tree_digest(source) == expected_digest:
                    continue
                if source.exists():
                    _remove_path(source, root=research)
                source.parent.mkdir(parents=True, exist_ok=True)
                if archived_path.is_dir():
                    shutil.copytree(archived_path, source)
                else:
                    shutil.copy2(archived_path, source)
                if _tree_digest(source) != expected_digest:
                    raise ValueError(f"ai_epoch_recovery_rollback_digest_mismatch:{relative}")
            except Exception as rollback_exc:
                rollback_errors.append(str(rollback_exc))
        failure: JsonDict = {
            "schema_version": "ai_trading_decision_epoch_recovery_plan_v1",
            "status": "failed",
            "research_only": True,
            "write_performed": False,
            "recovery_id": recovery,
            "error": f"{type(exc).__name__}:{exc}",
            "rollback_status": "failed" if rollback_errors else "ok",
            "rollback_errors": rollback_errors,
            "archive_root": archive_root.as_posix(),
        }
        if archive_owned and archive_root.exists():
            _write_json(archive_root / "epoch_recovery_manifest.json", failure)
        raise RuntimeError(json.dumps(failure, ensure_ascii=False, sort_keys=True)) from exc
    finally:
        lock.release()


__all__ = [
    "execute_ai_trading_decision_epoch_recovery",
    "plan_ai_trading_decision_epoch_recovery",
]
