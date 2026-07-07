import json
import subprocess
import sys
from pathlib import Path

import tools.run_rl_periodic_scratch_challenger as m
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.run_rl_periodic_scratch_challenger import (
    _build_compare_baseline_completion_payload,
    _build_compare_baseline_mismatch_payload,
    _build_curriculum_schedule_override_forbidden_payload,
    _build_explicit_compare_baseline_forbidden_payload,
    _build_periodic_scratch_challenger_schedule,
    _build_selection_artifact_preflight_payload,
    _resolve_algo_overrides_input,
    _resolve_compare_baseline_by_trader,
    _resolve_completed_same_day_evidence_baseline_by_trader,
    _resolve_continue_overrides_from_run_id_by_trader,
    _resolve_effective_as_of_date,
    _resolve_explicit_compare_baseline_by_trader,
    _resolve_selection_artifact_path_from_run_id_by_trader,
)


def test_build_periodic_scratch_challenger_schedule_marks_release_lane_and_scratch_mode() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 50000,
            "stage2_timesteps": 20000,
            "eval_episodes": 6,
            "disable_incumbent_continue": False,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260509",
        observation_schema_version=RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        stage1_timesteps=70000,
        stage2_timesteps=28000,
        eval_episodes=4,
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    node = out["stable"]
    assert node["formal_repeat_runs"] == 2
    assert node["disable_incumbent_continue"] is True
    assert node["training_release_lane"] == "periodic_scratch_challenger"
    assert node["scratch_challenger_cycle_id"] == "psc_20260509"
    assert node["scratch_challenger_schedule_mode"] == "periodic"
    assert node["scratch_challenger_expected_container"] == "scheduler_iofast"
    assert node["scratch_challenger_replace_gate_version"] == "unified_champion_replace_gate_v1"
    assert node["requested_max_parallel_traders"] == 4
    assert node["preferred_container"] == "scheduler_iofast"
    assert node["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    meta = out["__schedule_meta__"]
    assert meta["training_release_lane"] == "periodic_scratch_challenger"
    assert meta["scratch_challenger_cycle_id"] == "psc_20260509"


def test_build_periodic_scratch_challenger_schedule_supports_explicit_repeat_override() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260605",
        observation_schema_version=None,
        stage1_timesteps=None,
        stage2_timesteps=None,
        eval_episodes=None,
        formal_repeat_runs=1,
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    assert out["stable"]["formal_repeat_runs"] == 1


def test_build_periodic_scratch_challenger_schedule_attaches_algo_overrides() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
        },
        "trend": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
        },
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable", "trend"],
        cycle_id="psc_20260510",
        observation_schema_version=None,
        stage1_timesteps=None,
        stage2_timesteps=None,
        eval_episodes=None,
        algo_overrides_by_trader={
            "stable": {"learning_rate": 0.0002, "gamma": 0.995},
            "trend": {"batch_size": 128},
        },
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    assert out["stable"]["algo_overrides"] == {"learning_rate": 0.0002, "gamma": 0.995}
    assert out["trend"]["algo_overrides"] == {"batch_size": 128}
    assert int(out["__schedule_meta__"]["algo_overrides_trader_count"]) == 2


def test_build_periodic_scratch_challenger_schedule_attaches_schedule_overrides() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
            "preferred_holding_count_min": 3,
            "preferred_holding_count_max": 5,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260607",
        observation_schema_version=None,
        stage1_timesteps=None,
        stage2_timesteps=None,
        eval_episodes=None,
        schedule_overrides_by_trader={
            "stable": {
                "preferred_holding_count_min": 4,
                "preferred_holding_count_max": 6,
                "holding_count_penalty_coef": 0.005,
            }
        },
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    assert out["stable"]["preferred_holding_count_min"] == 4
    assert out["stable"]["preferred_holding_count_max"] == 6
    assert float(out["stable"]["holding_count_penalty_coef"]) == 0.005
    assert int(out["__schedule_meta__"]["schedule_overrides_trader_count"]) == 1


def test_build_periodic_scratch_challenger_schedule_attaches_compare_baseline_identity_fields() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260618",
        observation_schema_version=None,
        stage1_timesteps=None,
        stage2_timesteps=None,
        eval_episodes=None,
        compare_baseline_run_id_by_trader={"stable": "rl_stable_old"},
        compare_baseline_manifest_path_by_trader={"stable": "/app/runtime_data/training_runs/rl_stable_old/manifest.json"},
        compare_baseline_artifact_id_by_trader={"stable": "artifact_stable_old"},
        compare_baseline_as_of_date_by_trader={"stable": "2026-06-05"},
        compare_baseline_source_by_trader={"stable": "registry"},
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    node = out["stable"]
    assert node["compare_baseline_run_id"] == "rl_stable_old"
    assert node["compare_baseline_manifest_path"] == "/app/runtime_data/training_runs/rl_stable_old/manifest.json"
    assert node["compare_baseline_artifact_id"] == "artifact_stable_old"
    assert node["compare_baseline_as_of_date"] == "2026-06-05"
    assert node["compare_baseline_source"] == "registry"


def test_build_periodic_scratch_challenger_schedule_attaches_selection_artifact_and_continue_override() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260630",
        observation_schema_version=None,
        stage1_timesteps=None,
        stage2_timesteps=None,
        eval_episodes=None,
        selection_artifact_path_by_trader={
            "stable": "/app/runtime_data/training_runs/rl_stable_fair/selection_symbols.json"
        },
        continue_overrides_by_trader={
            "stable": {
                "force_continue_artifact_id": "artifact_stable_fair",
                "force_continue_manifest_path": "/app/runtime_data/training_runs/rl_stable_fair/manifest.json",
                "force_continue_source": "periodic_scratch_challenger_explicit_continue",
            }
        },
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    node = out["stable"]
    assert node["selection_artifact_path"] == "/app/runtime_data/training_runs/rl_stable_fair/selection_symbols.json"
    assert node["force_continue_artifact_id"] == "artifact_stable_fair"
    assert node["force_continue_manifest_path"] == "/app/runtime_data/training_runs/rl_stable_fair/manifest.json"
    assert node["force_continue_source"] == "periodic_scratch_challenger_explicit_continue"


def test_build_periodic_scratch_challenger_schedule_does_not_auto_continue_when_only_selection_artifact_and_baseline_are_set() -> None:
    base = {
        "stable": {
            "formal_repeat_runs": 2,
            "disable_incumbent_continue": False,
        }
    }

    out = _build_periodic_scratch_challenger_schedule(
        base_schedule=base,
        traders=["stable"],
        cycle_id="psc_20260630_clean",
        observation_schema_version=None,
        stage1_timesteps=None,
        stage2_timesteps=None,
        eval_episodes=None,
        formal_repeat_runs=1,
        selection_artifact_path_by_trader={
            "stable": "/app/runtime_data/training_runs/rl_stable_fair/selection_symbols.json"
        },
        compare_baseline_run_id_by_trader={"stable": "rl_stable_fair"},
        compare_baseline_manifest_path_by_trader={"stable": "/app/runtime_data/training_runs/rl_stable_fair/manifest.json"},
        compare_baseline_artifact_id_by_trader={"stable": "artifact_stable_fair"},
        compare_baseline_as_of_date_by_trader={"stable": "2026-06-26"},
        compare_baseline_source_by_trader={"stable": "explicit_run_id"},
        requested_max_parallel_traders=4,
        expected_container="scheduler_iofast",
    )

    node = out["stable"]
    assert node["formal_repeat_runs"] == 1
    assert node["selection_artifact_path"] == "/app/runtime_data/training_runs/rl_stable_fair/selection_symbols.json"
    assert node["compare_baseline_run_id"] == "rl_stable_fair"
    assert node["compare_baseline_manifest_path"] == "/app/runtime_data/training_runs/rl_stable_fair/manifest.json"
    assert node["compare_baseline_artifact_id"] == "artifact_stable_fair"
    assert node["compare_baseline_as_of_date"] == "2026-06-26"
    assert node["compare_baseline_source"] == "explicit_run_id"
    assert "force_continue_artifact_id" not in node
    assert "force_continue_manifest_path" not in node
    assert "force_continue_source" not in node


def test_resolve_compare_baseline_by_trader_reads_registry_as_of_date_and_source(tmp_path: Path, monkeypatch) -> None:
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-18T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "artifact_stable_old",
                        "trader_type": "stable",
                        "as_of_date": "2026-06-05",
                        "manifest_path": "/app/runtime_data/training_runs/rl_stable_old/manifest.json",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("tools.run_rl_periodic_scratch_challenger._INCUMBENT_REGISTRY_PATH", registry_path)

    run_map, manifest_map, artifact_map, as_of_date_map, source_map = _resolve_compare_baseline_by_trader(
        traders=["stable", "trend"]
    )

    assert run_map == {"stable": "rl_stable_old"}
    assert manifest_map == {"stable": "/app/runtime_data/training_runs/rl_stable_old/manifest.json"}
    assert artifact_map == {"stable": "artifact_stable_old"}
    assert as_of_date_map == {"stable": "2026-06-05"}
    assert source_map == {"stable": "registry"}


def test_resolve_explicit_compare_baseline_by_trader_reads_manifest_identity(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day"
    manifest_path = run_dir / "manifest.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "stages": {
                    "artifact": {
                        "artifact_id": "artifact_stable_same_day",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    run_map, manifest_map, artifact_map, as_of_date_map, source_map = _resolve_explicit_compare_baseline_by_trader(
        raw_mapping="stable=rl_stable_same_day",
        traders=["stable"],
    )

    assert run_map == {"stable": "rl_stable_same_day"}
    assert manifest_map == {"stable": "/app/runtime_data/training_runs/rl_stable_same_day/manifest.json"}
    assert artifact_map == {"stable": "artifact_stable_same_day"}
    assert as_of_date_map == {"stable": "2026-06-17"}
    assert source_map == {"stable": "explicit_run_id"}


def test_resolve_explicit_compare_baseline_by_trader_reads_optuna_trial_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    run_dir = (
        repo_root
        / "runtime_data"
        / "experiments"
        / "optuna"
        / "study_a"
        / "trial_runtime"
        / "trial_000"
        / "training_runs"
        / "rl_trend_trial"
    )
    manifest_path = run_dir / "manifest.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_trend_trial",
                "trader_type": "trend",
                "as_of_date": "2026-07-03",
                "stages": {"artifact": {"artifact_id": "artifact_trend_trial"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    run_map, manifest_map, artifact_map, as_of_date_map, source_map = _resolve_explicit_compare_baseline_by_trader(
        raw_mapping="trend=rl_trend_trial",
        traders=["trend"],
    )

    assert run_map == {"trend": "rl_trend_trial"}
    assert manifest_map == {
        "trend": "/app/runtime_data/experiments/optuna/study_a/trial_runtime/trial_000/training_runs/rl_trend_trial/manifest.json"
    }
    assert artifact_map == {"trend": "artifact_trend_trial"}
    assert as_of_date_map == {"trend": "2026-07-03"}
    assert source_map == {"trend": "explicit_run_id"}


def test_resolve_selection_artifact_path_from_run_id_by_trader_reads_selection_file(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day"
    selection_path = run_dir / "selection_symbols.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    selection_path.write_text("{\"schema_version\":1}\n", encoding="utf-8")
    monkeypatch.chdir(repo_root)

    out = _resolve_selection_artifact_path_from_run_id_by_trader(
        raw_mapping="stable=rl_stable_same_day",
        traders=["stable"],
    )

    assert out == {"stable": "/app/runtime_data/training_runs/rl_stable_same_day/selection_symbols.json"}


def test_resolve_selection_artifact_path_from_run_id_by_trader_reads_optuna_trial_selection(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = tmp_path / "repo"
    run_dir = (
        repo_root
        / "runtime_data"
        / "experiments"
        / "optuna"
        / "study_a"
        / "trial_runtime"
        / "trial_000"
        / "training_runs"
        / "rl_trend_trial"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text("{}\n", encoding="utf-8")
    (run_dir / "selection_symbols.json").write_text("{\"schema_version\":1}\n", encoding="utf-8")
    monkeypatch.chdir(repo_root)

    out = _resolve_selection_artifact_path_from_run_id_by_trader(
        raw_mapping="trend=rl_trend_trial",
        traders=["trend"],
    )

    assert out == {
        "trend": "/app/runtime_data/experiments/optuna/study_a/trial_runtime/trial_000/training_runs/rl_trend_trial/selection_symbols.json"
    }


def test_resolve_continue_overrides_from_run_id_by_trader_reads_manifest_identity(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day"
    manifest_path = run_dir / "manifest.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "stages": {"artifact": {"artifact_id": "artifact_stable_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    out = _resolve_continue_overrides_from_run_id_by_trader(
        raw_mapping="stable=rl_stable_same_day",
        traders=["stable"],
    )

    assert out == {
        "stable": {
            "force_continue_artifact_id": "artifact_stable_same_day",
            "force_continue_manifest_path": "/app/runtime_data/training_runs/rl_stable_same_day/manifest.json",
            "force_continue_source": "periodic_scratch_challenger_explicit_continue",
        }
    }


def test_resolve_effective_as_of_date_falls_back_to_receipt_snapshot(monkeypatch) -> None:
    monkeypatch.setattr(
        "tools.run_rl_periodic_scratch_challenger._latest_snapshot_trade_date_ymd_from_receipts",
        lambda *, receipts_dir: "20260617",
    )
    monkeypatch.setattr(
        "tools.run_rl_periodic_scratch_challenger._ymd_to_iso",
        lambda ymd: "2026-06-17",
    )

    out = _resolve_effective_as_of_date(raw_as_of_date="")

    assert out == "2026-06-17"


def test_build_compare_baseline_mismatch_payload_blocks_old_registry_baseline() -> None:
    out = _build_compare_baseline_mismatch_payload(
        as_of_date="2026-06-17",
        traders=["stable", "trend"],
        compare_baseline_run_id_by_trader={"stable": "rl_stable_old", "trend": "rl_trend_current"},
        compare_baseline_as_of_date_by_trader={"stable": "2026-05-31", "trend": "2026-06-17"},
        compare_baseline_source_by_trader={"stable": "registry", "trend": "registry"},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "compare_baseline_as_of_date_mismatch_preflight"
    assert out["current_as_of_date"] == "2026-06-17"
    mismatches = out["mismatches"]
    assert isinstance(mismatches, list)
    assert mismatches == [
        {
            "trader_type": "stable",
            "compare_baseline_run_id": "rl_stable_old",
            "compare_baseline_as_of_date": "2026-05-31",
            "current_as_of_date": "2026-06-17",
            "compare_baseline_source": "registry",
        }
    ]


def test_resolve_completed_same_day_evidence_baseline_by_trader_prefers_latest_completed_match(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    old_run_dir = repo_root / "runtime_data" / "training_runs" / "rl_trend_same_day_old"
    new_run_dir = repo_root / "runtime_data" / "training_runs" / "rl_trend_same_day_new"
    old_run_dir.mkdir(parents=True, exist_ok=True)
    new_run_dir.mkdir(parents=True, exist_ok=True)
    (old_run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": "rl_trend_same_day_old",
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "status": "completed",
                "finished_at_utc": "2026-06-30T05:00:00Z",
                "metadata": {
                    "request_purpose": "trend_same_day_current_formal_baseline_evidence",
                },
                "stages": {"artifact": {"artifact_id": "artifact_old"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (new_run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": "rl_trend_same_day_new",
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "status": "completed",
                "finished_at_utc": "2026-06-30T06:00:00Z",
                "metadata": {
                    "request_purpose": "trend_same_day_current_formal_baseline_evidence",
                },
                "stages": {"artifact": {"artifact_id": "artifact_new"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    run_id_map, manifest_path_map, artifact_id_map, as_of_date_map, source_map = (
        _resolve_completed_same_day_evidence_baseline_by_trader(
            traders=["trend"],
            as_of_date="2026-06-26",
        )
    )

    assert run_id_map == {"trend": "rl_trend_same_day_new"}
    assert manifest_path_map == {
        "trend": "/app/runtime_data/training_runs/rl_trend_same_day_new/manifest.json"
    }
    assert artifact_id_map == {"trend": "artifact_new"}
    assert as_of_date_map == {"trend": "2026-06-26"}
    assert source_map == {"trend": "auto_same_day_evidence_run"}


def test_build_compare_baseline_completion_payload_blocks_running_explicit_baseline(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day"
    manifest_path = run_dir / "manifest.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "status": "running",
                "finished_at_utc": None,
                "stages": {"artifact": {"artifact_id": "artifact_stable_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    out = _build_compare_baseline_completion_payload(
        traders=["stable"],
        compare_baseline_run_id_by_trader={"stable": "rl_stable_same_day"},
        compare_baseline_manifest_path_by_trader={"stable": "/app/runtime_data/training_runs/rl_stable_same_day/manifest.json"},
        compare_baseline_source_by_trader={"stable": "explicit_run_id"},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "compare_baseline_not_completed_preflight"
    assert out["incomplete"] == [
        {
            "trader_type": "stable",
            "compare_baseline_run_id": "rl_stable_same_day",
            "compare_baseline_manifest_path": "/app/runtime_data/training_runs/rl_stable_same_day/manifest.json",
            "compare_baseline_status": "running",
            "compare_baseline_finished_at_utc": "",
        }
    ]


def test_build_explicit_compare_baseline_forbidden_payload_blocks_same_day_mapping() -> None:
    out = _build_explicit_compare_baseline_forbidden_payload(
        raw_mapping="stable=rl_stable_same_day",
        traders=["stable"],
        compare_baseline_manifest_path_by_trader={"stable": "/app/runtime_data/training_runs/rl_stable_same_day/manifest.json"},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "explicit_compare_baseline_forbidden_for_periodic_scratch_challenger"
    assert out["explicit_compare_baseline_run_id_by_trader"] == "stable=rl_stable_same_day"


def test_build_curriculum_schedule_override_forbidden_payload_blocks_longcycle_override() -> None:
    out = _build_curriculum_schedule_override_forbidden_payload(
        traders=["trend"],
        base_schedule={
            "trend": {
                "window_days": 80,
                "recent_adaptation_window_days": 30,
                "current_market_window_days": 30,
            }
        },
        schedule_overrides_by_trader={
            "trend": {
                "window_days": 365,
                "recent_adaptation_window_days": 120,
                "current_market_window_days": 60,
            }
        },
        algo_overrides_source={
            "source_type": "algo_overrides_json",
            "algo_overrides_json": "/app/runtime_data/tmp/rl_research_overrides/trend_longcycle.json",
        },
    )

    assert isinstance(out, dict)
    assert out["reason"] == "curriculum_schedule_override_forbidden_for_periodic_scratch_challenger"
    assert out["source_type"] == "algo_overrides_json"
    forbidden = out["forbidden"]
    assert isinstance(forbidden, list)
    assert forbidden[0]["trader_type"] == "trend"
    conflict_keys = [row["key"] for row in forbidden[0]["conflicting_curriculum_overrides"]]
    assert conflict_keys == [
        "window_days",
        "recent_adaptation_window_days",
        "current_market_window_days",
    ]


def test_build_explicit_compare_baseline_forbidden_payload_allows_same_day_evidence_manifest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day"
    manifest_path = run_dir / "manifest.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "status": "completed",
                "finished_at_utc": "2026-06-17T00:49:58Z",
                "metadata": {
                    "request_purpose": "stable_same_day_current_formal_baseline_evidence",
                },
                "stages": {"artifact": {"artifact_id": "artifact_stable_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    out = _build_explicit_compare_baseline_forbidden_payload(
        raw_mapping="stable=rl_stable_same_day",
        traders=["stable"],
        compare_baseline_manifest_path_by_trader={"stable": "/app/runtime_data/training_runs/rl_stable_same_day/manifest.json"},
    )

    assert out is None


def test_build_explicit_compare_baseline_forbidden_payload_allows_completed_research_fairness_baseline(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_explorer_candidate"
    manifest_path = run_dir / "manifest.json"
    runtime_path = (
        repo_root
        / "runtime_data"
        / "production_aligned_replay_runtime__research_formal_reference_explorer_rl_explorer_candidate_short25.json"
    )
    offline_eval_path = (
        repo_root
        / "runtime_data"
        / "trading_plan_offline_eval_history"
        / "2026-06-26_demo_trading_plan_offline_eval.json"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_explorer_candidate",
                "trader_type": "explorer",
                "as_of_date": "2026-06-26",
                "status": "completed",
                "finished_at_utc": "2026-06-29T11:40:00Z",
                "metadata": {
                    "request_purpose": "same_pool_paired_control",
                    "formal_reference_eval": {
                        "registry_override_path": "/app/runtime_data/training_runs/rl_explorer_candidate/formal_reference_eval/trader_rl_serving_registry_override.json",
                    },
                },
                "stages": {"artifact": {"artifact_id": "artifact_explorer_candidate"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    runtime_path.write_text(
        json.dumps(
            {
                "run_id": "production_aligned_replay_demo",
                "parent_trace_id": "rl_explorer_candidate",
                "alignment_mode": "formal-current",
                "status": "ok",
                "phase": "finished",
                "result_status": "ok",
                "effective_plan_root": "runtime_data/training_runs/rl_explorer_candidate/formal_reference_eval/generated_plans_current26/demo",
                "request": {
                    "alignment_mode": "formal-current",
                    "horizons": [25],
                    "window_sampling": "latest_only",
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "end_date": "2026-06-26",
                    "trader_rl_serving_registry_override_path": "runtime_data/training_runs/rl_explorer_candidate/formal_reference_eval/trader_rl_serving_registry_override.json",
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    offline_eval_path.write_text(
        json.dumps(
            {
                "run_id": "demo_eval",
                "window_end": "2026-06-26",
                "inputs": {
                    "plan_root": "runtime_data/training_runs/rl_explorer_candidate/formal_reference_eval/generated_plans_current26/demo",
                },
                "config": {
                    "horizons": [25],
                },
                "results": {
                    "explorer__25": {
                        "plan_coverage_ratio": 1.0,
                    }
                },
                "summary_by_label": {
                    "explorer__25": {
                        "total_return": 0.12,
                        "rolling_20d_profitability_after_fee_p50": 0.10,
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    out = _build_explicit_compare_baseline_forbidden_payload(
        raw_mapping="explorer=rl_explorer_candidate",
        traders=["explorer"],
        compare_baseline_manifest_path_by_trader={"explorer": "/app/runtime_data/training_runs/rl_explorer_candidate/manifest.json"},
    )

    assert out is None


def test_build_explicit_compare_baseline_forbidden_payload_blocks_research_baseline_without_fairness_closure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    run_dir = repo_root / "runtime_data" / "training_runs" / "rl_explorer_candidate"
    manifest_path = run_dir / "manifest.json"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_explorer_candidate",
                "trader_type": "explorer",
                "as_of_date": "2026-06-26",
                "status": "completed",
                "finished_at_utc": "2026-06-29T11:40:00Z",
                "metadata": {
                    "request_purpose": "same_pool_paired_control",
                    "formal_reference_eval": {
                        "registry_override_path": "/app/runtime_data/training_runs/rl_explorer_candidate/formal_reference_eval/trader_rl_serving_registry_override.json",
                    },
                },
                "stages": {"artifact": {"artifact_id": "artifact_explorer_candidate"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(repo_root)

    out = _build_explicit_compare_baseline_forbidden_payload(
        raw_mapping="explorer=rl_explorer_candidate",
        traders=["explorer"],
        compare_baseline_manifest_path_by_trader={"explorer": "/app/runtime_data/training_runs/rl_explorer_candidate/manifest.json"},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "explicit_compare_baseline_forbidden_for_periodic_scratch_challenger"
    assert out["disallowed"][0]["reason"] == "not_same_day_current_formal_baseline_evidence"


def test_build_selection_artifact_preflight_payload_blocks_when_schedule_drops_artifact() -> None:
    out = _build_selection_artifact_preflight_payload(
        traders=["stable"],
        derived_schedule={"stable": {"formal_repeat_runs": 2}},
        selection_artifact_path_by_trader={"stable": "/app/runtime_data/experiments/selection_artifacts/demo/stable.json"},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "selection_artifact_schedule_mismatch_preflight"
    assert out["mismatches"] == [
        {
            "trader_type": "stable",
            "expected_selection_artifact_path": "/app/runtime_data/experiments/selection_artifacts/demo/stable.json",
            "actual_selection_artifact_path": "",
        }
    ]


def test_build_selection_artifact_preflight_payload_blocks_when_artifact_file_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    out = _build_selection_artifact_preflight_payload(
        traders=["stable"],
        derived_schedule={
            "stable": {
                "selection_artifact_path": "/app/runtime_data/experiments/selection_artifacts/demo/stable.json"
            }
        },
        selection_artifact_path_by_trader={"stable": "/app/runtime_data/experiments/selection_artifacts/demo/stable.json"},
    )

    assert isinstance(out, dict)
    assert out["reason"] == "selection_artifact_path_not_found_preflight"
    missing = out["missing_files"]
    assert isinstance(missing, list)
    assert missing[0]["trader_type"] == "stable"
    assert missing[0]["selection_artifact_path"] == "/app/runtime_data/experiments/selection_artifacts/demo/stable.json"


def test_resolve_algo_overrides_input_supports_optuna_batch_summary(tmp_path: Path) -> None:
    batch_dir = tmp_path / "runtime_data" / "experiments" / "optuna_batch" / "optuna_batch_demo"
    summary_path = batch_dir / "summary.json"
    batch_dir.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "batch_id": "optuna_batch_demo",
                "study_tag": "rl4_demo",
                "trader_types": ["stable", "trend"],
                "artifacts": {
                    "experiment_root": str(batch_dir).replace("\\", "/"),
                },
                "trader_runs": [
                    {
                        "trader_type": "stable",
                        "returncode": 0,
                        "status": "completed",
                        "best_params": {"learning_rate": 0.0002},
                    },
                    {
                        "trader_type": "trend",
                        "returncode": 0,
                        "status": "completed",
                        "best_params": {"batch_size": 128},
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    algo_overrides, schedule_overrides, source = _resolve_algo_overrides_input(
        algo_overrides_json="",
        optuna_batch_summary_path=str(summary_path),
        traders=["stable", "trend"],
    )

    assert algo_overrides == {
        "stable": {"learning_rate": 0.0002},
        "trend": {"batch_size": 128},
    }
    assert schedule_overrides == {}
    assert source["source_type"] == "optuna_batch_summary"
    assert source["optuna_source_batch_id"] == "optuna_batch_demo"
    assert str(source["algo_overrides_json"]).endswith("algo_overrides_by_trader.json")


def test_resolve_algo_overrides_input_supports_combined_research_overrides_json(tmp_path: Path) -> None:
    payload_path = tmp_path / "research_overrides_by_trader.json"
    payload_path.write_text(
        json.dumps(
            {
                "stable": {
                    "algo_overrides": {"learning_rate": 0.0002},
                    "schedule_overrides": {"preferred_holding_count_min": 4},
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    algo_overrides, schedule_overrides, source = _resolve_algo_overrides_input(
        algo_overrides_json=str(payload_path),
        optuna_batch_summary_path="",
        traders=["stable"],
    )

    assert algo_overrides == {"stable": {"learning_rate": 0.0002}}
    assert schedule_overrides == {"stable": {"preferred_holding_count_min": 4}}
    assert source["source_type"] == "algo_overrides_json"


def test_main_dry_run_does_not_override_last_report_pointer(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    last_payload = {"status": "finished", "batch_id": "existing_real_run"}
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text(json.dumps(last_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
            "--dry-run",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert json.loads(last_path.read_text(encoding="utf-8")) == last_payload
    report_files = list(tmp_root.glob("*.json"))
    assert report_files


def test_main_blocks_curriculum_schedule_override_for_periodic_challenger(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    overrides_path = repo_root / "runtime_data" / "tmp" / "rl_research_overrides" / "trend_longcycle.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    overrides_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps(
            {
                "trend": {
                    "formal_repeat_runs": 2,
                    "disable_incumbent_continue": False,
                    "window_days": 80,
                    "recent_adaptation_window_days": 30,
                    "current_market_window_days": 30,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    overrides_path.write_text(
        json.dumps(
            {
                "trend": {
                    "schedule_overrides": {
                        "window_days": 365,
                        "recent_adaptation_window_days": 120,
                        "current_market_window_days": 60,
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "trend",
            "--algo-overrides-json",
            str(overrides_path),
            "--dry-run",
        ],
    )

    rc = m.main()

    assert rc == 2
    report_files = list(tmp_root.glob("*.json"))
    assert len(report_files) == 1
    payload = json.loads(report_files[0].read_text(encoding="utf-8"))
    assert payload["reason"] == "curriculum_schedule_override_forbidden_for_periodic_scratch_challenger"
    assert payload["forbidden"][0]["trader_type"] == "trend"
    assert not last_path.exists()


def test_main_real_run_updates_last_report_pointer(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
        ],
    )

    def _fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args=args[0], returncode=0, stdout='{"status":"finished"}', stderr="")

    monkeypatch.setattr(m.subprocess, "run", _fake_run)

    rc = m.main()

    assert rc == 0
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["status"] == "finished"
    assert last_payload["tool"] == "run_rl_periodic_scratch_challenger"


def test_main_real_run_invokes_training_schedule_as_module_from_repo_root(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )

    seen: dict[str, object] = {}

    monkeypatch.setattr(m, "_REPO_ROOT", repo_root)
    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
        ],
    )

    def _fake_run(*args, **kwargs):
        seen["command"] = args[0]
        seen["cwd"] = kwargs.get("cwd")
        return subprocess.CompletedProcess(args=args[0], returncode=0, stdout='{"status":"finished"}', stderr="")

    monkeypatch.setattr(m.subprocess, "run", _fake_run)

    rc = m.main()

    assert rc == 0
    command = seen["command"]
    assert isinstance(command, list)
    assert command[:3] == [sys.executable, "-m", "tools.run_rl_training_from_schedule"]
    assert seen["cwd"] == repo_root


def test_main_real_run_sets_last_pointer_to_running_before_completion(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )

    seen_running = {"value": False}

    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
        ],
    )

    real_write_json = m._write_json

    def _capturing_write_json(path, payload):
        real_write_json(path, payload)
        if Path(path) == last_path and payload.get("status") == "running":
            seen_running["value"] = True

    def _fake_run(*args, **kwargs):
        assert seen_running["value"] is True
        return subprocess.CompletedProcess(args=args[0], returncode=0, stdout='{"status":"finished"}', stderr="")

    monkeypatch.setattr(m, "_write_json", _capturing_write_json)
    monkeypatch.setattr(m.subprocess, "run", _fake_run)

    rc = m.main()

    assert rc == 0
    assert seen_running["value"] is True
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["status"] == "finished"
    assert last_payload["tool"] == "run_rl_periodic_scratch_challenger"


def test_main_real_run_generates_summary_and_handoff_when_final_batch_is_reported(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    final_batch_path = repo_root / "runtime_data" / "tmp" / "rl_training_batch" / "final_batch.json"
    finish_summary_path = repo_root / "runtime_data" / "tmp" / "challenger_finish_summary.txt"
    finish_log_path = repo_root / "runtime_data" / "tmp" / "challenger_finish_watch.log"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    final_batch_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    final_batch_path.write_text(
        json.dumps(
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
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    seen: dict[str, Path] = {}

    monkeypatch.chdir(repo_root)
    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    monkeypatch.setattr(m, "_DEFAULT_FINISH_SUMMARY_PATH", finish_summary_path)
    monkeypatch.setattr(m, "_DEFAULT_FINISH_LOG_PATH", finish_log_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
        ],
    )

    def _fake_generate_summary_and_handoff(**kwargs):
        seen["batch_path"] = kwargs["batch_path"]
        seen["summary_out_path"] = kwargs["summary_out_path"]
        seen["log_path"] = kwargs["log_path"]
        return {
            "summary_returncode": 0,
            "summary_out_path": str(kwargs["summary_out_path"]),
            "handoff_returncode": 0,
            "handoff_stdout": "ok",
            "handoff_stderr": "",
        }

    def _fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout=json.dumps(
                {
                    "status": "finished",
                    "result_path": "runtime_data/tmp/rl_training_batch/final_batch.json",
                },
                ensure_ascii=False,
            ),
            stderr="",
        )

    monkeypatch.setattr(m, "_generate_summary_and_handoff", _fake_generate_summary_and_handoff)
    monkeypatch.setattr(m.subprocess, "run", _fake_run)

    rc = m.main()

    assert rc == 0
    assert seen["batch_path"] == final_batch_path
    assert seen["summary_out_path"] == finish_summary_path
    assert seen["log_path"] == finish_log_path
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["status"] == "finished"
    assert last_payload["post_run_finalize"]["status"] == "generated"
    assert last_payload["post_run_finalize"]["batch_path"] == str(final_batch_path)
    assert last_payload["post_run_finalize"]["handoff_stdout"] == "ok"


def test_main_blocks_when_registry_baseline_as_of_date_mismatches(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    registry_path = repo_root / "runtime_data" / "trader_rl_incumbent_registry.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {
                        "artifact_id": "artifact_stable_old",
                        "trader_type": "stable",
                        "as_of_date": "2026-05-31",
                        "manifest_path": "/app/runtime_data/training_runs/rl_stable_old/manifest.json",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", registry_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
            "--as-of-date",
            "2026-06-17",
        ],
    )

    rc = m.main()

    assert rc == 2
    report_files = list(tmp_root.glob("*.json"))
    assert report_files
    payload = json.loads(report_files[0].read_text(encoding="utf-8"))
    assert payload["reason"] == "compare_baseline_as_of_date_mismatch_preflight"
    assert payload["current_as_of_date"] == "2026-06-17"


def test_main_blocks_when_explicit_same_day_baseline_run_id_mapping_is_passed(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    registry_path = repo_root / "runtime_data" / "trader_rl_incumbent_registry.json"
    same_day_manifest = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day" / "manifest.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    same_day_manifest.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {
                        "artifact_id": "artifact_stable_old",
                        "trader_type": "stable",
                        "as_of_date": "2026-05-31",
                        "manifest_path": "/app/runtime_data/training_runs/rl_stable_old/manifest.json",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    same_day_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "status": "completed",
                "finished_at_utc": "2026-06-17T00:49:58Z",
                "metadata": {
                    "request_purpose": "stable_not_evidence_run",
                },
                "stages": {"artifact": {"artifact_id": "artifact_stable_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(repo_root)
    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", registry_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
            "--as-of-date",
            "2026-06-17",
            "--compare-baseline-run-id-by-trader",
            "stable=rl_stable_same_day",
            "--dry-run",
        ],
    )

    rc = m.main()

    assert rc == 2
    report_files = list(tmp_root.glob("*.json"))
    assert report_files
    payload = json.loads(report_files[0].read_text(encoding="utf-8"))
    assert payload["reason"] == "explicit_compare_baseline_forbidden_for_periodic_scratch_challenger"
    assert payload["explicit_compare_baseline_run_id_by_trader"] == "stable=rl_stable_same_day"


def test_main_blocks_when_explicit_same_day_baseline_run_is_not_completed(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    same_day_manifest = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day" / "manifest.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    same_day_manifest.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    same_day_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "status": "running",
                "finished_at_utc": None,
                "stages": {"artifact": {"artifact_id": "artifact_stable_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(repo_root)
    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
            "--as-of-date",
            "2026-06-17",
            "--compare-baseline-run-id-by-trader",
            "stable=rl_stable_same_day",
            "--dry-run",
        ],
    )

    rc = m.main()

    assert rc == 2
    report_files = list(tmp_root.glob("*.json"))
    assert report_files
    payload = json.loads(report_files[0].read_text(encoding="utf-8"))
    assert payload["reason"] == "explicit_compare_baseline_forbidden_for_periodic_scratch_challenger"


def test_main_allows_completed_same_day_evidence_baseline_run_id_mapping(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    same_day_manifest = repo_root / "runtime_data" / "training_runs" / "rl_stable_same_day" / "manifest.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    same_day_manifest.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"stable": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    same_day_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_same_day",
                "trader_type": "stable",
                "as_of_date": "2026-06-17",
                "status": "completed",
                "finished_at_utc": "2026-06-17T00:49:58Z",
                "metadata": {
                    "request_purpose": "stable_same_day_current_formal_baseline_evidence",
                },
                "stages": {"artifact": {"artifact_id": "artifact_stable_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(repo_root)
    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "stable",
            "--as-of-date",
            "2026-06-17",
            "--compare-baseline-run-id-by-trader",
            "stable=rl_stable_same_day",
            "--dry-run",
        ],
    )

    rc = m.main()

    assert rc == 0


def test_main_auto_uses_completed_same_day_evidence_when_registry_baseline_is_stale(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    tmp_root = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger"
    last_path = repo_root / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger_last.json"
    base_schedule_path = repo_root / "config" / "training_schedule.json"
    registry_path = repo_root / "runtime_data" / "trader_rl_incumbent_registry.json"
    evidence_manifest = repo_root / "runtime_data" / "training_runs" / "rl_trend_same_day_ready" / "manifest.json"
    base_schedule_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_manifest.parent.mkdir(parents=True, exist_ok=True)
    base_schedule_path.write_text(
        json.dumps({"trend": {"formal_repeat_runs": 2, "disable_incumbent_continue": False}}, ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "trend": {
                        "artifact_id": "artifact_trend_old",
                        "trader_type": "trend",
                        "as_of_date": "2026-06-17",
                        "manifest_path": "/app/runtime_data/training_runs/rl_trend_old/manifest.json",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    evidence_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_trend_same_day_ready",
                "trader_type": "trend",
                "as_of_date": "2026-06-26",
                "status": "completed",
                "finished_at_utc": "2026-06-30T07:00:00Z",
                "metadata": {
                    "request_purpose": "trend_same_day_current_formal_baseline_evidence",
                },
                "stages": {"artifact": {"artifact_id": "artifact_trend_same_day"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(repo_root)
    monkeypatch.setattr(m, "_TMP_ROOT", tmp_root)
    monkeypatch.setattr(m, "_LAST_PATH", last_path)
    monkeypatch.setattr(m, "_INCUMBENT_REGISTRY_PATH", registry_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_periodic_scratch_challenger.py",
            "--base-schedule-path",
            str(base_schedule_path),
            "--trader-types",
            "trend",
            "--as-of-date",
            "2026-06-26",
            "--dry-run",
        ],
    )

    rc = m.main()

    assert rc == 0
    report_files = list(tmp_root.glob("*.json"))
    assert report_files
    payload = json.loads(report_files[0].read_text(encoding="utf-8"))
    schedule_path = repo_root / payload["generated_schedule_path"]
    schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
    trend_node = schedule["trend"]
    assert trend_node["compare_baseline_run_id"] == "rl_trend_same_day_ready"
    assert trend_node["compare_baseline_as_of_date"] == "2026-06-26"
    assert trend_node["compare_baseline_source"] == "auto_same_day_evidence_run"
