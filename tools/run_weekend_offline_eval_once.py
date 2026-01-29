#!/usr/bin/env python3
"""
文件路径：tools/run_weekend_offline_eval_once.py
文件名：run_weekend_offline_eval_once.py
主要功能/职责：以“周末 scheduled 离线评估”同路径手动触发一次证据链生成，用于自检报告是否正常。

说明：
- 该脚本只调用调度器 handler（进程内），不会启动 APScheduler 常驻线程；
- 会写入 runtime_data/ 与 reports/（SSOT/产物），不应被提交到 git。
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def main() -> int:
    from share.types.business.data_types import DataUpdateTaskType
    from zinfra.base.audit import generate_trace_id
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateSchedulerConfig, DataUpdateTask, TaskPriority

    trace_id = generate_trace_id()
    task_id = f"manual_offline_eval_{uuid.uuid4().hex[:10]}"
    task = DataUpdateTask(
        task_id=task_id,
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={
            # Ensure it runs even if last window_end already exists.
            "force_rerun": True,
            # Tag as scheduled so weekly-only auto-apply paths run (paper_auto_evolution / paper_autogen_promotion).
            "schedule_job_id": "trading_plan_offline_eval",
        },
    )

    sched = DataUpdateScheduler(config=DataUpdateSchedulerConfig())

    ok = bool(sched._execute_trading_plan_offline_eval(task, trace_id))  # noqa: SLF001 (intentional debug entry)
    print(f"handler_ok={ok} trace_id={trace_id} task_id={task_id}")

    # Artifacts existence check (facts-only).
    paths = {
        "offline_eval": Path("runtime_data") / "trading_plan_offline_eval_last.json",
        "promotion_evidence": Path("runtime_data") / "promotion_evidence_last.json",
        "paper_auto_evolution": Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json",
        "paper_autogen_promotion": Path("runtime_data") / "paper_active" / "paper_autogen_promotion_last.json",
        "paper_trader_model_overrides": Path("runtime_data") / "paper_active" / "trader_model_overrides.json",
    }
    for k, p in paths.items():
        path_s = str(p).replace("\\", "/")
        print(f"artifact.{k}.exists={p.exists()} path={path_s}")
        if p.exists():
            obj = _safe_read_json(p) or {}
            # Keep output compact; show a few high-signal keys.
            if k == "offline_eval":
                print(
                    f"artifact.{k}.window_end={obj.get('window_end')} generated_at={obj.get('generated_at')} status={obj.get('status')}"
                )
            elif k == "promotion_evidence":
                rec = obj.get("recommendation") if isinstance(obj.get("recommendation"), dict) else {}
                ap = obj.get("autogen_preview_recommendation") if isinstance(obj.get("autogen_preview_recommendation"), dict) else {}
                print(
                    f"artifact.{k}.decision={rec.get('decision')} status={rec.get('status')}; autogen_preview_decision={ap.get('decision')} autogen_preview_status={ap.get('status')}"
                )
            else:
                print(f"artifact.{k}.decision={obj.get('decision')} status={obj.get('status')} reason={obj.get('reason')}")

    # Print the task metadata summary (may include nested diagnostics and paths).
    try:
        md = dict(task.metadata)
        keys = sorted(list(md.keys()))
        print("task.metadata.keys=" + ",".join(keys))
    except Exception:
        pass

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
