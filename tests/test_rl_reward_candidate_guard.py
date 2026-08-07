"""
文件路径：tests/test_rl_reward_candidate_guard.py
文件名：test_rl_reward_candidate_guard.py
主要功能/职责：
- 锁住 reward_candidate（奖励候选）实验的最小正式纪律：
  - 未批准的新 reward_candidate 允许先跑 research smoke，但不能直接跑 formal
  - smoke 通过后才允许进入 regression 或后续 paired formal 证据链
  - 已批准并收口到正式默认训练入口的 pack，允许直接走 `formal`
  - `dry-run` 只做计划预览，允许放行
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast


class _RunnerModule(Protocol):
    def _validate_selected_schedule_entries_for_mode(
        self,
        *,
        sched: dict[str, dict[str, Any]],
        traders: list[str],
        mode: str,
        dry_run: bool,
        inner_child_run: bool = False,
    ) -> None: ...


def _load_runner_module() -> _RunnerModule:
    path = Path("tools/run_rl_training_from_schedule.py")
    module_name = "run_rl_training_from_schedule_test_module"
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(module_name, None)
    return cast(_RunnerModule, module)


def test_reward_candidate_rejects_direct_formal_for_real_runs() -> None:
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


def test_reward_candidate_allows_research_smoke_precheck() -> None:
    module = _load_runner_module()
    sched = {"stable": {"optimization_lane": "reward_candidate"}}
    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["stable"],
        mode="smoke",
        dry_run=False,
    )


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


def test_formalized_reward_candidate_pack_allows_formal_run() -> None:
    module = _load_runner_module()
    sched = {
        "stable": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "stable_short_horizon_capture_candidate_v1",
        },
        "trend": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "trend_cross_sectional_excess_reward_candidate_v1",
        },
        "opportunistic": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "opportunistic_reward_regression_v2a1",
        },
        "explorer": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "explorer_reward_regression_v1_2",
        },
    }
    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["stable", "trend", "opportunistic", "explorer"],
        mode="formal",
        dry_run=False,
    )


def test_non_formalized_reward_candidate_pack_rejects_direct_formal() -> None:
    module = _load_runner_module()
    sched = {
        "explorer": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "explorer_reward_regression_future_candidate",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["explorer"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("non-formalized reward_candidate pack should remain blocked")


def test_retired_stable_v2_cannot_run_as_regular_formal_continuation() -> None:
    module = _load_runner_module()
    sched = {
        "stable": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "stable_reward_regression_v2",
        }
    }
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
        raise AssertionError("retired stable v2 must not remain a formal continuation pack")


def test_trend_continuity_reward_candidate_still_requires_regression() -> None:
    module = _load_runner_module()
    sched = {
        "trend": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "trend_reward_continuity_candidate_v1",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["trend"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("trend continuity reward_candidate pack should remain regression-only")


def test_trend_entry_horizon_split_candidate_still_requires_regression() -> None:
    module = _load_runner_module()
    sched = {
        "trend": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "trend_entry_horizon_split_candidate_v1",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["trend"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("trend entry horizon candidate should remain regression-only")


def test_trend_horizon_maturity_candidate_still_requires_regression() -> None:
    module = _load_runner_module()
    sched = {
        "trend": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "trend_reward_horizon_maturity_candidate_v1",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["trend"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("trend horizon maturity candidate should remain regression-only")


def test_trend_portfolio_exposure_candidate_rejects_direct_formal() -> None:
    module = _load_runner_module()
    sched = {
        "trend": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "trend_portfolio_exposure_reward_candidate_v1",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["trend"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("trend portfolio exposure candidate must reject direct formal")


def test_trend_portfolio_exposure_candidate_allows_smoke_precheck() -> None:
    module = _load_runner_module()
    sched = {
        "trend": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "trend_portfolio_exposure_reward_candidate_v1",
        }
    }

    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["trend"],
        mode="smoke",
        dry_run=False,
    )


def test_opportunistic_position_weighted_reward_candidate_still_requires_regression() -> None:
    module = _load_runner_module()
    sched = {
        "opportunistic": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "opportunistic_position_weighted_return_candidate_v1",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["opportunistic"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("position-weighted reward_candidate should remain regression-only")


def test_opportunistic_position_weighted_guard_scale_candidate_rejects_direct_formal() -> None:
    module = _load_runner_module()
    sched = {
        "opportunistic": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": (
                "opportunistic_position_weighted_guard_scale_candidate_v1"
            ),
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["opportunistic"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("guard-scale candidate must reject direct formal")


def test_opportunistic_position_weighted_guard_scale_candidate_allows_smoke() -> None:
    module = _load_runner_module()
    sched = {
        "opportunistic": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": (
                "opportunistic_position_weighted_guard_scale_candidate_v1"
            ),
        }
    }

    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["opportunistic"],
        mode="smoke",
        dry_run=False,
    )


def test_opportunistic_future_peak_guard_off_candidate_rejects_direct_formal() -> None:
    module = _load_runner_module()
    sched = {
        "opportunistic": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "opportunistic_future_peak_guard_off_candidate_v1",
        }
    }
    try:
        module._validate_selected_schedule_entries_for_mode(
            sched=sched,
            traders=["opportunistic"],
            mode="formal",
            dry_run=False,
        )
    except ValueError as exc:
        assert "reward_candidate_requires_regression_mode" in str(exc)
    else:
        raise AssertionError("future-peak guard candidate must reject direct formal")


def test_opportunistic_future_peak_guard_off_candidate_allows_smoke_precheck() -> None:
    module = _load_runner_module()
    sched = {
        "opportunistic": {
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "opportunistic_future_peak_guard_off_candidate_v1",
        }
    }

    module._validate_selected_schedule_entries_for_mode(
        sched=sched,
        traders=["opportunistic"],
        mode="smoke",
        dry_run=False,
    )
