#!/usr/bin/env python3
"""
文件路径：tools/cleanup_rl_training_artifacts.py
文件名：cleanup_rl_training_artifacts.py
文件职责：
- 清理 RL 训练产物（runtime_data/training_runs + runtime_data/tmp 下相关批次文件），
  只保留“最近 N 天 + 最近 K 次 formal + 最近 K 次 smoke”，其余删除。

设计约束：
- facts-only：只做工程清理，不改变训练/交易语义。
- 安全优先：默认 dry-run；执行删除必须显式传 --apply。
- 窄执行：可用 --only-run-dirs 只删除已复核的 run 目录，不触碰 tmp 证据。
- 当前冠军保护：始终保护 trader_rl_incumbent_registry.json 引用的正式 run。
- 历史证据保护：始终保护 training_history.json 引用的 run，避免历史记录断链。
- tmp 证据保护：始终保护 active task / manual-compat 指针 / README-docs 点名的 RL batch、homogeneity、handoff 文件。
- progress / run_receipts 先只做 dry-run 分类，不在本脚本 apply 阶段删除。
- 普通训练回执窄复核：可用 --review-ordinary-run-receipts 单独列出普通 RL start/finish 候选，
  不混入 exception / reward_regression / batch receipt。
- 可选保留档位：`--retention-profile current_baseline_reset` 仅从当前冠军/当前批次起步，
  不再因为 training_history / docs / high_budget 额外保护旧链。
- 防脑裂：始终写出一份清理回执到 runtime_data/tmp/（包含保留/删除清单）。

注意：
- 本脚本只清理 RL 训练相关路径，不碰 autogen/backtest/weekly refresh 等其他产物。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import TracebackType
from typing import Any


@dataclass(frozen=True)
class BatchFile:
    path: Path
    mode: str
    mtime_utc: str
    run_ids: tuple[str, ...]


_RL_TMP_REF_PATTERN = re.compile(
    r"runtime_data/tmp/(?:"
    r"rl_training_batch/[A-Za-z0-9_.-]+\.json|"
    r"rl_training_homogeneity/[A-Za-z0-9_.-]+\.json|"
    r"rl_training_handoff/[A-Za-z0-9_.-]+\.md|"
    r"rl_training_batch_last\.json|"
    r"rl_training_homogeneity_last\.json|"
    r"rl_training_handoff/rl_training_handoff_last\.md"
    r")"
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_utc_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _extract_run_ids_from_batch_obj(obj: dict[str, Any]) -> list[str]:
    out: list[str] = []
    rb = obj.get("results_by_trader_type")
    if not isinstance(rb, dict):
        return out
    for _, v in rb.items():
        if not isinstance(v, dict):
            continue
        res = v.get("result")
        if not isinstance(res, dict):
            continue
        run_id = res.get("run_id")
        if isinstance(run_id, str) and run_id:
            out.append(run_id)
    return out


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


def _extract_training_run_id_from_reference(raw: str) -> str:
    text = str(raw or "").strip().replace("\\", "/")
    marker = "runtime_data/training_runs/"
    if marker not in text:
        match = re.search(r"(rl_(stable|trend|opportunistic|explorer)_\d{8}_\d{6}_\d+)", text)
        return match.group(1) if match else ""
    tail = text.split(marker, 1)[1].lstrip("/")
    return tail.split("/", 1)[0].strip()


def _load_incumbent_run_ids(*, registry_path: Path) -> set[str]:
    obj = _read_json(registry_path) or {}
    run_ids: set[str] = set()
    raw_incumbents = obj.get("incumbents")
    incumbents = raw_incumbents if isinstance(raw_incumbents, dict) else {}
    for node in incumbents.values():
        if not isinstance(node, dict):
            continue
        # 只保护当前 incumbent 节点自身的正式锚点；不把 promotion_decision 里的
        # 历史 incumbent/challenger 说明串继续扩成“当前必须保留”的 run。
        for key in ("manifest_path", "artifact_id", "rl_manifest_path"):
            raw_ref = node.get(key)
            if not isinstance(raw_ref, str):
                continue
            run_id = _extract_training_run_id_from_reference(raw_ref)
            if run_id:
                run_ids.add(run_id)
    return run_ids


def _resolve_retention_profile(profile: str) -> dict[str, bool]:
    normalized = str(profile or "").strip().lower() or "conservative"
    if normalized == "current_baseline_reset":
        return {
            "keep_training_history_refs": False,
            "keep_manual_compat_tmp_refs": False,
            "keep_docs_pinned_tmp_refs": False,
        }
    return {
        "keep_training_history_refs": True,
        "keep_manual_compat_tmp_refs": True,
        "keep_docs_pinned_tmp_refs": True,
    }


def _load_training_history_run_ids(*, history_path: Path) -> set[str]:
    try:
        obj = json.loads(history_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        obj = []
    run_ids: set[str] = set()
    for raw in _walk_strings(obj):
        run_id = _extract_training_run_id_from_reference(raw)
        if run_id:
            run_ids.add(run_id)
            continue
        if isinstance(raw, str) and raw.startswith("rl_"):
            extracted = _extract_training_run_id_from_reference(raw)
            if extracted:
                run_ids.add(extracted)
    return run_ids


def _resolve_project_reference_path(*, raw: str, runtime_dir: Path) -> Path | None:
    text = str(raw or "").strip().replace("\\", "/")
    if not text:
        return None
    marker = "runtime_data/"
    if marker in text:
        rel = text.split(marker, 1)[1].lstrip("/")
        candidate = f"runtime_data/{rel}"
        return runtime_dir / rel if _RL_TMP_REF_PATTERN.fullmatch(candidate) else None
    if text.startswith("tmp/"):
        candidate = f"runtime_data/{text}"
        return runtime_dir / text if _RL_TMP_REF_PATTERN.fullmatch(candidate) else None
    return None


def _extract_referenced_tmp_paths(*, obj: Any, runtime_dir: Path) -> set[Path]:
    out: set[Path] = set()
    for raw in _walk_strings(obj):
        path = _resolve_project_reference_path(raw=raw, runtime_dir=runtime_dir)
        if path is not None:
            out.add(path)
        out.update(_extract_tmp_paths_from_text(text=raw, runtime_dir=runtime_dir))
    return out


def _extract_tmp_paths_from_text(*, text: str, runtime_dir: Path) -> set[Path]:
    out: set[Path] = set()
    for match in _RL_TMP_REF_PATTERN.finditer(str(text or "")):
        resolved = _resolve_project_reference_path(raw=match.group(0), runtime_dir=runtime_dir)
        if resolved is not None:
            out.add(resolved)
    return out


def _load_active_task_tmp_paths(*, active_tasks_path: Path, runtime_dir: Path) -> set[Path]:
    obj = _read_json(active_tasks_path) or {}
    return _extract_referenced_tmp_paths(obj=obj, runtime_dir=runtime_dir)


def _load_manual_compat_tmp_paths(*, tmp_dir: Path, runtime_dir: Path) -> set[Path]:
    out: set[Path] = set()
    for path in (
        tmp_dir / "rl_manual_compat_training_last.json",
        tmp_dir / "rl_manual_compat_training_progress_last.json",
        tmp_dir / "rl_high_budget_training_last.json",
        tmp_dir / "rl_high_budget_training_progress_last.json",
    ):
        obj = _read_json(path) or {}
        out.update(_extract_referenced_tmp_paths(obj=obj, runtime_dir=runtime_dir))
    for report_dir in (
        tmp_dir / "rl_manual_compat_training",
        tmp_dir / "rl_high_budget_training",
    ):
        if report_dir.exists():
            for path in sorted(report_dir.glob("*.json")):
                obj = _read_json(path) or {}
                out.update(_extract_referenced_tmp_paths(obj=obj, runtime_dir=runtime_dir))
    return out


def _load_docs_pinned_tmp_paths(*, project_root: Path, runtime_dir: Path) -> set[Path]:
    out: set[Path] = set()
    candidates: list[Path] = []
    readme = project_root / "README.md"
    if readme.exists():
        candidates.append(readme)
    docs_dir = project_root / "docs"
    if docs_dir.exists():
        candidates.extend(sorted(p for p in docs_dir.rglob("*.md") if p.is_file()))

    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out.update(_extract_tmp_paths_from_text(text=text, runtime_dir=runtime_dir))
    return out


def _expand_tmp_paths_from_protected_files(*, paths: set[Path], runtime_dir: Path) -> set[Path]:
    out: set[Path] = set(paths)
    frontier = set(paths)
    seen: set[Path] = set()
    while frontier:
        path = frontier.pop()
        if path in seen:
            continue
        seen.add(path)
        if not path.exists() or not path.is_file():
            continue
        if path.suffix == ".json":
            obj = _read_json(path) or {}
            refs = _extract_referenced_tmp_paths(obj=obj, runtime_dir=runtime_dir)
        else:
            try:
                refs = _extract_tmp_paths_from_text(text=path.read_text(encoding="utf-8"), runtime_dir=runtime_dir)
            except (OSError, UnicodeDecodeError):
                refs = set()
        new_refs = refs - out
        out.update(new_refs)
        frontier.update(new_refs)
    return out


def _split_protected_tmp_paths(paths: set[Path], *, tmp_dir: Path) -> tuple[set[Path], set[Path], set[Path]]:
    batch_dir = tmp_dir / "rl_training_batch"
    homo_dir = tmp_dir / "rl_training_homogeneity"
    handoff_dir = tmp_dir / "rl_training_handoff"
    batch_paths = {p for p in paths if p.parent == batch_dir and p.suffix == ".json"}
    homo_paths = {p for p in paths if p.parent == homo_dir and p.suffix == ".json"}
    handoff_paths = {p for p in paths if p.parent == handoff_dir and p.suffix == ".md"}
    return batch_paths, homo_paths, handoff_paths


def _classify_runtime_only_files(
    *,
    files: list[Path],
    cutoff: datetime,
    protected_tokens: set[str],
) -> tuple[list[str], list[str]]:
    keep: list[str] = []
    cleanup_candidate: list[str] = []
    tokens = {str(t or "").strip() for t in protected_tokens if str(t or "").strip()}
    for path in sorted(files):
        if not path.exists() or not path.is_file():
            continue
        st = path.stat()
        p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
        name = path.name
        protected_by_name = any(token in name for token in tokens)
        protected_by_content = False
        if tokens and not protected_by_name:
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except (OSError, UnicodeDecodeError):
                text = ""
            content_tokens = {
                match.group(1)
                for match in re.finditer(r"(rl_(stable|trend|opportunistic|explorer)_\d{8}_\d{6}_\d+)", text)
            }
            content_tokens.update(p.stem for p in _extract_tmp_paths_from_text(text=text, runtime_dir=path.parents[2]))
            protected_by_content = bool(tokens & content_tokens)
        if p_mtime >= cutoff or protected_by_name or protected_by_content:
            keep.append(str(path.as_posix()))
        else:
            cleanup_candidate.append(str(path.as_posix()))
    return keep, cleanup_candidate


_ORDINARY_RL_RUN_RECEIPT_MARKERS = (
    "__rl_training_runtime__trader_rl_training__start__",
    "__rl_training_runtime__trader_rl_training__finish__",
)


def _is_ordinary_rl_training_run_receipt(path: Path) -> bool:
    return any(marker in path.name for marker in _ORDINARY_RL_RUN_RECEIPT_MARKERS)


def _split_ordinary_run_receipt_candidates(*, cleanup_candidates: list[str]) -> tuple[list[str], list[str]]:
    ordinary: list[str] = []
    deferred: list[str] = []
    for raw in cleanup_candidates:
        path = Path(raw)
        if _is_ordinary_rl_training_run_receipt(path):
            ordinary.append(raw)
        else:
            deferred.append(raw)
    return ordinary, deferred


def _file_contains_any_token(path: Path, tokens: set[str]) -> bool:
    if not tokens or not path.exists() or not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeDecodeError):
        return False
    return any(token in text for token in tokens)


def _load_batch_files(*, batch_dir: Path) -> list[BatchFile]:
    out: list[BatchFile] = []
    if not batch_dir.exists():
        return out
    for p in sorted(batch_dir.glob("*.json")):
        st = p.stat()
        obj = _read_json(p)
        mode = str(obj.get("mode") if isinstance(obj, dict) else "") or "unknown"
        run_ids = tuple(_extract_run_ids_from_batch_obj(obj or {}))
        out.append(
            BatchFile(
                path=p,
                mode=mode,
                mtime_utc=_to_utc_iso(st.st_mtime),
                run_ids=run_ids,
            )
        )
    return out


def _select_keep_batches(
    *,
    batches: list[BatchFile],
    keep_days: int,
    keep_last_formal: int,
    keep_last_smoke: int,
) -> set[Path]:
    keep: set[Path] = set()
    now = _utc_now()
    cutoff = now - timedelta(days=int(keep_days))

    # Keep within time window
    for b in batches:
        try:
            mtime = datetime.fromisoformat(b.mtime_utc)
        except (TypeError, ValueError):
            continue
        if mtime >= cutoff:
            keep.add(b.path)

    # Keep last K by mode (by file mtime)
    by_mode: dict[str, list[BatchFile]] = {}
    for b in batches:
        by_mode.setdefault(b.mode, []).append(b)

    for mode, k in (("formal", keep_last_formal), ("smoke", keep_last_smoke)):
        lst = sorted(by_mode.get(mode, []), key=lambda x: x.path.stat().st_mtime, reverse=True)
        for b in lst[: max(0, int(k))]:
            keep.add(b.path)

    # Always keep "running"/unfinished batch files inside last K rule; above already covers by mtime.
    return keep


def _safe_rmtree(path: Path) -> None:
    # Windows: make sure read-only files do not block deletion.
    def _onerror(
        func: Any,
        p: str,
        exc_info: tuple[type[BaseException], BaseException, TracebackType | None],
    ) -> None:
        try:
            pp = Path(p)
            pp.chmod(0o666)
        except OSError:
            pass
        func(p)

    shutil.rmtree(path, onerror=_onerror)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime-dir", type=str, default="runtime_data")
    ap.add_argument("--keep-days", type=int, default=7)
    ap.add_argument("--keep-last-formal", type=int, default=3)
    ap.add_argument("--keep-last-smoke", type=int, default=3)
    ap.add_argument(
        "--retention-profile",
        type=str,
        choices=("conservative", "current_baseline_reset"),
        default="conservative",
        help="conservative=保守保留历史链；current_baseline_reset=只从当前冠军/当前批次起步，不再因 training_history/docs/high_budget 额外保留旧链",
    )
    ap.add_argument("--apply", action="store_true", help="实际执行删除（默认 dry-run）")
    ap.add_argument("--only-run-dirs", action="store_true", help="apply 时只删除 run 目录，不删除 tmp/homogeneity/handoff 文件")
    ap.add_argument(
        "--review-ordinary-run-receipts",
        action="store_true",
        help="额外列出普通 RL start/finish run_receipt 窄候选；apply 仍不删除 run_receipts",
    )
    args = ap.parse_args()

    runtime_dir = Path(args.runtime_dir)
    project_root = runtime_dir.parent
    retention_profile = _resolve_retention_profile(str(args.retention_profile))
    tmp_dir = runtime_dir / "tmp"
    runs_dir = runtime_dir / "training_runs"
    batch_dir = tmp_dir / "rl_training_batch"
    incumbent_registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    training_history_path = runtime_dir / "training_history.json"
    active_tasks_path = tmp_dir / "active_training_tasks.json"

    batch_last_path = tmp_dir / "rl_training_batch_last.json"
    homogeneity_last_path = tmp_dir / "rl_training_homogeneity_last.json"
    homo_dir = tmp_dir / "rl_training_homogeneity"
    handoff_dir = tmp_dir / "rl_training_handoff"
    handoff_last_path = handoff_dir / "rl_training_handoff_last.md"

    batches = _load_batch_files(batch_dir=batch_dir)
    keep_batch_paths = _select_keep_batches(
        batches=batches,
        keep_days=int(args.keep_days),
        keep_last_formal=int(args.keep_last_formal),
        keep_last_smoke=int(args.keep_last_smoke),
    )
    keep_batch_paths.add(batch_last_path)
    keep_batch_paths.add(homogeneity_last_path)

    active_task_tmp_paths = _expand_tmp_paths_from_protected_files(
        paths=_load_active_task_tmp_paths(active_tasks_path=active_tasks_path, runtime_dir=runtime_dir),
        runtime_dir=runtime_dir,
    )
    manual_compat_tmp_paths = (
        _expand_tmp_paths_from_protected_files(
            paths=_load_manual_compat_tmp_paths(tmp_dir=tmp_dir, runtime_dir=runtime_dir),
            runtime_dir=runtime_dir,
        )
        if retention_profile["keep_manual_compat_tmp_refs"]
        else set()
    )
    docs_pinned_tmp_paths = (
        _expand_tmp_paths_from_protected_files(
            paths=_load_docs_pinned_tmp_paths(project_root=project_root, runtime_dir=runtime_dir),
            runtime_dir=runtime_dir,
        )
        if retention_profile["keep_docs_pinned_tmp_refs"]
        else set()
    )
    stable_pointer_tmp_paths = _expand_tmp_paths_from_protected_files(
        paths={batch_last_path, homogeneity_last_path, handoff_last_path},
        runtime_dir=runtime_dir,
    )
    protected_tmp_paths = active_task_tmp_paths | manual_compat_tmp_paths | docs_pinned_tmp_paths | stable_pointer_tmp_paths
    protected_batch_paths, protected_homo_paths, protected_handoff_paths = _split_protected_tmp_paths(
        protected_tmp_paths,
        tmp_dir=tmp_dir,
    )
    keep_batch_paths.update(protected_batch_paths)

    batch_keep_run_ids: set[str] = set()
    keep_run_ids: set[str] = set()

    # Keep run_ids referenced by kept batch files
    for b in batches:
        if b.path in keep_batch_paths:
            batch_keep_run_ids.update(b.run_ids)

    # Keep run_ids referenced by the stable pointer (if present)
    last_obj = _read_json(batch_last_path) or {}
    for rid in _extract_run_ids_from_batch_obj(last_obj):
        batch_keep_run_ids.add(rid)
    keep_run_ids.update(batch_keep_run_ids)

    # Keep formal RL incumbent runs even if they are old and no longer appear in
    # the latest batch receipt. These are the current serving/rollback anchors.
    incumbent_run_ids = _load_incumbent_run_ids(registry_path=incumbent_registry_path)
    keep_run_ids.update(incumbent_run_ids)
    training_history_run_ids = _load_training_history_run_ids(history_path=training_history_path)
    if retention_profile["keep_training_history_refs"]:
        keep_run_ids.update(training_history_run_ids)

    # Keep tmp evidence tied to retained run_ids so champion/history evidence
    # remains explainable even when the batch file itself is old.
    retained_run_id_batch_paths: set[Path] = set()
    for b in batches:
        if any(run_id in keep_run_ids for run_id in b.run_ids) or _file_contains_any_token(b.path, keep_run_ids):
            retained_run_id_batch_paths.add(b.path)
    keep_batch_paths.update(retained_run_id_batch_paths)

    retained_run_id_homo_paths = {homo_dir / f"{p.stem}.json" for p in retained_run_id_batch_paths}
    retained_run_id_handoff_paths = {handoff_dir / f"{p.stem}.md" for p in retained_run_id_batch_paths}

    # Keep by time window as an additional safety net
    now = _utc_now()
    cutoff = now - timedelta(days=int(args.keep_days))

    kept_run_dirs: list[str] = []
    delete_run_dirs: list[str] = []

    if runs_dir.exists():
        for d in sorted(runs_dir.iterdir()):
            if not d.is_dir():
                continue
            st = d.stat()
            d_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            if d.name in keep_run_ids or d_mtime >= cutoff:
                kept_run_dirs.append(str(d.as_posix()))
            else:
                delete_run_dirs.append(str(d.as_posix()))

    kept_tmp_files: list[str] = []
    delete_tmp_files: list[str] = []

    if tmp_dir.exists():
        # Keep/delete batch json files under tmp/rl_training_batch/
        if batch_dir.exists():
            for p in sorted(batch_dir.glob("*.json")):
                st = p.stat()
                p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
                if (p in keep_batch_paths) or (p_mtime >= cutoff):
                    kept_tmp_files.append(str(p.as_posix()))
                else:
                    delete_tmp_files.append(str(p.as_posix()))

        # Keep/delete other tmp rl_training_* pointers/receipts (do not touch unrelated tmp files)
        for p in sorted(tmp_dir.glob("rl_training_*.json")):
            st = p.stat()
            p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            if (p in keep_batch_paths) or (p_mtime >= cutoff):
                kept_tmp_files.append(str(p.as_posix()))
                continue
            delete_tmp_files.append(str(p.as_posix()))

    # Homogeneity detailed files: keep by days; plus keep the file matching homogeneity_last.batch_id if present
    kept_homogeneity_files: list[str] = []
    delete_homogeneity_files: list[str] = []
    keep_homo_specific: set[Path] = set()
    keep_homo_specific.update(protected_homo_paths)
    keep_homo_specific.update(retained_run_id_homo_paths)
    homo_last_obj = _read_json(homogeneity_last_path) or {}
    batch_id = homo_last_obj.get("batch_id")
    if isinstance(batch_id, str) and batch_id:
        keep_homo_specific.add(homo_dir / f"{batch_id}.json")
    if homo_dir.exists():
        for p in sorted(homo_dir.glob("*.json")):
            st = p.stat()
            p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            if p in keep_homo_specific or p_mtime >= cutoff or _file_contains_any_token(p, keep_run_ids):
                kept_homogeneity_files.append(str(p.as_posix()))
            else:
                delete_homogeneity_files.append(str(p.as_posix()))

    # Handoff markdown files: keep by days; plus keep stable pointer + kept batch ids.
    kept_handoff_files: list[str] = []
    delete_handoff_files: list[str] = []
    keep_handoff_specific: set[Path] = set()
    keep_handoff_specific.add(handoff_last_path)
    keep_handoff_specific.update(protected_handoff_paths)
    keep_handoff_specific.update(retained_run_id_handoff_paths)
    for b in batches:
        if b.path in keep_batch_paths:
            keep_handoff_specific.add(handoff_dir / f"{b.path.stem}.md")
    if handoff_dir.exists():
        for p in sorted(handoff_dir.glob("*.md")):
            st = p.stat()
            p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            if p in keep_handoff_specific or p_mtime >= cutoff or _file_contains_any_token(p, keep_run_ids):
                kept_handoff_files.append(str(p.as_posix()))
            else:
                delete_handoff_files.append(str(p.as_posix()))

    protected_tmp_tokens = {p.stem for p in protected_tmp_paths}
    protected_tmp_tokens.update({p.name for p in protected_tmp_paths})
    protected_tmp_tokens.update({p.stem for p in keep_batch_paths})
    protected_tmp_tokens.update({p.name for p in keep_batch_paths})
    protected_tmp_tokens.update(keep_run_ids)

    progress_dir = tmp_dir / "rl_training_progress"
    progress_files = list(progress_dir.glob("*.json")) if progress_dir.exists() else []
    kept_progress_files, candidate_progress_files = _classify_runtime_only_files(
        files=progress_files,
        cutoff=cutoff,
        protected_tokens=protected_tmp_tokens,
    )

    run_receipts_dir = tmp_dir / "run_receipts"
    run_receipt_files = (
        [p for p in run_receipts_dir.glob("*.json") if "rl_training" in p.name]
        if run_receipts_dir.exists()
        else []
    )
    kept_run_receipt_files, candidate_run_receipt_files = _classify_runtime_only_files(
        files=run_receipt_files,
        cutoff=cutoff,
        protected_tokens=protected_tmp_tokens,
    )
    ordinary_run_receipt_candidates: list[str] = []
    deferred_run_receipt_candidates: list[str] = []
    if args.review_ordinary_run_receipts:
        ordinary_run_receipt_candidates, deferred_run_receipt_candidates = _split_ordinary_run_receipt_candidates(
            cleanup_candidates=candidate_run_receipt_files,
        )

    receipt = {
        "facts_only": True,
        "generated_at_utc": _utc_now().isoformat(),
        "apply": bool(args.apply),
        "only_run_dirs": bool(args.only_run_dirs),
        "rules": {
            "keep_days": int(args.keep_days),
            "keep_last_formal": int(args.keep_last_formal),
            "keep_last_smoke": int(args.keep_last_smoke),
            "retention_profile": str(args.retention_profile),
            "keep_training_history_refs": bool(retention_profile["keep_training_history_refs"]),
            "keep_manual_compat_tmp_refs": bool(retention_profile["keep_manual_compat_tmp_refs"]),
            "keep_docs_pinned_tmp_refs": bool(retention_profile["keep_docs_pinned_tmp_refs"]),
            "review_ordinary_run_receipts": bool(args.review_ordinary_run_receipts),
        },
        "paths": {
            "runtime_dir": str(runtime_dir.as_posix()),
            "tmp_dir": str(tmp_dir.as_posix()),
            "batch_dir": str(batch_dir.as_posix()),
            "runs_dir": str(runs_dir.as_posix()),
            "incumbent_registry_path": str(incumbent_registry_path.as_posix()),
            "training_history_path": str(training_history_path.as_posix()),
            "active_tasks_path": str(active_tasks_path.as_posix()),
        },
        "keep": {
            "batch_files": sorted({str(p.as_posix()) for p in keep_batch_paths if p.exists()}),
            "batch_files_from_active_tasks": sorted({str(p.as_posix()) for p in protected_batch_paths & active_task_tmp_paths if p.exists()}),
            "batch_files_from_high_budget": sorted({str(p.as_posix()) for p in protected_batch_paths & manual_compat_tmp_paths if p.exists()}),
            "batch_files_from_manual_compat": sorted({str(p.as_posix()) for p in protected_batch_paths & manual_compat_tmp_paths if p.exists()}),
            "batch_files_from_docs": sorted({str(p.as_posix()) for p in protected_batch_paths & docs_pinned_tmp_paths if p.exists()}),
            "batch_files_from_stable_pointers": sorted({str(p.as_posix()) for p in protected_batch_paths & stable_pointer_tmp_paths if p.exists()}),
            "batch_files_from_retained_run_ids": sorted({str(p.as_posix()) for p in retained_run_id_batch_paths if p.exists()}),
            "homogeneity_files_from_active_tasks": sorted({str(p.as_posix()) for p in protected_homo_paths & active_task_tmp_paths if p.exists()}),
            "homogeneity_files_from_high_budget": sorted({str(p.as_posix()) for p in protected_homo_paths & manual_compat_tmp_paths if p.exists()}),
            "homogeneity_files_from_manual_compat": sorted({str(p.as_posix()) for p in protected_homo_paths & manual_compat_tmp_paths if p.exists()}),
            "homogeneity_files_from_docs": sorted({str(p.as_posix()) for p in protected_homo_paths & docs_pinned_tmp_paths if p.exists()}),
            "homogeneity_files_from_stable_pointers": sorted({str(p.as_posix()) for p in protected_homo_paths & stable_pointer_tmp_paths if p.exists()}),
            "homogeneity_files_from_retained_run_ids": sorted({str(p.as_posix()) for p in retained_run_id_homo_paths if p.exists()}),
            "handoff_files_from_active_tasks": sorted({str(p.as_posix()) for p in protected_handoff_paths & active_task_tmp_paths if p.exists()}),
            "handoff_files_from_high_budget": sorted({str(p.as_posix()) for p in protected_handoff_paths & manual_compat_tmp_paths if p.exists()}),
            "handoff_files_from_manual_compat": sorted({str(p.as_posix()) for p in protected_handoff_paths & manual_compat_tmp_paths if p.exists()}),
            "handoff_files_from_docs": sorted({str(p.as_posix()) for p in protected_handoff_paths & docs_pinned_tmp_paths if p.exists()}),
            "handoff_files_from_stable_pointers": sorted({str(p.as_posix()) for p in protected_handoff_paths & stable_pointer_tmp_paths if p.exists()}),
            "handoff_files_from_retained_run_ids": sorted({str(p.as_posix()) for p in retained_run_id_handoff_paths if p.exists()}),
            "run_ids_from_batches": sorted(batch_keep_run_ids),
            "run_ids_from_incumbent_registry": sorted(incumbent_run_ids),
            "run_ids_from_training_history": sorted(training_history_run_ids),
            "run_ids_kept": sorted(keep_run_ids),
            "run_dirs": kept_run_dirs,
            "tmp_files": kept_tmp_files,
            "homogeneity_files": kept_homogeneity_files,
            "handoff_files": kept_handoff_files,
        },
        "delete": {
            "run_dirs": delete_run_dirs,
            "tmp_files": delete_tmp_files,
            "homogeneity_files": delete_homogeneity_files,
            "handoff_files": delete_handoff_files,
        },
        "review": {
            "note": "progress_files/run_receipt_files are classified for manual review only; apply does not delete them.",
            "progress_files": {
                "keep": kept_progress_files,
                "cleanup_candidates": candidate_progress_files,
            },
            "run_receipt_files": {
                "keep": kept_run_receipt_files,
                "cleanup_candidates": candidate_run_receipt_files,
                "ordinary_training_start_finish_cleanup_candidates": ordinary_run_receipt_candidates,
                "deferred_cleanup_candidates": deferred_run_receipt_candidates,
                "ordinary_training_start_finish_allowed_markers": list(_ORDINARY_RL_RUN_RECEIPT_MARKERS),
            },
        },
        "stats": {
            "kept_run_dirs": len(kept_run_dirs),
            "delete_run_dirs": len(delete_run_dirs),
            "kept_tmp_files": len(kept_tmp_files),
            "delete_tmp_files": len(delete_tmp_files),
            "kept_homogeneity_files": len(kept_homogeneity_files),
            "delete_homogeneity_files": len(delete_homogeneity_files),
            "kept_handoff_files": len(kept_handoff_files),
            "delete_handoff_files": len(delete_handoff_files),
            "review_kept_progress_files": len(kept_progress_files),
            "review_cleanup_candidate_progress_files": len(candidate_progress_files),
            "review_kept_run_receipt_files": len(kept_run_receipt_files),
            "review_cleanup_candidate_run_receipt_files": len(candidate_run_receipt_files),
            "review_ordinary_run_receipt_cleanup_candidates": len(ordinary_run_receipt_candidates),
            "review_deferred_run_receipt_cleanup_candidates": len(deferred_run_receipt_candidates),
        },
    }

    receipts_dir = tmp_dir
    receipts_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = receipts_dir / f"cleanup_rl_training_artifacts_{now.strftime('%Y%m%d_%H%M%S')}_{'apply' if args.apply else 'dryrun'}.json"
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    if not args.apply:
        print(json.dumps({"status": "dry_run", "receipt_path": str(receipt_path.as_posix()), "stats": receipt["stats"]}, ensure_ascii=False, indent=2))
        return 0

    # Apply deletions (best-effort): delete directories first, then files.
    deleted_run_dirs: list[str] = []
    for s in delete_run_dirs:
        p = Path(s)
        try:
            if p.exists() and p.is_dir():
                _safe_rmtree(p)
                deleted_run_dirs.append(s)
        except OSError:
            continue

    deleted_tmp_files: list[str] = []
    if not args.only_run_dirs:
        for s in delete_tmp_files:
            p = Path(s)
            try:
                if p.exists() and p.is_file():
                    p.unlink()
                    deleted_tmp_files.append(s)
            except OSError:
                continue

    deleted_homo_files: list[str] = []
    if not args.only_run_dirs:
        for s in delete_homogeneity_files:
            p = Path(s)
            try:
                if p.exists() and p.is_file():
                    p.unlink()
                    deleted_homo_files.append(s)
            except OSError:
                continue

    deleted_handoff_files: list[str] = []
    if not args.only_run_dirs:
        for s in delete_handoff_files:
            p = Path(s)
            try:
                if p.exists() and p.is_file():
                    p.unlink()
                    deleted_handoff_files.append(s)
            except OSError:
                continue

    # Update receipt with applied deletions (overwrite)
    receipt["applied_delete"] = {
        "run_dirs": deleted_run_dirs,
        "tmp_files": deleted_tmp_files,
        "homogeneity_files": deleted_homo_files,
        "handoff_files": deleted_handoff_files,
    }
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "applied",
                "receipt_path": str(receipt_path.as_posix()),
                "deleted": {
                    "run_dirs": len(deleted_run_dirs),
                    "tmp_files": len(deleted_tmp_files),
                    "homogeneity_files": len(deleted_homo_files),
                    "handoff_files": len(deleted_handoff_files),
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
