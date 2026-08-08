"""
文件路径：tests/test_rl_reward_candidate_guard.py
文件名：test_rl_reward_candidate_guard.py
文件职责：锁住 causal reward_candidate 的研究纪律，并拒绝全部已退役 future-shaping pack。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast

import pytest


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
    with pytest.raises(ValueError, match="reward_candidate_requires_regression_mode"):
        module._validate_selected_schedule_entries_for_mode(
            sched={"stable": {"optimization_lane": "reward_candidate"}},
            traders=["stable"],
            mode="formal",
            dry_run=False,
        )


@pytest.mark.parametrize("mode", ["smoke", "regression"])
def test_causal_reward_candidate_allows_research_modes(mode: str) -> None:
    module = _load_runner_module()
    module._validate_selected_schedule_entries_for_mode(
        sched={
            "stable": {
                "optimization_lane": "reward_candidate",
                "optimization_pack_id": "stable_causal_turnover_candidate_v1",
            }
        },
        traders=["stable"],
        mode=mode,
        dry_run=False,
    )


def test_causal_reward_candidate_allows_dry_run_preview() -> None:
    module = _load_runner_module()
    module._validate_selected_schedule_entries_for_mode(
        sched={"stable": {"optimization_lane": "reward_candidate"}},
        traders=["stable"],
        mode="formal",
        dry_run=True,
    )


def test_causal_reward_candidate_allows_regression_inner_child_run() -> None:
    module = _load_runner_module()
    module._validate_selected_schedule_entries_for_mode(
        sched={"stable": {"optimization_lane": "reward_candidate"}},
        traders=["stable"],
        mode="formal",
        dry_run=False,
        inner_child_run=True,
    )


@pytest.mark.parametrize("mode,dry_run", [("smoke", False), ("regression", False), ("formal", True)])
def test_retired_reward_shaping_config_is_never_executable(mode: str, dry_run: bool) -> None:
    module = _load_runner_module()
    with pytest.raises(ValueError, match="retired_noncausal_reward_shaping_config"):
        module._validate_selected_schedule_entries_for_mode(
            sched={"stable": {"reward_shaping_config": {"enabled": True}}},
            traders=["stable"],
            mode=mode,
            dry_run=dry_run,
        )


@pytest.mark.parametrize(
    "trader,pack_id",
    [
        ("stable", "stable_short_horizon_capture_candidate_v1"),
        ("trend", "trend_cross_sectional_excess_reward_candidate_v1"),
        ("opportunistic", "opportunistic_future_peak_guard_off_candidate_v1"),
        ("explorer", "explorer_reward_regression_v1_2"),
    ],
)
@pytest.mark.parametrize("mode,dry_run", [("smoke", False), ("regression", False), ("formal", True)])
def test_retired_future_shaping_pack_is_never_executable(
    trader: str,
    pack_id: str,
    mode: str,
    dry_run: bool,
) -> None:
    module = _load_runner_module()
    with pytest.raises(ValueError, match="retired_noncausal_reward_pack"):
        module._validate_selected_schedule_entries_for_mode(
            sched={
                trader: {
                    "optimization_lane": "reward_candidate",
                    "optimization_pack_id": pack_id,
                }
            },
            traders=[trader],
            mode=mode,
            dry_run=dry_run,
        )
