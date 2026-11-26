#!/usr/bin/env python3
"""
文件路径：tools/build_model_asset_retention_index.py
文件名：build_model_asset_retention_index.py
文件职责：
- 只读扫描主要模型资产、registry、manifest 与 snapshot 指针；
- 输出模型资产保留索引，标记当前正式引用、shadow 引用、历史引用、最近候选和清理候选；
- 不删除文件、不修改 registry、不改变训练或交易语义。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TRADER_TYPES = ("stable", "trend", "opportunistic", "explorer")

MODEL_FAMILIES: dict[str, dict[str, Any]] = {
    "stock_selection_lgbm_ranker": {
        "kind": "file",
        "roots": ("models/stock_selection_lgbm_ranker",),
        "patterns": ("*.pkl",),
        "recent_keep": 5,
    },
    "legacy_research_models": {
        "kind": "file",
        "roots": ("models/research",),
        "patterns": ("*.pkl",),
        "recent_keep": 0,
    },
    "stock_selector_prequential_oos": {
        "kind": "directory",
        "roots": ("runtime_data/stock_selector_prequential_oos",),
        # One weekly batch currently emits four maturity-group evidence roots.
        "recent_keep": 4,
    },
    "style_fit_shadow_supervised": {
        "kind": "file",
        "roots": ("models/style_fit_shadow_supervised",),
        "patterns": ("*.pkl",),
        "recent_keep": 3,
    },
    "held_action_shadow_supervised": {
        "kind": "file",
        "roots": ("models/held_action_shadow_supervised",),
        "patterns": ("*.pkl",),
        "recent_keep": 3,
    },
    "market_env_registry_models": {
        "kind": "file",
        "roots": ("models/registry/models",),
        "patterns": ("*.pkl",),
        "recent_keep": 5,
    },
    "market_env_daily_facts": {
        "kind": "file",
        "roots": ("runtime_data/market_env_daily_facts",),
        "patterns": ("*.csv",),
        "recent_keep": 8,
    },
    "rl_training_runs": {
        "kind": "directory",
        "roots": ("runtime_data/training_runs",),
        "patterns": ("*",),
        "recent_keep": 3,
    },
    "rl_serving_snapshots": {
        "kind": "directory",
        "root_globs": (
            "serving_model_snapshots/rl_trader/*/*",
            "runtime_data/model_snapshots/rl_trader/*/*",
        ),
        "recent_keep": 2,
    },
    "market_env_training_runs": {
        "kind": "directory",
        "roots": ("runtime_data/market_env_training_runs",),
        "patterns": ("*",),
        "recent_keep": 5,
    },
    "sector_env_training_runs": {
        "kind": "directory",
        "roots": ("runtime_data/sector_env_training_runs",),
        "patterns": ("*",),
        "recent_keep": 5,
    },
    "research_selector_snapshots": {
        "kind": "directory",
        "roots": ("runtime_data/research_current_selector_snapshots",),
        "patterns": ("*",),
        "recent_keep": 3,
    },
    "research_accounts": {
        "kind": "directory",
        "roots": ("runtime_data/research_accounts",),
        "patterns": ("*",),
        "recent_keep": 3,
    },
    "research_replay_history": {
        "kind": "directory",
        "root_globs": ("runtime_data/production_aligned_replay_history__*",),
        "recent_keep": 3,
    },
    "research_replay_generated_plans": {
        "kind": "directory",
        "roots": ("runtime_data/production_aligned_replay_generated_plans",),
        # Current channels use ``__<runtime_channel>``. Older isolated runs used
        # ``_<label>``; both must enter the same read-only retention decision.
        "root_globs": ("runtime_data/production_aligned_replay_generated_plans_*",),
        "recent_keep": 3,
    },
}

REFERENCE_JSON_ROOTS = (
    "runtime_data/stock_selection_lgbm_ranker",
    "runtime_data/style_fit_shadow_supervised",
    "runtime_data/held_action_shadow_supervised",
    "runtime_data/market_env_training_runs",
    "runtime_data/sector_env_training_runs",
    "models/registry",
)

# These histories are JSON SSOT files outside the per-run directories.  They
# still retain model/run identities and therefore must participate in the same
# read-only reference closure before an asset can be marked deletable.
REFERENCE_JSON_FILES = (
    "runtime_data/market_env_training_history.json",
    "runtime_data/sector_env_training_history.json",
)

CURRENT_POINTERS = (
    "runtime_data/stock_selector_registry__global.json",
    "runtime_data/stock_selector_auto_promotion_last.json",
    "runtime_data/trader_rl_incumbent_registry.json",
    "runtime_data/sector_env_model_last.json",
    "runtime_data/market_env_daily_facts_last.json",
    "runtime_data/tmp/held_action_shadow_training_last.json",
    "runtime_data/tmp/style_fit_shadow_report_last.json",
    "runtime_data/tmp/active_training_tasks.json",
    "runtime_data/model_snapshots/rl_trader/index.json",
    "serving_model_snapshots/rl_trader/index.json",
)

CURRENT_POINTER_GLOBS = (
    "runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json",
    "runtime_data/production_aligned_replay_last__research_current_incumbents_fair25d_*_200kacct.json",
    "runtime_data/production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*_200kacct.json",
    "runtime_data/production_aligned_replay_last__research_current_incumbents_policy_raw_fair25d_*_200kacct.json",
)

# Non-canonical replay channels are not current evidence, but their last/runtime
# pointers still own a lifecycle edge to the history and artifact roots.  They
# are added to the historical reference closure below so cleanup cannot leave a
# dangling pointer or silently lose its replay explanation.
REPLAY_POINTER_GLOBS = (
    "runtime_data/production_aligned_replay_runtime__*.json",
    "runtime_data/production_aligned_replay_last__*.json",
)

CURRENT_FAIR25D_LEGACY_RN_GLOBS = (
    "runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_*_r*.json",
    "runtime_data/production_aligned_replay_last__research_current_incumbents_fair25d_*_r*.json",
    "runtime_data/production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_*_r*.json",
    "runtime_data/production_aligned_replay_last__research_current_incumbents_policy_raw_fair25d_*_r*.json",
)

_CURRENT_FAIR25D_LEGACY_RN_PATTERN = re.compile(
    r"^production_aligned_replay_(?:runtime|last)__research_current_incumbents_"
    r"(?:policy_raw_)?fair25d_\d{8}_r\d+\.json$"
)

_RUN_ID_PATTERN = re.compile(r"rl_(stable|trend|opportunistic|explorer)_\d{8}_\d{6}_\d+")
_CURRENT_CLOSURE_JSON_PREFIXES = (
    "runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_",
    "runtime_data/production_aligned_replay_last__research_current_incumbents_fair25d_",
    "runtime_data/production_aligned_replay_runtime__research_current_incumbents_policy_raw_fair25d_",
    "runtime_data/production_aligned_replay_last__research_current_incumbents_policy_raw_fair25d_",
    "runtime_data/style_fit_shadow_supervised/",
    "runtime_data/held_action_shadow_supervised/",
)
_REFERENCE_KEY_HINTS = (
    "artifact",
    "config",
    "current",
    "dir",
    "eval",
    "history",
    "incumbent",
    "index",
    "manifest",
    "metadata",
    "model",
    "path",
    "plan",
    "receipt",
    "reference",
    "registry",
    "replay",
    "report",
    "request",
    "result",
    "root",
    "snapshot",
    "source",
    "trajectory",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_rel(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return path.as_posix().replace("\\", "/")


def _normalize_reference(raw: str, *, project_root: Path) -> str:
    text = str(raw or "").strip().replace("\\", "/")
    if not text:
        return ""
    if text.startswith("/app/"):
        text = text[len("/app/") :]
    path = Path(text)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(project_root.resolve()).as_posix()
        except (OSError, RuntimeError, ValueError):
            return text.lstrip("/")
    return text.lstrip("./")


def _walk_strings(obj: Any) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            out.extend(_walk_strings(value))
    elif isinstance(obj, list):
        for value in obj:
            out.extend(_walk_strings(value))
    return out


def _walk_reference_strings(obj: Any, *, key: str = "") -> Iterator[str]:
    """Read only path-bearing manifest branches, not metric/data arrays."""
    if isinstance(obj, str):
        yield obj
        return
    if isinstance(obj, dict):
        for raw_key, value in obj.items():
            child_key = str(raw_key).lower()
            if any(hint in child_key for hint in _REFERENCE_KEY_HINTS):
                yield from _walk_reference_strings(value, key=child_key)
        return
    if isinstance(obj, list) and key:
        for value in obj:
            yield from _walk_reference_strings(value, key=key)


def _add_reference(
    references: dict[str, list[dict[str, str]]],
    *,
    raw_path: str,
    source_path: str,
    source_type: str,
    project_root: Path,
) -> None:
    rel = _normalize_reference(raw_path, project_root=project_root)
    if not rel:
        return
    if not any(part in rel for part in ("models/", "runtime_data/", "serving_model_snapshots/")):
        return
    references[rel].append({"source_path": source_path, "source_type": source_type})
    if rel.startswith("runtime_data/training_runs/") and rel.endswith("/manifest.json"):
        run_dir = rel.rsplit("/", 1)[0]
        references[run_dir].append({"source_path": source_path, "source_type": source_type})


def _collect_current_references(project_root: Path) -> dict[str, list[dict[str, str]]]:
    references: dict[str, list[dict[str, str]]] = defaultdict(list)
    pointer_paths = [project_root / rel_pointer for rel_pointer in CURRENT_POINTERS]
    for pattern in CURRENT_POINTER_GLOBS:
        pointer_paths.extend(path for path in project_root.glob(pattern) if path.is_file())
    for pattern in CURRENT_FAIR25D_LEGACY_RN_GLOBS:
        pointer_paths.extend(
            path
            for path in project_root.glob(pattern)
            if path.is_file() and _CURRENT_FAIR25D_LEGACY_RN_PATTERN.fullmatch(path.name)
        )
    for pointer in sorted(set(pointer_paths), key=lambda path: path.as_posix()):
        rel_pointer = _safe_rel(pointer, project_root)
        payload = _read_json(pointer)
        if payload is None:
            continue
        if rel_pointer == "runtime_data/stock_selector_registry__global.json":
            _add_selector_market_env_binding_references(
                references=references,
                payload=payload,
                source_path=rel_pointer,
                project_root=project_root,
            )
        for raw in _iter_current_pointer_references(rel_pointer=rel_pointer, payload=payload):
            _add_reference(
                references,
                raw_path=raw,
                source_path=rel_pointer,
                source_type="current_pointer",
                project_root=project_root,
            )
            run_id_match = _RUN_ID_PATTERN.search(str(raw))
            if run_id_match is not None:
                _add_reference(
                    references,
                    raw_path=f"runtime_data/training_runs/{run_id_match.group(0)}/manifest.json",
                    source_path=rel_pointer,
                    source_type="current_run_pointer",
                    project_root=project_root,
                )
    _expand_current_reference_closure(project_root=project_root, references=references)
    return references


def _collect_replay_pointer_references(project_root: Path) -> dict[str, list[dict[str, str]]]:
    """Keep non-canonical replay pointer targets in the historical closure."""
    references: dict[str, list[dict[str, str]]] = defaultdict(list)
    pointer_paths = [
        path
        for pattern in REPLAY_POINTER_GLOBS
        for path in project_root.glob(pattern)
        if path.is_file()
    ]
    for pointer in sorted(set(pointer_paths), key=lambda path: path.as_posix()):
        rel_pointer = _safe_rel(pointer, project_root)
        payload = _read_json(pointer)
        if payload is None:
            continue
        for raw in _walk_strings(payload):
            _add_reference(
                references,
                raw_path=raw,
                source_path=rel_pointer,
                source_type="replay_pointer_reference",
                project_root=project_root,
            )
    return references


def _iter_rl_registry_manifest_paths(payload: object) -> Iterator[str]:
    registry = payload if isinstance(payload, dict) else {}
    incumbents = registry.get("incumbents")
    if not isinstance(incumbents, dict):
        return
    for trader_type in TRADER_TYPES:
        entry = incumbents.get(trader_type)
        if isinstance(entry, dict):
            manifest_path = entry.get("manifest_path")
            if isinstance(manifest_path, str):
                yield manifest_path


def _iter_current_pointer_references(*, rel_pointer: str, payload: object) -> Iterator[str]:
    """Yield identity-bearing paths from current pointers without history fan-out."""
    if rel_pointer == "runtime_data/stock_selector_registry__global.json":
        registry = payload if isinstance(payload, dict) else {}
        current = registry.get("current")
        yield from _walk_strings(current if isinstance(current, dict) else {})
        return

    if rel_pointer == "runtime_data/trader_rl_incumbent_registry.json":
        yield from _iter_rl_registry_manifest_paths(payload)
        return

    if rel_pointer in {
        "runtime_data/model_snapshots/rl_trader/index.json",
        "serving_model_snapshots/rl_trader/index.json",
    }:
        index = payload if isinstance(payload, dict) else {}
        traders = index.get("traders")
        trader_rows = traders if isinstance(traders, dict) else {}
        for rows in trader_rows.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for key in ("manifest_path", "local_snapshot_path", "git_export_path"):
                    value = row.get(key)
                    if isinstance(value, str):
                        yield value
        return

    yield from _walk_strings(payload)


def _add_selector_market_env_binding_references(
    *,
    references: dict[str, list[dict[str, str]]],
    payload: object,
    source_path: str,
    project_root: Path,
) -> None:
    registry = payload if isinstance(payload, dict) else {}
    raw_current = registry.get("current")
    current = raw_current if isinstance(raw_current, dict) else {}
    raw_config = current.get("config")
    config = raw_config if isinstance(raw_config, dict) else {}
    raw_bindings = config.get("lgbm_ranker_market_env_model_version_ids")
    bindings = raw_bindings if isinstance(raw_bindings, dict) else {}
    for raw_version_id in bindings.values():
        version_id = str(raw_version_id or "").strip()
        if not version_id:
            continue
        _add_reference(
            references,
            raw_path=f"models/registry/models/{version_id}.pkl",
            source_path=source_path,
            source_type="selector_market_env_binding",
            project_root=project_root,
        )
        facts_root = project_root / "runtime_data" / "market_env_daily_facts"
        for facts_path in facts_root.glob(f"market_env_daily_facts__*__{version_id}.csv"):
            _add_reference(
                references,
                raw_path=_safe_rel(facts_path, project_root),
                source_path=source_path,
                source_type="selector_market_env_binding",
                project_root=project_root,
            )


def _expand_current_reference_closure(
    *,
    project_root: Path,
    references: dict[str, list[dict[str, str]]],
) -> None:
    """Follow only paths reachable from current pointers, never historical roots."""
    pending = sorted(
        path
        for path in references
        if path.endswith(".json") and path.startswith(_CURRENT_CLOSURE_JSON_PREFIXES)
    )
    visited: set[str] = set()
    while pending:
        rel_path = pending.pop()
        if rel_path in visited:
            continue
        visited.add(rel_path)
        payload = _read_json(project_root / rel_path)
        if payload is None:
            continue
        for raw in _walk_strings(payload):
            before = set(references)
            _add_reference(
                references,
                raw_path=raw,
                source_path=rel_path,
                source_type="current_reference_closure",
                project_root=project_root,
            )
            pending.extend(
                candidate
                for candidate in set(references) - before
                if (
                    candidate.endswith(".json")
                    and candidate.startswith(_CURRENT_CLOSURE_JSON_PREFIXES)
                    and candidate not in visited
                )
            )


def _iter_frozen_rl_registry_manifest_paths(raw_path: object, *, project_root: Path) -> Iterator[str]:
    if not isinstance(raw_path, str) or not raw_path.strip():
        return
    try:
        registry_path = (project_root / _normalize_reference(raw_path, project_root=project_root)).resolve()
        registry_path.relative_to(project_root)
    except (OSError, RuntimeError, ValueError):
        return
    yield from _iter_rl_registry_manifest_paths(_read_json(registry_path))


def _iter_policy_raw_input_paths(
    request: dict[str, object], *, project_root: Path
) -> Iterator[str]:
    for key in ("account_snapshot_root", "snapshot_root"):
        raw_path = request.get(key)
        if isinstance(raw_path, str):
            yield raw_path

    for key in (
        "trader_rl_serving_registry_override_path",
        "incumbent_trader_rl_serving_registry_override_path",
    ):
        yield from _iter_frozen_rl_registry_manifest_paths(request.get(key), project_root=project_root)

    bound_market_env = request.get("bound_market_env")
    if not isinstance(bound_market_env, dict):
        return
    facts_paths: set[str] = set()
    for side in ("incumbent", "challenger"):
        seats = bound_market_env.get(side)
        if not isinstance(seats, dict):
            continue
        for seat in TRADER_TYPES:
            binding = seats.get(seat)
            if not isinstance(binding, dict):
                continue
            symbol = binding.get("index_symbol")
            version = binding.get("model_version_id")
            if not all(
                isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value)
                for value in (symbol, version)
            ):
                continue
            facts_paths.add(f"runtime_data/market_env_daily_facts/market_env_daily_facts__{symbol}__{version}.csv")
    yield from sorted(facts_paths)


def _collect_manifest_references(project_root: Path) -> dict[str, list[dict[str, str]]]:
    references: dict[str, list[dict[str, str]]] = defaultdict(list)
    paths: set[Path] = set()
    for rel_root in REFERENCE_JSON_ROOTS:
        root = project_root / rel_root
        if not root.exists():
            continue
        paths.update(root.rglob("*.json"))
    paths.update(
        project_root / rel_path
        for rel_path in REFERENCE_JSON_FILES
        if (project_root / rel_path).is_file()
    )
    for run_pattern in (
        "runtime_data/training_runs/*",
        "runtime_data/research/rl_training_batches/*/*/training_runs/*",
    ):
        paths.update(project_root.glob(f"{run_pattern}/policy_raw_compare/**/policy_raw_compare_request.json"))
    for path in sorted(paths, key=lambda item: item.as_posix()):
        payload = _read_json(path)
        if payload is None:
            continue
        source_path = _safe_rel(path, project_root)
        if path.name == "policy_raw_compare_request.json" and isinstance(payload, dict):
            owning_run = source_path.split("/policy_raw_compare/", 1)[0]
            for raw_path in _iter_policy_raw_input_paths(payload, project_root=project_root):
                rel = _normalize_reference(raw_path, project_root=project_root)
                # Run-local inputs share the owning run's lifecycle.
                if rel == owning_run or rel.startswith(f"{owning_run}/"):
                    continue
                _add_reference(
                    references,
                    raw_path=rel,
                    source_path=source_path,
                    source_type="policy_raw_compare_request",
                    project_root=project_root,
                )
            continue
        for raw in _walk_reference_strings(payload):
            _add_reference(
                references,
                raw_path=raw,
                source_path=source_path,
                source_type="manifest_or_history",
                project_root=project_root,
            )
        if source_path in {
            "runtime_data/market_env_training_history.json",
            "runtime_data/sector_env_training_history.json",
        }:
            rows = payload if isinstance(payload, list) else []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if source_path == "runtime_data/market_env_training_history.json":
                    for key in ("model_path", "run_dir", "manifest_path"):
                        raw_path = row.get(key)
                        if isinstance(raw_path, str):
                            _add_reference(
                                references,
                                raw_path=raw_path,
                                source_path=source_path,
                                source_type="manifest_or_history",
                                project_root=project_root,
                            )
                model_version_id = str(row.get("model_version_id") or "").strip()
                if source_path == "runtime_data/sector_env_training_history.json" and model_version_id:
                    _add_reference(
                        references,
                        raw_path=f"runtime_data/sector_env_training_runs/{model_version_id}",
                        source_path=source_path,
                        source_type="manifest_or_history",
                        project_root=project_root,
                    )
    return references


def _prequential_evidence_paths_for_research_job(payload: object) -> set[str]:
    if not isinstance(payload, dict):
        return set()
    task = payload.get("task")
    if not isinstance(task, dict) or task.get("task_type") != "lgbm_weekly_training":
        return set()
    metadata = task.get("metadata")
    if not isinstance(metadata, dict) or metadata.get("research_only_oos") is not True:
        return set()
    run_id = metadata.get("research_run_id")
    traders = metadata.get("trader_types")
    lookaheads = metadata.get("label_lookahead_by_trader")
    if not isinstance(run_id, str) or not run_id.strip():
        return set()
    if not isinstance(traders, list) or not isinstance(lookaheads, dict):
        return set()

    stem = f"runtime_data/stock_selector_prequential_oos/{run_id.strip()}__prequential_oos"
    paths = {stem}
    for trader in traders:
        if not isinstance(trader, str):
            continue
        try:
            days = int(str(lookaheads.get(trader) or ""))
        except ValueError:
            continue
        if days > 0:
            paths.add(f"{stem}__lookahead_{days}d")
    return paths


def _collect_training_manifest_candidate_references(
    *,
    project_root: Path,
    candidate_paths: set[str],
) -> dict[str, list[dict[str, str]]]:
    """Reverse-check cleanup candidates against manifests, reports, snapshots and jobs."""
    references: dict[str, list[dict[str, str]]] = defaultdict(list)
    normalized_candidates = {path.rstrip("/") for path in candidate_paths if path.strip()}
    if not normalized_candidates:
        return references
    prequential_candidates = {
        path for path in normalized_candidates if path.startswith("runtime_data/stock_selector_prequential_oos/")
    }
    rl_candidates = {path for path in normalized_candidates if path.startswith("runtime_data/training_runs/")}
    pattern = re.compile(
        "|".join(
            re.escape(path)
            for path in sorted(normalized_candidates, key=len, reverse=True)
        )
    )
    source_patterns = (
        ("runtime_data/training_runs/*/manifest.json", "training_manifest_candidate_reference"),
        ("runtime_data/market_env_training_runs/*/manifest.json", "training_manifest_candidate_reference"),
        ("runtime_data/sector_env_training_runs/*/manifest.json", "training_manifest_candidate_reference"),
        (
            "runtime_data/research/rl_training_batches/*/*/training_runs/*/manifest.json",
            "training_manifest_candidate_reference",
        ),
        ("runtime_data/production_aligned_replay_history__*/**/*.json", "replay_report_candidate_reference"),
        (
            "runtime_data/research/**/snapshots/**/*_stock_selection_by_trader.json",
            "research_selector_snapshot_reference",
        ),
        (
            "runtime_data/research/selector_short_confirmation_*/**/*.json",
            "legacy_research_manifest_reference",
        ),
        ("runtime_data/research_runner/jobs/*.json", "research_job_candidate_reference"),
    )
    source_paths = {
        path: source_type
        for glob_pattern, source_type in source_patterns
        for path in project_root.glob(glob_pattern)
    }
    for manifest_path, source_type in sorted(source_paths.items()):
        try:
            raw_text = manifest_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        matches = set(pattern.findall(raw_text.replace("\\\\", "/")))
        if rl_candidates and manifest_path.parent.parent.name == "training_runs" and '"frozen_incumbent_registry_path"' in raw_text:
            manifest = _read_json(manifest_path)
            metadata = manifest.get("metadata") if isinstance(manifest, dict) else None
            if isinstance(metadata, dict):
                owning_run = _safe_rel(manifest_path.parent, project_root)
                for raw in _iter_frozen_rl_registry_manifest_paths(
                    metadata.get("frozen_incumbent_registry_path"), project_root=project_root,
                ):
                    run_dir = _normalize_reference(raw, project_root=project_root).removesuffix("/manifest.json")
                    if run_dir in rl_candidates and run_dir != owning_run:
                        matches.add(run_dir)
        if prequential_candidates and source_type == "research_job_candidate_reference":
            try:
                job = json.loads(raw_text)
            except ValueError:
                job = None
            matches.update(prequential_candidates & _prequential_evidence_paths_for_research_job(job))
        if not matches:
            continue
        source_path = _safe_rel(manifest_path, project_root)
        for matched in matches:
            if (
                source_type == "replay_report_candidate_reference"
                and source_path.startswith(f"{matched}/")
            ):
                continue
            references[matched].append(
                {
                    "source_path": source_path,
                    "source_type": source_type,
                }
            )
    return references


def _collect_running_prequential_checkpoint_references(
    project_root: Path,
) -> dict[str, list[dict[str, str]]]:
    """Keep run-local running OOS checkpoints out of cleanup candidates."""
    references: dict[str, list[dict[str, str]]] = defaultdict(list)
    root = project_root / "runtime_data" / "stock_selector_prequential_oos"
    if not root.is_dir():
        return references
    for evidence_root in sorted(path for path in root.iterdir() if path.is_dir()):
        for checkpoint in sorted(evidence_root.glob("run_state__snapshot_*.json")):
            payload = _read_json(checkpoint)
            if not isinstance(payload, dict) or str(payload.get("status") or "").lower() != "running":
                continue
            relative_root = _safe_rel(evidence_root, project_root)
            references[relative_root].append(
                {
                    "source_path": _safe_rel(checkpoint, project_root),
                    "source_type": "running_prequential_checkpoint",
                }
            )
            break
    return references


def _list_family_assets(project_root: Path, family: str, spec: dict[str, Any]) -> list[Path]:
    assets: list[Path] = []
    for root_text in spec.get("roots", ()):
        root = project_root / str(root_text)
        if not root.exists():
            continue
        if str(spec.get("kind")) == "directory":
            assets.extend(path for path in root.iterdir() if path.is_dir())
        else:
            for pattern in spec.get("patterns", ("*",)):
                assets.extend(path for path in root.rglob(str(pattern)) if path.is_file())
    for root_glob in spec.get("root_globs", ()):
        assets.extend(path for path in project_root.glob(str(root_glob)) if path.is_dir())
    return sorted(set(assets), key=lambda p: p.as_posix())


def _infer_trader_type(path: Path) -> str:
    text = path.as_posix().lower()
    for trader in TRADER_TYPES:
        name = path.name.lower()
        if (
            name.startswith(f"{trader}__")
            or name.startswith(f"rl_{trader}_")
            or f"/{trader}/" in text
        ):
            return trader
    return ""


def _recent_assets_by_family(assets: list[Path], *, keep: int) -> set[str]:
    grouped: dict[str, list[Path]] = defaultdict(list)
    for path in assets:
        grouped[_infer_trader_type(path) or "_all"].append(path)
    selected: set[str] = set()
    for rows in grouped.values():
        ordered = sorted(rows, key=lambda p: p.stat().st_mtime, reverse=True)
        for path in ordered[: max(0, int(keep))]:
            selected.add(path.as_posix())
    return selected


def _classify_asset(
    *,
    rel_path: str,
    path: Path,
    family: str,
    current_asset_refs: list[dict[str, str]],
    historical_asset_refs: list[dict[str, str]],
    recent_paths: set[str],
) -> tuple[str, list[str], list[dict[str, str]]]:
    refs: list[dict[str, str]] = []
    reasons: list[str] = []
    if current_asset_refs:
        refs.extend(current_asset_refs)
        reasons.append("current_pointer_reference")
        if "shadow" in family:
            return "current_shadow_reference", reasons, refs
        return "current_protected_reference", reasons, refs
    if historical_asset_refs:
        refs.extend(historical_asset_refs)
        reasons.append("manifest_or_history_reference")
        return "historical_reference_rebuildable", reasons, refs
    if path.as_posix() in recent_paths:
        reasons.append("recent_keep_window")
        return "recent_candidate", reasons, refs
    reasons.append("no_registry_or_manifest_reference_found")
    return "unreferenced_cleanup_candidate", reasons, refs


def _reference_rows_by_asset(
    *, asset_paths: set[str], references: dict[str, list[dict[str, str]]]
) -> dict[str, list[dict[str, str]]]:
    rows_by_asset: dict[str, list[dict[str, str]]] = {path: [] for path in asset_paths}
    for referenced_path, rows in references.items():
        parent = referenced_path.rstrip("/")
        while parent:
            if parent in rows_by_asset:
                rows_by_asset[parent].extend(rows)
            separator = parent.rfind("/")
            if separator < 0:
                break
            parent = parent[:separator]
    return rows_by_asset


def build_index(project_root: Path) -> dict[str, Any]:
    project_root = project_root.resolve()
    current_refs = _collect_current_references(project_root)
    manifest_refs = _collect_manifest_references(project_root)
    for referenced_path, pointer_rows in _collect_replay_pointer_references(project_root).items():
        manifest_refs[referenced_path].extend(pointer_rows)
    for referenced_path, checkpoint_rows in _collect_running_prequential_checkpoint_references(
        project_root
    ).items():
        manifest_refs[referenced_path].extend(checkpoint_rows)
    assets_by_family: dict[str, list[Path]] = {
        family: _list_family_assets(project_root, family, spec)
        for family, spec in MODEL_FAMILIES.items()
    }
    relative_asset_paths = {
        _safe_rel(path, project_root)
        for assets in assets_by_family.values()
        for path in assets
    }
    current_asset_refs = _reference_rows_by_asset(
        asset_paths=relative_asset_paths,
        references=current_refs,
    )
    historical_asset_refs = _reference_rows_by_asset(
        asset_paths=relative_asset_paths,
        references=manifest_refs,
    )
    recent_by_family: dict[str, set[str]] = {
        family: _recent_assets_by_family(
            assets,
            keep=int(MODEL_FAMILIES[family].get("recent_keep") or 0),
        )
        for family, assets in assets_by_family.items()
    }
    cleanup_candidates = {
        _safe_rel(path, project_root)
        for family, assets in assets_by_family.items()
        for path in assets
        if not current_asset_refs[_safe_rel(path, project_root)]
        and not historical_asset_refs[_safe_rel(path, project_root)]
        and path.as_posix() not in recent_by_family[family]
    }
    training_manifest_refs = _collect_training_manifest_candidate_references(
        project_root=project_root,
        candidate_paths=cleanup_candidates,
    )
    for candidate_path, refs in training_manifest_refs.items():
        historical_asset_refs[candidate_path].extend(refs)
    families: dict[str, Any] = {}
    stats_by_status: dict[str, int] = defaultdict(int)

    for family, spec in MODEL_FAMILIES.items():
        assets = assets_by_family[family]
        recent = recent_by_family[family]
        asset_rows: list[dict[str, Any]] = []
        for asset_path in assets:
            rel = _safe_rel(asset_path, project_root)
            status, reasons, refs = _classify_asset(
                rel_path=rel,
                path=asset_path,
                family=family,
                current_asset_refs=current_asset_refs[rel],
                historical_asset_refs=historical_asset_refs[rel],
                recent_paths=recent,
            )
            stats_by_status[status] += 1
            stat = asset_path.stat()
            asset_rows.append(
                {
                    "path": rel,
                    "asset_kind": str(spec.get("kind")),
                    "trader_type": _infer_trader_type(asset_path),
                    "status": status,
                    "reasons": reasons,
                    "references": refs[:10],
                    "size_bytes": int(stat.st_size) if asset_path.is_file() else None,
                    "mtime_utc": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                    .isoformat()
                    .replace("+00:00", "Z"),
                }
            )
        families[family] = {
            "asset_count": len(asset_rows),
            "recent_keep_per_trader_or_family": int(spec.get("recent_keep") or 0),
            "assets": asset_rows,
        }

    return {
        "schema_version": 1,
        "generated_at_utc": _utc_now_iso(),
        "facts_only": True,
        "dry_run": True,
        "project_root": project_root.as_posix(),
        "reference_policy": {
            "current_protected_reference": "被当前 registry、latest 或冻结任务指针引用；禁止自动删除，正式/候选属性以引用来源和 manifest 为准。",
            "current_shadow_reference": "被当前 shadow metadata 引用，禁止自动删除；只能在对应 shadow 治理中裁剪。",
            "historical_reference_rebuildable": "仅被历史 manifest/history 引用；不是永久保留理由，确认可重建且无当前消费者后可清理。",
            "recent_candidate": "未发现引用但位于最近保留窗口内，建议暂留。",
            "unreferenced_cleanup_candidate": "未发现引用且不在最近保留窗口；只能进入后续 dry-run 删除候选。",
        },
        "stats_by_status": dict(sorted(stats_by_status.items())),
        "families": families,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a read-only model asset retention index.")
    parser.add_argument("--project-root", default=".", help="项目根目录，默认当前目录。")
    parser.add_argument("--output", default="", help="可选输出 JSON 文件；不传则只打印到 stdout。")
    args = parser.parse_args()

    payload = build_index(Path(args.project_root))
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if str(args.output or "").strip():
        out = Path(str(args.output))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
