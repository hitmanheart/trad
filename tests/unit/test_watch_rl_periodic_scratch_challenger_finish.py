"""
文件路径：tests/unit/test_watch_rl_periodic_scratch_challenger_finish.py
文件名：test_watch_rl_periodic_scratch_challenger_finish.py
文件职责：验证 periodic scratch challenger finish watcher 在 `last.json` 漂移时仍能锁定期望 batch 的正式 4-trader 结果。
"""

import json
from pathlib import Path

from tools import watch_rl_periodic_scratch_challenger_finish as m


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_watch_challenger_finish_locks_expected_batch_when_last_pointer_drifts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    last_report_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    report_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    expected_batch_id = "bb147a3ce79a"
    expected_report_path = report_root / f"{expected_batch_id}.json"
    final_batch_path = repo_root / "runtime_data" / "tmp" / "rl_training_batch" / "final_batch.json"

    _write_json(
        last_report_path,
        {
            "status": "finished",
            "batch_id": "other_batch",
            "execution": {
                "stdout": json.dumps(
                    {"status": "finished", "result_path": "runtime_data/tmp/rl_training_batch/other_batch.json"},
                    ensure_ascii=False,
                )
            },
        },
    )
    _write_json(
        expected_report_path,
        {
            "status": "finished",
            "batch_id": expected_batch_id,
            "execution": {
                "stdout": json.dumps(
                    {"status": "finished", "result_path": "runtime_data/tmp/rl_training_batch/final_batch.json"},
                    ensure_ascii=False,
                )
            },
        },
    )
    _write_json(
        final_batch_path,
        {
            "status": "finished",
            "mode": "formal",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "results_by_trader_type": {
                "stable": {"status": "done"},
                "trend": {"status": "done"},
                "opportunistic": {"status": "done"},
                "explorer": {"status": "done"},
            },
        },
    )

    monkeypatch.setattr(
        m,
        "_generate_summary_and_handoff",
        lambda **kwargs: {
            "summary_returncode": 0,
            "summary_out_path": str(kwargs["summary_out_path"]),
            "handoff_returncode": 0,
            "handoff_stdout": "",
            "handoff_stderr": "",
        },
    )

    out = m.watch_challenger_finish(
        repo_root=repo_root,
        report_path=last_report_path,
        expected_batch_id=expected_batch_id,
        summary_out_path=repo_root / "runtime_data" / "tmp" / "challenger_finish_summary.txt",
        log_path=None,
        poll_sec=1,
        max_wait_sec=1,
    )

    assert out["status"] == "finished"
    assert out["report_path"] == str(expected_report_path)
    assert out["requested_report_path"] == str(last_report_path)
    assert out["batch_path"] == str(final_batch_path)


def test_resolve_report_payload_for_watch_ignores_drifted_last_pointer_when_expected_report_missing(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    last_report_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    _write_json(
        last_report_path,
        {
            "status": "planned",
            "batch_id": "dry_run_batch",
        },
    )

    effective_path, report = m._resolve_report_payload_for_watch(
        repo_root=repo_root,
        report_path=last_report_path,
        expected_batch_id="bb147a3ce79a",
    )

    assert effective_path == repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger" / "bb147a3ce79a.json"
    assert report == {}
