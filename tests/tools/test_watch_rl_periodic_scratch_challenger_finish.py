"""
文件路径：tests/tools/test_watch_rl_periodic_scratch_challenger_finish.py
文件名：test_watch_rl_periodic_scratch_challenger_finish.py
文件职责：
- 验证 challenger finish watcher 会优先识别真正的 final 4-trader formal batch；
- 确保 stdout 里的单 trader child batch 不会被误读成最终正式结论；
- 确保在缺少 result_path 时，会回退搜索匹配时间窗内的 final formal batch。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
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


def test_resolve_batch_path_from_report_payload_ignores_child_batch_and_falls_back_to_final_batch(tmp_path: Path) -> None:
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

    assert out == final_path


def test_find_matching_finished_batch_filters_old_or_nonformal_candidates(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    batch_dir = repo_root / "runtime_data" / "tmp" / "rl_training_batch"
    _write_json(
        batch_dir / "too_old.json",
        {
            "status": "finished",
            "mode": "formal",
            "started_at_utc": "2026-06-05T09:00:00Z",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        },
    )
    _write_json(
        batch_dir / "wrong_mode.json",
        {
            "status": "finished",
            "mode": "smoke",
            "started_at_utc": "2026-06-05T10:40:00Z",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        },
    )
    expected = batch_dir / "matched.json"
    _write_json(
        expected,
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

    out = m._find_matching_finished_batch(
        repo_root=repo_root,
        not_before_utc=datetime(2026, 6, 5, 10, 31, 22, tzinfo=timezone.utc),
    )

    assert out == expected
