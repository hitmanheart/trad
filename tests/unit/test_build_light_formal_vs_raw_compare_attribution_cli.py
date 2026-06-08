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

import pytest
from _pytest.capture import CaptureFixture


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
                    "source_traders": ["policy_hold_carry_forward"],
                    "override_reason": "trading_policy_hold_carry_forward_without_exit_signal",
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.1,
                    "source_traders": ["trend"],
                    "override_reason": "trading_policy_max_position_size_cap",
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

    module._trading_day_gap.cache_clear()
    module._trading_day_gap = lambda start_day, end_day: {  # type: ignore[assignment]
        ("2026-05-27", "2026-06-02"): 4,
        ("2026-06-02", "2026-06-02"): 0,
    }.get((start_day, end_day), 0)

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
    aging = out["carry_forward_aging"]
    assert aging["sample_count"] == 1
    assert aging["lot_metadata_ready_count"] == 1
    assert aging["diagnostic_priority"] == "secondary"
    assert aging["not_primary_optimization_target"] is True
    assert aging["latest_buy_trading_day_age"]["max"] == 0
    assert aging["oldest_lot_trading_day_age"]["max"] == 4
    assert aging["latest_buy_threshold_counts"]["gt_5"] == 0
    assert (sandbox / "light_formal_vs_raw_compare_attribution_last.json").exists()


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
                    "override_reason": "raw_trader_adapter_no_formal_downstream_constraints",
                },
                {
                    "symbol": "BBB",
                    "target_position": 0.16,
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
