"""
文件路径：zservices/training/serving_model_snapshots.py
文件名：serving_model_snapshots.py
文件职责：
- 为 RL trader 的正式冠军 / bootstrap 起点生成"最近两代可恢复模型"快照。
- 同步维护本地 runtime 快照与 Git 导出目录快照，各自最多保留 2 代。
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zinfra.persistence.model_persistence_factory import ModelPersistenceFactory

_LOCAL_ROOT = Path("runtime_data/model_snapshots/rl_trader")
_GIT_EXPORT_ROOT = Path("serving_model_snapshots/rl_trader")
_INDEX_FILE = "index.json"


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        if not path.exists():
            return {}
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def _write_json_dict(path: Path, payload: dict[str, Any]) -> None:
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


def _load_index(path: Path) -> dict[str, Any]:
    payload = _read_json_dict(path)
    payload.setdefault("schema_version", 1)
    payload.setdefault("updated_at_utc", "")
    payload.setdefault("family", "rl_trader")
    payload.setdefault("traders", {})
    traders = payload.get("traders")
    payload["traders"] = dict(traders) if isinstance(traders, dict) else {}
    return payload


def _load_trader_rows(index_payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    traders_raw = index_payload.get("traders")
    if not isinstance(traders_raw, dict):
        return {}
    trader_rows: dict[str, list[dict[str, Any]]] = {}
    for trader_type, rows_raw in traders_raw.items():
        if not isinstance(rows_raw, list):
            continue
        rows = [dict(row) for row in rows_raw if isinstance(row, dict)]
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
) -> dict[str, Any] | None:
    incumbent_path, bootstrap_path = _resolve_registry_paths(runtime_dir)
    incumbent_payload = _read_json_dict(incumbent_path)
    bootstrap_payload = _read_json_dict(bootstrap_path)

    incumbent = (
        ((incumbent_payload.get("incumbents") or {}).get(str(trader_type)))
        if isinstance(incumbent_payload.get("incumbents"), dict)
        else None
    )
    if isinstance(incumbent, dict) and str(incumbent.get("artifact_id") or "").strip():
        out = dict(incumbent)
        out["source_registry"] = "incumbent"
        return out

    bootstrap = (
        ((bootstrap_payload.get("incumbents") or {}).get(str(trader_type)))
        if isinstance(bootstrap_payload.get("incumbents"), dict)
        else None
    )
    if isinstance(bootstrap, dict) and str(bootstrap.get("artifact_id") or "").strip():
        out = dict(bootstrap)
        out["source_registry"] = "bootstrap_incumbent"
        return out
    return None


def _resolve_artifact_paths(artifact_id: str) -> tuple[Path, Path]:
    persistence = ModelPersistenceFactory.get_filesystem_persistence()
    model_path = persistence.get_model_path(str(artifact_id))
    metadata_path = persistence.get_metadata_path(str(artifact_id))
    return model_path, metadata_path


def _resolve_snapshot_id(candidate: dict[str, Any]) -> str:
    artifact_id = str(candidate.get("artifact_id") or "").strip()
    stamp = _sanitize_stamp(str(candidate.get("updated_at_utc") or candidate.get("as_of_date") or _utc_now_iso()))
    return f"{stamp}__{artifact_id}"


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _copy_tree(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)


def _resolve_host_path(path: Path) -> Path:
    if path.exists():
        return path
    raw = str(path.as_posix())
    if raw.startswith("/app/"):
        alt = Path(raw.replace("/app/", "", 1))
        if alt.exists():
            return alt
    return path


def _row_looks_live(row: dict[str, Any], *, runtime_dir: Path) -> bool:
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
    candidate: dict[str, Any],
    local_root: Path,
    git_root: Path,
) -> dict[str, Any]:
    artifact_id = str(candidate.get("artifact_id") or "").strip()
    manifest_path = Path(str(candidate.get("manifest_path") or "").strip())
    if not artifact_id or not str(manifest_path).strip():
        raise ValueError("snapshot_candidate_missing_artifact_or_manifest")
    run_dir = manifest_path.parent if manifest_path.name == "manifest.json" else manifest_path
    model_path, metadata_path = _resolve_artifact_paths(artifact_id)
    manifest = _read_json_dict(manifest_path) if manifest_path.exists() else {}
    snapshot_id = _resolve_snapshot_id(candidate)

    local_dir = local_root / str(trader_type) / snapshot_id
    git_dir = git_root / str(trader_type) / snapshot_id

    for root in (local_dir, git_dir):
        (root / "artifact").mkdir(parents=True, exist_ok=True)
        if model_path.exists():
            _copy_file(model_path, root / "artifact" / model_path.name)
        if metadata_path.exists():
            _copy_file(metadata_path, root / "artifact" / metadata_path.name)
        if run_dir.exists():
            _copy_tree(run_dir, root / "training_run")

    metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    return {
        "snapshot_id": str(snapshot_id),
        "trader_type": str(trader_type),
        "artifact_id": str(artifact_id),
        "run_id": str(run_dir.name if run_dir.name else ""),
        "manifest_path": str(manifest_path.as_posix()) if manifest_path else "",
        "source_registry": str(candidate.get("source_registry") or ""),
        "updated_at_utc": str(candidate.get("updated_at_utc") or ""),
        "as_of_date": str(candidate.get("as_of_date") or ""),
        "observation_schema_version": str((metadata or {}).get("observation_schema_version") or ""),
        "feature_set_id": str((metadata or {}).get("feature_set_id") or ""),
        "compare_score": candidate.get("compare_score"),
        "summary": dict(candidate.get("summary") or {}) if isinstance(candidate.get("summary"), dict) else {},
        "local_snapshot_path": str(local_dir.as_posix()),
        "git_export_path": str(git_dir.as_posix()),
        "created_at_utc": _utc_now_iso(),
    }


def _remove_snapshot_entry_files(entry: dict[str, Any]) -> None:
    for key in ("local_snapshot_path", "git_export_path"):
        raw = str(entry.get(key) or "").strip()
        if not raw:
            continue
        path = Path(raw)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)


def _persist_index(*, root: Path, trader_rows: dict[str, list[dict[str, Any]]]) -> None:
    payload = {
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
) -> dict[str, Any]:
    trader_key = str(trader_type or "").strip()
    if not trader_key:
        return {"status": "skipped", "reason": "empty_trader_type"}
    resolved_local_root = Path(local_root) if local_root is not None else (runtime_dir / "model_snapshots" / "rl_trader")
    resolved_git_root = Path(git_root) if git_root is not None else (runtime_dir.parent / "serving_model_snapshots" / "rl_trader")

    local_index = _load_index(resolved_local_root / _INDEX_FILE)
    trader_rows = _load_trader_rows(local_index)
    existing_rows = list(trader_rows.get(trader_key, []))
    stale_rows = [row for row in existing_rows if not _row_looks_live(row, runtime_dir=runtime_dir)]
    for row in stale_rows:
        _remove_snapshot_entry_files(row)
    existing_rows = [row for row in existing_rows if _row_looks_live(row, runtime_dir=runtime_dir)]

    candidate = _extract_candidate_from_registries(trader_type=trader_key, runtime_dir=runtime_dir)
    if candidate is None:
        trader_rows[str(trader_key)] = list(existing_rows[: max(int(keep_last_n), 1)])
        _persist_index(root=resolved_local_root, trader_rows=trader_rows)
        _persist_index(root=resolved_git_root, trader_rows=trader_rows)
        return {"status": "noop", "reason": "no_serving_candidate", "trader_type": trader_key}

    artifact_id = str(candidate.get("artifact_id") or "").strip()
    matched = next((row for row in existing_rows if str(row.get("artifact_id") or "") == artifact_id), None)
    if matched is None:
        new_entry = _build_snapshot_entry(
            trader_type=trader_key,
            candidate=candidate,
            local_root=resolved_local_root,
            git_root=resolved_git_root,
        )
        existing_rows = [new_entry] + existing_rows
    else:
        matched["source_registry"] = str(candidate.get("source_registry") or matched.get("source_registry") or "")
        matched["updated_at_utc"] = str(candidate.get("updated_at_utc") or matched.get("updated_at_utc") or "")
        matched["as_of_date"] = str(candidate.get("as_of_date") or matched.get("as_of_date") or "")
        matched["compare_score"] = candidate.get("compare_score", matched.get("compare_score"))
        matched["summary"] = dict(candidate.get("summary") or matched.get("summary") or {})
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
