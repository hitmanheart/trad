#!/usr/bin/env python3
"""
文件路径：tools/run_light_formal_vs_raw_compare_standard.py
文件名：run_light_formal_vs_raw_compare_standard.py
文件职责：提供 light formal vs raw 两路长窗对比的标准化入口，统一目录、参数与归因摘要产物。
"""

from __future__ import annotations

import argparse
import os
import json
from pathlib import Path
from typing import Any


def _get_attribution_builder():
    from tools.diagnostics.build_light_formal_vs_raw_compare_attribution import (
        generate_light_formal_vs_raw_compare_attribution,
    )

    return generate_light_formal_vs_raw_compare_attribution


def _get_compare_main():
    from tools.run_raw_intent_vs_formal_long_window_compare import main as run_compare_main

    return run_compare_main


def _get_current_incumbents_helpers():
    from zservices.trading.production_aligned_replay_service import (
        _build_current_incumbents_snapshot,
        _validate_current_incumbents,
    )

    return _build_current_incumbents_snapshot, _validate_current_incumbents


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _split_trader_types(raw: str) -> list[str]:
    values = [str(item).strip() for item in str(raw or "").split(",") if str(item).strip()]
    return values or ["default", "stable", "trend", "opportunistic", "explorer"]


def _materialize_auto_bootstrap_current_incumbents_source(
    *,
    sandbox_root: Path,
    trader_types: list[str],
) -> Path:
    build_snapshot, validate_snapshot = _get_current_incumbents_helpers()
    snapshot = build_snapshot(trader_types=list(trader_types))
    issues = list(validate_snapshot(snapshot))
    if issues:
        raise RuntimeError(
            "auto_bootstrap_current_incumbents_invalid:" + ",".join(str(item) for item in issues)
        )
    source_path = sandbox_root / "_launcher" / "current_incumbents_source.json"
    _safe_write_json(
        source_path,
        {
            "current_incumbents_snapshot": snapshot,
            "source_mode": "auto_live_snapshot_at_launch",
            "facts_only": True,
        },
    )
    return source_path


def _validate_sandbox_parent_under_temp(sandbox_parent: str) -> str:
    raw_value = str(sandbox_parent or "").strip() or "temp/light_formal_vs_raw_compare"
    candidate = Path(raw_value).expanduser()
    candidate_abs = (Path.cwd() / candidate).resolve(strict=False) if not candidate.is_absolute() else candidate.resolve(strict=False)
    temp_root_abs = (Path.cwd() / "temp").resolve(strict=False)
    try:
        candidate_abs.relative_to(temp_root_abs)
    except ValueError as exc:
        raise ValueError(
            "light formal vs raw 标准 compare 的 sandbox-parent 只能写到 temp/ 下，"
            f"当前传入: {raw_value}"
        ) from exc
    return raw_value


_LOCAL_CONFLICT_PATTERNS = (
    "run_raw_intent_vs_formal_long_window_compare",
    "run_light_formal_vs_raw_compare_standard",
    "run_optuna_research",
    "run_optuna_research_batch",
    "run_rl_training_from_schedule",
    "run_rl_high_budget_training",
)


def _scan_local_conflicting_processes(proc_root: Path | None = None) -> dict[str, Any]:
    root = proc_root if proc_root is not None else Path("/proc")
    if not root.exists():
        return {
            "status": "unsupported",
            "reason": "proc_root_missing",
            "conflicting_processes": [],
        }

    ignore_pids = {os.getpid(), os.getppid()}
    matches: list[str] = []
    for path in sorted(root.iterdir(), key=lambda item: item.name):
        if not path.is_dir() or not path.name.isdigit():
            continue
        pid = int(path.name)
        if pid in ignore_pids:
            continue
        cmdline_path = path / "cmdline"
        try:
            raw = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", "ignore").strip()
        except OSError:
            continue
        if not raw:
            continue
        if any(pattern in raw for pattern in _LOCAL_CONFLICT_PATTERNS):
            matches.append(raw)

    if matches:
        return {
            "status": "busy",
            "reason": "local_conflicting_long_tasks_detected",
            "conflicting_processes": matches,
        }
    return {
        "status": "ok",
        "reason": "no_local_conflicting_long_tasks",
        "conflicting_processes": [],
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="标准入口：light formal vs raw 两路长窗对比")
    parser.add_argument("--start-date", required=True, help="窗口开始日（YYYY-MM-DD）")
    parser.add_argument("--end-date", required=True, help="窗口结束日（YYYY-MM-DD）")
    parser.add_argument(
        "--sandbox-parent",
        default="temp/light_formal_vs_raw_compare",
        help="标准 compare 产物父目录",
    )
    parser.add_argument(
        "--label",
        default="snapshot_aligned_standard",
        help="窗口标签；用于产物目录命名",
    )
    parser.add_argument(
        "--snapshot-root",
        default="runtime_data/stock_selection_history",
        help="历史选股快照根目录",
    )
    parser.add_argument(
        "--trader-types",
        default="default,stable,trend,opportunistic,explorer",
        help="逗号分隔的 trader 列表",
    )
    parser.add_argument(
        "--prepare-segment-mode",
        default="fixed_days",
        choices=["none", "quarter", "fixed_days"],
        help="prepare_only 分段方式",
    )
    parser.add_argument(
        "--prepare-segment-plan-days",
        type=int,
        default=30,
        help="prepare_only 每段最多 plan day 数",
    )
    parser.add_argument(
        "--snapshot-aligned-segment-mode",
        default="fixed_days",
        choices=["none", "quarter", "fixed_days"],
        help="snapshot_aligned compare 分段方式",
    )
    parser.add_argument(
        "--snapshot-aligned-segment-plan-days",
        type=int,
        default=30,
        help="snapshot_aligned compare 每段最多 plan day 数",
    )
    parser.add_argument(
        "--resume-mode",
        default="none",
        choices=["none", "compare_only", "continue_partial"],
        help="透传到底层 compare 工具的续跑模式",
    )
    parser.add_argument(
        "--request-source",
        default="cli:light_formal_vs_raw_compare_standard",
        help="请求来源标签",
    )
    parser.add_argument(
        "--frozen-raw-root",
        default="",
        help="可选：复用外部已冻结 raw-intent 计划根目录，只替换 formal 下游链",
    )
    parser.add_argument(
        "--bootstrap-current-incumbents-source",
        default="",
        help="可选：显式指定一份 incumbents 冻结来源；不传时，标准入口会在启动时自动冻结当前 live incumbents 到本次 sandbox",
    )
    parser.add_argument(
        "--skip-attribution",
        action="store_true",
        help="只跑 compare，不补归因摘要",
    )
    parser.add_argument(
        "--fail-on-local-conflicts",
        action="store_true",
        help="若当前容器/宿主机已存在本地冲突长跑，则直接失败退出",
    )
    args = parser.parse_args(argv)
    try:
        args.sandbox_parent = _validate_sandbox_parent_under_temp(str(args.sandbox_parent))
    except ValueError as exc:
        parser.error(str(exc))
    return args


def _build_sandbox_root(*, sandbox_parent: str, start_date: str, end_date: str, label: str) -> Path:
    safe_label = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(label).strip()).strip("_")
    safe_label = safe_label or "snapshot_aligned_standard"
    return Path(str(sandbox_parent)) / f"{start_date}_{end_date}_{safe_label}"


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    generate_light_formal_vs_raw_compare_attribution = _get_attribution_builder()
    run_compare_main = _get_compare_main()
    local_scan = _scan_local_conflicting_processes()
    local_scan_status = str(local_scan.get("status") or "")
    if local_scan_status == "busy":
        matches = [str(item).strip() for item in list(local_scan.get("conflicting_processes") or []) if str(item).strip()]
        print("local_conflicts_warning scheduler_iofast_or_local_busy")
        print(f"local_conflicts_count {len(matches)}")
        if matches:
            print(f"local_conflicts_sample {matches[0]}")
        if bool(args.fail_on_local_conflicts):
            print("local_conflicts_blocked fail_on_local_conflicts")
            return 2
    elif local_scan_status == "unsupported":
        print(f"local_conflicts_scan_skipped {str(local_scan.get('reason') or 'unknown')}")

    sandbox_root = _build_sandbox_root(
        sandbox_parent=str(args.sandbox_parent),
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        label=str(args.label),
    )
    bootstrap_source_text = str(args.bootstrap_current_incumbents_source or "").strip()
    if bootstrap_source_text:
        bootstrap_source_path = Path(bootstrap_source_text)
        if not bootstrap_source_path.exists():
            raise SystemExit(
                "bootstrap_current_incumbents_source_not_found:"
                f"{bootstrap_source_path.as_posix()}"
            )
    else:
        bootstrap_source_path = _materialize_auto_bootstrap_current_incumbents_source(
            sandbox_root=sandbox_root,
            trader_types=_split_trader_types(str(args.trader_types)),
        )
    compare_args = [
        "--start-date",
        str(args.start_date),
        "--end-date",
        str(args.end_date),
        "--snapshot-root",
        str(args.snapshot_root),
        "--sandbox-root",
        sandbox_root.as_posix(),
        "--trader-types",
        str(args.trader_types),
        "--compare-mode",
        "snapshot_aligned",
        "--prepare-segment-mode",
        str(args.prepare_segment_mode),
        "--prepare-segment-plan-days",
        str(int(args.prepare_segment_plan_days)),
        "--snapshot-aligned-segment-mode",
        str(args.snapshot_aligned_segment_mode),
        "--snapshot-aligned-segment-plan-days",
        str(int(args.snapshot_aligned_segment_plan_days)),
        "--resume-mode",
        str(args.resume_mode),
        "--request-source",
        str(args.request_source),
        "--bootstrap-current-incumbents-source",
        bootstrap_source_path.as_posix(),
    ]
    if str(args.frozen_raw_root or "").strip():
        compare_args.extend(["--frozen-raw-root", str(args.frozen_raw_root).strip()])
    compare_code = run_compare_main(compare_args)
    compare_last_path = sandbox_root / "raw_intent_vs_formal_long_window_compare_last.json"
    print("run_light_formal_vs_raw_compare_standard compare_done")
    print(f"sandbox_root {sandbox_root.as_posix()}")
    print(f"bootstrap_current_incumbents_source {bootstrap_source_path.as_posix()}")
    print(f"compare_last {compare_last_path.as_posix()}")
    if compare_code != 0:
        return int(compare_code)
    if args.skip_attribution:
        return 0
    payload = generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last_path,
        output_path=sandbox_root / "light_formal_vs_raw_compare_attribution_last.json",
        write=True,
    )
    status = str(payload.get("status") or "unknown")
    print("run_light_formal_vs_raw_compare_standard attribution_done" if status == "ok" else "run_light_formal_vs_raw_compare_standard attribution_failed")
    print(f"attribution_status {status}")
    if status == "ok":
        print(f"attribution_last {str(payload.get('artifact_path') or '')}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
