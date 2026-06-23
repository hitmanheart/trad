"""
RL reward 回归验收：工具层 helper 单测（facts-only）

目标（人话）：
- 不跑训练也能验证“指标提取/对比”逻辑不会因为字段名改动而静默失效。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from tools.run_rl_training_from_schedule import (
    _acquire_trader_locks,
    _build_style_divergence_report,
    _build_trader_lock_paths,
    _extract_regression_metrics_from_result,
    _parse_run_id_mapping,
    _resolve_regression_baseline_path,
)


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
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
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
    obj = json.loads(last.read_text(encoding="utf-8"))
    formal_path = Path(str(obj.get("formal_result_path") or "")) if isinstance(obj, dict) else Path()
    assert formal_path.exists()
    formal_obj = json.loads(formal_path.read_text(encoding="utf-8"))
    by_tt = formal_obj.get("results_by_trader_type") if isinstance(formal_obj, dict) else {}
    node = by_tt.get("stable") if isinstance(by_tt, dict) else {}
    planned = node.get("planned") if isinstance(node, dict) else {}
    meta = planned.get("meta") if isinstance(planned, dict) else {}
    assert int(meta.get("stage1_timesteps") or 0) == 50000
    assert int(meta.get("stage2_timesteps") or 0) == 20000
    assert int(meta.get("eval_episodes") or 0) == 6
    assert int(meta.get("max_broad_symbols") or 0) == 240
    assert int(meta.get("max_fine_symbols") or 0) == 360
    assert int(meta.get("window_size") or 0) == 64
    assert int(meta.get("min_rows_required") or 0) == 120
    assert str(meta.get("mode") or "") == "formal"
    assert str(meta.get("schedule_mode") or "") == "formal"
    assert str(meta.get("observation_schema_version") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert str(meta.get("observation_profile") or "") == RL_OBSERVATION_SCHEMA_VERSION_FORMAL


def test_smoke_dry_run_applies_small_pool_guardrails(tmp_path, monkeypatch) -> None:
    from tools import run_rl_training_from_schedule as tool

    monkeypatch.chdir(tmp_path)
    Path("config").mkdir(parents=True, exist_ok=True)
    Path("runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    Path("config/training_schedule.json").write_text(
        json.dumps(
                {
                    "stable": {
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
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
    last = Path("runtime_data/tmp/rl_training_batch_last.json")
    assert last.exists()
    obj = json.loads(last.read_text(encoding="utf-8"))
    by_tt = obj.get("results_by_trader_type") if isinstance(obj, dict) else {}
    node = by_tt.get("stable") if isinstance(by_tt, dict) else {}
    planned = node.get("planned") if isinstance(node, dict) else {}
    meta = planned.get("meta") if isinstance(planned, dict) else {}
    assert int(meta.get("max_broad_symbols") or 0) == 20
    assert int(meta.get("max_fine_symbols") or 0) == 20
    assert int(meta.get("window_size") or 0) == 20
    assert int(meta.get("min_rows_required") or 0) == 30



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
    ) -> dict[str, object]:
        payload = dict(extra_metadata or {})
        calls.append(payload)
        idx = len(calls)
        return {
            "success": True,
            "run_id": f"rl_stable_repeat_{idx}",
            "artifact_id": f"artifact_stable_repeat_{idx}",
            "manifest_path": f"runtime_data/training_runs/run_{idx}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "promote"},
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
    assert [int(item.get("seed") or 0) for item in calls] == [42, 47]
    assert str(calls[0].get("repeat_selection_mode") or "") == "new_pool"
    assert str(calls[1].get("repeat_selection_mode") or "") == "same_pool"
    assert str(calls[1].get("selection_reuse_run_id") or "") == "rl_stable_repeat_1"

    batch = json.loads(Path("runtime_data/tmp/rl_training_batch_last.json").read_text(encoding="utf-8"))
    node = (((batch.get("results_by_trader_type") or {}).get("stable")) or {})
    repeat_summary = node.get("repeat_summary") if isinstance(node.get("repeat_summary"), dict) else {}
    repeat_results = node.get("repeat_results") if isinstance(node.get("repeat_results"), list) else []
    assert str(node.get("status") or "") == "done"
    assert int(repeat_summary.get("repeat_runs_planned") or 0) == 2
    assert int(repeat_summary.get("repeat_runs_completed") or 0) == 2
    assert int(repeat_summary.get("promoted_runs") or 0) == 2
    assert len(repeat_results) == 2
    assert int((repeat_results[1] or {}).get("seed") or 0) == 47
    assert str((repeat_results[1] or {}).get("repeat_selection_mode") or "") == "same_pool"
    assert str((node.get("result") or {}).get("run_id") or "") == "rl_stable_repeat_1"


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


def test_formal_dry_run_records_selection_reuse_and_compare_baseline(tmp_path, monkeypatch) -> None:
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
    last = Path("runtime_data/tmp/rl_training_batch_last.json")
    obj = json.loads(last.read_text(encoding="utf-8"))
    node = ((obj.get("results_by_trader_type") or {}).get("stable") or {})
    planned = node.get("planned") if isinstance(node, dict) else {}
    meta = planned.get("meta") if isinstance(planned, dict) else {}
    assert str(meta.get("selection_reuse_run_id") or "") == "stable_control_run_001"
    assert bool(meta.get("selection_reuse_required")) is True
    assert "选股池=复用" in str(meta.get("selection_reuse_summary_line") or "")
    assert str(meta.get("compare_baseline_run_id") or "") == "stable_control_run_001"
