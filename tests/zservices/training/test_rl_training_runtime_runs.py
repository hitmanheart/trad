"""
Path: tests/zservices/training/test_rl_training_runtime_runs.py
File: test_rl_training_runtime_runs.py
Role: manifest, history, registry, and scheduled-run coverage for trader RL training runtime
"""

from __future__ import annotations

# ruff: noqa: F403,F405,I001
from tests.zservices.rl_training_runtime_test_support import *
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.training.rl_training_runtime_metadata import (
    _apply_completed_manifest_metadata,
    _apply_serving_model_snapshots_metadata,
    _build_artifact_save_metadata_payload,
    _build_initial_progress_payload,
    _build_run_receipt_exception_payload,
    _build_run_receipt_finish_payload,
    _build_run_receipt_start_payload,
    _build_serving_model_snapshots_metadata,
    _build_training_budget_effective_metadata,
    _build_training_progress_exception_payload,
    _build_training_progress_finish_payload,
    _build_training_progress_reset_payload,
    _build_warm_start_metadata,
    _remove_optimization_context_compare_baseline,
)
from zservices.training.rl_training_runtime_incumbent import (
    _evaluate_fallback_incumbent_continue_guard,
    _should_exclude_fallback_incumbent_from_compare,
)
from zservices.training.rl_training_runtime_schedule import summarize_training_repeat_results

RL_TRAINING_RUNTIME_RUNS_CALLBACK_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)


@pytest.fixture(autouse=True)
def _fast_training_runtime(monkeypatch) -> None:
    _install_fast_training_stub(monkeypatch)


def _assert_formal_observation_manifest_contract(meta: dict, eval_metrics: dict, quality_gate: dict) -> None:
    observation_contract = (meta or {}).get("observation_contract") if isinstance(meta, dict) else {}
    observation_runtime_consistency = (
        (meta or {}).get("observation_runtime_consistency") if isinstance(meta, dict) else {}
    )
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
    assert str((meta or {}).get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str((meta or {}).get("observation_profile_effective") or "") == f"custom_from_{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"
    assert str((meta or {}).get("observation_profile_status") or "") == "explicit_flag_override"
    assert str((meta or {}).get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str((meta or {}).get("observation_schema_lifecycle") or "") == "formal"
    assert bool((meta or {}).get("observation_schema_history_only")) is False
    assert str((meta or {}).get("feature_set_id") or "").startswith(
        f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech23__fund0__sector0__cyq0__market16__behavior5__portfolio5"
    )
    assert str((meta or {}).get("observation_builder_id") or "") == "seat_portfolio_env_v1"
    assert isinstance(observation_contract, dict)
    assert int(observation_contract.get("feature_count") or 0) >= 37
    assert int((observation_contract.get("feature_group_counts") or {}).get("technical") or 0) >= 21
    assert int((observation_contract.get("feature_group_counts") or {}).get("market_env") or 0) >= 6
    assert int((observation_contract.get("feature_group_counts") or {}).get("market_env_probe") or 0) == 0
    assert int((observation_contract.get("feature_group_counts") or {}).get("stock_behavior") or 0) >= 5
    assert int((observation_contract.get("feature_group_counts") or {}).get("portfolio") or 0) >= 5
    assert isinstance(observation_runtime_consistency, dict)
    assert observation_runtime_consistency.get("status") == "ok"
    entries = observation_runtime_consistency.get("entries")
    assert isinstance(entries, list)
    assert len(entries) >= 3
    assert {str(item.get("stage") or "") for item in entries} >= {"stage1_train_env", "stage2_train_env", "eval_env"}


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
    assert str((segments.get("stage1_policy_update_approx") or {}).get("method") or "") == (
        "learn_total_minus_rollout_minus_progress_write"
    )
    assert str((segments.get("stage2_policy_update_approx") or {}).get("method") or "") == (
        "learn_total_minus_rollout_minus_progress_write"
    )


def _assert_manifest_history_contract(*, history_path: Path, manifest_path: Path) -> None:
    history = json.loads(history_path.read_text(encoding="utf-8"))
    assert isinstance(history, list)
    latest_history = history[-1]
    assert list(latest_history.keys()) == [
        "timestamp",
        "status",
        "trainer",
        "trader_type",
        "window_days",
        "as_of_date",
        "run_id",
        "run_dir",
        "manifest_path",
        "artifact_id",
        "metrics",
        "selection",
        "metadata",
    ]
    assert latest_history["status"] == "completed"
    assert latest_history["trainer"] == "trader_rl_runtime"
    assert latest_history["manifest_path"] == manifest_path.as_posix()
    history_compare = latest_history.get("metrics", {}).get("compare", {})
    assert sorted(history_compare.keys()) == ["promotion_decision"]
    assert isinstance(history_compare.get("promotion_decision"), dict)


def _assert_learning_fields_shadow_contract(*, shadow_path: Path, manifest: dict) -> None:
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert shadow.get("mode") == "shadow"
    assert shadow.get("trader_type") == "stable"
    assert shadow.get("run_id") == manifest.get("run_id")
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    assert isinstance(symbols_payload, dict)
    assert symbols_payload
    first = symbols_payload.get("000001.SZ") or next(iter(symbols_payload.values()))
    assert isinstance(first, dict)
    assert "local_intended_target_position_before_position_sizing" in first
    assert "local_urgency_before_rebalance_scheduler" in first
    assert str(first.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(first.get("feature_set_id") or "").startswith(
        f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech23__fund0__sector0__cyq0__market16__behavior5__portfolio5"
    )


def _run_training_fixture(
    tmp_path: Path,
    *,
    trader_type: str = "stable",
    symbols: list[str] | None = None,
    candidate_symbols_by_trader: dict[str, list[str]] | None = None,
    extra_metadata: dict | None = None,
) -> tuple[Path, Path, list[str], dict]:
    symbols_eff = list(symbols or ["000001.SZ", "000002.SZ"])
    candidate_map = candidate_symbols_by_trader or {trader_type: symbols_eff}
    data_root, runtime_dir, symbols_eff = _prepare_training_runtime_fixture(
        tmp_path,
        symbols=symbols_eff,
        candidate_symbols_by_trader=candidate_map,
    )
    metadata = {
        "runtime_dir": str(runtime_dir),
        "data_root": str(data_root),
        "universe_symbols": symbols_eff,
        "enable_sector_features": False,
        "enable_cyq_features": False,
        "max_broad_symbols": len(symbols_eff),
        "max_fine_symbols": len(symbols_eff),
        "stage1_timesteps": 24,
        "stage2_timesteps": 12,
        "eval_episodes": 1,
        "window_size": 20,
        "initial_balance": 10_000.0,
        "seed": 123,
    }
    metadata.update(extra_metadata or {})
    res = run_scheduled_trader_rl_training_job(
        trader_type=trader_type,
        window_days=90,
        trigger_source="test",
        extra_metadata=metadata,
    )
    assert res.get("success") is True
    return data_root, runtime_dir, symbols_eff, res


def _load_manifest_from_result(res: dict) -> tuple[Path, dict]:
    manifest_path = Path(str(res.get("manifest_path")))
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert isinstance(manifest, dict)
    return manifest_path, manifest


def _manifest_metadata(manifest: dict) -> dict:
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert isinstance(meta, dict)
    return meta


def _manifest_compare(manifest: dict) -> dict:
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    assert isinstance(compare, dict)
    return compare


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

    assert str(meta.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert "__drisk6__" in str(meta.get("feature_set_id") or "")
    assert str(signature.get("feature_set_id") or "") == str(meta.get("feature_set_id") or "")
    assert bool(contract.get("enable_distribution_risk_candidate_features")) is True
    assert int((contract.get("feature_group_counts") or {}).get("distribution_risk_candidate") or 0) == 6
    assert "distribution_risk_score" in list((contract.get("feature_groups") or {}).get("distribution_risk_candidate") or [])


def _build_incumbent_registry_row(
    *,
    trader_type: str,
    run_result: dict,
    manifest: dict,
    manifest_path: Path | None = None,
    as_of_date: str = "2026-03-17",
    promotion_decision: dict | None = None,
) -> dict:
    meta = _manifest_metadata(manifest)
    compare = _manifest_compare(manifest)
    return {
        "artifact_id": str(run_result.get("artifact_id") or ""),
        "trader_type": trader_type,
        "as_of_date": str(run_result.get("as_of_date") or as_of_date),
        "manifest_path": str((manifest_path.as_posix() if manifest_path is not None else run_result.get("manifest_path")) or ""),
        "signature": dict((meta or {}).get("model_compatibility_signature") or {}),
        "summary": dict((compare or {}).get("challenger_summary") or {}),
        "compare_score": float((compare or {}).get("challenger_score") or 0.0),
        "promotion_decision": dict(
            promotion_decision
            or {
                "decision": "promote_initial_incumbent",
                "promoted": True,
            }
        ),
        "updated_at_utc": f"{as_of_date}T00:00:00Z",
    }


def _write_incumbent_registry(
    runtime_dir: Path,
    *,
    trader_type: str,
    run_result: dict,
    manifest: dict,
    manifest_path: Path | None = None,
    as_of_date: str = "2026-03-17",
    promotion_decision: dict | None = None,
) -> Path:
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": f"{as_of_date}T00:00:00Z",
                "incumbents": {
                    trader_type: _build_incumbent_registry_row(
                        trader_type=trader_type,
                        run_result=run_result,
                        manifest=manifest,
                        manifest_path=manifest_path,
                        as_of_date=as_of_date,
                        promotion_decision=promotion_decision,
                    )
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return registry_path


def _load_incumbent_registry_row(registry_path: Path, trader_type: str) -> dict:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    incumbents = registry.get("incumbents") if isinstance(registry, dict) else {}
    row = incumbents.get(trader_type) if isinstance(incumbents, dict) else {}
    assert isinstance(row, dict)
    return row


def _load_shadow_artifact_from_manifest(manifest: dict) -> dict:
    meta = _manifest_metadata(manifest)
    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    assert shadow_path.exists()
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    assert isinstance(shadow, dict)
    return shadow


def test_rl_training_runtime_writes_manifest_and_history(tmp_path: Path) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"opportunistic": ["000001.SZ", "000002.SZ"]},
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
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
    metrics = manifest.get("metrics") if isinstance(manifest, dict) else {}
    quality_gate = metrics.get("quality_gate") if isinstance(metrics, dict) else {}
    eval_metrics = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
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
    }
    assert res["manifest_path"] == manifest_path.as_posix()
    assert res["history_path"] == history_path.as_posix()
    _assert_learning_fields_shadow_contract(shadow_path=shadow_path, manifest=manifest)


def test_rl_training_runtime_records_retired_early_stop_metadata(tmp_path: Path, monkeypatch) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(tmp_path)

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
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 4096,
            "stage2_timesteps": 2048,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 456,
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
        },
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


def test_artifact_save_metadata_payload_preserves_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    payload = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="stable",
        run_id="run_1",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={"learning_rate": 0.0003},
        broad_stats={"symbols": 2},
        fine_stats={"symbols": 1},
        manifest_path=manifest_path,
        training_mode="scratch",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={
            "optimization_lane": "baseline",
            "optimization_pack_id": "pack_1",
            "compare_baseline_run_id": None,
            "compare_baseline_artifact_id": "artifact_old",
            "compare_baseline_source": "registry",
            "optimization_summary_line": "优化类型=基线续训｜优化包=pack_1",
            "selection_reuse_run_id": None,
            "selection_reuse_required": False,
            "selection_reuse_summary_line": "选股池=独立采样",
        },
        compatibility_signature={"algo": "PPO"},
        shadow_reset_policy={"enabled": False},
        training_budget_effective={"stage1_timesteps": 64},
        curriculum_window_plan={"mode": "single"},
        challenger_compare_summary={"quality_gate_passed": True},
        challenger_compare_score=1.25,
        compare_score_formula={"weights": {}},
        promotion_decision={"decision": "promote"},
        quality_gate={"passed": True},
        evidence_gate={"passed": True},
        warm_start={"mode": "scratch"},
        disable_incumbent_resolution=False,
    )

    assert list(payload.keys()) == [
        "trainer",
        "trader_type",
        "run_id",
        "as_of_date",
        "window_days",
        "seed",
        "stage",
        "algo",
        "algo_cfg",
        "broad_stats",
        "fine_stats",
        "manifest_path",
        "training_mode",
        "parent_artifact_id",
        "parent_trader_type",
        "incumbent_artifact_id_before_run",
        "optimization_context",
        "optimization_lane",
        "optimization_pack_id",
        "compare_baseline_run_id",
        "compare_baseline_artifact_id",
        "compare_baseline_source",
        "optimization_summary_line",
        "selection_reuse_run_id",
        "selection_reuse_required",
        "selection_reuse_summary_line",
        "model_compatibility_signature",
        "shadow_reset_policy",
        "training_budget_effective",
        "curriculum_window_plan",
        "compare_summary",
        "compare_score",
        "compare_score_formula",
        "promotion_decision",
        "quality_gate",
        "evidence_gate",
        "warm_start",
        "disable_incumbent_resolution",
    ]
    assert payload["manifest_path"] == manifest_path.as_posix()
    assert payload["compare_baseline_artifact_id"] == "artifact_old"
    assert payload["selection_reuse_required"] is False
    assert payload["disable_incumbent_resolution"] is False


def test_training_budget_effective_metadata_preserves_contract_shape() -> None:
    payload = _build_training_budget_effective_metadata(
        training_mode="self_bootstrap_continue",
        cold_start_stage1_steps=64,
        cold_start_stage2_steps=32,
        continue_stage1_scale=0.4,
        continue_stage2_scale=0.25,
        continue_lr_scale=0.3,
        shadow_reset_stage1_steps=128,
        shadow_reset_stage2_steps=64,
    )

    assert payload == {
        "training_mode": "self_bootstrap_continue",
        "scratch": {
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
        },
        "self_bootstrap_continue": {
            "stage1_scale": 0.4,
            "stage2_scale": 0.25,
            "continue_lr_scale": 0.3,
        },
        "shadow_reset_candidate": {
            "stage1_timesteps": 128,
            "stage2_timesteps": 64,
        },
    }


def test_warm_start_metadata_preserves_contract_shape() -> None:
    payload = _build_warm_start_metadata(
        disabled_reason="removed_from_mainline",
        obs_builder_id="stable_trading_env_v6",
    )

    assert payload == {
        "enabled": False,
        "source": "none",
        "disabled_reason": "removed_from_mainline",
        "obs_builder_id": "stable_trading_env_v6",
    }


def test_completed_manifest_metadata_helper_preserves_mirrored_fields(tmp_path: Path) -> None:
    manifest_metadata: dict[str, Any] = {
        "observation_runtime_consistency": {
            "status": "pending",
            "failure_reason": "not_checked",
        }
    }
    runtime_metadata: dict[str, Any] = {}
    optimization_context = {
        "optimization_lane": "baseline",
        "optimization_pack_id": "pack_1",
        "compare_baseline_run_id": "run_old",
        "compare_baseline_artifact_id": "artifact_old",
        "compare_baseline_manifest_path": "runtime_data/training_runs/old/manifest.json",
        "compare_baseline_source": "registry",
        "optimization_summary_line": "优化类型=基线续训",
        "selection_reuse_run_id": None,
        "selection_reuse_required": False,
        "selection_reuse_summary_line": "选股池=独立采样",
    }

    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=tmp_path / "learning_fields_shadow.json",
        learning_fields_shadow_summary={"status": "ready", "symbol_count": 2},
        training_mode="self_bootstrap_continue",
        parent_artifact_id="parent_1",
        parent_trader_type="stable",
        incumbent_artifact_id_before_run="incumbent_1",
        optimization_context=optimization_context,
        compatibility_signature={"algo": "PPO"},
        challenger_compare_summary={"quality_gate_passed": True},
        challenger_compare_score=1.25,
        promotion_decision={"promoted": True},
        bootstrap_incumbent_decision={"reason": "registry_mainline"},
        disable_incumbent_resolution=False,
    )

    assert manifest_metadata["learned_fields_artifact_path"] == (tmp_path / "learning_fields_shadow.json").as_posix()
    assert manifest_metadata["learning_fields_shadow"] == {"status": "ready", "symbol_count": 2}
    assert manifest_metadata["observation_runtime_consistency"] == {
        "status": "ok",
        "failure_reason": None,
    }
    assert manifest_metadata["training_mode"] == "self_bootstrap_continue"
    assert manifest_metadata["parent_artifact_id"] == "parent_1"
    assert manifest_metadata["parent_trader_type"] == "stable"
    assert manifest_metadata["incumbent_artifact_id_before_run"] == "incumbent_1"
    assert manifest_metadata["model_compatibility_signature"] == {"algo": "PPO"}
    assert manifest_metadata["compare_summary"] == {"quality_gate_passed": True}
    assert manifest_metadata["compare_score"] == 1.25
    assert manifest_metadata["promotion_decision"] == {"promoted": True}
    assert manifest_metadata["bootstrap_incumbent_decision"] == {"reason": "registry_mainline"}
    assert manifest_metadata["disable_incumbent_resolution"] is False
    assert runtime_metadata["compare_summary"] == manifest_metadata["compare_summary"]
    assert runtime_metadata["compare_score"] == manifest_metadata["compare_score"]
    assert runtime_metadata["promotion_decision"] == manifest_metadata["promotion_decision"]
    assert runtime_metadata["bootstrap_incumbent_decision"] == manifest_metadata["bootstrap_incumbent_decision"]
    assert runtime_metadata["disable_incumbent_resolution"] is False
    assert runtime_metadata["optimization_pack_id"] == "pack_1"
    assert "learned_fields_artifact_path" not in runtime_metadata
    assert "learning_fields_shadow" not in runtime_metadata


def test_completed_manifest_and_artifact_metadata_share_contract_fields(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    optimization_context = {
        "optimization_lane": "baseline",
        "optimization_pack_id": "pack_1",
        "compare_baseline_run_id": "run_old",
        "compare_baseline_artifact_id": "artifact_old",
        "compare_baseline_manifest_path": "runtime_data/training_runs/old/manifest.json",
        "compare_baseline_source": "registry",
        "optimization_summary_line": "优化类型=基线续训",
        "selection_reuse_run_id": "run_old",
        "selection_reuse_required": True,
        "selection_reuse_summary_line": "选股池=复用 run_id=run_old",
    }
    compatibility_signature = {"algo": "PPO", "observation_profile": "d1_observation_v9_sector13"}
    challenger_compare_summary = {"quality_gate_passed": True, "status": "ready"}
    promotion_decision = {"decision": "promote", "promoted": True}

    artifact_metadata = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="stable",
        run_id="run_1",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={"learning_rate": 0.0003},
        broad_stats={"symbols": 2},
        fine_stats={"symbols": 1},
        manifest_path=manifest_path,
        training_mode="self_bootstrap_continue",
        parent_artifact_id="parent_1",
        parent_trader_type="stable",
        incumbent_artifact_id_before_run="incumbent_1",
        optimization_context=optimization_context,
        compatibility_signature=compatibility_signature,
        shadow_reset_policy={"enabled": False},
        training_budget_effective={"stage1_timesteps": 64},
        curriculum_window_plan={"mode": "single"},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=1.25,
        compare_score_formula={"weights": {}},
        promotion_decision=promotion_decision,
        quality_gate={"passed": True},
        evidence_gate={"passed": True},
        warm_start={"mode": "scratch"},
        disable_incumbent_resolution=False,
    )
    manifest_metadata: dict[str, Any] = {}
    runtime_metadata: dict[str, Any] = {}
    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=tmp_path / "learning_fields_shadow.json",
        learning_fields_shadow_summary={"status": "ready", "symbol_count": 2},
        training_mode="self_bootstrap_continue",
        parent_artifact_id="parent_1",
        parent_trader_type="stable",
        incumbent_artifact_id_before_run="incumbent_1",
        optimization_context=optimization_context,
        compatibility_signature=compatibility_signature,
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=1.25,
        promotion_decision=promotion_decision,
        bootstrap_incumbent_decision={"reason": "registry_mainline"},
        disable_incumbent_resolution=False,
    )

    shared_fields = [
        "training_mode",
        "parent_artifact_id",
        "parent_trader_type",
        "incumbent_artifact_id_before_run",
        "optimization_context",
        "optimization_lane",
        "optimization_pack_id",
        "compare_baseline_run_id",
        "compare_baseline_artifact_id",
        "compare_baseline_source",
        "optimization_summary_line",
        "selection_reuse_run_id",
        "selection_reuse_required",
        "selection_reuse_summary_line",
        "model_compatibility_signature",
        "compare_summary",
        "compare_score",
        "promotion_decision",
        "disable_incumbent_resolution",
    ]
    for field in shared_fields:
        assert manifest_metadata[field] == artifact_metadata[field]

    assert manifest_metadata["compare_baseline_manifest_path"] == optimization_context["compare_baseline_manifest_path"]
    assert "compare_baseline_manifest_path" not in artifact_metadata
    assert manifest_metadata["bootstrap_incumbent_decision"] == {"reason": "registry_mainline"}
    assert "bootstrap_incumbent_decision" not in artifact_metadata
    assert runtime_metadata["compare_score"] == manifest_metadata["compare_score"]
    assert runtime_metadata["promotion_decision"] == manifest_metadata["promotion_decision"]


def test_completed_manifest_and_artifact_metadata_include_periodic_scratch_challenger_fields(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    optimization_context = {
        "optimization_lane": "baseline",
        "optimization_pack_id": "pack_1",
        "compare_baseline_run_id": "run_old",
        "compare_baseline_artifact_id": "artifact_old",
        "compare_baseline_manifest_path": "runtime_data/training_runs/old/manifest.json",
        "compare_baseline_source": "registry",
        "optimization_summary_line": "优化类型=基线续训",
        "selection_reuse_run_id": None,
        "selection_reuse_required": False,
        "selection_reuse_summary_line": "选股池=独立采样",
        "training_release_lane": "periodic_scratch_challenger",
        "scratch_challenger_cycle_id": "psc_20260509",
        "scratch_challenger_schedule_mode": "periodic",
        "scratch_challenger_expected_container": "scheduler_iofast",
        "scratch_challenger_replace_gate_version": "unified_champion_replace_gate_v1",
        "scratch_challenger_parent_incumbent_artifact_id": "artifact_old",
        "scratch_challenger_parent_incumbent_run_id": "run_old",
    }

    artifact_metadata = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="stable",
        run_id="run_1",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={"learning_rate": 0.0003},
        broad_stats={"symbols": 2},
        fine_stats={"symbols": 1},
        manifest_path=manifest_path,
        training_mode="scratch_no_continue",
        parent_artifact_id="",
        parent_trader_type="",
        incumbent_artifact_id_before_run="artifact_old",
        optimization_context=optimization_context,
        compatibility_signature={"algo": "PPO"},
        shadow_reset_policy={"enabled": False},
        training_budget_effective={"stage1_timesteps": 64},
        curriculum_window_plan={"mode": "single"},
        challenger_compare_summary={"quality_gate_passed": True, "status": "ready"},
        challenger_compare_score=1.25,
        compare_score_formula={"weights": {}},
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        quality_gate={"passed": True},
        evidence_gate={"passed": True},
        warm_start={"mode": "scratch"},
        disable_incumbent_resolution=False,
    )
    manifest_metadata: dict[str, Any] = {}
    runtime_metadata: dict[str, Any] = {}
    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=tmp_path / "learning_fields_shadow.json",
        learning_fields_shadow_summary={"status": "ready", "symbol_count": 2},
        training_mode="scratch_no_continue",
        parent_artifact_id="",
        parent_trader_type="",
        incumbent_artifact_id_before_run="artifact_old",
        optimization_context=optimization_context,
        compatibility_signature={"algo": "PPO"},
        challenger_compare_summary={"quality_gate_passed": True, "status": "ready"},
        challenger_compare_score=1.25,
        promotion_decision={"decision": "keep_incumbent", "promoted": False},
        bootstrap_incumbent_decision={"reason": "registry_mainline"},
        disable_incumbent_resolution=False,
    )

    for field in [
        "training_release_lane",
        "scratch_challenger_cycle_id",
        "scratch_challenger_schedule_mode",
        "scratch_challenger_expected_container",
        "scratch_challenger_replace_gate_version",
        "scratch_challenger_parent_incumbent_artifact_id",
        "scratch_challenger_parent_incumbent_run_id",
    ]:
        assert manifest_metadata[field] == artifact_metadata[field]
        assert runtime_metadata[field] == artifact_metadata[field]


def test_run_receipt_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    progress_path = tmp_path / "runtime_data" / "tmp" / "rl_training_progress" / "run_1.json"
    start_payload = _build_run_receipt_start_payload(
        run_id="run_1",
        trader_type="stable",
        as_of_date="2026-04-25",
        window_days=90,
        seed=123,
        device="cpu",
        metadata={
            "observation_profile": "d1_observation_v9_sector13",
            "observation_profile_effective": "custom_from_d1_observation_v9_sector13",
            "observation_profile_status": "explicit_flag_override",
        },
        disable_dynamic_risk_scaling=False,
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
        enable_fundamental_requested=False,
        enable_fundamental_effective=False,
        enable_market_env_features_requested=True,
        enable_market_env_features_effective=True,
        enable_market_env_probe_features_requested=False,
        enable_market_env_probe_features_effective=False,
        vector_env_config={"enabled_effective": False},
        progress_path=progress_path,
        manifest_path=manifest_path,
    )
    finish_payload = _build_run_receipt_finish_payload(
        run_id="run_1",
        trader_type="stable",
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        manifest_path=manifest_path,
        artifact_id="artifact_1",
        quality_gate_passed=True,
        evidence_gate={"passed": True},
        eval_metrics={"positive_day_rate_mean": 0.5},
        promotion_decision={"decision": "promote"},
        bootstrap_incumbent_decision={"decision": "write_initial"},
        progress_path=progress_path,
    )
    exception_payload = _build_run_receipt_exception_payload(
        run_id="run_1",
        trader_type="stable",
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        error="boom",
        manifest_path=manifest_path,
        progress_path=progress_path,
    )

    assert list(start_payload.keys()) == [
        "run_id",
        "trader_type",
        "as_of_date",
        "window_days",
        "seed",
        "device",
        "observation_profile",
        "observation_profile_effective",
        "observation_profile_status",
        "disable_dynamic_risk_scaling",
        "stage1_timesteps",
        "stage2_timesteps",
        "eval_episodes",
        "enable_fundamental_requested",
        "enable_fundamental_effective",
        "enable_market_env_features_requested",
        "enable_market_env_features_effective",
        "enable_market_env_probe_features_requested",
        "enable_market_env_probe_features_effective",
        "enable_market_env_raw_facts_requested",
        "enable_market_env_raw_facts_effective",
        "enable_market_env_raw_breadth_requested",
        "enable_market_env_raw_breadth_effective",
        "vector_env",
        "progress_path",
        "manifest_path",
    ]
    assert start_payload["manifest_path"] == manifest_path.as_posix()
    assert start_payload["progress_path"] == progress_path.as_posix()
    assert start_payload["vector_env"] == {"enabled_effective": False}
    assert list(finish_payload.keys()) == [
        "run_id",
        "trader_type",
        "status",
        "started_at_utc",
        "finished_at_utc",
        "duration_sec",
        "manifest_path",
        "artifact_id",
        "quality_gate_passed",
        "evidence_gate",
        "eval",
        "promotion_decision",
        "bootstrap_incumbent_decision",
        "progress_path",
    ]
    assert finish_payload["status"] == "completed"
    assert finish_payload["quality_gate_passed"] is True
    assert list(exception_payload.keys()) == [
        "run_id",
        "trader_type",
        "status",
        "started_at_utc",
        "finished_at_utc",
        "duration_sec",
        "error",
        "manifest_path",
        "progress_path",
    ]
    assert exception_payload["status"] == "failed"
    assert exception_payload["error"] == "boom"


def test_serving_model_snapshots_metadata_preserves_contract_shape() -> None:
    payload = _build_serving_model_snapshots_metadata(
        status="skipped",
        reason="compare_summary_not_ready",
        trader_type="stable",
    )

    assert payload == {
        "status": "skipped",
        "reason": "compare_summary_not_ready",
        "trader_type": "stable",
    }


def test_serving_model_snapshots_metadata_helper_preserves_mirrored_fields() -> None:
    manifest_metadata: dict[str, Any] = {"run_id": "run_1"}
    runtime_metadata: dict[str, Any] = {"run_id": "run_1"}
    snapshot_sync_result = {
        "status": "skipped",
        "reason": "compare_summary_not_ready",
        "trader_type": "stable",
    }

    _apply_serving_model_snapshots_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        snapshot_sync_result=snapshot_sync_result,
    )

    assert manifest_metadata["serving_model_snapshots"] == snapshot_sync_result
    assert runtime_metadata["serving_model_snapshots"] == snapshot_sync_result


def test_serving_model_snapshots_metadata_helper_ignores_empty_payload() -> None:
    manifest_metadata: dict[str, Any] = {"run_id": "run_1"}
    runtime_metadata: dict[str, Any] = {"run_id": "run_1"}

    _apply_serving_model_snapshots_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        snapshot_sync_result={},
    )

    assert "serving_model_snapshots" not in manifest_metadata
    assert "serving_model_snapshots" not in runtime_metadata


def test_training_progress_payloads_preserve_contract_shape(tmp_path: Path) -> None:
    manifest_path = tmp_path / "runtime_data" / "training_runs" / "run_1" / "manifest.json"
    progress_path = tmp_path / "runtime_data" / "tmp" / "rl_training_progress" / "run_1.json"
    initial_payload = _build_initial_progress_payload(
        started_at_utc="2026-04-25T01:00:00Z",
        progress_path=progress_path,
        manifest_path=manifest_path,
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
    )
    reset_payload = _build_training_progress_reset_payload(
        updated_at_utc="2026-04-25T01:00:10Z",
        training_mode="scratch",
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
    )
    finish_payload = _build_training_progress_finish_payload(
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        stage1_steps=64,
        stage2_steps=32,
        eval_episodes=2,
        artifact_id="artifact_1",
        quality_gate_passed=True,
        evidence_gate={"passed": True},
        promotion_decision={"decision": "promote"},
        bootstrap_incumbent_decision={"decision": "write_initial"},
    )
    exception_payload = _build_training_progress_exception_payload(
        started_at_utc="2026-04-25T01:00:00Z",
        finished_at_utc="2026-04-25T01:01:00Z",
        duration_sec=60,
        stage1_steps=64,
        stage2_steps=32,
        error="boom",
    )

    assert list(initial_payload.keys()) == [
        "status",
        "stage",
        "started_at_utc",
        "progress_path",
        "manifest_path",
        "stages",
    ]
    assert initial_payload["manifest_path"] == manifest_path.as_posix()
    assert initial_payload["stages"]["stage1"] == {"timesteps_total": 64, "timesteps_done": 0}
    assert list(reset_payload.keys()) == ["status", "stage", "updated_at_utc", "training_mode", "overall", "stages"]
    assert reset_payload["overall"] == {"timesteps_total": 96, "timesteps_done": 0, "percent": 0.0}
    assert list(finish_payload.keys()) == [
        "status",
        "stage",
        "started_at_utc",
        "finished_at_utc",
        "duration_sec",
        "overall",
        "stage_progress",
        "stages",
        "artifact_id",
        "quality_gate_passed",
        "evidence_gate",
        "promotion_decision",
        "bootstrap_incumbent_decision",
    ]
    assert finish_payload["overall"] == {"timesteps_total": 96, "timesteps_done": 96, "percent": 100.0}
    assert finish_payload["stage_progress"] == {
        "timesteps_total": 96,
        "timesteps_done": 96,
        "percent": 100.0,
        "eta_sec": 0,
    }
    assert exception_payload["overall"] == {"timesteps_total": 96, "timesteps_done": None, "percent": None}
    assert exception_payload["stage_progress"] == {
        "timesteps_total": None,
        "timesteps_done": None,
        "percent": None,
        "eta_sec": None,
    }
    assert exception_payload["error"] == "boom"


def test_training_repeat_summary_preserves_contract_shape() -> None:
    repeat_plan = [
        {
            "repeat_index": 1,
            "repeat_seed_stride": 7,
            "seed": 100,
            "repeat_group_id": "group_1",
            "repeat_selection_mode": "new_pool",
        },
        {
            "repeat_index": 2,
            "repeat_seed_stride": 7,
            "seed": 107,
            "repeat_group_id": "group_1",
            "repeat_selection_mode": "same_pool",
        },
    ]
    repeat_results = [
        {
            "repeat_index": 1,
            "repeat_selection_mode": "new_pool",
            "result": {
                "success": True,
                "run_id": "run_1",
                "trader_type": "stable",
                "artifact_id": "artifact_1",
                "manifest_path": "/tmp/run_1/manifest.json",
                "metrics": {
                    "compare": {
                        "challenger_summary": {
                            "quality_gate_passed": True,
                            "evidence_gate_passed": True,
                            "profitability_after_fee": 0.01,
                            "profitability_mean": 0.02,
                        }
                    }
                },
                "evidence_gate": {"passed": True},
                "promotion_decision": {
                    "decision": "hold",
                    "challenger_compare_score": 1.0,
                },
            },
        },
        {
            "repeat_index": 2,
            "repeat_selection_mode": "same_pool",
            "result": {
                "success": True,
                "run_id": "run_2",
                "trader_type": "stable",
                "artifact_id": "artifact_2",
                "manifest_path": "/tmp/run_2/manifest.json",
                "metrics": {
                    "compare": {
                            "challenger_summary": {
                                "quality_gate_passed": True,
                                "evidence_gate_passed": True,
                                "profitability_after_fee": 0.03,
                                "profitability_mean": 0.04,
                            }
                    }
                },
                "evidence_gate": {"passed": True},
                "promotion_decision": {
                    "decision": "promote",
                    "challenger_compare_score": 2.0,
                },
            },
        },
    ]

    summary = summarize_training_repeat_results(
        repeat_plan=repeat_plan,
        repeat_results=repeat_results,
        primary_repeat_index=1,
    )

    assert list(summary.keys()) == [
        "repeat_runs_planned",
        "repeat_runs_completed",
        "repeat_seed_stride",
        "repeat_group_id",
        "base_seed",
        "primary_repeat_index",
        "primary_run_id",
        "primary_repeat_selection_mode",
        "latest_run_id",
        "latest_repeat_index",
        "latest_repeat_selection_mode",
        "best_repeat_index",
        "best_repeat_run_id",
        "best_repeat_net5",
        "repeat_selection_modes",
        "successful_runs",
        "quality_gate_passed_runs",
        "evidence_gate_passed_runs",
        "promoted_runs",
        "run_ids",
    ]
    assert summary["repeat_runs_planned"] == 2
    assert summary["repeat_runs_completed"] == 2
    assert summary["repeat_seed_stride"] == 7
    assert summary["repeat_group_id"] == "group_1"
    assert summary["base_seed"] == 100
    assert summary["primary_run_id"] == "run_1"
    assert summary["latest_run_id"] == "run_2"
    assert summary["best_repeat_index"] == 2
    assert summary["best_repeat_run_id"] == "run_2"
    assert summary["best_repeat_net5"] == 0.03
    assert summary["repeat_selection_modes"] == ["new_pool", "same_pool"]
    assert summary["successful_runs"] == 2
    assert summary["quality_gate_passed_runs"] == 2
    assert summary["evidence_gate_passed_runs"] == 2
    assert summary["promoted_runs"] == 1
    assert summary["run_ids"] == ["run_1", "run_2"]


def test_rl_training_runtime_records_dummy_vector_env_manifest(tmp_path: Path, monkeypatch) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": ["000001.SZ", "000002.SZ"]},
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "vector_env_enabled": True,
            "vector_env_backend": "dummy",
            "vector_env_num_envs": 2,
            "vector_env_mode": "diagnostic_only",
        },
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


def test_rl_training_runtime_manifest_records_sector_env_calibration_snapshot(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    class _FakeSectorProvider:
        def __init__(self, udm) -> None:  # noqa: ANN001
            self._udm = udm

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
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot",
        lambda **kwargs: {
            "ready": True,
            "status": "ready",
            "reason": "",
            "model_version_id": "sector_env_v_test",
            "artifact_path": "runtime_data/sector_env_training_runs/sector_env_v_test/manifest.json",
            "calibration": {"heat_strength_high": 0.3},
            "source": "runtime_data/sector_env_model_last.json",
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.d1_observation_preflight_service.run_d1_observation_preflight",
        lambda **kwargs: {
            "status": "success",
            "reason": "",
            "latest_complete_trade_date": "2025-12-31",
        },
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": True,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert bool((meta or {}).get("sector_env_calibration_ready")) is True
    assert str((meta or {}).get("sector_env_calibration_status") or "") == "ready"
    assert str((meta or {}).get("sector_env_model_version_id") or "") == "sector_env_v_test"
    assert str((meta or {}).get("sector_env_calibration_source") or "") == "runtime_data/sector_env_model_last.json"


def test_rl_training_runtime_clamps_risk_pressure_reward_scale_in_formal_mode(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "formal",
            "risk_pressure_reward_scale": 1.0,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_requested") or 0.0) == 1.0
    assert float((meta or {}).get("formal_risk_pressure_reward_scale_cap") or 0.0) == 0.30
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == 0.30
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == 0.30
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 0.30
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == "clamped_to_formal_cap"
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == "formal_training_caps_runtime_reward_shaping"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_source") or "") == "schedule_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_value") or "") == "formal"


def test_rl_training_runtime_keeps_small_risk_pressure_reward_scale_in_formal_mode(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "formal",
            "risk_pressure_reward_scale": 0.30,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == 0.30
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == 0.30
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 0.30


def test_rl_training_runtime_persists_holding_style_reward_params(tmp_path: Path, monkeypatch) -> None:
    _install_fast_training_stub(monkeypatch)
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = [f"{i:06d}.SZ" for i in range(1, 4)]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        json.dumps({"candidate_symbols_by_trader": {"stable": symbols}}) + "\n",
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "as_of_date": "2025-08-01",
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "enable_market_env_features": False,
            "enable_stock_behavior_features": False,
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 64,
            "stage2_timesteps": 32,
            "eval_episodes": 2,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 42,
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


def test_rl_training_runtime_promotes_initial_incumbent_and_writes_registry(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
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
        "zservices.training.rl_training_runtime._evaluate_registry_write_gate",
        lambda **_kwargs: {
            "allowed": True,
            "status": "allowed",
            "reason": "forced_allowed_for_registry_write_test",
            "compare_summary_status": "ready",
        },
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "cold_start_stage1_timesteps": 48,
            "cold_start_stage2_timesteps": 24,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 7,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    registry_path = Path(str((meta or {}).get("incumbent_registry_path") or ""))
    assert str((meta or {}).get("training_mode") or "") == "scratch"
    assert int((meta or {}).get("stage1_timesteps_effective") or 0) == 48
    assert int((meta or {}).get("stage2_timesteps_effective") or 0) == 24
    assert str(registry_path).strip()
    assert registry_path.is_file()
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert list(stable_row.keys()) == [
        "artifact_id",
        "trader_type",
        "as_of_date",
        "manifest_path",
        "signature",
        "summary",
        "compare_score",
        "promotion_decision",
        "updated_at_utc",
    ]
    assert str(stable_row.get("artifact_id") or "") == str(res.get("artifact_id") or "")
    assert str(stable_row.get("trader_type") or "") == "stable"
    assert str(stable_row.get("manifest_path") or "") == Path(str(res.get("manifest_path"))).as_posix()
    assert isinstance(stable_row.get("signature"), dict)
    assert isinstance(stable_row.get("summary"), dict)
    assert isinstance(stable_row.get("promotion_decision"), dict)
    assert isinstance(stable_row.get("compare_score"), float)
    assert str(stable_row.get("updated_at_utc") or "").endswith("Z")
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((decision or {}).get("decision") or "") == "promote_initial_incumbent"
    assert bool((decision or {}).get("promoted")) is True


def test_runtime_registry_lock_paths_are_stable(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    assert _build_incumbent_registry_lock_path(runtime_dir).as_posix().endswith(
        "runtime_data/tmp/locks/trader_rl_incumbent_registry.lock"
    )
    assert _build_bootstrap_incumbent_registry_lock_path(runtime_dir).as_posix().endswith(
        "runtime_data/tmp/locks/trader_rl_bootstrap_incumbent_registry.lock"
    )


def test_acquire_runtime_process_lock_with_retry_retries_until_available(monkeypatch, tmp_path: Path) -> None:
    from zservices.training import rl_training_runtime as mod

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
    monkeypatch.setattr(mod.time, "sleep", lambda *_args, **_kwargs: None)
    lock = _acquire_runtime_process_lock_with_retry(
        path=tmp_path / "runtime_data" / "tmp" / "locks" / "x.lock",
        timeout_seconds=0.01,
        poll_seconds=0.0,
    )

    assert calls["count"] == 3
    assert isinstance(lock, _DummyLock)


def test_rl_training_runtime_reuses_incumbent_with_continue_settings(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    data_root, runtime_dir, symbols, first = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "seed": 11,
        },
    )
    first_manifest_path, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path,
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
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "continue_stage1_scale": 0.5,
            "continue_stage2_scale": 0.5,
            "continue_lr_scale": 0.25,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 12,
        },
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
    frame = pd.DataFrame(
        {
            "open": [10.0] * 30,
            "high": [10.0] * 30,
            "low": [10.0] * 30,
            "close": [10.0] * 30,
            "volume": [1000.0] * 30,
        },
        index=pd.date_range("2026-01-01", periods=30, freq="D"),
    )

    def _fake_pick_symbols_with_data(**kwargs):  # noqa: ANN001
        pool = [str(s) for s in list(kwargs.get("pool") or []) if str(s)]
        loaded = pool[: int(kwargs.get("max_loaded") or len(pool) or 0)]
        return loaded, {sym: frame.copy() for sym in loaded}, {"pool_size": len(pool), "loaded": len(loaded)}

    monkeypatch.setattr("zservices.training.rl_training_runtime._pick_symbols_with_data", _fake_pick_symbols_with_data)

    data_root, runtime_dir, symbols, first = _run_training_fixture(
        tmp_path,
        extra_metadata={
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "seed": 21,
        },
    )
    first_manifest_path, first_manifest = _load_manifest_from_result(first)
    _write_incumbent_registry(
        runtime_dir,
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path,
        promotion_decision={
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "test_seed_registry_bootstrap",
        },
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.ModelArtifactStore.load_model",
        lambda self, *, artifact_id: (_ for _ in ()).throw(RuntimeError("fixture_load_failed")),
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "continue_stage1_scale": 0.5,
            "continue_stage2_scale": 0.5,
            "continue_lr_scale": 0.25,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 22,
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
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"opportunistic":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    first = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 21,
        },
    )
    assert first.get("success") is True
    _, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type="opportunistic",
        run_result=first,
        manifest=first_manifest,
        as_of_date="2026-03-24",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 22,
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
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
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


def test_rl_training_runtime_applies_opportunistic_reward_candidate_pack(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"opportunistic":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "regression",
            "mode": "regression",
            "optimization_lane": "reward_candidate",
            "optimization_pack_id": "opportunistic_reward_regression_v1",
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = dict((meta or {}).get("reward_params_effective") or {})
    pack_application = dict((meta or {}).get("reward_candidate_pack_application") or {})
    shaping = dict(reward_params.get("reward_shaping_config") or {})
    assert str((meta or {}).get("optimization_lane") or "") == "reward_candidate"
    assert str((meta or {}).get("optimization_pack_id") or "") == "opportunistic_reward_regression_v1"
    assert str(pack_application.get("status") or "") == "applied"
    assert "ent_coef" in list(pack_application.get("applied_algo_override_keys") or [])
    assert bool(shaping.get("enabled")) is True
    assert str(shaping.get("pack_id") or "") == "opportunistic_reward_regression_v1"
    weights = dict(shaping.get("multi_horizon_return_weights") or {})
    assert abs(float(weights.get("h10") or 0.0) - 0.45) < 1e-9


def test_rl_training_runtime_baseline_run_keeps_reward_candidate_shaping_disabled(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"opportunistic":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "formal",
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = dict((meta or {}).get("reward_params_effective") or {})
    shaping = dict(reward_params.get("reward_shaping_config") or {})
    assert not shaping
    assert str(((meta or {}).get("reward_candidate_pack_application") or {}).get("status") or "") in {"", "inactive"}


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
    assert "no_promotion_streak_exceeded" in list(policy.get("reasons") or [])
    assert "regression_streak_exceeded" in list(policy.get("reasons") or [])
    assert "quality_fail_streak_exceeded" in list(policy.get("reasons") or [])
    assert "fine_symbol_pool_overlap_below_min" in list(policy.get("reasons") or [])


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
    assert "forced_shadow_reset_candidate" in list(policy.get("reasons") or [])


def test_rl_training_runtime_uses_shadow_reset_candidate_without_overwriting_registry(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 21,
        },
    )
    assert first.get("success") is True
    _, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "shadow_reset_enabled": True,
            "shadow_reset_min_spacing_runs": 1,
            "shadow_reset_trigger_no_promotion_streak": 1,
            "shadow_reset_trigger_regression_streak": 1,
            "shadow_reset_trigger_quality_fail_streak": 1,
            "shadow_reset_stage1_timesteps": 30,
            "shadow_reset_stage2_timesteps": 14,
            "shadow_reset_trigger_fine_symbol_overlap_min": 1.0,
            "allow_stable_shadow_reset": True,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 22,
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    second_decision = (((second_manifest.get("metrics") or {}).get("compare") or {}).get("promotion_decision") or {})
    assert str((second_meta or {}).get("training_mode") or "") == "shadow_reset_candidate"
    assert int((second_meta or {}).get("stage1_timesteps_effective") or 0) == 30
    assert int((second_meta or {}).get("stage2_timesteps_effective") or 0) == 14
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_artifact_id_before_run") or "") == str(first.get("artifact_id") or "")
    assert bool(((second_meta or {}).get("shadow_reset_policy") or {}).get("triggered")) is True
    assert bool(((second_meta or {}).get("stable_shadow_reset_guard") or {}).get("explicit_opt_in")) is True
    assert str((second_decision or {}).get("reason") or "") == "shadow_reset_candidate_observation_only"
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")


def test_rl_training_runtime_blocks_stable_shadow_reset_without_explicit_opt_in(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 31,
        },
    )
    assert first.get("success") is True
    _, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(
        runtime_dir,
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "shadow_reset_enabled": True,
            "shadow_reset_min_spacing_runs": 1,
            "shadow_reset_trigger_no_promotion_streak": 1,
            "shadow_reset_trigger_regression_streak": 1,
            "shadow_reset_trigger_quality_fail_streak": 1,
            "shadow_reset_stage1_timesteps": 30,
            "shadow_reset_stage2_timesteps": 14,
            "shadow_reset_trigger_fine_symbol_overlap_min": 1.0,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 32,
        },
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

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 41,
        },
    )
    assert first.get("success") is True
    first_manifest_path, first_manifest = _load_manifest_from_result(first)
    registry_path = _write_incumbent_registry(runtime_dir, trader_type="stable", run_result=first, manifest=first_manifest)
    registry_path.write_text(
        json.dumps({"schema_version": 1, "updated_at_utc": "2026-03-18T00:00:00Z", "incumbents": {}}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    fallback_candidate = _build_incumbent_registry_row(
        trader_type="stable",
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path,
        as_of_date="2026-03-18",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: dict(fallback_candidate),
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 42,
            "schedule_mode": "formal",
        },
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
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
            "schedule_mode": "smoke",
            "risk_pressure_reward_scale": 1.0,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    reward_params = (meta or {}).get("reward_params_effective") if isinstance(meta, dict) else {}
    assert float((meta or {}).get("risk_pressure_reward_scale_requested") or 0.0) == 1.0
    assert float((meta or {}).get("risk_pressure_reward_scale_effective") or 0.0) == 1.0
    assert float((meta or {}).get("risk_pressure_reward_scale") or 0.0) == 1.0
    assert float((reward_params or {}).get("risk_pressure_reward_scale") or 0.0) == 1.0
    assert str((meta or {}).get("reward_shaping_guardrail_status") or "") == "inactive"
    assert str((meta or {}).get("reward_shaping_guardrail_reason") or "") == "non_formal_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_source") or "") == "schedule_mode"
    assert str((meta or {}).get("reward_shaping_guardrail_mode_value") or "") == "smoke"


def test_rl_training_runtime_ignores_bootstrap_registry_when_no_formal_incumbent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)


def test_rl_training_runtime_smoke_mode_keeps_requested_budget_even_when_continue_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 11,
        },
    )
    assert first.get("success") is True

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "cold_start_stage1_timesteps": 1000,
            "cold_start_stage2_timesteps": 500,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 12,
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
            "schedule_mode": "smoke",
        },
    )
    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "smoke_precheck"
    assert int((second_meta or {}).get("stage1_timesteps_requested") or 0) == 16
    assert int((second_meta or {}).get("stage2_timesteps_requested") or 0) == 8
    assert int((second_meta or {}).get("stage1_timesteps_effective") or 0) == 16
    assert int((second_meta or {}).get("stage2_timesteps_effective") or 0) == 8

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 31,
        },
    )

    assert first.get("success") is True
    first_manifest = json.loads(Path(str(first.get("manifest_path"))).read_text(encoding="utf-8"))
    first_meta = first_manifest.get("metadata") if isinstance(first_manifest, dict) else {}
    first_compare = (first_manifest.get("metrics") or {}).get("compare") if isinstance(first_manifest, dict) else {}
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    if registry_path.exists():
        registry_path.write_text('{"schema_version":1,"updated_at_utc":"2026-03-18T00:00:00Z","incumbents":{}}\n', encoding="utf-8")
    bootstrap_registry_path = _build_bootstrap_incumbent_registry_path(runtime_dir)
    bootstrap_registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-18T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": str(first.get("artifact_id") or ""),
                        "trader_type": "stable",
                        "as_of_date": "2026-03-18",
                        "manifest_path": str(first.get("manifest_path") or ""),
                        "signature": dict((first_meta or {}).get("model_compatibility_signature") or {}),
                        "summary": dict((first_compare or {}).get("challenger_summary") or {}),
                        "compare_score": float((first_compare or {}).get("challenger_score") or 0.0),
                        "bootstrap_decision": {
                            "decision": "skip_bootstrap_incumbent",
                            "recorded": False,
                            "reason": "bootstrap_registry_retired_from_mainline",
                        },
                        "updated_at_utc": "2026-03-18T00:00:00Z",
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 32,
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    assert str((second_meta or {}).get("training_mode") or "") == "scratch"
    assert str((second_meta or {}).get("parent_artifact_id") or "") == ""
    assert str((second_meta or {}).get("incumbent_candidate_source") or "") == "none"


def test_resolve_incumbent_candidate_ignores_bootstrap_and_uses_fallback_best(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    bootstrap_registry_path = _build_bootstrap_incumbent_registry_path(runtime_dir)
    bootstrap_registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-03-20T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "bootstrap_artifact",
                        "trader_type": "stable",
                        "manifest_path": "/tmp/bootstrap_manifest.json",
                        "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                        "compare_score": 0.12,
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: {
            "artifact_id": "fallback_artifact",
            "manifest_path": "/tmp/fallback_manifest.json",
            "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            "compare_score": 0.42,
        },
    )

    candidate, source = _resolve_incumbent_candidate(
        store=object(),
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
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: {
            "artifact_id": "fallback_artifact",
            "manifest_path": "/tmp/fallback_manifest.json",
            "signature": {
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                "action_space_family": "bucketed_target_position",
            },
            "compare_score": 0.42,
        },
    )

    candidate, source = _resolve_incumbent_candidate(
        store=object(),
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


def test_resolve_incumbent_candidate_filters_no_write_fallback_best(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    run_dir = runtime_dir / "training_runs" / "fallback_no_write"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "registry_write_enabled": False,
                    "observation_schema_lifecycle": "formal",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: {
            "artifact_id": "fallback_artifact",
            "manifest_path": str(manifest_path.as_posix()),
            "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
            "compare_score": 0.42,
        },
    )

    candidate, source = _resolve_incumbent_candidate(
        store=object(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert candidate is None
    assert str(source) == "none"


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
    assert str(out.get("compare_baseline_source") or "") == "none"
    assert str(out.get("compare_baseline_excluded_reason") or "") == "historical_fallback_incumbent_excluded_from_compare"
    assert str(out.get("scratch_challenger_parent_incumbent_artifact_id") or "") == ""
    assert str(out.get("scratch_challenger_parent_incumbent_run_id") or "") == ""


def test_rl_training_runtime_excludes_fallback_incumbent_from_compare_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"
    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"opportunistic":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )

    first = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 21,
        },
    )
    assert first.get("success") is True
    first_manifest_path, first_manifest = _load_manifest_from_result(first)
    fallback_candidate = _build_incumbent_registry_row(
        trader_type="opportunistic",
        run_result=first,
        manifest=first_manifest,
        manifest_path=first_manifest_path,
        as_of_date="2026-03-24",
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime.find_best_incumbent_model",
        lambda *args, **kwargs: dict(fallback_candidate),
    )

    second = run_scheduled_trader_rl_training_job(
        trader_type="opportunistic",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 22,
            "schedule_mode": "smoke",
            "registry_write_enabled": False,
            "training_release_lane": "research_only",
            "request_purpose": "optuna_research",
            "disable_incumbent_continue": True,
            "optimization_lane": "algo_tune",
            "optimization_pack_id": "opportunistic_algo_tune_fallback_compare_cut",
        },
    )

    assert second.get("success") is True
    second_manifest = json.loads(Path(str(second.get("manifest_path"))).read_text(encoding="utf-8"))
    second_meta = second_manifest.get("metadata") if isinstance(second_manifest, dict) else {}
    compare_guard = (second_meta or {}).get("compare_incumbent_guard") if isinstance(second_meta, dict) else {}
    promotion_decision = (second_meta or {}).get("promotion_decision") if isinstance(second_meta, dict) else {}
    compare_metrics = (
        ((second_manifest.get("metrics") or {}).get("compare") or {}) if isinstance(second_manifest, dict) else {}
    )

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
                        "summary": {"profitability_after_fee": 0.46},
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
        store=object(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "registry"
    summary = (candidate or {}).get("summary") if isinstance(candidate, dict) else {}
    assert isinstance(summary, dict)
    windows = summary.get("trader_window_eval_summaries") if isinstance(summary.get("trader_window_eval_summaries"), dict) else {}
    assert float(((windows.get("window_20d") or {}).get("profitability_after_fee")) or 0.0) == pytest.approx(0.12)
    bands = summary.get("trader_window_band_eval_summaries") if isinstance(summary.get("trader_window_band_eval_summaries"), dict) else {}
    assert float(((bands.get("band_20d") or {}).get("profitability_after_fee")) or 0.0) == pytest.approx(0.15)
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
        store=object(),
        runtime_dir=runtime_dir,
        trader_type="stable",
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
        compare_cfg={},
    )

    assert str(source) == "registry"
    summary = (candidate or {}).get("summary") if isinstance(candidate, dict) else {}
    bands = summary.get("trader_window_band_eval_summaries") if isinstance(summary.get("trader_window_band_eval_summaries"), dict) else {}
    assert float(((bands.get("band_10d") or {}).get("profitability_after_fee")) or 0.0) == pytest.approx(0.08)
    assert float(((bands.get("band_20d") or {}).get("profitability_after_fee")) or 0.0) == pytest.approx(0.12)
    assert float(((bands.get("band_60d") or {}).get("profitability_after_fee")) or 0.0) == pytest.approx(0.18)
    assert str(((bands.get("band_20d") or {}).get("profitability_after_fee_source")) or "") == "band_mean[20d]_manifest_backfill"


def test_resolve_forced_continue_candidate_reads_manifest_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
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
    assert float(candidate.get("compare_score") or 0.0) == pytest.approx(1.23)


def test_resolve_forced_continue_candidate_rejects_incompatible_signature(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        '{"metadata":{"model_compatibility_signature":{"observation_schema_version":"d1_observation_v2"}}}\n',
        encoding="utf-8",
    )

    candidate, source = _resolve_forced_continue_candidate(
        meta={
            "force_continue_artifact_id": "artifact_y",
            "force_continue_manifest_path": str(manifest_path),
        },
        required_signature={"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
    )

    assert candidate is None
    assert source == "forced_continue_incompatible"

    meta2 = {
        'algo_overrides': {
            'gamma': 0.995,
            'ent_coef': 0.01,
            'learning_rate': 0.0002,
            'gae_lambda': 0.92,
            'vf_coef': 0.7,
            'max_grad_norm': 0.8,
            'clip_range': 0.15,
            'n_epochs': 8,
            'n_steps': 1024,
            'batch_size': 128,
        }
    }
    _algo_cls2, algo_cfg2 = _select_algo(
        'stable',
        meta=meta2,
    )
    assert abs(float(algo_cfg2['gamma']) - 0.995) < 1e-9
    assert abs(float(algo_cfg2['ent_coef']) - 0.01) < 1e-9
    assert abs(float(algo_cfg2['learning_rate']) - 0.0002) < 1e-12
    assert abs(float(algo_cfg2['gae_lambda']) - 0.92) < 1e-9
    assert abs(float(algo_cfg2['vf_coef']) - 0.7) < 1e-9
    assert abs(float(algo_cfg2['max_grad_norm']) - 0.8) < 1e-9
    assert abs(float(algo_cfg2['clip_range']) - 0.15) < 1e-9
    assert int(algo_cfg2['n_epochs']) == 8
    assert int(algo_cfg2['n_steps']) == 1024
    assert int(algo_cfg2['batch_size']) == 128
    contract2 = meta2.get("algo_override_contract") if isinstance(meta2.get("algo_override_contract"), dict) else {}
    assert str(contract2.get("status") or "") == "all_accepted"
    assert "clip_range" in list(contract2.get("accepted_keys") or [])
    assert "n_epochs" in list(contract2.get("accepted_keys") or [])

    meta3 = {
        'algo_overrides': {
            'gamma': 1.2,
            'ent_coef': -0.1,
            'learning_rate': 0.0,
            'gae_lambda': 1.5,
            'vf_coef': -1,
            'max_grad_norm': 0.0,
            'clip_range': 2.0,
            'n_epochs': 0,
            'n_steps': 1,
            'batch_size': 2,
            'policy_kwargs': {'net_arch': [64, 64]},
        }
    }
    _algo_cls3, algo_cfg3 = _select_algo(
        'stable',
        meta=meta3,
    )
    assert abs(float(algo_cfg3['gamma']) - 0.99) < 1e-9
    assert abs(float(algo_cfg3['ent_coef']) - 0.005) < 1e-9
    assert 'learning_rate' not in algo_cfg3
    assert 'gae_lambda' not in algo_cfg3
    assert 'vf_coef' not in algo_cfg3
    assert 'max_grad_norm' not in algo_cfg3
    assert 'clip_range' not in algo_cfg3
    assert 'n_epochs' not in algo_cfg3
    assert 'n_steps' not in algo_cfg3
    assert 'batch_size' not in algo_cfg3
    contract3 = meta3.get("algo_override_contract") if isinstance(meta3.get("algo_override_contract"), dict) else {}
    assert str(contract3.get("status") or "") == "all_rejected"
    assert "policy_kwargs" in dict(contract3.get("rejected_overrides") or {})
    assert str(((contract3.get("rejected_overrides") or {}).get("policy_kwargs") or {}).get("reason") or "") == "not_in_formal_allowlist"

    meta4 = {'algo_overrides': {'clip_range': 0.1, 'n_steps': 64, 'learning_rate': 0.0003}}
    algo_cls4, algo_cfg4 = _select_algo(
        'opportunistic',
        meta=meta4,
    )
    assert algo_cls4.__name__ == 'PPO'
    assert abs(float(algo_cfg4['clip_range']) - 0.1) < 1e-9
    assert int(algo_cfg4['n_steps']) == 64
    assert abs(float(algo_cfg4['learning_rate']) - 0.0003) < 1e-12
    contract4 = meta4.get("algo_override_contract") if isinstance(meta4.get("algo_override_contract"), dict) else {}
    assert str(contract4.get("status") or "") == "all_accepted"
    assert "clip_range" in list(contract4.get("accepted_keys") or [])

    meta5 = {"algo_family_override": "ppo"}
    algo_cls5, algo_cfg5 = _select_algo(
        'opportunistic',
        meta=meta5,
    )
    assert algo_cls5.__name__ == 'PPO'
    assert abs(float(algo_cfg5['gamma']) - 0.99) < 1e-9
    assert abs(float(algo_cfg5['ent_coef']) - 0.02) < 1e-9
    assert str(meta5.get("algo_family_effective") or "") == "ppo"


def test_rl_training_runtime_defaults_universe_to_stock_pool_and_restricts_candidates(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    all_symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in all_symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: ["000001.SZ", "000002.SZ"],
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: ["000001.SZ", "000002.SZ"],
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = manifest.get("selection") if isinstance(manifest, dict) else {}
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    filters = (meta.get("selection_pool_filters") or {}) if isinstance(meta, dict) else {}

    assert selection.get("universe_source") == "stock_pool_manager"
    assert int(selection.get("universe_symbol_count") or 0) == 2
    assert set(selection.get("broad_symbols") or []) <= {"000001.SZ", "000002.SZ"}
    assert set(selection.get("fine_symbols") or []) <= {"000001.SZ", "000002.SZ"}
    assert int((filters.get("candidate_formal_stock_pool") or {}).get("removed_count") or 0) == 1


def test_rl_training_runtime_fails_when_fine_candidate_pool_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(
        tmp_path,
        candidate_symbols_by_trader={"stable": []},
    )
    frame = pd.DataFrame(
        {
            "open": [10.0] * 30,
            "high": [10.0] * 30,
            "low": [10.0] * 30,
            "close": [10.0] * 30,
            "volume": [1000.0] * 30,
        },
        index=pd.date_range("2026-01-01", periods=30, freq="D"),
    )

    def _fake_pick_symbols_with_data(**kwargs):  # noqa: ANN001
        pool = [str(s) for s in list(kwargs.get("pool") or []) if str(s)]
        loaded = pool[: int(kwargs.get("max_loaded") or len(pool) or 0)]
        return loaded, {sym: frame.copy() for sym in loaded}, {"pool_size": len(pool), "loaded": len(loaded)}

    monkeypatch.setattr("zservices.training.rl_training_runtime._pick_symbols_with_data", _fake_pick_symbols_with_data)

    with pytest.raises(RuntimeError, match="candidate_pool_missing_or_empty"):
        run_scheduled_trader_rl_training_job(
            trader_type="stable",
            window_days=90,
            trigger_source="test",
            extra_metadata={
                "runtime_dir": str(runtime_dir),
                "data_root": str(data_root),
                "universe_symbols": symbols,
                "enable_sector_features": False,
                "enable_cyq_features": False,
                "max_broad_symbols": 2,
                "max_fine_symbols": 2,
                "stage1_timesteps": 24,
                "stage2_timesteps": 12,
                "eval_episodes": 1,
                "window_size": 20,
                "initial_balance": 10_000.0,
                "seed": 123,
            },
        )


def test_rl_training_runtime_reuse_artifact_requires_fine_symbols(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_root, runtime_dir, symbols = _prepare_training_runtime_fixture(tmp_path)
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
        index=pd.date_range("2026-01-01", periods=30, freq="D"),
    )

    def _fake_load_fixed_symbols_with_data(**kwargs):  # noqa: ANN001
        syms = [str(s) for s in list(kwargs.get("symbols") or []) if str(s)]
        return syms, {sym: frame.copy() for sym in syms}, {"pool_size": len(syms), "loaded": len(syms)}

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_fixed_symbols_with_data",
        _fake_load_fixed_symbols_with_data,
    )

    with pytest.raises(RuntimeError, match="selection_artifact_missing_fine_symbols"):
        run_scheduled_trader_rl_training_job(
            trader_type="stable",
            window_days=90,
            trigger_source="test",
            extra_metadata={
                "runtime_dir": str(runtime_dir),
                "data_root": str(data_root),
                "universe_symbols": symbols,
                "selection_artifact_path": str(selection_path),
                "enable_sector_features": False,
                "enable_cyq_features": False,
                "max_broad_symbols": 2,
                "max_fine_symbols": 2,
                "stage1_timesteps": 24,
                "stage2_timesteps": 12,
                "eval_episodes": 1,
                "window_size": 20,
                "initial_balance": 10_000.0,
                "seed": 124,
            },
        )


def test_rl_training_runtime_can_reuse_selection_artifact_for_pure_seed_compare(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        "{\"candidate_symbols_by_trader\":{\"stable\":[\"000001.SZ\",\"000002.SZ\",\"000003.SZ\"]}}\n",
        encoding="utf-8",
    )

    common_meta = {
        "runtime_dir": str(runtime_dir),
        "data_root": str(data_root),
        "universe_symbols": symbols,
        "enable_sector_features": False,
        "enable_cyq_features": False,
        "max_broad_symbols": 3,
        "max_fine_symbols": 3,
        "stage1_timesteps": 64,
        "stage2_timesteps": 32,
        "eval_episodes": 2,
        "window_size": 20,
        "initial_balance": 10_000.0,
    }

    res_a = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={**common_meta, "seed": 123},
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
        extra_metadata={
            **common_meta,
            "seed": 7,
            "optimization_lane": "algo_tune",
            "selection_reuse_run_id": run_id_a,
            "selection_reuse_required": True,
            "compare_baseline_run_id": run_id_a,
        },
    )
    assert res_b.get("success") is True
    manifest_b = json.loads(Path(str(res_b.get("manifest_path"))).read_text(encoding="utf-8"))
    selection_b = manifest_b.get("selection") if isinstance(manifest_b.get("selection"), dict) else {}
    meta_b = manifest_b.get("metadata") if isinstance(manifest_b.get("metadata"), dict) else {}
    compare_b = ((manifest_b.get("metrics") or {}).get("compare") or {}) if isinstance(manifest_b, dict) else {}
    optimization_context_b = (
        compare_b.get("optimization_context") if isinstance(compare_b.get("optimization_context"), dict) else {}
    )

    assert selection_a.get("broad_symbols_hash") == selection_b.get("broad_symbols_hash")
    assert selection_a.get("fine_symbols_hash") == selection_b.get("fine_symbols_hash")
    assert selection_b.get("selection_mode") == "reused_artifact"
    assert selection_b.get("selection_reuse_run_id") == run_id_a
    assert (meta_b.get("selection_control") or {}).get("mode") == "reused_artifact"
    assert str(meta_b.get("selection_reuse_run_id") or "") == run_id_a
    assert bool(meta_b.get("selection_reuse_required")) is True
    assert "选股池=复用" in str(meta_b.get("selection_reuse_summary_line") or "")
    assert str(meta_b.get("compare_baseline_run_id") or "") == run_id_a
    assert str(meta_b.get("compare_baseline_source") or "") == "selection_reuse_control"
    assert str(optimization_context_b.get("selection_reuse_run_id") or "") == run_id_a
    assert bool(optimization_context_b.get("selection_reuse_required")) is True


def test_rl_training_runtime_prioritizes_trader_candidate_order_for_stage2(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        json.dumps(
            {
                "candidate_symbols_by_trader": {
                    "stable": ["000004.SZ", "000003.SZ", "000002.SZ", "000001.SZ"]
                }
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_data._load_universe_symbols_from_stock_pool",
        lambda: list(symbols),
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 4,
            "max_fine_symbols": 2,
            "fine_selection_priority_mode": "candidate_order_prefix_then_seeded_backfill",
            "fine_selection_priority_ratio": 1.0,
            "fine_selection_min_ordered_count": 2,
            "fine_selection_backfill_shuffle": True,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = manifest.get("selection") if isinstance(manifest, dict) else {}
    fine_stats = selection.get("fine_data_stats") if isinstance(selection, dict) else {}
    selection_artifact_path = Path(str((manifest.get("metadata") or {}).get("selection_artifact_path") or ""))
    artifact = json.loads(selection_artifact_path.read_text(encoding="utf-8"))

    assert artifact.get("fine_symbols") == ["000004.SZ", "000003.SZ"]
    assert str(fine_stats.get("priority_mode") or "") == "candidate_order_prefix_then_seeded_backfill"
    assert bool(fine_stats.get("preserve_candidate_order")) is True
    assert int(fine_stats.get("ordered_prefix_loaded") or 0) == 2
    assert (selection.get("fine_selection_policy") or {}).get("mode") == "candidate_order_prefix_then_seeded_backfill"


def test_rl_training_runtime_manifest_records_candidate_snapshot_facts(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    candidate_path = runtime_dir / "candidate_symbols_by_trader__partial_stable__demo.json"
    candidate_path.write_text(
        json.dumps(
            {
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
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "candidate_snapshot_path": str(candidate_path),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 32,
            "stage2_timesteps": 16,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    selection = manifest.get("selection") if isinstance(manifest, dict) else {}

    assert str(selection.get("candidate_snapshot_name") or "") == candidate_path.name
    assert str(selection.get("candidate_snapshot_as_of_date") or "") == "2026-03-26"
    assert str(selection.get("candidate_generation_version_id") or "") == "baseline"
    assert bool(selection.get("candidate_snapshot_is_partial")) is True
    assert str(selection.get("candidate_snapshot_history_suffix") or "") == "partial_stable__demo"
    assert (selection.get("candidate_snapshot_trader_counts") or {}).get("stable") == 2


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
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "env_family": "seat_portfolio_v1",
            "seat_symbol_count": 2,
            "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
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

    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    first = symbols_payload.get("000001.SZ") or next(iter(symbols_payload.values()))
    assert isinstance(first, dict)
    assert str(first.get("env_family") or "") == "seat_portfolio_v1"
    assert isinstance(first.get("shadow_context_symbols"), list)
    assert len(list(first.get("shadow_context_symbols") or [])) >= 1
    assert "target_bucket_id" in first
    assert "target_bucket_ratio" in first


def test_rl_training_runtime_records_continuous_action_space_identity(tmp_path: Path) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "env_family": "seat_portfolio_v1",
            "action_space_family": "continuous_target_position",
            "seat_symbol_count": 2,
            "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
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

    shadow_path = Path(str((meta or {}).get("learned_fields_artifact_path") or ""))
    shadow = json.loads(shadow_path.read_text(encoding="utf-8"))
    symbols_payload = shadow.get("symbols") if isinstance(shadow.get("symbols"), dict) else {}
    first = symbols_payload.get("000001.SZ") or next(iter(symbols_payload.values()))
    assert isinstance(first, dict)
    assert str(first.get("env_family") or "") == "seat_portfolio_v1"
    assert "target_bucket_id" not in first
    assert "target_bucket_ratio" not in first
    assert "target_position_ratio_raw" in first


def test_rl_training_runtime_marks_action_diagnostics_degraded_when_action_space_summary_build_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ","000003.SZ"]}}\n',
        encoding="utf-8",
    )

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

    res = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "env_family": "seat_portfolio_v1",
            "action_space_family": "bucketed_target_position",
            "seat_symbol_count": 2,
            "seat_target_position_buckets": [0.0, 0.2, 0.4, 0.7, 0.9, 1.0],
            "max_broad_symbols": 3,
            "max_fine_symbols": 3,
            "stage1_timesteps": 16,
            "stage2_timesteps": 8,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 123,
        },
    )

    assert res.get("success") is True
    manifest = json.loads(Path(str(res.get("manifest_path"))).read_text(encoding="utf-8"))
    eval_metrics = (manifest.get("metrics") or {}).get("eval") if isinstance(manifest, dict) else {}
    action_diagnostics = (eval_metrics or {}).get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    assert str((action_diagnostics or {}).get("status") or "") == "degraded"
    assert "action_space_summary_build_failed:simulated_action_space_summary_failure" in list(
        (action_diagnostics or {}).get("errors") or []
    )
    diag_state = (
        (action_diagnostics or {}).get("diagnostics_state")
        if isinstance((action_diagnostics or {}).get("diagnostics_state"), dict)
        else {}
    )
    components = (diag_state or {}).get("components") if isinstance((diag_state or {}).get("components"), dict) else {}
    action_space_state = (
        (components or {}).get("action_space_summary")
        if isinstance((components or {}).get("action_space_summary"), dict)
        else {}
    )
    assert str((action_space_state or {}).get("status") or "") == "error"
    reward_report = (manifest.get("metadata") or {}).get("reward_decomposition_report") if isinstance(manifest, dict) else {}
    assert str((reward_report or {}).get("status") or "") == "degraded"
    reward_audit = (manifest.get("metadata") or {}).get("reward_knob_influence_audit") if isinstance(manifest, dict) else {}
    assert bool((reward_audit or {}).get("facts_only")) is True
    assert str((reward_audit or {}).get("status") or "") in {"ready", "degraded"}
    knob_snapshot = (reward_audit or {}).get("knob_snapshot") if isinstance((reward_audit or {}).get("knob_snapshot"), dict) else {}
    influence = (reward_audit or {}).get("influence_estimates") if isinstance((reward_audit or {}).get("influence_estimates"), dict) else {}
    ratios = (reward_audit or {}).get("relative_ratio_vs_profitability_abs") if isinstance((reward_audit or {}).get("relative_ratio_vs_profitability_abs"), dict) else {}
    assert "ent_coef" in knob_snapshot
    assert "turnover_proxy_estimate" in influence
    assert "holding_count_penalty_last_mean_vs_profitability_abs" in ratios
    assert "近似影响占比审计" in " ".join(str(x) for x in ((reward_audit or {}).get("limitations") or []))
    compare_summary = (manifest.get("metadata") or {}).get("compare_summary") if isinstance(manifest, dict) else {}
    assert str((compare_summary or {}).get("status") or "") == "degraded"
    compare = (manifest.get("metrics") or {}).get("compare") if isinstance(manifest, dict) else {}
    decision = (compare or {}).get("promotion_decision") if isinstance(compare, dict) else {}
    assert str((decision or {}).get("decision") or "") == "promote_initial_incumbent"
    assert bool((decision or {}).get("promoted")) is True
    assert str((decision or {}).get("reason") or "") == "forced_promote_for_registry_gate_test"
    meta = manifest.get("metadata") if isinstance(manifest, dict) else {}
    assert not str((meta or {}).get("incumbent_registry_path") or "").strip()
    registry_gate = (meta or {}).get("registry_write_gate") if isinstance(meta, dict) else {}
    assert bool((registry_gate or {}).get("allowed")) is False
    assert str((registry_gate or {}).get("reason") or "") == "compare_summary_not_ready"
    assert bool((meta or {}).get("registry_write_skipped")) is True
    assert str((meta or {}).get("registry_write_skip_reason") or "") == "compare_summary_not_ready"
    serving_snapshots = (meta or {}).get("serving_model_snapshots") if isinstance(meta, dict) else {}
    assert str((serving_snapshots or {}).get("status") or "") == "skipped"
    assert str((serving_snapshots or {}).get("reason") or "") == "compare_summary_not_ready"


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

    matched = [
        row
        for row in audit_events
        if str((row.get("kwargs") or {}).get("resource") or "") == "rl_training_registry_write_gate"
    ]
    assert matched
    details = (matched[-1].get("kwargs") or {}).get("details") if isinstance((matched[-1].get("kwargs") or {}).get("details"), dict) else {}
    assert str((details or {}).get("event") or "") == "registry_write_gate_blocked"
    assert str((details or {}).get("trace_id") or "") == "test-trace-id"
    gate = (details or {}).get("gate") if isinstance((details or {}).get("gate"), dict) else {}
    assert str((gate or {}).get("reason") or "") == "compare_summary_not_ready"


def test_rl_training_runtime_can_disable_continue_and_registry_writes(tmp_path: Path, monkeypatch) -> None:
    data_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "daily"
    runtime_dir = tmp_path / "runtime_data"

    symbols = ["000001.SZ", "000002.SZ"]
    for sym in symbols:
        _write_stock_daily_csv(data_root / f"{sym}_daily.csv", sym)

    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","000002.SZ"]}}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("zservices.training.rl_training_runtime.find_best_incumbent_model", lambda *args, **kwargs: None)

    first = run_scheduled_trader_rl_training_job(
        trader_type="stable",
        window_days=90,
        trigger_source="test",
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 11,
        },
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
        extra_metadata={
            "runtime_dir": str(runtime_dir),
            "data_root": str(data_root),
            "universe_symbols": symbols,
            "enable_sector_features": False,
            "enable_cyq_features": False,
            "max_broad_symbols": 2,
            "max_fine_symbols": 2,
            "stage1_timesteps": 24,
            "stage2_timesteps": 12,
            "eval_episodes": 1,
            "window_size": 20,
            "initial_balance": 10_000.0,
            "seed": 12,
            "disable_incumbent_continue": True,
            "registry_write_enabled": False,
        },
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
    assert str((second_decision or {}).get("release_gate_mode") or "") == "unified_champion_replace_gate_v1"
    assert "release_gate_passed" in dict(second_decision or {})
    second_summary = (second_decision or {}).get("challenger_compare_summary") if isinstance(second_decision, dict) else {}
    assert isinstance(second_summary, dict)
    assert "recent_profitability_after_fee" in second_summary
    assert int(second_summary.get("recent_horizon_window_days") or 0) > 0
    stable_row = _load_incumbent_registry_row(registry_path, "stable")
    assert str(stable_row.get("artifact_id") or "") == str(first.get("artifact_id") or "")
