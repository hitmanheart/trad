#!/usr/bin/env python3
"""
文件路径：tools/run_distribution_t_track_adjustment_once.py
文件名：run_distribution_t_track_adjustment_once.py
文件职责：提供 `fix-yj-1 -> P3-M1` 的手动受控入口，
显式运行一次 `T轨` 盘前修订，并可按需刷新 `trading_plan_brief` 与 `daily_signals`。

说明：
- 该脚本不会启动 APScheduler 常驻线程；
- 独立回放使用隔离计划目录，正式计划通过 scheduler 受控入口处理；
- 会写入所选计划及结果目录，应为回放指定隔离输出路径。
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any, Literal

from zservices.jobs.data_update_scheduler import (
    DataUpdateScheduler,
    DataUpdateSchedulerConfig,
    DataUpdateTask,
    TaskPriority,
)
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType
from zservices.preflight.distribution_risk_shared_loader import normalize_iso_date
from zservices.preflight.distribution_t_track_plan_adjustment_service import (
    DEFAULT_PLAN_ROOT,
    generate_distribution_t_track_plan_adjustment,
)
from zservices.preflight.trading_plan_briefing_service import (
    generate_trading_plan_briefing_report,
)

DistributionTTrackUsageBoundary = Literal["research_only", "formal_candidate", "formal_active"]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="手动运行一次 T轨 盘前修订，并可选刷新 briefing / signals。"
    )
    parser.add_argument("--as-of-date", default="", help="计划日期，YYYY-MM-DD；若传 adjustment history 且省略，则自动取 history 内 as_of_date")
    parser.add_argument(
        "--adjustment-history-path",
        default="",
        help="显式指定某次 distribution_plan_adjustment_history 文件；传入后优先复用其中的冻结 fact 副本或原始 fact 路径",
    )
    parser.add_argument(
        "--usage-boundary",
        choices=["research_only", "formal_candidate", "formal_active"],
        default="research_only",
        help="回放的修订边界。formal_active 在隔离目录中复现 final 发布格式",
    )
    parser.add_argument(
        "--runtime-root",
        default="runtime_data",
        help="runtime 根目录（默认：runtime_data）",
    )
    parser.add_argument(
        "--plan-root",
        default=str(DEFAULT_PLAN_ROOT),
        help="隔离计划根目录，禁止使用正式 reports/trader_plans",
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="仓库根目录（默认：.）",
    )
    parser.add_argument(
        "--distribution-risk-fact-path",
        default="",
        help="显式指定本次复核使用的 distribution_risk_fact 历史文件路径；传入后优先于按日期自动解析",
    )
    parser.add_argument(
        "--refresh-brief",
        action="store_true",
        help="修订后立刻刷新 trading_plan_brief_last.json",
    )
    parser.add_argument(
        "--brief-output-root",
        default="runtime_data",
        help="brief 输出根目录（默认：runtime_data）",
    )
    parser.add_argument(
        "--refresh-signals",
        action="store_true",
        help="修订后立刻按当前 default 刷新 daily_signals",
    )
    parser.add_argument(
        "--signal-output-root",
        default="runtime_data/daily_signals",
        help="signals 输出目录（默认：runtime_data/daily_signals）",
    )
    return parser


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _usage_boundary(value: object) -> DistributionTTrackUsageBoundary:
    text = str(value or "research_only")
    if text == "formal_candidate":
        return "formal_candidate"
    if text == "formal_active":
        return "formal_active"
    return "research_only"


def _resolve_adjustment_history_path(*, repo_root: Path, raw_path: str) -> Path:
    candidate = Path(str(raw_path or "").strip())
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    return candidate


def _resolve_replay_inputs(
    *,
    repo_root: Path,
    runtime_root: Path,
    as_of_date: str,
    explicit_fact_path: str,
    adjustment_history_path: str,
) -> tuple[str, str, str]:
    history_raw = str(adjustment_history_path or "").strip()
    if not history_raw:
        return str(as_of_date or "").strip(), str(explicit_fact_path or "").strip(), ""

    history_path = _resolve_adjustment_history_path(repo_root=repo_root, raw_path=history_raw)
    payload = _read_json_dict(history_path)
    if not isinstance(payload, dict):
        raise ValueError(f"adjustment_history_not_found:{history_path.as_posix()}")

    history_as_of_date = str(payload.get("as_of_date") or "").strip()
    if str(as_of_date or "").strip() and history_as_of_date and str(as_of_date).strip() != history_as_of_date:
        raise ValueError(
            f"adjustment_history_as_of_date_mismatch:cli={str(as_of_date).strip()} history={history_as_of_date}"
        )

    resolved_as_of_date = str(as_of_date or "").strip() or history_as_of_date
    if not resolved_as_of_date:
        raise ValueError(f"adjustment_history_missing_as_of_date:{history_path.as_posix()}")

    if str(explicit_fact_path or "").strip():
        return resolved_as_of_date, str(explicit_fact_path or "").strip(), history_path.as_posix()

    input_artifacts = _as_dict(payload.get("input_artifacts"))
    input_sources = _as_dict(payload.get("input_sources"))
    snapshot_path = str(input_artifacts.get("distribution_risk_fact_snapshot") or "").strip()
    source_path = str(input_sources.get("distribution_risk_fact") or "").strip()
    resolved_fact_path = snapshot_path or source_path
    if not resolved_fact_path:
        raise ValueError(f"adjustment_history_missing_distribution_risk_fact_ref:{history_path.as_posix()}")

    resolved_fact_candidate = Path(resolved_fact_path)
    if not resolved_fact_candidate.is_absolute():
        if resolved_fact_candidate.parts and resolved_fact_candidate.parts[0] == runtime_root.name:
            resolved_fact_candidate = repo_root / resolved_fact_candidate
        else:
            resolved_fact_candidate = repo_root / resolved_fact_candidate
    if not resolved_fact_candidate.exists():
        raise ValueError(f"adjustment_history_fact_ref_missing:{resolved_fact_candidate.as_posix()}")

    return resolved_as_of_date, resolved_fact_path, history_path.as_posix()


def _run_signal_generation(
    *,
    as_of_date: str,
    plan_root: str,
    signal_output_root: str,
) -> tuple[bool, dict[str, Any]]:
    trace_id = f"manual_distribution_t_track_signal_{uuid.uuid4().hex[:10]}"
    task = DataUpdateTask(
        task_id=f"manual_distribution_t_track_signal_{uuid.uuid4().hex[:10]}",
        task_type=DataUpdateTaskType.SIGNAL_GENERATION,
        priority=TaskPriority.LOW,
        metadata={
            "workflow_id": "manual_distribution_t_track_adjustment",
            "as_of_date": str(as_of_date),
            "plan_output_root": str(plan_root),
            "output_path": str(signal_output_root),
            "primary_trader_type": "default",
        },
    )
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig())
    ok = bool(scheduler._execute_signal_generation(task, trace_id))  # noqa: SLF001
    meta = task.metadata.get("signal_generation")
    return ok, dict(meta) if isinstance(meta, dict) else {}


def _require_isolated_plan_output(plan_root: Path, repo_root: Path, as_of_date: str) -> None:
    plan_day = normalize_iso_date(as_of_date)
    output_root = plan_root.resolve()
    output_day = (plan_root / plan_day).resolve()
    for project_root in (Path.cwd(), Path(__file__).resolve().parents[1], repo_root):
        formal_root = (project_root / DEFAULT_PLAN_ROOT).resolve()
        formal_day = (formal_root / plan_day).resolve()
        if output_root.is_relative_to(formal_root) or output_day.is_relative_to(formal_root) or output_day == formal_day:
            raise ValueError("formal_plan_root_requires_scheduler: pass --plan-root with an isolated replay directory")


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    repo_root_path = Path(str(args.repo_root))
    runtime_root_path = Path(str(args.runtime_root))

    try:
        resolved_as_of_date, resolved_fact_path, resolved_adjustment_history_path = _resolve_replay_inputs(
            repo_root=repo_root_path,
            runtime_root=runtime_root_path,
            as_of_date=str(args.as_of_date or ""),
            explicit_fact_path=str(args.distribution_risk_fact_path or ""),
            adjustment_history_path=str(args.adjustment_history_path or ""),
        )
        _require_isolated_plan_output(Path(str(args.plan_root)), repo_root_path, resolved_as_of_date)
    except (OSError, RuntimeError, ValueError) as exc:
        print("distribution_t_track_adjustment_once error")
        print(str(exc))
        return 4

    payload = generate_distribution_t_track_plan_adjustment(
        as_of_date=resolved_as_of_date,
        runtime_root=str(args.runtime_root),
        plan_root=str(args.plan_root),
        repo_root=str(args.repo_root),
        distribution_risk_fact_path=resolved_fact_path,
        usage_boundary=_usage_boundary(args.usage_boundary),
        write=True,
    )
    adjustment = _as_dict(payload.get("distribution_plan_adjustment"))
    input_sources = _as_dict(payload.get("input_sources"))
    input_artifacts = _as_dict(payload.get("input_artifacts"))
    status = str(payload.get("status") or "")

    print("distribution_t_track_adjustment_once ok")
    print(f"as_of_date {resolved_as_of_date}")
    print(f"usage_boundary {args.usage_boundary}")
    print(f"adjustment_history_path {resolved_adjustment_history_path}")
    print(f"distribution_risk_fact_path {str(input_sources.get('distribution_risk_fact') or '')}")
    print(
        f"distribution_risk_fact_snapshot_path {str(input_artifacts.get('distribution_risk_fact_snapshot') or '')}"
    )
    print(f"status {status or 'unknown'}")
    print(f"adjustment_status {str(adjustment.get('adjustment_status') or '')}")
    print(f"baseline_plan_path {str(adjustment.get('baseline_plan_path') or '')}")
    print(f"final_plan_path {str(adjustment.get('final_plan_path') or '')}")
    print(
        "adopted_formal_plan_path "
        f"{str(adjustment.get('adopted_formal_plan_path') or adjustment.get('default_plan_path_after_apply') or '')}"
    )

    if bool(args.refresh_brief):
        brief = generate_trading_plan_briefing_report(
            as_of_date=resolved_as_of_date,
            write=True,
            plan_root=str(args.plan_root),
            output_root=str(args.brief_output_root),
        )
        print(f"brief_status {str(brief.get('status') or 'unknown')}")
        print(f"brief_output {Path(str(args.brief_output_root)) / 'trading_plan_brief_last.json'}")
    else:
        print("brief_status skipped")

    signal_ok = True
    if bool(args.refresh_signals):
        signal_ok, signal_meta = _run_signal_generation(
            as_of_date=resolved_as_of_date,
            plan_root=str(args.plan_root),
            signal_output_root=str(args.signal_output_root),
        )
        print(f"signal_generation_ok {signal_ok}")
        print(f"signal_generation_reason {str(signal_meta.get('reason') or '')}")
        print(f"signal_output {str(signal_meta.get('output_path') or '')}")
    else:
        print("signal_generation_ok skipped")

    if status in {"failed_closed_to_baseline", "baseline_plan_missing"}:
        return 2
    if not signal_ok:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
