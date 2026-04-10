import json
from argparse import Namespace
from pathlib import Path

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.run_rl_training_from_schedule import (
    _apply_style_divergence_manifest_metadata,
    _build_behavior_profile_from_style_metrics,
    _build_behavior_profile_summary_line,
    _build_training_preflight_summary,
    _build_style_divergence_report,
    _build_parallel_child_command,
    _role_contract_fields_for_trader,
    _build_trader_plan_context,
)


def _build_args(**overrides):
    payload = {
        "device": "cpu",
        "seed": 42,
        "reuse_selection_from_run_id": "",
        "compare_baseline_run_id": "",
        "force_disable_fundamental": False,
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "observation_schema_version": "",
        "allow_diagnostic_schedule": False,
        "smoke_eval_episodes": 1,
        "smoke_stage1_timesteps": 512,
        "smoke_stage2_timesteps": 256,
        "smoke_invalid_action_penalty": None,
        "trader_types": "stable,trend",
        "max_parallel_traders": 2,
    }
    payload.update(overrides)
    return Namespace(**payload)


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


def test_build_parallel_child_command_propagates_allow_diagnostic_schedule() -> None:
    args = _build_args(allow_diagnostic_schedule=True)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diag_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert "--allow-diagnostic-schedule" in out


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


def test_build_training_preflight_summary_uses_market_env_status_ready_when_ready_flag_absent() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {
                "status": "ready",
                "calendar_gap_days_vs_as_of_date": 1,
            },
            "market_env_cache_targets": {
                "index_symbols": ["000001.SH"],
                "lookback_days": 120,
            },
            "market_env_daily_facts": {
                "status": "ready",
                "success": True,
                "source": "existing_cache",
            },
        }
    )

    assert out["index_daily_status"] == "ready"
    assert out["market_env_ready"] is True
    assert out["market_env_status"] == "ready"
    assert out["market_env_effective_source"] == "existing_cache"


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


def test_main_parallel_parent_only_writes_active_task_on_start(monkeypatch, tmp_path, capsys) -> None:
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

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        lambda **kwargs: upserts.append(dict(kwargs)) or dict(kwargs.get("payload") or {}),
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        lambda **kwargs: removes.append(dict(kwargs)),
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_trader_locks", lambda **kwargs: ([], {}, None))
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
        assert kwargs.get("progress_callback") is None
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

    assert len(upserts) == 1
    payload = dict(upserts[0].get("payload") or {})
    assert payload["last_event"] == "batch_started"
    assert payload["progress_pct"] == 0.0
    assert payload["eta_seconds"] is None
    assert payload["targets"] == ["stable", "trend"]
    detail = dict(payload.get("last_event_detail") or {})
    summary = dict(detail.get("training_preflight_summary") or {})
    assert summary["index_daily_status"] == "ready"
    assert summary["market_env_ready"] is True
    assert summary["market_env_effective_source"] == "cache_hit"
    assert summary["ohlcv_prewarm_status"] == "ready"
    assert summary["ohlcv_prewarm_requested_symbols"] == 240
    assert summary["ohlcv_prewarm_loaded_symbols"] == 235
    assert len(removes) == 1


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

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        lambda **kwargs: upserts.append(dict(kwargs)) or dict(kwargs.get("payload") or {}),
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        lambda **kwargs: removes.append(dict(kwargs)),
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(
        mod,
        "run_scheduled_trader_rl_training_job",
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
    monkeypatch.setattr(
        mod,
        "run_scheduled_trader_rl_training_job",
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
        "ensure_active_market_env_daily_facts_ready",
        lambda **kwargs: {
            "ready": True,
            "status": "ready",
            "effective_source": "reused_cache",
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
    monkeypatch.setattr(
        mod,
        "run_scheduled_trader_rl_training_job",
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
    assert training_preflight["market_env_daily_facts"]["ready"] is True
    assert training_preflight["market_env_cache_targets"]["index_symbols"] == ["399006.SZ"]
    assert training_preflight["market_env_cache_targets"]["lookback_days"] == 160
    assert training_preflight["ohlcv_prewarm"]["status"] == "skipped"
    summary = dict(training_preflight.get("summary") or {})
    assert summary["market_env_ready"] is True
    assert summary["market_env_effective_source"] == "reused_cache"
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


def test_build_style_divergence_report_includes_topn_candidate_overlap(tmp_path) -> None:
    def _write_manifest(run_id: str, fine_symbols: list[str]) -> str:
        run_dir = tmp_path / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        selection_path = run_dir / "selection_symbols.json"
        selection_path.write_text(
            json.dumps({"fine_symbols": fine_symbols}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps({"metadata": {"selection_artifact_path": selection_path.as_posix()}}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return manifest_path.as_posix()

    manifest_a = _write_manifest("run_a", [f"A{i:03d}" for i in range(1, 81)])
    manifest_b = _write_manifest("run_b", [f"A{i:03d}" for i in range(1, 21)] + [f"B{i:03d}" for i in range(21, 81)])
    report = _build_style_divergence_report(
        batch_id="batch_topn",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": manifest_a,
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.5, "buy": 0.3, "sell": 0.2}}}},
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": manifest_b,
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.4, "buy": 0.3, "sell": 0.3}}}},
                },
            },
        },
    )

    pair = report["pairwise"][0]
    assert pair["trader_a"] == "explorer" or pair["trader_a"] == "trend"
    assert "fine_top20_jaccard" in pair
    assert pair["fine_top20_jaccard"] == 1.0
    assert 0.0 < float(pair["fine_top50_jaccard"]) < 1.0
    assert "fine_top20_jaccard" in report["summary"]


def test_build_style_divergence_report_sets_critical_alert_when_overlap_too_high() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_alert",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.40, "buy": 0.40, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.41, "buy": 0.39, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["summary"]["divergence_alert_level"] == "critical"
    reasons = report["summary"]["divergence_alert_reasons"]
    assert isinstance(reasons, list)
    assert any("avg_symbols_traded_overlap_high" in str(x) for x in reasons)


def test_role_contract_fields_for_trader_returns_documented_identity() -> None:
    opp = _role_contract_fields_for_trader("opportunistic")
    assert opp["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻型" in opp["role_identity"]
    assert "逆风更快收手" in opp["role_identity"]


def test_apply_style_divergence_manifest_metadata_writes_role_contract_fields(tmp_path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {}}, ensure_ascii=False) + "\n", encoding="utf-8")
    homo_path = tmp_path / "homo.json"
    homo_path.write_text(json.dumps({"ok": True}, ensure_ascii=False) + "\n", encoding="utf-8")

    ok = _apply_style_divergence_manifest_metadata(
        manifest_path=manifest_path,
        trader_type="opportunistic",
        batch_id="batch_1",
        as_of_date="2026-03-23",
        mode="formal",
        homo_path=homo_path,
        own_metrics={"manifest_path": manifest_path.as_posix()},
        pairs=[{"a": "opportunistic", "b": "trend", "action_rates_cosine": 0.99}],
    )

    assert ok is True
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = payload["metadata"]
    assert meta["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻型" in meta["role_identity"]
    assert meta["homogeneity_report"]["role_contract_version"] == "controlled_offensive_v2"
    assert meta["style_divergence_report"]["report_path"] == homo_path.as_posix()


def test_behavior_profile_summary_line_describes_entry_holding_and_risk_modes() -> None:
    profile = _build_behavior_profile_from_style_metrics(
        {
            "action_rates": {"hold": 0.50, "buy": 0.45, "sell": 0.05},
            "avg_target_position_ratio": 0.18,
            "avg_target_position_delta_abs": 0.10,
            "upper_boundary_hit_rate": 0.40,
            "risk_response": {
                "stop_loss_de_risk_rate": 0.70,
                "take_profit_de_risk_rate": 0.10,
                "take_profit_adding_risk_rate": 0.20,
            },
        }
    )
    summary = _build_behavior_profile_summary_line(profile)

    assert profile["entry_mode"] == "主动进攻"
    assert profile["holding_mode"] == "耐心持有"
    assert profile["sizing_mode"] == "高仓位冲击"
    assert "主动进攻" in summary
    assert "止损快降风险" in summary
