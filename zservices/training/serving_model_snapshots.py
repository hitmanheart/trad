"""
文件路径：zservices/training/serving_model_snapshots.py
文件名：serving_model_snapshots.py
文件职责：
- 为 RL trader 的正式冠军 / bootstrap 起点生成最近两代的最小 recovery bundle。
- bundle 仅复制恢复必需 artifact、metadata、manifest 与选择输入；不复制整棵 training_run。
- 同步维护本地 runtime 快照与工作区恢复导出目录快照；它们只用于恢复/审计，serving 不从此读取。
- 兼容边界：现有 ``git_root`` / ``git_export_path`` 字段名暂不改动，但该目录受 .gitignore
  管理，不得把它描述成已提交或可从 Git 自动恢复的资产。
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from share.contracts.model_version_contracts import (
    get_rl_observation_schema_lifecycle_for_trader,
)
from zinfra.persistence.model_persistence_factory import resolve_model_persistence_factory

_LOCAL_ROOT = Path("runtime_data/model_snapshots/rl_trader")
_GIT_EXPORT_ROOT = Path("serving_model_snapshots/rl_trader")
_INDEX_FILE = "index.json"
_RECOVERY_BUNDLE_FILE = "recovery_bundle.json"
_RECOVERY_BUNDLE_SCHEMA_VERSION = 1

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _read_json_dict(path: Path) -> JsonDict:
    try:
        if not path.exists():
            return {}
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def _write_json_dict(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def _sanitize_stamp(value: str) -> str:
    raw = str(value or "").strip() or _utc_now_iso()
    return (
        raw.replace(":", "")
        .replace("-", "")
        .replace(".", "")
        .replace("+", "_")
        .replace("Z", "Z")
    )


def _load_index(path: Path) -> JsonDict:
    payload = _read_json_dict(path)
    payload.setdefault("schema_version", 1)
    payload.setdefault("updated_at_utc", "")
    payload.setdefault("family", "rl_trader")
    payload.setdefault("traders", {})
    traders = payload.get("traders")
    payload["traders"] = dict(traders) if isinstance(traders, dict) else {}
    return payload


def _load_trader_rows(index_payload: JsonDict) -> dict[str, JsonRows]:
    traders_raw = index_payload.get("traders")
    if not isinstance(traders_raw, dict):
        return {}
    trader_rows: dict[str, JsonRows] = {}
    for trader_type, rows_raw in traders_raw.items():
        if not isinstance(rows_raw, list):
            continue
        rows = [_dict_or_empty(row) for row in rows_raw if isinstance(row, dict)]
        if rows:
            trader_rows[str(trader_type)] = rows
    return trader_rows


def _resolve_registry_paths(runtime_dir: Path) -> tuple[Path, Path]:
    return (
        runtime_dir / "trader_rl_incumbent_registry.json",
        runtime_dir / "trader_rl_bootstrap_incumbent_registry.json",
    )


def _extract_candidate_from_registries(
    *,
    trader_type: str,
    runtime_dir: Path,
) -> JsonDict | None:
    incumbent_path, bootstrap_path = _resolve_registry_paths(runtime_dir)
    incumbent_payload = _read_json_dict(incumbent_path)
    bootstrap_payload = _read_json_dict(bootstrap_path)

    incumbents = _dict_or_empty(incumbent_payload.get("incumbents"))
    incumbent = _dict_or_empty(incumbents.get(str(trader_type)))
    if str(incumbent.get("artifact_id") or "").strip():
        out = dict(incumbent)
        out["source_registry"] = "incumbent"
        return out

    bootstrap_incumbents = _dict_or_empty(bootstrap_payload.get("incumbents"))
    bootstrap = _dict_or_empty(bootstrap_incumbents.get(str(trader_type)))
    if str(bootstrap.get("artifact_id") or "").strip():
        out = dict(bootstrap)
        out["source_registry"] = "bootstrap_incumbent"
        return out
    return None


def _resolve_artifact_paths(artifact_id: str) -> tuple[Path, Path]:
    persistence = resolve_model_persistence_factory().get_filesystem_persistence()
    model_path = persistence.get_model_path(str(artifact_id))
    metadata_path = persistence.get_metadata_path(str(artifact_id))
    return model_path, metadata_path


def _resolve_snapshot_id(candidate: JsonDict) -> str:
    artifact_id = str(candidate.get("artifact_id") or "").strip()
    stamp = _sanitize_stamp(str(candidate.get("updated_at_utc") or candidate.get("as_of_date") or _utc_now_iso()))
    return f"{stamp}__{artifact_id}"


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _file_recovery_record(*, source_path: Path, bundled_path: Path, relative_path: str) -> JsonDict:
    digest = hashlib.sha256()
    with bundled_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "relative_path": str(relative_path),
        "source_path": str(source_path.as_posix()),
        "size_bytes": int(bundled_path.stat().st_size),
        "sha256": digest.hexdigest(),
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_recovery_sources(
    *,
    manifest_path: Path,
    model_path: Path,
    metadata_path: Path,
) -> JsonDict:
    missing = [
        str(path.as_posix())
        for path in (model_path, metadata_path, manifest_path)
        if not path.is_file()
    ]
    if missing:
        raise FileNotFoundError(f"recovery_bundle_required_source_missing:{','.join(missing)}")
    manifest = _read_json_dict(manifest_path)
    if str(manifest.get("status") or "") != "completed":
        raise ValueError("recovery_bundle_manifest_not_completed")
    return manifest


def _manifest_is_recovery_eligible(
    *,
    trader_type: str,
    manifest: JsonDict,
) -> bool:
    metadata = _dict_or_empty(manifest.get("metadata"))
    lifecycle = get_rl_observation_schema_lifecycle_for_trader(
        str(metadata.get("observation_schema_version") or ""),
        trader_type=str(trader_type),
        allow_formal_rollback=True,
    )
    return bool(lifecycle.get("is_formal"))


def _row_is_recovery_eligible(
    row: JsonDict,
    *,
    trader_type: str,
) -> bool:
    manifest_raw = str(row.get("manifest_path") or "").strip()
    if not manifest_raw:
        return False
    manifest = _read_json_dict(_resolve_host_path(Path(manifest_raw)))
    if str(manifest.get("status") or "") != "completed":
        return False
    metadata = _dict_or_empty(manifest.get("metadata"))
    manifest_schema = str(metadata.get("observation_schema_version") or "").strip()
    indexed_schema = str(row.get("observation_schema_version") or "").strip()
    if indexed_schema and indexed_schema != manifest_schema:
        return False
    return _manifest_is_recovery_eligible(
        trader_type=str(trader_type),
        manifest=manifest,
    )


def _validate_candidate_manifest_for_recovery(
    *,
    trader_type: str,
    candidate: JsonDict,
) -> None:
    manifest_raw = str(candidate.get("manifest_path") or "").strip()
    if not manifest_raw:
        raise ValueError("snapshot_candidate_missing_manifest")
    manifest_path = _resolve_host_path(Path(manifest_raw))
    if not manifest_path.is_file():
        raise FileNotFoundError(f"recovery_bundle_required_source_missing:{manifest_path.as_posix()}")
    manifest = _read_json_dict(manifest_path)
    if str(manifest.get("status") or "") != "completed":
        raise ValueError("recovery_bundle_manifest_not_completed")
    if not _manifest_is_recovery_eligible(
        trader_type=str(trader_type),
        manifest=manifest,
    ):
        raise ValueError("recovery_bundle_observation_schema_not_formal_for_trader")
    artifact_id = str(candidate.get("artifact_id") or "").strip()
    if not artifact_id:
        raise ValueError("snapshot_candidate_missing_artifact")
    model_path, metadata_path = _resolve_artifact_paths(artifact_id)
    _validate_recovery_sources(
        manifest_path=manifest_path,
        model_path=model_path,
        metadata_path=metadata_path,
    )


def _recovery_bundle_is_valid(
    *,
    bundle_root: Path,
    trader_type: str,
    artifact_id: str,
    model_path: Path,
    metadata_path: Path,
) -> bool:
    bundle = _read_json_dict(bundle_root / _RECOVERY_BUNDLE_FILE)
    if (
        str(bundle.get("trader_type") or "") != str(trader_type)
        or str(bundle.get("artifact_id") or "") != str(artifact_id)
    ):
        return False
    rows = bundle.get("files")
    records = {
        str(row.get("relative_path") or ""): row
        for row in rows
        if isinstance(row, dict)
    } if isinstance(rows, list) else {}
    required_paths = (
        f"artifact/{model_path.name}",
        f"artifact/{metadata_path.name}",
        "manifest.json",
    )
    for relative_path in required_paths:
        bundled_path = bundle_root / relative_path
        record = records.get(relative_path)
        if not isinstance(record, dict) or not bundled_path.is_file():
            return False
        if (
            int(record.get("size_bytes") or -1) != int(bundled_path.stat().st_size)
            or str(record.get("sha256") or "") != _sha256_file(bundled_path)
        ):
            return False
    manifest = _read_json_dict(bundle_root / "manifest.json")
    return str(manifest.get("status") or "") == "completed"


def _copy_recovery_file(*, source_path: Path, bundle_root: Path, relative_path: str) -> JsonDict | None:
    if not source_path.exists():
        return None
    bundled_path = bundle_root / relative_path
    _copy_file(source_path, bundled_path)
    return _file_recovery_record(
        source_path=source_path,
        bundled_path=bundled_path,
        relative_path=relative_path,
    )


def _write_recovery_bundle(
    *,
    bundle_root: Path,
    snapshot_id: str,
    trader_type: str,
    artifact_id: str,
    candidate: JsonDict,
    run_dir: Path,
    manifest_path: Path,
    model_path: Path,
    metadata_path: Path,
) -> None:
    files: JsonRows = []
    for source_path, relative_path in (
        (model_path, f"artifact/{model_path.name}"),
        (metadata_path, f"artifact/{metadata_path.name}"),
        (manifest_path, "manifest.json"),
        (run_dir / "selection_symbols.json", "selection_symbols.json"),
    ):
        record = _copy_recovery_file(
            source_path=source_path,
            bundle_root=bundle_root,
            relative_path=relative_path,
        )
        if record is not None:
            files.append(record)
    _write_json_dict(
        bundle_root / _RECOVERY_BUNDLE_FILE,
        {
            "schema_version": _RECOVERY_BUNDLE_SCHEMA_VERSION,
            "snapshot_id": str(snapshot_id),
            "trader_type": str(trader_type),
            "artifact_id": str(artifact_id),
            "source_registry_entry": dict(candidate),
            "source_run_path": str(run_dir.as_posix()),
            "source_manifest_path": str(manifest_path.as_posix()),
            "files": list(files),
            "created_at_utc": _utc_now_iso(),
        },
    )


def _resolve_host_path(path: Path) -> Path:
    if path.exists():
        return path
    raw = str(path.as_posix())
    if raw.startswith("/app/"):
        alt = Path(raw.replace("/app/", "", 1))
        if alt.exists():
            return alt
    return path


def _row_looks_live(row: JsonDict, *, runtime_dir: Path) -> bool:
    manifest_raw = str(row.get("manifest_path") or "").strip()
    if not manifest_raw:
        return False
    manifest_path = _resolve_host_path(Path(manifest_raw))
    if not manifest_path.exists():
        return False
    runtime_training_runs_dir = (runtime_dir / "training_runs").resolve()
    try:
        manifest_path.resolve().relative_to(runtime_training_runs_dir)
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _build_snapshot_entry(
    *,
    trader_type: str,
    candidate: JsonDict,
    local_root: Path,
    git_root: Path,
) -> JsonDict:
    artifact_id = str(candidate.get("artifact_id") or "").strip()
    manifest_path = _resolve_host_path(
        Path(str(candidate.get("manifest_path") or "").strip())
    )
    if not artifact_id or not str(manifest_path).strip():
        raise ValueError("snapshot_candidate_missing_artifact_or_manifest")
    run_dir = manifest_path.parent if manifest_path.name == "manifest.json" else manifest_path
    model_path, metadata_path = _resolve_artifact_paths(artifact_id)
    manifest = _validate_recovery_sources(
        manifest_path=manifest_path,
        model_path=model_path,
        metadata_path=metadata_path,
    )
    if not _manifest_is_recovery_eligible(
        trader_type=str(trader_type),
        manifest=manifest,
    ):
        raise ValueError("recovery_bundle_observation_schema_not_formal_for_trader")
    snapshot_id = _resolve_snapshot_id(candidate)

    local_dir = local_root / str(trader_type) / snapshot_id
    git_dir = git_root / str(trader_type) / snapshot_id

    for root in (local_dir, git_dir):
        _write_recovery_bundle(
            bundle_root=root,
            snapshot_id=snapshot_id,
            trader_type=str(trader_type),
            artifact_id=artifact_id,
            candidate=candidate,
            run_dir=run_dir,
            manifest_path=manifest_path,
            model_path=model_path,
            metadata_path=metadata_path,
        )

    metadata = _dict_or_empty(manifest.get("metadata"))
    return {
        "snapshot_id": str(snapshot_id),
        "trader_type": str(trader_type),
        "artifact_id": str(artifact_id),
        "run_id": str(run_dir.name if run_dir.name else ""),
        "manifest_path": str(manifest_path.as_posix()) if manifest_path else "",
        "source_registry": str(candidate.get("source_registry") or ""),
        "updated_at_utc": str(candidate.get("updated_at_utc") or ""),
        "as_of_date": str(candidate.get("as_of_date") or ""),
        "observation_schema_version": str(metadata.get("observation_schema_version") or ""),
        "feature_set_id": str(metadata.get("feature_set_id") or ""),
        "compare_score": candidate.get("compare_score"),
        "summary": _dict_or_empty(candidate.get("summary")),
        "local_snapshot_path": str(local_dir.as_posix()),
        "git_export_path": str(git_dir.as_posix()),
        "created_at_utc": _utc_now_iso(),
    }


def _remove_snapshot_entry_files(entry: JsonDict) -> None:
    for key in ("local_snapshot_path", "git_export_path"):
        raw = str(entry.get(key) or "").strip()
        if not raw:
            continue
        path = Path(raw)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)


def _persist_index(*, root: Path, trader_rows: dict[str, JsonRows]) -> None:
    payload: JsonDict = {
        "schema_version": 1,
        "family": "rl_trader",
        "updated_at_utc": _utc_now_iso(),
        "traders": dict(trader_rows),
    }
    _write_json_dict(root / _INDEX_FILE, payload)


def sync_rl_serving_model_snapshots_for_trader(
    *,
    trader_type: str,
    runtime_dir: Path = Path("runtime_data"),
    local_root: Path | None = None,
    git_root: Path | None = None,
    keep_last_n: int = 2,
) -> JsonDict:
    trader_key = str(trader_type or "").strip()
    if not trader_key:
        return {"status": "skipped", "reason": "empty_trader_type"}
    resolved_local_root = Path(local_root) if local_root is not None else (runtime_dir / "model_snapshots" / "rl_trader")
    resolved_git_root = Path(git_root) if git_root is not None else (runtime_dir.parent / "serving_model_snapshots" / "rl_trader")

    local_index = _load_index(resolved_local_root / _INDEX_FILE)
    trader_rows = _load_trader_rows(local_index)
    existing_rows = list(trader_rows.get(trader_key, []))

    candidate = _extract_candidate_from_registries(trader_type=trader_key, runtime_dir=runtime_dir)
    if candidate is not None:
        _validate_candidate_manifest_for_recovery(
            trader_type=trader_key,
            candidate=candidate,
        )

    invalid_rows = [
        row
        for row in existing_rows
        if not _row_looks_live(row, runtime_dir=runtime_dir)
        or not _row_is_recovery_eligible(row, trader_type=trader_key)
    ]
    for row in invalid_rows:
        _remove_snapshot_entry_files(row)
    invalid_artifact_ids = {
        str(row.get("artifact_id") or "")
        for row in invalid_rows
    }
    existing_rows = [
        row
        for row in existing_rows
        if str(row.get("artifact_id") or "") not in invalid_artifact_ids
    ]

    if candidate is None:
        trader_rows[str(trader_key)] = list(existing_rows[: max(int(keep_last_n), 1)])
        _persist_index(root=resolved_local_root, trader_rows=trader_rows)
        _persist_index(root=resolved_git_root, trader_rows=trader_rows)
        return {"status": "noop", "reason": "no_serving_candidate", "trader_type": trader_key}

    artifact_id = str(candidate.get("artifact_id") or "").strip()
    matched = next((row for row in existing_rows if str(row.get("artifact_id") or "") == artifact_id), None)
    candidate_manifest_path = _resolve_host_path(
        Path(str(candidate.get("manifest_path") or "").strip())
    )
    model_path, metadata_path = _resolve_artifact_paths(artifact_id)
    matched_valid = bool(
        matched is not None
        and _resolve_host_path(
            Path(str(matched.get("manifest_path") or "").strip())
        )
        == candidate_manifest_path
        and all(
            _recovery_bundle_is_valid(
                bundle_root=Path(str(matched.get(path_key) or "")),
                trader_type=trader_key,
                artifact_id=artifact_id,
                model_path=model_path,
                metadata_path=metadata_path,
            )
            for path_key in ("local_snapshot_path", "git_export_path")
        )
    )
    if matched is None or not matched_valid:
        replaced_rows = [
            row
            for row in existing_rows
            if str(row.get("artifact_id") or "") == artifact_id
        ]
        new_entry = _build_snapshot_entry(
            trader_type=trader_key,
            candidate=candidate,
            local_root=resolved_local_root,
            git_root=resolved_git_root,
        )
        existing_rows = [new_entry] + [
            row
            for row in existing_rows
            if str(row.get("artifact_id") or "") != artifact_id
        ]
        for row in replaced_rows:
            old_paths = {
                Path(str(row.get(key) or "")).resolve()
                for key in ("local_snapshot_path", "git_export_path")
                if str(row.get(key) or "").strip()
            }
            new_paths = {
                Path(str(new_entry.get(key) or "")).resolve()
                for key in ("local_snapshot_path", "git_export_path")
                if str(new_entry.get(key) or "").strip()
            }
            if old_paths.intersection(new_paths):
                continue
            _remove_snapshot_entry_files(row)
    else:
        matched["source_registry"] = str(candidate.get("source_registry") or matched.get("source_registry") or "")
        matched["updated_at_utc"] = str(candidate.get("updated_at_utc") or matched.get("updated_at_utc") or "")
        matched["as_of_date"] = str(candidate.get("as_of_date") or matched.get("as_of_date") or "")
        matched["compare_score"] = candidate.get("compare_score", matched.get("compare_score"))
        matched["summary"] = _dict_or_empty(candidate.get("summary") or matched.get("summary"))
        existing_rows = [dict(matched)] + [row for row in existing_rows if str(row.get("artifact_id") or "") != artifact_id]

    keep = max(int(keep_last_n), 1)
    kept_rows = existing_rows[:keep]
    dropped_rows = existing_rows[keep:]
    for idx, row in enumerate(kept_rows):
        row["slot"] = "current" if idx == 0 else "previous"
        row["rank"] = int(idx + 1)

    for row in dropped_rows:
        _remove_snapshot_entry_files(row)

    trader_rows[str(trader_key)] = list(kept_rows)
    _persist_index(root=resolved_local_root, trader_rows=trader_rows)
    _persist_index(root=resolved_git_root, trader_rows=trader_rows)
    return {
        "status": "success",
        "trader_type": trader_key,
        "kept": len(kept_rows),
        "dropped": len(dropped_rows),
        "current_artifact_id": str((kept_rows[0] or {}).get("artifact_id") or "") if kept_rows else "",
    }


__all__ = ["sync_rl_serving_model_snapshots_for_trader"]
