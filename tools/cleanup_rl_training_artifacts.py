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
- 防脑裂：始终写出一份清理回执到 runtime_data/tmp/（包含保留/删除清单）。

注意：
- 本脚本只清理 RL 训练相关路径，不碰 autogen/backtest/weekly refresh 等其他产物。
"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BatchFile:
    path: Path
    mode: str
    mtime_utc: str
    run_ids: tuple[str, ...]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_utc_iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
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
        except Exception:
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
    def _onerror(func, p, exc_info):  # type: ignore[no-untyped-def]
        try:
            pp = Path(p)
            pp.chmod(0o666)
        except Exception:
            pass
        func(p)

    shutil.rmtree(path, onerror=_onerror)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime-dir", type=str, default="runtime_data")
    ap.add_argument("--keep-days", type=int, default=7)
    ap.add_argument("--keep-last-formal", type=int, default=3)
    ap.add_argument("--keep-last-smoke", type=int, default=3)
    ap.add_argument("--apply", action="store_true", help="实际执行删除（默认 dry-run）")
    args = ap.parse_args()

    runtime_dir = Path(args.runtime_dir)
    tmp_dir = runtime_dir / "tmp"
    runs_dir = runtime_dir / "training_runs"
    batch_dir = tmp_dir / "rl_training_batch"

    batch_last_path = tmp_dir / "rl_training_batch_last.json"
    homogeneity_last_path = tmp_dir / "rl_training_homogeneity_last.json"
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

    keep_run_ids: set[str] = set()

    # Keep run_ids referenced by kept batch files
    for b in batches:
        if b.path in keep_batch_paths:
            keep_run_ids.update(b.run_ids)

    # Keep run_ids referenced by the stable pointer (if present)
    last_obj = _read_json(batch_last_path) or {}
    for rid in _extract_run_ids_from_batch_obj(last_obj):
        keep_run_ids.add(rid)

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
    homo_dir = tmp_dir / "rl_training_homogeneity"
    keep_homo_specific: set[Path] = set()
    homo_last_obj = _read_json(homogeneity_last_path) or {}
    batch_id = homo_last_obj.get("batch_id")
    if isinstance(batch_id, str) and batch_id:
        keep_homo_specific.add(homo_dir / f"{batch_id}.json")
    if homo_dir.exists():
        for p in sorted(homo_dir.glob("*.json")):
            st = p.stat()
            p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            if p in keep_homo_specific or p_mtime >= cutoff:
                kept_homogeneity_files.append(str(p.as_posix()))
            else:
                delete_homogeneity_files.append(str(p.as_posix()))

    # Handoff markdown files: keep by days; plus keep stable pointer + kept batch ids.
    kept_handoff_files: list[str] = []
    delete_handoff_files: list[str] = []
    keep_handoff_specific: set[Path] = set()
    keep_handoff_specific.add(handoff_last_path)
    for b in batches:
        if b.path in keep_batch_paths:
            keep_handoff_specific.add(handoff_dir / f"{b.path.stem}.md")
    if handoff_dir.exists():
        for p in sorted(handoff_dir.glob("*.md")):
            st = p.stat()
            p_mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
            if p in keep_handoff_specific or p_mtime >= cutoff:
                kept_handoff_files.append(str(p.as_posix()))
            else:
                delete_handoff_files.append(str(p.as_posix()))

    receipt = {
        "facts_only": True,
        "generated_at_utc": _utc_now().isoformat(),
        "apply": bool(args.apply),
        "rules": {
            "keep_days": int(args.keep_days),
            "keep_last_formal": int(args.keep_last_formal),
            "keep_last_smoke": int(args.keep_last_smoke),
        },
        "paths": {
            "runtime_dir": str(runtime_dir.as_posix()),
            "tmp_dir": str(tmp_dir.as_posix()),
            "batch_dir": str(batch_dir.as_posix()),
            "runs_dir": str(runs_dir.as_posix()),
        },
        "keep": {
            "batch_files": sorted({str(p.as_posix()) for p in keep_batch_paths if p.exists()}),
            "run_ids_from_batches": sorted(keep_run_ids),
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
        "stats": {
            "kept_run_dirs": len(kept_run_dirs),
            "delete_run_dirs": len(delete_run_dirs),
            "kept_tmp_files": len(kept_tmp_files),
            "delete_tmp_files": len(delete_tmp_files),
            "kept_homogeneity_files": len(kept_homogeneity_files),
            "delete_homogeneity_files": len(delete_homogeneity_files),
            "kept_handoff_files": len(kept_handoff_files),
            "delete_handoff_files": len(delete_handoff_files),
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
        except Exception:
            continue

    deleted_tmp_files: list[str] = []
    for s in delete_tmp_files:
        p = Path(s)
        try:
            if p.exists() and p.is_file():
                p.unlink()
                deleted_tmp_files.append(s)
        except Exception:
            continue

    deleted_homo_files: list[str] = []
    for s in delete_homogeneity_files:
        p = Path(s)
        try:
            if p.exists() and p.is_file():
                p.unlink()
                deleted_homo_files.append(s)
        except Exception:
            continue

    deleted_handoff_files: list[str] = []
    for s in delete_handoff_files:
        p = Path(s)
        try:
            if p.exists() and p.is_file():
                p.unlink()
                deleted_handoff_files.append(s)
        except Exception:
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
