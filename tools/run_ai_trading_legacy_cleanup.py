"""
文件路径：tools/run_ai_trading_legacy_cleanup.py
文件名：run_ai_trading_legacy_cleanup.py
文件职责：在 v21 起统一 A 账户闭环后，幂等清理固定 legacy 目录并写审计回执。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from zinfra.utils.process_lock import ProcessLockBusy, acquire_process_lock
from zservices.trading.production_aligned_replay_account_timeline import (
    validate_rolling_research_account_snapshot_provenance,
)

JsonDict = dict[str, object]

SCHEMA_VERSION = "ai_trading_legacy_cleanup_receipt_v1"
MIN_UNIFIED_POLICY_VERSION = 21
TARGETS = (
    "accounts/A_invalid_seed_legacy_20260908_ebbc12b2bb0f",
    "accounts/A_legacy_20260902_2f61eb0440bc",
    "accounts/A_legacy_pre_snapshot_v1_20260909",
    "accounts/R_legacy_pre_fraw_20260908",
    "execution_selections/A/legacy",
    "plans/A_legacy",
    "plans/R_legacy",
    "plans/A/fallback_legacy",
    "plans/A/fallback/.2026-09-10.invalid",
)
ALLOWED_REFERENCE_FILES = frozenset(
    {
        "ai_trading/README-ai.md",
        "docs/architecture/PROJECT_CONTRACTS.md",
        "docs/architecture/repo_entrypoints.md",
        "tools/run_ai_trading_legacy_cleanup.py",
        "tests/unit/tools/test_ai_trading_legacy_cleanup.py",
        "tests/unit/tools/test_ai_trading_legacy_cleanup_windows_scripts.py",
    }
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _mapping(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _read_json(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return _mapping(value) or None


def _write_json_atomic(path: Path, value: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _tree_digest(path: Path) -> str:
    digest = hashlib.sha256()
    for item in sorted(path.rglob("*")):
        if item.is_symlink():
            raise ValueError(f"reparse_point:{item.as_posix()}")
        relative = item.relative_to(path).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        if item.is_file():
            digest.update(item.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _resolved_targets(research_root: Path) -> list[Path]:
    resolved_root = research_root.resolve(strict=True)
    paths: list[Path] = []
    for relative in TARGETS:
        candidate = (resolved_root / relative).resolve(strict=False)
        if candidate == resolved_root or not candidate.is_relative_to(resolved_root):
            raise ValueError(f"target_outside_research_root:{relative}")
        if candidate.relative_to(resolved_root).as_posix() != relative:
            raise ValueError(f"target_identity_changed:{relative}")
        paths.append(candidate)
    return paths


def _git_tracked(project_root: Path, paths: Sequence[Path]) -> list[str]:
    relative = [path.relative_to(project_root).as_posix() for path in paths]
    completed = subprocess.run(
        ["git", "ls-files", "--", *relative],
        cwd=project_root,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError("git_tracking_check_failed")
    return sorted(line.strip() for line in completed.stdout.splitlines() if line.strip())


def _unexpected_references(project_root: Path) -> list[str]:
    tokens = TARGETS
    command = ["git", "grep", "--untracked", "-l", "-F"]
    for token in tokens:
        command.extend(("-e", token))
    command.extend(("--", "."))
    completed = subprocess.run(
        command,
        cwd=project_root,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode not in {0, 1}:
        raise RuntimeError("consumer_reference_check_failed")
    references = {
        relative
        for relative in (line.strip() for line in completed.stdout.splitlines())
        if relative
        and not relative.startswith("ai_trading/runtime/")
        and relative not in ALLOWED_REFERENCE_FILES
    }
    ignored = subprocess.run(
        ["git", "ls-files", "--others", "--ignored", "--exclude-standard"],
        cwd=project_root,
        check=False,
        capture_output=True,
        text=True,
    )
    if ignored.returncode != 0:
        raise RuntimeError("ignored_consumer_inventory_failed")
    source_roots = (
        "ai_trading/skills/",
        "config/",
        "docs/",
        "share/",
        "tests/",
        "tools/",
        "zservices/",
        "zui/",
    )
    source_suffixes = {
        ".json",
        ".md",
        ".ps1",
        ".py",
        ".toml",
        ".yaml",
        ".yml",
    }
    for relative in ignored.stdout.splitlines():
        normalized = relative.strip().replace("\\", "/")
        if (
            not normalized
            or normalized in ALLOWED_REFERENCE_FILES
            or normalized.startswith("ai_trading/runtime/")
            or not normalized.startswith(source_roots)
            or Path(normalized).suffix.lower() not in source_suffixes
        ):
            continue
        path = project_root / normalized
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            raise RuntimeError(
                f"ignored_consumer_read_failed:{normalized}"
            ) from exc
        if any(token in content for token in TARGETS):
            references.add(normalized)
    return sorted(references)


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _policy_generation(value: object) -> int | None:
    match = re.search(r"(?:^|_)v(\d+)(?:_|$)", str(value or ""))
    return int(match.group(1)) if match else None


def _load_events(path: Path) -> list[JsonDict] | None:
    rows: list[JsonDict] = []
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            value = json.loads(raw)
            if not isinstance(value, Mapping):
                return None
            rows.append(dict(value))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return rows


def _ui_readback(
    *, project_root: Path, research_root: Path, plan_date: str
) -> tuple[bool, list[str]]:
    formal_path = project_root / "reports" / "trader_plans" / plan_date / "trading_plan_final.json"
    formal = _read_json(formal_path)
    if formal is None:
        return False, ["formal_plan_missing_for_ui_readback"]
    from zui.services.ai_trading_decision_data_service import (
        resolve_ai_trading_decision_research_view_for_date,
    )

    view = resolve_ai_trading_decision_research_view_for_date(
        as_of_date=plan_date,
        formal_plan=formal,
        policy_path=project_root / "config" / "ai_trading_decision_policy.json",
        research_root=research_root,
    )
    if str(view.get("status") or "") != "ready" or view.get("enabled") is not True:
        blockers = view.get("blockers")
        details = [str(value) for value in blockers] if isinstance(blockers, list) else []
        return False, details or ["ui_exact_date_readback_unavailable"]
    return True, []


def _closure_candidates(research_root: Path) -> list[JsonDict]:
    selection_root = research_root / "execution_selections" / "A"
    candidates: list[JsonDict] = []
    for path in sorted(selection_root.glob("*.json")):
        selection = _read_json(path)
        if selection is None:
            continue
        generation = _policy_generation(selection.get("policy_version"))
        if (
            generation is None
            or generation < MIN_UNIFIED_POLICY_VERSION
            or selection.get("immutable") is not True
            or str(selection.get("status") or "") != "sealed"
            or str(selection.get("selection_source") or "") != "validated"
            or str(selection.get("track_id") or "") != "A"
        ):
            continue
        selection["_selection_path"] = path.as_posix()
        candidates.append(selection)
    return candidates


def _validate_closure(
    *, project_root: Path, research_root: Path, selection: Mapping[str, object]
) -> tuple[bool, list[str], JsonDict]:
    plan_date = str(selection.get("plan_date") or "")
    execution_date = str(selection.get("execution_date") or "")
    request_id = str(selection.get("request_id") or "")
    policy_version = str(selection.get("policy_version") or "")
    evidence: JsonDict = {
        "plan_date": plan_date,
        "execution_date": execution_date,
        "request_id": request_id,
        "policy_version": policy_version,
    }
    errors: list[str] = []
    if not plan_date or not execution_date or execution_date <= plan_date or not request_id:
        return False, ["selection_identity_invalid"], evidence

    history = research_root / "history" / plan_date / request_id
    manifest = _read_json(history / "manifest.json")
    response = _read_json(history / "response.validated.json")
    target = _read_json(history / "target_portfolio.json")
    expected_selected = f"plans/A/validated/{plan_date}/{request_id}"
    final_path = research_root / expected_selected / "trading_plan_final.json"
    final = _read_json(final_path)
    if manifest is None or str(manifest.get("status") or "") != "validated":
        errors.append("validated_manifest_missing")
    elif (
        str(manifest.get("request_id") or "") != request_id
        or str(manifest.get("policy_version") or "") != policy_version
    ):
        errors.append("validated_manifest_identity_mismatch")
    if response is None or (
        str(response.get("schema_version") or "") != "trading_decision_v2"
        or str(response.get("status") or "") != "ready"
        or not isinstance(response.get("portfolio_targets"), list)
    ):
        errors.append("unified_response_missing")
    if target is None or (
        str(target.get("status") or "") != "ready"
        or str(target.get("portfolio_target_merge_policy") or "")
        != "ai_account_portfolio_v2"
    ):
        errors.append("unified_target_missing")
    if str(selection.get("selected_plan_path") or "") != expected_selected or final is None:
        errors.append("selected_final_plan_missing")

    snapshot = _read_json(
        research_root
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / f"{execution_date}_account_snapshot.json"
    )
    if snapshot is None or (
        str(snapshot.get("as_of_date") or "") != execution_date
        or str(snapshot.get("status") or "") != "ok"
        or str(snapshot.get("epoch_id") or "")
        != str(selection.get("account_epoch_id") or "")
    ):
        errors.append("execution_date_account_snapshot_missing")
    elif (
        provenance_error := validate_rolling_research_account_snapshot_provenance(
            account_root=research_root / "accounts" / "A",
            snapshot=snapshot,
            as_of_date=execution_date,
            lane_id="A",
        )
    ) is not None:
        errors.append(f"execution_date_account_snapshot_provenance_invalid:{provenance_error}")

    events = _load_events(research_root / "accounts" / "A" / "account_events.jsonl")
    raw_orders = _mapping(_mapping(final).get("trading_plan")).get("orders")
    orders = raw_orders if isinstance(raw_orders, list) else []
    expected_orders = {
        (
            str(_mapping(order).get("symbol") or ""),
            str(
                _mapping(order).get("action")
                or _mapping(order).get("action_type")
                or _mapping(order).get("side")
                or ""
            ).lower(),
        )
        for order in orders
        if isinstance(order, Mapping)
    }
    matching_events: set[tuple[str, str]] = set()
    final_sha256 = _file_digest(final_path) if final_path.is_file() else ""
    if events is None:
        errors.append("a_account_ledger_invalid")
    else:
        for event in events:
            payload = _mapping(event.get("payload"))
            if (
                str(payload.get("source_execution_date") or "") == execution_date
                and str(payload.get("source_plan_path") or "")
                == f"ai_trading/runtime/{expected_selected}/trading_plan_final.json"
                and str(payload.get("source_plan_sha256") or "") == final_sha256
            ):
                matching_events.add(
                    (
                        str(payload.get("symbol") or ""),
                        str(payload.get("side") or "").lower(),
                    )
                )
    if expected_orders and not expected_orders.issubset(matching_events):
        errors.append("execution_date_ledger_not_advanced")

    ui_ok, ui_errors = _ui_readback(
        project_root=project_root,
        research_root=research_root,
        plan_date=plan_date,
    )
    if not ui_ok:
        errors.extend(ui_errors)
    evidence["expected_order_count"] = len(expected_orders)
    evidence["matching_fill_count"] = len(matching_events)
    evidence["selected_final_plan_sha256"] = final_sha256
    evidence["ui_readback"] = ui_ok
    return not errors, sorted(set(errors)), evidence


def _find_completed_unified_closure(
    *, project_root: Path, research_root: Path
) -> tuple[JsonDict | None, list[str]]:
    candidates = _closure_candidates(research_root)
    observed: list[str] = []
    for selection in reversed(candidates):
        valid, errors, evidence = _validate_closure(
            project_root=project_root,
            research_root=research_root,
            selection=selection,
        )
        if valid:
            return evidence, []
        observed.extend(errors)
    if not candidates:
        return None, ["v21_or_later_validated_selection_missing"]
    return None, sorted(set(observed)) or ["v21_or_later_closure_incomplete"]


def _canonical_readback(project_root: Path, research_root: Path) -> tuple[bool, list[str]]:
    closure, reasons = _find_completed_unified_closure(
        project_root=project_root,
        research_root=research_root,
    )
    account = research_root / "accounts" / "A"
    required = (
        account / "account_epoch.json",
        account / "account_events.jsonl",
        account / "account_snapshot_last.json",
    )
    if any(not path.is_file() for path in required):
        reasons.append("current_a_account_unreadable")
    return closure is not None and not reasons, sorted(set(reasons))


def _waiting_receipt(reasons: Sequence[str], *, dry_run: bool) -> JsonDict:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "waiting",
        "checked_at": _now(),
        "dry_run": dry_run,
        "reasons": sorted(set(reasons)),
        "target_count": len(TARGETS),
        "write_performed": False,
    }


def _resume_or_recover_staging(
    *, project_root: Path, research_root: Path, targets: Sequence[Path]
) -> JsonDict | None:
    staging = research_root / "_tmp" / "legacy_cleanup_staging_v1"
    if not staging.exists():
        return None
    manifest_path = staging / "manifest.json"
    manifest = _read_json(manifest_path)
    if manifest is None or manifest.get("targets") != list(TARGETS):
        raise RuntimeError("legacy_cleanup_staging_manifest_invalid")
    staged = [staging / f"{index:02d}" for index in range(len(TARGETS))]
    status = str(manifest.get("status") or "")
    if status == "moving":
        for source, destination in reversed(list(zip(targets, staged, strict=True))):
            if source.exists() and destination.exists():
                raise RuntimeError("legacy_cleanup_recovery_conflict")
            if destination.exists():
                destination.rename(source)
        if any(not source.is_dir() for source in targets):
            raise RuntimeError("legacy_cleanup_recovery_incomplete")
        manifest_path.unlink()
        staging.rmdir()
        return None
    if status != "ready_to_delete":
        raise RuntimeError("legacy_cleanup_staging_status_invalid")
    if any(source.exists() for source in targets):
        raise RuntimeError("legacy_cleanup_ready_stage_source_reappeared")
    expected_digests = _mapping(manifest.get("target_sha256"))
    for index, relative in enumerate(TARGETS):
        destination = staged[index]
        expected_digest = str(expected_digests.get(relative) or "")
        if (
            not destination.is_dir()
            or not expected_digest
            or _tree_digest(destination) != expected_digest
        ):
            raise RuntimeError(f"legacy_cleanup_staged_digest_mismatch:{relative}")
    tracked = _git_tracked(project_root, targets)
    references = _unexpected_references(project_root)
    if tracked or references:
        raise RuntimeError(
            "legacy_cleanup_resume_preflight_failed:"
            + json.dumps({"tracked": tracked, "unexpected_references": references})
        )
    readback_ok, readback_errors = _canonical_readback(project_root, research_root)
    if not readback_ok:
        if all(destination.is_dir() for destination in staged):
            for source, destination in reversed(list(zip(targets, staged, strict=True))):
                destination.rename(source)
            manifest_path.unlink()
            staging.rmdir()
            return None
        raise RuntimeError(
            f"legacy_cleanup_partial_delete_readback_failed:{','.join(readback_errors)}"
        )
    for destination in staged:
        if destination.exists():
            shutil.rmtree(destination)
    receipt: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "status": "deleted",
        "completed_at": _now(),
        "closure": _mapping(manifest.get("closure")),
        "deleted_targets": list(TARGETS),
        "target_sha256": _mapping(manifest.get("target_sha256")),
        "target_count": len(TARGETS),
        "write_performed": True,
        "resumed_after_interruption": True,
    }
    _write_json_atomic(research_root / "automation" / "legacy_cleanup_completed.json", receipt)
    _write_json_atomic(research_root / "automation" / "legacy_cleanup_last.json", receipt)
    manifest_path.unlink()
    staging.rmdir()
    return receipt


def _clear_completed_staging(research_root: Path) -> None:
    staging = research_root / "_tmp" / "legacy_cleanup_staging_v1"
    if not staging.exists():
        return
    manifest = _read_json(staging / "manifest.json")
    remaining = [path for path in staging.iterdir() if path.name != "manifest.json"]
    if (
        manifest is None
        or manifest.get("targets") != list(TARGETS)
        or str(manifest.get("status") or "") != "ready_to_delete"
        or remaining
    ):
        raise RuntimeError("completed_receipt_staging_conflict")
    (staging / "manifest.json").unlink()
    staging.rmdir()


def _completed_receipt_valid(completed: Mapping[str, object]) -> bool:
    target_count = completed.get("target_count")
    return (
        str(completed.get("schema_version") or "") == SCHEMA_VERSION
        and str(completed.get("status") or "") == "deleted"
        and completed.get("deleted_targets") == list(TARGETS)
        and isinstance(target_count, int)
        and not isinstance(target_count, bool)
        and target_count == len(TARGETS)
        and isinstance(completed.get("target_sha256"), Mapping)
    )


def run_cleanup(*, project_root: Path, research_root: Path, dry_run: bool) -> JsonDict:
    root = project_root.resolve(strict=True)
    research = research_root.resolve(strict=True)
    if not research.is_relative_to(root) or research != root / "ai_trading" / "runtime":
        raise ValueError("research_root_must_be_canonical")
    automation = research / "automation"
    last_path = automation / "legacy_cleanup_last.json"
    completed_path = automation / "legacy_cleanup_completed.json"
    targets = _resolved_targets(research)

    completed = _read_json(completed_path)
    if completed is not None:
        if _completed_receipt_valid(completed) and all(
            not path.exists() for path in targets
        ):
            if not dry_run:
                _clear_completed_staging(research)
            return {**completed, "status": "completed", "write_performed": False}
        raise RuntimeError("completed_receipt_conflicts_with_existing_target")

    resumed = _resume_or_recover_staging(
        project_root=root,
        research_root=research,
        targets=targets,
    )
    if resumed is not None:
        return resumed

    missing = [path.relative_to(research).as_posix() for path in targets if not path.is_dir()]
    if missing:
        raise RuntimeError(f"legacy_target_missing_without_receipt:{','.join(missing)}")
    for path in targets:
        if path.is_symlink() or any(item.is_symlink() for item in path.rglob("*")):
            raise RuntimeError(f"legacy_target_contains_reparse_point:{path.as_posix()}")
    tracked = _git_tracked(root, targets)
    references = _unexpected_references(root)
    if tracked or references:
        raise RuntimeError(
            "legacy_preflight_failed:"
            + json.dumps({"tracked": tracked, "unexpected_references": references})
        )

    closure, reasons = _find_completed_unified_closure(
        project_root=root,
        research_root=research,
    )
    if closure is None:
        receipt = _waiting_receipt(reasons, dry_run=dry_run)
        if not dry_run:
            _write_json_atomic(last_path, receipt)
        return receipt

    fingerprints = {
        path.relative_to(research).as_posix(): _tree_digest(path) for path in targets
    }
    if dry_run:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "ready",
            "checked_at": _now(),
            "dry_run": True,
            "closure": closure,
            "target_sha256": fingerprints,
            "target_count": len(targets),
            "write_performed": False,
        }

    staging = research / "_tmp" / "legacy_cleanup_staging_v1"
    if staging.exists():
        raise RuntimeError("legacy_cleanup_staging_already_exists")
    staging.mkdir(parents=True)
    staging_manifest = staging / "manifest.json"
    manifest: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "status": "moving",
        "started_at": _now(),
        "targets": list(TARGETS),
        "target_sha256": fingerprints,
        "closure": closure,
    }
    _write_json_atomic(staging_manifest, manifest)
    moved: list[tuple[Path, Path]] = []
    try:
        for index, source in enumerate(targets):
            destination = staging / f"{index:02d}"
            source.rename(destination)
            moved.append((source, destination))
        manifest["status"] = "ready_to_delete"
        manifest["moved_at"] = _now()
        _write_json_atomic(staging_manifest, manifest)
        readback_ok, readback_errors = _canonical_readback(root, research)
        if not readback_ok:
            raise RuntimeError(f"canonical_readback_failed:{','.join(readback_errors)}")
    except Exception:
        for source, destination in reversed(moved):
            if destination.exists() and not source.exists():
                destination.rename(source)
        shutil.rmtree(staging, ignore_errors=True)
        raise

    for _, destination in moved:
        shutil.rmtree(destination)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "status": "deleted",
        "completed_at": _now(),
        "closure": closure,
        "deleted_targets": list(TARGETS),
        "target_sha256": fingerprints,
        "target_count": len(TARGETS),
        "write_performed": True,
    }
    _write_json_atomic(completed_path, receipt)
    _write_json_atomic(last_path, receipt)
    staging_manifest.unlink()
    staging.rmdir()
    return receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--research-root", default="ai_trading/runtime")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    project_root = Path(str(args.project_root))
    research_arg = Path(str(args.research_root))
    research_root = research_arg if research_arg.is_absolute() else project_root / research_arg
    lock = None
    try:
        if not bool(args.dry_run):
            lock = acquire_process_lock(
                path=str(research_root / "locks" / "legacy_cleanup.lock"),
                timeout_seconds=2,
            )
        result = run_cleanup(
            project_root=project_root,
            research_root=research_root,
            dry_run=bool(args.dry_run),
        )
    except (OSError, RuntimeError, ValueError, ProcessLockBusy) as exc:
        result = {
            "schema_version": SCHEMA_VERSION,
            "status": "blocked",
            "checked_at": _now(),
            "dry_run": bool(args.dry_run),
            "reasons": [str(exc)],
            "write_performed": False,
        }
        if not bool(args.dry_run):
            try:
                _write_json_atomic(research_root / "automation" / "legacy_cleanup_last.json", result)
            except OSError:
                pass
    finally:
        if lock is not None:
            lock.release()
    sys.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
    return 2 if result.get("status") == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
