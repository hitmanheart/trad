#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/train_held_action_shadow_supervised.py
文件名：train_held_action_shadow_supervised.py
文件职责：手动触发 `held_action_score` 监督学习 shadow 训练，用于 4 个 trader 的统一监督学习外壳验证与补样本训练。
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from zservices.training.held_action_shadow_training_service import (
    DEFAULT_HISTORY_KEEP_RUNS,
    DEFAULT_HISTORY_KEEP_SUCCESSFUL,
    DEFAULT_MIN_TRAIN_ROWS_PER_TRADER,
    DEFAULT_SAMPLE_WINDOW_MONTHS,
    DEFAULT_SELECTED_TRADERS,
    discover_default_reports_roots,
    load_previous_training_summary,
    train_held_action_shadow_supervised,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="训练 held_action_score 监督学习 shadow")
    parser.add_argument("--runtime-dir", default="runtime_data", help="runtime 根目录（默认：runtime_data）")
    parser.add_argument("--model-dir", default="models", help="模型输出目录（默认：models）")
    parser.add_argument(
        "--reports-root",
        action="append",
        default=[],
        help="可重复指定 held 样本来源目录；为空时自动发现 official + reset_archives",
    )
    parser.add_argument(
        "--traders",
        default=",".join(DEFAULT_SELECTED_TRADERS),
        help="要训练的 trader，逗号分隔（默认：stable,trend,opportunistic,explorer）",
    )
    parser.add_argument("--sample-window-months", type=int, default=DEFAULT_SAMPLE_WINDOW_MONTHS)
    parser.add_argument("--min-train-rows-per-trader", type=int, default=DEFAULT_MIN_TRAIN_ROWS_PER_TRADER)
    parser.add_argument("--history-keep-successful", type=int, default=DEFAULT_HISTORY_KEEP_SUCCESSFUL)
    parser.add_argument("--history-keep-runs", type=int, default=DEFAULT_HISTORY_KEEP_RUNS)
    parser.add_argument("--job-id", default="", help="可选 job_id；为空时自动生成")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    repo_root = Path.cwd()
    runtime_dir = Path(args.runtime_dir)
    model_dir = Path(args.model_dir)
    reports_roots = [Path(item) for item in list(args.reports_root or []) if str(item).strip()]
    if not reports_roots:
        reports_roots = discover_default_reports_roots(repo_root=repo_root, runtime_dir=runtime_dir)
    selected_traders = [str(item).strip().lower() for item in str(args.traders or "").split(",") if str(item).strip()]
    job_id = str(args.job_id or "").strip() or f"held_shadow_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    previous_summary = load_previous_training_summary(runtime_dir)
    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=reports_roots,
        job_id=job_id,
        selected_traders=selected_traders,
        sample_window_months=int(args.sample_window_months),
        min_train_rows_per_trader=int(args.min_train_rows_per_trader),
        history_keep_successful=int(args.history_keep_successful),
        history_keep_runs=int(args.history_keep_runs),
        previous_training_metadata=previous_summary,
    )
    print("train_held_action_shadow_supervised ok" if bool(result.get("success")) else "train_held_action_shadow_supervised partial")
    print(f"status {str(result.get('status') or '')}")
    print(f"artifact {str(result.get('artifact_manifest_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
