"""
文件路径：tests/tools/test_show_rl_optuna_batch_progress.py
文件名：test_show_rl_optuna_batch_progress.py
文件职责：
- 验证 RL Optuna batch 进度工具会汇总运行中 study 的 sqlite / progress / manifest 信息；
- 确保该工具只写 runtime_data/tmp 只读产物，不改正式 latest/history/manifest。
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from tests.fixtures.common import JsonFileWriter
from tools.diagnostics import show_rl_optuna_batch_progress as m


def _seed_study_db(
    db_path: Path,
    *,
    completed: list[tuple[int, float]],
    running: list[int],
    completed_params: dict[int, dict[str, float]] | None = None,
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute(
            "create table trials (trial_id integer primary key, number integer, state text, datetime_start text, datetime_complete text)"
        )
        cur.execute(
            "create table trial_values (trial_id integer, objective integer, value real, value_type text)"
        )
        cur.execute(
            "create table trial_params (trial_id integer, param_name text, param_value real)"
        )
        trial_id = 1
        params_by_trial = dict(completed_params or {})
        for number, value in completed:
            cur.execute(
                "insert into trials(trial_id, number, state, datetime_start, datetime_complete) values (?, ?, 'COMPLETE', '2026-06-04 13:00:00', '2026-06-04 14:00:00')",
                (trial_id, number),
            )
            cur.execute(
                "insert into trial_values(trial_id, objective, value, value_type) values (?, 0, ?, 'FINITE')",
                (trial_id, value),
            )
            for name, param_value in dict(params_by_trial.get(number) or {}).items():
                cur.execute(
                    "insert into trial_params(trial_id, param_name, param_value) values (?, ?, ?)",
                    (trial_id, str(name), float(param_value)),
                )
            trial_id += 1
        for number in running:
            cur.execute(
                "insert into trials(trial_id, number, state, datetime_start, datetime_complete) values (?, ?, 'RUNNING', '2026-06-04 15:00:00', null)",
                (trial_id, number),
            )
            trial_id += 1
        conn.commit()
    finally:
        conn.close()


def test_build_rl_optuna_batch_progress_reads_live_studies(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl4trader_formal_hb_nt6_20260604_053617"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)

    stable_root = runtime_root / "experiments" / "optuna" / "optuna_stable_rl4trader_formal_hb_nt6_20260604_053622"
    trend_root = runtime_root / "experiments" / "optuna" / "optuna_trend_rl4trader_formal_hb_nt6_20260604_053622"

    _seed_study_db(
        stable_root / "study.sqlite3",
        completed=[(0, 0.12)],
        running=[1],
        completed_params={
            0: {
                "batch_size": 1.0,
                "n_steps": 1.0,
                "learning_rate": 1e-4,
            }
        },
    )
    _seed_study_db(trend_root / "study.sqlite3", completed=[], running=[0])

    stable_progress = stable_root / "trial_runtime" / "trial_001" / "tmp" / "rl_training_progress" / "stable.json"
    json_file_writer(
        stable_progress,
        {
            "trader_type": "stable",
            "status": "running",
            "stage": "stage1",
            "updated_at_utc": "2026-06-04T08:50:50Z",
            "overall": {"percent": 12.5},
            "stage_progress": {"percent": 17.5, "eta_sec": 4800},
        },
    )
    stable_manifest = stable_root / "trial_runtime" / "trial_001" / "training_runs" / "rl_stable_demo" / "manifest.json"
    json_file_writer(
        stable_manifest,
        {
            "status": "running",
            "metrics": {
                "compare": {
                    "challenger_score": 0.42,
                    "promotion_decision": {
                        "challenger_profitability_metric_used": "rolling_20d_profitability_after_fee_p50",
                        "challenger_compare_summary": {
                            "recent_profitability_after_fee": -0.03,
                            "rolling_20d_profitability_after_fee_p50": 0.08,
                            "rolling_20d_profitability_after_fee": {"mean": 0.11},
                            "rolling_20d_profitability_after_fee_source": "episode_metrics.daily_profitability_after_fee_path",
                        },
                    },
                },
                "eval": {
                    "profitability_mean": 0.31,
                    "max_drawdown_mean": -0.12,
                    "win_rate_mean": 0.55,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.02},
                },
            },
        },
    )
    stable_best_manifest = stable_root / "trial_runtime" / "trial_000" / "training_runs" / "rl_stable_best" / "manifest.json"
    json_file_writer(
        stable_best_manifest,
        {
            "status": "completed",
            "metrics": {
                "compare": {
                    "challenger_score": 0.36,
                    "promotion_decision": {
                        "challenger_profitability_metric_used": "rolling_20d_profitability_after_fee_p50",
                        "challenger_compare_summary": {
                            "recent_profitability_after_fee": -0.01,
                            "rolling_20d_profitability_after_fee_p50": 0.12,
                            "rolling_20d_profitability_after_fee": {"mean": 0.15},
                            "rolling_20d_profitability_after_fee_source": "episode_metrics.daily_profitability_after_fee_path",
                        },
                    },
                },
                "eval": {
                    "profitability_mean": 0.28,
                    "max_drawdown_mean": -0.10,
                    "win_rate_mean": 0.57,
                    "profitability_after_fee_estimate": {"realistic_with_min_commission": -0.01},
                },
            },
        },
    )

    trend_progress = trend_root / "trial_runtime" / "trial_000" / "tmp" / "rl_training_progress" / "trend.json"
    json_file_writer(
        trend_progress,
        {
            "trader_type": "trend",
            "status": "running",
            "stage": "eval",
            "updated_at_utc": "2026-06-04T08:38:23Z",
        },
    )

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["status"] == "running"
    assert out["batch"]["batch_id"] == batch_id
    assert out["batch"]["study_tag"] == "rl4trader_formal_hb_nt6"
    assert out["diagnostics"]["study_count"] == 2
    assert out["diagnostics"]["n_trials_requested"] is None
    assert out["diagnostics"]["total_materialized_trials"] == 3
    assert out["diagnostics"]["total_completed_trials"] == 1
    assert out["diagnostics"]["max_progress_file_age_sec"] >= 0
    assert out["leaderboard"][0]["trader_type"] == "stable"
    assert out["leaderboard"][0]["best_completed_value"] == 0.12
    assert out["leaderboard"][0]["best_completed_rolling_20d_profitability_after_fee_p50"] == 0.12
    assert out["leaderboard"][0]["best_completed_rolling_20d_profitability_after_fee_mean"] == 0.15
    stable = next(item for item in out["studies"] if item["trader_type"] == "stable")
    trend = next(item for item in out["studies"] if item["trader_type"] == "trend")
    assert stable["trial_count_semantics"] == "sqlite_materialized_trials"
    assert stable["materialized_trials"] == 2
    assert stable["requested_trials"] is None
    assert stable["completed_trials"] == 1
    assert stable["running_trials"] == 1
    assert stable["trial_number"] == 1
    assert stable["last_completed_value"] == 0.12
    assert stable["best_completed_trial_number"] == 0
    assert stable["best_completed_value"] == 0.12
    assert stable["best_completed_params"]["batch_size"] == 64
    assert stable["best_completed_params"]["n_steps"] == 128
    assert stable["overall_percent"] == 12.5
    assert stable["eta_sec"] == 4800
    assert stable["challenger_score"] == 0.42
    assert stable["profitability_after_fee_root"] == -0.02
    assert stable["recent_profitability_after_fee"] == -0.03
    assert stable["rolling_20d_profitability_after_fee_p50"] == 0.08
    assert stable["rolling_20d_profitability_after_fee_mean"] == 0.11
    assert stable["best_completed_profitability_after_fee_root"] == -0.01
    assert stable["best_completed_recent_profitability_after_fee"] == -0.01
    assert stable["best_completed_rolling_20d_profitability_after_fee_p50"] == 0.12
    assert stable["best_completed_rolling_20d_profitability_after_fee_mean"] == 0.15
    assert stable["progress_file_age_sec"] >= 0
    assert stable["manifest_file_age_sec"] >= 0
    assert stable["progress_file_mtime_utc"]
    assert stable["manifest_file_mtime_utc"]
    assert trend["trial_number"] == 0
    assert trend["stage"] == "eval"


def test_write_rl_optuna_batch_progress_artifact(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    payload = {"status": "running", "studies": []}
    path = m.write_rl_optuna_batch_progress_artifact(payload, runtime_root=runtime_root)

    assert path == runtime_root / "tmp" / "rl_optuna_batch_progress.json"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "running"


def test_build_rl_optuna_batch_progress_marks_stale_running_when_progress_is_corrupted_and_no_active_tasks(
    tmp_path: Path,
    monkeypatch,
    json_file_writer: JsonFileWriter,
) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    batch_id = "optuna_batch_rl4trader_formal_nt43_money_primary_pertrader_wide_v3_20260614_021132"
    batch_root = runtime_root / "experiments" / "optuna_batch" / batch_id
    batch_root.mkdir(parents=True, exist_ok=True)
    json_file_writer(batch_root / "summary.json", {"status": "running"})

    trend_root = runtime_root / "experiments" / "optuna" / "optuna_trend_rl4trader_formal_nt43_money_primary_pertrader_wide_v3_20260614_021138"
    _seed_study_db(trend_root / "study.sqlite3", completed=[(0, 0.01)], running=[1])

    corrupted_progress = trend_root / "trial_runtime" / "trial_001" / "tmp" / "rl_training_progress" / "trend.json"
    corrupted_progress.parent.mkdir(parents=True, exist_ok=True)
    corrupted_progress.write_bytes(b"\x00" * 512)

    monkeypatch.setattr(m, "_list_active_rl_training_tasks", lambda: [])

    out = m.build_rl_optuna_batch_progress(
        repo_root=repo_root,
        runtime_root=runtime_root,
        batch_id=batch_id,
    )

    assert out["status"] == "stale_running_without_active_training_task"
    assert out["diagnostics"]["active_study_count"] == 0
    assert out["diagnostics"]["active_training_task_count"] == 0
    assert out["diagnostics"]["stale_running_study_count"] == 1
    trend = out["studies"][0]
    assert trend["running_trials"] == 1
    assert trend["progress_parse_error"] is True
    assert trend["runtime_health"] == "stale_running_progress_corrupted"


def test_resolve_latest_batch_id_prefers_newer_active_batch_dir_over_stale_last_pointer(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    batch_root = runtime_root / "experiments" / "optuna_batch"
    batch_root.mkdir(parents=True, exist_ok=True)

    old_batch = batch_root / "optuna_batch_rl4trader_formal_delta_hb_nt7_20260605_102155"
    old_batch.mkdir(parents=True, exist_ok=True)
    json_file_writer(batch_root / "optuna_batch_last.json", {"batch_id": old_batch.name})
    old_mtime = (batch_root / "optuna_batch_last.json").stat().st_mtime
    os.utime(batch_root / "optuna_batch_last.json", (old_mtime - 60, old_mtime - 60))

    new_batch = batch_root / "optuna_batch_rl4trader_formal_delta_hb_nt8_20260606_224724"
    new_batch.mkdir(parents=True, exist_ok=True)
    (new_batch / "child_logs").mkdir(parents=True, exist_ok=True)

    resolved = m._resolve_latest_batch_id(runtime_root)

    assert resolved == new_batch.name
