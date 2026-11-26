"""
文件路径：tests/unit/tools/test_rl_training_schedule_commands_preflight.py
文件名：test_rl_training_schedule_commands_preflight.py
文件职责：验证正式 RL schedule CLI 的命令组装、输入上下文与 preflight。
"""

import json
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS,
)
from tools.run_rl_training_from_schedule import (
    _build_curriculum_window_design_preflight,
    _build_formal_reference_selector_snapshot_preflight_block,
    _build_frozen_optuna_effective_config,
    _build_frozen_optuna_handoff_block,
    _build_parser,
    _build_prewarm_trader_symbol_inputs,
    _build_research_action_space_override_block,
    _build_stock_selection_quality_quickcheck,
    _build_trader_plan_context,
    _build_training_preflight_summary,
    _extract_child_batch_payload,
    _parse_batch_stdout,
    _prewarm_ohlcv_cache_for_batch,
    _uses_explicit_current_selector_snapshot_binding,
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
        "research_continuous_action_mean_init": None,
        "research_continuous_action_log_std_init": None,
        "allow_diagnostic_schedule": False,
        "smoke_eval_episodes": 1,
        "smoke_stage1_timesteps": 512,
        "smoke_stage2_timesteps": 256,
        "smoke_invalid_action_penalty": None,
        "trader_types": "stable,trend",
        "max_parallel_traders": 2,
        "max_broad_symbols": None,
        "max_fine_symbols": None,
    }
    payload.update(overrides)
    return Namespace(**payload)


@pytest.mark.parametrize("authority", ["research_flag", "research_lane", "diagnostic", "schedule_research", "smoke", "formal"])
def test_cli_release_identity_respects_explicit_research_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, authority: str,
) -> None:
    from share.contracts.model_version_contracts import get_formal_rl_observation_schema_version

    monkeypatch.chdir(tmp_path)
    formal_schema = get_formal_rl_observation_schema_version("stable")
    cfg: dict[str, object] = {"formal_repeat_runs": 2, "observation_schema_version": formal_schema}
    schedule_meta: dict[str, object] = {}
    if authority == "research_flag":
        cfg["research_only"] = True
    elif authority == "research_lane":
        cfg["training_release_lane"] = "research_only"
    elif authority == "diagnostic":
        cfg["diagnostic_only"] = True
    elif authority == "schedule_research":
        schedule_meta["research_only"] = True
    mode = "smoke" if authority == "smoke" else "formal"
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable", cfg=cfg, args=_build_args(observation_profile=""), mode=mode,
        batch_id="release_authority", as_of_date="2026-10-19", reuse_selection_map={},
        compare_baseline_map={}, schedule_meta=schedule_meta,
    )
    assert meta["observation_schema_version"] == formal_schema
    assert meta["observation_profile"] == formal_schema
    assert meta["training_release_lane"] == ("formal_challenger" if authority == "formal" else "research_only")
    if mode == "formal":
        assert meta["formal_observation_contract_required"] is True
    if authority != "formal":
        assert meta["registry_write_enabled"] is False
        assert meta["disable_incumbent_continue"] is True
        assert meta["research_only"] is True
        assert meta["runtime_dir"] == "runtime_data/research/rl_training_batches/release_authority/stable"
        assert all(item["extra_metadata"]["registry_write_enabled"] is False for item in repeat_plan)
    else:
        assert repeat_plan[0]["extra_metadata"]["registry_write_enabled"] is False
        assert repeat_plan[1]["extra_metadata"]["registry_write_enabled"] is True


def test_parser_does_not_override_schedule_observation_schema_with_compat_profile() -> None:
    args = _build_parser().parse_args([])

    assert args.observation_profile == ""


@pytest.mark.parametrize("argv", [["--oos-run-dir", "missing"], ["--oos-evaluation-end-date", "2026-09-30"], ["--execute-oos-recheck"],
                                 ["--oos-run-dir", "missing", "--oos-evaluation-end-date", "2026-09-30", "--execute-oos-recheck", "--dry-run"]])
def test_oos_cli_invalid_arguments_never_start_training(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.setattr(mod.sys, "argv", ["rl-cli", *argv])
    monkeypatch.setattr(mod, "_load_schedule_and_selected_traders", lambda *_: pytest.fail("OOS must not initialize training"))
    monkeypatch.setattr(mod, "build_policy_raw_oos_recheck_request", lambda **_: pytest.fail("invalid arguments must not prepare"))
    assert mod.main() == 2


@pytest.mark.parametrize("execute", [False, True])
def test_oos_cli_dispatches_without_training_or_formal_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, execute: bool) -> None:
    from tools import run_rl_training_from_schedule as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "candidate"
    request_path = run_dir / "policy_raw_compare" / "oos_recheck_test" / "policy_raw_compare_request.json"
    calls: list[bool] = []
    released: list[bool] = []

    def _prepare(**kwargs: object) -> dict[str, object]:
        calls.append(bool(kwargs["dry_run"]))
        return {"status": "preflight_ready" if kwargs["dry_run"] else "planned", "request_path": str(request_path),
                "trader_type": "trend", "artifact_id": "candidate"}

    def _execute(**kwargs: object) -> dict[str, object]:
        assert kwargs == {"runtime_dir": tmp_path / "runtime_data", "request_path": request_path, "trader_type": "trend", "artifact_id": "candidate"}
        return {"status": "ready", "promotion_metric_scope": "post_training_oos"}

    monkeypatch.setattr(mod.sys, "argv", ["rl-cli", "--oos-run-dir", str(run_dir), "--oos-evaluation-end-date", "2026-09-30", *(["--execute-oos-recheck"] if execute else [])])
    monkeypatch.setattr(mod, "_load_schedule_and_selected_traders", lambda *_: pytest.fail("OOS must not initialize training"))
    monkeypatch.setattr(mod, "build_policy_raw_oos_recheck_request", _prepare)
    monkeypatch.setattr(mod, "try_acquire_process_lock", lambda **_: SimpleNamespace(release=lambda: released.append(True)) if execute else pytest.fail("preflight must not create lock"))
    monkeypatch.setattr(mod, "_execute_policy_raw_compare_sidecar", _execute if execute else lambda **_: pytest.fail("preflight must not execute"))
    assert mod.main() == 0
    assert calls == ([True, False] if execute else [True])
    assert released == ([True] if execute else [])
    assert not run_dir.exists()


def test_post_training_oos_monitor_cli_supports_read_only_preflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from tools import run_rl_training_from_schedule as mod

    run_dir = tmp_path / "runtime_data" / "training_runs" / "promoted_candidate"
    calls: list[dict[str, object]] = []

    def _prepare(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {
            "status": "blocked",
            "reason": "policy_raw_oos_evaluation_window_overlaps_training",
        }

    monkeypatch.setattr(
        mod.sys,
        "argv",
        [
            "rl-cli",
            "--oos-run-dir",
            str(run_dir),
            "--oos-evaluation-end-date",
            "2026-11-13",
            "--post-training-oos-monitor",
        ],
    )
    monkeypatch.setattr(
        mod,
        "_load_schedule_and_selected_traders",
        lambda *_: pytest.fail("OOS monitor preflight must not initialize training"),
    )
    monkeypatch.setattr(mod, "build_policy_raw_oos_recheck_request", _prepare)
    monkeypatch.setattr(
        mod,
        "try_acquire_process_lock",
        lambda **_: pytest.fail("read-only preflight must not acquire an execution lock"),
    )
    monkeypatch.setattr(
        mod,
        "_execute_policy_raw_compare_sidecar",
        lambda **_: pytest.fail("read-only preflight must not execute OOS"),
    )

    assert mod.main() == 2
    assert calls == [
        {
            "run_dir": run_dir.resolve(),
            "evaluation_end_date": "2026-11-13",
            "dry_run": True,
            "monitoring_only": True,
        }
    ]
    assert json.loads(capsys.readouterr().out)["reason"] == "policy_raw_oos_evaluation_window_overlaps_training"
    assert not run_dir.exists()


def test_oos_cli_missing_real_run_is_read_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from tools import run_rl_training_from_schedule as mod

    run_dir = tmp_path / "not-a-run"
    monkeypatch.setattr(mod.sys, "argv", ["rl-cli", "--oos-run-dir", str(run_dir), "--oos-evaluation-end-date", "2026-09-30"])
    monkeypatch.setattr(mod, "_load_schedule_and_selected_traders", lambda *_: pytest.fail("OOS must not initialize training"))
    assert mod.main() == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "policy_raw_oos_requires_completed_run"
    assert not run_dir.exists()


def test_build_trader_plan_context_uses_schedule_v11_without_alias_conflict() -> None:
    args = _build_args(observation_profile="")
    cfg = {
        "window_days": 80,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_v11_alias",
        as_of_date="2026-07-28",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
    assert meta["observation_profile"] == RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE


def test_formal_plan_context_reuses_selector_lineage_from_canonical_candidate_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    candidate_path = tmp_path / "runtime_data" / "candidate_history" / "2026-09-18_candidate_symbols_by_trader.json"
    candidate_path.parent.mkdir(parents=True)
    candidate_path.write_text(
        json.dumps(
            {
                "request": {
                    "as_of_date": "2026-09-18",
                    "stock_selector_version_id": "selector_current_v1",
                },
                "candidate_symbols_by_trader": {"opportunistic": ["000001.SZ"]},
            }
        ),
        encoding="utf-8",
    )

    args = _build_args(observation_profile="")
    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg={
            "window_days": 80,
            "formal_repeat_runs": 1,
            "repeat_seed_stride": 1,
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        },
        args=args,
        mode="formal",
        batch_id="batch_selector_lineage",
        as_of_date="2026-09-18",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["expected_candidate_stock_selector_version_id"] == "selector_current_v1"
    assert meta["formal_candidate_snapshot_binding"]["expected_stock_selector_version_id"] == "selector_current_v1"


def test_research_plan_context_binds_exact_date_candidate_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    candidate_path = tmp_path / "runtime_data" / "candidate_history" / "2026-09-18_candidate_symbols_by_trader.json"
    candidate_path.parent.mkdir(parents=True)
    candidate_path.write_text(
        json.dumps(
            {
                "base_trade_date": "2026-09-18",
                "candidate_symbols_by_trader": {"trend": ["000001.SZ"]},
            }
        ),
        encoding="utf-8",
    )

    args = _build_args(observation_profile="")
    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg={
            "window_days": 80,
            "formal_repeat_runs": 1,
            "repeat_seed_stride": 1,
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
        },
        args=args,
        mode="smoke",
        batch_id="batch_research_candidate_binding",
        as_of_date="2026-09-18",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    binding = meta["research_candidate_snapshot_binding"]
    assert binding["status"] == "ready"
    assert binding["expected_as_of_date"] == "2026-09-18"
    assert meta["candidate_snapshot_as_of_date"] == "2026-09-18"
    assert meta["candidate_snapshot_path"].endswith(
        "runtime_data/candidate_history/2026-09-18_candidate_symbols_by_trader.json"
    )


def test_frozen_optuna_handoff_binds_verified_current_candidate_pool(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    source_manifest_path = inputs / "source_manifest.json"
    source_manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "optimization_lane": "algo_tune",
                    "optimization_pack_id": "optuna_explorer_v1",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    "stage1_timesteps": 120000,
                    "stage2_timesteps": 40000,
                    "initial_balance": 50000.0,
                    "max_broad_symbols": 25,
                    "max_fine_symbols": 25,
                    "reward_shaping_config": {"enabled": True, "bonus": 0.001},
                    "algo_overrides_effective": {"ent_coef": 0.017},
                    "formal_candidate_snapshot_binding": {"source_snapshot_root": "inputs/selector_history"},
                }
            }
        ),
        encoding="utf-8",
    )
    (inputs / "selector_history").mkdir()
    candidate_path = inputs / "candidate.json"
    candidate_path.write_text(
        json.dumps(
            {
                "base_trade_date": "2026-07-17",
                "stock_selector_version_id": "selector_current_v1",
                "candidate_symbols_by_trader": {"explorer": ["000001.SZ", "000002.SZ"]},
            }
        ),
        encoding="utf-8",
    )
    selection_path = inputs / "selection.json"
    selection_path.write_text(
        json.dumps(
            {
                "trader_type": "explorer",
                "broad_symbols": ["000001.SZ"],
                "fine_symbols": ["000001.SZ", "000002.SZ"],
            }
        ),
        encoding="utf-8",
    )
    summary_path = tmp_path / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "trader_type": "explorer",
                "as_of_date": "2026-07-17",
                "study_id": "study_explorer_v1",
                "candidate_file": "inputs/candidate.json",
                "compare_baseline_as_of_date": "2026-07-17",
                "compare_baseline_manifest_path": "/app/runtime_data/training_runs/incumbent/manifest.json",
                "allowed_keys": ["max_position_size"],
                "best_trial": {
                    "trial_number": 3,
                    "quality_gate_passed": True,
                    "evidence_gate_passed": True,
                    "training_run_id": "rl_explorer_optuna_3",
                    "training_manifest_path": "inputs/source_manifest.json",
                    "selection_artifact_path": "inputs/selection.json",
                    "schedule_overrides_effective": {"max_position_size": 0.5},
                },
            }
        ),
        encoding="utf-8",
    )
    args = Namespace(
        mode="formal",
        frozen_optuna_summary_path="summary.json",
        as_of_date="",
        formal_candidate_snapshot_path="",
        formal_candidate_selector_version_id="",
        formal_reference_selector_snapshot_root="",
    )
    sched: dict[str, object] = {"explorer": {"max_position_size": 0.8}, "__schedule_meta__": {}}

    block = _build_frozen_optuna_handoff_block(args=args, sched=sched, traders=["explorer"])

    assert block is None
    assert args.as_of_date == "2026-07-17"
    assert args.formal_candidate_selector_version_id == "selector_current_v1"
    explorer = cast(dict[str, object], sched["explorer"])
    assert explorer["max_position_size"] == 0.5
    handoff = cast(dict[str, object], explorer["frozen_optuna_handoff"])
    assert handoff["candidate_symbol_count"] == 2
    assert handoff["same_pool_required"] is True
    assert handoff["configuration_lock"] is True
    assert args.formal_reference_selector_snapshot_root == "/app/inputs/selector_history"
    assert explorer["stage1_timesteps"] == 120000
    assert explorer["algo_overrides"] == {"ent_coef": 0.017}
    assert "reward_shaping_config" not in explorer

    context_args = _build_args(
        mode="formal",
        frozen_optuna_summary_path="summary.json",
        as_of_date=args.as_of_date,
        formal_candidate_snapshot_path=args.formal_candidate_snapshot_path,
        formal_candidate_selector_version_id=args.formal_candidate_selector_version_id,
        formal_reference_selector_snapshot_root=args.formal_reference_selector_snapshot_root,
    )
    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="explorer",
        cfg=sched["explorer"],
        args=context_args,
        mode="formal",
        batch_id="batch_frozen_optuna_binding",
        as_of_date="2026-07-17",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    binding = meta["formal_candidate_snapshot_binding"]
    assert binding["source_snapshot_root"] == "/app/inputs/selector_history"


def test_frozen_optuna_handoff_binds_full_selector_snapshot_selected_symbols(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    source_manifest_path = inputs / "source_manifest.json"
    source_manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "optimization_lane": "algo_tune",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    "stage1_timesteps": 120000,
                    "stage2_timesteps": 40000,
                    "initial_balance": 50000.0,
                    "formal_candidate_snapshot_binding": {"source_snapshot_root": "inputs/selector_history"},
                }
            }
        ),
        encoding="utf-8",
    )
    (inputs / "selector_history").mkdir()
    candidate_path = inputs / "selector_snapshot.json"
    candidate_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-24",
                "stock_selector_version_id": "selector_current_v2",
                "stock_selection_by_trader": {
                    "opportunistic": {"selected_symbols": ["000001.SZ", "000002.SZ"]}
                },
            }
        ),
        encoding="utf-8",
    )
    selection_path = inputs / "selection.json"
    selection_path.write_text(
        json.dumps(
            {
                "trader_type": "opportunistic",
                "broad_symbols": ["000001.SZ", "000002.SZ"],
                "fine_symbols": ["000001.SZ", "000002.SZ"],
            }
        ),
        encoding="utf-8",
    )
    summary_path = tmp_path / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "trader_type": "opportunistic",
                "as_of_date": "2026-07-24",
                "study_id": "study_opportunistic_v1",
                "candidate_file": "inputs/selector_snapshot.json",
                "compare_baseline_as_of_date": "2026-07-24",
                "compare_baseline_manifest_path": "/app/runtime_data/training_runs/incumbent/manifest.json",
                "allowed_keys": ["learning_rate"],
                "best_trial": {
                    "trial_number": 0,
                    "quality_gate_passed": True,
                    "evidence_gate_passed": True,
                    "training_run_id": "rl_opportunistic_optuna_0",
                    "training_manifest_path": "inputs/source_manifest.json",
                    "selection_artifact_path": "inputs/selection.json",
                    "algo_overrides_effective": {"learning_rate": 0.0001},
                },
            }
        ),
        encoding="utf-8",
    )
    args = Namespace(
        mode="formal",
        frozen_optuna_summary_path="summary.json",
        as_of_date="",
        formal_candidate_snapshot_path="",
        formal_candidate_selector_version_id="",
        formal_reference_selector_snapshot_root="",
    )
    sched: dict[str, object] = {"opportunistic": {"max_position_size": 0.8}, "__schedule_meta__": {}}

    block = _build_frozen_optuna_handoff_block(args=args, sched=sched, traders=["opportunistic"])

    assert block is None
    assert args.as_of_date == "2026-07-24"
    opportunistic = cast(dict[str, object], sched["opportunistic"])
    handoff = cast(dict[str, object], opportunistic["frozen_optuna_handoff"])
    assert handoff["candidate_snapshot_kind"] == (
        "formal_selector_snapshot_selected_symbols_v1"
    )


@pytest.mark.parametrize(
    ("source_initial_balance", "expected_reason"),
    [
        (None, "frozen_optuna_source_manifest_effective_config_incomplete"),
        (200000.0, "frozen_optuna_source_initial_balance_contract_mismatch"),
    ],
)
def test_frozen_optuna_effective_config_rejects_noncomparable_account_scale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_initial_balance: float | None,
    expected_reason: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    selector_root = tmp_path / "inputs" / "selector_history"
    selector_root.mkdir(parents=True)
    metadata: dict[str, object] = {
        "optimization_lane": "algo_tune",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "stage1_timesteps": 120000,
        "stage2_timesteps": 40000,
        "formal_candidate_snapshot_binding": {
            "source_snapshot_root": "inputs/selector_history"
        },
    }
    if source_initial_balance is not None:
        metadata["initial_balance"] = float(source_initial_balance)
    manifest_path = tmp_path / "inputs" / "source_manifest.json"
    manifest_path.write_text(json.dumps({"metadata": metadata}), encoding="utf-8")

    frozen, blocked = _build_frozen_optuna_effective_config(
        best_trial={"training_manifest_path": "inputs/source_manifest.json"}
    )

    assert frozen is None
    assert isinstance(blocked, dict)
    assert blocked["reason"] == expected_reason


def test_research_action_space_override_allows_explicit_formal_research() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(mode="formal", research_action_space_family="bucketed_target_position"),
        sched={"__schedule_meta__": {}},
    )

    assert out is None


def test_research_action_space_override_allows_diagnostic_formal_schedule() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(mode="formal", research_action_space_family="bucketed_target_position"),
        sched={"__schedule_meta__": {"diagnostic_only": True}},
    )

    assert out is None


def test_research_continuous_action_mean_init_rejects_bucketed_action() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(
            research_action_space_family="bucketed_target_position",
            research_continuous_action_mean_init=0.5,
        ),
        sched={"__schedule_meta__": {"diagnostic_only": True}},
    )

    assert isinstance(out, dict)
    assert out["reason"] == (
        "research_continuous_action_mean_init_requires_continuous_action"
    )


def test_research_continuous_action_mean_init_rejects_out_of_range_value() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(research_continuous_action_mean_init=1.1),
        sched={"__schedule_meta__": {}},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "research_continuous_action_mean_init_out_of_range"


def test_research_continuous_action_log_std_init_requires_mean() -> None:
    out = _build_research_action_space_override_block(
        args=_build_args(research_continuous_action_log_std_init=-1.0),
        sched={"__schedule_meta__": {}},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "research_continuous_action_log_std_init_requires_mean"


def test_explicit_current_selector_snapshot_binding_requires_all_identity_fields() -> None:
    complete = _build_args(
        formal_candidate_snapshot_path="runtime_data/research/current.json",
        formal_candidate_selector_version_id="selector_current_v1",
        formal_reference_selector_snapshot_root="runtime_data/research/current_root",
    )
    incomplete = _build_args(
        formal_candidate_snapshot_path="runtime_data/research/current.json",
        formal_candidate_selector_version_id="selector_current_v1",
        formal_reference_selector_snapshot_root="",
    )

    assert _uses_explicit_current_selector_snapshot_binding(complete) is True
    assert _uses_explicit_current_selector_snapshot_binding(incomplete) is False


def test_formal_reference_selector_snapshot_preflight_blocks_missing_root() -> None:
    block = _build_formal_reference_selector_snapshot_preflight_block(
        args=_build_args(
            mode="formal",
            formal_candidate_snapshot_path="runtime_data/research/current.json",
            formal_candidate_selector_version_id="selector_current_v1",
            formal_reference_selector_snapshot_root="",
        ),
        traders=["trend"],
        as_of_date="2026-08-04",
    )

    assert isinstance(block, dict)
    assert block["reason"] == "formal_current_selector_snapshot_binding_incomplete"
    assert block["missing_fields"] == ["formal_reference_selector_snapshot_root"]


def test_formal_reference_selector_snapshot_preflight_derives_canonical_root_for_dated_candidate(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    candidate = tmp_path / "runtime_data" / "candidate_history" / "2026-08-04_candidate_symbols_by_trader.json"
    candidate.parent.mkdir(parents=True)
    candidate.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        "tools.run_rl_training_from_schedule.validate_explicit_formal_reference_selector_snapshot",
        lambda **kwargs: {"status": "ok", "source_snapshot_root": kwargs["binding"]["source_snapshot_root"]},
    )

    args = _build_args(
        mode="formal",
        formal_candidate_snapshot_path=candidate.as_posix(),
        formal_candidate_selector_version_id="selector_current_v1",
        formal_reference_selector_snapshot_root="",
    )
    block = _build_formal_reference_selector_snapshot_preflight_block(
        args=args,
        traders=["stable"],
        as_of_date="2026-08-04",
    )

    assert block == {
        "status": "ok",
        "source_snapshot_root": "runtime_data/stock_selection_history",
    }
    assert args.formal_reference_selector_snapshot_root == "runtime_data/stock_selection_history"


def test_formal_reference_selector_snapshot_preflight_reuses_runtime_validation(
    monkeypatch,
) -> None:
    from tools import run_rl_training_from_schedule as mod
    from zservices.training import rl_training_runtime_eval_flow_helpers as helpers

    trading_days = [f"2026-07-{day:02d}" for day in range(1, 25)] + ["2026-08-04"]
    replay_trading_days = ["2026-06-30", *trading_days]
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        helpers,
        "_resolve_formal_reference_trading_days",
        lambda **kwargs: list(trading_days),
    )
    monkeypatch.setattr(
        helpers,
        "_resolve_formal_reference_replay_trading_days",
        lambda **kwargs: list(replay_trading_days),
    )

    def _validate(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"status": "ok", "snapshot_root": "runtime_data/research/current_root"}

    monkeypatch.setattr(
        helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        _validate,
    )

    block = mod._build_formal_reference_selector_snapshot_preflight_block(
        args=_build_args(
            mode="formal",
            formal_candidate_snapshot_path="runtime_data/research/current.json",
            formal_candidate_selector_version_id="selector_current_v1",
            formal_reference_selector_snapshot_root="runtime_data/research/current_root",
        ),
        traders=["trend", "explorer"],
        as_of_date="2026-08-04",
    )

    assert block is None
    assert [str(call["trader_type"]) for call in calls] == ["trend", "explorer"]
    assert all(call["trading_days"] == replay_trading_days for call in calls)


def test_formal_reference_selector_snapshot_preflight_propagates_runtime_failure(
    monkeypatch,
) -> None:
    from tools import run_rl_training_from_schedule as mod
    from zservices.training import rl_training_runtime_eval_flow_helpers as helpers

    trading_days = [f"2026-07-{day:02d}" for day in range(1, 25)] + ["2026-08-04"]
    replay_trading_days = ["2026-06-30", *trading_days]
    monkeypatch.setattr(
        helpers,
        "_resolve_formal_reference_trading_days",
        lambda **kwargs: list(trading_days),
    )
    monkeypatch.setattr(
        helpers,
        "_resolve_formal_reference_replay_trading_days",
        lambda **kwargs: list(replay_trading_days),
    )
    monkeypatch.setattr(
        helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **kwargs: {
            "status": "blocked",
            "reason": "formal_candidate_snapshot_day_missing",
            "missing_day": "2026-07-18",
        },
    )

    block = mod._build_formal_reference_selector_snapshot_preflight_block(
        args=_build_args(
            mode="formal",
            formal_candidate_snapshot_path="runtime_data/research/current.json",
            formal_candidate_selector_version_id="selector_current_v1",
            formal_reference_selector_snapshot_root="runtime_data/research/current_root",
        ),
        traders=["trend"],
        as_of_date="2026-08-04",
    )

    assert isinstance(block, dict)
    assert block["reason"] == "formal_candidate_snapshot_day_missing"
    assert block["validation_by_trader"]["trend"]["missing_day"] == "2026-07-18"


def test_training_preflight_fails_closed_when_selector_snapshot_validation_raises(
    monkeypatch,
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.setattr(
        mod,
        "_build_formal_reference_selector_snapshot_preflight_block",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("snapshot_read_failed")),
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(mode="formal"),
        sched={},
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_preflight_exception",
        as_of_date="2026-08-04",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert training_preflight["status"] == "blocked"
    assert isinstance(blocked, dict)
    assert blocked["reason"] == "formal_reference_selector_snapshot_preflight_exception"
    assert blocked["error"] == "RuntimeError:snapshot_read_failed"


def test_build_trader_plan_context_smoke_clamps_to_small_budgets() -> None:
    args = _build_args()
    cfg = {
        "window_days": 730,
        "stage1_timesteps": 1_000_000,
        "stage2_timesteps": 400_000,
        "cold_start_stage1_timesteps": 1_000_000,
        "cold_start_stage2_timesteps": 400_000,
        "disable_incumbent_continue": True,
    }

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch123",
        as_of_date="2026-05-27",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["stage1_timesteps"] == 512
    assert meta["stage2_timesteps"] == 256
    assert planned["meta"]["stage1_timesteps"] == 512
    assert planned["meta"]["stage2_timesteps"] == 256


def test_build_trader_plan_context_smoke_preserves_explicit_pool_limits() -> None:
    args = _build_args(max_broad_symbols=20, max_fine_symbols=120)
    cfg = {"max_broad_symbols": 240, "max_fine_symbols": 360}

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_smoke_pool_override",
        as_of_date="2026-07-30",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["max_broad_symbols"] == 20
    assert meta["max_fine_symbols"] == 120
    assert meta["max_broad_symbols_source"] == "cli_explicit_override"
    assert meta["max_fine_symbols_source"] == "cli_explicit_override"
    assert planned["meta"]["max_fine_symbols"] == 120


def test_build_trader_plan_context_records_explicit_formal_pool_limits() -> None:
    args = _build_args(max_broad_symbols=24, max_fine_symbols=48)
    cfg = {"max_broad_symbols": 240, "max_fine_symbols": 360}

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_pool_override",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["max_broad_symbols"] == 24
    assert meta["max_fine_symbols"] == 48
    assert meta["max_broad_symbols_source"] == "cli_explicit_override"
    assert planned["meta"]["max_fine_symbols_source"] == "cli_explicit_override"


def test_build_trader_plan_context_records_research_action_space_override() -> None:
    args = _build_args(research_action_space_family="bucketed_target_position")
    cfg = {"action_space_family": "continuous_target_position"}

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_bucketed_research",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["action_space_family"] == "bucketed_target_position"
    assert meta["action_space_family_source"] == "cli_research_override"
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert planned["meta"]["action_space_family_source"] == "cli_research_override"


def test_build_trader_plan_context_records_explorer_action_mean_init() -> None:
    args = _build_args(
        research_continuous_action_mean_init=0.25,
        research_continuous_action_log_std_init=-1.3862943611198906,
    )
    cfg = {"action_space_family": "continuous_target_position"}

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="explorer",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_explorer_action_mean_init",
        as_of_date="2026-07-28",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["research_continuous_action_mean_init"] == 0.25
    assert meta["research_continuous_action_log_std_init"] == pytest.approx(
        -1.3862943611198906
    )
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert planned["meta"]["research_continuous_action_mean_init"] == 0.25


def test_build_trader_plan_context_rejects_action_mean_init_for_non_explorer() -> None:
    args = _build_args(research_continuous_action_mean_init=0.5)

    with pytest.raises(
        ValueError,
        match="research_continuous_action_mean_init_explorer_only",
    ):
        _build_trader_plan_context(
            trader_type="trend",
            cfg={"action_space_family": "continuous_target_position"},
            args=args,
            mode="smoke",
            batch_id="batch_trend_action_mean_init",
            as_of_date="2026-07-28",
            reuse_selection_map={},
            compare_baseline_map={},
        )


@pytest.mark.parametrize(
    ("trader", "schema", "expected_guard"),
    [
        ("trend", RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE, "non_formal_schema_research_only"),
        ("trend", RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE, None),
        ("stable", RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE, None),
    ],
)
def test_smoke_plan_respects_trader_schema_lifecycle(
    trader: str, schema: str, expected_guard: str | None,
) -> None:
    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type=trader,
        cfg={"action_space_family": "continuous_target_position"},
        args=_build_args(observation_schema_version=schema),
        mode="smoke",
        batch_id="batch_schema_lifecycle_smoke",
        as_of_date="2026-07-17",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    for binding in (meta, planned["meta"], repeat_plan[0]["extra_metadata"]):
        assert binding["observation_schema_version"] == schema
        assert binding.get("observation_schema_release_guard") == expected_guard
        assert binding["training_release_lane"] == "research_only"
        assert binding["registry_write_enabled"] is False
        assert binding["disable_incumbent_continue"] is True


@pytest.mark.parametrize("schema", [RL_OBSERVATION_SCHEMA_VERSION_HOLDING_AGE_CANDIDATE,
                                   RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_LOT_CANDIDATE])
def test_build_trader_plan_context_forces_candidate_observation_to_research_only(schema: str) -> None:
    args = _build_args(
        observation_schema_version=schema
    )

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg={"action_space_family": "continuous_target_position"},
        args=args,
        mode="smoke",
        batch_id="batch_v12_holding_age_candidate",
        as_of_date="2026-07-17",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert (
        meta["observation_schema_version"]
        == schema
    )
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert meta["observation_schema_release_guard"] == "non_formal_schema_research_only"
    assert planned["meta"]["training_release_lane"] == "research_only"
    assert planned["meta"]["registry_write_enabled"] is False
    assert repeat_plan[0]["extra_metadata"]["training_release_lane"] == "research_only"
    assert repeat_plan[0]["extra_metadata"]["registry_write_enabled"] is False


def test_parse_batch_stdout_ignores_leading_logs_and_extracts_result_json() -> None:
    raw = "\n".join(
        [
            "2026-04-12 00:00:00 - trainer - INFO - start child",
            '{"status": "success", "batch_id": "batch_x", "result_path": "runtime_data/tmp/rl_training_batch/batch_x.json"}',
        ]
    )

    out = _parse_batch_stdout(raw)

    assert out["status"] == "success"
    assert out["batch_id"] == "batch_x"
    assert out["result_path"] == "runtime_data/tmp/rl_training_batch/batch_x.json"


def test_extract_child_batch_payload_prefers_result_path_when_stdout_has_logs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "batch_x.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps({"batch_id": "batch_x", "results_by_trader_type": {"stable": {"status": "done"}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    raw = "\n".join(
        [
            "2026-04-12 00:00:00 - trainer - INFO - start child",
            json.dumps({"status": "success", "batch_id": "batch_x", "result_path": result_path.as_posix()}, ensure_ascii=False),
        ]
    )

    batch_obj, batch_result_path = _extract_child_batch_payload({"stdout": raw})

    assert batch_result_path == result_path
    assert batch_obj["batch_id"] == "batch_x"
    assert batch_obj["results_by_trader_type"]["stable"]["status"] == "done"


def test_build_trader_plan_context_builds_two_formal_repeats() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 2,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch123",
        as_of_date="2026-03-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert planned["trader_type"] == "stable"
    assert len(repeat_plan) == 2
    assert repeat_plan[0]["seed"] == 42
    assert repeat_plan[1]["seed"] == 43
    assert repeat_plan[0]["repeat_selection_mode"] == "new_pool"
    assert repeat_plan[1]["repeat_selection_mode"] == "same_pool"
    first_meta = repeat_plan[0]["extra_metadata"]
    second_meta = repeat_plan[1]["extra_metadata"]
    assert first_meta["formal_repeat_confirmation_required"] is True
    assert first_meta["formal_repeat_promotion_final"] is False
    assert first_meta["registry_write_enabled"] is False
    assert second_meta["formal_repeat_confirmation_required"] is True
    assert second_meta["formal_repeat_promotion_final"] is True


def test_build_trader_plan_context_propagates_diagnostic_schedule_authority() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "formal_repeat_runs": 2,
        "registry_write_enabled": False,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="diagnostic_batch",
        as_of_date="2026-03-22",
        reuse_selection_map={},
        compare_baseline_map={},
        schedule_meta={"diagnostic_only": True, "research_only": True},
    )

    assert meta["training_release_lane"] == "research_only"
    assert meta["diagnostic_only"] is True
    assert meta["research_only"] is True
    assert planned["meta"]["registry_write_enabled"] is False
    assert all(
        item["extra_metadata"]["registry_write_enabled"] is False
        for item in repeat_plan
    )


def test_build_trader_plan_context_single_repeat_with_explicit_reuse_marks_same_pool() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 365,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_samepool",
        as_of_date="2026-06-16",
        reuse_selection_map={"trend": "rl_trend_baseline_001"},
        compare_baseline_map={"trend": "rl_trend_baseline_001"},
    )

    assert str(meta.get("selection_reuse_run_id") or "") == "rl_trend_baseline_001"
    assert str(meta.get("compare_baseline_run_id") or "") == "rl_trend_baseline_001"
    assert planned["repeat_plan"][0]["repeat_selection_mode"] == "same_pool"
    assert repeat_plan[0]["repeat_selection_mode"] == "same_pool"


def test_build_trader_plan_context_marks_selection_artifact_path_as_reuse() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    selection_path = (
        "/app/runtime_data/research/optuna/s_study/t000/"
        "training_runs/rl_trend_trial/selection_symbols.json"
    )
    cfg = {
        "window_days": 365,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
        "selection_artifact_path": selection_path,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_selection_artifact",
        as_of_date="2026-07-03",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["selection_reuse_required"] is True
    assert meta["selection_artifact_path"] == selection_path
    assert "选股池=复用" in str(meta["selection_reuse_summary_line"])
    assert selection_path in str(meta["selection_reuse_summary_line"])
    assert planned["meta"]["selection_reuse_required"] is True
    assert planned["repeat_plan"][0]["repeat_selection_mode"] == "same_pool"
    assert repeat_plan[0]["repeat_selection_mode"] == "same_pool"


def test_build_trader_plan_context_current_formal_baseline_align_forces_scratch_confirm_and_baseline_manifest(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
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
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 365,
        "formal_repeat_runs": 2,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
        "disable_incumbent_continue": False,
        "request_source": "goal_current_formal_baseline_align",
        "request_purpose": "explorer_same_day_current_formal_baseline_evidence",
    }

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="explorer",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_explorer_confirm",
        as_of_date="2026-06-20",
        reuse_selection_map={},
        compare_baseline_map={"explorer": "rl_explorer_20260620_085646_8276"},
    )

    assert meta["disable_incumbent_continue"] is True
    assert meta["compare_baseline_run_id"] == "rl_explorer_20260620_085646_8276"
    assert (
        meta["compare_baseline_manifest_path"]
        == "/app/runtime_data/training_runs/rl_explorer_20260620_085646_8276/manifest.json"
    )
    assert meta["compare_baseline_as_of_date"] == "2026-06-20"


def test_compare_baseline_current_window_preflight_allows_older_model_for_current_replay(tmp_path, monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    baseline_manifest = tmp_path / "runtime_data" / "training_runs" / "rl_stable_old_001" / "manifest.json"
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_old_001",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = mod._build_compare_baseline_current_window_preflight(
        compare_baseline_map={"stable": "rl_stable_old_001"},
        sched={"stable": {}},
        traders=["stable"],
        as_of_date="2026-06-22",
        diagnostic_only=False,
    )

    assert out is None


def test_resolve_compare_baseline_manifest_metadata_reads_optuna_trial_run_id(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    baseline_manifest = (
        tmp_path
        / "runtime_data"
        / "research"
        / "optuna"
        / "s_study_a"
        / "t000"
        / "training_runs"
        / "rl_trend_trial"
        / "manifest.json"
    )
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_trend_trial",
                "as_of_date": "2026-07-03",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    manifest_path, as_of_date = mod._resolve_compare_baseline_manifest_metadata_from_run_id(
        "rl_trend_trial"
    )

    assert (
        manifest_path
        == "/app/runtime_data/research/optuna/s_study_a/t000/training_runs/rl_trend_trial/manifest.json"
    )
    assert as_of_date == "2026-07-03"


def test_build_training_preflight_or_blocked_allows_older_model_for_current_replay(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    baseline_manifest = tmp_path / "runtime_data" / "training_runs" / "rl_stable_old_001" / "manifest.json"
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_old_001",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(),
        sched={},
        sched_path=Path("config/training_schedule.json"),
        traders=["stable"],
        batch_id="batch_preflight_guard",
        as_of_date="2026-06-22",
        reuse_selection_map={},
        compare_baseline_map={"stable": "rl_stable_old_001"},
    )

    assert blocked is None
    assert training_preflight["status"] != "blocked"


@pytest.mark.parametrize("resume", [False, True])
def test_build_training_preflight_treats_stale_plans_as_advisory_for_explicit_snapshot(
    tmp_path, monkeypatch, resume: bool,
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    refresh_calls = {}
    def market_facts(**kwargs):
        refresh_calls["market"] = "allow_refresh" in kwargs
        refresh_calls["market_kwargs"] = dict(kwargs)
        return {"status": "ready", "ready": True, "effective_source": "cache"}
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        market_facts,
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: refresh_calls.update({"plan": kwargs["allow_refresh"]}) or {
            "status": "blocked",
            "latest_plan_window_end": "2026-07-24",
            "stale_plan_inputs": True,
            "stale_traders": ["trend"],
            "refresh_status": "blocked_formal_plan_refresh",
            "blocked": True,
            "reason": "formal_plan_refresh_requires_scheduler_export",
            "summary_line": "stale formal plan",
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
        lambda **kwargs: {
            "status": "insufficient",
            "recommended_action": "collect_selector_evidence_before_high_budget",
            "stop_training_recommended": False,
            "severe_traders": [],
            "warning_traders": [],
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )

    args = _build_args(
        dry_run=False,
        mode="formal" if resume else "smoke",
        inner_child_run=False,
        resume_formal_repeat_run_id="rl_trend_seed1" if resume else "",
        formal_candidate_snapshot_path="" if resume else "runtime_data/research_snapshot/2026-07-24.json",
        formal_candidate_selector_version_id="" if resume else "selector_v1",
        formal_reference_selector_snapshot_root="" if resume else "runtime_data/research_snapshot",
    )
    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=args,
        sched={
            "trend": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 30,
                "window_size": 20,
            }
        },
        sched_path=Path("runtime_data/tmp/trend_candidate.json"),
        traders=["trend"],
        batch_id="batch_explicit_snapshot",
        as_of_date="2026-07-24",
        reuse_selection_map={"trend": "rl_trend_control"},
        compare_baseline_map={},
    )

    plan_check = training_preflight["plan_input_consistency"]
    assert blocked is None
    assert plan_check["status"] == "attention"
    assert plan_check["stale_plan_inputs"] is True
    assert plan_check["refresh_status"] == ("skipped_frozen_repeat_resume" if resume else "skipped_explicit_current_selector_snapshot")
    assert refresh_calls["market"] is False
    assert refresh_calls["market_kwargs"]["required_start_date"] == "2025-09-07"
    assert refresh_calls["plan"] is False
    assert plan_check["blocked"] is False
    assert plan_check["reason"] == ""


def test_batch_market_env_preflight_checks_explicit_and_default_versions_separately(monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as mod

    calls: list[tuple[str, list[str]]] = []

    def read_cache(
        *, index_symbols: list[str], as_of_date: str, required_start_date: str | None,
        model_version_id: str = "",
    ) -> dict[str, object]:
        assert as_of_date == "2026-11-17"
        assert required_start_date
        calls.append((model_version_id, index_symbols))
        return {
            "pit_model_version_id": model_version_id or "latest_pit",
            "ready": not model_version_id,
            "success": not model_version_id,
        }

    monkeypatch.setattr(mod, "ensure_pit_market_env_daily_facts_ready", read_cache)
    _, facts = mod._inspect_batch_market_env_cache(
        schedule={
            "trend": {"market_env_index_symbol": "000001.SH", "market_env_model_version_id": "frozen_v1"},
            "stable": {"market_env_index_symbol": "000300.SH"},
        },
        traders=["trend", "stable"],
        as_of_date="2026-11-17",
    )

    assert calls == [("frozen_v1", ["000001.SH"]), ("", ["000300.SH"])]
    assert facts["status"] == "attention"
    assert facts["ready"] is False
    by_trader = facts["by_trader"]
    assert isinstance(by_trader, dict)
    assert by_trader["trend"]["pit_model_version_id"] == "frozen_v1"
    assert by_trader["stable"]["pit_model_version_id"] == "latest_pit"


def test_build_training_preflight_or_blocked_blocks_invalid_curriculum_window_design(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {"status": "ready", "ready": True, "effective_source": "cache"},
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: {
            "status": "ready",
            "latest_plan_window_end": "2026-06-22",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "refresh_status": "not_needed",
            "blocked": False,
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
            lambda **kwargs: {
            "status": "ready",
            "recommended_action": "continue",
            "stop_training_recommended": False,
            "severe_traders": [],
            "warning_traders": [],
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(dry_run=False, mode="formal", inner_child_run=False),
        sched={
            "stable": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 25,
                "window_size": 30,
            }
        },
        sched_path=Path("config/training_schedule.json"),
        traders=["stable"],
        batch_id="batch_curriculum_guard",
        as_of_date="2026-06-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert blocked is not None
    assert blocked["reason"] == "curriculum_window_design_invalid"
    assert training_preflight["curriculum_window_design"]["status"] == "blocked"
    assert training_preflight["summary"]["curriculum_window_design_status"] == "blocked"


def test_build_trader_plan_context_cli_schema_overrides_schedule_profile() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch123",
        as_of_date="2026-05-07",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert meta["observation_profile"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert planned["meta"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS
    assert repeat_plan[0]["extra_metadata"]["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS


def test_build_trader_plan_context_marks_new_standard_precheck() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    args.new_standard_precheck = True
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, _repeat_plan = _build_trader_plan_context(
        trader_type="explorer",
        cfg=cfg,
        args=args,
        mode="smoke",
        batch_id="batch_precheck_001",
        as_of_date="2026-03-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["new_standard_precheck"] is True
    assert "不作为正式赚钱结论" in str(meta.get("new_standard_precheck_summary_line") or "")
    assert meta["new_standard_precheck_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md#6-3-1-new-standard-precheck"
    assert planned["meta"]["new_standard_precheck"] is True


def test_build_trader_plan_context_keeps_reward_candidate_pack_metadata() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v1",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg=cfg,
        args=args,
        mode="regression",
        batch_id="batch_reward_card_1",
        as_of_date="2026-05-23",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["optimization_lane"] == "reward_candidate"
    assert meta["optimization_pack_id"] == "opportunistic_reward_regression_v1"
    assert planned["meta"]["optimization_pack_id"] == "opportunistic_reward_regression_v1"
    assert repeat_plan[0]["extra_metadata"]["optimization_pack_id"] == "opportunistic_reward_regression_v1"


def test_build_trader_plan_context_keeps_reward_candidate_pack_metadata_v2a() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 730,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "opportunistic_reward_regression_v2a",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="opportunistic",
        cfg=cfg,
        args=args,
        mode="regression",
        batch_id="batch_reward_card_2a",
        as_of_date="2026-05-23",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["optimization_lane"] == "reward_candidate"
    assert meta["optimization_pack_id"] == "opportunistic_reward_regression_v2a"
    assert planned["meta"]["optimization_pack_id"] == "opportunistic_reward_regression_v2a"
    assert repeat_plan[0]["extra_metadata"]["optimization_pack_id"] == "opportunistic_reward_regression_v2a"


def test_build_trader_plan_context_single_seed_reward_candidate_forbids_registry_write() -> None:
    args = _build_args(observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL)
    cfg = {
        "window_days": 80,
        "formal_repeat_runs": 1,
        "repeat_seed_stride": 1,
        "formal_repeat_selection_mode": "same_pool",
        "optimization_lane": "reward_candidate",
        "optimization_pack_id": "stable_nonrisk_reduce_continuity_candidate_v1",
        "stage1_timesteps": 50000,
        "stage2_timesteps": 20000,
    }

    meta, planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg=cfg,
        args=args,
        mode="formal",
        batch_id="batch_single_seed_reward_candidate",
        as_of_date="2026-07-22",
        reuse_selection_map={"stable": "rl_stable_incumbent"},
        compare_baseline_map={"stable": "rl_stable_incumbent"},
    )

    reason = "reward_candidate_requires_cross_seed_confirmation"
    assert meta["registry_write_enabled"] is False
    assert meta["registry_write_disabled_reason"] == reason
    assert planned["meta"]["registry_write_enabled"] is False
    assert repeat_plan[0]["extra_metadata"]["registry_write_enabled"] is False
    assert repeat_plan[0]["extra_metadata"]["registry_write_disabled_reason"] == reason


def test_build_training_preflight_summary_includes_ohlcv_prewarm_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "ohlcv_prewarm": {
                "status": "ready",
                "requested_symbols": 120,
                "loaded_symbols": 118,
                "wall_seconds": 3.25,
            },
        }
    )

    assert out["ohlcv_prewarm_status"] == "ready"
    assert out["ohlcv_prewarm_requested_symbols"] == 120
    assert out["ohlcv_prewarm_loaded_symbols"] == 118
    assert out["ohlcv_prewarm_wall_seconds"] == 3.25


def test_build_training_preflight_summary_includes_plan_input_consistency_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "plan_input_consistency": {
                "status": "ready",
                "latest_plan_window_end": "2026-03-22",
                "stale_plan_inputs": False,
                "refresh_status": "refreshed_ok",
                "stale_traders": [],
            },
        }
    )

    assert out["plan_input_consistency_status"] == "ready"
    assert out["plan_input_consistency_window_end"] == "2026-03-22"
    assert out["plan_input_consistency_stale"] is False
    assert out["plan_input_consistency_refresh_status"] == "refreshed_ok"
    assert out["plan_input_consistency_stale_trader_count"] == 0


def test_build_training_preflight_summary_includes_selector_quality_quickcheck_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "stock_selection_quality_quickcheck": {
                "status": "warning",
                "recommended_action": "manual_review_before_extra_budget",
                "stop_training_recommended": False,
                "severe_traders": ["stable"],
                "warning_traders": ["opportunistic"],
                "summary_line": "selector 快检提示 stable 持续偏弱",
            },
        }
    )

    assert out["selector_quality_quickcheck_status"] == "warning"
    assert out["selector_quality_quickcheck_recommended_action"] == "manual_review_before_extra_budget"
    assert out["selector_quality_quickcheck_stop_training_recommended"] is False
    assert out["selector_quality_quickcheck_severe_trader_count"] == 1
    assert out["selector_quality_quickcheck_warning_trader_count"] == 1
    assert "stable" in out["selector_quality_quickcheck_summary_line"]


def test_build_training_preflight_summary_includes_curriculum_window_design_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "curriculum_window_design": {
                "status": "attention",
                "blocked_traders": [],
                "warning_traders": ["stable"],
                "summary_line": "stable current window 被 min_rows_required 放大",
            },
        }
    )

    assert out["curriculum_window_design_status"] == "attention"
    assert out["curriculum_window_design_blocked_trader_count"] == 0
    assert out["curriculum_window_design_warning_trader_count"] == 1
    assert "stable" in out["curriculum_window_design_summary_line"]


def test_build_training_preflight_summary_includes_compare_baseline_advisory_fields() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {"status": "ready", "calendar_gap_days_vs_as_of_date": 0},
            "market_env_cache_targets": {"index_symbols": ["000001.SH"], "lookback_days": 120},
            "market_env_daily_facts": {"status": "ready", "ready": True, "effective_source": "cache"},
            "compare_baseline_advisory": {
                "status": "warning",
                "reason": "implicit_registry_compare_baseline_as_of_date_mismatch",
                "traders": [{"trader_type": "explorer"}],
                "summary_line": "旧 registry baseline 只算训练内对照，不算当前公平基线",
            },
        }
    )

    assert out["compare_baseline_advisory_status"] == "warning"
    assert out["compare_baseline_advisory_reason"] == "implicit_registry_compare_baseline_as_of_date_mismatch"
    assert out["compare_baseline_advisory_trader_count"] == 1
    assert "当前公平基线" in out["compare_baseline_advisory_summary_line"]


def test_build_training_preflight_or_blocked_warns_when_registry_baseline_is_stale_but_implicit(
    tmp_path, monkeypatch
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-24T00:00:00Z",
                "incumbents": {
                    "explorer": {
                        "artifact_id": "trader_rl_explorer_old",
                        "trader_type": "explorer",
                        "as_of_date": "2026-06-17",
                        "manifest_path": "/app/runtime_data/training_runs/rl_explorer_old/manifest.json",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {"status": "ready", "ready": True, "effective_source": "cache"},
    )
    monkeypatch.setattr(
        mod,
        "_ensure_latest_trading_plan_input_consistency",
        lambda **kwargs: {
            "status": "ready",
            "latest_plan_window_end": "2026-06-22",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "refresh_status": "not_needed",
            "blocked": False,
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_build_stock_selection_quality_quickcheck",
            lambda **kwargs: {
            "status": "ready",
            "recommended_action": "continue",
            "stop_training_recommended": False,
            "severe_traders": [],
            "warning_traders": [],
            "summary_line": "",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )

    training_preflight, blocked = mod._build_training_preflight_or_blocked(
        args=_build_args(dry_run=False, mode="formal", inner_child_run=False, trader_types="explorer"),
        sched={"explorer": {"window_days": 80, "recent_adaptation_window_days": 30, "current_market_window_days": 30}},
        sched_path=Path("config/training_schedule.json"),
        traders=["explorer"],
        batch_id="batch_registry_advisory",
        as_of_date="2026-06-22",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert blocked is None
    advisory = dict(training_preflight.get("compare_baseline_advisory") or {})
    assert advisory["status"] == "warning"
    assert advisory["reason"] == "implicit_registry_compare_baseline_as_of_date_mismatch"
    assert advisory["traders"][0]["compare_baseline_as_of_date"] == "2026-06-17"
    assert "25d formal-current" in str(advisory["summary_line"])
    summary = dict(training_preflight.get("summary") or {})
    assert summary["compare_baseline_advisory_status"] == "warning"
    assert summary["compare_baseline_advisory_trader_count"] == 1


def test_build_curriculum_window_design_preflight_blocks_tiny_recent_window() -> None:
    out = _build_curriculum_window_design_preflight(
        sched={
            "stable": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 25,
                "window_size": 30,
            }
        },
        traders=["stable"],
    )

    assert out["status"] == "blocked"
    assert out["blocked"] is True
    assert out["blocked_traders"] == ["stable"]
    stable = out["by_trader"]["stable"]
    assert stable["status"] == "blocked"
    assert any("configured_recent_window_30d_not_larger_than_window_size_30d" == item for item in stable["blocking_reasons"])


def test_build_curriculum_window_design_preflight_warns_when_recent_action_steps_are_small() -> None:
    out = _build_curriculum_window_design_preflight(
        sched={
            "explorer": {
                "window_days": 80,
                "recent_adaptation_window_days": 38,
                "current_market_window_days": 38,
                "window_size": 30,
                "min_rows_required": 32,
            }
        },
        traders=["explorer"],
    )

    assert out["status"] == "attention"
    assert out["blocked"] is False
    assert out["warning_traders"] == ["explorer"]
    explorer = out["by_trader"]["explorer"]
    assert explorer["effective_recent_steps"] == 8
    assert explorer["effective_current_steps"] == 8
    assert "effective_recent_steps_only_8" in explorer["warning_reasons"]
    assert "effective_current_steps_only_8" in explorer["warning_reasons"]
    assert "reward_horizon_maturity" not in explorer


def test_build_curriculum_window_design_preflight_warns_when_current_window_is_clamped() -> None:
    out = _build_curriculum_window_design_preflight(
        sched={
            "stable": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 25,
                "window_size": 20,
                "min_rows_required": 30,
            }
        },
        traders=["stable"],
    )

    assert out["status"] == "attention"
    stable = out["by_trader"]["stable"]
    assert stable["effective_current_market_window_days"] == 30
    assert stable["effective_current_steps"] == 10
    assert stable["blocking_reasons"] == []
    assert any(
        "configured_current_window_25d_below_min_rows_required_30d_effective_30d" == item
        for item in stable["warning_reasons"]
    )
    assert "reward_horizon_maturity" not in stable


def test_build_stock_selection_quality_quickcheck_recommends_pause_when_two_traders_are_persistently_negative(tmp_path: Path) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "lane_order": ["real_weekly", "replay_weekly"],
                "window_summaries": [
                    {
                        "lane": "real_weekly",
                        "trader_type": "stable",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 4,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.03,
                        "worst_topk_max_loss": -0.4,
                        "total_sample_days": 100,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "stable",
                        "horizon": "20d",
                        "weeks_requested": 12,
                        "weeks_used": 12,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.02,
                        "worst_topk_max_loss": -0.5,
                        "total_sample_days": 160,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "opportunistic",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 4,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.01,
                        "worst_topk_max_loss": -0.35,
                        "total_sample_days": 90,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "opportunistic",
                        "horizon": "20d",
                        "weeks_requested": 12,
                        "weeks_used": 12,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.015,
                        "worst_topk_max_loss": -0.45,
                        "total_sample_days": 140,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 4,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": 0.02,
                        "worst_topk_max_loss": -0.3,
                        "total_sample_days": 100,
                    },
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": 12,
                        "weeks_used": 12,
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": 0.01,
                        "worst_topk_max_loss": -0.28,
                        "total_sample_days": 150,
                    },
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["stable", "trend", "opportunistic"],
        weekly_rollup_path=weekly_rollup,
    )

    assert out["status"] == "pause_recommended"
    assert out["stop_training_recommended"] is True
    assert out["recommended_action"] == "pause_high_budget_and_repair_selector"
    assert out["severe_traders"] == ["stable", "opportunistic"]
    assert out["by_trader"]["trend"]["status"] == "pass"


def test_build_stock_selection_quality_quickcheck_does_not_treat_four_weeks_as_12_week_evidence(
    tmp_path: Path,
) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "lane_order": ["real_weekly", "replay_weekly"],
                "window_summaries": [
                    {
                        "lane": "real_weekly",
                        "trader_type": trader,
                        "horizon": "20d",
                        "weeks_requested": weeks,
                        "weeks_used": 4,
                        "latest_week_end": "2026-11-15",
                        "latest_as_of_date": "2026-11-13",
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.02,
                        "worst_topk_max_loss": -0.2,
                        "total_sample_days": 80,
                    }
                    for trader in ("stable", "opportunistic")
                    for weeks in (4, 12)
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["stable", "opportunistic"],
        as_of_date="2026-11-13",
        weekly_rollup_path=weekly_rollup,
    )

    assert out["status"] == "insufficient"
    assert out["stop_training_recommended"] is False
    assert out["severe_traders"] == []
    assert out["insufficient_traders"] == ["stable", "opportunistic"]
    for trader in ("stable", "opportunistic"):
        row = out["by_trader"][trader]
        assert row["windows"]["4w"]["20d"]["sufficient"] is True
        assert row["windows"]["12w"]["20d"]["sufficient"] is False


def test_build_stock_selection_quality_quickcheck_marks_partial_positive_evidence_insufficient(
    tmp_path: Path,
) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "lane_order": ["real_weekly", "replay_weekly"],
                "window_summaries": [
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": weeks,
                        "weeks_used": 3,
                        "latest_week_end": "2026-06-21",
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": 0.04,
                        "total_sample_days": 60,
                    }
                    for weeks in (4, 12)
                ]
                + [
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": 4,
                        "weeks_used": 4,
                        "latest_week_end": "2026-07-26",
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": -0.30,
                        "total_sample_days": 80,
                    }
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["trend"],
        as_of_date="2026-07-20",
        weekly_rollup_path=weekly_rollup,
    )

    trend = out["by_trader"]["trend"]
    assert out["future_window_rows_excluded"] == 1
    assert out["status"] == "insufficient"
    assert out["recommended_action"] == "collect_selector_evidence_before_high_budget"
    assert out["insufficient_traders"] == ["trend"]
    assert trend["status"] == "insufficient"
    assert trend["insufficient_20d_windows"] == [4, 12]
    assert trend["latest_20d_week_end"] == "2026-06-21"
    assert trend["latest_20d_week_end_gap_calendar_days"] == 29
    assert trend["windows"]["4w"]["20d"]["sufficient"] is False


def test_build_stock_selection_quality_quickcheck_uses_observed_date_not_calendar_week_end(
    tmp_path: Path,
) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "lane_order": ["real_weekly", "replay_weekly"],
                "window_summaries": [
                    {
                        "lane": "real_weekly",
                        "trader_type": "trend",
                        "horizon": "20d",
                        "weeks_requested": weeks,
                        "weeks_used": weeks,
                        "latest_week_end": "2026-11-15",
                        "latest_as_of_date": "2026-11-13",
                        "avg_coverage": 1.0,
                        "avg_topk_avg_return": 0.04,
                        "total_sample_days": 60,
                    }
                    for weeks in (4, 12)
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["trend"],
        as_of_date="2026-11-13",
        weekly_rollup_path=weekly_rollup,
    )

    trend = out["by_trader"]["trend"]
    assert out["future_window_rows_excluded"] == 0
    assert out["status"] == "pass"
    assert trend["latest_20d_week_end"] == "2026-11-15"
    assert trend["latest_20d_data_as_of_date"] == "2026-11-13"
    assert trend["latest_20d_data_as_of_gap_calendar_days"] == 0


def test_build_stock_selection_quality_quickcheck_does_not_pause_on_one_negative_week(
    tmp_path: Path,
) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "lane_order": ["real_weekly", "replay_weekly"],
                "window_summaries": [
                    {
                        "lane": "real_weekly",
                        "trader_type": "stable",
                        "horizon": "20d",
                        "weeks_requested": weeks,
                        "weeks_used": 1,
                        "latest_week_end": "2026-11-15",
                        "latest_as_of_date": "2026-11-13",
                        "avg_coverage": 0.6,
                        "avg_topk_avg_return": -0.03,
                        "total_sample_days": 36,
                    }
                    for weeks in (4, 12)
                ],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["stable"],
        as_of_date="2026-11-13",
        weekly_rollup_path=weekly_rollup,
    )

    stable = out["by_trader"]["stable"]
    assert out["status"] == "insufficient"
    assert out["stop_training_recommended"] is False
    assert out["severe_traders"] == []
    assert stable["insufficient_20d_windows"] == [4, 12]


def test_build_stock_selection_quality_quickcheck_marks_empty_old_rollup_stale(
    tmp_path: Path,
) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "generated_at": "2026-10-09T02:07:07+00:00",
                "as_of_date": "",
                "weekly_rows": [],
                "window_summaries": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-10-26",
        weekly_rollup_path=weekly_rollup,
    )

    assert out["status"] == "stale"
    assert out["recommended_action"] == "continue_without_selector_quickcheck"
    assert out["stop_training_recommended"] is False
    assert out["insufficient_traders"] == []


def test_build_stock_selection_quality_quickcheck_does_not_turn_current_empty_rollup_into_insufficient(
    tmp_path: Path,
) -> None:
    weekly_rollup = tmp_path / "stock_selection_quality_weekly_rollup_last.json"
    weekly_rollup.write_text(
        json.dumps(
            {
                "generated_at": "2026-11-03T12:00:00+00:00",
                "as_of_date": "2026-11-03",
                "weekly_rows": [],
                "window_summaries": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    out = _build_stock_selection_quality_quickcheck(
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        as_of_date="2026-11-03",
        weekly_rollup_path=weekly_rollup,
    )

    assert out["status"] == "unavailable"
    assert out["recommended_action"] == "continue_without_selector_quickcheck"
    assert out["stop_training_recommended"] is False
    assert out["insufficient_traders"] == []
    assert out["by_trader"] == {}


def test_build_prewarm_trader_symbol_inputs_calls_candidate_pool_with_keywords(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def _fake_load_candidate_pool(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = dict(kwargs)
        return ["000001.SZ", "000002.SZ"]

    out = _build_prewarm_trader_symbol_inputs(
        meta={
            "candidate_snapshot_path": "runtime_data/tmp/candidate_symbols_by_trader.json",
            "runtime_dir": str(tmp_path / "runtime"),
            "data_root": str(tmp_path / "raw"),
            "window_days": 365,
            "window_size": 30,
            "max_broad_symbols": 20,
            "max_fine_symbols": 48,
        },
        trader="stable",
        args_seed=42,
        default_symbol_dir=tmp_path / "raw",
        raw_root=tmp_path / "raw",
        stock_pool_symbols=[],
        runtime_dir_default=tmp_path / "runtime_default",
        resolve_observation_profile=lambda meta: {"requested_switches": {"enable_cyq_features": True}},
        resolve_symbol_daily_dir=lambda raw_or_symbol_dir: raw_or_symbol_dir,
        load_universe_symbols_from_local_daily_dir=lambda path: ["000001.SZ", "000002.SZ", "000003.SZ"],
        load_candidate_pool=_fake_load_candidate_pool,
        restrict_symbols_to_formal_universe=lambda *, symbols, allowed_symbols, label: (list(symbols), {}),
        filter_symbols_for_local_d1_features=lambda *, symbols, raw_root, enable_cyq_features, label: (
            list(symbols),
            {},
        ),
    )

    assert captured["args"] == ()
    assert captured["kwargs"] == {
        "runtime_dir": tmp_path / "runtime",
        "trader_type": "stable",
        "explicit_path": "runtime_data/tmp/candidate_symbols_by_trader.json",
    }
    assert out["candidate_symbols"] == ["000001.SZ", "000002.SZ"]


def test_build_prewarm_trader_symbol_inputs_supports_keyword_only_pool_filters(tmp_path: Path) -> None:
    def _keyword_only_restrict(*, symbols, allowed_symbols, label):
        keep = [sym for sym in symbols if sym in set(allowed_symbols)]
        return keep, {"label": label, "output_count": len(keep)}

    def _keyword_only_filter(*, symbols, raw_root, enable_cyq_features, label):
        return list(symbols), {
            "label": label,
            "raw_root": str(raw_root),
            "enable_cyq_features": bool(enable_cyq_features),
        }

    out = _build_prewarm_trader_symbol_inputs(
        meta={
            "runtime_dir": str(tmp_path / "runtime"),
            "data_root": str(tmp_path / "raw"),
        },
        trader="stable",
        args_seed=42,
        default_symbol_dir=tmp_path / "raw",
        raw_root=tmp_path / "raw",
        stock_pool_symbols=["000001.SZ", "000003.SZ"],
        runtime_dir_default=tmp_path / "runtime_default",
        resolve_observation_profile=lambda meta: {"requested_switches": {"enable_cyq_features": True}},
        resolve_symbol_daily_dir=lambda raw_or_symbol_dir: raw_or_symbol_dir,
        load_universe_symbols_from_local_daily_dir=lambda path: ["000001.SZ", "000002.SZ", "000003.SZ"],
        load_candidate_pool=lambda **kwargs: ["000001.SZ", "000002.SZ"],
        restrict_symbols_to_formal_universe=_keyword_only_restrict,
        filter_symbols_for_local_d1_features=_keyword_only_filter,
    )

    assert out["universe_symbols"] == ["000001.SZ", "000003.SZ"]
    assert out["candidate_symbols"] == ["000001.SZ"]


def test_prewarm_ohlcv_cache_for_batch_skips_when_prepared_cache_on_slow_fs(monkeypatch) -> None:
    monkeypatch.setattr(
        "tools.run_rl_training_from_schedule._is_rl_training_prepared_cache_on_slow_filesystem",
        lambda: (True, "9p"),
    )

    out = _prewarm_ohlcv_cache_for_batch(
        sched={},
        traders=["stable"],
        args=Namespace(seed=42),
        batch_id="batch_slowfs",
        as_of_date="2026-04-11",
        mode="formal",
        reuse_selection_map={},
        compare_baseline_map={},
        dry_run=False,
        inner_child_run=False,
    )

    assert out["status"] == "skipped"
    assert out["reason"] == "prepared_cache_on_slow_fs:9p"
    assert out["requested_symbols"] == 0
    assert out["loaded_symbols"] == 0
    assert "慢文件系统" in str(out.get("note") or "")


def test_ensure_latest_trading_plan_input_consistency_refreshes_nonformal_plan_root(monkeypatch, tmp_path) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    plan_root = tmp_path / "training_plan_refresh"
    plan_dir = plan_root / "2026-03-22"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_default.json").write_text(
        json.dumps(
            {
                "plan_inputs": {
                    "default": {
                        "candidate_pool": {
                            "stock_selection_snapshot_paths": {
                                "runtime_history": "runtime_data/stock_selection_history/2026-03-22_stock_selection_by_trader.json"
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (plan_dir / "trading_plan_stable.json").write_text(
        json.dumps(
            {
                "plan_inputs": {
                    "default": {"candidate_pool": {"count": 1}},
                    "stable": {"candidate_pool": {"count": 1}},
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    snapshot_calls = {"count": 0}
    generate_calls = {"count": 0}

    def _fake_snapshot(**kwargs):
        snapshot_calls["count"] += 1
        if snapshot_calls["count"] == 1:
            return {
                "status": "stale",
                "stale_plan_inputs": True,
                "stale_traders": ["default", "stable"],
                "by_trader": {
                    "default": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": []},
                    "stable": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": []},
                },
            }
        return {
            "status": "ok",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "by_trader": {
                "default": {"status": "ok", "missing_metadata_keys": [], "mismatch_fields": []},
                "stable": {"status": "ok", "missing_metadata_keys": [], "mismatch_fields": []},
            },
        }

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_latest_plan_window_end",
        lambda **kwargs: "2026-03-22",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        _fake_snapshot,
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.backfill_missing_trader_plans",
        lambda **kwargs: SimpleNamespace(
            considered_days=1,
            days_with_missing_snapshot=0,
            missing_files_total=0,
            missing_files_by_trader={},
            files_written=0,
            errors=0,
        ),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
        lambda **kwargs: generate_calls.__setitem__("count", generate_calls["count"] + 1),
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=True,
        plan_root=plan_root,
    )

    assert out["status"] == "ready"
    assert out["refresh_attempted"] is True
    assert out["refresh_status"] == "refreshed_ok"
    assert out["stale_plan_inputs"] is False
    assert generate_calls["count"] >= 1


@pytest.mark.parametrize("aliased_day", [False, True], ids=["canonical", "aliased_day"])
def test_ensure_latest_trading_plan_input_consistency_blocks_formal_plan_refresh(
    monkeypatch, tmp_path, aliased_day: bool,
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-22"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_final.json").write_text(
        json.dumps({"plan_inputs": {"default": {"candidate_pool": {"count": 1}}}}, ensure_ascii=False),
        encoding="utf-8",
    )
    plan_root = None
    if aliased_day:
        plan_root = tmp_path / "research_plans"
        plan_root.mkdir()
        (plan_root / plan_dir.name).symlink_to(plan_dir, target_is_directory=True)
    generate_calls = {"count": 0}
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_latest_plan_window_end",
        lambda **kwargs: "2026-03-22",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        lambda **kwargs: {
            "status": "stale",
            "stale_plan_inputs": True,
            "stale_traders": ["default"],
            "by_trader": {
                "default": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": []},
            },
        },
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
        lambda **kwargs: generate_calls.__setitem__("count", generate_calls["count"] + 1),
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=True,
        plan_root=plan_root,
    )

    assert out["status"] == "blocked"
    assert out["refresh_attempted"] is True
    assert out["refresh_status"] == "blocked_formal_plan_refresh"
    assert out["reason"] == "formal_plan_refresh_requires_scheduler_export"
    assert out["stale_plan_inputs"] is True
    assert generate_calls["count"] == 0


def test_ensure_latest_trading_plan_input_consistency_blocks_when_refresh_still_stale(monkeypatch, tmp_path) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-22"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (plan_dir / "trading_plan_default.json").write_text(
        json.dumps({"plan_inputs": {"default": {"candidate_pool": {"count": 1}}}}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.get_latest_plan_window_end",
        lambda **kwargs: "2026-03-22",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        lambda **kwargs: {
            "status": "stale",
            "stale_plan_inputs": True,
            "stale_traders": ["default"],
            "by_trader": {
                "default": {"status": "stale", "missing_metadata_keys": [], "mismatch_fields": ["plan_metadata.market_env.model_version"]},
            },
        },
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.backfill_missing_trader_plans",
        lambda **kwargs: SimpleNamespace(
            considered_days=1,
            days_with_missing_snapshot=0,
            missing_files_total=0,
            missing_files_by_trader={},
            files_written=0,
            errors=0,
        ),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.generate_trading_plan_for_date",
        lambda **kwargs: None,
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=True,
    )

    assert out["status"] == "blocked"
    assert out["blocked"] is True
    assert out["refresh_attempted"] is True
    assert out["stale_plan_inputs"] is True


def test_ensure_latest_trading_plan_input_consistency_uses_plan_not_newer_than_training_as_of_date(
    monkeypatch, tmp_path
) -> None:
    from datetime import date

    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    observed_window_days: list[date] = []
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._list_plan_days",
        lambda _plan_root: [date(2026, 3, 22), date(2026, 3, 23)],
    )

    def _build_snapshot(
        *, window_end_day: date, **_kwargs: object
    ) -> dict[str, object]:
        observed_window_days.append(window_end_day)
        return {
            "status": "ok",
            "stale_plan_inputs": False,
            "stale_traders": [],
            "by_trader": {},
        }

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service._build_window_end_plan_input_consistency_snapshot",
        _build_snapshot,
    )

    out = mod._ensure_latest_trading_plan_input_consistency(
        trader_types=["stable"],
        allow_refresh=False,
        as_of_date="2026-03-22",
    )

    assert out["status"] == "ready"
    assert out["latest_plan_window_end"] == "2026-03-22"
    assert observed_window_days == [date(2026, 3, 22)]
