"""
文件路径：zui/services/production_replay_page_service.py
文件名：production_replay_page_service.py
文件职责：
- 为"生产对齐回放"页面提供输入校验与后台启动能力；
- 保持 UI 只负责收集参数和展示结果，不直接拼业务逻辑。
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from zui.services.system_tools_data_service import build_production_aligned_replay_view_model

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _parse_iso_date(value: str) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def validate_production_replay_request(
    *,
    start_date: str,
    end_date: str,
    replay_mode: str,
    trader_types: list[str],
    horizons: list[int],
) -> list[str]:
    issues: list[str] = []
    start_day = _parse_iso_date(start_date)
    end_day = _parse_iso_date(end_date)
    if start_day is None:
        issues.append("开始日期格式无效，应为 YYYY-MM-DD。")
    if end_day is None:
        issues.append("结束日期格式无效，应为 YYYY-MM-DD。")
    if start_day is not None and end_day is not None and start_day > end_day:
        issues.append("开始日期不能晚于结束日期。")
    if not trader_types:
        issues.append("至少要选择一个 Trader。")
    if not horizons:
        issues.append("至少要选择一个 horizon。")

    view = _dict_or_empty(build_production_aligned_replay_view_model())
    bounds = (
        _dict_or_empty(view.get("snapshot_bounds"))
        if str(replay_mode) == "rebuild_all_with_current_incumbents"
        else _dict_or_empty(view.get("plan_bounds"))
        if str(replay_mode) == "historical_artifacts_only"
        else _dict_or_empty(view.get("snapshot_bounds"))
    )
    first_date = _parse_iso_date(str(bounds.get("first_date") or ""))
    last_date = _parse_iso_date(str(bounds.get("last_date") or ""))
    if start_day is not None and first_date is not None and start_day < first_date:
        issues.append(f"开始日期早于当前支持范围：最早只能到 {first_date.isoformat()}。")
    if end_day is not None and last_date is not None and end_day > last_date:
        issues.append(f"结束日期晚于当前支持范围：最晚只能到 {last_date.isoformat()}。")
    if end_day is not None:
        today = date.today() + timedelta(days=1)
        if end_day >= today:
            issues.append("结束日期不能写到未来。")
    return issues


def start_production_replay_background(
    *,
    start_date: str,
    end_date: str,
    replay_mode: str,
    window_sampling: str,
    trader_types: list[str],
    horizons: list[int],
    dry_run: bool,
) -> JsonDict:
    view = _dict_or_empty(build_production_aligned_replay_view_model())
    runtime = _dict_or_empty(view.get("runtime"))
    runtime_status = str(runtime.get("status") or "").strip().lower()
    if runtime_status == "running":
        return {
            "status": "busy",
            "message": "当前已有一个生产对齐回放在运行，请先等它结束。",
            "runtime_path": str(view.get("runtime_path") or ""),
        }

    issues = validate_production_replay_request(
        start_date=start_date,
        end_date=end_date,
        replay_mode=replay_mode,
        trader_types=list(trader_types),
        horizons=list(horizons),
    )
    if issues:
        return {"status": "error", "issues": issues}

    log_dir = Path("runtime_data") / "production_aligned_replay_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{end_date}__{replay_mode}__{window_sampling}.log"

    command = [
        sys.executable,
        "tools/run_production_aligned_replay.py",
        "--start-date",
        str(start_date),
        "--end-date",
        str(end_date),
        "--trader-types",
        ",".join(str(item) for item in trader_types),
        "--horizons",
        ",".join(str(int(item)) for item in horizons),
        "--replay-mode",
        str(replay_mode),
        "--window-sampling",
        str(window_sampling),
        "--request-source",
        "ui",
    ]
    if dry_run:
        command.append("--dry-run")

    with log_path.open("a", encoding="utf-8") as log_fp:
        proc = subprocess.Popen(
            command,
            cwd=str(Path("/app") if Path("/app").exists() else Path.cwd()),
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    return {
        "status": "started",
        "pid": int(proc.pid),
        "log_path": str(log_path.as_posix()),
        "runtime_path": str(view.get("runtime_path") or ""),
        "message": "后台回放已启动，页面刷新后可查看运行状态。",
    }
