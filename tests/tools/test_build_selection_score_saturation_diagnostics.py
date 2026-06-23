"""
文件路径：tests/tools/test_build_selection_score_saturation_diagnostics.py
文件名：test_build_selection_score_saturation_diagnostics.py
文件职责：保护 selector 分数饱和诊断工具的只读 score-return candidate lane 契约。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import tools.diagnostics.build_selection_score_saturation_diagnostics as diagnostics
from tests.fixtures.common import write_json_test_file
from tools.diagnostics.build_selection_score_saturation_diagnostics import build_report


def _write_snapshot(root: Path, day: str, scores: list[float]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "snapshot_schema_version": "v2",
        "stock_selection_by_trader": {
            "stable": {
                "selected_symbols": ["AAA.SZ", "BBB.SZ"],
                "scores": scores,
                "score_schema_version": "v2_float_aligned",
            }
        },
    }
    write_json_test_file(root / f"{day}_stock_selection_by_trader.json", payload)


def _write_stock_daily(root: Path, symbol: str, closes: list[float]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{symbol}_stock_daily.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["trade_date", "close"])
        writer.writeheader()
        for idx, close in enumerate(closes, start=1):
            writer.writerow({"trade_date": f"2026010{idx}", "close": close})


def _write_plan(root: Path) -> None:
    plan_dir = root / "2026-01-03"
    plan_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "signals": [
            {"symbol": "AAA.SZ", "target_position": 0.1, "action_hint": "buy"},
        ],
        "orders": [
            {"symbol": "AAA.SZ", "target_position": 0.1, "action": "buy"},
        ],
    }
    write_json_test_file(plan_dir / "trading_plan_stable.json", payload)


def test_build_report_inputs_keeps_output_contract(tmp_path: Path) -> None:
    inputs = diagnostics._build_report_inputs(
        snapshot_root=tmp_path / "runtime_data" / "stock_selection_history",
        plan_root=tmp_path / "reports" / "trader_plans",
        extra_plan_roots=[tmp_path / "extra_a", tmp_path / "extra_b"],
        include_reset_archives=True,
        recursive_extra_roots=True,
        evaluate_forward_returns=True,
        stock_daily_symbol_root=tmp_path / "trad_data" / "stock_daily",
        forward_horizon_days=7,
        score_return_horizons=[1, 5],
        min_score_return_calibration_samples=123,
        cost_floor=0.003,
        max_snapshots=10,
        max_plan_days=20,
    )

    assert inputs == {
        "snapshot_root": (tmp_path / "runtime_data" / "stock_selection_history").as_posix(),
        "plan_root": (tmp_path / "reports" / "trader_plans").as_posix(),
        "extra_plan_roots": [(tmp_path / "extra_a").as_posix(), (tmp_path / "extra_b").as_posix()],
        "include_reset_archives": True,
        "recursive_extra_roots": True,
        "evaluate_forward_returns": True,
        "stock_daily_symbol_root": (tmp_path / "trad_data" / "stock_daily").as_posix(),
        "forward_horizon_days": 7,
        "score_return_horizons": [1, 5],
        "min_score_return_calibration_samples": 123,
        "cost_floor": 0.003,
        "max_snapshots": 10,
        "max_plan_days": 20,
    }


def test_build_report_payload_keeps_readonly_top_level_contract(tmp_path: Path) -> None:
    plan_root = tmp_path / "reports" / "trader_plans"
    score_return_calibration = {
        "status": "not_requested",
    }
    default_plan_diagnostics = {
        "combined": {
            "summary": {
                "micro_turnover": {
                    "pair_count": 0,
                }
            }
        }
    }

    payload = diagnostics._build_report_payload(
        inputs={"plan_root": plan_root.as_posix()},
        snapshot_diagnostics={"status": "ok"},
        plan_signal_diagnostics={"status": "ok"},
        default_plan_diagnostics=default_plan_diagnostics,
        score_return_calibration=score_return_calibration,
    )

    assert payload["schema_version"] == diagnostics.SCHEMA_VERSION
    assert payload["status"] == "ok"
    assert payload["diagnostics_only"] is True
    assert payload["no_behavior_change"] is True
    assert payload["snapshot_score_diagnostics"] == {"status": "ok"}
    assert payload["plan_signal_diagnostics"] == {"status": "ok"}
    assert payload["default_plan_diagnostics"] == default_plan_diagnostics
    assert payload["selector_score_return_calibration"] == score_return_calibration
    assert payload["formal_score_change_review"]["formal_score_change_allowed_now"] is False
    assert "orders_or_positions_change" in payload["formal_score_change_review"]["forbidden_changes"]
    assert payload["trading_plan_candidate_diff_precheck"]["formal_behavior_change_allowed_now"] is False
    assert payload["readiness"]["formal_behavior_change_allowed"] is False
    assert payload["interpretation"]["formal_behavior_changed"] is False
    assert "do_not_read_as_order_or_position_change" in payload["forbidden_reads"]


def test_build_report_readonly_guidance_blocks_behavior_reads() -> None:
    interpretation = diagnostics._build_report_interpretation()
    forbidden_reads = diagnostics._build_report_forbidden_reads()

    assert interpretation["score_return_calibration_read"].startswith("readonly score")
    assert interpretation["formal_behavior_changed"] is False
    assert interpretation["recommended_next_action"] == "monitor_selector_score_return_blend_v1_only"
    assert forbidden_reads == [
        "do_not_read_as_selector_adopt_evidence",
        "do_not_read_as_order_or_position_change",
        "do_not_read_as_rl_reward_observation_action_training_label_change",
    ]


def test_resolve_hysteresis_readiness_status_keeps_branch_contract() -> None:
    assert diagnostics._resolve_hysteresis_readiness_status(
        pair_count=0,
        gap_le_001_rate=None,
        gap_le_005_rate=None,
        forward_status="",
        forward_median=None,
        cost_covered_rate=None,
    ) == (
        "not_ready_no_switch_pair_evidence",
        "default_team_plan_history_has_no_paired_new_buy_and_reduce_sell_samples",
    )
    assert diagnostics._resolve_hysteresis_readiness_status(
        pair_count=3,
        gap_le_001_rate=0.0,
        gap_le_005_rate=0.0,
        forward_status="ready",
        forward_median=-0.01,
        cost_covered_rate=0.9,
    ) == (
        "ready_for_readonly_hysteresis_shadow_design",
        "paired_samples_exist_and_forward_return_cost_coverage_is_weak",
    )
    assert diagnostics._resolve_hysteresis_readiness_status(
        pair_count=3,
        gap_le_001_rate=0.0,
        gap_le_005_rate=0.25,
        forward_status="not_requested",
        forward_median=None,
        cost_covered_rate=None,
    ) == (
        "ready_for_readonly_hysteresis_review",
        "paired_samples_exist_and_small_score_gap_rate_is_nonzero",
    )
    assert diagnostics._resolve_hysteresis_readiness_status(
        pair_count=3,
        gap_le_001_rate=0.0,
        gap_le_005_rate=0.1,
        forward_status="not_requested",
        forward_median=None,
        cost_covered_rate=None,
    ) == (
        "not_ready_no_small_gap_switch_evidence",
        "paired_samples_exist_but_small_score_gap_evidence_is_weak",
    )


def test_readiness_next_action_keeps_status_mapping() -> None:
    assert (
        diagnostics._readiness_next_action("ready_for_readonly_hysteresis_shadow_design")
        == "design_hysteresis_shadow_no_behavior_change"
    )
    assert (
        diagnostics._readiness_next_action("ready_for_readonly_hysteresis_review")
        == "review_cost_coverage_with_order_and_forward_return_evidence"
    )
    assert (
        diagnostics._readiness_next_action("not_ready_no_small_gap_switch_evidence")
        == "keep_monitoring_and_do_not_change_trading_policy"
    )


def test_summarize_micro_turnover_stats_keeps_output_contract() -> None:
    samples = [{"idx": idx} for idx in range(12)]
    out = diagnostics._summarize_micro_turnover_stats(
        {
            "micro_turnover_pair_count": 4,
            "micro_turnover_pair_missing_score_count": 1,
            "micro_turnover_gap_values": [0.03, 0.01, -0.02, 0.005],
            "micro_turnover_gap_le_001_count": 2,
            "micro_turnover_gap_le_005_count": 4,
            "micro_turnover_gap_negative_count": 1,
            "micro_turnover_near_full_score_pair_count": 1,
            "micro_turnover_samples": samples,
        }
    )

    assert out == {
        "pair_count": 4,
        "missing_score_pair_count": 1,
        "gap_median": 0.0075,
        "gap_min": -0.02,
        "gap_le_001_rate": 0.5,
        "gap_le_005_rate": 1.0,
        "negative_gap_rate": 0.25,
        "near_full_score_pair_count": 1,
        "cost_coverage_status": "not_evaluated_in_this_readonly_signal_diagnostic",
        "cost_coverage_reason": "requires_order_fill_and_forward_return_evidence",
        "samples_preview": samples[:10],
    }


def test_build_summary_lines_keeps_readonly_stdout_contract() -> None:
    payload = {
        "status": "ready",
        "snapshot_score_diagnostics": {
            "file_count_considered": 3,
            "by_trader": {
                "stable": {
                    "snapshot_count": 3,
                    "raw_top1_ge_1_rate": 0.0,
                    "top1_top2_gap_le_001_rate": 0.5,
                    "top10_min_gap_median": 0.02,
                    "effective_top1_ge_1_rate": 0.0,
                    "shadow_open_interval_top1_ge_1_rate": 0.0,
                    "shadow_open_interval_order_mismatch_rate": 0.25,
                }
            },
        },
        "plan_signal_diagnostics": {
            "file_count_considered": 2,
            "by_trader": {
                "stable": {
                    "signal_count": 4,
                    "effective_ge_1_rate": 0.0,
                    "effective_median": 0.42,
                    "new_buy_effective_median": 0.51,
                    "micro_turnover": {
                        "pair_count": 2,
                        "gap_median": 0.03,
                        "gap_le_001_rate": 0.0,
                    },
                }
            },
        },
        "default_plan_diagnostics": {
            "combined": {
                "plan_file_count_considered": 2,
                "summary": {
                    "signal_count": 4,
                    "new_buy_count": 1,
                    "reduce_sell_count": 1,
                    "micro_turnover": {
                        "pair_count": 2,
                        "gap_median": 0.03,
                        "forward_return": {
                            "status": "ready",
                            "evaluated_pair_count": 2,
                            "buy_minus_held_return_median": 0.01,
                            "cost_covered_rate": 0.5,
                        },
                    },
                },
            },
        },
        "readiness": {"trading_policy_hysteresis_review": "watch"},
        "selector_score_return_calibration": {
            "status": "ready",
            "evaluated_candidate_return_count": 8,
            "missing_forward_return_count": 1,
        },
    }

    lines = diagnostics._build_summary_lines(payload)

    assert lines[:2] == [
        "build_selection_score_saturation_diagnostics ready",
        "diagnostics_only true",
    ]
    assert "snapshot_files_considered 3" in lines
    assert "plan_files_considered 2" in lines
    assert any(line.startswith("default_plan files=2 signals=4") for line in lines)
    assert any(line.startswith("default_plan_forward status=ready") for line in lines)
    assert any(line.startswith("selector_score_return_calibration status=ready") for line in lines)
    assert any(line.startswith("snapshot stable count=3") for line in lines)
    assert any(line.startswith("plan_signal stable signals=4") for line in lines)
    assert lines[-1] == "不改 selector registry、RL latest/history/manifest、订单、仓位或正式计划。"


def test_score_return_candidate_lane_is_readonly_and_formal_blocked(tmp_path: Path) -> None:
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    plan_root = tmp_path / "reports" / "trader_plans"
    stock_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    plan_root.mkdir(parents=True)

    _write_snapshot(snapshot_root, "2026-01-01", [0.9, 0.1])
    _write_snapshot(snapshot_root, "2026-01-02", [0.8, 0.2])
    _write_snapshot(snapshot_root, "2026-01-03", [0.7, 0.3])
    _write_stock_daily(stock_root, "AAA.SZ", [10.0, 11.0, 12.0, 13.0, 14.0, 15.0])
    _write_stock_daily(stock_root, "BBB.SZ", [10.0, 10.5, 10.0, 9.5, 9.0, 8.5])
    _write_plan(plan_root)

    report = build_report(
        snapshot_root=snapshot_root,
        plan_root=plan_root,
        extra_plan_roots=[],
        include_reset_archives=False,
        recursive_extra_roots=False,
        evaluate_forward_returns=False,
        stock_daily_symbol_root=stock_root,
        forward_horizon_days=5,
        score_return_horizons=[1],
        min_score_return_calibration_samples=1,
        cost_floor=0.002,
        max_snapshots=0,
        max_plan_days=0,
    )

    review = report["formal_score_change_review"]
    assert review["current_formal_score_policy"] == "selector_score_return_blend_v1"
    assert review["current_formal_score_signoff_state"] == "blend_v1_signed_off"
    assert review["formal_score_change_allowed_now"] is False
    assert review["formal_score_change_allowed_now_scope"] == "further_replacement_beyond_blend_v1"
    assert review["further_score_replacement_allowed"] is False
    assert review["recommended_formal_candidate"] == "selector_score_return_calibrated_v1"
    assert review["recommended_next_action"] == "monitor_selector_score_return_blend_v1_only"
    assert "formal_blend_fail_fast_verified" in review["required_before_formal_behavior"]
    assert "use_current_raw_score_scores" not in review["fallback_policy"]
    assert "orders_or_positions_change" in review["forbidden_changes"]

    lane = report["selector_score_return_calibration"]["candidate_lane_preview"]
    stable_1d = lane["by_trader"]["stable"]["1d"]
    assert lane["no_behavior_change"] is True
    assert stable_1d["status"] == "ready"
    assert stable_1d["candidate_lane"] == "selector_score_return_calibrated_v1"
    assert stable_1d["formal_scores_replaced"] is False
    assert stable_1d["formal_behavior_changed"] is False
    assert stable_1d["as_of_date"] == "20260103"
    assert stable_1d["calibrated_symbol_count"] == 2
    assert stable_1d["candidate_scores_by_symbol"]
    assert stable_1d["candidate_score_distinct_count"] >= 1
    assert stable_1d["candidate_tie_breaker"] == "score_then_symbol_desc"
    assert stable_1d["preview_rows"]

    precheck = report["trading_plan_candidate_diff_precheck"]
    assert precheck["formal_behavior_change_allowed_now"] is False
    assert precheck["protected_fields_evaluated"] is False
    assert precheck["baseline_plan_overlap_checked"] is True
    assert precheck["ready_lane_count"] == 1
    assert precheck["no_behavior_change"] is True
    assert "orders" in precheck["protected_fields_required_for_next_step"]
    stable_precheck = precheck["by_trader"]["stable"]["by_horizon"]["1d"]
    assert stable_precheck["status"] == "ready"
    assert stable_precheck["baseline_plan_overlap"]["status"] == "ready"
    assert stable_precheck["baseline_plan_overlap"]["signal_symbol_count"] == 1


def _write_full_snapshot(root: Path, day: str, scores: list[float]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "snapshot_schema_version": "v2",
        "stock_selection_by_trader": {
            trader: {
                "selected_symbols": ["AAA.SZ", "BBB.SZ"],
                "scores": scores,
                "score_schema_version": "v2_float_aligned",
            }
            for trader in diagnostics.TRADERS
        },
    }
    write_json_test_file(root / f"{day}_stock_selection_by_trader.json", payload)


def _write_baseline_plans(root: Path) -> None:
    plan_dir = root / "2026-01-03"
    plan_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "signals": [{"symbol": "BBB.SZ", "target_position": 0.1, "action_hint": "buy"}],
        "trading_plan": {
            "orders": [{"symbol": "BBB.SZ", "target_position": 0.1, "action": "buy"}],
            "status": "success",
        },
    }
    for label in ["default", *diagnostics.TRADERS]:
        write_json_test_file(plan_dir / f"trading_plan_{label}.json", payload)


def _write_accounting_snapshot(root: Path) -> None:
    accounting_root = root / "runtime_data" / "accounting"
    snapshot_dir = accounting_root / "account_snapshot_history"
    seat_dir = accounting_root / "seat_ledger_history"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    seat_dir.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "status": "ok",
        "as_of_date": "2026-01-03",
        "cash": 1234.0,
        "current_portfolio_value": 10000.0,
        "peak_portfolio_value": 11000.0,
        "day_start_portfolio_value": 9900.0,
        "intraday_peak_portfolio_value": 10100.0,
        "positions": {"BBB.SZ": {"shares": 100.0, "cost_price": 9.0}},
    }
    seat_ledger = {
        "status": "ok",
        "as_of_date": "2026-01-03",
        "summary": {
            "facts_only": True,
            "seat_count": 1,
            "owned_symbols": ["BBB.SZ"],
        },
    }
    write_json_test_file(snapshot_dir / "2026-01-03_account_snapshot.json", snapshot)
    write_json_test_file(accounting_root / "account_snapshot_last.json", snapshot)
    write_json_test_file(seat_dir / "2026-01-03_seat_ledger.json", seat_ledger)
    write_json_test_file(accounting_root / "seat_ledger_last.json", seat_ledger)


def test_raw_score_blend_candidate_policy_keeps_raw_score_anchor() -> None:
    source_snapshot = {
        "stock_selection_by_trader": {
            trader: {
                "selected_symbols": ["AAA.SZ", "BBB.SZ"],
                "scores": [0.9, 0.1],
            }
            for trader in diagnostics.TRADERS
        }
    }
    lane_by_trader = {
        trader: {
            "1d": {
                "status": "ready",
                "candidate_scores_by_symbol": {
                    "AAA.SZ": 0.0,
                    "BBB.SZ": 1.0,
                },
            }
        }
        for trader in diagnostics.TRADERS
    }

    candidate_snapshot, summary = diagnostics._build_candidate_snapshot_payload(
        source_snapshot=source_snapshot,
        lane_by_trader=lane_by_trader,
        horizon_key="1d",
        as_of_yyyymmdd="20260103",
        score_policy="expected_score_raw_score_blend",
        raw_score_blend_weight=0.03,
    )

    stable = candidate_snapshot["stock_selection_by_trader"]["stable"]
    shape = summary["score_shape_by_trader"]["stable"]
    assert stable["selected_symbols"] == ["AAA.SZ", "BBB.SZ"]
    assert stable["scores"][0] > stable["scores"][1]
    assert stable["score_candidate_lane"]["score_policy"] == "expected_score_raw_score_blend"
    assert shape["raw_score_blend_weight"] == 0.03
    assert shape["candidate_tie_breaker"] == "raw_score_0.97_expected_score_rank_0.03"
    assert shape["candidate_top10_jaccard_with_raw"] == 1.0
    assert shape["candidate_top10_membership_changed"] is False


def test_isolated_candidate_plan_diff_writes_only_to_isolated_root(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    plan_root = tmp_path / "reports" / "trader_plans"
    stock_root = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    out_root = tmp_path / "runtime_data" / "tmp" / "selector_score_return_candidate_plan_diff"

    _write_full_snapshot(snapshot_root, "2026-01-01", [0.9, 0.1])
    _write_full_snapshot(snapshot_root, "2026-01-02", [0.8, 0.2])
    _write_full_snapshot(snapshot_root, "2026-01-03", [0.7, 0.3])
    _write_stock_daily(stock_root, "AAA.SZ", [10.0, 11.0, 12.0, 13.0, 14.0, 15.0])
    _write_stock_daily(stock_root, "BBB.SZ", [10.0, 10.5, 10.0, 9.5, 9.0, 8.5])
    _write_baseline_plans(plan_root)
    _write_accounting_snapshot(tmp_path)

    report = build_report(
        snapshot_root=snapshot_root,
        plan_root=plan_root,
        extra_plan_roots=[],
        include_reset_archives=False,
        recursive_extra_roots=False,
        evaluate_forward_returns=False,
        stock_daily_symbol_root=stock_root,
        forward_horizon_days=5,
        score_return_horizons=[1],
        min_score_return_calibration_samples=1,
        cost_floor=0.002,
        max_snapshots=0,
        max_plan_days=0,
    )

    captured_account_configs: list[dict] = []

    def _fake_generate_plan(**kwargs) -> None:
        captured_account_configs.append(dict(kwargs["account_config"] or {}))
        output_dir = Path(str(kwargs["output_dir"]))
        output_dir.mkdir(parents=True, exist_ok=True)
        trader_types = kwargs.get("trader_types")
        label = "default" if trader_types is None else str(list(trader_types)[0])
        snapshot_path = Path(
            kwargs["plan_inputs"]["default"]["candidate_pool"]["stock_selection_snapshot_paths"]["runtime_history"]
        )
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        by_trader = snapshot["stock_selection_by_trader"]
        trader_payload = by_trader["stable" if label == "default" else label]
        symbol = str(trader_payload["selected_symbols"][0])
        payload = {
            "signals": [{"symbol": symbol, "target_position": 0.2, "action_hint": "buy"}],
            "trading_plan": {
                "orders": [{"symbol": symbol, "target_position": 0.2, "action": "buy"}],
                "status": "success",
            },
        }
        write_json_test_file(output_dir / f"trading_plan_{label}.json", payload)

    diff = diagnostics._run_isolated_candidate_plan_diff(
        report,
        snapshot_root=snapshot_root,
        baseline_plan_root=plan_root,
        output_root=out_root,
        horizon_days=1,
        plan_generator=_fake_generate_plan,
    )

    assert diff["status"] == "ready"
    assert diff["formal_use_allowed"] is False
    assert diff["score_policy"] == "expected_score"
    assert diff["account_context_summary"]["status"] == "ready"
    assert diff["account_context_summary"]["formal_accounting_write_allowed"] is False
    assert diff["score_shape_observation"]["min_candidate_top10_jaccard_with_raw"] == 1.0
    assert diff["score_shape_observation"]["lanes_with_candidate_top10_order_changed"] == 4
    assert captured_account_configs
    assert captured_account_configs[0]["total_value"] == 10000.0
    assert captured_account_configs[0]["available_cash"] == 1234.0
    assert captured_account_configs[0]["positions"]["BBB.SZ"]["shares"] == 100.0
    assert diff["requires_bounded_behavior_review"] is True
    assert diff["snapshot_summary"]["score_shape_by_trader"]["stable"]["candidate_score_distinct_count"] >= 1
    assert diff["root_cause_summary"]["recommended_next_action"]
    assert diff["candidate_snapshot_path"].startswith(out_root.as_posix())
    assert diff["candidate_plan_dir"].startswith(out_root.as_posix())
    assert not (tmp_path / "reports" / "trader_plans" / "2026-01-03" / "candidate_plan_bounded_diff.json").exists()

    samples = diagnostics._run_isolated_candidate_plan_diff_samples(
        report,
        snapshot_root=snapshot_root,
        baseline_plan_root=plan_root,
        output_root=out_root,
        horizon_days=1,
        sample_days=1,
        plan_generator=_fake_generate_plan,
    )

    assert samples["status"] == "ready"
    assert samples["formal_use_allowed"] is False
    assert samples["sample_day_count"] == 1
    assert samples["ready_sample_count"] == 1
    assert samples["samples_with_new_candidate_no_actionable_signal_count"] == 0
    assert samples["score_shape_observation"]["samples_with_candidate_top10_order_change"] == 1
    assert samples["samples_outside_contract_weight_bounds_count"] == 0
    assert samples["sample_dates"] == ["2026-01-03"]
    assert (out_root / "candidate_plan_bounded_diff_sample_last.json").exists()
