#!/usr/bin/env python3
"""
文件路径：tools/run_weekend_offline_eval_once.py
文件名：run_weekend_offline_eval_once.py
主要功能/职责：以“周末 scheduled 离线评估”同路径手动触发一次证据链生成，用于自检报告是否正常。

说明：
- 该脚本通过正式组合根构造调度器后调用 handler（进程内），不会启动 APScheduler 常驻线程；
- 会写入 runtime_data/ 与 reports/（SSOT/产物），不应被提交到 git。
"""

from __future__ import annotations

import argparse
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
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--auto-ack-paper-auto-evolution",
        action="store_true",
        help="若 paper_auto_evolution 产物为 awaiting_manual_ack，则自动写入 ack 并再次触发一次 apply（仅 paper；不影响生产语义）。",
    )
    ap.add_argument(
        "--ack-note",
        default="ack by operator (weekend offline eval manual run)",
        help="写入 manual_review_ack.json 的备注（facts-only 审计信息）。",
    )
    ap.add_argument(
        "--include-equal-weight-diagnostic",
        action="store_true",
        help="人工显式启用同 universe 等权诊断参照；默认不跑等权基线。",
    )
    args = ap.parse_args()

    from bootstrap_app_services import build_data_update_scheduler
    from share.types.business.data_types import DataUpdateTaskType
    from zinfra.base.audit import generate_trace_id
    from zservices.jobs.data_update_scheduler import DataUpdateScheduler, DataUpdateTask, TaskPriority

    trace_id = generate_trace_id()
    task_id = f"manual_offline_eval_{uuid.uuid4().hex[:10]}"
    task = DataUpdateTask(
        task_id=task_id,
        task_type=DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
        priority=TaskPriority.LOW,
        metadata={
            # Ensure it runs even if last window_end already exists.
            "force_rerun": True,
            # Tag as scheduled so weekly-only auto-apply paths run.
            "schedule_job_id": "trading_plan_offline_eval",
            "include_equal_weight_diagnostic": bool(args.include_equal_weight_diagnostic),
        },
    )

    # 与常驻 scheduler 使用同一 DI 组合根，避免评估缺少日历或行情服务而写出空报告。
    sched = build_data_update_scheduler()
    if not isinstance(sched, DataUpdateScheduler):
        raise RuntimeError("data_update_scheduler_composition_root_invalid")

    ok = bool(sched._execute_trading_plan_offline_eval(task, trace_id))  # noqa: SLF001 (intentional debug entry)
    print(f"handler_ok={ok} trace_id={trace_id} task_id={task_id}")

    # Artifacts existence check (facts-only).
    paths = {
        "offline_eval": Path("runtime_data") / "trading_plan_offline_eval_last.json",
        "promotion_evidence": Path("runtime_data") / "promotion_evidence_last.json",
        "paper_auto_evolution": Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json",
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
                rec_obj = obj.get("recommendation")
                rec = rec_obj if isinstance(rec_obj, dict) else {}
                print(f"artifact.{k}.decision={rec.get('decision')} status={rec.get('status')}")
            else:
                print(f"artifact.{k}.decision={obj.get('decision')} status={obj.get('status')} reason={obj.get('reason')}")

    # Optional: auto-ack paper_auto_evolution and re-apply once (paper-only).
    if bool(args.auto_ack_paper_auto_evolution):
        try:
            from zservices.governance.manual_review_ack_service import acknowledge
            from zservices.trading.paper_auto_evolution_service import maybe_apply_paper_auto_evolution

            evo_p = paths.get("paper_auto_evolution")
            evo = _safe_read_json(evo_p) if isinstance(evo_p, Path) else None
            mr_obj = evo.get("manual_review") if isinstance(evo, dict) else None
            mr = mr_obj if isinstance(mr_obj, dict) else {}
            item_id = str(mr.get("item_id") or "").strip()
            acked = bool(mr.get("acked")) if mr else False
            decision_obj = evo.get("decision") if isinstance(evo, dict) else None
            decision = decision_obj if isinstance(decision_obj, dict) else {}
            reason = str(decision.get("reason") or "")

            if item_id and (not acked) and ("awaiting_manual_ack" in reason):
                ok_ack = bool(
                    acknowledge(
                        item_id=item_id,
                        note=str(args.ack_note or ""),
                        source="tools.run_weekend_offline_eval_once",
                    )
                )
                print(f"paper_auto_evolution.auto_ack.ok={ok_ack} item_id={item_id}")
                # Re-run apply (same window_end is allowed if last_dec.apply was False).
                ae2 = maybe_apply_paper_auto_evolution(write=True)
                print(f"paper_auto_evolution.reapply.status={ae2.get('status')} decision={ae2.get('decision')}")
            else:
                print(
                    "paper_auto_evolution.auto_ack.skip"
                    f" item_id={item_id!r} acked={acked} decision_reason={reason!r}"
                )
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
            print(f"paper_auto_evolution.auto_ack.error={exc!r}")

    # Print the task metadata summary (may include nested diagnostics and paths).
    try:
        md = dict(task.metadata)
        keys = sorted(list(md.keys()))
        print("task.metadata.keys=" + ",".join(keys))
    except (AttributeError, TypeError, ValueError):
        pass

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
