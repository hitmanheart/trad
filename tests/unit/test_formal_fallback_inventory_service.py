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
    _write_json(
        root / "runtime_data" / "stock_selector_status.json",
        {
            "performance_stats": {
                "legacy_fallback_count": 2,
                "legacy_fallback_reason_counts": {"lgbm_ranker_unavailable_or_failed": 2},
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
    assert by_id["selector_legacy_traditional_fallback_lane"]["current_runtime_triggered"] is True
    assert by_id["order_signal_meta_budget_fallback"]["source_ref_count"] >= 1
    assert "order_signal_meta_budget_fallback" in report["summary"]["active_triggered_surface_ids"]
    assert "selector_legacy_traditional_fallback_lane" in report["summary"]["retire_first_surface_ids"]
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
