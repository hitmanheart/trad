"""
RL reward 回归验收：工具层 helper 单测（facts-only）

目标（人话）：
- 不跑训练也能验证“指标提取/对比”逻辑不会因为字段名改动而静默失效。
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    get_formal_rl_observation_schema_version,
)
from tools.run_rl_training_from_schedule import (
    _acquire_trader_locks,
    _build_style_divergence_report,
    _build_trader_lock_paths,
    _extract_regression_metrics_from_result,
    _parse_run_id_mapping,
    _resolve_regression_baseline_path,
)

JsonObject = Mapping[str, object]


def _json_object_from_path(path: Path) -> JsonObject:
    value: object = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _get_object(mapping: JsonObject, key: str) -> object:
    return mapping.get(key)


def _get_json_object(mapping: JsonObject, key: str) -> JsonObject:
    value = _get_object(mapping, key)
    assert isinstance(value, dict)
    return value


def _get_json_list(mapping: JsonObject, key: str) -> list[object]:
    value = _get_object(mapping, key)
    assert isinstance(value, list)
    return value


def _int_or_zero(value: object) -> int:
    if not value:
        return 0
    assert isinstance(value, str | bytes | bytearray | int | float)
    return int(value)


def _str_or_empty(value: object) -> str:
    return str(value or "")


def _batch_result_from_stdout(capsys) -> JsonObject:
    status: object = json.loads(capsys.readouterr().out)
    assert isinstance(status, dict)
    result_path = Path(_str_or_empty(status.get("result_path")))
    assert result_path.exists()
    return _json_object_from_path(result_path)


def test_extract_regression_metrics_minimal() -> None:
    res = {
        "run_id": "r1",
        "manifest_path": "/app/runtime_data/training_runs/r1/manifest.json",
        "evidence_gate": {"passed": True},
        "metrics": {
            "eval": {
                "profitability_mean": 0.01,
                "profitability_after_fee_estimate": {
                    "rate_only_min0": 0.009,
                    "realistic_with_min_commission": 0.008,
                },
                "action_diagnostics": {
                    "action_rates": {"hold": 0.7, "buy": 0.2, "sell": 0.1},
                    "trade_execution": {
                        "buy": {"executed": 10},
                        "sell": {"executed": 8},
                    },
                },
            }
        },
    }

    m = _extract_regression_metrics_from_result(res)
    assert m["run_id"] == "r1"
    assert m["evidence_gate_passed"] is True
    assert m["profitability_mean"] == 0.01
    assert m["profitability_after_fee_estimate"]["net0"] == 0.009
    assert m["profitability_after_fee_estimate"]["net5"] == 0.008
    assert m["buy_rate"] == 0.2
    assert m["executed_buy"] == 10
    assert m["executed_sell"] == 8
    assert m["executed_total"] == 18


def test_build_style_divergence_report_reads_manifest_selection_artifact(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = Path("runtime_data/training_runs/r1")
    run_dir.mkdir(parents=True, exist_ok=True)
    selection_artifact = run_dir / "selection_symbols.json"
    selection_artifact.write_text(
        json.dumps(
            {
                "fine_symbols": ["000001.SZ", "000002.SZ"],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "selection_artifact_path": str(selection_artifact.as_posix()),
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    report = _build_style_divergence_report(
        batch_id="batch_1",
        mode="formal",
        as_of_date="2026-03-19",
        results_by_trader_type={
            "stable": {
                "status": "done",
                "result": {
                    "manifest_path": str(manifest_path.as_posix()),
                    "metrics": {
                        "eval": {
                            "profitability_mean": 0.02,
                            "max_drawdown_mean": -0.03,
                            "trade_win_rate_mean": 0.48,
                            "turnover_cost_ratio": 0.001,
                            "risk_response_diagnostics": {
                                "by_signal": {
                                    "stop_loss": {
                                        "seen_count_total": 4,
                                        "de_risk_rate": 0.75,
                                        "adding_risk_rate": 0.0,
                                    },
                                    "take_profit": {
                                        "seen_count_total": 2,
                                        "de_risk_rate": 0.5,
                                        "adding_risk_rate": 0.0,
                                    },
                                }
                            },
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.7, "buy": 0.2, "sell": 0.1},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000003.SZ"]},
                                "action_space_summary": {
                                    "continuous_action_usage": {"avg_target_position_ratio": 0.42}
                                },
                            },
                        }
                    },
                },
            },
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": str(manifest_path.as_posix()),
                    "metrics": {
                        "eval": {
                            "profitability_mean": 0.01,
                            "max_drawdown_mean": -0.05,
                            "trade_win_rate_mean": 0.41,
                            "turnover_cost_ratio": 0.0025,
                            "risk_response_diagnostics": {
                                "by_signal": {
                                    "stop_loss": {
                                        "seen_count_total": 5,
                                        "de_risk_rate": 0.2,
                                        "adding_risk_rate": 0.4,
                                    },
                                    "take_profit": {
                                        "seen_count_total": 3,
                                        "de_risk_rate": 0.3,
                                        "adding_risk_rate": 0.2,
                                    },
                                }
                            },
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.5, "buy": 0.3, "sell": 0.2},
                                "symbol_diagnostics": {"symbols_traded": ["000002.SZ", "000003.SZ"]},
                                "action_space_summary": {
                                    "continuous_action_usage": {"avg_target_position_ratio": 0.61}
                                },
                            },
                        }
                    },
                },
            },
        },
    )

    assert report["report_kind"] == "rl_trader_style_divergence"
    assert sorted(report["traders"]) == ["stable", "trend"]
    stable = report["by_trader"]["stable"]
    assert stable["fine_symbols"] == ["000001.SZ", "000002.SZ"]
    assert round(float((stable["risk_response"] or {}).get("stop_loss_de_risk_rate") or 0.0), 2) == 0.75
    pair = report["pairwise"][0]
    assert pair["fine_symbols_jaccard"] == 1.0
    assert round(float(pair["turnover_cost_ratio_diff"]), 6) == 0.0015
    assert round(float(pair["avg_target_position_ratio_diff"]), 2) == 0.19
    assert round(float(pair["stop_loss_de_risk_rate_diff"]), 2) == 0.55
    assert round(float(pair["stop_loss_adding_risk_rate_diff"]), 2) == 0.40


def test_regression_dry_run_keeps_formal_schedule_meta(tmp_path, monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as tool

    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
                {
                    "stable": {
                        "observation_schema_version": get_formal_rl_observation_schema_version("stable"),
                        "window_days": 90,
                        "recent_adaptation_window_days": 90,
                        "current_market_window_days": 90,
                        "stage1_timesteps": 50000,
                        "stage2_timesteps": 20000,
                        "eval_episodes": 6,
                    "max_broad_symbols": 240,
                    "max_fine_symbols": 360,
                    "window_size": 64,
                    "min_rows_required": 120,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_training_from_schedule.py",
            "--trader-types",
            "stable",
            "--mode",
            "regression",
            "--as-of-date",
            "2026-03-06",
            "--dry-run",
        ],
        raising=True,
    )

    rc = tool.main()
    assert rc == 0
    last = Path("runtime_data/tmp/rl_reward_regression_last.json")
    assert last.exists()
    obj = _json_object_from_path(last)
    formal_path = Path(_str_or_empty(_get_object(obj, "formal_result_path")))
    assert formal_path.exists()
    formal_obj = _json_object_from_path(formal_path)
    by_tt = _get_json_object(formal_obj, "results_by_trader_type")
    node = _get_json_object(by_tt, "stable")
    planned = _get_json_object(node, "planned")
    meta = _get_json_object(planned, "meta")
    assert _int_or_zero(_get_object(meta, "stage1_timesteps")) == 50000
    assert _int_or_zero(_get_object(meta, "stage2_timesteps")) == 20000
    assert _int_or_zero(_get_object(meta, "eval_episodes")) == 6
    assert _int_or_zero(_get_object(meta, "max_broad_symbols")) == 240
    assert _int_or_zero(_get_object(meta, "max_fine_symbols")) == 360
    assert _int_or_zero(_get_object(meta, "window_size")) == 64
    assert _int_or_zero(_get_object(meta, "min_rows_required")) == 120
    assert _str_or_empty(_get_object(meta, "mode")) == "formal"
    assert _str_or_empty(_get_object(meta, "schedule_mode")) == "formal"
    assert _str_or_empty(_get_object(meta, "observation_schema_version")) == (
        get_formal_rl_observation_schema_version("stable")
    )
    assert _str_or_empty(_get_object(meta, "observation_profile")) == (
        get_formal_rl_observation_schema_version("stable")
    )


def test_smoke_dry_run_applies_small_pool_guardrails(tmp_path, monkeypatch, capsys) -> None:
    from tools import run_rl_training_from_schedule as tool

    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
                {
                    "stable": {
                        "observation_schema_version": get_formal_rl_observation_schema_version("stable"),
                        "window_days": 90,
                        "recent_adaptation_window_days": 90,
                        "current_market_window_days": 90,
                        "stage1_timesteps": 50000,
                        "stage2_timesteps": 20000,
                        "eval_episodes": 6,
                    "max_broad_symbols": 240,
                    "max_fine_symbols": 360,
                    "window_size": 64,
                    "min_rows_required": 120,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_training_from_schedule.py",
            "--trader-types",
            "stable",
            "--mode",
            "smoke",
            "--as-of-date",
            "2026-03-06",
            "--dry-run",
        ],
        raising=True,
    )

    rc = tool.main()
    assert rc == 0
    obj = _batch_result_from_stdout(capsys)
    by_tt = _get_json_object(obj, "results_by_trader_type")
    node = _get_json_object(by_tt, "stable")
    planned = _get_json_object(node, "planned")
    meta = _get_json_object(planned, "meta")
    assert _int_or_zero(_get_object(meta, "max_broad_symbols")) == 20
    assert _int_or_zero(_get_object(meta, "max_fine_symbols")) == 20
    assert _int_or_zero(_get_object(meta, "window_size")) == 20
    assert _int_or_zero(_get_object(meta, "min_rows_required")) == 30



def test_resolve_regression_baseline_path_prefers_trader_specific_default(tmp_path) -> None:
    reg_dir = tmp_path / "runtime_data/tmp/rl_reward_regression"
    reg_dir.mkdir(parents=True, exist_ok=True)

    path = _resolve_regression_baseline_path(
        requested_path="",
        reg_dir=reg_dir,
        traders=["trend"],
    )

    assert path.as_posix().endswith("baseline__trend.json")


def test_resolve_regression_baseline_path_reuses_legacy_matching_file(tmp_path) -> None:
    reg_dir = tmp_path / "runtime_data/tmp/rl_reward_regression"
    reg_dir.mkdir(parents=True, exist_ok=True)
    legacy = reg_dir / "baseline.json"
    legacy.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "trader_types": ["stable"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    path = _resolve_regression_baseline_path(
        requested_path="",
        reg_dir=reg_dir,
        traders=["stable"],
    )

    assert path == legacy


def test_resolve_regression_baseline_path_avoids_legacy_mismatch(tmp_path) -> None:
    reg_dir = tmp_path / "runtime_data/tmp/rl_reward_regression"
    reg_dir.mkdir(parents=True, exist_ok=True)
    legacy = reg_dir / "baseline.json"
    legacy.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "trader_types": ["stable"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    path = _resolve_regression_baseline_path(
        requested_path="",
        reg_dir=reg_dir,
        traders=["trend"],
    )

    assert path.as_posix().endswith("baseline__trend.json")


def test_formal_run_writes_repeat_results_when_schedule_requests_multiple_runs(tmp_path, monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as tool

    class _DummyLock:
        def release(self) -> None:
            return None

    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    Path("runtime_data/trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {"stable": {"artifact_id": "incumbent_stable"}},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "window_days": 90,
                    "formal_repeat_runs": 2,
                    "formal_repeat_selection_mode": "same_pool",
                    "repeat_seed_stride": 5,
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(tool, "try_acquire_process_lock", lambda path: _DummyLock())
    monkeypatch.setattr(tool, "best_effort_write_run_receipt", lambda **kwargs: None)
    calls: list[dict[str, object]] = []

    def _fake_run(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, object] | None = None,
        market_env_judge: object | None = None,
    ) -> dict[str, object]:
        _ = market_env_judge
        payload = dict(extra_metadata or {})
        calls.append(payload)
        idx = len(calls)
        manifest_path = Path(f"runtime_data/training_runs/run_{idx}/manifest.json")
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        candidate_snapshot_path = "runtime_data/stock_selection_history/2026-03-16.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "metadata": {
                        "selection_reuse_run_id": "rl_stable_repeat_1",
                        "trader_type": trader_type,
                        "as_of_date": "2026-03-16",
                        "seed": payload.get("seed"),
                        "repeat_group_id": payload.get("repeat_group_id"),
                        "repeat_index": payload.get("repeat_index"),
                        "repeat_total": payload.get("repeat_total"),
                        "candidate_snapshot_path": candidate_snapshot_path,
                        "candidate_snapshot_as_of_date": "2026-03-16",
                        "compare_summary": {},
                    },
                    "selection": {
                        "candidate_snapshot_path": candidate_snapshot_path,
                        "candidate_snapshot_as_of_date": "2026-03-16",
                    },
                }
            ),
            encoding="utf-8",
        )
        registry_write_applied = idx == 2
        return {
            "success": True,
            "trader_type": trader_type,
            "run_id": f"rl_stable_repeat_{idx}",
            "artifact_id": f"artifact_stable_repeat_{idx}",
            "manifest_path": manifest_path.as_posix(),
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "registry_write_applied": registry_write_applied,
            "promotion_decision": {
                "decision": "promote" if registry_write_applied else "keep_incumbent",
                "incumbent_artifact_id": "incumbent_stable",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "incumbent_artifact_id": "incumbent_stable",
                    "compare_window_start": "2026-02-09",
                    "compare_window_end": "2026-03-16",
                    "account_seed_content_digest": "account-seed-v1",
                    "selector_snapshot_content_digest": "selector-snapshot-v1",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract-v1",
                    },
                },
            },
        }

    monkeypatch.setattr(tool, "run_scheduled_trader_rl_training_job", _fake_run)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_training_from_schedule.py",
            "--trader-types",
            "stable",
            "--mode",
            "formal",
            "--as-of-date",
            "2026-03-16",
        ],
    )

    assert tool.main() == 0
    assert [_int_or_zero(_get_object(item, "seed")) for item in calls] == [42, 47]
    assert _str_or_empty(_get_object(calls[0], "repeat_selection_mode")) == "new_pool"
    assert _str_or_empty(_get_object(calls[1], "repeat_selection_mode")) == "same_pool"
    assert _str_or_empty(_get_object(calls[1], "selection_reuse_run_id")) == "rl_stable_repeat_1"

    batch = _json_object_from_path(Path("runtime_data/tmp/rl_training_batch_last.json"))
    by_tt = _get_json_object(batch, "results_by_trader_type")
    node = _get_json_object(by_tt, "stable")
    repeat_summary = _get_json_object(node, "repeat_summary")
    repeat_results = _get_json_list(node, "repeat_results")
    assert _str_or_empty(_get_object(node, "status")) == "done"
    assert _int_or_zero(_get_object(repeat_summary, "repeat_runs_planned")) == 2
    assert _int_or_zero(_get_object(repeat_summary, "repeat_runs_completed")) == 2
    assert _int_or_zero(_get_object(repeat_summary, "promoted_runs")) == 1
    assert len(repeat_results) == 2
    second_repeat = repeat_results[1]
    assert isinstance(second_repeat, dict)
    assert _int_or_zero(_get_object(second_repeat, "seed")) == 47
    assert _str_or_empty(_get_object(second_repeat, "repeat_selection_mode")) == "same_pool"
    result = _get_json_object(node, "result")
    assert _str_or_empty(_get_object(result, "run_id")) == "rl_stable_repeat_2"


def test_parse_run_id_mapping_supports_single_and_mapping() -> None:
    assert _parse_run_id_mapping("rid1", ["stable"], arg_name="compare_baseline_run_id") == {
        "stable": "rid1"
    }
    assert _parse_run_id_mapping(
        "stable=rid1,trend=rid2",
        ["stable", "trend"],
        arg_name="compare_baseline_run_id",
    ) == {
        "stable": "rid1",
        "trend": "rid2",
    }


def test_build_trader_lock_paths_returns_one_lock_per_trader() -> None:
    out = _build_trader_lock_paths(["stable", "trend", "stable"])
    assert out == {
        "stable": "runtime_data/tmp/locks/rl_training_batch__stable.lock",
        "trend": "runtime_data/tmp/locks/rl_training_batch__trend.lock",
    }


def test_acquire_trader_locks_releases_partial_locks_when_overlap_busy(monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as tool

    events: list[tuple[str, str]] = []

    class _DummyLock:
        def __init__(self, path: str):
            self.path = path

        def release(self) -> None:
            events.append(("release", self.path))

    def _fake_try_acquire_process_lock(*, path: str):
        events.append(("acquire", path))
        if path.endswith("__trend.lock"):
            return None
        return _DummyLock(path)

    monkeypatch.setattr(tool, "try_acquire_process_lock", _fake_try_acquire_process_lock)
    locks, lock_paths, busy_trader = _acquire_trader_locks(traders=["stable", "trend"])

    assert locks == []
    assert busy_trader == "trend"
    assert lock_paths["stable"].endswith("__stable.lock")
    assert lock_paths["trend"].endswith("__trend.lock")
    assert ("release", "runtime_data/tmp/locks/rl_training_batch__stable.lock") in events


def test_formal_dry_run_records_selection_reuse_and_compare_baseline(tmp_path, monkeypatch, capsys) -> None:
    from tools import run_rl_training_from_schedule as tool

    class _DummyLock:
        def release(self) -> None:
            return None

    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    baseline_manifest = tmp_path / "runtime_data" / "training_runs" / "stable_control_run_001" / "manifest.json"
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "stable_control_run_001",
                "as_of_date": "2026-03-18",
                "status": "completed",
                "finished_at_utc": "2026-03-18T08:00:00Z",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    Path("config/training_schedule.json").write_text(
        json.dumps(
            {
                "stable": {
                    "window_days": 90,
                    "optimization_lane": "algo_tune",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(tool, "try_acquire_process_lock", lambda path: _DummyLock())
    monkeypatch.setattr(tool, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_rl_training_from_schedule.py",
            "--trader-types",
            "stable",
            "--mode",
            "formal",
            "--as-of-date",
            "2026-03-18",
            "--reuse-selection-from-run-id",
            "stable_control_run_001",
            "--compare-baseline-run-id",
            "stable_control_run_001",
            "--dry-run",
        ],
        raising=True,
    )

    rc = tool.main()
    assert rc == 0
    obj = _batch_result_from_stdout(capsys)
    by_tt = _get_json_object(obj, "results_by_trader_type")
    node = _get_json_object(by_tt, "stable")
    planned = _get_json_object(node, "planned")
    meta = _get_json_object(planned, "meta")
    assert _str_or_empty(_get_object(meta, "selection_reuse_run_id")) == "stable_control_run_001"
    assert bool(_get_object(meta, "selection_reuse_required")) is True
    assert "选股池=复用" in _str_or_empty(_get_object(meta, "selection_reuse_summary_line"))
    assert _str_or_empty(_get_object(meta, "compare_baseline_run_id")) == "stable_control_run_001"
