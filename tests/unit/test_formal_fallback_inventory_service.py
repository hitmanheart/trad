"""
文件路径：tests/unit/test_formal_fallback_inventory_service.py
文件名：test_formal_fallback_inventory_service.py
文件职责：验证正式链 fallback 只读清单能识别源码线索与当前 runtime 触发情况。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.formal_fallback_inventory_service import generate_formal_fallback_inventory


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_formal_fallback_inventory_detects_runtime_order_and_seat_fallbacks(tmp_path: Path) -> None:
    root = tmp_path
    src = root / "zservices" / "trading" / "demo_order_builder.py"
    src.parent.mkdir(parents=True)
    src.write_text(
        "\n".join(
            [
                "def demo():",
                "    return 'signal_meta_budget_fallback'",
                "def demo2():",
                "    return 'seat_ledger_named_seat_missing_budget_limit_fallback'",
            ]
        ),
        encoding="utf-8",
    )
    _write_json(
        root / "reports" / "trader_plans" / "2026-06-09" / "trading_plan_trend.json",
        {
            "diagnostics": {
                "executable_orders": {
                    "seat_budget_signal_fallback_count": 1,
                    "seat_budget_signal_fallback_preview": [
                        {
                            "symbol": "000001.SZ",
                            "seat_id": "trend",
                            "fallback_budget": 45000.0,
                            "fallback_source": "signal_meta_budget_fallback",
                        }
                    ],
                    "seat_budget_guard": {
                        "seats": {
                            "trend": {
                                "constraints_applied": [
                                    "no_owned_signals_today",
                                    "seat_ledger_named_seat_missing_budget_limit_fallback",
                                ]
                            }
                        }
                    },
                }
            }
        },
    )
    report = generate_formal_fallback_inventory(
        repo_root=root,
        scan_roots=("zservices",),
        write=False,
    )

    by_id = {row["surface_id"]: row for row in report["surfaces"]}
    assert report["facts_only"] is True
    assert by_id["order_signal_meta_budget_fallback"]["current_runtime_triggered"] is True
    assert by_id["seat_ledger_named_seat_budget_limit_fallback"]["current_runtime_triggered"] is True
    assert by_id["selector_legacy_traditional_fallback_lane"]["current_runtime_triggered"] is False
    assert by_id["selector_legacy_traditional_fallback_lane"]["current_policy"] == "retired_source_removed"
    assert by_id["order_signal_meta_budget_fallback"]["source_ref_count"] >= 1
    assert "order_signal_meta_budget_fallback" in report["summary"]["active_triggered_surface_ids"]
    assert "selector_legacy_traditional_fallback_lane" not in report["summary"]["retire_first_surface_ids"]
    assert not (root / "runtime_data" / "formal_fallback_inventory_last.json").exists()


def test_formal_fallback_inventory_marks_rl_block_as_protective(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "reports" / "trader_plans" / "2026-06-09" / "trading_plan_stable.json",
        {
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        "fallback_blocked": True,
                        "decision_source": "rl_error",
                    }
                }
            }
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {row["surface_id"]: row for row in report["surfaces"]}
    assert by_id["rl_serving_rule_fallback_blocked"]["current_runtime_triggered"] is True
    assert by_id["rl_serving_rule_fallback_blocked"]["status"] == "protective_triggered"
    assert by_id["rl_serving_rule_fallback_blocked"]["business_harm"] == "protective"


def test_formal_fallback_inventory_does_not_count_reset_seed_as_active_fallback(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "runtime_data" / "paper_trading_last.json",
        {
            "status": "ok",
            "run_id": "trading_reset_20260610_103732_initial_account",
            "purpose": "formal_account_epoch_initial_state",
            "window_end": "2026-06-10",
            "result": {
                "account_source": "account_epoch_initial_state",
                "portfolio_history": [
                    {
                        "date": "2026-06-10",
                        "cash": 200000.0,
                        "portfolio_value": 200000.0,
                        "positions": {},
                    }
                ],
            },
            "reasons": [],
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {row["surface_id"]: row for row in report["surfaces"]}
    seed = by_id["account_epoch_cold_start_seed"]
    assert seed["current_runtime_triggered"] is False
    assert seed["current_policy"] == "not_fallback_reset_seed"
    assert seed["status"] == "reset_seed_not_observed"
    assert "account_epoch_cold_start_seed" not in report["summary"]["active_triggered_surface_ids"]
    assert "account_epoch_cold_start_seed" not in report["summary"]["retire_first_surface_ids"]


def test_formal_fallback_inventory_flags_only_current_registry_degraded_read(tmp_path: Path) -> None:
    root = tmp_path
    _write_json(
        root / "runtime_data" / "trader_rl_incumbent_registry.json",
        {
            "schema_version": 1,
            "incumbents": {
                "stable": {
                    "summary": {
                        "approx_window_profitability_after_fee_20d_source": (
                            "trader_window_band_eval_summaries.band_20d.profitability_mean_degraded_read"
                        )
                    }
                }
            },
        },
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("zservices",), write=False)

    by_id = {row["surface_id"]: row for row in report["surfaces"]}
    rl = by_id["rl_promotion_degraded_read_metrics"]
    assert rl["current_runtime_triggered"] is True
    assert rl["status"] == "active_triggered"
    assert "rl_promotion_degraded_read_metrics" in report["summary"]["active_triggered_surface_ids"]
    assert "rl_promotion_degraded_read_metrics" not in report["summary"]["retire_first_surface_ids"]


def test_formal_fallback_inventory_flags_stock_selector_repair_fallback_label_source(tmp_path: Path) -> None:
    root = tmp_path
    src = root / "tools" / "run_stock_selector_quality_repair.py"
    src.parent.mkdir(parents=True)
    src.write_text(
        "\n".join(
            [
                "def demo():",
                "    return 'fallback_label_suggested_command'",
                "def demo2():",
                "    return 'do_not_adopt_same_preset_run_fallback_label_domain_experiment'",
            ]
        ),
        encoding="utf-8",
    )

    report = generate_formal_fallback_inventory(repo_root=root, scan_roots=("tools",), write=False)

    by_id = {row["surface_id"]: row for row in report["surfaces"]}
    surface = by_id["stock_selector_quality_repair_fallback_label_suggestion"]
    assert surface["source_ref_count"] == 2
    assert surface["current_policy"] == "retired_source_removed"
    assert surface["current_runtime_triggered"] is False
    assert surface["status"] == "not_observed_in_current_runtime"
