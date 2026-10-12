"""
文件路径：tests/unit/tools/test_rl_training_schedule_batch_execution.py
文件名：test_rl_training_schedule_batch_execution.py
文件职责：验证正式 RL schedule CLI 的 batch 执行、子进程协调与状态写入边界。
"""

import json
from argparse import Namespace
from pathlib import Path

import pytest

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
)
from tools.rl_training_schedule_audit_helpers import _latest_snapshot_trade_date_ymd_from_receipts
from tools.run_rl_training_from_schedule import (
    _build_active_task_payload_from_parallel_event,
    _build_parallel_child_command,
    _build_trader_plan_context,
    _prepare_trader_plan_contexts,
)


def _as_str_object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _patch_scheduled_training_job(monkeypatch, mod: object, fake_job: object) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.setattr(mod, "run_scheduled_trader_rl_training_job", fake_job)
    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", fake_job)


def _write_test_incumbent_registry(tmp_path: Path, traders: list[str]) -> None:
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    trader: {
                        "artifact_id": f"{trader}-incumbent-artifact",
                        "manifest_path": (
                            f"/app/runtime_data/training_runs/{trader}_incumbent_run/manifest.json"
                        ),
                    }
                    for trader in traders
                }
            }
        ),
        encoding="utf-8",
    )


def _build_args(**overrides: object) -> Namespace:
    payload = {
        "device": "cpu",
        "seed": 42,
        "reuse_selection_from_run_id": "",
        "compare_baseline_run_id": "",
        "force_disable_fundamental": False,
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "observation_schema_version": "",
        "research_action_space_family": "",
        "buy_execution_projection_mode": "",
        "research_continuous_action_mean_init": None,
        "research_continuous_action_log_std_init": None,
        "research_algorithm_seed": None,
        "allow_diagnostic_schedule": False,
        "smoke_eval_episodes": 1,
        "smoke_stage1_timesteps": 512,
        "smoke_stage2_timesteps": 256,
        "smoke_invalid_action_penalty": None,
        "trader_types": "stable,trend",
        "max_parallel_traders": 2,
        "max_broad_symbols": None,
        "max_fine_symbols": None,
        "formal_candidate_snapshot_path": "",
        "formal_candidate_selector_version_id": "",
        "dry_run": False,
    }
    payload.update(overrides)
    return Namespace(**payload)


@pytest.fixture(autouse=True)
def _provide_authoritative_training_date_for_batch_tests(monkeypatch) -> None:
    """Keep CLI tests explicit about having a completed snapshot date."""
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.setattr(
        helpers,
        "_latest_snapshot_trade_date_ymd_from_receipts",
        lambda **kwargs: "20260731",
    )


def test_prepare_formal_batch_freezes_one_incumbent_registry_for_all_repeats(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True)
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {
                        "artifact_id": "stable-artifact",
                        "manifest_path": "/app/runtime_data/training_runs/stable_run/manifest.json",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    results: dict[str, object] = {"results_by_trader_type": {}}

    contexts = _prepare_trader_plan_contexts(
        sched={"stable": {"formal_repeat_runs": 2, "formal_repeat_selection_mode": "same_pool"}},
        args=_build_args(trader_types="stable"),
        mode="formal",
        bid="batch_freeze",
        as_of_date="2026-07-31",
        traders=["stable"],
        reuse_selection_map={},
        compare_baseline_map={"stable": "stable_run"},
        results=results,
    )

    frozen = _as_str_object_dict(results.get("frozen_incumbent_registry"))
    frozen_path = Path(str(frozen["path"]))
    assert frozen_path.exists()
    repeat_plan = contexts["stable"]["repeat_plan"]
    assert len(repeat_plan) == 2
    for repeat in repeat_plan:
        repeat_meta = _as_str_object_dict(repeat.get("extra_metadata"))
        assert repeat_meta["frozen_incumbent_registry_path"] == frozen_path.as_posix()
        assert repeat_meta["frozen_incumbent_registry_batch_id"] == "batch_freeze"


def test_prepare_formal_batch_rejects_explicit_baseline_not_in_frozen_registry(
    monkeypatch, tmp_path: Path
) -> None:
    import pytest

    monkeypatch.chdir(tmp_path)
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True)
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {
                        "artifact_id": "stable-artifact",
                        "manifest_path": "/app/runtime_data/training_runs/current_run/manifest.json",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="formal_batch_compare_baseline_mismatch"):
        _prepare_trader_plan_contexts(
            sched={"stable": {"formal_repeat_runs": 2}},
            args=_build_args(trader_types="stable"),
            mode="formal",
            bid="batch_mismatch",
            as_of_date="2026-07-31",
            traders=["stable"],
            reuse_selection_map={},
            compare_baseline_map={"stable": "different_run"},
            results={"results_by_trader_type": {}},
        )


def test_build_parallel_child_command_forces_single_trader_inner_run() -> None:
    args = _build_args(compare_baseline_run_id="stable=run_a")

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert "--inner-child-run" in out
    assert "--max-parallel-traders" in out
    idx = out.index("--max-parallel-traders")
    assert out[idx + 1] == "1"
    assert "--compare-baseline-run-id" in out


def test_formal_context_binds_canonical_candidate_history_snapshot(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={},
        args=_build_args(),
        mode="formal",
        batch_id="batch",
        as_of_date="2026-07-14",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == "runtime_data/candidate_history/2026-07-14_candidate_symbols_by_trader.json"
    binding = _as_str_object_dict(meta.get("formal_candidate_snapshot_binding"))
    assert binding["expected_as_of_date"] == "2026-07-14"
    assert repeat_plan
    for repeat in repeat_plan:
        repeat_meta = _as_str_object_dict(repeat.get("extra_metadata"))
        assert repeat_meta["candidate_snapshot_path"] == meta["candidate_snapshot_path"]
        assert repeat_meta["candidate_snapshot_as_of_date"] == "2026-07-14"
        assert repeat_meta["as_of_date"] == "2026-07-14"


def test_formal_context_binds_explicit_current_selector_candidate_snapshot(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    selector_version = "lgbm_ranker__current"
    candidate_path = "runtime_data/research/current_selector_candidate.json"
    candidate_snapshot_path = tmp_path / candidate_path
    candidate_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_snapshot_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-14",
                "stock_selector_version_id": selector_version,
                "stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"]}},
            }
        ),
        encoding="utf-8",
    )
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={},
        args=_build_args(
            formal_candidate_snapshot_path=candidate_path,
            formal_candidate_selector_version_id=selector_version,
        ),
        mode="formal",
        batch_id="batch",
        as_of_date="2026-07-14",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == candidate_path
    assert meta["expected_candidate_stock_selector_version_id"] == selector_version
    assert meta["selection_reuse_summary_line"] == "选股池=冻结 current selector selected_symbols"
    binding = _as_str_object_dict(meta.get("formal_candidate_snapshot_binding"))
    assert binding["source"] == "explicit_readonly_current_selector_snapshot"
    assert binding["expected_stock_selector_version_id"] == selector_version
    for repeat in repeat_plan:
        repeat_meta = _as_str_object_dict(repeat.get("extra_metadata"))
        assert repeat_meta["candidate_snapshot_path"] == candidate_path


def test_smoke_context_binds_explicit_current_selector_candidate_snapshot(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    candidate_path = "runtime_data/research/2026-07-24_stock_selection_by_trader.json"
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg={},
        args=_build_args(
            formal_candidate_snapshot_path=candidate_path,
            formal_candidate_selector_version_id="lgbm_ranker__current",
        ),
        mode="smoke",
        batch_id="batch",
        as_of_date="2026-07-24",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == candidate_path
    assert meta["expected_candidate_stock_selector_version_id"] == "lgbm_ranker__current"
    assert meta["registry_write_enabled"] is False
    assert meta["registry_write_disabled_reason"] == "smoke_mode_no_registry_write"
    assert repeat_plan


def test_smoke_context_auto_binds_same_date_canonical_candidate_history(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    candidate_path = (
        tmp_path
        / "runtime_data"
        / "candidate_history"
        / "2026-07-24_candidate_symbols_by_trader.json"
    )
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_path.write_text(
        json.dumps(
            {
                "request": {"as_of_date": "2026-07-24"},
                "candidate_symbols_by_trader": {
                    "stable": ["000001.SZ", "000002.SZ"]
                },
            }
        ),
        encoding="utf-8",
    )

    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={},
        args=_build_args(),
        mode="smoke",
        batch_id="batch_auto_candidate_history",
        as_of_date="2026-07-24",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == (
        "runtime_data/candidate_history/2026-07-24_candidate_symbols_by_trader.json"
    )
    assert meta["candidate_snapshot_as_of_date"] == "2026-07-24"
    binding = _as_str_object_dict(meta["research_candidate_snapshot_binding"])
    assert binding["status"] == "ready"
    assert binding["expected_as_of_date"] == "2026-07-24"
    assert repeat_plan


def test_formal_context_rejects_unpaired_explicit_candidate_binding(monkeypatch, tmp_path: Path) -> None:
    import pytest

    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="formal_candidate_snapshot_path"):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={},
            args=_build_args(formal_candidate_snapshot_path="runtime_data/research/current.json"),
            mode="formal",
            batch_id="batch",
            as_of_date="2026-07-14",
            reuse_selection_map={},
            compare_baseline_map={},
        )


def test_relative_cross_seed_prior_recovers_legacy_candidate_snapshot_date_from_selection(tmp_path: Path) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "as_of_date": "2026-07-16",
                    "seed": 101,
                    "repeat_group_id": "batch:explorer:formal",
                    "repeat_index": 1,
                },
                "selection": {
                    "candidate_snapshot_path": "runtime_data/candidate_history/2026-07-16_candidate_symbols_by_trader.json",
                    "candidate_snapshot_as_of_date": "2026-07-16",
                },
            }
        ),
        encoding="utf-8",
    )

    prior = helpers._build_relative_cross_seed_prior(
        result={
            "run_id": "prior-run",
            "artifact_id": "prior-artifact",
            "trader_type": "explorer",
            "manifest_path": str(manifest_path),
            "promotion_decision": {
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "promotion_metric_scope": "post_training_oos",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract",
                    },
                },
            },
        }
    )

    identity = _as_str_object_dict(prior.get("identity"))
    assert identity["candidate_snapshot_path"] == "runtime_data/candidate_history/2026-07-16_candidate_symbols_by_trader.json"
    assert identity["candidate_snapshot_as_of_date"] == "2026-07-16"


def test_formal_repeat_resume_loads_verified_seed1_without_mutating_source_run(tmp_path: Path, monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.chdir(tmp_path)
    run_id = "rl_trend_seed1"
    run_dir = tmp_path / "runtime_data" / "training_runs" / run_id
    compare_dir = run_dir / "policy_raw_compare" / "recheck_20260817"
    compare_dir.mkdir(parents=True)
    frozen_path = tmp_path / "runtime_data" / "tmp" / "frozen.json"
    frozen_path.parent.mkdir(parents=True, exist_ok=True)
    incumbent = {
        "artifact_id": "trend-incumbent",
        "manifest_path": "/app/runtime_data/training_runs/trend_incumbent/manifest.json",
    }
    registry = {"incumbents": {"trend": incumbent}}
    frozen_path.write_text(json.dumps(registry), encoding="utf-8")
    current_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    current_path.write_text(json.dumps(registry), encoding="utf-8")
    selection_path = run_dir / "selection_symbols.json"
    selection_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "trader_type": "trend",
                "as_of_date": "2026-08-14",
                "training_symbol_holdout_scope": "all_training_stages_v1",
            }
        ),
        encoding="utf-8",
    )
    request = {
        "run_id": run_id,
        "trader_type": "trend",
        "artifact_id": "trend-seed1",
        "as_of_date": "2026-08-14",
    }
    request_path = compare_dir / "policy_raw_compare_request.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    result = {
        "status": "ready",
        "winner": "challenger",
        "promotion_metric_scope": "post_training_oos",
        "request_path": str(request_path.as_posix()),
        "request_sha256": helpers._json_sha256(request),
        "challenger_artifact_id": "trend-seed1",
        "incumbent_artifact_id": "trend-incumbent",
        "compare_window_start": "2026-07-13",
        "compare_window_end": "2026-08-14",
        "account_seed_content_digest": "account-seed-v1",
        "selector_snapshot_content_digest": "selector-snapshot-v1",
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "rolling_research_account_evidence": {
            "status": "ok",
            "semantics_version": "account_epoch_events_continuous_t1_v1",
            "effective_execution_day_count": 25,
            "continuity_contract_digest": "continuity-v1",
        },
    }
    result_path = compare_dir / "policy_raw_compare_result.json"
    result_path.write_text(json.dumps(result), encoding="utf-8")
    metadata = {
        "schedule_mode": "formal",
        "repeat_group_id": "old-batch:trend:formal",
        "repeat_index": 1,
        "repeat_total": 2,
        "seed": 42,
        "registry_write_applied": False,
        "frozen_incumbent_registry_path": frozen_path.as_posix(),
        "frozen_incumbent_registry_batch_id": "old-batch",
        "selection_artifact_path": selection_path.as_posix(),
        "training_symbol_holdout_scope": "all_training_stages_v1",
        "promotion_decision": {"incumbent_artifact_id": "trend-incumbent"},
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "status": "completed",
                "trader_type": "trend",
                "as_of_date": "2026-08-14",
                "metadata": metadata,
                "selection": {},
                "metrics": {},
            }
        ),
        encoding="utf-8",
    )

    out = helpers._load_formal_repeat_resume_context(
        args=Namespace(
            resume_formal_repeat_run_id=run_id,
            resume_formal_repeat_policy_raw_result_path=result_path.as_posix(),
        ),
        mode="formal",
        traders=["trend"],
    )

    assert out["run_id"] == run_id
    assert out["repeat_group_id"] == "old-batch:trend:formal"
    assert out["primary_result"]["policy_raw_compare"]["winner"] == "challenger"
    assert out["policy_raw_request_sha256"] == result["request_sha256"]


def test_build_parallel_child_command_propagates_allow_diagnostic_schedule() -> None:
    args = _build_args(allow_diagnostic_schedule=True)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diag_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert "--allow-diagnostic-schedule" in out


def test_build_parallel_child_command_propagates_new_standard_precheck() -> None:
    args = _build_args()
    args.new_standard_precheck = True

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="smoke",
    )

    assert "--new-standard-precheck" in out


def test_build_parallel_child_command_propagates_explicit_pool_limits() -> None:
    args = _build_args(max_broad_symbols=24, max_fine_symbols=48)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-07-10",
        mode="formal",
    )

    assert out[out.index("--max-broad-symbols") + 1] == "24"
    assert out[out.index("--max-fine-symbols") + 1] == "48"


def test_build_parallel_child_command_propagates_research_action_space_family() -> None:
    args = _build_args(research_action_space_family="bucketed_target_position")

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-10",
        mode="smoke",
    )

    assert out[out.index("--research-action-space-family") + 1] == "bucketed_target_position"


def test_build_parallel_child_command_propagates_research_projection_mode() -> None:
    args = _build_args(
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1"
    )

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-10",
        mode="smoke",
    )

    assert out[out.index("--buy-execution-projection-mode") + 1] == (
        "research_lot_floor_projection_candidate_v1"
    )


def test_projection_mode_override_is_research_only() -> None:
    args = _build_args(
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1"
    )
    with pytest.raises(
        ValueError,
        match="buy_execution_projection_mode_requires_research_only_schedule",
    ):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={"formal_repeat_runs": 1},
            args=args,
            mode="formal",
            batch_id="formal_projection_rejected",
            as_of_date="2026-07-10",
            reuse_selection_map={},
            compare_baseline_map={},
        )

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 1},
        args=args,
        mode="smoke",
        batch_id="smoke_projection_allowed",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )
    assert meta["buy_execution_projection_mode"] == (
        "research_lot_floor_projection_candidate_v1"
    )
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False


def test_build_parallel_child_command_propagates_research_action_mean_init() -> None:
    args = _build_args(
        research_continuous_action_mean_init=0.25,
        research_continuous_action_log_std_init=-1.3862943611198906,
    )

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-28",
        mode="smoke",
    )

    assert out[out.index("--research-continuous-action-mean-init") + 1] == "0.25"
    assert float(
        out[out.index("--research-continuous-action-log-std-init") + 1]
    ) == -1.3862943611198906


def test_research_algorithm_seed_forces_single_research_run_and_propagates() -> None:
    args = _build_args(
        research_algorithm_seed=43,
        reuse_selection_from_run_id="stable=source_run",
    )
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 2},
        args=args,
        mode="formal",
        batch_id="seed_isolation",
        as_of_date="2026-08-19",
        reuse_selection_map={"stable": "source_run"},
        compare_baseline_map={},
    )
    command = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-08-19",
        mode="formal",
    )

    assert meta["research_algorithm_seed"] == 43
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert meta["selection_reuse_required"] is True
    assert len(repeat_plan) == 1
    assert command[command.index("--research-algorithm-seed") + 1] == "43"


def test_smoke_training_context_is_research_isolated() -> None:
    args = _build_args()

    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 1},
        args=args,
        mode="smoke",
        batch_id="smoke_isolation",
        as_of_date="2026-08-19",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["training_release_lane"] == "research_only"
    assert meta["research_only"] is True
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert meta["runtime_dir"].endswith("runtime_data/research/rl_training_batches/smoke_isolation/stable")
    assert repeat_plan[0]["extra_metadata"]["runtime_dir"] == meta["runtime_dir"]


def test_research_batch_runtime_uses_supplied_output_root(tmp_path: Path) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    args = Namespace(
        dry_run=False,
        inner_child_run=False,
        device="cpu",
        seed=42,
        max_parallel_traders=1,
    )
    isolated_root = tmp_path / "runtime_data" / "research" / "rl_training_batches" / "batch-1" / "batch"
    out = helpers._initialize_training_batch_runtime(
        mode="smoke",
        bid="batch-1",
        as_of_date="2026-08-19",
        args=args,
        traders=["stable"],
        training_preflight={"status": "ready"},
        publish_last=False,
        output_dir=isolated_root,
    )

    assert out["out_path"] == isolated_root / "batch-1.json"
    assert out["results"]["last_path"] == ""
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_training_batch").exists()


def test_build_active_task_payload_from_parallel_event_marks_remaining_wave_traders_active() -> None:
    out = _build_active_task_payload_from_parallel_event(
        event={
            "event": "trader_completed",
            "wave_index": 1,
            "wave_traders": ["stable", "trend"],
            "completed_traders": ["stable"],
            "remaining_traders": ["trend", "opportunistic"],
            "trader": "stable",
            "returncode": 0,
            "effective_max_parallel_traders": 2,
        },
        total_traders=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["completed_units"] == 1
    assert out["active_traders"] == ["trend"]
    assert out["last_event"] == "trader_completed"
    assert out["effective_max_parallel_traders"] == 2


def test_main_parallel_parent_publishes_live_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":730,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":50000,"stage2_timesteps":20000},'
            '"trend":{"window_days":730,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":50000,"stage2_timesteps":20000}}\n'
        ),
        encoding="utf-8",
    )
    _write_test_incumbent_registry(tmp_path, ["stable", "trend"])

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {
            "ready": True,
            "status": "ready",
            "effective_source": "cache_hit",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    def _fake_run_trader_batches(**kwargs):
        callback = kwargs.get("progress_callback")
        assert callback is not None
        callback(
            {
                "event": "wave_started",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": [],
                "remaining_traders": ["stable", "trend"],
                "effective_max_parallel_traders": 2,
            }
        )
        callback(
            {
                "event": "trader_completed",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": ["stable"],
                "remaining_traders": ["trend"],
                "trader": "stable",
                "returncode": 0,
                "wall_seconds": 1.0,
                "effective_max_parallel_traders": 2,
            }
        )
        return {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"traders": ["stable", "trend"]}],
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {"returncode": 0, "wall_seconds": 1.0, "command": ["python"]},
                "trend": {"returncode": 0, "wall_seconds": 1.0, "command": ["python"]},
            },
        }

    monkeypatch.setattr(mod, "run_trader_batches", _fake_run_trader_batches)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert len(upserts) >= 3
    payload = _as_str_object_dict(upserts[0].get("payload"))
    assert payload["last_event"] == "batch_started"
    assert payload["progress_pct"] == 0.0
    assert payload["eta_seconds"] is None
    assert payload["targets"] == ["stable", "trend"]
    detail = _as_str_object_dict(payload.get("last_event_detail"))
    summary = _as_str_object_dict(detail.get("training_preflight_summary"))
    assert summary["index_daily_status"] == "ready"
    assert summary["market_env_ready"] is True
    assert summary["market_env_effective_source"] == "cache_hit"
    assert summary["ohlcv_prewarm_status"] == "ready"
    assert summary["ohlcv_prewarm_requested_symbols"] == 240
    assert summary["ohlcv_prewarm_loaded_symbols"] == 235
    wave_started_payload = _as_str_object_dict(upserts[1].get("payload"))
    assert wave_started_payload["last_event"] == "wave_started"
    assert wave_started_payload["active_traders"] == ["stable", "trend"]
    assert wave_started_payload["effective_max_parallel_traders"] == 2
    trader_completed_payload = _as_str_object_dict(upserts[2].get("payload"))
    assert trader_completed_payload["last_event"] == "trader_completed"
    assert trader_completed_payload["completed_units"] == 1
    assert trader_completed_payload["active_traders"] == ["trend"]
    assert len(removes) == 1


def test_main_parallel_child_failure_marks_batch_failed(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":730,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"trend":{"window_days":730,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    child_batch_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "child_stable.json"
    child_batch_path.parent.mkdir(parents=True, exist_ok=True)
    child_batch_path.write_text(
        json.dumps(
            {
                "batch_id": "child_stable",
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "result": {"run_id": "rl_stable_child"},
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_run_trader_batches(**kwargs):
        callback = kwargs.get("progress_callback")
        assert callback is not None
        callback(
            {
                "event": "trader_completed",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": ["stable"],
                "remaining_traders": ["trend"],
                "trader": "stable",
                "returncode": 0,
                "wall_seconds": 1.0,
                "effective_max_parallel_traders": 2,
            }
        )
        return {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"traders": ["stable", "trend"]}],
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "wall_seconds": 1.0,
                    "command": ["python"],
                    "stdout": json.dumps(
                        {
                            "status": "success",
                            "batch_id": "child_stable",
                            "result_path": child_batch_path.as_posix(),
                        },
                        ensure_ascii=False,
                    ),
                },
                "trend": {
                    "returncode": 7,
                    "wall_seconds": 2.0,
                    "command": ["python"],
                    "stderr": "training child failed",
                },
            },
        }

    monkeypatch.setattr(mod, "run_trader_batches", _fake_run_trader_batches)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    parent_batches = [
        path for path in batch_files if json.loads(path.read_text(encoding="utf-8")).get("batch_id") != "child_stable"
    ]
    assert len(parent_batches) == 1
    payload = json.loads(parent_batches[0].read_text(encoding="utf-8"))
    assert payload["status"] == "failed"
    assert payload["reason"] == "child_batch_failed"
    assert "cloud_review_training_post_eval" not in payload
    assert payload["results_by_trader_type"]["stable"]["status"] == "done"
    assert payload["results_by_trader_type"]["trend"]["status"] == "planned"

    child_batches = payload["execution"]["child_batches"]
    assert child_batches[0]["trader"] == "stable"
    assert child_batches[0]["child_batch_id"] == "child_stable"
    assert child_batches[1]["trader"] == "trend"
    assert child_batches[1]["returncode"] == 7
    assert child_batches[1]["stderr"] == "training child failed"

    last_payload = json.loads(
        (tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json").read_text(encoding="utf-8")
    )
    assert last_payload["batch_id"] == payload["batch_id"]
    assert last_payload["status"] == "failed"
    assert last_payload["reason"] == "child_batch_failed"
    assert last_payload["_pointer_kind"] == "latest_pointer"
    assert last_payload["_pointer_scope"] == "rl_training_batch"
    assert last_payload["_pointer_target_id"] == payload["batch_id"]
    assert last_payload["_pointer_target_path"].endswith(".json")


def test_main_serial_parent_publishes_live_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": f"rl_{kwargs['trader_type']}_test_1",
            "manifest_path": f"runtime_data/training_runs/rl_{kwargs['trader_type']}_test_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    events = [_as_str_object_dict(item.get("payload")) for item in upserts]
    event_names = [str(item.get("last_event") or "") for item in events]
    assert event_names == [
        "batch_started",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
    ]
    batch_started_payload = events[0]
    assert batch_started_payload["last_event"] == "batch_started"
    stable_started_payload = events[1]
    assert stable_started_payload["last_event"] == "trader_started"
    assert stable_started_payload["active_traders"] == ["stable"]
    assert stable_started_payload["completed_units"] == 0
    stable_repeat_started_payload = events[2]
    assert stable_repeat_started_payload["last_event"] == "repeat_started"
    stable_completed_payload = events[4]
    assert stable_completed_payload["last_event"] == "trader_completed"
    assert stable_completed_payload["active_traders"] == ["trend"]
    assert stable_completed_payload["completed_units"] == 1
    trend_completed_payload = events[8]
    assert trend_completed_payload["last_event"] == "trader_completed"
    assert trend_completed_payload["active_traders"] == []
    assert trend_completed_payload["completed_units"] == 2
    assert len(removes) == 1


def test_run_serial_trader_training_batches_defaults_repeat_window_to_80_when_repeat_meta_missing_window(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []
    market_env_judge = object()

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: market_env_judge)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "artifact_id": f"artifact_for_{(kwargs.get('result') or {}).get('run_id') or ''}",
            "manifest_path": str((kwargs.get("result") or {}).get("manifest_path") or ""),
            "selection_artifact_path": "runtime_data/selection/reused_pool.json",
            "selection_reuse_run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(
        helpers,
        "merge_best_repeat_candidate_reports",
        lambda **kwargs: dict(kwargs.get("candidate_reports") or {}),
    )
    monkeypatch.setattr(helpers, "_build_repeat_result_entry", lambda **kwargs: {"result": "ok", **kwargs})
    monkeypatch.setattr(helpers, "_summarize_training_repeat_results", lambda **kwargs: {"summary": "ok", **kwargs})

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                }
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    assert len(call_log) == 1
    assert call_log[0]["window_days"] == 80
    assert call_log[0]["market_env_judge"] is market_env_judge


def test_run_serial_trader_training_batches_uses_best_repeat_as_canonical_result(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    run_ids = ["rl_stable_repeat_1", "rl_stable_repeat_2"]

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        run_id = run_ids.pop(0)
        return {
            "success": True,
            "run_id": run_id,
            "trader_type": "stable",
            "artifact_id": f"artifact_for_{run_id}",
            "manifest_path": f"runtime_data/training_runs/{run_id}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "artifact_id": f"artifact_for_{(kwargs.get('result') or {}).get('run_id') or ''}",
            "manifest_path": str((kwargs.get("result") or {}).get("manifest_path") or ""),
            "selection_artifact_path": "runtime_data/selection/reused_pool.json",
            "selection_reuse_run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(
        helpers,
        "_build_repeat_result_entry",
        lambda **kwargs: {
            "repeat_index": int((kwargs.get("repeat_item") or {}).get("repeat_index") or 0),
            "repeat_selection_mode": str((kwargs.get("repeat_item") or {}).get("repeat_selection_mode") or ""),
            "result": dict(kwargs.get("result") or {}),
        },
    )
    monkeypatch.setattr(
        helpers,
        "_summarize_training_repeat_results",
        lambda **kwargs: {
            "best_repeat_run_id": "rl_stable_repeat_2",
            "repeat_runs_planned": len(kwargs.get("repeat_plan") or []),
            "repeat_runs_completed": len(kwargs.get("repeat_results") or []),
        },
    )

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                },
                {
                    "repeat_index": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {"repeat_index": 2},
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    results_by_trader_type = _as_str_object_dict(results.get("results_by_trader_type"))
    node = _as_str_object_dict(results_by_trader_type.get("stable"))
    result = _as_str_object_dict(node.get("result"))
    assert str(result.get("run_id") or "") == "rl_stable_repeat_2"
    assert len(call_log) == 2
    second_meta = _as_str_object_dict(call_log[1].get("extra_metadata"))
    assert second_meta["selection_artifact_path"] == "runtime_data/selection/reused_pool.json"
    assert second_meta["selection_reuse_run_id"] == "rl_stable_repeat_1"
    assert "force_continue_artifact_id" not in second_meta
    assert "force_continue_manifest_path" not in second_meta
    assert "force_continue_source" not in second_meta


def test_run_serial_trader_training_batches_skips_same_pool_repeat_without_verified_selection_source(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "trader_type": "stable",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "metrics": {
                "compare": {
                    "challenger_summary": {
                        "quality_gate_passed": False,
                        "evidence_gate_passed": True,
                    }
                }
            },
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(helpers, "build_repeat_selection_reuse_overrides_from_candidate_reports", lambda **kwargs: {})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": "rl_stable_repeat_1",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "quality_gate_passed": False,
            "evidence_gate_passed": True,
        },
    )
    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                },
                {
                    "repeat_index": 2,
                    "repeat_total": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {"repeat_index": 2},
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    results_by_trader_type = _as_str_object_dict(results.get("results_by_trader_type"))
    node = _as_str_object_dict(results_by_trader_type.get("stable"))
    repeat_results = node.get("repeat_results")
    repeat_summary = _as_str_object_dict(node.get("repeat_summary"))

    assert len(call_log) == 1
    assert node.get("status") == "done"
    assert isinstance(repeat_results, list)
    assert len(repeat_results) == 2
    skipped = _as_str_object_dict(repeat_results[1])
    skipped_result = _as_str_object_dict(skipped.get("result"))
    assert skipped.get("status") == "skipped"
    assert skipped.get("skip_reason") == "same_pool_reuse_source_missing"
    assert skipped_result.get("status") == "skipped"
    assert repeat_summary.get("repeat_runs_planned") == 2
    assert repeat_summary.get("repeat_runs_completed") == 2


def test_run_serial_trader_training_batches_skips_confirmation_seed_when_primary_paired_compare_fails(
    monkeypatch,
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "trader_type": "stable",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "promotion_decision": {
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "incumbent",
                },
            },
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: object())
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {"selection_artifact_path": "runtime_data/selection/reused_pool.json"},
    )

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {
                        "repeat_index": 1,
                        "schedule_mode": "formal",
                        "formal_repeat_confirmation_required": True,
                    },
                },
                {
                    "repeat_index": 2,
                    "repeat_total": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {
                        "repeat_index": 2,
                        "schedule_mode": "formal",
                        "formal_repeat_confirmation_required": True,
                    },
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    node = _as_str_object_dict(_as_str_object_dict(results.get("results_by_trader_type")).get("stable"))
    repeat_results = node.get("repeat_results")
    assert len(call_log) == 1
    assert isinstance(repeat_results, list)
    skipped = _as_str_object_dict(repeat_results[1])
    assert skipped.get("status") == "skipped"
    assert skipped.get("skip_reason") == "primary_paired_policy_raw_compare_not_passed"


def test_primary_formal_repeat_requires_policy_raw_challenger_winner_and_account_contract() -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    result = {
        "success": True,
        "promotion_decision": {
            "policy_raw_compare": {
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "post_training_oos",
                "incumbent_artifact_id": "incumbent-artifact",
                "compare_window_start": "2026-07-13",
                "compare_window_end": "2026-08-14",
                "account_seed_content_digest": "account-seed-v1",
                "selector_snapshot_content_digest": "selector-snapshot-v1",
                "account_seed_contract_version": (
                    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                ),
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract",
                },
            },
        },
    }

    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is True
    for field in (
        "incumbent_artifact_id",
        "compare_window_start",
        "compare_window_end",
        "account_seed_content_digest",
        "selector_snapshot_content_digest",
    ):
        missing_identity = json.loads(json.dumps(result))
        missing_identity["promotion_decision"]["policy_raw_compare"][field] = ""
        assert (
            helpers._primary_policy_raw_repeat_preliminary_passed(
                result=missing_identity
            )
            is False
        )
    result["promotion_decision"]["policy_raw_compare"].pop(
        "rolling_research_account_evidence"
    )
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False
    result["promotion_decision"]["policy_raw_compare"][
        "rolling_research_account_evidence"
    ] = {
        "status": "ok",
        "semantics_version": "account_epoch_events_continuous_t1_v1",
        "effective_execution_day_count": 25,
        "continuity_contract_digest": "continuous-account-contract",
    }
    result["promotion_decision"]["policy_raw_compare"]["account_seed_contract_version"] = ""
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False
    result["promotion_decision"]["policy_raw_compare"][
        "account_seed_contract_version"
    ] = POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
    result["promotion_decision"]["policy_raw_compare"]["winner"] = "incumbent"
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False


def test_resolve_batch_input_context_merges_schedule_compare_baseline_map(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    captured: dict[str, object] = {}

    def _fake_build_training_preflight_or_blocked(**kwargs):
        captured["compare_baseline_map"] = dict(kwargs.get("compare_baseline_map") or {})
        return {"status": "ready"}, None

    monkeypatch.setattr(helpers, "_latest_snapshot_trade_date_ymd_from_receipts", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_ymd_to_iso", lambda ymd: None)
    monkeypatch.setattr(helpers, "_parse_reuse_selection_mapping", lambda raw, traders: {})
    monkeypatch.setattr(helpers, "_parse_run_id_mapping", lambda raw, traders, arg_name: {})
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", _fake_build_training_preflight_or_blocked)

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date="2026-06-26"),
        sched={
            "trend": {
                "compare_baseline_run_id": "rl_trend_20260630_143434_44086",
            }
        },
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_schedule_baseline",
    )

    assert out["compare_baseline_map"] == {"trend": "rl_trend_20260630_143434_44086"}
    assert captured["compare_baseline_map"] == {"trend": "rl_trend_20260630_143434_44086"}


def test_resolve_batch_input_context_uses_latest_stock_selection_when_receipt_missing(
    monkeypatch,
    tmp_path,
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-07-01_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    (snapshot_root / "2026-07-02_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    captured: dict[str, object] = {}

    def _fake_build_training_preflight_or_blocked(**kwargs):
        captured["as_of_date"] = str(kwargs.get("as_of_date") or "")
        return {"status": "ready"}, None

    monkeypatch.setattr(helpers, "_latest_snapshot_trade_date_ymd_from_receipts", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_ymd_to_iso", lambda ymd: None)
    monkeypatch.setattr(helpers, "_parse_reuse_selection_mapping", lambda raw, traders: {})
    monkeypatch.setattr(helpers, "_parse_run_id_mapping", lambda raw, traders, arg_name: {})
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", _fake_build_training_preflight_or_blocked)

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date=""),
        sched={"trend": {}},
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_stock_selection_date",
    )

    assert out["as_of_date"] == "2026-07-02"
    assert out["auto_stock_selection_as_of_date"] == "2026-07-02"
    assert out["as_of_date_source"] == "stock_selection_history"
    assert captured["as_of_date"] == "2026-07-02"


def test_resolve_batch_input_context_blocks_without_authoritative_date(
    monkeypatch,
    tmp_path,
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(helpers, "_latest_snapshot_trade_date_ymd_from_receipts", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_ymd_to_iso", lambda ymd: None)
    monkeypatch.setattr(helpers, "_latest_stock_selection_history_as_of_date", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_parse_reuse_selection_mapping", lambda raw, traders: {})
    monkeypatch.setattr(helpers, "_parse_run_id_mapping", lambda raw, traders, arg_name: {})

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date=""),
        sched={"trend": {}},
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_missing_date",
    )

    assert out["as_of_date"] == ""
    assert out["as_of_date_source"] == "unavailable"
    assert out["training_preflight"]["status"] == "blocked"
    assert out["blocked_preflight_payload"]["reason"] == "training_as_of_date_unresolved"


def test_latest_snapshot_trade_date_ignores_unit_test_receipt(tmp_path) -> None:
    receipts_dir = tmp_path / "runtime_data" / "tmp" / "run_receipts"
    receipts_dir.mkdir(parents=True)
    actual_receipt = receipts_dir / "20260710T010000Z__trad_data_unified_snapshot_refresh__x__finish__actual.json"
    actual_receipt.write_text(
        json.dumps({"payload": {"latest_stock_daily_ymd": "20260710", "refresh_reason": "scheduled_refresh"}}),
        encoding="utf-8",
    )
    test_receipt = receipts_dir / "20260712T010000Z__trad_data_unified_snapshot_refresh__x__finish__test.json"
    test_receipt.write_text(
        json.dumps(
            {
                "payload": {
                    "latest_stock_daily_ymd": "20260323",
                    "refresh_reason": "unit_test_refresh",
                    "source": "/tmp/pytest-of-root/test_snapshot",
                }
            }
        ),
        encoding="utf-8",
    )

    assert _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir) == "20260710"


def test_main_serial_parent_publishes_repeat_level_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    _write_test_incumbent_registry(tmp_path, ["stable"])

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        repeat_index = int((kwargs.get("extra_metadata") or {}).get("repeat_index") or len(call_log))
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_repeat_{repeat_index}",
            "manifest_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {
                "decision": "keep_incumbent",
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "promotion_metric_scope": "post_training_oos",
                    "incumbent_artifact_id": "incumbent-artifact",
                    "compare_window_start": "2026-03-01",
                    "compare_window_end": "2026-03-22",
                    "account_seed_content_digest": "account-seed-v1",
                    "selector_snapshot_content_digest": "selector-snapshot-v1",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract",
                    },
                },
            },
        }

    _patch_scheduled_training_job(monkeypatch, mod, _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    events = [_as_str_object_dict(item.get("payload")) for item in upserts]
    event_names = [str(item.get("last_event") or "") for item in events]
    assert event_names == [
        "batch_started",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
    ]
    first_repeat_started = events[2]
    assert first_repeat_started["active_traders"] == ["stable"]
    first_repeat_detail = _as_str_object_dict(first_repeat_started.get("last_event_detail"))
    assert first_repeat_detail["repeat_index"] == 1
    assert first_repeat_detail["repeat_total"] == 2
    assert first_repeat_detail["completed_repeats"] == 0
    assert first_repeat_detail["remaining_repeats"] == 1
    second_repeat_completed = events[5]
    second_repeat_completed_detail = _as_str_object_dict(second_repeat_completed.get("last_event_detail"))
    assert second_repeat_completed_detail["repeat_index"] == 2
    assert second_repeat_completed_detail["completed_repeats"] == 2
    assert second_repeat_completed_detail["remaining_repeats"] == 0
    trader_completed_payload = events[6]
    assert trader_completed_payload["completed_units"] == 1
    assert trader_completed_payload["active_traders"] == []
    assert len(removes) == 1


def test_main_current_formal_baseline_align_repeat_stays_same_pool_but_does_not_continue_model(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"formal_repeat_selection_mode":"same_pool","stage1_timesteps":1000,"stage2_timesteps":500,'
            '"request_source":"goal_current_formal_baseline_align",'
            '"request_purpose":"explorer_same_day_current_formal_baseline_evidence"}}\n'
        ),
        encoding="utf-8",
    )
    baseline_manifest = (
        tmp_path
        / "runtime_data"
        / "training_runs"
        / "rl_explorer_20260620_085646_8276"
        / "manifest.json"
    )
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_explorer_20260620_085646_8276",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "incumbents": {
                    "explorer": {
                        "artifact_id": "incumbent-artifact",
                        "manifest_path": f"/app/{baseline_manifest.relative_to(tmp_path).as_posix()}",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "upsert_active_training_task", lambda **kwargs: dict(kwargs.get("payload") or {}))
    monkeypatch.setattr(mod, "remove_active_training_task", lambda **kwargs: None)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        repeat_meta = _as_str_object_dict(kwargs.get("extra_metadata"))
        repeat_index = int(repeat_meta.get("repeat_index") or len(call_log))
        trader_type = str(kwargs["trader_type"])
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_repeat_{repeat_index}",
            "artifact_id": f"artifact_{repeat_index}",
            "manifest_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/manifest.json",
            "selection_artifact_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/selection_symbols.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {
                "decision": "keep_incumbent",
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "promotion_metric_scope": "post_training_oos",
                    "incumbent_artifact_id": "incumbent-artifact",
                    "compare_window_start": "2026-06-01",
                    "compare_window_end": "2026-06-20",
                    "account_seed_content_digest": "account-seed-v1",
                    "selector_snapshot_content_digest": "selector-snapshot-v1",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract",
                    },
                },
            },
        }

    _patch_scheduled_training_job(monkeypatch, mod, _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-06-20",
            "--reuse-selection-from-run-id",
            "rl_explorer_20260620_085646_8276",
            "--compare-baseline-run-id",
            "rl_explorer_20260620_085646_8276",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert len(call_log) == 2
    first_meta = _as_str_object_dict(call_log[0].get("extra_metadata"))
    second_meta = _as_str_object_dict(call_log[1].get("extra_metadata"))
    assert bool(first_meta.get("disable_incumbent_continue")) is True
    assert bool(second_meta.get("disable_incumbent_continue")) is True
    assert str(first_meta.get("selection_reuse_run_id") or "") == "rl_explorer_20260620_085646_8276"
    assert str(second_meta.get("selection_reuse_run_id") or "") == "rl_explorer_20260620_085646_8276"
    assert "force_continue_artifact_id" not in second_meta
    assert "force_continue_manifest_path" not in second_meta
    assert "force_continue_source" not in second_meta


def test_main_inner_child_run_does_not_publish_active_task(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert upserts == []
    assert removes == []


def test_main_inner_child_run_writes_finished_at_utc(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "finished"
    assert isinstance(payload.get("finished_at_utc"), str)
    assert payload["finished_at_utc"].endswith("Z")


def test_main_marks_started_batch_interrupted_and_clears_active_task(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    def _raise_interrupt(**_kwargs: object) -> object:
        raise KeyboardInterrupt("test_interrupt")

    monkeypatch.setattr(mod, "upsert_active_training_task", _fake_upsert_active_training_task)
    monkeypatch.setattr(mod, "remove_active_training_task", _fake_remove_active_training_task)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    _patch_scheduled_training_job(monkeypatch, mod, _raise_interrupt)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 130
    assert '"status": "interrupted"' in capsys.readouterr().out

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "interrupted"
    assert payload["reason"] == "interrupted_by_signal_or_keyboard_interrupt"
    assert payload["interruption"] == {"message": "test_interrupt"}
    assert len(removes) == 1
    event_payloads = [_as_str_object_dict(item.get("payload")) for item in upserts]
    assert event_payloads[-1]["status"] == "interrupted"


def test_main_marks_started_batch_failed_on_runtime_error_and_clears_active_task(
    monkeypatch,
    tmp_path,
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    def _raise_runtime_error(**_kwargs: object) -> object:
        raise RuntimeError("formal_candidate_snapshot_selector_version_required")

    monkeypatch.setattr(mod, "upsert_active_training_task", _fake_upsert_active_training_task)
    monkeypatch.setattr(mod, "remove_active_training_task", _fake_remove_active_training_task)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    _patch_scheduled_training_job(monkeypatch, mod, _raise_runtime_error)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
        ],
    )

    with pytest.raises(RuntimeError, match="formal_candidate_snapshot_selector_version_required"):
        mod.main()

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "failed"
    assert payload["reason"] == "formal_candidate_snapshot_selector_version_required"
    assert isinstance(payload.get("finished_at_utc"), str)
    assert payload["finished_at_utc"].endswith("Z")
    assert len(removes) == 1
    event_payloads = [_as_str_object_dict(item.get("payload")) for item in upserts]
    assert event_payloads[-1]["status"] == "failed"

    last_payload = json.loads(
        (tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json").read_text(encoding="utf-8")
    )
    assert last_payload["status"] == "failed"
    assert last_payload["reason"] == "formal_candidate_snapshot_selector_version_required"


def test_main_inner_child_run_does_not_overwrite_batch_last(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text('{"batch_id":"outer_parent","status":"running"}\n', encoding="utf-8")

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["batch_id"] == "outer_parent"
    assert last_payload["status"] == "running"


def test_main_diagnostic_schedule_does_not_overwrite_last_pointers(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool_paired_control"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_diag_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_diag_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "research" / "rl_training_batches"
    batch_files = sorted(batch_dir.glob("*/batch/*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_formal_evidence_batch_does_not_overwrite_last_pointers(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"request_source":"goal_current_formal_baseline_align",'
            '"request_purpose":"explorer_same_day_current_formal_baseline_evidence"}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_explorer_formal_evidence_finished",
            "manifest_path": "runtime_data/training_runs/rl_explorer_formal_evidence_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_manual_compat_child_batch_without_request_purpose_does_not_overwrite_last_pointers(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"__manual_compat_training__":{"enabled":true,"selected_traders":["explorer"],'
            '"formal_repeat_runs":1,"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"eval_episodes":5,"base_seed":42,"pass_index":1,"pass_seed":42,'
            '"pass_seed_stride":1000,"disable_shadow_reset":true,"disable_incumbent_continue":true}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_explorer_manual_compat_child_finished",
            "manifest_path": "runtime_data/training_runs/rl_explorer_manual_compat_child_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_inner_child_run_records_training_preflight(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"market_env_index_symbol":"399006.SZ",'
            '"market_env_lookback_days":160}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 4,
            "oldest_trade_date": "20260318",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "reason": "inner_child_run",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_preflight",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_preflight/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    training_preflight = dict(payload.get("training_preflight") or {})
    assert training_preflight["facts_only"] is True
    assert training_preflight["index_daily"]["status"] == "ready"
    assert training_preflight["market_env_daily_facts"]["status"] == "skipped"
    assert training_preflight["market_env_cache_targets"]["index_symbols"] == ["399006.SZ"]
    assert training_preflight["market_env_cache_targets"]["lookback_days"] == 160
    assert training_preflight["plan_input_consistency"]["status"] == "skipped"
    assert training_preflight["plan_input_consistency"]["refresh_status"] == "skipped_inner_child_run"
    assert training_preflight["stock_selection_quality_quickcheck"]["status"] == "skipped"
    assert training_preflight["ohlcv_prewarm"]["status"] == "skipped"
    summary = dict(training_preflight.get("summary") or {})
    assert summary["market_env_ready"] is False
    assert summary["market_env_effective_source"] == "inner_child_run"
    assert summary["plan_input_consistency_status"] == "skipped"
    assert summary["plan_input_consistency_refresh_status"] == "skipped_inner_child_run"
    assert summary["selector_quality_quickcheck_status"] == "skipped"
    assert summary["selector_quality_quickcheck_severe_trader_count"] == 0
    assert summary["ohlcv_prewarm_status"] == "skipped"


def test_main_blocks_tmp_diagnostic_schedule_without_allow_flag(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "diagnostic_schedule_requires_allow_flag" in out


def test_main_allows_tmp_diagnostic_schedule_with_allow_flag(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_blocks_regular_schedule_when_shadow_reset_enabled(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"shadow_reset_enabled":true}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "trend",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "shadow_reset_requires_explicit_diagnostic_tool" in out


def test_main_allows_shadow_reset_only_for_explicit_diagnostic_schedule(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "shadow_diag.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"shadow_reset_diagnostic",'
            '"shadow_reset_diagnostic_allowed":true},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"shadow_reset_enabled":true}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/shadow_diag.json",
            "--trader-types",
            "trend",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_dry_run_does_not_write_batch_homogeneity_or_receipt_artifacts(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out
    payload = json.loads(out)
    assert payload["dry_run"] is True
    assert payload["result_path"] == ""
    assert payload["planned_result_path"].endswith(
        "rl_training_batches/" + payload["batch_id"] + "/batch/" + payload["batch_id"] + ".json"
    )
    assert not (tmp_path / "runtime_data" / "research" / "rl_training_batches").exists()
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_training_batch").exists()
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity").exists()
    receipts = tmp_path / "runtime_data" / "run_receipts"
    assert not receipts.exists()


def test_regression_dry_run_does_not_create_regression_artifacts(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    calls: list[tuple[str, str]] = []

    def _fake_run_one_batch(*, mode: str, bid: str) -> dict[str, object]:
        calls.append((mode, bid))
        return {"dry_run": True, "batch_id": bid}

    args = Namespace(dry_run=True)
    assert (
        mod._run_regression_mode(
            args=args,
            traders=["trend"],
            as_of_date="2026-09-18",
            run_one_batch=_fake_run_one_batch,
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert [mode for mode, _ in calls] == ["smoke", "formal"]
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_reward_regression").exists()


def test_main_allows_nonformal_observation_only_for_research_diagnostic_schedule(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "observation_candidate.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"research_only":true},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v11_global_market_env_candidate"}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/observation_candidate.json",
            "--trader-types",
            "trend",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_blocks_schedule_when_formal_observation_schema_mismatches(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v9_sector13"}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "formal_observation_schema_mismatch" in out
    assert "stable=d1_observation_v9_sector13" in out
    assert f"formal_compat_default={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}" in out


def test_main_accepts_opportunistic_v11_as_trader_formal_schema(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"opportunistic":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v11_global_market_env_candidate"}}\n'
        ),
        encoding="utf-8",
    )
    last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text('{"batch_id":"existing_formal","status":"finished"}\n', encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "opportunistic",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out
    assert json.loads(last_path.read_text(encoding="utf-8")) == {
        "batch_id": "existing_formal",
        "status": "finished",
    }
