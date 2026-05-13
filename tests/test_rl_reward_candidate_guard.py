"""
文件路径：tests/test_rl_reward_candidate_guard.py
文件名：test_rl_reward_candidate_guard.py
主要功能/职责：
- 锁住 reward_candidate（奖励候选）实验的最小正式纪律：
  - 真正执行时，必须走 `regression`，不能直接跑 `smoke/formal`
  - `dry-run` 只做计划预览，允许放行
"""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_runner_module():
    path = Path("tools/run_rl_training_from_schedule.py")
    spec = importlib.util.spec_from_file_location("run_rl_training_from_schedule_test_module", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reward_candidate_requires_regression_mode_for_real_runs() -> None:
    module = _load_runner_module()
    sched = {"stable": {"optimization_lane": "reward_candidate"}}
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["stable"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("reward_candidate formal run should be blocked")


def test_reward_candidate_allows_regression_mode() -> None:
    module = _load_runner_module()
    sched = {"stable": {"optimization_lane": "reward_candidate"}}
    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["stable"],
        mode="regression",
        dry_run=False,
    )


def test_reward_candidate_allows_dry_run_preview() -> None:
    module = _load_runner_module()
    sched = {"stable": {"optimization_lane": "reward_candidate"}}
    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["stable"],
        mode="formal",
        dry_run=True,
    )


def test_reward_candidate_allows_regression_inner_child_run() -> None:
    module = _load_runner_module()
    sched = {"stable": {"optimization_lane": "reward_candidate"}}
    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["stable"],
        mode="formal",
        dry_run=False,
        inner_child_run=True,
    )
