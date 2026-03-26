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
from pathlib import Path
from typing import Any


def _fmt_eta(sec: Any) -> str:
    try:
        s = int(sec)
    except Exception:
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


def _safe_int(v: Any, default: int) -> int:
    try:
        return int(v)
    except Exception:
        return int(default)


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


def _render_one(obj: dict[str, Any]) -> str:
    status = obj.get("status")
    run_id = obj.get("run_id")
    tt = obj.get("trader_type")
    stage = obj.get("stage")
    overall = obj.get("overall") if isinstance(obj.get("overall"), dict) else {}
    stg = obj.get("stage_progress") if isinstance(obj.get("stage_progress"), dict) else {}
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


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--path", type=str, default="", help="explicit progress json path; empty=auto pick latest")
    p.add_argument("--run-id", type=str, default="", help="when --path is empty: pick latest progress containing this substring")
    p.add_argument("--watch", type=int, default=0, help="watch mode: poll every N seconds")
    args = p.parse_args()

    path = Path(str(args.path)) if str(args.path or "").strip() else (_auto_pick_path(str(args.run_id or "").strip()) or Path(""))
    if int(args.watch or 0) <= 0:
        if not path or not path.exists():
            print(f"未找到 RL 训练进度文件：{path}")
            return 2
        obj = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            print("进度文件不是 dict JSON")
            return 2
        print(_render_one(obj))
        return 0

    interval = max(1, int(args.watch))
    while True:
        if path and path.exists():
            try:
                obj = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(obj, dict):
                    print(_render_one(obj))
                else:
                    print("进度文件不是 dict JSON")
            except Exception as exc:
                print(f"读取进度文件失败：{exc}")
        else:
            print(f"未找到 RL 训练进度文件：{path}")
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
