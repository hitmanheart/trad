"""
文件路径：tests/tools/test_watch_rl_periodic_scratch_challenger_finish.py
文件名：test_watch_rl_periodic_scratch_challenger_finish.py
文件职责：
- 验证 challenger finish watcher 会优先识别真正的 final 4-trader formal batch；
- 确保 stdout 里的单 trader child batch 不会被误读成最终正式结论；
- 确保在缺少或无效 result_path 时，不会扫描 tmp 目录猜测本次 final formal batch。
"""

from __future__ import annotations

import json
from pathlib import Path

import tools.watch_rl_periodic_scratch_challenger_finish as m


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_resolve_batch_path_from_report_payload_prefers_valid_final_batch_from_stdout(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    batch_path = repo_root / "runtime_data" / "tmp" / "rl_training_batch" / "batch_final.json"
    _write_json(
        batch_path,
        {
            "status": "finished",
            "mode": "formal",
            "started_at_utc": "2026-06-05T10:31:30Z",
            "finished_at_utc": "2026-06-05T15:40:00Z",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        },
    )
    report = {
        "status": "finished",
        "generated_at_utc": "2026-06-05T10:31:22Z",
        "execution": {
            "stdout": '{"status":"finished","result_path":"runtime_data/tmp/rl_training_batch/batch_final.json"}'
        },
    }

    out = m.resolve_batch_path_from_report_payload(report=report, repo_root=repo_root)

    assert out == batch_path


def test_resolve_batch_path_from_report_payload_rejects_child_batch_without_tmp_scan(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    batch_dir = repo_root / "runtime_data" / "tmp" / "rl_training_batch"
    child_path = batch_dir / "batch_child.json"
    final_path = batch_dir / "batch_final.json"
    _write_json(
        child_path,
        {
            "status": "finished",
            "mode": "formal",
            "started_at_utc": "2026-06-05T10:32:00Z",
            "trader_types": ["stable"],
        },
    )
    _write_json(
        final_path,
        {
            "status": "finished",
            "mode": "formal",
            "started_at_utc": "2026-06-05T10:35:00Z",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        },
    )
    report = {
        "status": "finished",
        "generated_at_utc": "2026-06-05T10:31:22Z",
        "execution": {
            "stdout": '{"status":"finished","result_path":"runtime_data/tmp/rl_training_batch/batch_child.json"}'
        },
    }

    out = m.resolve_batch_path_from_report_payload(report=report, repo_root=repo_root)

    assert out is None


def test_resolve_batch_path_from_report_payload_requires_explicit_result_path(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    batch_dir = repo_root / "runtime_data" / "tmp" / "rl_training_batch"
    final_path = batch_dir / "matched.json"
    _write_json(
        final_path,
        {
            "status": "finished",
            "mode": "formal",
            "started_at_utc": "2026-06-05T10:41:00Z",
            "results_by_trader_type": {
                "stable": {},
                "trend": {},
                "opportunistic": {},
                "explorer": {},
            },
        },
    )
    report = {
        "status": "finished",
        "generated_at_utc": "2026-06-05T10:31:22Z",
        "execution": {"stdout": '{"status":"finished"}'},
    }

    out = m.resolve_batch_path_from_report_payload(report=report, repo_root=repo_root)

    assert out is None
