#!/usr/bin/env python3
"""
文件路径：tools/show_rl_training_progress.py
文件名：show_rl_training_progress.py
文件职责：
- 读取 RL 训练的运行期进度文件，用“人话”打印关键进展：
  - 当前阶段（stage1/stage2/eval）、总体进度、阶段 ETA（预计剩余时间）、manifest 路径。

设计约束：
- facts-only：只读文件，不触网，不改业务 SSOT（唯一真源）。
- 进度文件是 runtime-only（可删可重建），用于避免“长跑看不到进展、误判卡住”。

进度文件约定：
- `runtime_data/tmp/rl_training_progress/<run_id>.json`
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Mapping
from pathlib import Path

from zservices.training.training_activity_runtime import list_active_training_tasks

JsonDict = dict[str, object]
JsonMapping = Mapping[str, object]

_TERMINAL_STATUSES = {"finished", "failed", "blocked", "success", "completed"}


def _fmt_eta(sec: object) -> str:
    if not isinstance(sec, (str, bytes, bytearray, int, float)):
        return "未知"
    try:
        s = int(sec)
    except (TypeError, ValueError, OverflowError):
        return "未知"
    if s < 0:
        return "未知"
    if s == 0:
        return "0s"
    m, r = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}h{m}m"
    return f"{m}m{r}s"


def _safe_int(v: object, default: int) -> int:
    if not isinstance(v, (str, bytes, bytearray, int, float)):
        return default
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def _dict_or_empty(value: object) -> JsonMapping:
    return value if isinstance(value, dict) else {}


def _str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(x).strip() for x in value if str(x).strip()]


def _auto_pick_path(run_id_contains: str) -> Path | None:
    d = Path("runtime_data/tmp/rl_training_progress")
    if not d.exists():
        return None
    cands = [p for p in d.glob("*.json") if p.is_file()]
    if run_id_contains:
        cands = [p for p in cands if run_id_contains in p.name]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def _list_active_rl_training_tasks() -> list[JsonDict]:
    try:
        rows = list_active_training_tasks()
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return []
    out: list[JsonDict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        job_key = str(row.get("job_key") or "").strip().lower()
        status = str(row.get("status") or "").strip().lower()
        if not job_key.startswith("rl_"):
            continue
        if status != "running":
            continue
        out.append(dict(row))
    return out


def _render_active_jobs(active_rows: list[JsonDict]) -> str:
    parts: list[str] = []
    for row in active_rows:
        job_key = str(row.get("job_key") or "").strip()
        targets = _str_list(row.get("targets"))
        active_traders = _str_list(row.get("active_traders"))
        fields = [f"job={job_key}"]
        if targets:
            fields.append(f"targets={','.join(targets)}")
        if active_traders:
            fields.append(f"active={','.join(active_traders)}")
        parts.append("|".join(fields))
    return "; ".join(parts) if parts else "-"


def _render_runtime_fact_prefix(*, obj: JsonMapping, path: Path) -> str:
    active_rows = _list_active_rl_training_tasks()
    progress_path = str(path.as_posix())
    status = str(obj.get("status") or "").strip().lower()
    if active_rows:
        return (
            "事实判断=当前存在活跃RL训练 "
            f"active_jobs={_render_active_jobs(active_rows)} "
            f"progress_path={progress_path}"
        )
    if status in _TERMINAL_STATUSES:
        return f"事实判断=当前无活跃RL训练 以下为最近一次历史进度 progress_path={progress_path}"
    if status == "running":
        return f"事实判断=当前无活跃RL训练 该progress文件疑似历史残留 progress_path={progress_path}"
    return f"事实判断=当前无活跃RL训练 progress_path={progress_path}"


def _render_one(obj: JsonMapping) -> str:
    status = obj.get("status")
    run_id = obj.get("run_id")
    tt = obj.get("trader_type")
    stage = obj.get("stage")
    overall = _dict_or_empty(obj.get("overall"))
    stg = _dict_or_empty(obj.get("stage_progress"))
    manifest = obj.get("manifest_path")

    done = _safe_int(overall.get("timesteps_done"), 0)
    total = _safe_int(overall.get("timesteps_total"), 0)
    pct = overall.get("percent")
    eta = stg.get("eta_sec")

    pct_s = f"{float(pct):.2f}%" if isinstance(pct, (int, float)) else "未知"
    if total > 0:
        pct_s = f"{(done / total * 100.0):.2f}%"

    stage_done = _safe_int(stg.get("timesteps_done"), 0)
    stage_total = _safe_int(stg.get("timesteps_total"), 0)
    stage_pct = stg.get("percent")
    stage_pct_s = f"{float(stage_pct):.2f}%" if isinstance(stage_pct, (int, float)) else "未知"
    if stage_total > 0:
        stage_pct_s = f"{(stage_done / stage_total * 100.0):.2f}%"

    return (
        f"status={status} run_id={run_id} trader={tt} stage={stage} "
        f"overall={done}/{total} ({pct_s}) "
        f"stage_progress={stage_done}/{stage_total} ({stage_pct_s}) "
        f"eta_stage={_fmt_eta(eta)} manifest={manifest}"
    )


def _render_with_runtime_context(*, obj: JsonMapping, path: Path) -> str:
    return f"{_render_runtime_fact_prefix(obj=obj, path=path)} {_render_one(obj)}"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--path", type=str, default="", help="explicit progress json path; empty=auto pick latest")
    p.add_argument("--run-id", type=str, default="", help="when --path is empty: pick latest progress containing this substring")
    p.add_argument("--watch", type=int, default=0, help="watch mode: poll every N seconds")
    args = p.parse_args()

    path: Path | None = (
        Path(str(args.path))
        if str(args.path or "").strip()
        else _auto_pick_path(str(args.run_id or "").strip())
    )
    if int(args.watch or 0) <= 0:
        if path is None:
            print("未找到 RL 训练进度文件：自动搜索无结果")
            return 2
        if not path.exists():
            print(f"未找到 RL 训练进度文件：{path}")
            return 2
        if not path.is_file():
            print(f"RL 训练进度路径不是文件：{path}")
            return 2
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"读取进度文件失败：{exc}")
            return 2
        if not isinstance(obj, dict):
            print("进度文件不是 dict JSON")
            return 2
        print(_render_with_runtime_context(obj=obj, path=path))
        return 0

    interval = max(1, int(args.watch))
    while True:
        if path is not None and path.exists() and path.is_file():
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    print(_render_with_runtime_context(obj=obj, path=path))
                else:
                    print("进度文件不是 dict JSON")
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                print(f"读取进度文件失败：{exc}")
        elif path is None:
            print("未找到 RL 训练进度文件：自动搜索无结果")
        elif not path.exists():
            print(f"未找到 RL 训练进度文件：{path}")
        else:
            print(f"RL 训练进度路径不是文件：{path}")
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
