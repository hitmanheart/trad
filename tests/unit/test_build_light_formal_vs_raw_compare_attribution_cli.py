"""
文件路径：tests/unit/test_build_light_formal_vs_raw_compare_attribution_cli.py
文件名：test_build_light_formal_vs_raw_compare_attribution_cli.py
文件职责：保护 light formal vs raw compare 归因摘要脚本的输出口径与 carry-forward 年龄统计。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

from _pytest.capture import CaptureFixture


class _TradingDayGapFn(Protocol):
    def __call__(self, start_day: str, end_day: str) -> int: ...

    def cache_clear(self) -> None: ...


class _AttributionModule(Protocol):
    _trading_day_gap: _TradingDayGapFn


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py")
    spec = importlib.util.spec_from_file_location("build_light_formal_vs_raw_compare_attribution", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_light_formal_vs_raw_compare_attribution_builds_reason_and_carry_forward_age_summary(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    formal_root = sandbox / "compare" / "formal_resolved"
    raw_root = sandbox / "compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    _write_json(
        formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.2,
                    "local_intended_target_position_before_position_sizing": 0.1,
                    "local_action_intent_before_h3_team_gate_orders": "hold",
                    "seat_action_mode": "held_keep",
                    "signal_action": "hold",
                    "source_traders": ["policy_hold_carry_forward"],
                    "override_reason": "trading_policy_hold_carry_forward_without_exit_signal",
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.1,
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "local_action_intent_before_h3_team_gate_orders": "increase",
                    "seat_action_mode": "active_buy",
                    "signal_action": "buy",
                    "source_traders": ["trend"],
                    "override_reason": "trading_policy_max_position_size_cap",
                },
            ],
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "BBB",
                        "action": "buy",
                    }
                ]
            },
        },
    )
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.0,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.2,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                },
            ]
        },
    )
    _write_json(
        seat_ledger_root / "2026-06-02_seat_ledger.json",
        {
            "seats": {
                "default": {
                    "positions": {
                        "AAA": {
                            "purchase_lots": [
                                {"buy_date": "2026-05-27", "quantity": 100.0, "cost_price": 10.0},
                                {"buy_date": "2026-06-02", "quantity": 50.0, "cost_price": 10.2},
                            ]
                        }
                    }
                }
            }
        },
    )
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare": {"headline": "formal 长窗收益高于 RAW"},
            "formal": {"metrics": {"total_return": 0.11, "max_drawdown": -0.08, "trade_count": 10}},
            "raw": {"metrics": {"total_return": 0.05, "max_drawdown": -0.12, "trade_count": 6}},
            "compare_plan_roots": {
                "formal_resolved_root": formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    typed_module = cast(_AttributionModule, module)
    typed_module._trading_day_gap.cache_clear()
    typed_module._trading_day_gap = cast(_TradingDayGapFn, lambda start_day, end_day: {
        ("2026-05-27", "2026-06-02"): 4,
        ("2026-06-02", "2026-06-02"): 0,
    }.get((start_day, end_day), 0))

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=True,
    )

    assert out["status"] == "ok"
    assert out["constraint_attribution"]["delta_pattern_counts"] == {
        "formal_below_raw": 1,
        "raw_zero_formal_positive": 1,
    }
    assert out["constraint_attribution"]["override_reason_counts"] == {
        "trading_policy_hold_carry_forward_without_exit_signal": 1,
        "trading_policy_max_position_size_cap": 1,
    }
    assert out["constraint_attribution"]["override_reason_summary"] == {
        "trading_policy_hold_carry_forward_without_exit_signal": {
            "count": 1,
            "owner_counts": {
                "unknown": 1,
            },
            "source_trader_counts": {
                "policy_hold_carry_forward": 1,
            },
            "unique_day_count": 1,
            "unique_day_segment_return_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_value_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_win_counts": {
                "flat": 1,
            },
        },
        "trading_policy_max_position_size_cap": {
            "count": 1,
            "owner_counts": {
                "unknown": 1,
            },
            "source_trader_counts": {
                "trend": 1,
            },
            "unique_day_count": 1,
            "unique_day_segment_return_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_value_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_win_counts": {
                "flat": 1,
            },
        },
    }
    aging = out["carry_forward_aging"]
    assert aging["sample_count"] == 1
    assert aging["lot_metadata_ready_count"] == 1
    assert aging["diagnostic_priority"] == "secondary"
    assert aging["not_primary_optimization_target"] is True
    assert aging["latest_buy_trading_day_age"]["max"] == 0
    assert aging["oldest_lot_trading_day_age"]["max"] == 4
    assert aging["latest_buy_threshold_counts"]["gt_5"] == 0
    assert (sandbox / "light_formal_vs_raw_compare_attribution_last.json").exists()
    behavior = out["behavior_path_attribution"]
    assert behavior["formal_signal_row_count"] == 2
    assert behavior["local_action_counts"] == {"hold": 1, "increase": 1}
    assert behavior["target_effect_counts"] == {
        "formal_above_local": 1,
        "formal_trims_below_local": 1,
    }
    assert behavior["formal_order_outcome_counts"] == {"buy": 1, "no_formal_order": 1}


def test_build_light_formal_vs_raw_compare_attribution_cli_reports_success(
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    module = _load_module()
    compare_last = tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {"formal_resolved_root": str(tmp_path / "missing"), "raw_root": str(tmp_path / "missing2")},
            "round2": {"snapshot_build": {"seat_ledger_history_dir": str(tmp_path / "missing3")}},
        },
    )

    code = module.main(["--compare-last", compare_last.as_posix()])
    captured = capsys.readouterr().out

    assert code == 1
    assert "build_light_formal_vs_raw_compare_attribution missing_inputs" in captured


def test_generate_light_formal_vs_raw_compare_attribution_infers_position_sizing_boundary_reason(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    formal_root = sandbox / "compare" / "formal_resolved"
    raw_root = sandbox / "compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    _write_json(
        formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.0,
                    "policy_original_target_position": 0.0,
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "policy_applied": True,
                    "source_traders": ["explorer"],
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.3,
                    "policy_original_target_position": 0.3,
                    "local_intended_target_position_before_position_sizing": 0.16,
                    "policy_applied": True,
                    "source_traders": ["stable"],
                },
            ]
        },
    )
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.2,
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "policy_original_target_position": 0.0,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.16,
                    "local_intended_target_position_before_position_sizing": 0.16,
                    "policy_original_target_position": 0.3,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                },
            ]
        },
    )
    _write_json(seat_ledger_root / "2026-06-02_seat_ledger.json", {"seats": {}})
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {
                "formal_resolved_root": formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=False,
    )

    assert out["status"] == "ok"
    assert out["constraint_attribution"]["delta_pattern_counts"] == {
        "formal_above_raw": 1,
        "raw_positive_formal_zero": 1,
    }
    assert out["constraint_attribution"]["override_reason_counts"] == {
        "position_sizing_formal_boundary_keep_policy_target": 2,
    }
    assert out["constraint_attribution"]["delta_pattern_by_actual_raw_source"] == {
        "from_local_intended": {
            "formal_above_raw": 1,
            "raw_positive_formal_zero": 1,
        }
    }
    assert out["constraint_attribution"]["override_reason_counts_by_actual_raw_source"] == {
        "from_local_intended": {
            "position_sizing_formal_boundary_keep_policy_target": 2,
        }
    }
    assert out["constraint_attribution"]["from_local_intended_constraint_effect_counts_by_reason"] == {
        "position_sizing_formal_boundary_keep_policy_target": {
            "formal_kept_at_policy_original_above_local": 1,
            "local_alpha_zeroed": 1,
        }
    }
    assert out["constraint_attribution"]["delta_pattern_by_actual_raw_source_and_reason"] == {
        "from_local_intended": {
            "position_sizing_formal_boundary_keep_policy_target": {
                "formal_above_raw": 1,
                "raw_positive_formal_zero": 1,
            }
        }
    }
    assert out["same_source_formal_row_attribution"]["inferred_raw_target_source_counts"] == {
        "from_local_intended": 2,
    }
    assert out["raw_adapter_source_breakdown"]["actual_raw_root_source_counts"] == {
        "from_local_intended": 2,
    }
    assert out["same_source_formal_row_attribution"]["sample_differences"][0][
        "same_source_inferred_raw_target_source"
    ] == "from_local_intended"


def test_generate_light_formal_vs_raw_compare_attribution_excludes_surface_mismatch_from_override_counts(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    formal_root = sandbox / "compare" / "formal_resolved"
    raw_root = sandbox / "compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    _write_json(
        formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.1,
                    "policy_original_target_position": 0.3,
                    "override_reason": "trading_policy_target_gross_exposure_cap",
                    "source_traders": ["stable"],
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.2,
                    "policy_original_target_position": 0.3,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "source_traders": ["trend"],
                },
            ]
        },
    )
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "BBB",
                    "target_position": 0.15,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "source_traders": ["trend"],
                },
                {
                    "symbol": "CCC",
                    "target_position": 0.12,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "source_traders": ["explorer"],
                },
            ]
        },
    )
    _write_json(seat_ledger_root / "2026-06-02_seat_ledger.json", {"seats": {}})
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {
                "formal_resolved_root": formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=False,
    )

    assert out["status"] == "ok"
    assert out["constraint_attribution"]["comparison_scope"] == "shared_symbol_rows_only"
    assert out["constraint_attribution"]["surface_mismatch_excluded_from_override_attribution"] is True
    assert out["constraint_attribution"]["surface_mismatch_counts"] == {
        "formal_only_symbol": 1,
        "raw_only_symbol": 1,
    }
    assert out["constraint_attribution"]["surface_mismatch_summary_by_type"] == {
        "formal_only_symbol": {
            "count": 1,
            "unique_day_count": 1,
            "reason_counts": {
                "trading_policy_target_gross_exposure_cap": 1,
            },
            "owner_counts": {
                "unknown": 1,
            },
            "source_trader_counts": {
                "stable": 1,
            },
            "unique_day_segment_return_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_value_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_win_counts": {
                "flat": 1,
            },
            "reason_summary": {
                "trading_policy_target_gross_exposure_cap": {
                    "count": 1,
                    "owner_counts": {
                        "unknown": 1,
                    },
                    "source_trader_counts": {
                        "stable": 1,
                    },
                    "unique_day_count": 1,
                    "unique_day_segment_return_delta_raw_minus_formal": {
                        "count": 1,
                        "min": 0.0,
                        "p50": 0.0,
                        "p80": 0.0,
                        "p90": 0.0,
                        "max": 0.0,
                        "mean": 0.0,
                    },
                    "unique_day_value_delta_raw_minus_formal": {
                        "count": 1,
                        "min": 0.0,
                        "p50": 0.0,
                        "p80": 0.0,
                        "p90": 0.0,
                        "max": 0.0,
                        "mean": 0.0,
                    },
                    "unique_day_win_counts": {
                        "flat": 1,
                    },
                }
            },
        },
        "raw_only_symbol": {
            "count": 1,
            "unique_day_count": 1,
            "reason_counts": {
                "raw_trader_adapter_no_formal_downstream_constraints": 1,
            },
            "owner_counts": {
                "unknown": 1,
            },
            "source_trader_counts": {
                "explorer": 1,
            },
            "unique_day_segment_return_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_value_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_win_counts": {
                "flat": 1,
            },
            "reason_summary": {
                "raw_trader_adapter_no_formal_downstream_constraints": {
                    "count": 1,
                    "owner_counts": {
                        "unknown": 1,
                    },
                    "source_trader_counts": {
                        "explorer": 1,
                    },
                    "unique_day_count": 1,
                    "unique_day_segment_return_delta_raw_minus_formal": {
                        "count": 1,
                        "min": 0.0,
                        "p50": 0.0,
                        "p80": 0.0,
                        "p90": 0.0,
                        "max": 0.0,
                        "mean": 0.0,
                    },
                    "unique_day_value_delta_raw_minus_formal": {
                        "count": 1,
                        "min": 0.0,
                        "p50": 0.0,
                        "p80": 0.0,
                        "p90": 0.0,
                        "max": 0.0,
                        "mean": 0.0,
                    },
                    "unique_day_win_counts": {
                        "flat": 1,
                    },
                }
            },
        },
    }
    assert out["constraint_attribution"]["delta_pattern_counts"] == {
        "formal_above_raw": 1,
    }
    assert out["constraint_attribution"]["override_reason_counts"] == {
        "trading_policy_turnover_buy_budget_cap": 1,
    }
    assert out["constraint_attribution"]["override_reason_summary"] == {
        "trading_policy_turnover_buy_budget_cap": {
            "count": 1,
            "owner_counts": {
                "unknown": 1,
            },
            "source_trader_counts": {
                "trend": 1,
            },
            "unique_day_count": 1,
            "unique_day_segment_return_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_value_delta_raw_minus_formal": {
                "count": 1,
                "min": 0.0,
                "p50": 0.0,
                "p80": 0.0,
                "p90": 0.0,
                "max": 0.0,
                "mean": 0.0,
            },
            "unique_day_win_counts": {
                "flat": 1,
            },
        }
    }
    assert out["constraint_attribution"]["delta_pattern_by_actual_raw_source"] == {
        "from_target_position_fallback": {
            "formal_above_raw": 1,
        }
    }
    assert out["constraint_attribution"]["override_reason_counts_by_actual_raw_source"] == {
        "from_target_position_fallback": {
            "trading_policy_turnover_buy_budget_cap": 1,
        }
    }
    assert out["constraint_attribution"]["from_local_intended_constraint_effect_counts_by_reason"] == {}
    assert out["constraint_attribution"]["delta_pattern_by_actual_raw_source_and_reason"] == {
        "from_target_position_fallback": {
            "trading_policy_turnover_buy_budget_cap": {
                "formal_above_raw": 1,
            }
        }
    }
    assert out["upstream_target_owner_attribution"]["comparison_scope"] == "formal_rows_vs_upstream_target_position"
    assert out["upstream_target_owner_attribution"]["delta_pattern_counts"] == {
        "formal_below_raw": 2,
    }
    assert out["upstream_target_owner_attribution"]["override_reason_counts"] == {
        "trading_policy_target_gross_exposure_cap": 1,
        "trading_policy_turnover_buy_budget_cap": 1,
    }
    assert out["same_source_formal_row_attribution"]["comparison_scope"] == "formal_rows_reconstructed_to_same_source_raw"
    assert out["same_source_formal_row_attribution"]["delta_pattern_counts"] == {
        "formal_below_raw": 2,
    }
    assert out["same_source_formal_row_attribution"]["override_reason_counts"] == {
        "trading_policy_target_gross_exposure_cap": 1,
        "trading_policy_turnover_buy_budget_cap": 1,
    }


def test_generate_light_formal_vs_raw_compare_attribution_reports_policy_original_raw_adapter_source(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    formal_root = sandbox / "compare" / "formal_resolved"
    raw_root = sandbox / "compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    _write_json(
        formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.0,
                    "policy_original_target_position": 0.2,
                    "override_reason": "trading_policy_stop_loss_enforced",
                    "source_traders": ["policy_hold_carry_forward"],
                }
            ]
        },
    )
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.2,
                    "policy_original_target_position": 0.2,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "source_traders": ["policy_hold_carry_forward"],
                }
            ]
        },
    )
    _write_json(seat_ledger_root / "2026-06-02_seat_ledger.json", {"seats": {}})
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {
                "formal_resolved_root": formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=False,
    )

    assert out["status"] == "ok"
    assert out["same_source_formal_row_attribution"]["inferred_raw_target_source_counts"] == {
        "from_policy_original_target_position": 1,
    }
    assert out["same_source_formal_row_attribution"]["delta_pattern_counts"] == {
        "raw_positive_formal_zero": 1,
    }
    assert out["raw_adapter_source_breakdown"]["actual_raw_root_source_counts"] == {
        "from_policy_original_target_position": 1,
    }
    assert out["constraint_attribution"]["delta_pattern_by_actual_raw_source"] == {
        "from_policy_original_target_position": {
            "raw_positive_formal_zero": 1,
        }
    }
    assert out["constraint_attribution"]["override_reason_counts_by_actual_raw_source"] == {
        "from_policy_original_target_position": {
            "trading_policy_stop_loss_enforced": 1,
        }
    }
    assert out["constraint_attribution"]["from_local_intended_constraint_effect_counts_by_reason"] == {}
    assert out["constraint_attribution"]["delta_pattern_by_actual_raw_source_and_reason"] == {
        "from_policy_original_target_position": {
            "trading_policy_stop_loss_enforced": {
                "raw_positive_formal_zero": 1,
            }
        }
    }


def test_generate_light_formal_vs_raw_compare_attribution_splits_turnover_buy_budget_cap_from_source_formal_surface_drift(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    current_formal_root = sandbox / "current_compare" / "formal_resolved"
    raw_root = sandbox / "source_compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    # Current formal has two turnover-buy rows.
    _write_json(
        current_formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.24,
                    "current_position": 0.0,
                    "policy_original_target_position": 0.3,
                    "local_intended_target_position_before_position_sizing": 0.16,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.22,
                    "current_position": 0.0,
                    "policy_original_target_position": 0.3,
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
            ]
        },
    )
    # raw_root only keeps BBB, aligned to source formal local_intended.
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "BBB",
                    "target_position": 0.2,
                    "policy_original_target_position": 0.3,
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                }
            ]
        },
    )
    # The raw_root source formal keeps BBB but not AAA.
    _write_json(
        raw_root.parent / "formal_resolved" / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "BBB",
                    "target_position": 0.18,
                    "policy_original_target_position": 0.3,
                    "local_intended_target_position_before_position_sizing": 0.2,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                }
            ]
        },
    )
    _write_json(seat_ledger_root / "2026-06-02_seat_ledger.json", {"seats": {}})
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {
                "formal_resolved_root": current_formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=False,
    )

    assert out["status"] == "ok"
    turnover_alignment = out["turnover_buy_budget_cap_source_formal_alignment"]
    assert turnover_alignment["status"] == "ok"
    assert turnover_alignment["comparison_scope"] == (
        "current_formal_turnover_buy_budget_cap_rows_vs_raw_root_source_formal"
    )
    assert turnover_alignment["alignment_counts"] == {
        "raw_equals_source_formal_local_intended": 1,
        "source_formal_missing": 1,
    }
    assert turnover_alignment["owner_counts"] == {"stable": 2}
    assert turnover_alignment["alignment_owner_counts"] == {
        "raw_equals_source_formal_local_intended": {"stable": 1},
        "source_formal_missing": {"stable": 1},
    }
    assert turnover_alignment["alignment_source_trader_counts"] == {
        "raw_equals_source_formal_local_intended": {"stable": 1},
        "source_formal_missing": {"stable": 1},
    }
    assert turnover_alignment["alignment_current_position_buckets"] == {
        "raw_equals_source_formal_local_intended": {"eq0": 1},
        "source_formal_missing": {"eq0": 1},
    }
    assert turnover_alignment["alignment_policy_original_buckets"] == {
        "raw_equals_source_formal_local_intended": {"eq_0.3": 1},
        "source_formal_missing": {"eq_0.3": 1},
    }
    assert turnover_alignment["alignment_local_intended_buckets"] == {
        "raw_equals_source_formal_local_intended": {"eq_0.2": 1},
        "source_formal_missing": {"gt0_other": 1},
    }
    assert turnover_alignment["alignment_unique_day_counts"] == {
        "raw_equals_source_formal_local_intended": 1,
        "source_formal_missing": 1,
    }
    turnover_effect = out["turnover_buy_budget_cap_local_intended_effect_summary"]
    assert turnover_effect["status"] == "ok"
    assert turnover_effect["effect_counts"] == {
        "upstream_high_target_capped_but_still_above_local": 1,
    }
    assert turnover_effect["focus_effects"]["local_alpha_trimmed_below_local"] == {
        "count": 0,
    }
    assert turnover_effect["focus_effects"]["upstream_high_target_capped_but_still_above_local"]["count"] == 1
    assert turnover_effect["focus_effects"]["upstream_high_target_capped_but_still_above_local"][
        "owner_counts"
    ] == {
        "stable": 1,
    }


def test_generate_light_formal_vs_raw_compare_attribution_builds_turnover_buy_budget_cap_effect_summary(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    formal_root = sandbox / "compare" / "formal_resolved"
    raw_root = sandbox / "compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    _write_json(
        formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.18,
                    "policy_original_target_position": 0.30,
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.25,
                    "policy_original_target_position": 0.30,
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
            ]
        },
    )
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.20,
                    "policy_original_target_position": 0.30,
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.20,
                    "policy_original_target_position": 0.30,
                    "local_intended_target_position_before_position_sizing": 0.20,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
            ]
        },
    )
    _write_json(seat_ledger_root / "2026-06-02_seat_ledger.json", {"seats": {}})
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {
                "formal_resolved_root": formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=False,
    )

    summary = out["turnover_buy_budget_cap_local_intended_effect_summary"]
    assert summary["status"] == "ok"
    assert summary["comparison_scope"] == "shared_symbol_rows_only_actual_raw_source_from_local_intended"
    assert summary["effect_counts"] == {
        "local_alpha_trimmed_below_local": 1,
        "upstream_high_target_capped_but_still_above_local": 1,
    }
    assert summary["focus_effects"]["local_alpha_trimmed_below_local"]["count"] == 1
    assert summary["focus_effects"]["local_alpha_trimmed_below_local"]["owner_counts"] == {
        "stable": 1,
    }
    assert summary["focus_effects"]["local_alpha_trimmed_below_local"]["source_trader_counts"] == {
        "stable": 1,
    }
    assert summary["focus_effects"]["local_alpha_trimmed_below_local"]["unique_day_count"] == 1
    assert summary["focus_effects"]["local_alpha_trimmed_below_local"]["unique_day_win_counts"] == {
        "flat": 1,
    }
    assert summary["focus_effects"]["upstream_high_target_capped_but_still_above_local"]["count"] == 1
    assert summary["focus_effects"]["upstream_high_target_capped_but_still_above_local"]["owner_counts"] == {
        "stable": 1,
    }
    assert summary["focus_effects"]["upstream_high_target_capped_but_still_above_local"][
        "source_trader_counts"
    ] == {
        "stable": 1,
    }
    assert summary["focus_effects"]["upstream_high_target_capped_but_still_above_local"][
        "unique_day_count"
    ] == 1
    assert summary["focus_effects"]["upstream_high_target_capped_but_still_above_local"][
        "unique_day_win_counts"
    ] == {
        "flat": 1,
    }


def test_generate_light_formal_vs_raw_compare_attribution_keeps_formal_only_turnover_buy_budget_cap_out_of_shared_override_counts(
    tmp_path: Path,
) -> None:
    module = _load_module()
    sandbox = tmp_path / "sandbox"
    formal_root = sandbox / "compare" / "formal_resolved"
    raw_root = sandbox / "compare" / "raw_intent"
    seat_ledger_root = sandbox / "round2" / "accounting" / "seat_ledger_history"

    _write_json(
        formal_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.22,
                    "policy_original_target_position": 0.30,
                    "override_reason": "trading_policy_turnover_buy_budget_cap",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.00,
                    "policy_original_target_position": 0.20,
                    "override_reason": "trading_policy_stop_loss_enforced",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                },
            ]
        },
    )
    _write_json(
        raw_root / "2026-06-02" / "trading_plan_final.json",
        {
            "signals": [
                {
                    "symbol": "BBB",
                    "target_position": 0.20,
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                    "owner_trader": "stable",
                    "source_traders": ["stable"],
                }
            ]
        },
    )
    _write_json(seat_ledger_root / "2026-06-02_seat_ledger.json", {"seats": {}})
    compare_last = sandbox / "raw_intent_vs_formal_long_window_compare_last.json"
    _write_json(
        compare_last,
        {
            "compare_plan_roots": {
                "formal_resolved_root": formal_root.as_posix(),
                "raw_root": raw_root.as_posix(),
            },
            "round2": {
                "snapshot_build": {
                    "seat_ledger_history_dir": seat_ledger_root.as_posix(),
                }
            },
        },
    )

    out = module.generate_light_formal_vs_raw_compare_attribution(
        compare_last_path=compare_last,
        output_path=sandbox / "light_formal_vs_raw_compare_attribution_last.json",
        write=False,
    )

    assert out["status"] == "ok"
    assert out["constraint_attribution"]["surface_mismatch_counts"] == {
        "formal_only_symbol": 1,
    }
    assert out["constraint_attribution"]["surface_mismatch_summary_by_type"]["formal_only_symbol"]["reason_counts"] == {
        "trading_policy_turnover_buy_budget_cap": 1,
    }
    assert out["constraint_attribution"]["override_reason_counts"] == {
        "trading_policy_stop_loss_enforced": 1,
    }
    assert out["upstream_target_owner_attribution"]["override_reason_counts"] == {
        "trading_policy_stop_loss_enforced": 1,
        "trading_policy_turnover_buy_budget_cap": 1,
    }
