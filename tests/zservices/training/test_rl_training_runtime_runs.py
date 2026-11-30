"""
Path: tests/zservices/training/test_rl_training_runtime_runs.py
File: test_rl_training_runtime_runs.py
Role: manifest, history, registry, and scheduled-run coverage for trader RL training runtime
"""

from __future__ import annotations

# ruff: noqa: F403,F405,I001
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest
import torch
from tests.zservices.rl_training_runtime_test_support import (
    _FastFakeAlgo,
    _acquire_runtime_process_lock_with_retry,
    _build_action_space_identity,
    _build_bootstrap_incumbent_registry_lock_path,
    _build_incumbent_registry_lock_path,
    _build_bootstrap_incumbent_registry_row,
    _build_fallback_incumbent_candidate,
    _build_formal_fallback_continue_blocked_metadata,
    _build_research_only_fallback_compare_metadata,
    _build_smoke_continue_disabled_metadata,
    _build_stable_shadow_reset_metadata,
    _build_training_runtime_metadata,
    _install_fallback_incumbent_candidate,
    _install_fast_training_stub,
    _install_raw_fallback_candidate,
    _load_incumbent_registry_row,
    _load_manifest_from_result,
    _manifest_compare,
    _manifest_metadata,
    _prepare_training_runtime_fixture,
    _resolve_forced_continue_candidate,
    _resolve_incumbent_candidate,
    _resolve_shadow_reset_policy,
    _run_training_and_seed_incumbent_registry,
    _run_training_runtime_job,
    _select_algo,
    _write_bootstrap_incumbent_registry,
    _write_bootstrap_registry_candidate,
    _write_formal_no_write_manifest,
    _write_incumbent_registry,
    _write_registry_incumbent_row,
    run_scheduled_trader_rl_training_job,
)
from tests.zservices.training import rl_training_runtime_runs_extracted_tests as extracted_tests
from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_TRAINING_STEP_TIMING_SEMANTICS,
    get_formal_rl_observation_schema_version,
)
from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zservices.training.rl_training_runtime_metadata import (
    _resolve_optimization_context,
    _resolve_trader_rl_training_basic_params,
    _remove_optimization_context_compare_baseline,
)
from zservices.training.rl_training_runtime_training_flow_helpers import (
    _apply_research_continuous_action_mean_initialization,
    _build_training_env_kwargs_by_stage,
    _collect_episode_start_sampling_diagnostics,
)
from zservices.training.rl_training_runtime_training_setup_helpers import (
    _build_symbol_frame_map_content_digest,
)
from zservices.training.rl_training_runtime import _build_formal_candidate_snapshot_alignment
from zservices.training.rl_training_runtime_data import (
    build_formal_training_candidate_binding,
    _load_daily_selector_rankings,
    _load_candidate_pool,
    _load_candidate_snapshot_facts,
    _resolve_stage2_action_dates_from_market_calendar,
    _validate_stage2_daily_selector_projection,
    _validate_stage2_selector_model_time_boundary,
    _validate_stage2_selection_snapshot_alignment,
)
from zservices.governance.version_control import fingerprint_python_release_tree
from zservices.training.rl_training_runtime_incumbent import (
    _evaluate_fallback_incumbent_continue_guard,
    _is_reward_contract_only_mismatch,
    _is_training_step_timing_only_mismatch,
    _should_exclude_fallback_incumbent_from_compare,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _resolve_formal_reference_current_selector_snapshot_root,
)
import zservices.training.rl_training_runtime_eval_flow_helpers as eval_flow_helpers


def test_formal_candidate_binding_uses_canonical_selector_history_root_only_for_default_candidate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    candidate_path = Path("runtime_data/candidate_history/2026-11-05_candidate_symbols_by_trader.json")
    candidate_path.parent.mkdir(parents=True)
    candidate_path.write_text(
        json.dumps({"request": {"stock_selector_version_id": "selector-v1"}}),
        encoding="utf-8",
    )

    canonical = build_formal_training_candidate_binding(as_of_date="2026-11-05")
    canonical_binding = canonical["formal_candidate_snapshot_binding"]
    assert isinstance(canonical_binding, dict)
    assert canonical_binding["source_snapshot_root"] == "runtime_data/stock_selection_history"
    assert canonical_binding["expected_stock_selector_version_id"] == "selector-v1"

    explicit = build_formal_training_candidate_binding(
        as_of_date="2026-11-05",
        candidate_snapshot_path=Path("runtime_data/research/frozen_candidate.json"),
    )
    explicit_binding = explicit["formal_candidate_snapshot_binding"]
    assert isinstance(explicit_binding, dict)
    assert "source_snapshot_root" not in explicit_binding

    overridden = build_formal_training_candidate_binding(
        as_of_date="2026-11-05",
        source_snapshot_root="runtime_data/research/frozen_selector_history",
    )
    overridden_binding = overridden["formal_candidate_snapshot_binding"]
    assert isinstance(overridden_binding, dict)
    assert overridden_binding["source_snapshot_root"] == "runtime_data/research/frozen_selector_history"


def test_real_run_binds_initial_risk_config_to_learning_and_eval_envs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib

    import zservices.training.rl_training_runtime as runtime
    from strategies.risk.risk_manager import RiskManager

    _install_fast_training_stub(monkeypatch)
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    source = tmp_path / "paper_risk.json"
    source.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.3}}), encoding="utf-8")
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", source)
    original_instantiate = runtime._instantiate_training_env_from_factory_config
    captured = []

    def instantiate(config):
        env = original_instantiate(config)
        if config["kwargs"].get("risk_config_override") is not None:
            captured.append(env)
            source.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.1}}), encoding="utf-8")
        return env

    monkeypatch.setattr(runtime, "_instantiate_training_env_from_factory_config", instantiate)
    result = _run_training_runtime_job(
        trader_type="stable", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
        extra_metadata={"training_release_lane": "research_only", "registry_write_enabled": False,
            "disable_incumbent_continue": True, "active_symbol_permutation_policy": "episode_static_v1"},
    )
    assert result.get("success") is True
    _, manifest = _load_manifest_from_result(result)
    snapshot = _dict_payload(_manifest_metadata(manifest).get("training_risk_config_snapshot"))
    config = _dict_payload(snapshot.get("config"))
    canonical = json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    assert snapshot["config_sha256"] == hashlib.sha256(canonical).hexdigest()
    assert config["max_position_size"] == 0.3
    assert len(captured) >= 3
    assert all(env._risk_manager.config["max_position_size"] == 0.3 for env in captured)
    assert len({id(env._risk_manager) for env in captured}) == len(captured)
    assert RiskManager().config["max_position_size"] == 0.1


@pytest.mark.parametrize(
    "schema,quantity_context",
    [
        ("d1_observation_v13_execution_lot_candidate", False),
        ("d1_observation_v14_execution_quantity_candidate", True),
    ],
)
def test_execution_lot_candidate_real_run_wires_preparation_stages_eval_and_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schema: str, quantity_context: bool,
) -> None:
    import zservices.training.rl_training_runtime as runtime

    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    cyq_root = data_root.parent.parent / "stock" / "cyq_perf" / "symbol"
    cyq_root.mkdir(parents=True)
    for symbol in symbols:
        (cyq_root / f"{symbol}_cyq_perf.csv").write_text("date,winner_rate\n2025-01-01,0.5\n", encoding="utf-8")
    monkeypatch.setattr(runtime, "_metadata_resolve_trader_rl_training_runtime_paths",
        lambda _meta: (runtime_dir, data_root.parent.parent, data_root))
    # Feature-provider stubs isolate transport; they do not prove feature coverage or model quality.
    monkeypatch.setattr(runtime, "_initialize_sector_feature_runtime", lambda **_kwargs: {
        "enable_sector_features": True, "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False, "sector_provider": None,
    })
    monkeypatch.setattr(runtime, "_metadata_initialize_cyq_feature_runtime", lambda **_kwargs: (True, True, None, None))
    monkeypatch.setattr(runtime, "_metadata_initialize_stock_behavior_feature_runtime", lambda **_kwargs: (True, True, None, None))
    monkeypatch.setattr(runtime, "_initialize_market_env_feature_runtime", lambda **_kwargs: (
        True, False, True, False, True, False, True, False, None, None, None, "000001.SH", 120, [],
    ))
    monkeypatch.setattr("zservices.preflight.d1_observation_preflight_service.run_d1_observation_preflight",
        lambda **_kwargs: {"status": "success", "reason": "isolated_transport_fixture"})
    original_setup = runtime._helper_build_training_setup_context
    original_instantiate = runtime._instantiate_training_env_from_factory_config
    original_eval = runtime._helper_run_post_training_eval_flow_from_runtime_context
    stages = []
    environments = []

    def setup(**kwargs):
        assert kwargs["enable_execution_lot_context"] is True
        assert kwargs["enable_execution_quantity_context"] is quantity_context
        assert kwargs["enable_holding_age_context"] is False
        meta = kwargs["meta"]
        meta["market_env_features"] = {
            "preflight": {"model_training_sample_end_date": "2025-01-01"},
            "coverage": {
                "model_version_id": "isolated_transport_fixture",
                "index_symbol": "000001.SH",
                "range_start": "2025-01-01",
                "range_end": "2025-12-31",
                "pit_cutoff_date": "2025-12-31",
                "model_training_sample_end_date": "2025-01-01",
                "frame_content_digest": {
                    "sha256": "a" * 64,
                    "contract_version": "prepared_training_frame_digest_v1",
                    "stage": "bound_market_env_source",
                    "symbol_count": 1,
                    "row_count": 1,
                    "column_count_min": 1,
                    "column_count_max": 1,
                    "pandas_version": "test",
                },
            },
        }
        stages.append("prepared")
        return original_setup(**kwargs)

    def instantiate(config):
        assert config["kwargs"]["enable_execution_lot_context"] is True
        assert config["kwargs"]["enable_execution_quantity_context"] is quantity_context
        env = original_instantiate(config)
        environments.append(env)
        return env

    def evaluate(*, runtime_context):
        assert runtime_context["enable_execution_lot_context"] is True
        assert runtime_context["enable_execution_quantity_context"] is quantity_context
        assert runtime_context["training_env_common_kwargs"]["enable_execution_lot_context"] is True
        assert runtime_context["training_env_common_kwargs"]["enable_execution_quantity_context"] is quantity_context
        stages.append("post_eval")
        return original_eval(runtime_context=runtime_context)

    monkeypatch.setattr(runtime, "_helper_build_training_setup_context", setup)
    monkeypatch.setattr(runtime, "_instantiate_training_env_from_factory_config", instantiate)
    monkeypatch.setattr(runtime, "_helper_run_post_training_eval_flow_from_runtime_context", evaluate)
    result = _run_training_runtime_job(
        trader_type="stable", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
        extra_metadata={
            "observation_schema_version": schema,
            "enable_sector_features": True, "enable_cyq_features": True,
            "market_env_model_version_id": "isolated_transport_fixture",
            "training_release_lane": "research_only", "registry_write_enabled": False,
            "disable_incumbent_continue": True, "disable_incumbent_resolution": True, "mode": "smoke",
        },
    )
    assert result.get("success") is True, result
    manifest_path, manifest = _load_manifest_from_result(result)
    meta = _manifest_metadata(manifest)
    contract = meta["observation_contract"]
    assert contract["schema_version"] == schema
    assert contract["enable_execution_lot_context"] is True
    assert contract["enable_execution_quantity_context"] is quantity_context
    assert meta["enable_execution_lot_context"] is True
    assert meta["enable_execution_quantity_context"] is quantity_context
    assert meta["enable_holding_age_context"] is False
    assert stages == ["prepared", "post_eval"]
    assert len(environments) >= 3
    assert all(env._enable_execution_lot_context for env in environments)
    assert all(env._enable_execution_quantity_context is quantity_context for env in environments)
    shadow = json.loads((manifest_path.parent / "learning_fields_shadow.json").read_text(encoding="utf-8"))
    assert shadow["observation_contract"]["schema_version"] == schema
    assert shadow["observation_contract"]["enable_execution_lot_context"] is True
    assert shadow["observation_contract"]["enable_execution_quantity_context"] is quantity_context
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


def test_real_run_freezes_execution_facts_before_all_envs_and_persists_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copy import deepcopy

    import zservices.training.rl_training_runtime as runtime
    from share.utils import tradability_snapshot_loaders as loaders
    from zservices.training.rl_training_runtime_tradability_helpers import build_training_tradability_identity

    _install_fast_training_stub(monkeypatch)
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    raw_root = data_root.parent.parent
    monkeypatch.setattr(loaders, "_resolve_raw_root", lambda: str(raw_root))
    frame = pd.read_csv(data_root / f"{symbols[0]}_daily.csv")
    day = pd.Timestamp(str(frame["date"].iloc[-1])).strftime("%Y%m%d")
    source = raw_root / "stock" / "suspend" / "daily" / f"{day}_suspend.csv"
    source.parent.mkdir(parents=True)
    source.write_text("symbol,date,suspend_timing\n", encoding="utf-8")
    limit_root = raw_root / "stock" / "stk_limit" / "daily"
    limit_root.mkdir(parents=True)
    for date_value in frame["date"]:
        date_key = pd.Timestamp(str(date_value)).strftime("%Y%m%d")
        (limit_root / f"{date_key}_stk_limit.csv").write_text(
            "symbol,date,up_limit,down_limit\n"
            + "".join(f"{symbol},{date_key},999,1\n" for symbol in symbols),
            encoding="utf-8",
        )
    original_instantiate = runtime._instantiate_training_env_from_factory_config
    captured = []

    def instantiate(config):
        env = original_instantiate(config)
        snapshots = config["kwargs"].get("training_tradability_snapshots")
        if snapshots is not None:
            for symbol, data in config["kwargs"]["symbol_to_df"].items():
                for date_value in data["date"] if "date" in data else data.index:
                    date_key = pd.Timestamp(date_value).strftime("%Y%m%d")
                    assert symbol in snapshots[date_key]["stk_limit"]
            captured.append((env, deepcopy(snapshots)))
            source.write_text(f"symbol,date,suspend_timing\n{symbols[0]},{day},\n", encoding="utf-8")
        return env

    monkeypatch.setattr(runtime, "_instantiate_training_env_from_factory_config", instantiate)
    identities = []
    for attempt in range(2):
        captured.clear()
        result = _run_training_runtime_job(
            trader_type="stable", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
            extra_metadata={"training_release_lane": "research_only", "registry_write_enabled": False,
                "disable_incumbent_continue": True, "active_symbol_permutation_policy": "episode_static_v1"},
        )
        assert result["success"] is True
        _, manifest = _load_manifest_from_result(result)
        meta = _manifest_metadata(manifest)
        identity = meta["prepared_training_data_identity"]["execution_facts"]
        identities.append(identity)
        assert meta["training_seed_contract"]["execution_facts"] == identity
        assert len(captured) >= 3
        expected = set() if attempt == 0 else {symbols[0]}
        for env, snapshots in captured:
            assert env._training_tradability_bound is True
            assert env._tradability_snapshot_cache[day]["suspended"] == expected
            assert build_training_tradability_identity(snapshots) == identity
        assert len({id(env._tradability_snapshot_cache) for env, _ in captured}) == len(captured)
    assert identities[0] != identities[1]


def test_stage2_daily_selector_projection_loads_pit_rankings_and_validates_dates(
    tmp_path: Path,
) -> None:
    root = tmp_path / "frozen_selector"
    root.mkdir()
    decision_dates = pd.date_range("2025-01-20", periods=10, freq="D")
    for day in decision_dates:
        date_key = day.strftime("%Y-%m-%d")
        (root / f"{date_key}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": date_key,
                    "stock_selector_version_id": "selector-v1",
                    "stock_selection_by_trader": {
                        "trend": {
                            "trader_type": "trend",
                            "selected_symbols": ["AAA.SZ", "BBB.SZ"],
                            "scores": [0.9, 0.8],
                            "score_schema_version": "v2_float_aligned",
                            "diagnostics": {
                                "model_path": "/app/models/trend.pkl",
                                "label_version": "trend-label-v1",
                            },
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    loaded = _load_daily_selector_rankings(
        snapshot_root=root,
        trader_type="trend",
        required_dates=[day.strftime("%Y-%m-%d") for day in decision_dates],
    )
    frame_dates = pd.date_range("2025-01-01", periods=30, freq="D")
    validated = _validate_stage2_daily_selector_projection(
        rankings_by_date=loaded["rankings_by_date"],
        fine_map={
            "AAA.SZ": pd.DataFrame({"date": frame_dates}),
            "BBB.SZ": pd.DataFrame({"date": frame_dates}),
        },
        window_size=20,
        seat_symbol_count=2,
    )

    assert loaded["diagnostics"]["date_count"] == 10
    assert validated["diagnostics"]["stage2_action_step_count"] == 10
    assert list(validated["rankings_by_date"]) == [day.strftime("%Y-%m-%d") for day in decision_dates]

    drift_path = root / "2025-01-21_stock_selection_by_trader.json"
    drift_payload = json.loads(drift_path.read_text(encoding="utf-8"))
    drift_payload["stock_selection_by_trader"]["trend"]["diagnostics"]["model_path"] = "/app/models/trend-drifted.pkl"
    drift_payload["stock_selector_version_id"] = "selector-v2"
    drift_payload["stock_selection_by_trader"]["trend"]["score_schema_version"] = "selector_score_return_blend_v1"
    drift_path.write_text(json.dumps(drift_payload), encoding="utf-8")
    reloaded = _load_daily_selector_rankings(
        snapshot_root=root,
        trader_type="trend",
        required_dates=[day.strftime("%Y-%m-%d") for day in decision_dates],
    )
    assert reloaded["diagnostics"]["stock_selector_version_ids"] == [
        "selector-v1",
        "selector-v2",
    ]
    assert reloaded["diagnostics"]["score_schema_versions"] == [
        "selector_score_return_blend_v1",
        "v2_float_aligned",
    ]


def test_daily_selector_rankings_reject_missing_selector_version(tmp_path: Path) -> None:
    root = tmp_path / "frozen_selector"
    root.mkdir()
    (root / "2025-01-20_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2025-01-20",
                "stock_selector_version_id": "",
                "stock_selection_by_trader": {
                    "trend": {
                        "trader_type": "trend",
                        "selected_symbols": ["AAA.SZ"],
                        "scores": [0.9],
                        "score_schema_version": "v2_float_aligned",
                        "diagnostics": {
                            "model_path": "/app/models/trend.pkl",
                            "label_version": "trend-label-v1",
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="daily_selector_version_missing"):
        _load_daily_selector_rankings(
            snapshot_root=root,
            trader_type="trend",
            required_dates=["2025-01-20"],
        )


def test_daily_selector_rankings_ignore_unconsumed_legacy_snapshot(tmp_path: Path) -> None:
    root = tmp_path / "frozen_selector"
    root.mkdir()
    for date_key, version in (
        ("2025-01-19", "selector-old"),
        ("2025-01-20", "selector-current"),
    ):
        (root / f"{date_key}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": date_key,
                    "stock_selector_version_id": version,
                    "stock_selection_by_trader": {
                        "trend": {
                            "trader_type": "trend",
                            "selected_symbols": ["AAA.SZ"],
                            "scores": [0.9],
                            "score_schema_version": "v2_float_aligned",
                            "diagnostics": {
                                "model_path": "/app/models/trend.pkl",
                                "label_version": "trend-label-v1",
                            },
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    loaded = _load_daily_selector_rankings(
        snapshot_root=root,
        trader_type="trend",
        required_dates=["2025-01-20"],
    )

    assert list(loaded["rankings_by_date"]) == ["2025-01-20"]
    assert loaded["diagnostics"]["source_file_count"] == 1


def test_stage2_daily_selector_projection_rejects_terminal_pool_survivor_filter() -> None:
    frame_dates = pd.date_range("2025-01-01", periods=30, freq="D")
    action_dates = _resolve_stage2_action_dates_from_market_calendar(
        market_calendar=pd.DataFrame(index=frame_dates),
        keep_days=30,
        window_size=20,
    )
    required_dates = list(action_dates["required_state_dates"])
    rankings = {str(date_key): ["AAA.SZ", "BBB.SZ"] for date_key in required_dates}
    rankings[str(required_dates[0])] = ["AAA.SZ", "ENTERED_EARLY.SZ"]

    with pytest.raises(RuntimeError, match="stage2_daily_selector_candidate_data_missing"):
        _validate_stage2_daily_selector_projection(
            rankings_by_date=rankings,
            fine_map={
                "AAA.SZ": pd.DataFrame({"date": frame_dates}),
                "BBB.SZ": pd.DataFrame({"date": frame_dates}),
            },
            window_size=20,
            seat_symbol_count=2,
        )


def test_stage2_selection_snapshot_alignment_rejects_ordered_candidate_drift(
    tmp_path: Path,
) -> None:
    artifact_snapshot = tmp_path / "artifact_snapshot.json"
    binding_snapshot = tmp_path / "binding_snapshot.json"
    selection_artifact = tmp_path / "selection_symbols.json"
    common = {
        "as_of_date": "2026-08-04",
        "stock_selection_by_trader": {
            "trend": {
                "selected_symbols": ["AAA.SZ", "BBB.SZ"],
            }
        },
    }
    artifact_snapshot.write_text(json.dumps(common), encoding="utf-8")
    binding_payload = json.loads(json.dumps(common))
    binding_payload["stock_selection_by_trader"]["trend"]["selected_symbols"] = [
        "AAA.SZ",
        "CCC.SZ",
    ]
    binding_snapshot.write_text(json.dumps(binding_payload), encoding="utf-8")
    selection_artifact.write_text(
        json.dumps({"candidate_snapshot_path": artifact_snapshot.as_posix()}),
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="stage2_selection_snapshot_selected_symbols_mismatch",
    ):
        _validate_stage2_selection_snapshot_alignment(
            runtime_dir=tmp_path,
            trader_type="trend",
            selection_artifact_path=selection_artifact,
            binding_snapshot_path=binding_snapshot,
        )

    binding_snapshot.write_text(json.dumps(common), encoding="utf-8")
    _validate_stage2_selection_snapshot_alignment(
        runtime_dir=tmp_path,
        trader_type="trend",
        selection_artifact_path=selection_artifact,
        binding_snapshot_path=binding_snapshot,
    )


def test_rl_training_runtime_rejects_stage2_selection_snapshot_drift_before_training(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True)
    artifact_snapshot = runtime_dir / "artifact_snapshot.json"
    binding_snapshot = runtime_dir / "binding_snapshot.json"
    selection_artifact = runtime_dir / "selection_symbols.json"
    artifact_snapshot.write_text(
        json.dumps(
            {
                "as_of_date": "2025-08-07",
                "stock_selector_version_id": "selector-v1",
                "stock_selection_by_trader": {
                    "stable": {
                        "trader_type": "stable",
                        "selected_symbols": ["000001.SZ", "000002.SZ"],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    binding_payload = {
        "as_of_date": "2025-08-07",
        "stock_selector_version_id": "selector-v1",
        "stock_selection_by_trader": {
            "stable": {
                "trader_type": "stable",
                "selected_symbols": ["000001.SZ", "000003.SZ"],
            }
        },
    }
    for day in pd.date_range("2025-07-03", periods=36, freq="D"):
        date_key = day.strftime("%Y-%m-%d")
        (runtime_dir / f"{date_key}_stock_selection_by_trader.json").write_text(
            json.dumps({**binding_payload, "as_of_date": date_key}), encoding="utf-8",
        )

    def forbidden_algorithm(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("selection drift must be rejected before choosing a learning algorithm")

    monkeypatch.setattr("zservices.training.rl_training_runtime._select_algo", forbidden_algorithm)
    selection_artifact.write_text(
        json.dumps(
            {
                "trader_type": "stable",
                "candidate_snapshot_path": artifact_snapshot.as_posix(),
                "broad_symbols": ["000001.SZ", "000002.SZ"],
                "broad_train_symbols": ["000001.SZ", "000002.SZ"],
                "holdout_symbols": [],
                "fine_symbols": ["000001.SZ", "000002.SZ"],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="stage2_selection_snapshot_selected_symbols_mismatch",
    ):
        _run_training_fixture(
            tmp_path,
            symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
            extra_metadata={
                **_seat_env_training_metadata(action_space_family="continuous_target_position"),
                "as_of_date": "2025-08-07",
                "active_symbol_permutation_policy": "selector_daily_held_first_v1",
                "selection_artifact_path": selection_artifact.as_posix(),
                "formal_candidate_snapshot_binding": {
                    "source_snapshot_root": runtime_dir.as_posix(),
                    "candidate_snapshot_path": binding_snapshot.as_posix(),
                    "expected_stock_selector_version_id": "selector-v1",
                },
                "expected_candidate_stock_selector_version_id": "selector-v1",
            },
            candidate_snapshot_payload=binding_payload,
            candidate_snapshot_name=binding_snapshot.name,
        )


def test_stage2_selector_model_time_boundary_requires_data_not_later_than_decision(
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir()
    model_path = "/app/models/stock_selection_lgbm_ranker/trend.pkl"
    manifest_path = runtime_dir / "trend_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-10",
                "models": [
                    {
                        "trader_type": "trend",
                        "model_path": model_path,
                        "label_version": "trend-label-v1",
                    }
                ],
                "dataset_stats_by_trader": {"trend": {"config": {"end_yyyymmdd": "20260710"}}},
            }
        ),
        encoding="utf-8",
    )
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector-v1",
                    "config": {
                        "lgbm_ranker_model_paths": {"trend": model_path},
                    },
                    "metadata": {
                        "manifest_path_by_trader": {"trend": manifest_path.as_posix()},
                        "manifest_as_of_date_by_trader": {"trend": "2026-07-10"},
                    },
                },
                "history": [],
            }
        ),
        encoding="utf-8",
    )

    ready = _validate_stage2_selector_model_time_boundary(
        runtime_dir=runtime_dir,
        trader_type="trend",
        model_path=model_path,
        selector_version_id="selector-v1",
        expected_label_version="trend-label-v1",
        decision_date="2026-07-10",
    )
    assert ready["not_later_than_decision_date"] is True
    assert ready["data_knowable_cutoff_date"] == "2026-07-10"

    with pytest.raises(RuntimeError, match="stage2_selector_future_data_leakage"):
        _validate_stage2_selector_model_time_boundary(
            runtime_dir=runtime_dir,
            trader_type="trend",
            model_path=model_path,
            selector_version_id="selector-v1",
            expected_label_version="trend-label-v1",
            decision_date="2026-07-09",
        )


RL_TRAINING_RUNTIME_RUNS_CALLBACK_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)


def test_research_continuous_action_mean_initialization_defaults_to_noop() -> None:
    action_net = torch.nn.Linear(3, 2)
    before = action_net.bias.detach().clone()
    meta: dict[str, object] = {}

    _apply_research_continuous_action_mean_initialization(
        model=SimpleNamespace(policy=SimpleNamespace(action_net=action_net)),
        meta=meta,
        trader_type="explorer",
        action_space_family="continuous_target_position",
        training_mode="scratch_no_continue",
        algo_name="PPO",
    )

    assert torch.equal(action_net.bias.detach(), before)
    assert "policy_action_mean_initialization" not in meta


def test_research_continuous_action_mean_initialization_applies_and_records() -> None:
    action_net = torch.nn.Linear(3, 2)
    log_std = torch.nn.Parameter(torch.zeros(2))
    meta: dict[str, object] = {
        "research_continuous_action_mean_init": 0.25,
        "research_continuous_action_log_std_init": -1.3862943611198906,
        "training_release_lane": "research_only",
        "registry_write_enabled": False,
        "disable_incumbent_continue": True,
    }

    _apply_research_continuous_action_mean_initialization(
        model=SimpleNamespace(policy=SimpleNamespace(action_net=action_net, log_std=log_std)),
        meta=meta,
        trader_type="explorer",
        action_space_family="continuous_target_position",
        training_mode="scratch_no_continue",
        algo_name="PPO",
    )

    assert torch.allclose(action_net.bias.detach(), torch.full((2,), 0.25))
    assert torch.allclose(
        log_std.detach(),
        torch.full((2,), -1.3862943611198906),
    )
    evidence = _dict_payload(meta.get("policy_action_mean_initialization"))
    assert evidence["status"] == "applied"
    assert evidence["requested_bias"] == 0.25
    assert evidence["requested_log_std"] == pytest.approx(-1.3862943611198906)
    assert evidence["action_dimension"] == 2
    assert evidence["bias_after_mean"] == 0.25
    assert evidence["log_std_after_mean"] == pytest.approx(-1.3862943611198906)


def test_research_continuous_action_mean_initialization_rejects_warm_start() -> None:
    action_net = torch.nn.Linear(3, 2)
    meta: dict[str, object] = {
        "research_continuous_action_mean_init": 0.5,
        "training_release_lane": "research_only",
        "registry_write_enabled": False,
        "disable_incumbent_continue": True,
    }

    with pytest.raises(
        ValueError,
        match="research_continuous_action_mean_init_requires_scratch",
    ):
        _apply_research_continuous_action_mean_initialization(
            model=SimpleNamespace(policy=SimpleNamespace(action_net=action_net)),
            meta=meta,
            trader_type="explorer",
            action_space_family="continuous_target_position",
            training_mode="self_bootstrap_continue",
            algo_name="PPO",
        )


def _dict_payload(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _require_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return list(value)


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _fake_model_store() -> ModelArtifactStore:
    return ModelArtifactStore(persistence_type="filesystem")


def test_rl_training_runtime_marks_manifest_failed_before_reraising_keyboard_interrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )

    def _raise_keyboard_interrupt(**_kwargs: object) -> object:
        raise KeyboardInterrupt

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._helper_run_training_flow",
        _raise_keyboard_interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _run_training_runtime_job(
            trader_type="stable",
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
        )

    manifests = list((runtime_dir / "training_runs").glob("*/manifest.json"))
    assert len(manifests) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    assert manifest["finished_at_utc"]
    assert manifest["error"] == "training_interrupted:KeyboardInterrupt"
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


def test_rl_training_runtime_arms_failure_finalizer_before_initial_manifest_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    import zservices.training.rl_training_runtime as runtime_module

    monkeypatch.setattr(
        runtime_module,
        "_initialize_market_env_feature_runtime",
        lambda **_kwargs: (False, False, False, False, False, False, False, False, None, None, "disabled_by_test", "000001.SH", 120, []),
    )
    original_write_manifest = runtime_module._finalization_write_training_run_manifest
    calls = 0

    def _interrupt_on_initial_write(*, manifest: object, manifest_path: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise KeyboardInterrupt("received_SIGTERM")
        original_write_manifest(manifest=manifest, manifest_path=manifest_path)

    monkeypatch.setattr(
        runtime_module,
        "_finalization_write_training_run_manifest",
        _interrupt_on_initial_write,
    )

    with pytest.raises(KeyboardInterrupt):
        _run_training_runtime_job(
            trader_type="stable",
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
        )

    manifests = list((runtime_dir / "training_runs").glob("*/manifest.json"))
    assert len(manifests) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    assert manifest["error"] == "training_interrupted:KeyboardInterrupt"
    assert calls >= 2
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


@pytest.mark.parametrize("failing_preflight", ["d1", "recent_fair25d"])
def test_rl_training_runtime_terminalizes_preflight_failure_before_training(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failing_preflight: str,
) -> None:
    import zservices.training.rl_training_runtime as runtime_module

    metadata: dict[str, object] = {}
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    monkeypatch.setattr(
        runtime_module,
        "_initialize_sector_feature_runtime",
        lambda **_kwargs: {
            "enable_sector_features": True,
            "enable_sector_weak_moneyflow_features": False,
            "enable_sector_raw_facts": False,
            "sector_provider": None,
        },
    )
    monkeypatch.setattr(
        runtime_module,
        "_initialize_market_env_feature_runtime",
        lambda **_kwargs: (False, False, False, False, False, False, False, False, None, None, "disabled_by_test", "000001.SH", 120, []),
    )
    monkeypatch.setattr(
        runtime_module,
        "_helper_attach_broad_feature_layers",
        lambda **kwargs: {
            "broad_map": kwargs["broad_map"],
            "market_env_feature_frame": None,
        },
    )
    monkeypatch.setattr(
        runtime_module,
        "_helper_attach_fine_feature_layers",
        lambda **kwargs: kwargs["fine_map"],
    )
    if failing_preflight == "d1":
        expected_error = "d1_observation_preflight_blocked:cyq_perf_not_aligned"
        monkeypatch.setattr(
            "zservices.preflight.d1_observation_preflight_service.run_d1_observation_preflight",
            lambda **_kwargs: {"status": "blocked", "reason": "cyq_perf_not_aligned"},
        )
    else:
        from datetime import datetime

        from zservices.market_env.model_management import ModelRegistry, ModelVersion

        latest_complete = "2025-08-08"
        version_id = "incumbent-created-on-first-plan-day"
        registry = ModelRegistry(str(tmp_path / "models" / "registry"))
        registry.register_version(ModelVersion(
            version_id=version_id, model_type="KMeansTransformer", config_hash="fixture",
            created_at=datetime(2025, 7, 14, 9), training_data_hash="fixture",
            performance_metrics={"sample_dates": {"start": "2024-01-01", "end": "2025-07-13"}},
            model_size_mb=0.0, tags=["market_env"],
        ))
        model_path = registry.versions_file.parent / "models" / f"{version_id}.pkl"
        model_path.parent.mkdir(exist_ok=True)
        model_path.write_bytes(b"isolated MarketEnv registry fixture")
        frozen_registry = tmp_path / "frozen_incumbents.json"
        incumbents = {}
        for seat in ("stable", "trend", "opportunistic", "explorer"):
            manifest = tmp_path / f"{seat}_incumbent.json"
            manifest.write_text(json.dumps({"metadata": {
                "observation_contract": {"feature_count": 1},
                "enable_market_env_features": seat == "trend",
                "market_env_model_version_id": version_id if seat == "trend" else "",
            }}), encoding="utf-8")
            incumbents[seat] = {"manifest_path": str(manifest)}
        frozen_registry.write_text(json.dumps({"incumbents": incumbents}), encoding="utf-8")
        metadata = {
            "schedule_mode": "formal",
            "formal_repeat_confirmation_required": True,
            "promotion_metric_scope": "recent_fair25d",
            "promotion_candidate_selection_policy": "pre_registered_single_candidate",
            "frozen_incumbent_registry_path": str(frozen_registry),
            "registry_write_enabled": False,
        }
        expected_error = "policy_raw_bound_market_env_identity_invalid"
        monkeypatch.setattr(
            "zservices.preflight.d1_observation_preflight_service.run_d1_observation_preflight",
            lambda **kwargs: {"status": "success", "latest_complete_trade_date": kwargs["as_of_date"]},
        )
        monkeypatch.setattr(
            "zservices.preflight.d1_observation_preflight_service.resolve_latest_date_based_complete_trade_date",
            lambda: latest_complete,
        )
    monkeypatch.setattr(runtime_module, "_select_algo", lambda *_args, **_kwargs: pytest.fail("preflight reached training"))

    result = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        extra_metadata=metadata,
    )

    assert result.get("success") is False
    assert result["error"] == expected_error
    assert result.get("manifest_path"), result
    manifest_path = Path(str(result["manifest_path"]))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    assert manifest["error"] == expected_error
    progress_files = list((runtime_dir / "tmp" / "rl_training_progress").glob("*.json"))
    assert len(progress_files) == 1
    progress = json.loads(progress_files[0].read_text(encoding="utf-8"))
    assert progress["status"] == "failed"
    assert progress["error"] == manifest["error"]
    receipt_files = list((runtime_dir / "tmp" / "run_receipts").glob("*__exception__*.json"))
    assert len(receipt_files) == 1
    receipt = json.loads(receipt_files[0].read_text(encoding="utf-8"))
    assert receipt["payload"]["run_id"] == manifest["run_id"]
    assert receipt["payload"]["status"] == "failed"
    history = json.loads((runtime_dir / "training_history.json").read_text(encoding="utf-8"))
    assert len(history) == 1
    assert history[0]["status"] == "failed"
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


@pytest.fixture(autouse=True)
def _fast_training_runtime(monkeypatch, tmp_path: Path) -> dict[str, object]:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.training import rl_training_runtime_market_env as market_env

    _install_fast_training_stub(monkeypatch)
    monkeypatch.setenv("RL_TRAINING_PREPARED_CACHE_ROOT", str(tmp_path / "rl_training_prepared_cache"))
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: [],
    )
    # Transport tests supply synthetic facts, never the workstation's active model.
    version = "synthetic_training_transport_v1"
    facts_root = tmp_path / "synthetic_market_env_facts"
    facts_root.mkdir()
    dates = pd.date_range("2023-01-01", "2027-12-31", freq="D", name="trade_date")
    calendar_path = facts_root / "synthetic_trading_calendar.csv"
    pd.DataFrame(
        {"cal_date": dates.strftime("%Y%m%d"), "is_open": 1}
    ).to_csv(calendar_path, index=False)
    local_calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    local_calendar_path.parent.mkdir(parents=True)
    local_calendar_path.write_bytes(calendar_path.read_bytes())
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr(facts, "_resolve_trading_calendar_path", lambda: calendar_path)
    frame = pd.DataFrame(
        {"market_env_model_version_id": version, **market_env._build_market_env_default_feature_row()},
        index=dates,
    )
    facts_path = facts_root / f"market_env_daily_facts__000001.SH__{version}.csv"
    frame.to_csv(facts_path)
    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", facts_root)

    def model_context(model_version_id: str) -> dict[str, object]:
        if model_version_id != version:
            return {"status": "model_version_missing", "model_version_id": model_version_id}
        return {
            "status": "ready", "model_version_id": version,
            "model_feature_profile": "synthetic_transport", "model_feature_count": 1,
            "model_training_sample_start_date": "2022-01-01",
            "model_training_sample_end_date": "2022-12-31",
            "model_training_sample_dates_source": "synthetic_transport_fixture",
        }

    monkeypatch.setattr(market_env, "resolve_market_env_model_context", model_context)
    monkeypatch.setattr(market_env, "resolve_active_market_env_model_context", lambda: model_context(version))
    monkeypatch.setattr("zservices.training.rl_training_runtime._resolve_active_market_env_version_id", lambda **_kwargs: version)
    load_calls: list[str] = []

    class SyntheticIndexDataManager:
        def load_index_data(self, symbol: str, *, start_date: str, end_date: str,
            with_indicators: bool = False) -> pd.DataFrame:
            assert symbol == "000001.SH"
            load_calls.append(symbol)
            selected = dates[(dates >= pd.Timestamp(start_date)) & (dates <= pd.Timestamp(end_date))]
            return pd.DataFrame({"trade_date": selected, "close": 100.0, "volume": 1000.0})

    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", SyntheticIndexDataManager)
    return {"version": version, "facts_path": facts_path, "load_calls": load_calls}


def test_training_transport_fixture_rejects_mismatched_bound_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    _fast_training_runtime: dict[str, object],
) -> None:
    facts_path = _fast_training_runtime["facts_path"]
    assert isinstance(facts_path, Path)
    frame = pd.read_csv(facts_path)
    frame["market_env_model_version_id"] = "different_synthetic_version"
    frame.to_csv(facts_path, index=False)
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    def forbidden_learning(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("invalid bound facts must fail before an algorithm is selected")

    monkeypatch.setattr("zservices.training.rl_training_runtime._select_algo", forbidden_learning)
    with pytest.raises(RuntimeError, match="formal_market_env_bound_facts_not_ready"):
        _run_training_runtime_job(
            trader_type="stable", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
        )
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


@pytest.mark.parametrize(
    ("lane", "explicit_binding", "rebuilt_has_gap", "expect_rebuild", "expect_ready"),
    [
        ("research_only", True, False, True, True),
        ("research_only", True, True, True, False),
        ("research_only", False, False, False, False),
        ("formal_challenger", True, False, True, True),
        ("formal_challenger", True, True, True, False),
    ],
)
def test_training_recovers_bound_facts_tail_for_formal_or_explicit_research_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _fast_training_runtime: dict[str, object],
    lane: str, explicit_binding: bool, rebuilt_has_gap: bool, expect_rebuild: bool, expect_ready: bool,
) -> None:
    from zservices.training import rl_training_runtime_market_env as market_env

    path = _fast_training_runtime["facts_path"]
    assert isinstance(path, Path)
    version = str(_fast_training_runtime["version"])
    frame = pd.read_csv(path, parse_dates=["trade_date"]).set_index("trade_date")
    frame.loc[:"2025-08-04"].to_csv(path)
    frozen_bytes = path.read_bytes()
    rebuild_cutoffs: list[str] = []

    def rebuild(
        *, model_version_id: str, index_symbol: str, as_of_date: str, lookback_days: int,
    ) -> tuple[pd.DataFrame, dict[str, object]]:
        assert model_version_id == version and index_symbol == "000001.SH"
        assert lookback_days > 0
        rebuild_cutoffs.append(as_of_date)
        result = frame.loc[:as_of_date]
        if rebuilt_has_gap:
            result = result.drop(index=pd.Timestamp("2025-08-03"))
        return result, {"status": "ready", "model_version_id": version, "index_symbol": index_symbol}

    monkeypatch.setattr(market_env, "build_market_env_daily_facts_frame_for_model_version", rebuild)
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    metadata = {"training_release_lane": lane, "registry_write_enabled": False}
    if explicit_binding:
        metadata["market_env_model_version_id"] = version

    def stop_before_learning(_trader: str, *, meta: dict[str, object]) -> None:
        assert expect_ready
        features = meta["market_env_features"]
        assert isinstance(features, dict)
        preflight = features["preflight"]
        coverage = features["coverage"]
        assert preflight["effective_ready"] is True
        assert coverage["cache_source"] == "bound_market_env_run_local_rebuild"
        assert len(coverage["frame_content_digest"]["sha256"]) == 64
        raise KeyboardInterrupt("market_env_preparation_verified")

    monkeypatch.setattr("zservices.training.rl_training_runtime._select_algo", stop_before_learning)
    if expect_ready:
        expected_error, match = KeyboardInterrupt, "market_env_preparation_verified"
    else:
        expected_error, match = RuntimeError, "formal_market_env_bound_facts_not_ready"
    with pytest.raises(expected_error, match=match):
        _run_training_runtime_job(
            trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
            universe_symbols=symbols, extra_metadata=metadata,
        )

    assert rebuild_cutoffs == (["2025-08-08"] if expect_rebuild else [])
    assert path.read_bytes() == frozen_bytes
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


def test_training_transport_fixture_never_reads_formal_market_env_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _fast_training_runtime: dict[str, object],
) -> None:
    from zservices.market_env.model_management import ModelRegistry

    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("transport fixture must not read a formal model or active facts")

    monkeypatch.setattr(ModelRegistry, "get_version", forbidden)
    monkeypatch.setattr(ModelRegistry, "get_current_version", forbidden)
    monkeypatch.setattr("zservices.training.rl_training_runtime_market_env.load_market_env_daily_facts_frame", forbidden)
    original_read_csv = pd.read_csv

    def read_csv(path, *args, **kwargs):
        candidate = Path(path)
        if "market_env_daily_facts" in candidate.name:
            assert candidate.is_relative_to(tmp_path)
        return original_read_csv(path, *args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", read_csv)
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    result = _run_training_runtime_job(
        trader_type="stable", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
    )
    assert result.get("success") is True, result
    _, manifest = _load_manifest_from_result(result)
    metadata = _manifest_metadata(manifest)
    assert metadata["market_env_model_version_id"] == _fast_training_runtime["version"]
    market_env_features = metadata["market_env_features"]
    assert isinstance(market_env_features, dict)
    preflight = market_env_features["preflight"]
    assert isinstance(preflight, dict)
    assert preflight["effective_ready"] is True
    assert preflight["effective_source"] == "bound_market_env_daily_facts"
    assert _fast_training_runtime["load_calls"]


globals().update({name: getattr(extracted_tests, name) for name in dir(extracted_tests) if name.startswith("test_")})


def _assert_formal_observation_manifest_contract(meta: dict, eval_metrics: dict, quality_gate: dict) -> None:
    formal_observation_schema = get_formal_rl_observation_schema_version("stable")
    observation_contract = (meta or {}).get("observation_contract") if isinstance(meta, dict) else {}
    observation_runtime_consistency = (meta or {}).get("observation_runtime_consistency") if isinstance(meta, dict) else {}
    assert isinstance(quality_gate, dict)
    assert "passed" in quality_gate
    assert "reasons" in quality_gate
    assert str(quality_gate.get("win_rate_metric_name") or "") == "positive_day_rate"
    assert "positive_day_rate_mean" in quality_gate
    assert "trade_win_rate_mean" in quality_gate
    assert isinstance(eval_metrics, dict)
    assert "positive_day_rate_mean" in eval_metrics
    assert "trade_win_rate_mean" in eval_metrics
    sell_diag = eval_metrics.get("sell_execution_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert isinstance(sell_diag, dict)
    assert "trade_win_rate_mean" in sell_diag
    assert "sell_profit_trade_count_mean" in sell_diag
    assert "sell_loss_trade_count_mean" in sell_diag
    assert str((meta or {}).get("optimization_lane") or "") == "baseline"
    assert str((meta or {}).get("optimization_pack_id") or "").startswith("baseline__stable__")
    assert str((meta or {}).get("compare_baseline_source") or "") != ""
    assert str((meta or {}).get("optimization_summary_line") or "").startswith("优化类型=基线续训｜")
    assert str((meta or {}).get("observation_profile") or "") == formal_observation_schema
    assert str((meta or {}).get("observation_profile_effective") or "") == f"custom_from_{formal_observation_schema}"
    observation_profile_status = str((meta or {}).get("observation_profile_status") or "")
    assert "explicit_flag_override" in observation_profile_status.split("__and__")
    assert str((meta or {}).get("observation_schema_version") or "") == formal_observation_schema
    assert str((meta or {}).get("observation_schema_lifecycle") or "") == "formal"
    assert bool((meta or {}).get("observation_schema_history_only")) is False
    feature_set_id = str((meta or {}).get("feature_set_id") or "")
    assert feature_set_id.startswith(f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech23__fund0__sector0__cyq0__market0")
    assert "__seatmarket16" in feature_set_id
    assert str((meta or {}).get("observation_builder_id") or "") == "seat_portfolio_env_v1"
    assert isinstance(observation_contract, dict)
    assert int(observation_contract.get("feature_count") or 0) >= 37
    assert int((observation_contract.get("feature_group_counts") or {}).get("technical") or 0) >= 21
    feature_group_counts = _dict_payload(observation_contract.get("feature_group_counts"))
    market_env_count = int(feature_group_counts.get("market_env") or 0)
    seat_global_market_env_count = int(feature_group_counts.get("seat_global_market_env") or 0)
    assert market_env_count >= 0
    if seat_global_market_env_count > 0:
        assert "__market0__" in feature_set_id
        assert f"__seatmarket{seat_global_market_env_count}" in feature_set_id
    else:
        assert f"__market{market_env_count}__" in feature_set_id
    assert int((observation_contract.get("feature_group_counts") or {}).get("market_env_probe") or 0) == 0
    assert int((observation_contract.get("feature_group_counts") or {}).get("stock_behavior") or 0) >= 5
    assert int((observation_contract.get("feature_group_counts") or {}).get("portfolio") or 0) >= 5
    assert isinstance(observation_runtime_consistency, dict)
    assert observation_runtime_consistency.get("status") == "ok"
    entries = observation_runtime_consistency.get("entries")
    assert isinstance(entries, list)
    assert len(entries) >= 3
    assert {str(item.get("stage") or "") for item in entries} >= {"stage1_train_env", "stage2_train_env", "eval_env"}


def test_formal_candidate_snapshot_alignment_requires_same_as_of_date(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_path = runtime_dir / "candidate_history" / "2026-07-14_candidate_symbols_by_trader.json"
    snapshot_path.parent.mkdir(parents=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "request": {"as_of_date": "2026-07-14", "trader_types": ["stable"]},
                "candidate_symbols_by_trader": {"stable": ["000001.SZ"]},
            }
        ),
        encoding="utf-8",
    )

    ready = _build_formal_candidate_snapshot_alignment(
        meta={"mode": "formal", "candidate_snapshot_path": str(snapshot_path)},
        runtime_dir=runtime_dir,
        as_of_date="2026-07-14",
    )
    assert ready["status"] == "ready"
    assert ready["candidate_snapshot_as_of_date"] == "2026-07-14"

    blocked = _build_formal_candidate_snapshot_alignment(
        meta={"mode": "formal", "candidate_snapshot_path": str(snapshot_path)},
        runtime_dir=runtime_dir,
        as_of_date="2026-07-15",
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "candidate_snapshot_as_of_date_mismatch"


def test_research_smoke_rejects_latest_candidate_snapshot_from_future_date(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        json.dumps(
            {
                "request": {"as_of_date": "2026-09-30", "trader_types": ["stable"]},
                "candidate_symbols_by_trader": {"stable": ["000001.SZ"]},
            }
        ),
        encoding="utf-8",
    )

    blocked = _build_formal_candidate_snapshot_alignment(
        meta={"mode": "smoke"},
        runtime_dir=runtime_dir,
        as_of_date="2026-09-29",
    )

    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "candidate_snapshot_as_of_date_mismatch"
    assert blocked["candidate_snapshot_as_of_date"] == "2026-09-30"


def test_research_smoke_blocks_when_same_date_candidate_history_is_missing(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    expected_path = runtime_dir / "candidate_history" / "2026-09-29_candidate_symbols_by_trader.json"

    blocked = _build_formal_candidate_snapshot_alignment(
        meta={
            "mode": "smoke",
            "research_candidate_snapshot_binding": {
                "status": "missing",
                "candidate_snapshot_path": str(expected_path),
                "expected_as_of_date": "2026-09-29",
            },
        },
        runtime_dir=runtime_dir,
        as_of_date="2026-09-29",
    )

    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "research_candidate_snapshot_not_ready"
    assert blocked["candidate_snapshot_path"] == str(expected_path)


def test_formal_candidate_snapshot_alignment_requires_explicit_selector_version_match(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_path = runtime_dir / "research" / "current_selector_candidate.json"
    snapshot_path.parent.mkdir(parents=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "request": {
                    "as_of_date": "2026-07-14",
                    "trader_types": ["stable"],
                    "stock_selector_version_id": "selector_current",
                },
                "candidate_symbols_by_trader": {"stable": ["000001.SZ"]},
            }
        ),
        encoding="utf-8",
    )

    ready = _build_formal_candidate_snapshot_alignment(
        meta={
            "mode": "formal",
            "candidate_snapshot_path": str(snapshot_path),
            "expected_candidate_stock_selector_version_id": "selector_current",
        },
        runtime_dir=runtime_dir,
        as_of_date="2026-07-14",
    )
    assert ready["status"] == "ready"
    assert ready["candidate_stock_selector_version_id"] == "selector_current"

    blocked = _build_formal_candidate_snapshot_alignment(
        meta={
            "mode": "formal",
            "candidate_snapshot_path": str(snapshot_path),
            "expected_candidate_stock_selector_version_id": "selector_other",
        },
        runtime_dir=runtime_dir,
        as_of_date="2026-07-14",
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "candidate_snapshot_selector_version_mismatch"


def test_formal_selector_snapshot_can_be_training_candidate_pool(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_path = runtime_dir / "research" / "2026-07-24_stock_selection_by_trader.json"
    snapshot_path.parent.mkdir(parents=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-24",
                "stock_selector_version_id": "selector_current",
                "stock_selection_by_trader": {
                    "trend": {"selected_symbols": ["000002.SZ", "000001.SZ", "000002.SZ"]},
                    "stable": {"selected_symbols": ["000003.SZ"]},
                },
            }
        ),
        encoding="utf-8",
    )

    assert _load_candidate_pool(
        runtime_dir=runtime_dir,
        trader_type="trend",
        explicit_path=snapshot_path,
    ) == ["000002.SZ", "000001.SZ"]
    facts = _load_candidate_snapshot_facts(runtime_dir=runtime_dir, explicit_path=snapshot_path)
    assert facts["candidate_snapshot_kind"] == "formal_selector_snapshot_selected_symbols_v1"
    assert facts["candidate_snapshot_as_of_date"] == "2026-07-24"
    assert facts["candidate_stock_selector_version_id"] == "selector_current"
    assert facts["candidate_snapshot_trader_counts"] == {"trend": 3, "stable": 1}

    aligned = _build_formal_candidate_snapshot_alignment(
        meta={
            "mode": "formal",
            "candidate_snapshot_path": str(snapshot_path),
            "expected_candidate_stock_selector_version_id": "selector_current",
        },
        runtime_dir=runtime_dir,
        as_of_date="2026-07-24",
    )
    assert aligned["status"] == "ready"

    smoke_aligned = _build_formal_candidate_snapshot_alignment(
        meta={
            "mode": "smoke",
            "candidate_snapshot_path": str(snapshot_path),
            "expected_candidate_stock_selector_version_id": "selector_current",
        },
        runtime_dir=runtime_dir,
        as_of_date="2026-07-24",
    )
    assert smoke_aligned["status"] == "ready"


def test_formal_reference_sidecar_requires_bound_current_selector_snapshot_root(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = runtime_dir / "research" / "current_selector" / "batch"
    snapshot_root.mkdir(parents=True)
    trading_days = ["2026-07-13", "2026-07-14"]
    for trading_day in trading_days:
        (snapshot_root / f"{trading_day}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": trading_day,
                    "stock_selector_version_id": "selector_current",
                }
            ),
            encoding="utf-8",
        )
    candidate_path = runtime_dir / "research" / "candidate_symbols.json"
    candidate_path.write_text(
        json.dumps({"diagnostics": {"source_snapshot_path": str(snapshot_root / "2026-07-14_stock_selection_by_trader.json")}}),
        encoding="utf-8",
    )

    ready = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector_current",
        },
        trading_days=trading_days,
    )
    assert ready["status"] == "ok"
    assert ready["snapshot_root"] == snapshot_root.as_posix()

    (snapshot_root / "2026-07-13_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-13",
                "stock_selector_version_id": "selector_stale",
            }
        ),
        encoding="utf-8",
    )
    blocked = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector_current",
        },
        trading_days=trading_days,
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "formal_candidate_snapshot_selector_version_mismatch"


def test_formal_reference_sidecar_blocks_required_binding_without_selector_version(tmp_path: Path) -> None:
    blocked = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path / "runtime_data",
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": "runtime_data/candidate_history/2026-07-24_candidate_symbols_by_trader.json",
            "expected_as_of_date": "2026-07-24",
            "expected_stock_selector_version_id": "",
        },
        trading_days=["2026-07-24"],
    )

    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "formal_candidate_snapshot_selector_version_required"


def test_formal_reference_uses_trader_model_identity_for_mixed_selector_registry(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = runtime_dir / "research" / "mixed_selector"
    snapshot_root.mkdir(parents=True)
    trading_days = ["2026-07-13", "2026-07-14"]
    explorer_model_path = "/app/models/stock_selection_lgbm_ranker/explorer__v1.pkl"
    for trading_day in trading_days:
        (snapshot_root / f"{trading_day}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": trading_day,
                    "stock_selector_version_id": "aggregate_selector_v2",
                    "stock_selection_by_trader": {"explorer": {"diagnostics": {"model_path": explorer_model_path}}},
                }
            ),
            encoding="utf-8",
        )
    candidate_path = snapshot_root / "2026-07-14_stock_selection_by_trader.json"
    candidate_payload = json.loads(candidate_path.read_text(encoding="utf-8"))
    candidate_payload["stock_selector_version_id"] = "explorer_selector_v1"
    candidate_path.write_text(json.dumps(candidate_payload), encoding="utf-8")

    ready = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": str(candidate_path),
            "source_snapshot_root": str(snapshot_root),
            "expected_stock_selector_version_id": "explorer_selector_v1",
        },
        trading_days=trading_days,
        trader_type="explorer",
    )
    assert ready["status"] == "ok"
    assert ready["selector_identity_scope"] == "trader_model_path"
    assert ready["stock_selector_model_path"] == explorer_model_path

    stale_payload = json.loads((snapshot_root / "2026-07-13_stock_selection_by_trader.json").read_text(encoding="utf-8"))
    stale_payload["stock_selection_by_trader"]["explorer"]["diagnostics"]["model_path"] = "/app/models/stock_selection_lgbm_ranker/explorer__v2.pkl"
    (snapshot_root / "2026-07-13_stock_selection_by_trader.json").write_text(
        json.dumps(stale_payload),
        encoding="utf-8",
    )
    blocked = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": str(candidate_path),
            "source_snapshot_root": str(snapshot_root),
            "expected_stock_selector_version_id": "explorer_selector_v1",
        },
        trading_days=trading_days,
        trader_type="explorer",
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "formal_candidate_snapshot_trader_model_path_mismatch"


def test_formal_candidate_snapshot_alignment_requires_selector_version(tmp_path: Path) -> None:
    blocked = _build_formal_candidate_snapshot_alignment(
        meta={
            "mode": "formal",
            "candidate_snapshot_path": "runtime_data/candidate_history/2026-07-24_candidate_symbols_by_trader.json",
            "formal_candidate_snapshot_binding": {"status": "required"},
        },
        runtime_dir=tmp_path / "runtime_data",
        as_of_date="2026-07-24",
    )

    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "formal_candidate_snapshot_selector_version_required"


def test_formal_reference_sidecar_accepts_explicit_frozen_snapshot_root(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = runtime_dir / "research" / "frozen_selector"
    snapshot_root.mkdir(parents=True)
    trading_days = ["2026-07-13", "2026-07-14"]
    for trading_day in trading_days:
        (snapshot_root / f"{trading_day}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": trading_day,
                    "stock_selector_version_id": "selector_current",
                }
            ),
            encoding="utf-8",
        )
    candidate_path = runtime_dir / "candidate_history" / "candidate_symbols.json"
    candidate_path.parent.mkdir(parents=True)
    candidate_path.write_text("{}", encoding="utf-8")

    ready = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector_current",
            "source_snapshot_root": str(snapshot_root),
        },
        trading_days=trading_days,
    )

    assert ready["status"] == "ok"
    assert ready["snapshot_root"] == snapshot_root.as_posix()


def test_formal_reference_sidecar_rebuilds_run_isolated_current_selector_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    canonical_root = runtime_dir / "stock_selection_history"
    canonical_root.mkdir(parents=True)
    trading_days = ["2026-07-13", "2026-07-14"]
    for trading_day in trading_days:
        (canonical_root / f"{trading_day}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": trading_day,
                    "stock_selector_version_id": "selector_stale",
                }
            ),
            encoding="utf-8",
        )
    candidate_path = runtime_dir / "candidate_history" / "candidate_symbols.json"
    candidate_path.parent.mkdir(parents=True)
    candidate_path.write_text("{}", encoding="utf-8")
    isolated_root = tmp_path / "run" / "formal_reference_eval" / "current_selector_snapshot_history"
    captured: dict[str, object] = {}

    def _fake_rebuild(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "ok",
            "snapshot_root": str(isolated_root.as_posix()),
            "stock_selector_version_id": "selector_current",
            "source": "run_isolated_current_selector_snapshot_rebuild",
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        _fake_rebuild,
    )

    resolved = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector_current",
            "source_snapshot_root": str(canonical_root),
        },
        trading_days=trading_days,
        isolated_snapshot_root=isolated_root,
    )

    assert resolved["status"] == "ok"
    assert resolved["snapshot_root"] == isolated_root.as_posix()
    assert captured["snapshot_root"] == isolated_root
    assert captured["expected_selector_version"] == "selector_current"


def test_formal_reference_sidecar_uses_canonical_history_without_current_selector_binding(
    tmp_path: Path,
) -> None:
    resolved = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path / "runtime_data",
        formal_candidate_snapshot_binding={
            "candidate_snapshot_path": "runtime_data/stock_selection_history/2026-07-14_candidate_symbols_by_trader.json",
        },
        trading_days=["2026-07-13", "2026-07-14"],
    )

    assert resolved["status"] == "canonical_history"
    assert resolved["reason"] == "canonical_history_default"


def test_resolve_training_basic_params_defaults_to_latest_stock_selection_snapshot(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = runtime_dir / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-07-01_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    (snapshot_root / "2026-07-02_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    meta: dict[str, Any] = {"runtime_dir": str(runtime_dir)}

    out = _resolve_trader_rl_training_basic_params(
        meta=meta,
        trader_type="trend",
        window_days=None,
        trigger_source=None,
    )

    assert str(out.get("as_of_date") or "") == "2026-07-02"
    assert str(meta.get("as_of_date_source") or "") == "latest_stock_selection_history"
    assert str(meta.get("as_of_date_fallback_snapshot_root") or "").endswith("stock_selection_history")


def test_resolve_training_basic_params_keeps_explicit_as_of_date(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = runtime_dir / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-07-02_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    meta: dict[str, Any] = {"runtime_dir": str(runtime_dir), "as_of_date": "2026-07-03"}

    out = _resolve_trader_rl_training_basic_params(
        meta=meta,
        trader_type="trend",
        window_days=None,
        trigger_source=None,
    )

    assert str(out.get("as_of_date") or "") == "2026-07-03"
    assert str(meta.get("as_of_date_source") or "") == "explicit"


def test_resolve_training_basic_params_rejects_missing_as_of_date(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    meta: dict[str, Any] = {"runtime_dir": str(runtime_dir)}

    with pytest.raises(ValueError, match="training_as_of_date_unresolved"):
        _resolve_trader_rl_training_basic_params(
            meta=meta,
            trader_type="trend",
            window_days=None,
            trigger_source=None,
        )

    assert str(meta.get("as_of_date_source") or "") == "unavailable"


def _assert_runtime_timing_contract(meta: dict) -> None:
    runtime_timing = (meta or {}).get("runtime_timing") if isinstance(meta, dict) else {}
    segments = (runtime_timing or {}).get("segments") if isinstance(runtime_timing, dict) else {}
    assert isinstance(runtime_timing, dict)
    assert str(runtime_timing.get("started_at_utc") or "").endswith("Z")
    assert isinstance(segments, dict)
    for key in (
        "selection_broad_load",
        "selection_and_data_prep_total",
        "warm_start_total",
        "stage1_learn",
        "stage1_progress_write",
        "stage1_rollout_collection",
        "stage1_policy_update_approx",
        "stage2_env_build",
        "stage2_contract_checks",
        "stage2_set_env",
        "stage2_learn",
        "stage2_progress_write",
        "stage2_rollout_collection",
        "stage2_policy_update_approx",
        "eval_total",
        "artifact_save",
        "learning_fields_shadow",
        "total_runtime",
    ):
        seg = segments.get(key)
        assert isinstance(seg, dict)
        assert float(seg.get("seconds") or 0.0) >= 0.0
    assert int((segments.get("stage1_rollout_collection") or {}).get("rollout_count") or 0) >= 0
    assert int((segments.get("stage2_rollout_collection") or {}).get("rollout_count") or 0) >= 0
    assert str((segments.get("stage1_policy_update_approx") or {}).get("method") or "") == ("learn_total_minus_rollout_minus_progress_write")
    assert str((segments.get("stage2_policy_update_approx") or {}).get("method") or "") == ("learn_total_minus_rollout_minus_progress_write")


def _assert_manifest_history_contract(*, history_path: Path, manifest_path: Path) -> None:
    history = json.loads(history_path.read_text(encoding="utf-8"))
    assert isinstance(history, list)
    latest_history = history[-1]
    assert list(latest_history.keys()) == ("timestamp status trainer trader_type window_days as_of_date run_id run_dir manifest_path artifact_id metrics selection metadata").split()
    assert latest_history["status"] == "completed"
    assert latest_history["trainer"] == "trader_rl_runtime"
    assert latest_history["manifest_path"] == manifest_path.as_posix()
    history_compare = latest_history.get("metrics", {}).get("compare", {})
    assert sorted(history_compare.keys()) == ["promotion_decision"]
    assert isinstance(history_compare.get("promotion_decision"), dict)


def _assert_learning_fields_shadow_contract(*, shadow_path: Path, manifest: dict) -> None:
    manifest_meta = _manifest_metadata(manifest)
    expected_schema = str(manifest_meta.get("observation_schema_version") or "")
    expected_feature_set_id = str(manifest_meta.get("feature_set_id") or "")
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert shadow.get("mode") == "shadow"
    assert shadow.get("trader_type") == "stable"
    assert shadow.get("run_id") == manifest.get("run_id")
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    assert isinstance(symbols_payload, dict)
    assert symbols_payload
    symbols_dict = _dict_payload(symbols_payload)
    first = symbols_dict.get("000001.SZ") or next(iter(symbols_dict.values()))
    assert isinstance(first, dict)
    assert "local_intended_target_position_before_position_sizing" in first
    assert "local_urgency_before_rebalance_scheduler" in first
    assert str(first.get("observation_schema_version") or "") == expected_schema
    assert str(first.get("feature_set_id") or "") == expected_feature_set_id


def _assert_risk_pressure_reward_scale_contract(
    meta: dict,
    *,
    requested: float,
    effective: float,
    guardrail_status: str,
    guardrail_reason: str,
    mode_value: str,
    formal_cap: float | None = None,
) -> None:
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_requested") or 0.0) == requested
    if formal_cap is not None:
        assert float((meta or {}).get("formal_risk_pressure_reward_scale_cap") or 0.0) == formal_cap
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == effective
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == effective
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == effective
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == guardrail_status
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == guardrail_reason
    assert str((meta or {}).get("reward_shaping_guardrail_mode_source") or "") == "schedule_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_value") or "") == mode_value


def _run_training_fixture(
    tmp_path: Path,
    *,
    trader_type: str = "stable",
    symbols: list[str] | None = None,
    candidate_symbols_by_trader: dict[str, list[str]] | None = None,
    write_default_candidate_symbols: bool = True,
    extra_metadata: dict | None = None,
    candidate_snapshot_payload: dict | None = None,
    candidate_snapshot_name: str = "candidate_symbols_by_trader__partial_stable__demo.json",
) -> tuple[Path, Path, list[str], dict]:
    symbols_eff = list(symbols or ["000001.SZ", "000002.SZ"])
    candidate_map = candidate_symbols_by_trader
    if candidate_map is None and write_default_candidate_symbols:
        candidate_map = {trader_type: symbols_eff}
    metadata_extra = dict(extra_metadata or {})
    metadata_extra.setdefault(
        "observation_schema_version",
        get_formal_rl_observation_schema_version(trader_type),
    )
    candidate_snapshot_as_of_date = str(metadata_extra.get("as_of_date") or "2026-04-18")
    data_root, runtime_dir, symbols_eff = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols_eff,
        candidate_symbols_by_trader=candidate_map,
        candidate_snapshot_as_of_date=candidate_snapshot_as_of_date,
    )
    if candidate_snapshot_payload is not None:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        candidate_snapshot_path = runtime_dir / candidate_snapshot_name
        candidate_snapshot_path.write_text(
            json.dumps(candidate_snapshot_payload, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        metadata_extra["candidate_snapshot_path"] = str(candidate_snapshot_path)
    metadata = _build_training_runtime_metadata(
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols_eff,
        extra_metadata=metadata_extra,
    )
    res = run_scheduled_trader_rl_training_job(
        trader_type=trader_type,
        window_days=90,
        trigger_source="test",
        market_env_judge=object(),
        extra_metadata=metadata,
    )
    assert res.get("success") is True
    return data_root, runtime_dir, symbols_eff, res


def _seat_env_training_metadata(
    *,
    action_space_family: str = "bucketed_target_position",
    seed: int = 123,
    stage1_timesteps: int = 16,
    stage2_timesteps: int = 8,
) -> dict:
    return {
        "env_family": "seat_portfolio_v1",
        "action_space_family": action_space_family,
        "seat_symbol_count": 2,
        "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
        "stage1_timesteps": int(stage1_timesteps),
        "stage2_timesteps": int(stage2_timesteps),
        "seed": int(seed),
    }


def _diagnostic_vector_env_metadata(
    *,
    action_space_family: str = "continuous_target_position",
    seed: int = 123,
    stage1_timesteps: int = 64,
    stage2_timesteps: int = 32,
    eval_episodes: int = 2,
) -> dict:
    metadata = _seat_env_training_metadata(
        action_space_family=action_space_family,
        seed=seed,
        stage1_timesteps=stage1_timesteps,
        stage2_timesteps=stage2_timesteps,
    )
    metadata.update(
        {
            "vector_env_enabled": True,
            "vector_env_backend": "dummy",
            "vector_env_num_envs": 2,
            "vector_env_mode": "diagnostic_only",
            "eval_episodes": int(eval_episodes),
        }
    )
    return metadata


def test_rl_training_runtime_persists_distribution_risk_candidate_contract(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "enable_market_env_features": True,
            "enable_market_env_raw_facts": True,
            "enable_stock_behavior_features": True,
            "enable_distribution_risk_candidate_features": True,
        },
    )

    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    contract = dict(meta.get("observation_contract") or {})
    signature = dict(meta.get("model_compatibility_signature") or {})

    assert str(meta.get("observation_schema_version") or "") == (get_formal_rl_observation_schema_version("stable"))
    assert "__drisk6__" in str(meta.get("feature_set_id") or "")
    assert str(signature.get("feature_set_id") or "") == str(meta.get("feature_set_id") or "")
    assert bool(contract.get("enable_distribution_risk_candidate_features")) is True
    assert int((contract.get("feature_group_counts") or {}).get("distribution_risk_candidate") or 0) == 6
    assert "distribution_risk_score" in list((contract.get("feature_groups") or {}).get("distribution_risk_candidate") or [])


def test_rl_training_runtime_manifest_records_runtime_code_identity(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, result = _run_training_fixture(tmp_path)
    _manifest_path, manifest = _load_manifest_from_result(result)
    metadata = _manifest_metadata(manifest)
    identity = metadata.get("runtime_code_identity")

    assert isinstance(identity, dict)
    assert identity.get("status") == "ok"
    assert identity.get("algorithm") == "python_release_tree_content_sha256_v7"
    assert identity.get("source_root")
    assert identity.get("sha256")
    assert len(str(identity.get("sha256"))) == 64
    assert int(identity.get("python_file_count") or 0) > 0


def test_python_release_tree_fingerprint_tracks_runtime_source_only(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    runtime = source / "runtime_data"
    runtime.mkdir()
    runtime_file = runtime / "ignored.py"
    runtime_file.write_text("runtime = 1\\n", encoding="utf-8")
    source_file = source / "module.py"
    source_file.write_text("value = 1\\n", encoding="utf-8")

    initial_digest, initial_count = fingerprint_python_release_tree(source_root=source)
    runtime_file.write_text("runtime = 2\\n", encoding="utf-8")
    runtime_digest, runtime_count = fingerprint_python_release_tree(source_root=source)
    source_file.write_text("value = 2\\n", encoding="utf-8")
    changed_digest, changed_count = fingerprint_python_release_tree(source_root=source)

    assert (initial_digest, initial_count) == (runtime_digest, runtime_count)
    assert changed_digest != initial_digest
    assert changed_count == 1


def test_rl_training_runtime_persists_step_cyclic_permutation_identity(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={"active_symbol_permutation_policy": "step_cyclic_v1"},
    )

    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    signature = dict(meta.get("model_compatibility_signature") or {})

    assert meta["active_symbol_permutation_policy_requested"] == "step_cyclic_v1"
    assert meta["active_symbol_permutation_policy_effective"] == "step_cyclic_v1"
    assert signature["active_symbol_permutation_policy"] == "step_cyclic_v1"
    sampling = dict(meta.get("episode_start_sampling") or {})
    stage1_envs = list(dict(sampling.get("stage1") or {}).get("envs") or [])
    stage2_envs = list(dict(sampling.get("stage2") or {}).get("envs") or [])
    assert sampling["status"] == "observed"
    assert sampling["scope"] == "training_environments_only"
    assert sampling["stage1_policy"] == "fixed_zero_v1"
    assert sampling["stage2_policy"] == "fixed_zero_v1"
    assert "registry_write_allowed" not in sampling
    assert stage1_envs and stage2_envs
    assert all(row["policy"] == "fixed_zero_v1" for row in stage1_envs + stage2_envs)
    assert all("start_steps" not in row for row in stage1_envs + stage2_envs)
    assert all(
        row["unique_start_steps"] == ([0] if row["episode_count"] else [])
        for row in stage1_envs + stage2_envs
    )


def test_episode_start_sampling_persistence_omits_unbounded_episode_details() -> None:
    class _DiagnosticEnv:
        def get_episode_start_sampling_diagnostics(self) -> dict[str, object]:
            return {
                "policy": "fixed_zero_v1",
                "episode_count": 10_000,
                "episode_max_steps": 35,
                "start_steps": [0] * 10_000,
                "unique_start_steps": [0],
            }

    sampling = _collect_episode_start_sampling_diagnostics(_DiagnosticEnv())
    rows = list(sampling["envs"])

    assert sampling["env_count"] == 1
    assert rows == [
        {
            "policy": "fixed_zero_v1",
            "episode_count": 10_000,
            "episode_max_steps": 35,
            "unique_start_steps": [0],
        }
    ]


def test_prepared_frame_digest_covers_index_dtype_columns_and_values() -> None:
    frame = pd.DataFrame(
        {"close": pd.Series([10.0, 11.0], dtype="float64")},
        index=pd.date_range("2026-08-18", periods=2, name="trade_date"),
    )
    base = _build_symbol_frame_map_content_digest(
        {"000001.SZ": frame},
        stage="stage1_broad",
    )
    copied = _build_symbol_frame_map_content_digest(
        {"000001.SZ": frame.copy()},
        stage="stage1_broad",
    )
    changed_value = frame.copy()
    changed_value.iloc[1, 0] = 12.0
    changed_index = frame.copy()
    changed_index.index = pd.date_range("2026-08-17", periods=2, name="trade_date")

    assert base["sha256"] == copied["sha256"]
    assert base["sha256"] != _build_symbol_frame_map_content_digest(
        {"000001.SZ": changed_value},
        stage="stage1_broad",
    )["sha256"]
    assert base["sha256"] != _build_symbol_frame_map_content_digest(
        {"000001.SZ": changed_index},
        stage="stage1_broad",
    )["sha256"]
    assert base["covers"] == ["symbol", "index", "columns", "dtype", "values"]


@pytest.mark.parametrize("explicit_recent_window", [True, False])
def test_post_eval_digest_tracks_full_warmup_and_each_actual_static_slice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    explicit_recent_window: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    run_eval = eval_flow_helpers.run_eval_once
    calls: list[tuple[dict, dict]] = []

    def capture_eval(**kwargs):
        result = run_eval(**kwargs)
        calls.append((kwargs, result))
        return result

    monkeypatch.setattr(eval_flow_helpers, "run_eval_once", capture_eval)
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"],
        extra_metadata={
            **_seat_env_training_metadata(action_space_family="continuous_target_position"),
            "schedule_mode": "smoke",
            **({"recent_adaptation_window_days": 45} if explicit_recent_window else {}),
            "registry_write_enabled": False,
        },
    )
    _manifest_path, manifest = _load_manifest_from_result(res)
    metadata = _manifest_metadata(manifest)
    curriculum = _dict_payload(metadata.get("curriculum_window_plan"))
    effective_stats = _dict_payload(curriculum.get("effective_stats"))
    fine_stats = _dict_payload(effective_stats.get("fine"))
    assert curriculum["recent_adaptation_window_days"] == 45
    assert curriculum["current_market_window_days"] == 30
    assert fine_stats["keep_days"] == 45
    prepared = _dict_payload(metadata.get("prepared_training_data_identity"))
    stage2 = _dict_payload(prepared.get("stage2_fine"))
    assert stage2["row_count"] == fine_stats["rows_after"]
    assert stage2["row_count"] == 45 * _require_int(stage2["symbol_count"])
    assert len(calls) == 2
    long_kwargs, long_result = calls[0]
    recent_kwargs, recent_result = calls[1]
    for kwargs, result in calls:
        expected = _build_symbol_frame_map_content_digest(
            kwargs["eval_symbol_map"], stage="post_training_eval"
        )
        assert result["prepared_training_data_identity"] == expected
    long_identity = long_result["prepared_training_data_identity"]
    recent_identity = recent_result["prepared_training_data_identity"]
    assert long_identity["row_count"] > recent_identity["row_count"]
    assert manifest["metrics"]["eval"]["prepared_training_data_identity"] == long_identity
    expected_identity_keys = {
        "contract_version", "stage1_broad", "stage2_fine", "execution_facts", "promotion_authority",
        "training_step_timing_semantics",
    }
    if bool(metadata.get("enable_market_env_features")):
        expected_identity_keys.add("market_env_bound_input")
    assert set(prepared) == expected_identity_keys
    assert prepared["training_step_timing_semantics"] == RL_TRAINING_STEP_TIMING_SEMANTICS
    repeated = run_eval(**long_kwargs)
    assert repeated == long_result
    full_map = long_kwargs["eval_symbol_map"]
    changed_map = {symbol: frame.copy() for symbol, frame in full_map.items()}
    frame = next(iter(changed_map.values()))
    assert len(frame) > 45
    frame.loc[frame.index[0], "close"] += 1.0
    original_fine_slice = {symbol: data.tail(45) for symbol, data in full_map.items()}
    changed_fine_slice = {symbol: data.tail(45) for symbol, data in changed_map.items()}
    assert _build_symbol_frame_map_content_digest(
        original_fine_slice, stage="stage2_fine"
    ) == _build_symbol_frame_map_content_digest(changed_fine_slice, stage="stage2_fine")
    changed = run_eval(**{**long_kwargs, "eval_symbol_map": changed_map})
    assert changed["prepared_training_data_identity"]["sha256"] != long_identity["sha256"]
    assert recent_result["prepared_training_data_identity"] == recent_identity
    fallback = run_eval(**{**recent_kwargs, "eval_symbol_map": {}})
    assert fallback["prepared_training_data_identity"] == recent_identity
    window_map = {symbol: frame.tail(45) for symbol, frame in full_map.items()}
    window_result = run_eval(**{**long_kwargs, "eval_symbol_map": window_map})
    assert window_result["prepared_training_data_identity"] == _build_symbol_frame_map_content_digest(
        window_map, stage="post_training_eval"
    )
    assert window_result["prepared_training_data_identity"] != recent_identity
    band_payload = {"window_20d": {"metrics": window_result}}
    window_without_identity = {
        key: value for key, value in window_result.items() if key != "prepared_training_data_identity"
    }
    stripped_band_payload = {"window_20d": {"metrics": window_without_identity}}
    band_with_identity = eval_flow_helpers._build_trader_window_band_eval_metrics(
        trader_window_eval_metrics=band_payload
    )
    band_without_identity = eval_flow_helpers._build_trader_window_band_eval_metrics(
        trader_window_eval_metrics=stripped_band_payload
    )
    assert band_with_identity != band_without_identity
    assert band_with_identity["band_20d"]["metrics"]["prepared_training_data_identities"][
        "window_20d"
    ] == window_result["prepared_training_data_identity"]
    assert "prepared_training_data_identities" not in band_without_identity["band_20d"]["metrics"]
    summary_kwargs = {"window_days": 25, "label": "same_input"}
    summary_with_identity = eval_flow_helpers._build_eval_summary_payload(
        eval_metrics=long_result, **summary_kwargs
    )
    summary_without_identity = eval_flow_helpers._build_eval_summary_payload(
        eval_metrics={k: v for k, v in long_result.items() if k != "prepared_training_data_identity"},
        **summary_kwargs,
    )
    assert summary_with_identity["prepared_training_data_identity"] == long_identity
    assert "prepared_training_data_identity" not in summary_without_identity
    band_metrics = eval_flow_helpers._build_trader_window_band_eval_metrics(
        trader_window_eval_metrics=band_payload
    )
    band_summary = eval_flow_helpers._build_eval_summary_payload(
        eval_metrics=band_metrics["band_20d"]["metrics"],
        window_days=20,
        label="approx20d",
    )
    assert band_summary["prepared_training_data_identities"]["window_20d"] == window_result[
        "prepared_training_data_identity"
    ]


def test_rl_training_runtime_applies_seeded_random_start_to_stage1_only(
    tmp_path: Path,
) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "schedule_mode": "smoke",
            "episode_start_policy": "seeded_random_start_v1",
            "disable_incumbent_continue": True,
        },
    )

    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    sampling = dict(meta.get("episode_start_sampling") or {})
    stage1 = dict(sampling.get("stage1") or {})
    stage2 = dict(sampling.get("stage2") or {})
    stage1_envs = [dict(row) for row in list(stage1.get("envs") or []) if isinstance(row, dict)]
    stage2_envs = [dict(row) for row in list(stage2.get("envs") or []) if isinstance(row, dict)]

    assert sampling["status"] == "observed"
    assert sampling["scope"] == "stage1_training_environment_only"
    assert sampling["stage1_policy"] == "seeded_random_start_v1"
    assert sampling["stage2_policy"] == "fixed_zero_v1"
    assert sampling["post_training_eval_policy"] == "fixed_zero_v1"
    assert stage1_envs
    assert stage2_envs
    assert {str(row.get("policy") or "") for row in stage1_envs} == {
        "seeded_random_start_v1"
    }
    assert {str(row.get("policy") or "") for row in stage2_envs} == {"fixed_zero_v1"}
    assert all(
        all(
            0 <= int(value) <= int(row.get("max_start_step") or 0)
            for value in list(row.get("unique_start_steps") or [])
        )
        for row in stage1_envs
    )
    assert all(
        set(int(value) for value in list(row.get("unique_start_steps") or [])).issubset({0})
        for row in stage2_envs
    )
    eval_metrics = dict((manifest.get("metrics") or {}).get("eval") or {})
    reward_decomposition = dict(eval_metrics.get("reward_step_decomposition") or {})
    assert int(reward_decomposition.get("step_count") or 0) > 0


def test_rl_training_runtime_blocks_seeded_random_start_registry_write(
    tmp_path: Path,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    res = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        extra_metadata={
            "episode_start_policy": "seeded_random_start_v1",
            "registry_write_enabled": True,
        },
    )

    assert res.get("success") is False
    assert res.get("error") == "seeded_random_start_registry_write_forbidden"
    assert set(res) == {"success", "error", "trader_type", "trigger_source", "as_of_date", "metadata"}
    metadata = res["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["training_symbol_holdout_scope"] == "stage1_only_v1"
    assert metadata["training_symbol_holdout_identity"]["stage1_excludes_holdout"] is True
    assert "episode_start_sampling" not in metadata


def test_rl_training_runtime_does_not_repeat_static_holdout_that_fits_seat(
    tmp_path: Path,
) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "active_symbol_permutation_policy": "episode_static_v1",
            "eval_episodes": 2,
        },
    )

    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    eval_metrics = dict((manifest.get("metrics") or {}).get("eval") or {})

    assert int(eval_metrics.get("episodes") or 0) == 1
    assert int(eval_metrics.get("collected") or 0) == 1
    assert int(eval_metrics.get("eval_episodes_requested") or 0) == 2
    assert int(eval_metrics.get("eval_episodes_effective") or 0) == 1
    assert int(meta.get("eval_episodes_requested") or 0) == 2
    assert int(meta.get("eval_episodes_effective") or 0) == 1
    assert str(meta.get("eval_episodes_effective_reason") or "") == (
        "deterministic_static_symbol_map_fits_seat;seed_cannot_change_eval_universe"
    )


def test_eval_episode_contract_is_scoped_to_each_static_slice() -> None:
    large_slice = eval_flow_helpers._resolve_eval_episode_contract(
        requested_eval_episodes=2,
        evaluation_mode="",
        active_symbol_policy="episode_static_v1",
        eval_symbol_count=9,
        seat_symbol_count=8,
    )
    small_slice = eval_flow_helpers._resolve_eval_episode_contract(
        requested_eval_episodes=2,
        evaluation_mode="",
        active_symbol_policy="episode_static_v1",
        eval_symbol_count=8,
        seat_symbol_count=8,
    )

    assert large_slice == (2, "requested_eval_episodes_used")
    assert small_slice == (
        1,
        "deterministic_static_symbol_map_fits_seat;seed_cannot_change_eval_universe",
    )


def test_rl_training_runtime_applies_daily_selector_projection_to_stage2_and_post_eval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_eval = eval_flow_helpers.run_eval_once
    actual_eval_maps: list[dict] = []

    def capture_eval(**kwargs):
        actual_eval_maps.append(kwargs["eval_symbol_map"])
        return run_eval(**kwargs)

    monkeypatch.setattr(eval_flow_helpers, "run_eval_once", capture_eval)
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = runtime_dir / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    formal_snapshot_root = tmp_path / "frozen_current_selector"
    formal_snapshot_root.mkdir()
    latest_snapshot_payload: dict[str, object] = {}
    for index, day in enumerate(pd.date_range("2025-07-03", periods=36, freq="D")):
        date_key = day.strftime("%Y-%m-%d")
        selected_symbols = ["000003.SZ", "000001.SZ"] if index == 15 else ["000001.SZ", "000002.SZ"]
        latest_snapshot_payload = {
            "as_of_date": date_key,
            "stock_selector_version_id": "selector-v1",
            "stock_selection_by_trader": {
                "stable": {
                    "trader_type": "stable",
                    "selected_symbols": selected_symbols,
                    "scores": [0.9, 0.8],
                    "score_schema_version": "v2_float_aligned",
                    "diagnostics": {
                        "model_path": "/app/models/stable.pkl",
                        "label_version": "stable-label-v1",
                    },
                }
            },
        }
        (snapshot_root / f"{date_key}_stock_selection_by_trader.json").write_text(
            json.dumps(latest_snapshot_payload),
            encoding="utf-8",
        )

    formal_candidate_payload = json.loads(json.dumps(latest_snapshot_payload))
    formal_candidate_payload["as_of_date"] = "2025-08-07"
    formal_candidate_path = formal_snapshot_root / "2025-08-07_stock_selection_by_trader.json"
    # The paired reference needs every comparison date plus its preceding day.
    # Keep its terminal pool separate from the changing stage2 training pool.
    formal_snapshot_contents: dict[Path, str] = {}
    for day in pd.date_range("2025-07-03", periods=36, freq="D"):
        date_key = day.strftime("%Y-%m-%d")
        path = formal_snapshot_root / f"{date_key}_stock_selection_by_trader.json"
        contents = json.dumps({**formal_candidate_payload, "as_of_date": date_key})
        path.write_text(contents, encoding="utf-8")
        formal_snapshot_contents[path] = contents
    selector_manifest_path = runtime_dir / "stable_selector_manifest.json"
    selector_manifest_path.write_text(
        json.dumps(
            {
                "as_of_date": "2025-07-02",
                "models": [
                    {
                        "trader_type": "stable",
                        "model_path": "/app/models/stable.pkl",
                        "label_version": "stable-label-v1",
                    }
                ],
                "dataset_stats_by_trader": {"stable": {"config": {"end_yyyymmdd": "20250702"}}},
            }
        ),
        encoding="utf-8",
    )
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector-v1",
                    "config": {
                        "lgbm_ranker_model_paths": {
                            "stable": "/app/models/stable.pkl",
                        }
                    },
                    "metadata": {
                        "manifest_path_by_trader": {
                            "stable": selector_manifest_path.as_posix(),
                        },
                        "manifest_as_of_date_by_trader": {
                            "stable": "2025-07-02",
                        },
                    },
                },
                "history": [],
            }
        ),
        encoding="utf-8",
    )

    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
        extra_metadata={
            **_seat_env_training_metadata(action_space_family="continuous_target_position"),
            "as_of_date": "2025-08-07",
            "recent_adaptation_window_days": 45,
            "eval_episodes": 2,
            "active_symbol_permutation_policy": "selector_daily_held_first_v1",
            "formal_candidate_snapshot_binding": {
                "source_snapshot_root": formal_snapshot_root.as_posix(),
                "candidate_snapshot_path": formal_candidate_path.as_posix(),
                "expected_stock_selector_version_id": "selector-v1",
            },
            "expected_candidate_stock_selector_version_id": "selector-v1",
        },
        candidate_snapshot_payload=formal_candidate_payload,
        candidate_snapshot_name="2025-08-07_stock_selection_by_trader.json",
    )

    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    metrics = dict(manifest.get("metrics") or {})
    compare = dict(metrics.get("compare") or {})
    challenger_summary = dict(compare.get("challenger_summary") or {})
    projection = dict(meta.get("stage2_daily_selector_projection") or {})
    validation = dict(projection.get("validation") or {})
    data_scope = dict(meta.get("stage2_daily_selector_data_scope") or {})
    signature = dict(meta.get("model_compatibility_signature") or {})
    permutation_identity = dict(meta.get("active_symbol_permutation_identity") or {})

    assert projection["status"] == "ready"
    assert projection["stage1_policy"] == "episode_static_v1"
    assert projection["stage2_policy"] == "selector_daily_held_first_v1"
    assert validation["stage2_action_step_count"] == 25
    assert data_scope["terminal_snapshot_pool_used"] is False
    assert data_scope["training_snapshot_root"] == snapshot_root.as_posix()
    assert data_scope["paired_raw_snapshot_root_unchanged"] == formal_snapshot_root.as_posix()
    assert {path: path.read_text(encoding="utf-8") for path in formal_snapshot_contents} == formal_snapshot_contents
    assert data_scope["candidate_union_symbols"] == [
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
    ]
    assert signature["active_symbol_permutation_policy"] == "selector_daily_held_first_v1"
    assert permutation_identity["scope"] == (
        "stage2_training_and_task_aligned_post_eval_only"
    )
    post_eval_semantics = dict(meta["post_training_eval_semantics"])
    assert post_eval_semantics["evaluation_mode"] == (
        "task_aligned_dynamic_single_trajectory_v1"
    )
    assert post_eval_semantics["authority"] == "diagnostic_only"
    assert post_eval_semantics["in_sample_task_aligned"] is True
    assert post_eval_semantics["is_oos"] is False
    assert post_eval_semantics["promotion_eligible"] is False
    assert post_eval_semantics["trajectory_count"] == 1
    assert post_eval_semantics["ranked_symbol_date_count"] == 25
    assert post_eval_semantics["projection_content_digest"] == validation["content_digest"]
    assert post_eval_semantics["promotion_authority"] == "paired_policy_raw_recent_fair25d"
    result_eval = dict((res.get("metrics") or {}).get("eval") or {})
    assert result_eval["evaluation_semantics"] == post_eval_semantics
    assert len(actual_eval_maps) == 1
    assert result_eval["prepared_training_data_identity"] == _build_symbol_frame_map_content_digest(
        actual_eval_maps[0], stage="post_training_eval"
    )
    assert meta["prepared_training_data_identity"]["stage2_fine"] == _build_symbol_frame_map_content_digest(
        actual_eval_maps[0], stage="stage2_fine"
    )
    assert int(meta.get("eval_episodes_requested") or 0) == 2
    assert int(meta.get("eval_episodes_effective") or 0) == 1
    assert str(meta.get("eval_episodes_effective_reason") or "") == (
        "task_aligned_dynamic_single_trajectory;"
        "seed_cannot_create_independent_history"
    )
    assert challenger_summary["trader_window_eval_summaries"] == {}
    assert challenger_summary["trader_window_band_eval_summaries"] == {}
    assert challenger_summary["recent_compare_status"] == challenger_summary["status"]
    assert challenger_summary["recent_profitability_mean"] == challenger_summary["profitability_mean"]


def test_selector_daily_held_first_keeps_post_eval_task_aligned() -> None:
    common = {
        "active_symbol_permutation_policy": "selector_daily_held_first_v1",
        "episode_start_policy": "fixed_zero_v1",
        "window_size": 20,
    }
    rankings = {"2025-08-06": ["000001.SZ", "000002.SZ"]}
    stage1, stage2, post_eval = _build_training_env_kwargs_by_stage(
        training_env_common_kwargs=common,
        active_symbol_permutation_policy_eff="selector_daily_held_first_v1",
        stage1_episode_start_policy_eff="fixed_zero_v1",
        stage2_ranked_symbols_by_date=rankings,
    )

    assert stage1["active_symbol_permutation_policy"] == "episode_static_v1"
    assert stage1["ranked_symbols_by_date"] == {}
    assert stage2["active_symbol_permutation_policy"] == "selector_daily_held_first_v1"
    assert stage2["episode_start_policy"] == "fixed_zero_v1"
    assert stage2["ranked_symbols_by_date"] == rankings
    assert post_eval["active_symbol_permutation_policy"] == "selector_daily_held_first_v1"
    assert post_eval["episode_start_policy"] == "fixed_zero_v1"
    assert post_eval["ranked_symbols_by_date"] == rankings
    assert post_eval["ranked_symbols_by_date"] is not stage2["ranked_symbols_by_date"]


def test_empty_window_bands_preserve_static_shape_but_dynamic_can_omit_them() -> None:
    static_bands = eval_flow_helpers._build_trader_window_band_eval_metrics(
        trader_window_eval_metrics={}
    )
    dynamic_bands = eval_flow_helpers._build_trader_window_band_eval_metrics(
        trader_window_eval_metrics={},
        skip_empty_bands=True,
    )

    assert set(static_bands) == {"band_5d", "band_10d", "band_20d", "band_60d"}
    assert dynamic_bands == {}


def test_task_aligned_dynamic_eval_requires_same_stage2_dates_union_and_fine_map() -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    frame_dates = pd.to_datetime(["2025-08-05", "2025-08-06", "2025-08-07"])
    fine_map = {
        symbol: pd.DataFrame(
            {
                "date": frame_dates,
                "close": [10.0, 10.1, 10.2],
            }
        )
        for symbol in reversed(symbols)
    }
    rankings = {
        "2025-08-05": list(symbols),
        "2025-08-06": list(symbols),
    }
    validated = _validate_stage2_daily_selector_projection(
        rankings_by_date=rankings,
        fine_map=fine_map,
        window_size=1,
        seat_symbol_count=2,
    )
    validation = dict(validated["diagnostics"])
    meta = {
        "post_training_eval_semantics": {
            "active_symbol_permutation_policy": "selector_daily_held_first_v1",
            "evaluation_mode": "task_aligned_dynamic_single_trajectory_v1",
            "projection_content_digest": validation["content_digest"],
        },
        "stage2_daily_selector_projection": {
            "status": "ready",
            "validation": validation,
        },
        "stage2_daily_selector_data_scope": {
            "status": "ready",
            "required_state_dates": validation["required_state_dates"],
            "required_trade_dates": validation["required_trade_dates"],
            "candidate_union_symbol_count": 2,
            "candidate_union_symbols": symbols,
        },
    }
    kwargs = {"ranked_symbols_by_date": validated["rankings_by_date"]}

    resolved = eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
        training_env_common_kwargs=kwargs,
        fine_map_effective=fine_map,
        meta=meta,
        window_size=1,
        seat_symbol_count=2,
    )
    assert list((resolved or {}).keys()) == symbols

    with pytest.raises(RuntimeError, match="stage2_daily_selector_candidate_data_missing"):
        eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
            training_env_common_kwargs=kwargs,
            fine_map_effective={"000001.SZ": fine_map["000001.SZ"]},
            meta=meta,
            window_size=1,
            seat_symbol_count=2,
        )

    with pytest.raises(RuntimeError, match="stage2_daily_selector_required_date_missing"):
        eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
            training_env_common_kwargs={
                "ranked_symbols_by_date": {"2025-08-05": symbols}
            },
            fine_map_effective=fine_map,
            meta=meta,
            window_size=1,
            seat_symbol_count=2,
        )

    post_eval_semantics = dict(meta["post_training_eval_semantics"])
    post_eval_semantics["projection_content_digest"] = "digest-2"
    with pytest.raises(RuntimeError, match="task_aligned_eval_projection_digest_drift"):
        eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
            training_env_common_kwargs=kwargs,
            fine_map_effective=fine_map,
            meta={**meta, "post_training_eval_semantics": post_eval_semantics},
            window_size=1,
            seat_symbol_count=2,
        )

    reordered_rankings = {
        "2025-08-05": list(symbols),
        "2025-08-06": list(reversed(symbols)),
    }
    with pytest.raises(RuntimeError, match="task_aligned_eval_projection_digest_drift"):
        eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
            training_env_common_kwargs={"ranked_symbols_by_date": reordered_rankings},
            fine_map_effective=fine_map,
            meta=meta,
            window_size=1,
            seat_symbol_count=2,
        )

    drifted_fine_map = dict(fine_map)
    drifted_fine_map["000002.SZ"] = pd.DataFrame(
        {
            "date": pd.to_datetime(["2025-08-05", "2025-08-06", "2025-08-08"]),
            "close": [10.0, 10.1, 10.2],
        }
    )
    with pytest.raises(RuntimeError, match="stage2_daily_selector_action_date_mismatch"):
        eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
            training_env_common_kwargs=kwargs,
            fine_map_effective=drifted_fine_map,
            meta=meta,
            window_size=1,
            seat_symbol_count=2,
        )

    data_scope = dict(meta["stage2_daily_selector_data_scope"])
    data_scope["candidate_union_symbols"] = list(reversed(symbols))
    with pytest.raises(RuntimeError, match="task_aligned_eval_candidate_union_drift"):
        eval_flow_helpers._resolve_task_aligned_dynamic_eval_symbol_map(
            training_env_common_kwargs=kwargs,
            fine_map_effective=fine_map,
            meta={**meta, "stage2_daily_selector_data_scope": data_scope},
            window_size=1,
            seat_symbol_count=2,
        )


def _load_shadow_artifact_from_manifest(manifest: dict) -> dict:
    meta = _manifest_metadata(manifest)
    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    assert shadow_path.exists()
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert isinstance(shadow, dict)
    return shadow


def _load_first_shadow_symbol_from_manifest(manifest: dict) -> dict:
    shadow = _load_shadow_artifact_from_manifest(manifest)
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    symbols_dict = _dict_payload(symbols_payload)
    first = symbols_dict.get("000001.SZ") or next(iter(symbols_dict.values()))
    assert isinstance(first, dict)
    return first


def _run_training_fixture_and_load_manifest(
    tmp_path: Path,
    *,
    trader_type: str = "stable",
    symbols: list[str] | None = None,
    candidate_symbols_by_trader: dict[str, list[str]] | None = None,
    write_default_candidate_symbols: bool = True,
    extra_metadata: dict | None = None,
    candidate_snapshot_payload: dict | None = None,
    candidate_snapshot_name: str = "candidate_symbols_by_trader__partial_stable__demo.json",
) -> dict:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        trader_type=trader_type,
        symbols=symbols,
        candidate_symbols_by_trader=candidate_symbols_by_trader,
        write_default_candidate_symbols=write_default_candidate_symbols,
        extra_metadata=extra_metadata,
        candidate_snapshot_payload=candidate_snapshot_payload,
        candidate_snapshot_name=candidate_snapshot_name,
    )
    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    assert isinstance(manifest, dict)
    return manifest


def test_rl_training_runtime_writes_manifest_and_history(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()
    history_path = Path(str(res.get("history_path")))
    assert history_path.exists()
    assert res.get("artifact_id")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = _manifest_metadata(manifest)
    metrics = _dict_payload(manifest.get("metrics") if isinstance(manifest, dict) else {})
    quality_gate = _dict_payload(metrics.get("quality_gate"))
    eval_metrics = _dict_payload(metrics.get("eval"))
    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    assert shadow_path.exists()
    _assert_formal_observation_manifest_contract(meta, eval_metrics, quality_gate)
    _assert_runtime_timing_contract(meta)
    _assert_manifest_history_contract(history_path=history_path, manifest_path=manifest_path)
    early_stop = (meta or {}).get("training_early_stop") if isinstance(meta, dict) else {}
    assert isinstance(early_stop, dict)
    assert early_stop.get("enabled") is False
    assert early_stop.get("status") == "retired"
    assert early_stop.get("reason") == "retired_from_rl_formal_training"
    stages = manifest.get("stages") if isinstance(manifest, dict) else {}
    assert isinstance(stages, dict)
    assert int(((stages.get("stage1") or {}).get("timesteps")) or 0) == 64
    assert int(((stages.get("stage1") or {}).get("timesteps_budget")) or 0) == 64
    assert int(((stages.get("stage2") or {}).get("timesteps")) or 0) == 32
    assert int(((stages.get("stage2") or {}).get("timesteps_budget")) or 0) == 32
    assert set(res.keys()) == {
        "success",
        "run_id",
        "trader_type",
        "artifact_id",
        "manifest_path",
        "history_path",
        "metrics",
        "evidence_gate",
            "promotion_decision",
            "bootstrap_incumbent_decision",
            "registry_write_applied",
            "registry_write_skip_reason",
        }
    assert res["manifest_path"] == manifest_path.as_posix()
    assert res["history_path"] == history_path.as_posix()
    _assert_learning_fields_shadow_contract(shadow_path=shadow_path, manifest=manifest)


def test_rl_training_runtime_records_retired_early_stop_metadata(tmp_path: Path, monkeypatch) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )

    class _StepwiseEarlyStopAlgo(_FastFakeAlgo):
        def learn(self, total_timesteps: int, callback=None, reset_num_timesteps: bool = True):
            total_timesteps = int(total_timesteps or 0)
            if reset_num_timesteps:
                self.num_timesteps = 0
            if callback is not None:
                try:
                    callback.num_timesteps = int(self.num_timesteps)
                    callback._on_training_start()
                    if hasattr(callback, "_on_rollout_start"):
                        callback._on_rollout_start()
                    step_size = 256
                    progressed = 0
                    while progressed < total_timesteps:
                        delta = min(step_size, total_timesteps - progressed)
                        progressed += int(delta)
                        callback.num_timesteps = int(self.num_timesteps) + int(progressed)
                        should_continue = callback._on_step()
                        if should_continue is False:
                            break
                    if hasattr(callback, "_on_rollout_end"):
                        callback._on_rollout_end()
                    callback._on_training_end()
                except RL_TRAINING_RUNTIME_RUNS_CALLBACK_EXCEPTIONS:
                    pass
            self.num_timesteps = int(getattr(callback, "num_timesteps", self.num_timesteps) or self.num_timesteps)
            return self

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._select_algo",
        lambda *_args, **_kwargs: (_StepwiseEarlyStopAlgo, {}),
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            stage1_timesteps=4096,
            stage2_timesteps=2048,
            eval_episodes=2,
            seed=456,
            extra_metadata={
                "disable_incumbent_continue": True,
                "registry_write_enabled": False,
            },
        ),
    )

    assert res.get("success") is True
    manifest_path = Path(str(res.get("manifest_path")))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = _manifest_metadata(manifest)
    early_stop = (meta or {}).get("training_early_stop") if isinstance(meta, dict) else {}
    assert isinstance(early_stop, dict)
    assert early_stop.get("enabled") is False
    assert early_stop.get("status") == "retired"
    assert early_stop.get("reason") == "retired_from_rl_formal_training"
    assert early_stop.get("triggered") is False
    stages = manifest.get("stages") if isinstance(manifest, dict) else {}
    stage1 = (stages or {}).get("stage1") if isinstance(stages, dict) else {}
    stage2 = (stages or {}).get("stage2") if isinstance(stages, dict) else {}
    assert int((stage1 or {}).get("timesteps") or 0) == 4096
    assert int((stage1 or {}).get("timesteps_budget") or 0) == 4096
    assert int((stage2 or {}).get("timesteps") or 0) == 2048
    assert int((stage2 or {}).get("timesteps_budget") or 0) == 2048


def test_rl_training_runtime_records_dummy_vector_env_manifest(tmp_path: Path, monkeypatch) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
        extra_metadata=_diagnostic_vector_env_metadata(),
    )
    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert isinstance(meta, dict)

    vector_env = meta.get("vector_env")
    assert isinstance(vector_env, dict)
    assert vector_env.get("enabled_requested") is True
    assert vector_env.get("enabled_effective") is True
    assert str(vector_env.get("backend_effective") or "") == "dummy"
    assert int(vector_env.get("num_envs_effective") or 0) == 2
    assert str(vector_env.get("mode") or "") == "diagnostic_only"

    vector_consistency = meta.get("vector_env_consistency")
    assert isinstance(vector_consistency, dict)
    assert vector_consistency.get("observation_contract_check_passed") is True
    assert vector_consistency.get("action_space_contract_check_passed") is True

    runtime_timing = meta.get("runtime_timing")
    assert isinstance(runtime_timing, dict)
    vector_timing = runtime_timing.get("vector_env")
    assert isinstance(vector_timing, dict)
    assert float(vector_timing.get("env_build_sec") or 0.0) >= 0.0
    assert float(vector_timing.get("learn_wall_time_sec") or 0.0) > 0.0
    assert float(vector_timing.get("eval_wall_time_sec") or 0.0) >= 0.0
    assert float(vector_timing.get("steps_per_sec") or 0.0) > 0.0

    stage_breakdown = vector_timing.get("stage_breakdown")
    assert isinstance(stage_breakdown, dict)
    assert str(((stage_breakdown.get("stage1") or {}).get("env_class")) or "") == "DummyVecEnv"
    assert int(((stage_breakdown.get("stage1") or {}).get("num_envs")) or 0) == 2
    assert str(((stage_breakdown.get("stage2") or {}).get("env_class")) or "") == "DummyVecEnv"
    assert int(((stage_breakdown.get("stage2") or {}).get("num_envs")) or 0) == 2


def _write_training_sector_calibration_artifact(
    root: Path, *, version: str, fit_end: str, high: float = 0.3,
    created: str = "2026-04-18T00:00:00+00:00",
) -> dict[str, object]:
    artifact = root / "runtime_data" / "sector_env_training_runs" / version / "manifest.json"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "job_id": version, "status": "completed",
        "data_start_date": "2025-05-01", "data_end_date": fit_end,
        "created_at_utc": created,
        "calibration": {"heat_strength_high": high, "heat_strength_low": -0.2},
    }
    artifact.write_text(json.dumps(payload), encoding="utf-8")
    return {
        "ready": True, "status": "ready", "reason": "",
        "model_version_id": version,
        "artifact_path": artifact.relative_to(root).as_posix(),
        "calibration": dict(payload["calibration"]),
        "source": "runtime_data/sector_env_model_last.json",
    }


@pytest.mark.parametrize("training_release_lane", ["formal", "research_only"])
def test_rl_training_runtime_manifest_records_sector_env_calibration_snapshot(
    tmp_path: Path, monkeypatch, training_release_lane: str,
) -> None:
    class _FakeSectorProvider:
        def __init__(self, udm, *, calibration=None) -> None:  # noqa: ANN001
            self._udm = udm
            assert calibration == {"heat_strength_high": 0.3, "heat_strength_low": -0.2}

        def prepare_range(self, *, start_date, end_date, member_date=None) -> None:  # noqa: ANN001
            _ = start_date, end_date, member_date

        def diagnostics(self) -> dict[str, object]:
            return {
                "member_snapshot_fallback_used": False,
                "member_snapshot_earliest_anchor_used": False,
                "member_snapshot_requested_date": "20260101",
                "member_snapshot_effective_date": "20260101",
            }

        def attach_sector_features_to_stock_df(self, *, stock_df, con_code, member_date=None):  # noqa: ANN001
            out = stock_df.copy()
            out["sector_pct_change"] = 0.1
            out["sector_turnover_rate"] = 0.2
            out["sector_count"] = 1.0
            out["industry_net_amount"] = 1.0
            out["industry_net_amount_rate"] = 0.1
            out["concept_net_amount"] = 0.5
            out["concept_net_amount_rate"] = 0.05
            out["sector_heat_strength"] = 0.2
            out["sector_heat_persistence"] = 0.2
            out["sector_breadth_ratio"] = 0.6
            out["sector_concentration_hhi"] = 0.2
            out["industry_moneyflow_strength"] = 0.1
            out["concept_moneyflow_strength"] = 0.05
            return out

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: object(),
    )
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.SectorFeatureProvider",
        _FakeSectorProvider,
    )
    monkeypatch.chdir(tmp_path)
    snapshot = _write_training_sector_calibration_artifact(
        tmp_path, version="sector_env_v_test", fit_end="2026-04-17",
    )
    (tmp_path / "runtime_data" / "sector_env_model_last.json").write_text(json.dumps(snapshot), encoding="utf-8")
    published_preflight = tmp_path / "published_d1_preflight.json"
    published_preflight.write_text("previous formal report", encoding="utf-8")

    def _run_preflight(**kwargs: object) -> dict[str, object]:
        result: dict[str, object] = {
            "status": "success",
            "reason": "",
            "latest_complete_trade_date": "2025-12-31",
        }
        if kwargs["write_report"]:
            published_preflight.write_text(json.dumps(result), encoding="utf-8")
        return result

    monkeypatch.setattr(
        "zservices.preflight.d1_observation_preflight_service.run_d1_observation_preflight",
        _run_preflight,
    )

    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "enable_sector_features": True,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "seed": 123,
            "training_release_lane": training_release_lane,
            "registry_write_enabled": False,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert bool((meta or {}).get("sector_env_calibration_ready")) is True
    assert str((meta or {}).get("sector_env_calibration_status") or "") == "ready"
    assert str((meta or {}).get("sector_env_model_version_id") or "") == "sector_env_v_test"
    assert str((meta or {}).get("sector_env_calibration_source") or "") == "runtime_data/sector_env_model_last.json"
    calibration_binding = meta["sector_features"]["calibration"]
    assert calibration_binding["binding_version"] == "frozen_heat_thresholds_v1"
    assert calibration_binding["calibration"] == {"heat_strength_high": 0.3, "heat_strength_low": -0.2}
    assert calibration_binding["data_start_date"] == "2025-05-01"
    assert calibration_binding["data_end_date"] == "2026-04-17"
    assert calibration_binding["created_at_utc"] == "2026-04-18T00:00:00+00:00"
    assert meta["observation_preflight"]["status"] == "success"
    if training_release_lane == "research_only":
        assert published_preflight.read_text(encoding="utf-8") == "previous formal report"
    else:
        assert json.loads(published_preflight.read_text(encoding="utf-8")) == meta["observation_preflight"]


def test_training_sector_calibration_snapshot_selects_latest_eligible_fit_without_requiring_historical_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    current = _write_training_sector_calibration_artifact(tmp_path, version="latest_future_fit", fit_end="2026-04-20", high=0.8)
    _write_training_sector_calibration_artifact(tmp_path, version="older_fit", fit_end="2026-04-16", high=0.2)
    expected = _write_training_sector_calibration_artifact(
        tmp_path, version="eligible_after_training_publication", fit_end="2026-04-18", high=0.4,
        created="2026-04-20T00:00:00+00:00",
    )
    _write_training_sector_calibration_artifact(
        tmp_path, version="not_published_yet", fit_end="2026-04-18", high=0.6,
        created="2099-01-01T00:00:00+00:00",
    )
    resolved = resolve_training_sector_calibration_snapshot(snapshot=current, training_as_of_date="2026-04-18")
    assert resolved["model_version_id"] == expected["model_version_id"]
    assert resolved["artifact_path"] == expected["artifact_path"]
    assert resolved["calibration"] == expected["calibration"]
    assert resolved["data_start_date"] == "2025-05-01"
    assert resolved["data_end_date"] == "2026-04-18"
    assert resolved["created_at_utc"] == "2026-04-20T00:00:00+00:00"
    assert current["model_version_id"] == "latest_future_fit"
    assert current["calibration"] == {"heat_strength_high": 0.8, "heat_strength_low": -0.2}


def test_training_sector_calibration_snapshot_frozen_future_fit_never_changes_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    frozen = _write_training_sector_calibration_artifact(tmp_path, version="frozen_future_fit", fit_end="2026-04-20", high=0.8)
    frozen["binding_version"] = "frozen_heat_thresholds_v1"
    _write_training_sector_calibration_artifact(tmp_path, version="eligible_alternative", fit_end="2026-04-17", high=0.4)
    with pytest.raises((TypeError, ValueError, RuntimeError)):
        resolve_training_sector_calibration_snapshot(snapshot=frozen, training_as_of_date="2026-04-18", frozen=True)
    assert frozen["model_version_id"] == "frozen_future_fit"
    assert frozen["calibration"] == {"heat_strength_high": 0.8, "heat_strength_low": -0.2}


@pytest.mark.parametrize("defect", ["missing_artifact", "missing_version", "identity_mismatch", "parameters_mismatch", "incomplete", "missing_fit_date"])
def test_training_sector_calibration_snapshot_rejects_unproven_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, defect: str,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    snapshot = _write_training_sector_calibration_artifact(tmp_path, version="source", fit_end="2026-04-17")
    artifact = tmp_path / str(snapshot["artifact_path"])
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    if defect == "missing_artifact":
        snapshot["artifact_path"] = "runtime_data/sector_env_training_runs/missing/manifest.json"
    elif defect == "missing_version":
        snapshot.pop("model_version_id")
    elif defect == "identity_mismatch":
        payload["job_id"] = "different_source"
    elif defect == "parameters_mismatch":
        payload["calibration"]["heat_strength_high"] = 0.7
    elif defect == "incomplete":
        payload["status"] = "failed"
    else:
        payload.pop("data_end_date")
    artifact.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises((TypeError, ValueError, RuntimeError)):
        resolve_training_sector_calibration_snapshot(snapshot=snapshot, training_as_of_date="2026-04-18")


@pytest.mark.parametrize("calibration", [None, {}, [], {"heat_strength_high": 0.2}, {"heat_strength_low": -0.2}])
def test_training_sector_calibration_snapshot_rejects_source_missing_fitted_parameters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, calibration: object,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    snapshot = _write_training_sector_calibration_artifact(tmp_path, version="incomplete_fit", fit_end="2026-04-17", high=0.2)
    artifact = tmp_path / str(snapshot["artifact_path"])
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    if calibration is None:
        payload.pop("calibration")
    else:
        payload["calibration"] = calibration
    artifact.write_text(json.dumps(payload), encoding="utf-8")
    assert snapshot["calibration"] == {"heat_strength_high": 0.2, "heat_strength_low": -0.2}
    with pytest.raises((TypeError, ValueError, RuntimeError)):
        resolve_training_sector_calibration_snapshot(snapshot=snapshot, training_as_of_date="2026-04-18")


@pytest.mark.parametrize("scenario", ["only_future_fit", "only_future_publication"])
def test_training_sector_calibration_snapshot_rejects_without_eligible_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    snapshot = _write_training_sector_calibration_artifact(
        tmp_path, version="unavailable_source", fit_end="2026-04-20" if scenario == "only_future_fit" else "2026-04-17",
        created="2099-01-01T00:00:00+00:00" if scenario == "only_future_publication" else "2026-04-18T00:00:00+00:00",
    )
    with pytest.raises((TypeError, ValueError, RuntimeError)):
        resolve_training_sector_calibration_snapshot(snapshot=snapshot, training_as_of_date="2026-04-18")


@pytest.mark.parametrize("latest_text", [None, "{bad json"])
def test_training_sector_calibration_snapshot_keeps_default_constant_source_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, latest_text: str | None,
) -> None:
    from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    if latest_text is not None:
        latest = tmp_path / "runtime_data" / "sector_env_model_last.json"
        latest.parent.mkdir()
        latest.write_text(latest_text, encoding="utf-8")
    snapshot = load_sector_env_calibration_snapshot()
    snapshot["calibration"] = {"heat_strength_high": 0.2, "heat_strength_low": -0.2}
    assert snapshot["ready"] is False
    assert snapshot["status"] == ("default" if latest_text is None else "error")
    assert resolve_training_sector_calibration_snapshot(snapshot=snapshot, training_as_of_date="2026-04-18") == snapshot


@pytest.mark.parametrize("frozen", [False, True])
def test_training_sector_calibration_snapshot_rejects_unproven_nondefault_constants(frozen: bool) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import resolve_training_sector_calibration_snapshot

    snapshot = {
        "ready": False, "status": "default", "reason": "sector_env_model_last_missing",
        "model_version_id": "", "artifact_path": "",
        "calibration": {"heat_strength_high": 0.8, "heat_strength_low": -0.2},
    }
    with pytest.raises((TypeError, ValueError, RuntimeError)):
        resolve_training_sector_calibration_snapshot(snapshot=snapshot, training_as_of_date="2026-04-18", frozen=frozen)


@pytest.mark.parametrize("mode", ["disabled", "raw7"])
def test_training_sector_calibration_source_validation_bypasses_unused_model_input(
    monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    import zservices.training.rl_training_runtime_feature_runtime_helpers as helpers

    def unexpected_validation(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("unused_sector_calibration_must_not_require_fit_source")

    class RawProvider:
        def __init__(self, _udm, *, calibration=None) -> None:  # noqa: ANN001
            assert calibration is None

    monkeypatch.setattr(helpers, "resolve_training_sector_calibration_snapshot", unexpected_validation)
    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())
    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", RawProvider)
    monkeypatch.setattr("zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot", lambda: {"ready": True, "calibration": {"heat_strength_high": 0.8}})
    meta = {"as_of_date": "2026-04-18"}
    result = helpers._initialize_sector_feature_runtime(meta=meta, observation_profile_diag={"requested_switches": {
        "enable_sector_features": mode != "disabled", "enable_sector_raw_facts": mode == "raw7",
    }})
    assert result["enable_sector_features"] is (mode != "disabled")
    if mode == "raw7":
        assert "binding_version" not in meta["sector_features"]["calibration"]


def test_training_sector_runtime_restores_frozen_calibration_without_reading_latest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import _initialize_sector_feature_runtime

    monkeypatch.chdir(tmp_path)
    values = {"heat_strength_high": 0.4, "heat_strength_low": -0.1}
    snapshot = _write_training_sector_calibration_artifact(tmp_path, version="frozen_restore", fit_end="2026-04-17", high=0.4)
    artifact = tmp_path / str(snapshot["artifact_path"])
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    payload["calibration"] = dict(values)
    artifact.write_text(json.dumps(payload), encoding="utf-8")
    snapshot["calibration"] = dict(values)
    meta = {
        "as_of_date": "2026-04-18",
        "sector_features": {"calibration": {
            **snapshot,
            "binding_version": "frozen_heat_thresholds_v1",
        }},
    }
    received = []

    class FrozenProvider:
        def __init__(self, _udm, *, calibration=None) -> None:  # noqa: ANN001
            received.append(calibration)

    def unexpected_latest_read(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("restored_training_binding_must_not_read_latest")

    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())
    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", FrozenProvider)
    monkeypatch.setattr("zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot", unexpected_latest_read)
    result = _initialize_sector_feature_runtime(
        meta=meta, observation_profile_diag={"requested_switches": {"enable_sector_features": True}},
    )
    assert result["enable_sector_features"] is True
    assert received == [values]
    assert meta["sector_features"]["calibration"]["binding_version"] == "frozen_heat_thresholds_v1"
    assert meta["sector_features"]["calibration"]["calibration"] == values


def test_training_sector_runtime_rejects_invalid_frozen_binding_without_disabling_feature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import _initialize_sector_feature_runtime

    def unexpected_latest_read(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("invalid_training_binding_must_not_read_latest")

    monkeypatch.setattr("zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot", unexpected_latest_read)
    meta = {
        "sector_features": {"calibration": {
            "binding_version": "frozen_heat_thresholds_v1",
            "calibration": {"heat_strength_high": float("nan"), "heat_strength_low": -0.2},
        }},
    }
    with pytest.raises((TypeError, ValueError)):
        _initialize_sector_feature_runtime(
            meta=meta, observation_profile_diag={"requested_switches": {"enable_sector_features": True}},
        )


@pytest.mark.parametrize("version", [0, False, None, "", [], {}])
def test_training_sector_runtime_rejects_explicit_invalid_binding_version(
    monkeypatch: pytest.MonkeyPatch, version: object,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import _initialize_sector_feature_runtime

    def unexpected_latest_read(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("invalid_declared_training_binding_must_not_read_latest")

    monkeypatch.setattr("zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot", unexpected_latest_read)
    meta = {"sector_features": {"calibration": {
        "binding_version": version,
        "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
    }}}
    with pytest.raises((TypeError, ValueError)):
        _initialize_sector_feature_runtime(
            meta=meta, observation_profile_diag={"requested_switches": {"enable_sector_features": True}},
        )


@pytest.mark.parametrize("high", [float("nan"), float("inf"), float("-inf")])
def test_training_sector_runtime_rejects_nonfinite_new_calibration_before_provider(
    monkeypatch: pytest.MonkeyPatch, high: float,
) -> None:
    from zservices.training.rl_training_runtime_feature_runtime_helpers import _initialize_sector_feature_runtime

    def unexpected_provider(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("invalid_new_binding_must_not_reach_provider")

    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())
    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", unexpected_provider)
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot",
        lambda **_kwargs: {"ready": True, "calibration": {"heat_strength_high": high, "heat_strength_low": -0.2}},
    )
    with pytest.raises((TypeError, ValueError)):
        _initialize_sector_feature_runtime(
            meta={}, observation_profile_diag={"requested_switches": {"enable_sector_features": True}},
        )


def test_rl_training_runtime_clamps_risk_pressure_reward_scale_in_formal_mode(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "schedule_mode": "formal",
            "risk_pressure_reward_scale": 1.0,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
        },
    )

    assert res.get("success") is True
    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    _assert_risk_pressure_reward_scale_contract(
        meta,
        requested=1.0,
        effective=0.30,
        guardrail_status="clamped_to_formal_cap",
        guardrail_reason="formal_training_caps_runtime_reward_shaping",
        mode_value="formal",
        formal_cap=0.30,
    )


def test_rl_training_runtime_keeps_small_risk_pressure_reward_scale_in_formal_mode(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "schedule_mode": "formal",
            "risk_pressure_reward_scale": 0.30,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
        },
    )

    assert res.get("success") is True
    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    _assert_risk_pressure_reward_scale_contract(
        meta,
        requested=0.30,
        effective=0.30,
        guardrail_status="formal_within_cap",
        guardrail_reason="formal_training_allows_weak_runtime_reward_shaping_with_cap",
        mode_value="formal",
    )


def test_rl_training_runtime_persists_holding_style_reward_params(tmp_path: Path, monkeypatch) -> None:
    _install_fast_training_stub(monkeypatch)
    symbols = [f"{i:06d}.SZ" for i in range(1, 4)]
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        trader_type="stable",
        symbols=symbols,
        extra_metadata={
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "seed": 42,
            "as_of_date": "2025-08-01",
            "enable_market_env_features": False,
            "enable_stock_behavior_features": False,
            "preferred_holding_count_min": 1,
            "preferred_holding_count_max": 2,
            "holding_count_penalty_coef": 0.02,
            "disable_incumbent_resolution": True,
            "registry_write_enabled": False,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = dict(manifest.get("metadata") or {})
    reward_params = dict(meta.get("reward_params_effective") or {})
    selection = dict(manifest.get("selection") or {})
    assert int(meta.get("preferred_holding_count_min") or 0) == 1
    assert int(meta.get("preferred_holding_count_max") or 0) == 2
    assert float(meta.get("holding_count_penalty_coef_requested") or 0.0) == 0.02
    assert float(meta.get("holding_count_penalty_coef") or 0.0) == 0.01
    assert float(reward_params.get("holding_count_penalty_coef") or 0.0) == 0.01
    assert float(selection.get("holdout_ratio") or 0.0) == 0.2
    assert str(selection.get("holdout_strategy") or "") == "seeded_ratio_split_v1"
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == "formal_within_cap"
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == "formal_training_allows_weak_runtime_reward_shaping_with_cap"


def test_rl_training_runtime_blocks_initial_formal_registry_write_without_incumbent(
    tmp_path: Path,
    monkeypatch,
) -> None:
    def _save_snapshot_capable_fake_artifact(
        self: ModelArtifactStore,
        *,
        model_key: str,
        model_obj: object,
        metadata: dict[str, object] | None = None,
    ) -> str:
        _ = model_obj
        artifact_id = f"{model_key}__fake_artifact"
        persistence = self._get_persistence()
        model_path = persistence.get_model_path(artifact_id)
        metadata_path = persistence.get_metadata_path(artifact_id)
        model_path.write_bytes(b"snapshot-capable-test-artifact")
        metadata_path.write_text(
            json.dumps(dict(metadata or {}), ensure_ascii=False),
            encoding="utf-8",
        )
        return artifact_id

    monkeypatch.setattr(
        ModelArtifactStore,
        "save_model",
        _save_snapshot_capable_fake_artifact,
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_registry_write_test",
            "decision_reasons": ["forced_promote_for_registry_write_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_registry_write_test",
            "decision_reasons": ["forced_promote_for_registry_write_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_policy_raw_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote",
            "promoted": True,
            "reason": "forced_policy_raw_promote_for_registry_write_test",
            "decision_reasons": ["forced_policy_raw_promote_for_registry_write_test"],
            "challenger_artifact_id": "forced",
            "incumbent_artifact_id": "",
            "policy_raw_compare": {"status": "ready", "winner": "challenger"},
            "promotion_authority": "paired_policy_raw",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "model_gate_passed": True,
            "model_gate_reason": "forced_policy_raw_promote_for_registry_write_test",
            "rollback_ready": True,
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_registry_write_gate",
        lambda **_kwargs: {
            "allowed": True,
            "status": "allowed",
            "reason": "forced_allowed_for_registry_write_test",
            "compare_summary_status": "ready",
        },
    )

    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "cold_start_stage1_timesteps": 48,
            "cold_start_stage2_timesteps": 24,
            "seed": 7,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    assert str((meta or {}).get("training_mode") or "") == "scratch"
    assert int((meta or {}).get("stage1_timesteps_effective") or 0) == 48
    assert int((meta or {}).get("stage2_timesteps_effective") or 0) == 24
    assert bool((meta or {}).get("registry_write_enabled")) is True
    assert not str((meta or {}).get("incumbent_registry_path") or "").strip()
    assert bool((meta or {}).get("registry_write_applied")) is False
    assert bool((meta or {}).get("registry_write_skipped")) is True
    assert str((meta or {}).get("registry_write_skip_reason") or "") == (
        "formal_registry_expected_incumbent_missing"
    )
    assert str((meta or {}).get("bootstrap_incumbent_decision", {}).get("reason") or "") == (
        "formal_incumbent_promoted"
    )
    assert str((meta or {}).get("serving_model_snapshots", {}).get("status") or "") == "skipped"
    assert str((meta or {}).get("serving_model_snapshots", {}).get("reason") or "") == (
        "formal_registry_expected_incumbent_missing"
    )
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((decision or {}).get("decision") or "") == "promote"
    assert bool((decision or {}).get("promoted")) is True
    assert str((decision or {}).get("promotion_authority") or "") == "paired_policy_raw"


def test_runtime_registry_lock_paths_are_stable(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    assert _build_incumbent_registry_lock_path(runtime_dir).as_posix().endswith("runtime_data/tmp/locks/trader_rl_incumbent_registry.lock")
    assert _build_bootstrap_incumbent_registry_lock_path(runtime_dir).as_posix().endswith("runtime_data/tmp/locks/trader_rl_bootstrap_incumbent_registry.lock")


def test_acquire_runtime_process_lock_with_retry_retries_until_available(monkeypatch, tmp_path: Path) -> None:
    from zservices.training import rl_training_runtime_helpers as mod

    events: list[str] = []

    class _DummyLock:
        def release(self) -> None:
            events.append("release")

    calls = {"count": 0}

    def _fake_try_acquire_process_lock(*, path: str):
        calls["count"] += 1
        events.append(path)
        if calls["count"] < 3:
            return None
        return _DummyLock()

    monkeypatch.setattr(mod, "try_acquire_process_lock", _fake_try_acquire_process_lock)
    lock = _acquire_runtime_process_lock_with_retry(
        path=tmp_path / "runtime_data" / "tmp" / "locks" / "x.lock",
        timeout_seconds=1.0,
        poll_seconds=0.0,
    )

    assert calls["count"] == 3
    assert isinstance(lock, _DummyLock)


def test_rl_training_runtime_reuses_incumbent_with_continue_settings(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)
    formal_observation_schema = get_formal_rl_observation_schema_version("stable")

    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    first, first_manifest_path, first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=11,
        include_manifest_path=True,
        extra_metadata={"observation_schema_version": formal_observation_schema},
        promotion_decision={
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "test_seed_registry_bootstrap",
        },
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        market_env_judge=object(),
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            seed=12,
            extra_metadata={
                "observation_schema_version": formal_observation_schema,
                "continue_stage1_scale": 0.5,
                "continue_stage2_scale": 0.5,
                "continue_lr_scale": 0.25,
            },
        ),
    )

    assert second.get("success") is True
    _, manifest = _load_manifest_from_result(second)
    meta = _manifest_metadata(manifest)
    compare = _manifest_compare(manifest)
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((meta or {}).get("training_mode") or "") == "self_bootstrap_continue"
    assert str((meta or {}).get("parent_artifact_id") or "") == str(first.get("artifact_id") or "")
    assert str((meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert str((meta or {}).get("optimization_lane") or "") == "baseline"
    assert str((meta or {}).get("compare_baseline_run_id") or "") == str(first_manifest.get("run_id") or "")
    assert str((meta or {}).get("compare_baseline_source") or "") == "registry"
    assert str((meta or {}).get("optimization_summary_line") or "").startswith("优化类型=基线续训｜")
    self_bootstrap = (meta or {}).get("self_bootstrap") if isinstance(meta, dict) else {}
    assert str((self_bootstrap or {}).get("load_status") or "") == "loaded"
    assert int((meta or {}).get("stage1_timesteps_effective") or 0) == 12
    assert int((meta or {}).get("stage2_timesteps_effective") or 0) == 6
    assert float((meta or {}).get("continue_lr_scale") or 0.0) == pytest.approx(0.25)
    algo_cfg_effective = (meta or {}).get("algo_cfg_effective") if isinstance(meta, dict) else {}
    assert float((algo_cfg_effective or {}).get("learning_rate") or 0.0) > 0.0
    assert isinstance(compare, dict)
    assert isinstance(decision, dict)
    assert str((meta or {}).get("incumbent_candidate_source") or "") == "registry"
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_self_bootstrap_load_failure_does_not_fallback_to_scratch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)
    formal_observation_schema = get_formal_rl_observation_schema_version("stable")
    frame = pd.DataFrame(
        {
            "open": [10.0] * 220,
            "high": [10.0] * 220,
            "low": [10.0] * 220,
            "close": [10.0] * 220,
            "volume": [1000.0] * 220,
        },
        index=pd.date_range("2025-01-01", periods=220, freq="D"),
    )

    def _fake_pick_symbols_with_data(**kwargs):  # noqa: ANN001
        pool = [str(s) for s in list(kwargs.get("pool") or []) if str(s)]
        loaded = pool[: int(kwargs.get("max_loaded") or len(pool) or 0)]
        return loaded, {sym: frame.copy() for sym in loaded}, {"pool_size": len(pool), "loaded": len(loaded)}

    monkeypatch.setattr("zservices.training.rl_training_runtime._pick_symbols_with_data", _fake_pick_symbols_with_data)

    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    monkeypatch.chdir(tmp_path)
    first, _first_manifest_path, _first_manifest, _registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=21,
        stage1_timesteps=24,
        stage2_timesteps=12,
        extra_metadata={"observation_schema_version": formal_observation_schema},
        promotion_decision={
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "test_seed_registry_bootstrap",
        },
        include_manifest_path=True,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.load_model",
        lambda self, *, artifact_id: (_ for _ in ()).throw(RuntimeError("fixture_load_failed")),
    )

    second = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=22,
        extra_metadata={
            "observation_schema_version": formal_observation_schema,
            "continue_stage1_scale": 0.5,
            "continue_stage2_scale": 0.5,
            "continue_lr_scale": 0.25,
        },
    )

    assert second.get("success") is False
    assert "self_bootstrap_incumbent_load_failed" in str(second.get("error") or "")
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    self_bootstrap = (second_meta or {}).get("self_bootstrap") if isinstance(second_meta, dict) else {}
    assert str(second_manifest.get("status") or "") == "failed"
    assert str((second_meta or {}).get("training_mode") or "") == "self_bootstrap_continue"
    assert str((second_meta or {}).get("parent_artifact_id") or "") == str(first.get("artifact_id") or "")
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert str((self_bootstrap or {}).get("load_status") or "") == "failed"
    assert "fixture_load_failed" in str((self_bootstrap or {}).get("load_error") or "")


def test_rl_training_runtime_disable_incumbent_resolution_ignores_existing_registry(tmp_path: Path) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"opportunistic": symbols},
    )

    first, _first_manifest_path, _first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="opportunistic",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=21,
        registry_as_of_date="2026-03-24",
    )

    second = _run_training_runtime_job(
        trader_type="opportunistic",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=22,
        extra_metadata={
            "disable_incumbent_resolution": True,
            "registry_write_enabled": False,
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "opportunistic_algo_tune_disable_resolution",
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert bool((second_meta or {}).get("disable_incumbent_resolution")) is True
    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "disabled_by_metadata"
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == ""
    assert str((second_meta or {}).get("optimization_lane") or "") == "algo_tune"
    assert str((second_meta or {}).get("optimization_summary_line") or "").startswith("优化类型=算法调优｜")
    opp_row = _load_incumbent_registry_row(registry_path, "opportunistic")
    assert str(opp_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_records_explicit_optimization_context(tmp_path: Path) -> None:
    data_root, runtime_dir, symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "seed": 123,
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "stable_algo_tune_v1",
            "compare_baseline_run_id": "rl_stable_baseline_manual",
            "compare_baseline_artifact_id": "artifact_manual_baseline",
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    optimization_context = (meta or {}).get("optimization_context") if isinstance(meta, dict) else {}
    assert str((meta or {}).get("optimization_lane") or "") == "algo_tune"
    assert str((meta or {}).get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str((meta or {}).get("compare_baseline_run_id") or "") == "rl_stable_baseline_manual"
    assert str((meta or {}).get("compare_baseline_artifact_id") or "") == "artifact_manual_baseline"
    assert str((meta or {}).get("compare_baseline_source") or "") == "explicit_metadata"
    assert "优化类型=算法调优" in str((meta or {}).get("optimization_summary_line") or "")
    assert isinstance(optimization_context, dict)
    assert str((optimization_context or {}).get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str(((compare or {}).get("optimization_context") or {}).get("compare_baseline_run_id") or "") == "rl_stable_baseline_manual"


def test_rl_training_runtime_rejects_retired_noncausal_reward_pack(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="retired_noncausal_reward_pack"):
        _run_training_fixture(
            tmp_path,
            trader_type="opportunistic",
            extra_metadata={
                "stage1_timesteps": 16,
                "stage2_timesteps": 8,
                "schedule_mode": "regression",
                "mode": "regression",
                "optimization_lane": "reward_candidate",
                "optimization_pack_id": "opportunistic_reward_regression_v1",
            },
        )


def test_rl_training_runtime_baseline_persists_causal_reward_contract(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        trader_type="opportunistic",
        extra_metadata={
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "schedule_mode": "formal",
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = dict((meta or {}).get("reward_params_effective") or {})
    assert str(reward_params.get("reward_contract_version") or "") == "causal_daily_mtm_net_fee_cash_accounted_v4"
    assert str((meta or {}).get("reward_contract_version") or "") == "causal_daily_mtm_net_fee_cash_accounted_v4"
    fee_assumptions = dict(reward_params.get("fee_assumptions") or {})
    assert fee_assumptions == {
        "model_name": "broker_min5_v1",
        "commission": 0.00018,
        "stamp_duty_rate": 0.001,
        "transfer_fee_rate": 0.00002,
        "min_commission": 5.0,
    }
    assert str(reward_params.get("slippage_model") or "") == "none"
    assert reward_params.get("slippage_model_enabled") is False
    assert "reward_shaping_config" not in reward_params


def test_rl_training_runtime_rejects_reward_shaping_config(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="retired_noncausal_reward_shaping_config"):
        _run_training_fixture(
            tmp_path,
            trader_type="stable",
            extra_metadata={"reward_shaping_config": {"enabled": False}},
        )


def test_formal_training_rejects_non_equal_seat_initial_balance(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="formal_training_initial_balance_contract_mismatch"):
        _run_training_fixture(
            tmp_path,
            trader_type="stable",
            extra_metadata={"initial_balance": 200000.0},
        )


@pytest.mark.parametrize("reward_mode", ["log_return", "legacy_sharpe_like"])
def test_rl_training_runtime_rejects_non_fee_accounted_reward_contract(
    tmp_path: Path,
    reward_mode: str,
) -> None:
    with pytest.raises(ValueError, match="unsupported_causal_reward_contract_mode"):
        _run_training_fixture(
            tmp_path,
            trader_type="stable",
            extra_metadata={"reward_mode": reward_mode},
        )


def test_resolve_shadow_reset_policy_triggers_on_streak_and_drift(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    history_path = runtime_dir / "training_history.json"
    history_path.write_text(
        json.dumps(
            [
                {
                    "trader_type": "stable",
                    "metadata": {
                        "training_mode": "self_bootstrap_continue",
                        "compare_summary": {"quality_gate_passed": False},
                        "promotion_decision": {
                            "promoted": False,
                            "reason": "challenger_quality_gate_failed",
                            "score_improvement": -0.03,
                        },
                    },
                },
                {
                    "trader_type": "stable",
                    "metadata": {
                        "training_mode": "self_bootstrap_continue",
                        "compare_summary": {"quality_gate_passed": False},
                        "promotion_decision": {
                            "promoted": False,
                            "reason": "max_drawdown_degraded_too_much",
                            "score_improvement": -0.01,
                        },
                    },
                },
            ],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    selection_path = tmp_path / "selection_symbols.json"
    selection_path.write_text(
        json.dumps({"fine_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"]}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "selection_artifact_path": str(selection_path.as_posix()),
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    policy = _resolve_shadow_reset_policy(
        history_path=history_path,
        trader_type="stable",
        incumbent_candidate={"manifest_path": str(manifest_path.as_posix())},
        current_fine_symbols=["000888.SZ", "000999.SZ"],
        meta={
            "shadow_reset_enabled": True,
            "shadow_reset_min_spacing_runs": 1,
            "shadow_reset_trigger_no_promotion_streak": 2,
            "shadow_reset_trigger_regression_streak": 2,
            "shadow_reset_trigger_quality_fail_streak": 2,
            "shadow_reset_trigger_fine_symbol_overlap_min": 0.35,
        },
    )
    assert bool(policy.get("triggered")) is True
    reasons = _require_list(policy.get("reasons"))
    assert "no_promotion_streak_exceeded" in reasons
    assert "regression_streak_exceeded" in reasons
    assert "quality_fail_streak_exceeded" in reasons
    assert "fine_symbol_pool_overlap_below_min" in reasons


def test_resolve_shadow_reset_policy_can_be_forced_for_explicit_diagnostic(tmp_path: Path) -> None:
    incumbent_run_dir = tmp_path / "runtime_data" / "training_runs" / "incumbent_run"
    incumbent_run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = incumbent_run_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {}}, ensure_ascii=False) + "\n", encoding="utf-8")

    policy = _resolve_shadow_reset_policy(
        history_path=tmp_path / "runtime_data" / "training_history.json",
        trader_type="trend",
        incumbent_candidate={"artifact_id": "artifact_old", "manifest_path": str(manifest_path)},
        current_fine_symbols=["000001.SZ"],
        meta={
            "shadow_reset_enabled": True,
            "force_shadow_reset_candidate": True,
        },
    )

    assert policy["forced"] is True
    assert policy["triggered"] is True
    assert "forced_shadow_reset_candidate" in _require_list(policy.get("reasons"))


def test_rl_training_runtime_uses_shadow_reset_candidate_without_overwriting_registry(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    first, _first_manifest_path, _first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=21,
        stage1_timesteps=24,
        stage2_timesteps=12,
    )

    second = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=22,
        extra_metadata=_build_stable_shadow_reset_metadata(
            allow_stable_shadow_reset=True,
        ),
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    second_decision = ((second_manifest.get("metrics") or {}).get("compare") or {}).get("promotion_decision") or {}
    assert str((second_meta or {}).get("training_mode") or "") == "shadow_reset_candidate"
    assert int((second_meta or {}).get("stage1_timesteps_effective") or 0) == 30
    assert int((second_meta or {}).get("stage2_timesteps_effective") or 0) == 14
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert bool(((second_meta or {}).get("shadow_reset_policy") or {}).get("triggered")) is True
    assert bool(((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("explicit_opt_in")) is True
    assert "policy_raw_compare_not_ready" in _require_list(second_decision.get("decision_reasons"))
    assert bool((second_decision or {}).get("promoted")) is False
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_blocks_stable_shadow_reset_without_explicit_opt_in(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    first, _first_manifest_path, _first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=31,
        stage1_timesteps=24,
        stage2_timesteps=12,
    )

    second = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=32,
        extra_metadata=_build_stable_shadow_reset_metadata(),
    )

    assert second.get("success") is False
    assert "stable_shadow_reset_requires_explicit_opt_in" in str(second.get("error") or "")
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str(second_manifest.get("status") or "") == "failed"
    assert bool(((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("blocked")) is True
    assert bool(((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("explicit_opt_in")) is False
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_blocks_formal_fallback_incumbent_continue(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first, first_manifest_path, first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=41,
        include_manifest_path=True,
    )
    registry_path.write_text(
        json.dumps({"schema_version": 1, "updated_at_utc": "2026-03-18T00:00:00Z", "incumbents": {}}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    fallback_candidate = _build_fallback_incumbent_candidate(
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path,
        as_of_date="2026-03-18",
    )
    _install_fallback_incumbent_candidate(monkeypatch, candidate=fallback_candidate)

    second = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=42,
        extra_metadata=_build_formal_fallback_continue_blocked_metadata(),
    )

    assert second.get("success") is False
    assert "formal_fallback_incumbent_continue_blocked" in str(second.get("error") or "")
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    fallback_guard = (second_meta or {}).get("fallback_incumbent_guard") if isinstance(second_meta, dict) else {}
    self_bootstrap = (second_meta or {}).get("self_bootstrap") if isinstance(second_meta, dict) else {}
    assert str(second_manifest.get("status") or "") == "failed"
    assert bool((fallback_guard or {}).get("applicable")) is True
    assert bool((fallback_guard or {}).get("blocked")) is True
    assert str((fallback_guard or {}).get("status") or "") == "blocked_formal_lane"
    assert str((fallback_guard or {}).get("reason") or "") == "formal_lane_requires_registry_current_incumbent"
    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "fallback_best_eligible"
    assert str((self_bootstrap or {}).get("disabled_reason") or "") == "formal_lane_requires_registry_current_incumbent"


def test_rl_training_runtime_keeps_risk_pressure_reward_scale_for_non_formal_mode(tmp_path: Path) -> None:
    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "schedule_mode": "smoke",
            "risk_pressure_reward_scale": 1.0,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
        },
    )

    assert res.get("success") is True
    _manifest_path, manifest = _load_manifest_from_result(res)
    meta = _manifest_metadata(manifest)
    _assert_risk_pressure_reward_scale_contract(
        meta,
        requested=1.0,
        effective=1.0,
        guardrail_status="inactive",
        guardrail_reason="non_formal_mode",
        mode_value="smoke",
    )


def test_rl_training_runtime_ignores_bootstrap_registry_when_no_formal_incumbent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first, _first_manifest_path, first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=31,
        include_manifest_path=True,
    )
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    training_calendar = (first_meta or {}).get("training_market_calendar")
    assert isinstance(training_calendar, dict)
    assert str(training_calendar.get("status") or "") == "ready"
    assert str((training_calendar.get("broad_alignment") or {}).get("status") or "") == "aligned"
    assert str((training_calendar.get("fine_alignment") or {}).get("status") or "") == "aligned"
    if registry_path.exists():
        registry_path.write_text(
            '{"schema_version":1,"updated_at_utc":"2026-03-18T00:00:00Z","incumbents":{}}\n',
            encoding="utf-8",
        )
    _write_bootstrap_incumbent_registry(
        runtime_dir,
        incumbents={
            "stable": _build_bootstrap_incumbent_registry_row(
                trader_type="stable",
                run_result=first,
                manifest=first_manifest,
            )
        },
    )

    second = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=32,
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "scratch"
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "none"


def test_rl_training_runtime_smoke_mode_keeps_requested_budget_even_when_continue_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=11,
    )
    assert first.get("success") is True

    second = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=12,
        stage1_timesteps=16,
        stage2_timesteps=8,
        extra_metadata=_build_smoke_continue_disabled_metadata(),
    )
    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "smoke_precheck"
    assert int((second_meta or {}).get("stage1_timesteps_requested") or 0) == 16
    assert int((second_meta or {}).get("stage2_timesteps_requested") or 0) == 8
    assert int((second_meta or {}).get("stage1_timesteps_effective") or 0) == 16
    assert int((second_meta or {}).get("stage2_timesteps_effective") or 0) == 8


def test_rl_training_runtime_smoke_mode_never_promotes_forced_positive_decision(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_positive_decision",
            "decision_reasons": ["forced_positive_decision"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )

    result = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=12,
        stage1_timesteps=16,
        stage2_timesteps=8,
        extra_metadata=_build_smoke_continue_disabled_metadata(),
    )

    assert result.get("success") is True
    manifest = json.loads(Path(str(result.get("manifest_path"))).read_text(encoding="utf-8"))
    compare = _dict_payload((manifest.get("metrics") or {}).get("compare"))
    decision = _dict_payload(compare.get("promotion_decision"))
    challenger_summary = _dict_payload(compare.get("challenger_summary"))
    policy_raw_compare = _dict_payload(challenger_summary.get("policy_raw_compare"))
    assert str(decision.get("decision") or "") == "keep_incumbent"
    assert bool(decision.get("promoted")) is False
    assert str(decision.get("reason") or "") == "smoke_precheck_not_promotion_evidence"
    assert bool(decision.get("smoke_precheck_would_promote")) is True
    assert str(policy_raw_compare.get("status") or "") == "not_run"
    assert not (Path(str(result.get("manifest_path"))).parent / "policy_raw_compare").exists()


@pytest.fixture
def _trend_transport_d1_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Supply isolated D1 inputs for tests of artifact ordering and failure recovery."""
    from config.path_manager import get_path_manager
    from zservices.preflight import d1_observation_preflight_service as preflight
    from zservices.training import rl_training_runtime as runtime

    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    cyq_root = get_path_manager().get_data_dir("raw") / "stock" / "cyq_perf" / "symbol"
    cyq_root.mkdir(parents=True, exist_ok=True)
    for symbol in ("000001.SZ", "000002.SZ"):
        (cyq_root / f"{symbol}_cyq_perf.csv").write_text(
            "trade_date,winner_rate,cost_15pct,cost_50pct,cost_85pct\n20250101,0.5,9,10,11\n",
            encoding="utf-8",
        )
    monkeypatch.setattr(runtime, "_metadata_initialize_cyq_feature_runtime", lambda **_: (True, True, None, None))
    monkeypatch.setattr(preflight, "run_d1_observation_preflight", lambda **_: {"status": "success"})


@pytest.mark.parametrize("pool", ["candidate", "universe"])
def test_trend_training_records_missing_cyq_before_loading_ohlcv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pool: str,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    candidates = symbols if pool == "candidate" else []
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, symbols=symbols, candidate_symbols_by_trader={"trend": candidates},
    )
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))

    def unexpected_load(**_kwargs: object) -> None:
        pytest.fail("missing CYQ must stop preparation before broad OHLCV loading")

    monkeypatch.setattr("zservices.training.rl_training_runtime._pick_symbols_with_data", unexpected_load)
    result = _run_training_runtime_job(
        trader_type="trend", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
        extra_metadata={"registry_write_enabled": False},
    )

    reason = f"data_readiness:training_cyq_history_missing:{pool}"
    assert result["success"] is False
    assert result["error"] == reason
    _, manifest = _load_manifest_from_result(result)
    assert manifest["status"] == "failed"
    assert manifest["error"] == reason
    assert manifest["stages"] == {}
    filters = _manifest_metadata(manifest)["selection_pool_filters"]
    assert filters[pool]["input_count"] == len(symbols)
    assert filters[pool]["output_count"] == 0
    assert filters[pool]["removed_missing_cyq_count"] == len(symbols)
    receipt_paths = list((runtime_dir / "tmp" / "run_receipts").glob("*__exception__*.json"))
    assert len(receipt_paths) == 1
    receipt = json.loads(receipt_paths[0].read_text(encoding="utf-8"))["payload"]
    assert receipt["run_id"] == manifest["run_id"]
    assert receipt["status"] == "failed"
    progress_paths = list((runtime_dir / "tmp" / "rl_training_progress").glob("*.json"))
    assert len(progress_paths) == 1
    progress = json.loads(progress_paths[0].read_text(encoding="utf-8"))
    assert progress["status"] == "failed"
    assert progress["error"] == reason
    history = json.loads((runtime_dir / "training_history.json").read_text(encoding="utf-8"))
    assert len(history) == 1
    assert history[0]["status"] == "failed"
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_trend_training_retains_ohlcv_error_with_cyq_history(tmp_path: Path) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, symbols=symbols, candidate_symbols_by_trader={"trend": symbols},
    )
    with pytest.raises(RuntimeError, match="^no_broad_ohlcv_loaded$"):
        _run_training_runtime_job(
            trader_type="trend", runtime_dir=runtime_dir, data_root=data_root / "missing",
            universe_symbols=symbols, extra_metadata={"registry_write_enabled": False},
        )


@pytest.mark.parametrize("executed_status", [None, "failed"])
@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_rl_training_runtime_policy_raw_not_ready_overrides_positive_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    executed_status: str | None,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    monkeypatch.chdir(tmp_path)
    diagnostic_calls: list[dict[str, object]] = []

    def _force_positive_diagnostic(**kwargs: object) -> dict[str, object]:
        diagnostic_calls.append(dict(kwargs))
        return {
            "decision": "promote",
            "promoted": True,
            "reason": "forced_positive_task_aligned_diagnostic",
            "decision_reasons": ["forced_positive_task_aligned_diagnostic"],
            "challenger_artifact_id": "pending",
            "challenger_compare_summary": {},
            "challenger_compare_score": 1.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_promotion_decision",
        _force_positive_diagnostic,
    )
    request_path = tmp_path / "policy_raw_compare_request.json"
    if executed_status is not None:
        request_path.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._build_policy_raw_compare_sidecar_contract",
        lambda **_kwargs: {
            "status": "planned" if executed_status is not None else "planned_registry_incomplete",
            "reason": (
                "request_contract_ready"
                if executed_status is not None
                else "request_contract_generated_with_incomplete_registry"
            ),
            "request_path": str(request_path) if executed_status is not None else "",
            "facts_only": True,
        },
    )
    if executed_status is not None:
        monkeypatch.setattr(
            "zservices.training.rl_training_runtime_eval_flow_helpers._execute_policy_raw_compare_sidecar",
            lambda **_kwargs: {
                "status": executed_status,
                "reason": "forced_policy_raw_execution_failure",
                "request_path": str(request_path),
                "facts_only": True,
            },
        )

    result = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=71,
        extra_metadata={"registry_write_enabled": False},
    )

    assert result.get("success") is True
    assert diagnostic_calls
    manifest = json.loads(Path(str(result.get("manifest_path"))).read_text(encoding="utf-8"))
    compare = _dict_payload((manifest.get("metrics") or {}).get("compare"))
    decision = _dict_payload(compare.get("promotion_decision"))
    quality_gate = _dict_payload((manifest.get("metrics") or {}).get("quality_gate"))
    evidence_gate = _dict_payload((manifest.get("metrics") or {}).get("evidence_gate"))
    assert decision["decision"] == "keep_incumbent"
    assert decision["promoted"] is False
    assert "policy_raw_compare_not_ready" in _require_list(decision.get("decision_reasons"))
    assert decision["promotion_authority"] == "paired_policy_raw"
    assert quality_gate["passed"] is False
    assert quality_gate["promotion_eligible"] is False
    assert evidence_gate["passed"] is False
    assert evidence_gate["promotion_eligible"] is False


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_rl_training_runtime_marks_saved_artifact_ineligible_when_learning_fields_shadow_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    saved_metadata: list[dict[str, object]] = []
    saved_artifact_ids: list[str] = []
    metadata_updates: list[dict[str, object]] = []

    def _capture_save(self: object, *, model_key: str, model_obj: object, metadata: object = None) -> str:
        del self, model_obj
        saved_metadata.append(dict(metadata or {}))
        artifact_id = f"{model_key}__shadow_failure_artifact"
        saved_artifact_ids.append(artifact_id)
        return artifact_id

    def _capture_update(self: object, *, artifact_id: str, metadata: object) -> None:
        del self
        metadata_updates.append({"artifact_id": artifact_id, **dict(metadata or {})})

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.save_model",
        _capture_save,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        _capture_update,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._build_learning_fields_shadow_artifact",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("forced_shadow_failure")),
    )

    result = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=72,
        extra_metadata={"registry_write_enabled": False},
    )

    assert result.get("success") is False
    assert "learning_fields_shadow_build_failed:forced_shadow_failure" in str(result.get("error") or "")
    assert saved_metadata[0]["metadata_state"] == "provisional_fail_closed"
    assert saved_artifact_ids
    assert metadata_updates
    assert metadata_updates[-1]["artifact_id"] == saved_artifact_ids[-1]
    assert metadata_updates[-1]["metadata_state"] == "failed_run_ineligible"
    assert all(update.get("metadata_state") != "final" for update in metadata_updates)
    manifest = json.loads(Path(str(result.get("manifest_path"))).read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    failed_artifact = _dict_payload(_dict_payload(manifest.get("metadata")).get("failed_artifact_metadata"))
    assert failed_artifact["status"] == "marked_ineligible"


@pytest.mark.parametrize("failure_stage", ["stage1", "stage2", "partial_model_save", "shadow", "final_metadata", "registry_publish"])
@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_failed_challenger_preserves_readable_incumbent_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_stage: str,
) -> None:
    import hashlib

    from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence

    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, symbols=symbols, candidate_symbols_by_trader={"trend": symbols},
    )
    persistence = FileSystemModelPersistence(base_dir=tmp_path / "artifacts")
    monkeypatch.setattr(ModelArtifactStore, "_get_persistence", lambda self: persistence)
    monkeypatch.setattr(ModelArtifactStore, "save_model",
        lambda self, *, model_key, model_obj, metadata=None: persistence.save_model(
            model=model_obj, model_id=model_key, metadata=dict(metadata or {})))
    monkeypatch.setattr(ModelArtifactStore, "update_metadata",
        lambda self, *, artifact_id, metadata: persistence.update_metadata(artifact_id, dict(metadata)))
    monkeypatch.setattr(ModelArtifactStore, "load_model",
        lambda self, *, artifact_id: persistence.load_model(artifact_id))
    first, first_path, first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="trend", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
        seed=170, include_manifest_path=True,
    )
    incumbent_id = str(first["artifact_id"])
    protected_paths = [registry_path, first_path, *sorted(persistence.base_dir.glob("models/*")),
        *sorted(persistence.base_dir.glob("metadata/*"))]
    before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in protected_paths}
    assert isinstance(persistence.load_model(incumbent_id), _FastFakeAlgo)
    marker = f"injected_{failure_stage}"

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError(marker)

    if failure_stage in {"stage1", "stage2"}:
        native_learn = _FastFakeAlgo.learn

        def fail_selected_phase(self, total_timesteps, callback=None, reset_num_timesteps=True):
            if reset_num_timesteps == (failure_stage == "stage1"):
                raise RuntimeError(marker)
            return native_learn(self, total_timesteps, callback=callback, reset_num_timesteps=reset_num_timesteps)

        monkeypatch.setattr(_FastFakeAlgo, "learn", fail_selected_phase)
    elif failure_stage == "partial_model_save":
        def partial_save(_model: object, model_path: Path) -> None:
            model_path.write_bytes(b"incomplete-candidate")
            raise RuntimeError(marker)

        monkeypatch.setattr(persistence, "_save_compressed_model", partial_save)
    elif failure_stage == "shadow":
        monkeypatch.setattr("zservices.training.rl_training_runtime._build_learning_fields_shadow_artifact", fail)
    elif failure_stage == "final_metadata":
        native_update = persistence.update_metadata

        def fail_final_metadata(model_id, metadata):
            if metadata.get("metadata_state") == "final":
                raise RuntimeError(marker)
            native_update(model_id, metadata)

        monkeypatch.setattr(persistence, "update_metadata", fail_final_metadata)
    else:
        monkeypatch.setattr("zservices.training.rl_training_runtime._registry_publish_completed_incumbent_and_serving_snapshots", fail)

    result = _run_training_runtime_job(
        trader_type="trend", runtime_dir=runtime_dir, data_root=data_root, universe_symbols=symbols,
        seed=171, extra_metadata={"disable_incumbent_continue": True, "registry_write_enabled": True},
    )
    assert result.get("success") is False
    assert marker in str(result.get("error"))
    failed_path, failed_manifest = _load_manifest_from_result(result)
    assert failed_path != first_path
    assert failed_manifest["status"] == "failed"
    assert _manifest_metadata(failed_manifest).get("registry_write_applied") is not True
    assert {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in protected_paths} == before
    assert json.loads(first_path.read_text(encoding="utf-8")) == first_manifest
    row = _load_incumbent_registry_row(registry_path, "trend")
    assert row["artifact_id"] == incumbent_id
    loaded = ModelArtifactStore(persistence_type="filesystem").load_model(artifact_id=str(row["artifact_id"]))
    assert isinstance(loaded, _FastFakeAlgo)
    action, _state = loaded.predict([0.0], deterministic=True)
    assert float(action) == 0.0
    assert persistence.get_model_metadata(incumbent_id)["metadata_state"] == "final"


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_rl_training_runtime_finalizes_artifact_after_completed_manifest_before_registry_publish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    monkeypatch.chdir(tmp_path)
    events: list[tuple[str, str]] = []

    def _capture_update(self: object, *, artifact_id: str, metadata: object) -> None:
        del self, artifact_id
        payload = dict(metadata or {})
        manifest_path = Path(str(payload.get("manifest_path") or ""))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        events.append(("artifact_metadata_update", str(manifest.get("status") or "")))
        assert payload["metadata_state"] == "final"

    def _capture_publish(**kwargs: object) -> tuple[dict[str, object], None]:
        manifest = kwargs["manifest"]
        events.append(("registry_publish", str(getattr(manifest, "status", ""))))
        return {"allowed": False, "reason": "registry_write_disabled"}, None

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        _capture_update,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._registry_publish_completed_incumbent_and_serving_snapshots",
        _capture_publish,
    )

    result = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=73,
        extra_metadata={"registry_write_enabled": False},
    )

    assert result.get("success") is True
    assert events == [
        ("artifact_metadata_update", "completed"),
        ("registry_publish", "completed"),
    ]


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_rl_training_runtime_executes_policy_raw_after_completed_final_before_registry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    monkeypatch.chdir(tmp_path)
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text("{}\n", encoding="utf-8")
    events: list[str] = []
    metadata_states: list[str] = []
    manifest_paths: list[Path] = []

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._build_policy_raw_compare_sidecar_contract",
        lambda **_kwargs: {
            "status": "planned",
            "reason": "request_contract_ready",
            "request_path": str(request_path),
            "facts_only": True,
        },
    )

    def _capture_update(self: object, *, artifact_id: str, metadata: object) -> None:
        del self, artifact_id
        state = str(dict(metadata or {}).get("metadata_state") or "")
        metadata_states.append(state)
        manifest_paths.append(Path(str(dict(metadata or {}).get("manifest_path") or "")))
        events.append(f"artifact:{state}")

    def _capture_sidecar(**kwargs: object) -> dict[str, object]:
        del kwargs
        assert manifest_paths
        manifest_path = manifest_paths[-1]
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["status"] == "completed"
        assert metadata_states[-1] == "final"
        assert "registry" not in events
        events.append("sidecar")
        return eval_flow_helpers._persist_policy_raw_compare_result(
            request_path=request_path,
            outcome={
                "status": "error",
                "reason": "forced_policy_raw_execution_failure",
                "request_path": str(request_path),
                "facts_only": True,
            },
        )

    def _capture_publish(**_kwargs: object) -> tuple[dict[str, object], None]:
        events.append("registry")
        return {"allowed": False, "reason": "registry_write_disabled"}, None

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        _capture_update,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._execute_policy_raw_compare_sidecar",
        _capture_sidecar,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._registry_publish_completed_incumbent_and_serving_snapshots",
        _capture_publish,
    )

    result = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=731,
        extra_metadata={"registry_write_enabled": False},
    )

    assert result.get("success") is True
    assert events == ["artifact:final", "sidecar", "artifact:final", "registry"]
    manifest = json.loads(Path(str(result["manifest_path"])).read_text(encoding="utf-8"))
    policy_raw = _dict_payload(_dict_payload(manifest["metadata"])["policy_raw_compare"])
    assert policy_raw["status"] == "error"
    assert policy_raw["reason"] == "forced_policy_raw_execution_failure"


@pytest.mark.parametrize("recent_ready", [True, False])
def test_rl_training_runtime_policy_raw_uses_frozen_recent_preflight_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recent_ready: bool,
) -> None:
    from strategies.risk.risk_manager import RiskManager
    from zservices.trading import production_aligned_replay_service as replay
    from zservices.training import rl_training_runtime as runtime
    from zservices.training import rl_training_runtime_training_setup_helpers as setup

    monkeypatch.chdir(tmp_path)
    _install_fast_training_stub(monkeypatch)
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, symbols=symbols, candidate_symbols_by_trader={"stable": symbols},
    )
    training_end = "2026-04-18"
    recent_end = "2026-04-23"
    calendar = pd.bdate_range("2026-02-01", recent_end)
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    pd.DataFrame({"cal_date": calendar.strftime("%Y%m%d"), "is_open": 1}).to_csv(
        calendar_path, mode="a", header=False, index=False,
    )
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    runtime_dir.mkdir(exist_ok=True)
    registry_path.write_text(json.dumps({
        "incumbents": {
            trader: {"artifact_id": f"{trader}_incumbent"}
            for trader in ("stable", "trend", "opportunistic", "explorer")
        },
    }), encoding="utf-8")
    registry_before = registry_path.read_bytes()
    config = replay.TradingPlanGenerationConfig(commission=0.0003, slippage=0.001)
    monkeypatch.setattr(replay, "_load_replay_generation_base_config", lambda: config)
    expected_cost = replay.resolve_replay_cost_model_snapshot()
    initial_manifest_costs: list[object] = []
    initial_market_env: list[dict[str, object]] = []
    risk_config_path = tmp_path / "paper_active_risk.json"
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", risk_config_path)

    def write_risk_cap(cap: float) -> None:
        risk_config_path.write_text(json.dumps({
            "scope": "paper_only", "params": {"max_position_size": cap},
        }), encoding="utf-8")

    write_risk_cap(0.4)
    prepare_window = runtime.prepare_formal_repeat_recent_fair25d_window
    write_manifest = runtime._finalization_write_training_run_manifest
    monkeypatch.setattr(setup, "_load_replay_serving_input_profile", lambda **_: ({}, {}))
    monkeypatch.setattr(eval_flow_helpers, "market_env_versions_available_at_cutoff", lambda **_: True)
    monkeypatch.setattr(eval_flow_helpers, "resolve_replay_sector_calibration_profile", lambda **_: {})
    monkeypatch.setattr(eval_flow_helpers, "_bind_legacy_replay_sector_timeline", lambda **_: None)

    def prepare(*, metadata, **kwargs):
        if recent_ready:
            metadata = {
                **metadata,
                "schedule_mode": "formal",
                "training_release_lane": "formal",
                "research_only": False,
                "diagnostic_only": False,
                "formal_repeat_confirmation_required": True,
                "formal_repeat_promotion_final": False,
                "frozen_incumbent_registry_path": str(registry_path),
            }
        reason, window = prepare_window(metadata=metadata, **kwargs)
        if window is not None:
            initial_market_env.append(window.bound_market_env)
        return reason, window

    def persist(*, manifest, manifest_path):
        write_manifest(manifest=manifest, manifest_path=manifest_path)
        if manifest.status == "running" and not initial_manifest_costs:
            initial_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            initial_manifest_costs.append(_manifest_metadata(initial_manifest).get("evaluation_cost_model_snapshot"))
            monkeypatch.setattr(replay, "_load_replay_generation_base_config", lambda: replay.TradingPlanGenerationConfig(
                commission=0.002, slippage=0.001,
            ))
        if "training_risk_config_snapshot" in manifest.metadata:
            write_risk_cap(0.2)

    monkeypatch.setattr(runtime, "prepare_formal_repeat_recent_fair25d_window", prepare)
    monkeypatch.setattr(runtime, "_finalization_write_training_run_manifest", persist)
    monkeypatch.setattr(
        eval_flow_helpers, "_execute_policy_raw_compare_sidecar",
        lambda **_: {"status": "blocked", "reason": "replay_outside_test_scope"},
    )

    result = _run_training_runtime_job(
        trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
        universe_symbols=symbols,
        extra_metadata={
            "registry_write_enabled": False,
            "promotion_metric_scope": "recent_fair25d",
            "promotion_candidate_selection_policy": "pre_registered_single_candidate",
            "latest_complete_trade_date": "20260417",
            "recent_latest_complete_trade_date": "20260423" if recent_ready else "",
            "recent_fair25d_preflight": {
                "status": "success" if recent_ready else "blocked",
                "latest_complete_trade_date": "20260423" if recent_ready else "",
            },
        },
    )

    assert result.get("success") is True
    manifest_path, manifest = _load_manifest_from_result(result)
    request_path = manifest_path.parent / "policy_raw_compare" / "policy_raw_compare_request.json"
    assert manifest["as_of_date"] == training_end
    assert registry_path.read_bytes() == registry_before
    if not recent_ready:
        assert not request_path.exists()
        assert _manifest_metadata(manifest)["policy_raw_compare"]["reason"] == "recent_fair25d_window_unavailable"
        return
    request = json.loads(request_path.read_text(encoding="utf-8"))
    assert initial_manifest_costs == [expected_cost]
    assert request["evaluation_cost_model_snapshot"] == expected_cost
    assert request["bound_market_env"]["challenger"]["stable"]["model_version_id"]
    assert initial_market_env == [request["bound_market_env"]]
    before = request_path.read_bytes()
    changed = json.loads(before)["bound_market_env"]
    changed["challenger"]["stable"]["frame"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="^policy_raw_bound_market_env_identity_mismatch$"):
        setup.bind_policy_raw_lane_identity(request_path=request_path, request_payload=request, identities=changed)
    assert request_path.read_bytes() == before
    training_policy = _manifest_metadata(manifest)["training_policy_config_snapshot"]
    request_policy = request["evaluation_policy_config_snapshot"]
    assert request_policy["config_sha256"] == training_policy["config_sha256"]
    assert request_policy["config"] == training_policy["config"]
    training_risk = _manifest_metadata(manifest)["training_risk_config_snapshot"]
    request_risk = request["evaluation_risk_config_snapshot"]
    assert request_risk["config_sha256"] == training_risk["config_sha256"]
    assert request_risk["config"] == training_risk["config"]
    assert request_risk["config"]["max_position_size"] == 0.4
    assert RiskManager().config["max_position_size"] == 0.2
    days = calendar.strftime("%Y-%m-%d").tolist()[-26:]
    assert request["evaluation_trading_days"] == days[1:]
    assert request["replay_trading_days"] == days
    assert request["evaluation_end_date"] == recent_end
    assert request["training_as_of_date"] == request["artifact_as_of_date"] == training_end
    facts = request["promotion_metric_scope_facts"]
    assert facts["latest_mature_trading_day"] == facts["evaluation_end"] == recent_end
    assert facts["freshness_status"] == "ok"
    assert facts["temporal_status"] == "research_current_overlap"


def test_recent_fair25d_first_seed_reuses_learning_policy_after_ssot_changes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from zservices.trading import trading_policy_service as policy
    from zservices.training import rl_serving_runtime_observation as serving
    from zservices.training import rl_training_runtime_training_flow_helpers as training
    from zservices.training import rl_training_runtime_training_setup_helpers as setup

    policy_template = Path(__file__).resolve().parents[3] / policy.SSOT_POLICY_CONFIG_PATH
    source = json.loads(policy_template.read_text(encoding="utf-8"))
    source["stop_loss_policy"]["enabled"] = True
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(source), encoding="utf-8")
    monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", policy_path)
    config, training_snapshot = training._resolve_training_policy_config_snapshot()
    source["stop_loss_policy"]["enabled"] = False
    policy_path.write_text(json.dumps(source), encoding="utf-8")

    request_path = tmp_path / "request.json"
    snapshot = setup.resolve_policy_raw_sidecar_risk_snapshot(
        request_path=request_path, prior=None, kind="policy", frozen=training_snapshot,
    )
    request_path.write_text(json.dumps({"evaluation_policy_config_snapshot": snapshot}), encoding="utf-8")
    before = request_path.read_bytes()
    bound = setup.bind_policy_raw_risk_config_snapshot(request_path=request_path, request_payload={}, kind="policy")
    with serving.use_bound_serving_policy_snapshot(bound):
        effective = serving.get_bound_serving_policy_snapshot()
        assert effective is not None and effective["config"] == config
        signal = policy.evaluate_stop_loss_signal(
            symbol="600111.SH", cost_price=10.0, current_price=7.0,
            closes=[10.0 - i * 0.05 for i in range(60)], policy_config_override=effective["config"],
        )
    assert signal["signal"] == "stop_loss"
    assert bound["config_sha256"] == training_snapshot["config_sha256"]
    assert request_path.read_bytes() == before
    _, changed = serving.capture_initial_policy_config_snapshot()
    with pytest.raises(ValueError, match="policy_raw_existing_policy_snapshot_mismatch"):
        setup.resolve_policy_raw_sidecar_risk_snapshot(
            request_path=request_path, prior=None, kind="policy", frozen=changed,
        )
    assert request_path.read_bytes() == before


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_rl_training_runtime_final_metadata_failure_never_reaches_registry_publish(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    metadata_states: list[str] = []
    publish_calls: list[dict[str, object]] = []

    def _reject_metadata_update(self: object, *, artifact_id: str, metadata: object) -> None:
        del self, artifact_id
        metadata_states.append(str(dict(metadata or {}).get("metadata_state") or ""))
        raise RuntimeError("forced_final_metadata_failure")

    def _capture_publish(**kwargs: object) -> tuple[dict[str, object], None]:
        publish_calls.append(dict(kwargs))
        return {"allowed": False}, None

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        _reject_metadata_update,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._registry_publish_completed_incumbent_and_serving_snapshots",
        _capture_publish,
    )

    result = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=74,
        extra_metadata={"registry_write_enabled": False},
    )

    assert result.get("success") is False
    assert "forced_final_metadata_failure" in str(result.get("error") or "")
    assert metadata_states == ["final", "failed_run_ineligible"]
    assert publish_calls == []
    manifest = json.loads(Path(str(result.get("manifest_path"))).read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    failed_artifact = _dict_payload(_dict_payload(manifest.get("metadata")).get("failed_artifact_metadata"))
    assert failed_artifact["status"] == "update_failed"


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_rl_training_runtime_registry_publish_failure_invalidates_final_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    metadata_states: list[str] = []

    def _capture_metadata_update(self: object, *, artifact_id: str, metadata: object) -> None:
        del self, artifact_id
        metadata_states.append(str(dict(metadata or {}).get("metadata_state") or ""))

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.update_metadata",
        _capture_metadata_update,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._registry_publish_completed_incumbent_and_serving_snapshots",
        lambda **_kwargs: (_ for _ in ()).throw(RuntimeError("forced_registry_publish_failure")),
    )

    result = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=75,
        extra_metadata={"registry_write_enabled": False},
    )

    assert result.get("success") is False
    assert "forced_registry_publish_failure" in str(result.get("error") or "")
    assert metadata_states == ["final", "failed_run_ineligible"]
    manifest = json.loads(Path(str(result.get("manifest_path"))).read_text(encoding="utf-8"))
    assert manifest["status"] == "failed"
    failed_artifact = _dict_payload(_dict_payload(manifest.get("metadata")).get("failed_artifact_metadata"))
    assert failed_artifact["status"] == "marked_ineligible"


def test_resolve_incumbent_candidate_ignores_bootstrap_and_uses_fallback_best(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    _write_bootstrap_registry_candidate(
        runtime_dir,
        trader_type="stable",
        artifact_id="bootstrap_artifact",
        manifest_path="/tmp/bootstrap_manifest.json",
        signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_score=0.12,
    )
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="fallback_artifact",
        manifest_path="/tmp/fallback_manifest.json",
        signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_score=0.42,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "fallback_best_eligible"
    assert str((candidate or {}).get("artifact_id") or "") == "fallback_artifact"


def test_resolve_incumbent_candidate_marks_registry_signature_mismatch_before_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-20T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "registry_artifact",
                        "trader_type": "stable",
                        "manifest_path": "/tmp/registry_manifest.json",
                        "signature": {
                            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                            "action_space_family": "continuous_target_position",
                        },
                        "compare_score": 0.12,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="fallback_artifact",
        manifest_path="/tmp/fallback_manifest.json",
        signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "action_space_family": "bucketed_target_position",
        },
        compare_score=0.42,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "action_space_family": "bucketed_target_position",
        },
        compare_cfg={},
    )

    assert str(source) == "registry_signature_mismatch_fallback_best_eligible"
    assert str((candidate or {}).get("artifact_id") or "") == "fallback_artifact"


def test_resolve_incumbent_candidate_keeps_registry_for_scratch_compare_on_signature_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {
                        "artifact_id": "registry_artifact",
                        "trader_type": "stable",
                        "manifest_path": "/tmp/registry_manifest.json",
                        "signature": {
                            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                            "action_space_family": "continuous_target_position",
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="fallback_artifact",
        manifest_path="/tmp/fallback_manifest.json",
        signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "action_space_family": "bucketed_target_position",
        },
        compare_score=0.42,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "action_space_family": "bucketed_target_position",
        },
        compare_cfg={},
        allow_registry_signature_mismatch_for_compare=True,
    )

    assert str(source) == "registry_signature_mismatch_compare_only"
    assert str((candidate or {}).get("artifact_id") or "") == "registry_artifact"


@pytest.mark.parametrize("new_identity", [
    {"stage2_candidate_scope_semantics": "pit_daily_union_v1"},
    {"buy_quantity_contract_version": "a_share_buy_star_min200_step1_v1"},
])
def test_pit_union_signature_blocks_old_registry_continue_but_preserves_compare_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    new_identity: dict[str, str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    legacy_signature = {
        "trader_type": "trend",
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "active_symbol_permutation_policy": "selector_daily_held_first_v1",
    }
    required_signature = {
        **legacy_signature,
        **new_identity,
    }
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "trend": {
                        "artifact_id": "legacy_registry_artifact",
                        "trader_type": "trend",
                        "manifest_path": "/tmp/legacy_registry_manifest.json",
                        "signature": legacy_signature,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="pit_fallback_artifact",
        manifest_path="/tmp/pit_fallback_manifest.json",
        signature=required_signature,
        compare_score=0.42,
    )

    continuation_candidate, continuation_source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="trend",
        required_signature=required_signature,
        compare_cfg={},
    )
    compare_candidate, compare_source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="trend",
        required_signature=required_signature,
        compare_cfg={},
        allow_registry_signature_mismatch_for_compare=True,
    )

    assert continuation_source == "registry_signature_mismatch_fallback_best_eligible"
    assert str((continuation_candidate or {}).get("artifact_id") or "") == "pit_fallback_artifact"
    assert compare_source == "registry_signature_mismatch_compare_only"
    assert str((compare_candidate or {}).get("artifact_id") or "") == "legacy_registry_artifact"


def test_resolve_incumbent_candidate_filters_no_write_fallback_best(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    run_dir = runtime_dir / "training_runs" / "fallback_no_write"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    _write_formal_no_write_manifest(manifest_path)
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="fallback_artifact",
        manifest_path=str(manifest_path.as_posix()),
        signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_score=0.42,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert candidate is None
    assert str(source) == "none"


def test_resolve_incumbent_candidate_allows_promoted_registry_current_with_no_write_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    run_dir = runtime_dir / "training_runs" / "promoted_no_write"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    _write_formal_no_write_manifest(manifest_path)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-07-09T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "registry_artifact",
                        "trader_type": "stable",
                        "manifest_path": str(manifest_path.as_posix()),
                        "signature": {
                            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                        },
                        "summary": {
                            "status": "ready",
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                        },
                        "promotion_decision": {
                            "promoted": True,
                            "model_gate_passed": True,
                            "reason": "model_gate_passed",
                        },
                        "formal_reference_eval": {
                            "alignment_mode": "formal-current",
                            "plan_coverage_ratio": 1.0,
                        },
                        "compare_score": 0.42,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="fallback_artifact",
        manifest_path=str(manifest_path.as_posix()),
        signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_score=0.99,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "registry"
    assert str((candidate or {}).get("artifact_id") or "") == "registry_artifact"

    migration_candidate, migration_source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "training_step_timing_semantics": "observation_t_close_trade_t_plus_1_open_mtm_t_plus_1_close_v3",
        },
        compare_cfg={},
    )
    assert str(migration_source) == "registry_training_step_timing_mismatch_compare_only"
    assert str((migration_candidate or {}).get("artifact_id") or "") == "registry_artifact"

    reward_migration_candidate, reward_migration_source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4",
        },
        compare_cfg={},
    )
    assert str(reward_migration_source) == "registry_reward_contract_mismatch_compare_only"
    assert str((reward_migration_candidate or {}).get("artifact_id") or "") == "registry_artifact"

    execution_migration_candidate, execution_migration_source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "training_step_timing_semantics": "observation_t_close_trade_t_plus_1_open_mtm_t_plus_1_close_v3",
            "reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4",
        },
        compare_cfg={},
    )
    assert str(execution_migration_source) == "registry_execution_contract_mismatch_compare_only"
    assert str((execution_migration_candidate or {}).get("artifact_id") or "") == "registry_artifact"

    from share.contracts.model_version_contracts import RL_TRAINING_CALENDAR_VERSION

    calendar_candidate, calendar_source = _resolve_incumbent_candidate(
        store=_fake_model_store(), runtime_dir=runtime_dir, trader_type="stable",
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "training_calendar_semantics": RL_TRAINING_CALENDAR_VERSION,
        }, compare_cfg={},
    )
    assert calendar_source == "registry_execution_contract_mismatch_compare_only"
    assert (calendar_candidate or {}).get("artifact_id") == "registry_artifact"
    incompatible_candidate, incompatible_source = _resolve_incumbent_candidate(
        store=_fake_model_store(), runtime_dir=runtime_dir, trader_type="stable",
        required_signature={
            "observation_schema_version": "incompatible_observation",
            "training_calendar_semantics": RL_TRAINING_CALENDAR_VERSION,
        }, compare_cfg={},
    )
    assert incompatible_candidate is None
    assert incompatible_source != "registry_execution_contract_mismatch_compare_only"


def test_training_step_timing_mismatch_is_compare_only_compatible() -> None:
    old_signature = {
        "trader_type": "trend",
        "observation_schema_version": "observation_v11",
        "action_space_family": "continuous_target_position",
        "training_step_timing_semantics": "observation_t_close_trade_t_plus_1_open_mtm_t_plus_1_close_v3",
    }
    current_signature = {
        **old_signature,
        "training_step_timing_semantics": "observation_t_close_trade_t_plus_1_open_mtm_t_plus_1_close_v4",
    }

    assert _is_training_step_timing_only_mismatch(old_signature, current_signature) is True
    assert _is_training_step_timing_only_mismatch(current_signature, old_signature) is True
    assert _is_training_step_timing_only_mismatch(current_signature, current_signature) is False


def test_reward_contract_mismatch_is_compare_only_compatible() -> None:
    old_signature = {
        "trader_type": "trend",
        "observation_schema_version": "observation_v11",
        "action_space_family": "continuous_target_position",
        "reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v2",
    }
    current_signature = {
        **old_signature,
        "reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4",
    }

    assert _is_reward_contract_only_mismatch(old_signature, current_signature) is True
    assert _is_reward_contract_only_mismatch(current_signature, current_signature) is False


def test_resolve_incumbent_candidate_allows_summary_backed_promoted_registry_current(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    run_dir = runtime_dir / "training_runs" / "summary_backed_promoted_no_write"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    _write_formal_no_write_manifest(manifest_path)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-07-09T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "registry_artifact",
                        "trader_type": "stable",
                        "manifest_path": str(manifest_path.as_posix()),
                        "signature": {
                            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                        },
                        "summary": {
                            "status": "ready",
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                            "plan_coverage_ratio": 1.0,
                            "window_start": "2026-06-02",
                            "window_end": "2026-07-07",
                            "formal_reference_eval_report_path": ("runtime_data/trading_plan_offline_eval_history/2026-07-07_summary_backed_trading_plan_offline_eval.json"),
                        },
                        "promotion_decision": {
                            "promoted": True,
                            "model_gate_passed": True,
                            "reason": "model_gate_passed",
                            "challenger_artifact_id": "registry_artifact",
                            "challenger_compare_summary": {
                                "status": "ready",
                                "artifact_id": "registry_artifact",
                                "plan_coverage_ratio": 1.0,
                            },
                        },
                        "compare_score": 0.42,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _install_raw_fallback_candidate(
        monkeypatch,
        artifact_id="fallback_artifact",
        manifest_path=str(manifest_path.as_posix()),
        signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_score=0.99,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "registry"
    assert str((candidate or {}).get("artifact_id") or "") == "registry_artifact"


def test_evaluate_fallback_incumbent_continue_guard_blocks_research_only_lane() -> None:
    guard = _evaluate_fallback_incumbent_continue_guard(
        meta={
            "schedule_mode": "formal",
            "training_release_lane": "research_only",
            "request_purpose": "optuna_research",
        },
        incumbent_source="registry_signature_mismatch_fallback_best_eligible",
        disable_incumbent_continue=False,
    )

    assert bool(guard.get("applicable")) is True
    assert bool(guard.get("blocked")) is True
    assert str(guard.get("status") or "") == "blocked_research_only_lane"
    assert str(guard.get("reason") or "") == "research_only_lane_requires_registry_current_incumbent"


def test_evaluate_fallback_incumbent_continue_guard_blocks_non_diagnostic_lane() -> None:
    guard = _evaluate_fallback_incumbent_continue_guard(
        meta={
            "schedule_mode": "smoke",
            "request_purpose": "training",
        },
        incumbent_source="fallback_best_eligible",
        disable_incumbent_continue=False,
    )

    assert bool(guard.get("applicable")) is True
    assert bool(guard.get("blocked")) is True
    assert str(guard.get("status") or "") == "blocked_non_diagnostic_lane"
    assert str(guard.get("reason") or "") == "non_diagnostic_lanes_require_registry_current_incumbent"


def test_evaluate_fallback_incumbent_continue_guard_allows_diagnostic_only_lane() -> None:
    guard = _evaluate_fallback_incumbent_continue_guard(
        meta={
            "schedule_mode": "smoke",
            "request_purpose": "diagnostic_only",
        },
        incumbent_source="fallback_best_eligible",
        disable_incumbent_continue=False,
    )

    assert bool(guard.get("applicable")) is True
    assert bool(guard.get("blocked")) is False
    assert str(guard.get("status") or "") == "allowed_diagnostic_only"


def test_should_exclude_fallback_incumbent_from_compare_blocks_non_diagnostic_lane() -> None:
    decision = _should_exclude_fallback_incumbent_from_compare(
        meta={
            "schedule_mode": "formal",
            "training_release_lane": "research_only",
            "request_purpose": "optuna_research",
        },
        incumbent_source="registry_signature_mismatch_fallback_best_eligible",
    )

    assert bool(decision.get("fallback_detected")) is True
    assert bool(decision.get("diagnostic_only")) is False
    assert bool(decision.get("excluded")) is True
    assert str(decision.get("reason") or "") == "historical_fallback_incumbent_excluded_from_compare"


def test_should_exclude_fallback_incumbent_from_compare_allows_diagnostic_only_lane() -> None:
    decision = _should_exclude_fallback_incumbent_from_compare(
        meta={
            "schedule_mode": "smoke",
            "request_purpose": "diagnostic_only",
        },
        incumbent_source="fallback_best_eligible",
    )

    assert bool(decision.get("fallback_detected")) is True
    assert bool(decision.get("diagnostic_only")) is True
    assert bool(decision.get("excluded")) is False
    assert str(decision.get("reason") or "") == "diagnostic_only_lane_allows_historical_fallback_compare"


def test_remove_optimization_context_compare_baseline_clears_parent_baseline() -> None:
    out = _remove_optimization_context_compare_baseline(
        {
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "stable_algo_tune_v1",
            "compare_baseline_run_id": "run_old",
            "compare_baseline_artifact_id": "artifact_old",
            "compare_baseline_manifest_path": "/tmp/manifest.json",
            "compare_baseline_as_of_date": "2026-06-05",
            "compare_baseline_source": "fallback_best_eligible",
            "optimization_summary_line": "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=run_old",
            "training_release_lane": "research_only",
            "scratch_challenger_parent_incumbent_artifact_id": "artifact_old",
            "scratch_challenger_parent_incumbent_run_id": "run_old",
        },
        reason="historical_fallback_incumbent_excluded_from_compare",
    )

    assert out["compare_baseline_run_id"] is None
    assert out["compare_baseline_artifact_id"] is None
    assert out["compare_baseline_manifest_path"] is None
    assert out["compare_baseline_as_of_date"] is None
    assert str(out.get("compare_baseline_source") or "") == "none"
    assert str(out.get("compare_baseline_excluded_reason") or "") == "historical_fallback_incumbent_excluded_from_compare"
    assert str(out.get("scratch_challenger_parent_incumbent_artifact_id") or "") == ""
    assert str(out.get("scratch_challenger_parent_incumbent_run_id") or "") == ""


def test_resolve_optimization_context_backfills_baseline_as_of_date_from_manifest_path(
    tmp_path: Path,
) -> None:
    baseline_manifest = tmp_path / "runtime_data" / "training_runs" / "rl_stable_old" / "manifest.json"
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_stable_old",
                "as_of_date": "2026-06-05",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    out = _resolve_optimization_context(
        meta={
            "compare_baseline_run_id": "rl_stable_old",
            "compare_baseline_manifest_path": str(baseline_manifest),
        },
        trader_type="stable",
        as_of_date="2026-06-16",
        incumbent_candidate=None,
        incumbent_source="none",
    )

    assert str(out.get("compare_baseline_run_id") or "") == "rl_stable_old"
    assert str(out.get("compare_baseline_as_of_date") or "") == "2026-06-05"
    assert str(out.get("compare_baseline_manifest_path") or "") == str(baseline_manifest)


def test_rl_training_runtime_excludes_fallback_incumbent_from_compare_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"opportunistic": symbols},
    )

    first = _run_training_runtime_job(
        trader_type="opportunistic",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=21,
    )
    assert first.get("success") is True
    first_manifest_path, first_manifest = _load_manifest_from_result(first)
    fallback_candidate = _build_fallback_incumbent_candidate(
        trader_type="opportunistic",
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path,
        as_of_date="2026-03-24",
    )
    _install_fallback_incumbent_candidate(monkeypatch, candidate=fallback_candidate)

    second = _run_training_runtime_job(
        trader_type="opportunistic",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=22,
        extra_metadata=_build_research_only_fallback_compare_metadata(),
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    compare_guard = (second_meta or {}).get("compare_incumbent_guard") if isinstance(second_meta, dict) else {}
    promotion_decision = (second_meta or {}).get("promotion_decision") if isinstance(second_meta, dict) else {}
    compare_metrics = ((second_manifest.get("metrics") or {}).get("compare") or {}) if isinstance(second_manifest, dict) else {}

    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "fallback_best_eligible"
    assert str((second_meta or {}).get("compare_baseline_source") or "") == "none"
    assert str((second_meta or {}).get("compare_baseline_artifact_id") or "") == ""
    assert bool((compare_guard or {}).get("excluded")) is True
    assert str((compare_guard or {}).get("reason") or "") == "historical_fallback_incumbent_excluded_from_compare"
    assert str((promotion_decision or {}).get("incumbent_artifact_id") or "") == ""
    assert str((promotion_decision or {}).get("challenger_artifact_id") or "") != ""
    assert compare_metrics.get("incumbent_candidate") is None


def test_resolve_incumbent_candidate_hydrates_registry_summary_from_manifest(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    run_dir = runtime_dir / "training_runs" / "incumbent_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "trader_type": "stable",
                "window_days": 730,
                "metadata": {
                    "observation_schema_lifecycle": "formal",
                    "compare_summary": {
                        "trader_type": "stable",
                        "profitability_after_fee": 0.46,
                        "trader_window_eval_summaries": {
                            "window_10d": {"profitability_after_fee": 0.05},
                            "window_20d": {"profitability_after_fee": 0.12},
                            "window_60d": {"profitability_after_fee": 0.18},
                        },
                        "trader_window_band_eval_summaries": {
                            "band_20d": {
                                "profitability_mean": 0.15,
                                "min_window_days": 18,
                                "max_window_days": 22,
                            }
                        },
                    },
                },
                "metrics": {
                    "compare": {
                        "promotion_decision": {
                            "compare_window": {
                                "window_days": 730,
                                "curriculum_window_plan": {"long_cycle_window_days": 730},
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _write_registry_incumbent_row(
        runtime_dir,
        trader_type="stable",
        artifact_id="incumbent_artifact",
        manifest_path=str(manifest_path.as_posix()),
        signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        summary={"profitability_after_fee": 0.46},
        compare_score=0.42,
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "registry"
    summary = _dict_payload(candidate.get("summary") if isinstance(candidate, dict) else {})
    assert isinstance(summary, dict)
    windows = _dict_payload(summary.get("trader_window_eval_summaries"))
    window_20d = _dict_payload(windows.get("window_20d"))
    assert float(window_20d.get("profitability_after_fee") or 0.0) == pytest.approx(0.12)
    bands = _dict_payload(summary.get("trader_window_band_eval_summaries"))
    band_20d = _dict_payload(bands.get("band_20d"))
    assert float(band_20d.get("profitability_after_fee") or 0.0) == pytest.approx(0.15)
    assert "fixed_window_profitability_after_fee_20d" not in summary
    assert float(summary.get("approx_window_profitability_after_fee_20d") or 0.0) == pytest.approx(0.15)


def test_resolve_incumbent_candidate_backfills_band_windows_from_raw_windows_only(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    run_dir = runtime_dir / "training_runs" / "incumbent_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "trader_type": "stable",
                "window_days": 365,
                "metadata": {
                    "observation_schema_lifecycle": "formal",
                    "compare_summary": {
                        "trader_type": "stable",
                        "profitability_after_fee": 0.24,
                        "trader_window_eval_summaries": {
                            "window_10d": {
                                "profitability_after_fee": 0.08,
                                "risk_adjusted_return_mean": 0.60,
                                "max_drawdown_mean": -0.05,
                                "win_rate_mean": 0.56,
                            },
                            "window_20d": {
                                "profitability_after_fee": 0.12,
                                "risk_adjusted_return_mean": 0.72,
                                "max_drawdown_mean": -0.08,
                                "win_rate_mean": 0.58,
                            },
                            "window_60d": {
                                "profitability_after_fee": 0.18,
                                "risk_adjusted_return_mean": 0.84,
                                "max_drawdown_mean": -0.11,
                                "win_rate_mean": 0.60,
                            },
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-20T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "incumbent_artifact",
                        "manifest_path": str(manifest_path.as_posix()),
                        "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                        "summary": {"profitability_after_fee": 0.24},
                        "compare_score": 0.42,
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    candidate, source = _resolve_incumbent_candidate(
        store=_fake_model_store(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "registry"
    summary = _dict_payload(candidate.get("summary") if isinstance(candidate, dict) else {})
    bands = _dict_payload(summary.get("trader_window_band_eval_summaries"))
    band_10d = _dict_payload(bands.get("band_10d"))
    band_20d = _dict_payload(bands.get("band_20d"))
    band_60d = _dict_payload(bands.get("band_60d"))
    assert float(band_10d.get("profitability_after_fee") or 0.0) == pytest.approx(0.08)
    assert float(band_20d.get("profitability_after_fee") or 0.0) == pytest.approx(0.12)
    assert float(band_60d.get("profitability_after_fee") or 0.0) == pytest.approx(0.18)
    assert str(band_20d.get("profitability_after_fee_source") or "") == "band_mean[20d]_manifest_backfill"


def test_resolve_forced_continue_candidate_reads_manifest_signature(tmp_path: Path) -> None:
    run_id = "rl_stable_forced_source"
    manifest_path = tmp_path / run_id / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "trader_type": "stable",
                "stages": {"artifact": {"artifact_id": "artifact_x"}},
                "metadata": {
                    "model_compatibility_signature": {
                        "trader_type": "stable",
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                        "feature_set_id": "abc",
                        "action_space_family": "continuous_target_position",
                    },
                    "compare_score": 1.23,
                },
                "metrics": {
                    "compare": {
                        "challenger_summary": {
                            "profitability_mean": 0.12,
                        }
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_x",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={
            "trader_type": "stable",
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "feature_set_id": "abc",
            "action_space_family": "continuous_target_position",
        },
    )

    assert source == "forced_continue_artifact"
    assert isinstance(candidate, dict)
    assert str(candidate.get("artifact_id") or "") == "artifact_x"
    assert str(candidate.get("run_id") or "") == run_id
    assert str(candidate.get("trader_type") or "") == "stable"
    assert _require_float(candidate.get("compare_score")) == pytest.approx(1.23)


@pytest.mark.parametrize(
    ("artifact_id", "run_id", "trader_type", "mirrored_artifact_id", "expected_reason"),
    [
        ("artifact_other", "rl_stable_forced_source", "stable", "", "forced_continue_artifact_id_mismatch"),
        ("artifact_x", "rl_stable_other", "stable", "", "forced_continue_run_id_mismatch"),
        ("artifact_x", "rl_stable_forced_source", "trend", "", "forced_continue_trader_mismatch"),
        ("artifact_x", "rl_stable_forced_source", "stable", "artifact_other", "forced_continue_artifact_id_mismatch"),
    ],
)
def test_resolve_forced_continue_candidate_rejects_manifest_identity_mismatch(
    tmp_path: Path,
    artifact_id: str,
    run_id: str,
    trader_type: str,
    mirrored_artifact_id: str,
    expected_reason: str,
) -> None:
    manifest_path = tmp_path / "rl_stable_forced_source" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    metadata: dict[str, object] = {
        "model_compatibility_signature": {
            "trader_type": "stable",
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        }
    }
    if mirrored_artifact_id:
        metadata["promotion_decision"] = {
            "challenger_artifact_id": mirrored_artifact_id,
        }
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "trader_type": trader_type,
                "stages": {"artifact": {"artifact_id": artifact_id}},
                "metadata": metadata,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_x",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={
            "trader_type": "stable",
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        },
    )

    assert candidate is None
    assert source == expected_reason


def test_resolve_forced_continue_candidate_rejects_missing_pit_union_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "model_compatibility_signature": {
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                        "active_symbol_permutation_policy": "selector_daily_held_first_v1",
                    }
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_y",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
            "active_symbol_permutation_policy": "selector_daily_held_first_v1",
            "stage2_candidate_scope_semantics": "pit_daily_union_v1",
        },
    )

    assert candidate is None
    assert source == "forced_continue_incompatible"

    meta2: dict[str, object] = {
        "algo_overrides": {
            "gamma": 0.995,
            "ent_coef": 0.01,
            "learning_rate": 0.0002,
            "gae_lambda": 0.92,
            "vf_coef": 0.7,
            "max_grad_norm": 0.8,
            "clip_range": 0.15,
            "n_epochs": 8,
            "n_steps": 1024,
            "batch_size": 128,
        }
    }
    _algo_cls2, algo_cfg2 = _select_algo(
        "stable",
        meta=meta2,
    )
    assert abs(_require_float(algo_cfg2["gamma"]) - 0.995) < 1e-9
    assert abs(_require_float(algo_cfg2["ent_coef"]) - 0.01) < 1e-9
    assert abs(_require_float(algo_cfg2["learning_rate"]) - 0.0002) < 1e-12
    assert abs(_require_float(algo_cfg2["gae_lambda"]) - 0.92) < 1e-9
    assert abs(_require_float(algo_cfg2["vf_coef"]) - 0.7) < 1e-9
    assert abs(_require_float(algo_cfg2["max_grad_norm"]) - 0.8) < 1e-9
    assert abs(_require_float(algo_cfg2["clip_range"]) - 0.15) < 1e-9
    assert _require_int(algo_cfg2["n_epochs"]) == 8
    assert _require_int(algo_cfg2["n_steps"]) == 1024
    assert _require_int(algo_cfg2["batch_size"]) == 128
    contract2 = _dict_payload(meta2.get("algo_override_contract"))
    assert str(contract2.get("status") or "") == "all_accepted"
    accepted_keys2 = contract2.get("accepted_keys")
    assert isinstance(accepted_keys2, list)
    assert "clip_range" in accepted_keys2
    assert "n_epochs" in accepted_keys2

    meta3: dict[str, object] = {
        "algo_overrides": {
            "gamma": 1.2,
            "ent_coef": -0.1,
            "learning_rate": 0.0,
            "gae_lambda": 1.5,
            "vf_coef": -1,
            "max_grad_norm": 0.0,
            "clip_range": 2.0,
            "n_epochs": 0,
            "n_steps": 1,
            "batch_size": 2,
            "policy_kwargs": {"net_arch": [64, 64]},
        }
    }
    _algo_cls3, algo_cfg3 = _select_algo(
        "stable",
        meta=meta3,
    )
    assert abs(_require_float(algo_cfg3["gamma"]) - 0.99) < 1e-9
    assert abs(_require_float(algo_cfg3["ent_coef"]) - 0.005) < 1e-9
    assert "learning_rate" not in algo_cfg3
    assert "gae_lambda" not in algo_cfg3
    assert "vf_coef" not in algo_cfg3
    assert "max_grad_norm" not in algo_cfg3
    assert "clip_range" not in algo_cfg3
    assert "n_epochs" not in algo_cfg3
    assert "n_steps" not in algo_cfg3
    assert "batch_size" not in algo_cfg3
    contract3 = _dict_payload(meta3.get("algo_override_contract"))
    assert str(contract3.get("status") or "") == "all_rejected"
    rejected_overrides3 = _dict_payload(contract3.get("rejected_overrides"))
    policy_kwargs_rejection = _dict_payload(rejected_overrides3.get("policy_kwargs"))
    assert "policy_kwargs" in rejected_overrides3
    assert str(policy_kwargs_rejection.get("reason") or "") == "not_in_formal_allowlist"

    meta4: dict[str, object] = {"algo_overrides": {"clip_range": 0.1, "n_steps": 64, "learning_rate": 0.0003}}
    algo_cls4, algo_cfg4 = _select_algo(
        "opportunistic",
        meta=meta4,
    )
    assert algo_cls4.__name__ == "PPO"
    assert abs(_require_float(algo_cfg4["clip_range"]) - 0.1) < 1e-9
    assert _require_int(algo_cfg4["n_steps"]) == 64
    assert abs(_require_float(algo_cfg4["learning_rate"]) - 0.0003) < 1e-12
    contract4 = _dict_payload(meta4.get("algo_override_contract"))
    assert str(contract4.get("status") or "") == "all_accepted"
    accepted_keys4 = contract4.get("accepted_keys")
    assert isinstance(accepted_keys4, list)
    assert "clip_range" in accepted_keys4

    meta5: dict[str, object] = {"algo_family_override": "ppo"}
    algo_cls5, algo_cfg5 = _select_algo(
        "opportunistic",
        meta=meta5,
    )
    assert algo_cls5.__name__ == "PPO"
    assert abs(_require_float(algo_cfg5["gamma"]) - 0.99) < 1e-9
    assert abs(_require_float(algo_cfg5["ent_coef"]) - 0.02) < 1e-9
    assert str(meta5.get("algo_family_effective") or "") == "ppo"


def test_resolve_forced_continue_candidate_rejects_self_reported_signature_without_manifest() -> None:
    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_without_contract",
            "force_continue_signature": {"reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4"},
        },
        required_signature={"reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4"},
    )

    assert candidate is None
    assert source == "forced_continue_manifest_missing"


def test_resolve_forced_continue_candidate_rejects_manifest_without_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text('{"metadata":{}}\n', encoding="utf-8")

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_without_contract",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={"reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4"},
    )

    assert candidate is None
    assert source == "forced_continue_signature_missing"


def test_resolve_forced_continue_candidate_uses_manifest_signature_over_requested_override(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        '{"metadata":{"model_compatibility_signature":{"reward_contract_version":"legacy_future_shaping_v1"}}}\n',
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "legacy_future_shaping_artifact",
            "force_continue_manifest_path": str(manifest_path),
            "force_continue_signature": {"reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4"},
        },
        required_signature={"reward_contract_version": "causal_daily_mtm_net_fee_cash_accounted_v4"},
    )

    assert candidate is None
    assert source == "forced_continue_incompatible"


def test_rl_training_runtime_defaults_universe_to_stock_pool_and_restricts_candidates(
    tmp_path: Path,
    monkeypatch,
) -> None:
    all_symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    data_root, runtime_dir, _symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=all_symbols,
        candidate_symbols_by_trader={"stable": ["000002.SZ", "000003.SZ"]},
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: ["000001.SZ", "000002.SZ"],
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: ["000001.SZ", "000002.SZ"],
    )

    metadata = _build_training_runtime_metadata(
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=all_symbols,
        stage1_timesteps=32,
        stage2_timesteps=16,
        seed=123,
        extra_metadata={
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
        },
    )
    metadata.pop("universe_symbols", None)

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=metadata,
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = _dict_payload(manifest.get("selection") if isinstance(manifest, dict) else {})
    meta = _dict_payload(manifest.get("metadata") if isinstance(manifest, dict) else {})
    filters = _dict_payload(meta.get("selection_pool_filters"))

    assert selection.get("universe_source") == "stock_pool_manager"
    assert int(selection.get("universe_symbol_count") or 0) == 2
    assert set(selection.get("broad_symbols") or []) <= {"000001.SZ", "000002.SZ"}
    assert set(selection.get("fine_symbols") or []) <= {"000001.SZ", "000002.SZ"}
    candidate_formal_filter = _dict_payload(filters.get("candidate_formal_stock_pool"))
    assert int(candidate_formal_filter.get("removed_count") or 0) == 1


def test_rl_training_runtime_fails_when_fine_candidate_pool_empty(
    tmp_path: Path,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": []},
    )
    with pytest.raises(RuntimeError, match="candidate_pool_missing_or_empty"):
        run_scheduled_trader_rl_training_job(
            trader_type="stable",
            window_days=90,
            trigger_source="test",
            extra_metadata=_build_training_runtime_metadata(
                runtime_dir=runtime_dir,
                data_root=data_root,
                universe_symbols=symbols,
                seed=123,
                extra_metadata={
                    "max_broad_symbols": 2,
                    "max_fine_symbols": 2,
                },
            ),
        )


def test_rl_training_runtime_reuse_artifact_requires_fine_symbols(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(tmp_path)
    monkeypatch.chdir(tmp_path)
    selection_path = runtime_dir / "training_runs" / "seed_run" / "selection_artifact.json"
    selection_path.parent.mkdir(parents=True, exist_ok=True)
    selection_path.write_text(
        json.dumps(
            {
                "trader_type": "stable",
                "broad_symbols": symbols,
                "broad_train_symbols": symbols,
                "holdout_symbols": [],
                "fine_symbols": [],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    frame = pd.DataFrame(
        {
            "open": [10.0] * 30,
            "high": [10.0] * 30,
            "low": [10.0] * 30,
            "close": [10.0] * 30,
            "volume": [1000.0] * 30,
        },
        index=pd.date_range("2025-01-01", periods=30, freq="D"),
    )

    def _fake_load_fixed_symbols_with_data(**kwargs):  # noqa: ANN001
        syms = [str(s) for s in list(kwargs.get("symbols") or []) if str(s)]
        return syms, {sym: frame.copy() for sym in syms}, {"pool_size": len(syms), "loaded": len(syms)}

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_fixed_symbols_with_data",
        _fake_load_fixed_symbols_with_data,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )

    with pytest.raises(RuntimeError, match="selection_artifact_missing_fine_symbols"):
        run_scheduled_trader_rl_training_job(
            trader_type="stable",
            window_days=90,
            trigger_source="test",
            extra_metadata=_build_training_runtime_metadata(
                runtime_dir=runtime_dir,
                data_root=data_root,
                universe_symbols=symbols,
                seed=124,
                extra_metadata={
                    "selection_artifact_path": str(selection_path),
                    "max_broad_symbols": 2,
                    "max_fine_symbols": 2,
                },
            ),
        )


def test_rl_training_runtime_can_reuse_selection_artifact_for_pure_seed_compare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )

    res_a = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            stage1_timesteps=64,
            stage2_timesteps=32,
            eval_episodes=2,
            seed=123,
        ),
    )
    assert res_a.get("success") is True
    manifest_a = json.loads(Path(str(res_a.get("manifest_path"))).read_text(encoding="utf-8"))
    run_id_a = str(manifest_a.get("run_id"))
    selection_a = manifest_a.get("selection") if isinstance(manifest_a.get("selection"), dict) else {}
    meta_a = manifest_a.get("metadata") if isinstance(manifest_a.get("metadata"), dict) else {}
    selection_artifact_a = Path(str(meta_a.get("selection_artifact_path") or ""))
    assert selection_artifact_a.exists()

    res_b = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            stage1_timesteps=64,
            stage2_timesteps=32,
            eval_episodes=2,
            seed=7,
            extra_metadata={
                "optimization_lane": "algo_tune",
                "selection_reuse_run_id": run_id_a,
                "selection_reuse_required": True,
                "compare_baseline_run_id": run_id_a,
            },
        ),
    )
    assert res_b.get("success") is True
    manifest_b = json.loads(Path(str(res_b.get("manifest_path"))).read_text(encoding="utf-8"))
    selection_b = manifest_b.get("selection") if isinstance(manifest_b.get("selection"), dict) else {}
    meta_b = manifest_b.get("metadata") if isinstance(manifest_b.get("metadata"), dict) else {}
    metrics_b = _dict_payload(manifest_b.get("metrics") if isinstance(manifest_b, dict) else {})
    compare_b = _dict_payload(metrics_b.get("compare"))
    optimization_context_b = _dict_payload(compare_b.get("optimization_context"))

    assert selection_a.get("broad_symbols_hash") == selection_b.get("broad_symbols_hash")
    assert selection_a.get("fine_symbols_hash") == selection_b.get("fine_symbols_hash")
    assert selection_b.get("selection_mode") == "reused_artifact"
    assert selection_b.get("selection_reuse_run_id") == run_id_a
    selection_control_b = _dict_payload(meta_b.get("selection_control"))
    assert selection_control_b.get("mode") == "reused_artifact"
    assert str(meta_b.get("selection_reuse_run_id") or "") == run_id_a
    assert bool(meta_b.get("selection_reuse_required")) is True
    assert "选股池=复用" in str(meta_b.get("selection_reuse_summary_line") or "")
    assert str(meta_b.get("selection_reuse_summary_line") or "").endswith(
        f"run_id={run_id_a}"
    )
    assert str(meta_b.get("compare_baseline_run_id") or "") == run_id_a
    assert str(meta_b.get("compare_baseline_source") or "") == "selection_reuse_control"
    assert str(meta_b.get("compare_baseline_manifest_path") or "").endswith(f"runtime_data/training_runs/{run_id_a}/manifest.json")
    assert str(meta_b.get("compare_baseline_as_of_date") or "") == "2026-04-18"
    assert str(optimization_context_b.get("selection_reuse_run_id") or "") == run_id_a
    assert bool(optimization_context_b.get("selection_reuse_required")) is True
    assert str(optimization_context_b.get("compare_baseline_manifest_path") or "").endswith(f"runtime_data/training_runs/{run_id_a}/manifest.json")
    assert str(optimization_context_b.get("compare_baseline_as_of_date") or "") == "2026-04-18"

    res_c = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            stage1_timesteps=24,
            stage2_timesteps=12,
            eval_episodes=1,
            seed=123,
            extra_metadata={
                "research_algorithm_seed": 7,
                "training_release_lane": "research_only",
                "registry_write_enabled": False,
                "disable_incumbent_continue": True,
                "repeat_total": 1,
                "selection_reuse_run_id": run_id_a,
                "selection_reuse_required": True,
                "active_symbol_permutation_policy": "episode_static_v1",
            },
        ),
    )
    assert res_c.get("success") is True
    manifest_c = json.loads(Path(str(res_c.get("manifest_path"))).read_text(encoding="utf-8"))
    meta_c = _dict_payload(manifest_c.get("metadata"))
    seed_contract = _dict_payload(meta_c.get("training_seed_contract"))
    data_identity_a = _dict_payload(meta_a.get("prepared_training_data_identity"))
    data_identity_c = _dict_payload(meta_c.get("prepared_training_data_identity"))
    restoration = _dict_payload(meta_c.get("training_environment_seed_restoration"))
    signature_c = _dict_payload(meta_c.get("model_compatibility_signature"))

    assert seed_contract["canonical_run_seed"] == 123
    assert seed_contract["algorithm_seed"] == 7
    assert seed_contract["stage1_environment_seed"] == 123
    assert seed_contract["stage2_environment_seed"] == 130
    assert seed_contract["algorithm_seed_decoupled"] is True
    assert seed_contract["promotion_eligible"] is False
    assert str(seed_contract.get("selection_source_sha256") or "")
    assert data_identity_c == data_identity_a
    assert _dict_payload(restoration.get("stage1"))["seed"] == 123
    assert _dict_payload(restoration.get("stage2"))["seed"] == 130
    assert "seed" not in signature_c
    assert "algorithm_seed" not in signature_c


@pytest.mark.parametrize("scenario", ["same", "changed", "missing", "research", "risk_source_changed", "risk_prior_missing", "risk_prior_bad_hash", "policy_source_changed", "policy_prior_missing", "policy_prior_bad_hash", "execution_source_changed", "execution_prior_missing", "execution_prior_bad_hash", "price_same", "price_prior_legacy", "market_env_source_changed"])
def test_repeat_prepared_data_identity_is_checked_before_model_initialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pytestconfig: pytest.Config, scenario: str,
) -> None:
    import zservices.training.rl_training_runtime as runtime
    from strategies.risk.risk_manager import RiskManager
    from zservices.market_env import daily_facts_runtime
    from zservices.trading import trading_policy_service as policy
    from zservices.training import rl_training_runtime_market_env
    from zservices.training.rl_training_runtime_schedule import (
        build_training_repeat_plan,
        build_training_selection_identity,
    )
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_bound_market_env_identity

    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    # The shared loader stub returns no symbols. A repeat must revalidate
    # the frozen selection against this fixture's formal stock pool.
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )
    if scenario.startswith(("risk_", "policy_", "execution_", "price_")):
        _install_fast_training_stub(monkeypatch)
    if scenario.startswith("execution_"):
        from share.utils import tradability_snapshot_loaders as loaders

        raw_root = data_root.parent.parent
        monkeypatch.setattr(loaders, "_resolve_raw_root", lambda: str(raw_root))
        frame = pd.read_csv(data_root / f"{symbols[0]}_daily.csv")
        day = pd.Timestamp(str(frame["date"].iloc[-1])).strftime("%Y%m%d")
        suspend_path = raw_root / "stock" / "suspend" / "daily" / f"{day}_suspend.csv"
        suspend_path.parent.mkdir(parents=True)
        suspend_path.write_text("symbol,date,suspend_timing\n", encoding="utf-8")
    if scenario.startswith("risk_"):
        risk_path = tmp_path / "risk.json"
        risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.3}}))
        monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", risk_path)
    if scenario.startswith("policy_"):
        policy_config_path = pytestconfig.rootpath / policy.SSOT_POLICY_CONFIG_PATH
        policy_source = json.loads(policy_config_path.read_text(encoding="utf-8"))
        monkeypatch.chdir(tmp_path)
        policy_source["stop_loss_policy"]["enabled"] = True
        policy_path = tmp_path / "policy.json"
        policy_path.write_text(json.dumps(policy_source), encoding="utf-8")
        monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", policy_path)
    first, first_path, first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
        universe_symbols=symbols, seed=123, include_manifest_path=True,
    )
    first_bytes = first_path.read_bytes()
    registry_bytes = registry_path.read_bytes()
    first_meta = _manifest_metadata(first_manifest)
    # This test exercises prepared training data after the paired request's
    # input check. Use the fixture facts and explicitly bind a four-seat group.
    disabled_manifest = tmp_path / "disabled_market_env.json"
    disabled_manifest.write_text(json.dumps({"metadata": {"observation_contract": {
        "feature_count": 1, "enable_market_env_features": False,
    }}}), encoding="utf-8")
    frozen_registry = tmp_path / "frozen_incumbent_registry.json"
    frozen_registry.write_text(json.dumps({"incumbents": {
        seat: (
            _load_incumbent_registry_row(registry_path, "stable") if seat == "stable"
            else {"manifest_path": str(disabled_manifest)}
        )
        for seat in ("stable", "trend", "opportunistic", "explorer")
    }}), encoding="utf-8")
    monkeypatch.setattr(
        daily_facts_runtime, "resolve_market_env_model_context",
        lambda version: {
            **rl_training_runtime_market_env.resolve_market_env_model_context(version),
            "model_created_at": "2023-01-01T00:00:00Z",
        },
    )
    # Freeze a recent window from the fixture calendar so the real seed-2
    # preflight can reach the prepared input identity under test.
    cutoff = first_manifest["as_of_date"]
    end = "2025-08-08"
    days = eval_flow_helpers._resolve_formal_reference_trading_days(as_of_date=end, horizon_days=25)
    replay_days = eval_flow_helpers._resolve_formal_reference_replay_trading_days(evaluation_trading_days=days)
    assert len(replay_days) == 26
    facts = eval_flow_helpers._build_recent_fair25d_scope_facts(
        metadata={
            "as_of_date": cutoff,
            "recent_fair25d_preflight": {"status": "success"},
            "recent_latest_complete_trade_date": end,
        },
        evaluation_window_start=days[0],
        evaluation_end_date=end,
        selection_policy="pre_registered_single_candidate",
    )
    sector_calibration = {
        lane: {"stable": {"status": "unused"}} for lane in ("challenger", "incumbent")
    }
    market_env = build_replay_bound_market_env_identity(
        registry_path=str(frozen_registry),
        trader_types=("stable", "trend", "opportunistic", "explorer"),
        plan_dates=replay_days,
    )
    bound_market_env = {lane: market_env for lane in ("challenger", "incumbent")}
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(json.dumps({
        "evaluation_trading_days": days,
        "replay_trading_days": replay_days,
        "replay_preroll_date": replay_days[0],
        "evaluation_end_date": end,
        "training_as_of_date": cutoff,
        "sector_calibration": sector_calibration,
        "bound_market_env": bound_market_env,
        "promotion_metric_scope_facts": facts,
    }), encoding="utf-8")
    compare = eval_flow_helpers._persist_policy_raw_compare_result(
        request_path=request_path,
        outcome={
            "status": "ready",
            "compare_window_start": days[0],
            "compare_window_end": end,
            "promotion_metric_scope": "recent_fair25d",
            "sector_calibration": sector_calibration,
            "bound_market_env": bound_market_env,
            "promotion_metric_scope_facts": facts,
        },
    )
    prior = {"identity": {
        "incumbent_artifact_id": _load_incumbent_registry_row(registry_path, "stable")["artifact_id"],
        "selection_identity": build_training_selection_identity(meta=first_meta),
    }}
    prior = json.loads(json.dumps(prior, allow_nan=False))
    prior["policy_raw_compare"] = compare
    if scenario == "price_prior_legacy":
        prior["identity"]["selection_identity"]["prepared_training_data_identity"].pop("training_step_timing_semantics", None)
    if scenario == "market_env_source_changed":
        monkeypatch.setattr(runtime, "_resolve_active_market_env_version_id", lambda **_kwargs: "newer_pit_version")
    if scenario == "execution_source_changed":
        suspend_path.write_text(f"symbol,date,suspend_timing\n{symbols[0]},{day},\n", encoding="utf-8")
    elif scenario == "execution_prior_missing":
        prior["identity"]["selection_identity"]["prepared_training_data_identity"].pop("execution_facts")
    elif scenario == "execution_prior_bad_hash":
        prior["identity"]["selection_identity"]["prepared_training_data_identity"]["execution_facts"]["sha256"] = "bad-hash"
    if scenario.startswith("policy_"):
        policy_source["stop_loss_policy"]["enabled"] = False
        policy_path.write_text(json.dumps(policy_source), encoding="utf-8")
        if scenario == "policy_prior_missing":
            prior["identity"]["selection_identity"].pop("training_policy_config_snapshot")
        elif scenario == "policy_prior_bad_hash":
            prior["identity"]["selection_identity"]["training_policy_config_snapshot"]["config_sha256"] = "0" * 64
    if scenario.startswith("risk_"):
        risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.1}}))
        if scenario == "risk_prior_missing":
            prior["identity"]["selection_identity"].pop("training_risk_config_snapshot")
        elif scenario == "risk_prior_bad_hash":
            prior["identity"]["selection_identity"]["training_risk_config_snapshot"]["config_sha256"] = "0" * 64
    metadata = {
        "registry_write_enabled": False, "disable_incumbent_continue": True,
        "frozen_incumbent_registry_path": str(frozen_registry),
        "repeat_runs": 2, "relative_cross_seed_prior": prior,
        "selection_reuse_run_id": str(first["run_id"]), "selection_reuse_required": True,
        "active_symbol_permutation_policy": "episode_static_v1",
    }
    if scenario == "research":
        metadata["training_release_lane"] = "research_only"
    plan = build_training_repeat_plan(
        trader_type="stable", mode="formal", base_seed=123,
        metadata=metadata, repeat_group_id="prepared-data-fixture",
    )
    second_meta = dict(plan[1]["extra_metadata"])
    second_meta["registry_write_enabled"] = False
    if scenario == "missing":
        second_meta["relative_cross_seed_prior"] = {
            "identity": {"incumbent_artifact_id": prior["identity"]["incumbent_artifact_id"]},
            "policy_raw_compare": compare,
        }
    elif scenario == "research":
        second_meta["relative_cross_seed_prior"] = {}
    elif scenario == "changed":
        for symbol in symbols:
            path = data_root / f"{symbol}_daily.csv"
            frame = pd.read_csv(path)
            frame.loc[frame.index[-1], "close"] += 0.01
            frame.to_csv(path, index=False)
    algo_calls = []
    original_select = runtime._select_algo

    def select_algo(*args, **kwargs):
        algo_calls.append(True)
        return original_select(*args, **kwargs)

    monkeypatch.setattr(runtime, "_select_algo", select_algo)
    env_risk_configs = []
    env_policy_configs = []
    original_instantiate = runtime._instantiate_training_env_from_factory_config

    def instantiate(config):
        override = config["kwargs"].get("risk_config_override")
        if override is not None:
            env_risk_configs.append(dict(override))
        policy_override = config["kwargs"].get("policy_config_override")
        if policy_override is not None:
            env_policy_configs.append(dict(policy_override))
        return original_instantiate(config)

    monkeypatch.setattr(runtime, "_instantiate_training_env_from_factory_config", instantiate)
    for _attempt in range(2 if scenario in {"changed", "missing", "risk_prior_missing", "risk_prior_bad_hash", "policy_prior_missing", "policy_prior_bad_hash", "execution_source_changed", "execution_prior_missing", "execution_prior_bad_hash"} else 1):
        result = _run_training_runtime_job(
            trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
            universe_symbols=symbols, seed=int(plan[1]["seed"]), extra_metadata=second_meta,
        )
        _, manifest = _load_manifest_from_result(result)
        actual_meta = _manifest_metadata(manifest)
        actual_digest = actual_meta["prepared_training_data_identity"]
        compact = actual_meta["training_seed_contract"]["effective_data_digest"]
        assert actual_meta["training_seed_contract"]["execution_facts"] == actual_digest["execution_facts"]
        for stage in ("stage1_broad", "stage2_fine"):
            assert compact[stage] == {
                key: actual_digest[stage][key]
                for key in ("contract_version", "sha256", "symbol_count", "row_count", "column_count_min", "column_count_max")
            }
        if scenario.startswith("execution_"):
            reason = ("formal_repeat_prepared_data_identity_mismatch" if scenario == "execution_source_changed"
                      else "training_tradability_identity_missing_or_invalid")
            assert result["success"] is False
            assert manifest["status"] == "failed"
            assert manifest["error"] == reason
            assert not algo_calls
            assert not env_risk_configs
            if scenario == "execution_source_changed":
                assert actual_digest["stage1_broad"] == first_meta["prepared_training_data_identity"]["stage1_broad"]
                assert actual_digest["stage2_fine"] == first_meta["prepared_training_data_identity"]["stage2_fine"]
                assert actual_digest["execution_facts"] != first_meta["prepared_training_data_identity"]["execution_facts"]
        elif scenario in {"policy_prior_missing", "policy_prior_bad_hash"}:
            assert result["success"] is False
            assert manifest["status"] == "failed"
            assert manifest["error"] == "formal_repeat_training_policy_snapshot_invalid:prior"
            assert not env_risk_configs
            assert not env_policy_configs
            # Algorithm class selection precedes the flow; environment and
            # model construction must still be prevented by the bad snapshot.
        elif scenario in {"risk_prior_missing", "risk_prior_bad_hash"}:
            assert result["success"] is False
            assert manifest["error"] == "formal_repeat_training_risk_snapshot_invalid:prior"
            assert not env_risk_configs
        elif scenario in {"changed", "missing", "price_prior_legacy"}:
            reason = (
                "formal_repeat_prepared_data_identity_mismatch" if scenario in {"changed", "price_prior_legacy"}
                else "formal_repeat_prepared_data_identity_missing_or_invalid:prior"
            )
            assert result["success"] is False
            assert reason in result["error"]
            assert manifest["status"] == "failed"
            assert manifest["error"] == reason
            assert not algo_calls
            if scenario == "changed":
                assert actual_digest != first_meta["prepared_training_data_identity"]
        else:
            assert result["success"] is True
            assert manifest["status"] == "completed"
            assert algo_calls
            assert actual_digest == first_meta["prepared_training_data_identity"]
            if scenario == "market_env_source_changed":
                assert actual_meta["market_env_model_version_id"] == first_meta["market_env_model_version_id"]
                assert actual_meta["market_env_model_version_binding_source"] == "formal_repeat_prior"
            if scenario == "risk_source_changed":
                assert actual_meta["training_risk_config_snapshot"]["config"] == first_meta["training_risk_config_snapshot"]["config"]
                assert len(env_risk_configs) >= 3
                assert all(config["max_position_size"] == 0.3 for config in env_risk_configs)
                assert RiskManager().config["max_position_size"] == 0.1
            if scenario == "policy_source_changed":
                assert actual_meta["training_policy_config_snapshot"]["config"] == first_meta["training_policy_config_snapshot"]["config"]
                assert len(env_policy_configs) >= 3
                assert all(config["stop_loss_policy"]["enabled"] is True for config in env_policy_configs)
                current_policy, _ = policy.load_policy_config_snapshot()
                assert current_policy["stop_loss_policy"]["enabled"] is False
        assert first_path.read_bytes() == first_bytes
        assert registry_path.read_bytes() == registry_bytes

    if scenario == "market_env_source_changed":
        algo_calls.clear()
        conflict = _run_training_runtime_job(
            trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
            universe_symbols=symbols, seed=int(plan[1]["seed"]),
            extra_metadata={**second_meta, "market_env_model_version_id": "newer_pit_version"},
        )
        assert conflict["success"] is False
        assert conflict["error"] == "formal_repeat_training_market_env_version_mismatch"
        assert not algo_calls
        assert first_path.read_bytes() == first_bytes
        assert registry_path.read_bytes() == registry_bytes


@pytest.mark.parametrize("outcome", ["success", "error", "interrupt", "ordinary_lane"])
def test_training_runtime_holds_existing_snapshot_lease_and_releases_on_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str,
) -> None:
    import zservices.data.trad_data_snapshot_runtime as snapshot_runtime
    import zservices.sector.sector_feature_provider as sector_features
    import zservices.training.rl_training_runtime as runtime
    from zservices.training.rl_training_runtime_training_setup_helpers import hold_training_snapshot_read_lease

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "scheduler" if outcome == "ordinary_lane" else "research_iofast")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(tmp_path / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", tmp_path / "readers")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_STATUS_LAST_PATH", tmp_path / "status.json")
    # A ready host with an unpublished snapshot reaches the reader lease check.
    monkeypatch.setattr(
        snapshot_runtime, "build_snapshot_status",
        lambda **_kwargs: {"host_ready": True, "snapshot_ready": False, "status": "stale"},
    )
    refresh_calls = []

    def refresh(**_kwargs):
        refresh_calls.append(True)
        return {"status": "isolated_refresh_allowed"}

    monkeypatch.setattr(snapshot_runtime, "refresh_unified_snapshot", refresh)
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path, candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    monkeypatch.chdir(tmp_path)
    calibration_path = runtime_dir / "sector_env_model_last.json"
    calibration_path.write_text(json.dumps({
        "model_version_id": "isolated_before_run",
        "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
    }), encoding="utf-8")
    initial_calibration = sector_features.load_sector_env_calibration_snapshot()
    assert initial_calibration["ready"] is True
    replacement = {
        "model_version_id": "isolated_during_run",
        "calibration": {"heat_strength_high": 0.8, "heat_strength_low": -0.4},
    }
    original_setup = runtime._helper_build_training_setup_context
    original_select = runtime._select_algo
    original_eval = runtime._helper_run_post_training_eval_flow_from_runtime_context
    observed_stages = []

    def check_refresh(stage):
        observed_stages.append(stage)
        assert sector_features.load_sector_env_calibration_snapshot() == initial_calibration
        if stage == "data_preparation":
            calibration_path.write_text(json.dumps(replacement), encoding="utf-8")
        assert sector_features.load_sector_env_calibration_snapshot() == initial_calibration
        readers = snapshot_runtime._active_snapshot_reader_locks()
        assert bool(readers) is (outcome != "ordinary_lane")
        result = snapshot_runtime.ensure_snapshot_ready(
            required_end_date="2026-04-18", refresh_reason="isolated_training_race",
            host_root=tmp_path / "host", snapshot_root=tmp_path / "snapshot", force_refresh=True,
        )
        assert result["status"] == ("isolated_refresh_allowed" if outcome == "ordinary_lane" else "snapshot_in_use")
        with hold_training_snapshot_read_lease():
            assert sector_features.load_sector_env_calibration_snapshot() == initial_calibration
            expected_readers = 0 if outcome == "ordinary_lane" else 2
            assert len(snapshot_runtime._active_snapshot_reader_locks()) == expected_readers
        assert sector_features.load_sector_env_calibration_snapshot() == initial_calibration
        assert len(snapshot_runtime._active_snapshot_reader_locks()) == len(readers)

    def setup(**kwargs):
        check_refresh("data_preparation")
        return original_setup(**kwargs)

    def select(*args, **kwargs):
        check_refresh("before_model")
        if outcome == "error":
            raise ValueError("isolated_model_init_failure")
        if outcome == "interrupt":
            raise KeyboardInterrupt
        return original_select(*args, **kwargs)

    def evaluate(**kwargs):
        check_refresh("evaluation")
        return original_eval(**kwargs)

    monkeypatch.setattr(runtime, "_helper_build_training_setup_context", setup)
    monkeypatch.setattr(runtime, "_select_algo", select)
    monkeypatch.setattr(runtime, "_helper_run_post_training_eval_flow_from_runtime_context", evaluate)
    if outcome == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            _run_training_runtime_job(
                trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
                universe_symbols=symbols, extra_metadata={"registry_write_enabled": False},
            )
    else:
        result = _run_training_runtime_job(
            trader_type="stable", runtime_dir=runtime_dir, data_root=data_root,
            universe_symbols=symbols, extra_metadata={"registry_write_enabled": False},
        )
        assert result["success"] is (outcome != "error")
        _, manifest = _load_manifest_from_result(result)
        assert manifest["status"] == ("failed" if outcome == "error" else "completed")
    assert observed_stages == (
        ["data_preparation", "before_model"] if outcome in {"error", "interrupt"}
        else ["data_preparation", "before_model", "evaluation"]
    )
    assert not snapshot_runtime._active_snapshot_reader_locks()
    after_calibration = sector_features.load_sector_env_calibration_snapshot()
    assert after_calibration["model_version_id"] == replacement["model_version_id"]
    assert after_calibration["calibration"] == replacement["calibration"]
    assert not (runtime_dir / "trader_rl_incumbent_registry.json").exists()
    refresh_calls.clear()
    after = snapshot_runtime.ensure_snapshot_ready(
        required_end_date="2026-04-18", refresh_reason="isolated_after_training",
        host_root=tmp_path / "host", snapshot_root=tmp_path / "snapshot", force_refresh=True,
    )
    assert after["status"] == "isolated_refresh_allowed"
    assert refresh_calls == [True]


def test_training_snapshot_refresh_barrier_failure_does_not_start_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from functools import partial

    import zservices.data.trad_data_snapshot_runtime as snapshot_runtime
    import zservices.training.rl_training_runtime_training_setup_helpers as setup_helpers

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(tmp_path / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", tmp_path / "readers")
    monkeypatch.setattr(setup_helpers, "hold_unified_snapshot_read_lease", partial(
        snapshot_runtime.hold_unified_snapshot_read_lease, wait_timeout_seconds=1, wait_poll_seconds=0.2,
    ))
    barrier = snapshot_runtime.try_acquire_process_lock(path=snapshot_runtime.SNAPSHOT_REFRESH_LOCK_PATH)
    assert barrier is not None
    runtime_dir = tmp_path / "runtime_data"
    try:
        for _attempt in range(2):
            with pytest.raises(RuntimeError, match="snapshot_refresh_busy_before_reader_start"):
                run_scheduled_trader_rl_training_job(
                    trader_type="unsupported", extra_metadata={"runtime_dir": str(runtime_dir)},
                )
            assert not runtime_dir.exists()
            assert not snapshot_runtime._active_snapshot_reader_locks()
    finally:
        barrier.release()
    with pytest.raises(ValueError, match="unsupported_formal_trader_type"):
        run_scheduled_trader_rl_training_job(
            trader_type="unsupported", extra_metadata={"runtime_dir": str(runtime_dir)},
        )
    assert not snapshot_runtime._active_snapshot_reader_locks()


def test_research_algorithm_seed_rejects_formal_release_lane(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="research_algorithm_seed_requires_research_only"):
        run_scheduled_trader_rl_training_job(
            trader_type="trend",
            window_days=90,
            trigger_source="test",
            extra_metadata={
                "runtime_dir": str(tmp_path / "runtime_data"),
                "data_root": str(tmp_path / "data"),
                "as_of_date": "2026-08-19",
                "seed": 42,
                "research_algorithm_seed": 43,
                "training_release_lane": "formal_challenger",
                "registry_write_enabled": False,
                "disable_incumbent_continue": True,
                "repeat_total": 1,
                "selection_reuse_required": True,
                "selection_artifact_path": str(tmp_path / "selection.json"),
            },
        )


def test_rl_training_runtime_applies_all_stage_holdout_to_training_and_artifacts(
    tmp_path: Path,
) -> None:
    symbols = [f"0000{index:02d}.SZ" for index in range(1, 11)]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )

    result = run_scheduled_trader_rl_training_job(
        trader_type="trend",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            stage1_timesteps=64,
            stage2_timesteps=32,
            eval_episodes=2,
            seed=123,
            extra_metadata={
                "training_symbol_holdout_scope": "all_training_stages_v1",
                "active_symbol_permutation_policy": "episode_static_v1",
                "disable_incumbent_continue": True,
                "registry_write_enabled": False,
                "max_broad_symbols": len(symbols),
                "max_fine_symbols": len(symbols),
            },
        ),
    )

    assert result.get("success") is True
    manifest = json.loads(Path(str(result["manifest_path"])).read_text(encoding="utf-8"))
    selection = _dict_payload(manifest["selection"])
    metadata = _dict_payload(manifest["metadata"])
    diagnostics = _dict_payload(metadata["training_symbol_holdout"])
    signature = _dict_payload(metadata["model_compatibility_signature"])
    selection_artifact_path = Path(str(metadata["selection_artifact_path"]))
    selection_artifact = json.loads(selection_artifact_path.read_text(encoding="utf-8"))

    holdout_symbols = set(selection_artifact["holdout_symbols"])
    broad_train_symbols = set(selection_artifact["broad_train_symbols"])
    fine_symbols = set(selection_artifact["fine_symbols"])
    assert holdout_symbols
    assert holdout_symbols.isdisjoint(broad_train_symbols)
    assert holdout_symbols.isdisjoint(fine_symbols)
    assert selection["holdout_count"] == len(holdout_symbols)
    assert selection["broad_train_count"] == len(broad_train_symbols)
    assert selection["fine_symbol_count"] == len(fine_symbols)
    assert selection["training_symbol_holdout_scope"] == "all_training_stages_v1"
    assert diagnostics["scope"] == "all_training_stages_v1"
    assert diagnostics["holdout_fine_overlap_after"] == 0
    assert diagnostics["excluded_from_fine_count"] == len(holdout_symbols)
    assert selection_artifact["training_symbol_holdout_scope"] == "all_training_stages_v1"
    assert set(selection_artifact["fine_symbols"]) == fine_symbols
    assert signature["training_symbol_holdout_scope"] == "all_training_stages_v1"


def test_rl_training_runtime_prefers_explicit_compare_baseline_candidate_over_registry_incumbent_for_compare(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )
    first, _first_manifest_path, _first_manifest, _registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=41,
        include_manifest_path=True,
    )
    baseline = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=42,
        extra_metadata={
            "disable_incumbent_resolution": True,
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
        },
    )
    assert baseline.get("success") is True
    baseline_manifest_path, _baseline_manifest = _load_manifest_from_result(baseline)
    captured: dict[str, Any] = {}

    def _capture_compare_incumbent(**kwargs):
        incumbent_candidate = kwargs.get("incumbent_candidate")
        captured["artifact_id"] = str((incumbent_candidate or {}).get("artifact_id") or "")
        captured["manifest_path"] = str((incumbent_candidate or {}).get("manifest_path") or "")
        return {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "captured_for_compare_baseline_test",
            "decision_reasons": ["captured_for_compare_baseline_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_promotion_decision",
        _capture_compare_incumbent,
    )

    third = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=43,
        extra_metadata={
            "disable_incumbent_continue": True,
            "compare_baseline_run_id": str(baseline.get("run_id") or ""),
            "compare_baseline_manifest_path": str(baseline_manifest_path),
            "compare_baseline_as_of_date": str(baseline.get("as_of_date") or ""),
            "compare_baseline_source": "selection_reuse_control",
        },
    )

    assert third.get("success") is True
    assert str(captured.get("artifact_id") or "") == str(baseline.get("artifact_id") or "")
    assert str(captured.get("artifact_id") or "") != str(first.get("artifact_id") or "")
    assert str(captured.get("manifest_path") or "") == str(baseline_manifest_path)
    third_manifest = json.loads(Path(str(third.get("manifest_path"))).read_text(encoding="utf-8"))
    third_meta = third_manifest.get("metadata") if isinstance(third_manifest, dict) else {}
    assert str((third_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert str((third_meta or {}).get("incumbent_candidate_source") or "") == "registry"


def test_rl_training_runtime_prefers_explicit_compare_baseline_even_without_baseline_source_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )
    first, _first_manifest_path, _first_manifest, _registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=41,
        include_manifest_path=True,
    )
    baseline = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=42,
        extra_metadata={
            "disable_incumbent_resolution": True,
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
        },
    )
    assert baseline.get("success") is True
    baseline_manifest_path, _baseline_manifest = _load_manifest_from_result(baseline)
    captured: dict[str, Any] = {}

    def _capture_compare_incumbent(**kwargs):
        incumbent_candidate = kwargs.get("incumbent_candidate")
        captured["artifact_id"] = str((incumbent_candidate or {}).get("artifact_id") or "")
        captured["manifest_path"] = str((incumbent_candidate or {}).get("manifest_path") or "")
        return {
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "captured_for_compare_baseline_without_source_test",
            "decision_reasons": ["captured_for_compare_baseline_without_source_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_promotion_decision",
        _capture_compare_incumbent,
    )

    third = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=43,
        extra_metadata={
            "disable_incumbent_continue": True,
            "selection_reuse_run_id": str(baseline.get("run_id") or ""),
            "selection_reuse_required": True,
            "compare_baseline_run_id": str(baseline.get("run_id") or ""),
            "compare_baseline_manifest_path": str(baseline_manifest_path),
            "compare_baseline_as_of_date": str(baseline.get("as_of_date") or ""),
        },
    )

    assert third.get("success") is True
    assert str(captured.get("artifact_id") or "") == str(baseline.get("artifact_id") or "")
    assert str(captured.get("artifact_id") or "") != str(first.get("artifact_id") or "")
    assert str(captured.get("manifest_path") or "") == str(baseline_manifest_path)


def test_rl_training_runtime_prioritizes_trader_candidate_order_for_stage2(tmp_path: Path, monkeypatch) -> None:
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]
    candidate_symbols = ["000004.SZ", "000003.SZ", "000002.SZ", "000001.SZ"]
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )
    _data_root, runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": candidate_symbols},
        extra_metadata={
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "seed": 123,
            "max_fine_symbols": 2,
            "fine_selection_priority_mode": "candidate_order_prefix_then_seeded_backfill",
            "fine_selection_priority_ratio": 1.0,
            "fine_selection_min_ordered_count": 2,
            "fine_selection_backfill_shuffle": True,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = _dict_payload(manifest.get("selection") if isinstance(manifest, dict) else {})
    fine_stats = _dict_payload(selection.get("fine_data_stats"))
    meta = _dict_payload(manifest.get("metadata") if isinstance(manifest, dict) else {})
    selection_artifact_path = Path(str(meta.get("selection_artifact_path") or ""))
    artifact = json.loads(selection_artifact_path.read_text(encoding="utf-8"))

    assert artifact.get("fine_symbols") == ["000004.SZ", "000003.SZ"]
    assert str(fine_stats.get("priority_mode") or "") == "candidate_order_prefix_then_seeded_backfill"
    assert bool(fine_stats.get("preserve_candidate_order")) is True
    assert int(fine_stats.get("ordered_prefix_loaded") or 0) == 2
    fine_selection_policy = _dict_payload(selection.get("fine_selection_policy"))
    assert fine_selection_policy.get("mode") == "candidate_order_prefix_then_seeded_backfill"


def test_rl_training_runtime_manifest_records_candidate_snapshot_facts(tmp_path: Path) -> None:
    _data_root, runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
        write_default_candidate_symbols=False,
        extra_metadata={
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "seed": 123,
            "as_of_date": "2026-03-26",
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
        },
        candidate_snapshot_payload={
            "request": {
                "as_of_date": "2026-03-26",
                "trader_types": ["stable"],
            },
            "diagnostics": {
                "config": {
                    "config_version_id": "baseline",
                }
            },
            "candidate_symbols_by_trader": {
                "stable": ["000001.SZ", "000002.SZ"],
            },
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = _dict_payload(manifest.get("selection") if isinstance(manifest, dict) else {})
    candidate_path = runtime_dir / "candidate_symbols_by_trader__partial_stable__demo.json"

    assert str(selection.get("candidate_snapshot_name") or "") == candidate_path.name
    assert str(selection.get("candidate_snapshot_as_of_date") or "") == "2026-03-26"
    assert str(selection.get("candidate_generation_version_id") or "") == "baseline"
    assert bool(selection.get("candidate_snapshot_is_partial")) is True
    assert str(selection.get("candidate_snapshot_history_suffix") or "") == "partial_stable__demo"
    candidate_snapshot_trader_counts = _dict_payload(selection.get("candidate_snapshot_trader_counts"))
    assert candidate_snapshot_trader_counts.get("stable") == 2


def test_rl_training_runtime_reused_selection_artifact_inherits_candidate_snapshot_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols_eff = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols_eff),
    )
    reused_run_dir = runtime_dir / "training_runs" / "reused_run"
    reused_run_dir.mkdir(parents=True, exist_ok=True)
    reused_selection_path = reused_run_dir / "selection_symbols.json"
    reused_selection_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "run_id": "reused_run",
                "trader_type": "stable",
                "as_of_date": "2026-03-26",
                "selection_mode": "sampled",
                "candidate_snapshot_path": "/app/runtime_data/candidate_symbols_by_trader__partial_stable__demo.json",
                "candidate_snapshot_name": "candidate_symbols_by_trader__partial_stable__demo.json",
                "candidate_snapshot_as_of_date": "2026-03-26",
                "candidate_snapshot_requested_traders": ["stable"],
                "candidate_snapshot_trader_counts": {"stable": 2},
                "candidate_generation_version_id": "baseline",
                "candidate_snapshot_history_suffix": "partial_stable__demo",
                "candidate_snapshot_is_partial": True,
                "broad_symbols": ["000001.SZ", "000002.SZ"],
                "broad_train_symbols": ["000001.SZ"],
                "holdout_symbols": ["000002.SZ"],
                "fine_symbols": ["000001.SZ", "000002.SZ"],
                "fine_selection_policy": {
                    "mode": "candidate_order_prefix_then_seeded_backfill",
                    "preserve_candidate_order": True,
                    "priority_ratio": 0.2,
                    "min_ordered_count": 48,
                    "ordered_prefix_target": 72,
                    "backfill_shuffle": True,
                    "max_loaded": 360,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    latest_candidate_snapshot_path = runtime_dir / "candidate_symbols_by_trader.json"
    latest_candidate_snapshot_path.write_text(
        json.dumps(
            {
                "request": {"as_of_date": "2026-06-29", "trader_types": ["stable"]},
                "candidate_symbols_by_trader": {"stable": ["000001.SZ", "000002.SZ"]},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    metadata = _build_training_runtime_metadata(
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols_eff,
        extra_metadata={
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "seed": 123,
            "as_of_date": "2026-03-26",
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "selection_artifact_path": str(reused_selection_path),
        },
    )
    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=metadata,
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = _dict_payload(manifest.get("selection") if isinstance(manifest, dict) else {})
    meta = _dict_payload(manifest.get("metadata") if isinstance(manifest, dict) else {})
    selection_artifact_path = Path(str(meta.get("selection_artifact_path") or ""))
    artifact = json.loads(selection_artifact_path.read_text(encoding="utf-8"))

    assert str(selection.get("candidate_snapshot_as_of_date") or "") == "2026-03-26"
    assert str(selection.get("candidate_snapshot_name") or "") == "candidate_symbols_by_trader__partial_stable__demo.json"
    assert str(artifact.get("candidate_snapshot_as_of_date") or "") == "2026-03-26"
    assert str(artifact.get("selection_reuse_artifact_path") or "").endswith("/runtime_data/training_runs/reused_run/selection_symbols.json")


@pytest.mark.parametrize("trader_type", ["opportunistic", "explorer"])
def test_rl_training_runtime_writes_shadow_artifact_for_trader(tmp_path: Path, trader_type: str) -> None:
    _, _, _, res = _run_training_fixture(
        tmp_path,
        trader_type=trader_type,
        extra_metadata={
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
        },
    )
    _, manifest = _load_manifest_from_result(res)
    shadow = _load_shadow_artifact_from_manifest(manifest)
    assert shadow.get("mode") == "shadow"
    assert shadow.get("trader_type") == trader_type
    assert shadow.get("run_id") == manifest.get("run_id")
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    assert isinstance(symbols_payload, dict)
    assert symbols_payload


def test_rl_training_runtime_records_seat_env_manifest_and_shadow(tmp_path: Path) -> None:
    manifest = _run_training_fixture_and_load_manifest(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
        extra_metadata=_seat_env_training_metadata(),
    )
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert str((meta or {}).get("env_family") or "") == "seat_portfolio_v1"
    assert str((meta or {}).get("env_family_effective") or "") == "seat_portfolio_v1"
    assert int((meta or {}).get("seat_symbol_count") or 0) == 2
    assert int((meta or {}).get("seat_symbol_count_effective") or 0) == 2
    assert int((meta or {}).get("seat_target_bucket_count_effective") or 0) == 6
    assert list((meta or {}).get("seat_target_position_buckets_effective") or []) == [0.0, 0.2, 0.4, 0.7, 0.9, 1.0]
    assert str((meta or {}).get("action_space_family") or "") == "bucketed_target_position"
    assert str((meta or {}).get("action_space_version") or "") == "v1"
    assert str((meta or {}).get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert "envseat_portfolio_v1" in str((meta or {}).get("feature_set_id") or "")
    assert "__slotctx7" in str((meta or {}).get("feature_set_id") or "")
    assert "__tb6" in str((meta or {}).get("feature_set_id") or "")
    assert str((meta or {}).get("observation_builder_id") or "") == "seat_portfolio_env_v1"
    observation_contract = (meta or {}).get("observation_contract") if isinstance(meta, dict) else {}
    assert int(((observation_contract or {}).get("feature_group_counts") or {}).get("seat_position_context") or 0) == 7
    assert int(((observation_contract or {}).get("feature_group_counts") or {}).get("seat_summary") or 0) == 13
    assert int((observation_contract or {}).get("seat_target_bucket_count") or 0) == 6
    feature_names = list((observation_contract or {}).get("feature_names") or [])
    assert "slot0.slot_unrealized_pnl_ratio" in feature_names
    assert "slot0.slot_stop_loss_flag" in feature_names
    assert "slot0.slot_stop_loss_progress_ratio" in feature_names
    assert "slot0.slot_take_profit_progress_ratio" in feature_names
    assert "seat_sellable_position_ratio" in feature_names
    assert "seat_locked_position_ratio" in feature_names
    assert "seat_top_position_ratio" in feature_names
    assert "seat_position_concentration_hhi" in feature_names
    assert "seat_cash_reserve_surplus_ratio" in feature_names
    assert "seat_cash_reserve_gap_ratio" in feature_names
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 0.30
    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    reward_step_decomposition = _dict_payload((eval_metrics or {}).get("reward_step_decomposition"))
    assert str(reward_step_decomposition.get("status") or "") == "ready"
    assert int(reward_step_decomposition.get("step_count") or 0) > 0
    assert not list(reward_step_decomposition.get("missing_components") or [])
    reward_step_sums = _dict_payload(reward_step_decomposition.get("component_sums"))
    assert "market_return_reward" in reward_step_sums
    assert "total_reward" in reward_step_sums
    reward_candidate_step_sums = _dict_payload(reward_step_decomposition.get("reward_candidate_component_sums"))
    assert reward_candidate_step_sums == {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    bucket_usage = (action_diagnostics or {}).get("bucket_action_usage") if isinstance(action_diagnostics, dict) else {}
    risk_response_diagnostics = (eval_metrics or {}).get("risk_response_diagnostics") if isinstance(eval_metrics, dict) else {}
    buy_execution_diagnostics = (eval_metrics or {}).get("buy_execution_diagnostics") if isinstance(eval_metrics, dict) else {}
    cash_reserve_diagnostics = (eval_metrics or {}).get("cash_reserve_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert isinstance(bucket_usage, dict)
    assert isinstance(risk_response_diagnostics, dict)
    assert isinstance(buy_execution_diagnostics, dict)
    assert isinstance(cash_reserve_diagnostics, dict)
    action_space_summary = (action_diagnostics or {}).get("action_space_summary") if isinstance(action_diagnostics, dict) else {}
    assert isinstance(action_space_summary, dict)
    assert str((action_space_summary or {}).get("family") or "") == "bucketed_target_position"
    assert str((action_space_summary or {}).get("version") or "") == "v1"
    assert str((action_space_summary or {}).get("projection_mode") or "") == "target_position_ratio_v1"
    assert "动作空间=目标仓位桶(v1)" in str((action_space_summary or {}).get("summary_line") or "")
    assert int(bucket_usage.get("configured_bucket_count") or 0) == 6
    assert list(bucket_usage.get("configured_target_position_buckets") or []) == [0.0, 0.2, 0.4, 0.7, 0.9, 1.0]
    assert int(bucket_usage.get("bucket_action_total") or 0) > 0
    counts = bucket_usage.get("bucket_action_counts") if isinstance(bucket_usage.get("bucket_action_counts"), dict) else {}
    rates = bucket_usage.get("bucket_action_rates") if isinstance(bucket_usage.get("bucket_action_rates"), dict) else {}
    assert isinstance(counts, dict)
    assert isinstance(rates, dict)
    assert list(sorted(counts.keys())) == [f"bucket_{idx}" for idx in range(6)]
    assert abs(sum(float(v or 0.0) for v in rates.values()) - 1.0) < 1e-6
    by_signal = (risk_response_diagnostics or {}).get("by_signal") if isinstance(risk_response_diagnostics, dict) else {}
    assert isinstance(by_signal, dict)
    assert set(by_signal.keys()) == {"stop_loss", "take_profit"}
    assert "buy_reallocation_fill_count_mean" in buy_execution_diagnostics
    assert "buy_reallocated_value_total_mean" in buy_execution_diagnostics
    assert "cash_reserve_ratio_mean" in cash_reserve_diagnostics
    assert "reserved_cash_target_mean" in cash_reserve_diagnostics
    assert "deployable_cash_target_hint_mean" in cash_reserve_diagnostics

    first = _load_first_shadow_symbol_from_manifest(manifest)
    assert str(first.get("env_family") or "") == "seat_portfolio_v1"
    assert isinstance(first.get("shadow_context_symbols"), list)
    assert len(list(first.get("shadow_context_symbols") or [])) >= 1
    assert "target_bucket_id" in first
    assert "target_bucket_ratio" in first


def test_rl_training_runtime_records_continuous_action_space_identity(tmp_path: Path) -> None:
    manifest = _run_training_fixture_and_load_manifest(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
        extra_metadata=_seat_env_training_metadata(
            action_space_family="continuous_target_position",
        ),
    )
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert str((meta or {}).get("action_space_family") or "") == "continuous_target_position"
    assert str((meta or {}).get("action_space_version") or "") == "v1"
    assert str((meta or {}).get("action_space_projection_mode") or "") == "target_position_ratio_v1"

    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    bucket_usage = (action_diagnostics or {}).get("bucket_action_usage") if isinstance(action_diagnostics, dict) else None
    action_space_summary = (action_diagnostics or {}).get("action_space_summary") if isinstance(action_diagnostics, dict) else {}
    assert bucket_usage in (None, {})
    assert isinstance(action_space_summary, dict)
    assert str((action_space_summary or {}).get("family") or "") == "continuous_target_position"
    assert str((action_space_summary or {}).get("version") or "") == "v1"
    assert str((action_space_summary or {}).get("projection_mode") or "") == "target_position_ratio_v1"
    assert "动作空间=连续目标仓位(v1)" in str((action_space_summary or {}).get("summary_line") or "")
    assert "贴0边占比=" in str((action_space_summary or {}).get("summary_line") or "")
    assert "贴1边占比=" in str((action_space_summary or {}).get("summary_line") or "")
    assert "中间仓位占比=" in str((action_space_summary or {}).get("summary_line") or "")
    assert (action_space_summary or {}).get("lower_boundary_hit_rate") is not None
    assert (action_space_summary or {}).get("upper_boundary_hit_rate") is not None
    assert (action_space_summary or {}).get("non_boundary_rate") is not None

    first = _load_first_shadow_symbol_from_manifest(manifest)
    assert str(first.get("env_family") or "") == "seat_portfolio_v1"
    assert "target_bucket_id" not in first
    assert "target_bucket_ratio" not in first
    assert "target_position_ratio_raw" in first


def test_rl_training_runtime_marks_action_diagnostics_degraded_when_action_space_summary_build_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    original = _build_action_space_identity
    call_counter = {"count": 0}

    def _patched_action_space_identity(*args, **kwargs):
        call_counter["count"] = int(call_counter["count"]) + 1
        if int(call_counter["count"]) >= 2:
            raise RuntimeError("simulated_action_space_summary_failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._build_action_space_identity",
        _patched_action_space_identity,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._build_action_space_identity",
        _patched_action_space_identity,
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_registry_gate_test",
            "decision_reasons": ["forced_promote_for_registry_gate_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_registry_gate_test",
            "decision_reasons": ["forced_promote_for_registry_gate_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )

    _data_root, _runtime_dir, _symbols, res = _run_training_fixture(
        tmp_path,
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
        extra_metadata=_seat_env_training_metadata(),
    )
    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert str((action_diagnostics or {}).get("status") or "") == "degraded"
    assert "action_space_summary_build_failed:simulated_action_space_summary_failure" in list((action_diagnostics or {}).get("errors") or [])
    diag_state = (action_diagnostics or {}).get("diagnostics_state") if isinstance((action_diagnostics or {}).get("diagnostics_state"), dict) else {}
    components = (diag_state or {}).get("components") if isinstance((diag_state or {}).get("components"), dict) else {}
    action_space_state = (components or {}).get("action_space_summary") if isinstance((components or {}).get("action_space_summary"), dict) else {}
    assert str((action_space_state or {}).get("status") or "") == "error"
    metadata_payload = _dict_payload(manifest.get("metadata") if isinstance(manifest, dict) else {})
    reward_report = _dict_payload(metadata_payload.get("reward_decomposition_report"))
    assert str((reward_report or {}).get("status") or "") == "degraded"
    reward_audit = _dict_payload(metadata_payload.get("reward_knob_influence_audit"))
    assert bool((reward_audit or {}).get("facts_only")) is True
    assert str((reward_audit or {}).get("status") or "") in {"ready", "degraded"}
    knob_snapshot = _dict_payload(reward_audit.get("knob_snapshot"))
    influence = _dict_payload(reward_audit.get("influence_estimates"))
    ratios = _dict_payload(reward_audit.get("relative_ratio_vs_profitability_abs"))
    assert "ent_coef" in knob_snapshot
    assert "turnover_proxy_estimate" in influence
    assert "holding_count_penalty_last_mean_vs_profitability_abs" in ratios
    assert "近似影响占比审计" in " ".join(str(x) for x in ((reward_audit or {}).get("limitations") or []))
    compare_summary = _dict_payload(metadata_payload.get("compare_summary"))
    assert str((compare_summary or {}).get("status") or "") == "degraded"
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((decision or {}).get("decision") or "") == "keep_incumbent"
    assert bool((decision or {}).get("promoted")) is False
    assert "policy_raw_compare_not_ready" in _require_list(decision.get("decision_reasons"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert not str((meta or {}).get("incumbent_registry_path") or "").strip()
    registry_gate = (meta or {}).get("registry_write_gate") if isinstance(meta, dict) else {}
    assert bool((registry_gate or {}).get("allowed")) is False
    assert str((registry_gate or {}).get("reason") or "") == "formal_challenger_policy_raw_qualification_missing"
    assert bool((meta or {}).get("registry_write_skipped")) is True
    assert str((meta or {}).get("registry_write_skip_reason") or "") == "formal_challenger_policy_raw_qualification_missing"
    serving_snapshots = (meta or {}).get("serving_model_snapshots") if isinstance(meta, dict) else {}
    assert str((serving_snapshots or {}).get("status") or "") == "skipped"
    assert str((serving_snapshots or {}).get("reason") or "") == "formal_challenger_policy_raw_qualification_missing"


def test_rl_training_runtime_audits_registry_gate_block_when_compare_summary_not_ready(
    tmp_path: Path,
    monkeypatch,
) -> None:
    audit_events: list[dict[str, Any]] = []

    def _record_audit(*args, **kwargs):
        audit_events.append({"args": args, "kwargs": kwargs})

    monkeypatch.setattr("zservices.training.rl_training_runtime.audit_logger.log", _record_audit)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.generate_trace_id",
        lambda: "test-trace-id",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_audit_test",
            "decision_reasons": ["forced_promote_for_audit_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )

    test_rl_training_runtime_marks_action_diagnostics_degraded_when_action_space_summary_build_fails(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
    )

    matched = [row for row in audit_events if str((row.get("kwargs") or {}).get("resource") or "") == "rl_training_registry_write_gate"]
    assert matched
    details = (matched[-1].get("kwargs") or {}).get("details") if isinstance((matched[-1].get("kwargs") or {}).get("details"), dict) else {}
    assert str((details or {}).get("event") or "") == "registry_write_gate_blocked"
    assert str((details or {}).get("trace_id") or "") == "test-trace-id"
    gate = (details or {}).get("gate") if isinstance((details or {}).get("gate"), dict) else {}
    assert str((gate or {}).get("reason") or "") == "formal_challenger_policy_raw_qualification_missing"


def test_rl_training_runtime_can_disable_continue_and_registry_writes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )

    first = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        stage1_timesteps=24,
        stage2_timesteps=12,
        seed=11,
    )
    assert first.get("success") is True
    _, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
        as_of_date="2026-03-21",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            seed=12,
            extra_metadata={
                "disable_incumbent_continue": True,
                "registry_write_enabled": False,
            },
        ),
    )
    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "scratch_no_continue"
    assert bool((second_meta or {}).get("disable_incumbent_continue")) is True
    assert bool((second_meta or {}).get("registry_write_enabled")) is False
    assert bool((second_meta or {}).get("registry_write_skipped")) is True
    assert str((second_meta or {}).get("registry_write_skip_reason") or "") == "registry_write_disabled"
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    second_compare = (second_manifest.get("metrics") or {}).get("compare") if isinstance(second_manifest, dict) else {}
    second_decision = (second_compare or {}).get("promotion_decision") if isinstance(second_compare, dict) else {}
    assert "release_gate_passed" not in dict(second_decision or {})
    assert "legacy_release_gate" not in dict(second_decision or {})
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


@pytest.mark.usefixtures("_trend_transport_d1_inputs")
def test_runtime_explicit_disable_wins_over_valid_forced_continue_and_contract_migration(
    tmp_path: Path,
) -> None:
    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"trend": symbols},
    )
    first, first_manifest_path, _first_manifest, registry_path = _run_training_and_seed_incumbent_registry(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=31,
        extra_metadata={"schedule_mode": "regression", "mode": "regression"},
        include_manifest_path=True,
    )
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    incumbents = _dict_payload(registry.get("incumbents"))
    trend_row = _dict_payload(incumbents.get("trend"))
    old_signature = _dict_payload(trend_row.get("signature"))
    old_signature.pop("training_step_timing_semantics", None)
    old_signature.pop("reward_contract_version", None)
    trend_row["signature"] = old_signature
    incumbents["trend"] = trend_row
    registry["incumbents"] = incumbents
    registry_path.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    second = _run_training_runtime_job(
        trader_type="trend",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        seed=32,
        extra_metadata={
            "schedule_mode": "regression",
            "mode": "regression",
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
            "force_continue_artifact_id": str(first.get("artifact_id") or ""),
            "force_continue_manifest_path": str(first_manifest_path),
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = _dict_payload(second_manifest.get("metadata"))
    migration = _dict_payload(second_meta.get("execution_contract_migration"))
    assert str(second_meta.get("training_mode") or "") == "scratch_no_continue"
    assert second_meta.get("disable_incumbent_continue") is True
    assert str(second_meta.get("parent_artifact_id") or "") == ""
    assert migration.get("status") == "scratch_required"


def test_rl_training_runtime_blocks_registry_write_for_research_only_diagnostic_run(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._evaluate_promotion_decision",
        lambda **_kwargs: {
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "forced_promote_for_research_registry_gate_test",
            "decision_reasons": ["forced_promote_for_research_registry_gate_test"],
            "challenger_artifact_id": "forced",
            "challenger_compare_summary": {"status": "ready"},
            "challenger_compare_score": 0.0,
            "compare_score_formula": {},
            "rollback_ready": True,
        },
    )

    symbols = ["000001.SZ", "000002.SZ"]
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols,
        candidate_symbols_by_trader={"stable": symbols},
    )

    first = _run_training_runtime_job(
        trader_type="stable",
        runtime_dir=runtime_dir,
        data_root=data_root,
        universe_symbols=symbols,
        stage1_timesteps=24,
        stage2_timesteps=12,
        seed=21,
    )
    assert first.get("success") is True
    _, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
        as_of_date="2026-03-21",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata=_build_training_runtime_metadata(
            runtime_dir=runtime_dir,
            data_root=data_root,
            universe_symbols=symbols,
            seed=22,
            extra_metadata={
                "training_release_lane": "research_only",
                "request_purpose": "diagnostic_only",
                "initial_balance": 10000.0,
            },
        ),
    )
    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    second_run_dir = Path(str(second.get("manifest_path"))).parent
    artifact_store = (second_meta or {}).get("model_artifact_store") if isinstance(second_meta, dict) else {}
    artifact_store_base_dir = Path(str((artifact_store or {}).get("base_dir") or ""))
    assert artifact_store_base_dir == (second_run_dir / "model_artifacts").resolve()
    assert str((artifact_store or {}).get("scope") or "") == "run_isolated_research"
    assert bool((second_meta or {}).get("disable_incumbent_continue")) is True
    assert float((second_meta or {}).get("initial_balance") or 0.0) == 10000.0
    assert str((second_meta or {}).get("initial_balance_contract_version") or "") == ("research_custom_initial_balance")
    registry_gate = (second_meta or {}).get("registry_write_gate") if isinstance(second_meta, dict) else {}
    assert bool((second_meta or {}).get("registry_write_enabled")) is False
    assert bool((registry_gate or {}).get("allowed")) is False
    assert str((registry_gate or {}).get("reason") or "") == "research_only_lane_forbids_registry_write"
    assert bool((second_meta or {}).get("registry_write_skipped")) is True
    assert str((second_meta or {}).get("registry_write_skip_reason") or "") == "registry_write_disabled"
    serving_snapshots = (second_meta or {}).get("serving_model_snapshots") if isinstance(second_meta, dict) else {}
    assert str((serving_snapshots or {}).get("status") or "") == "skipped"
    assert str((serving_snapshots or {}).get("reason") or "") == "registry_write_disabled"
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")
