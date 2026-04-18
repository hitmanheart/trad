"""
文件路径：tests/unit/test_held_action_score_report_service.py
文件名：test_held_action_score_report_service.py
文件职责：保护 held_action_score 影子读板服务的最小契约，避免误接入正式持仓裁决、下单或 RL 训练标签。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.held_action_score_report_service import generate_held_action_score_report


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _walk_keys(payload: Any) -> list[str]:
    keys: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            keys.append(str(key))
            keys.extend(_walk_keys(value))
    elif isinstance(payload, list):
        for item in payload:
            keys.extend(_walk_keys(item))
    return keys


def test_generate_held_action_score_report_reads_held_snapshots_and_writes_history(tmp_path: Path) -> None:
    reports_root = tmp_path / "reports" / "trader_plans"
    output_root = tmp_path / "runtime_data"
    plan_dir = reports_root / "2026-04-18"
    _write_json(
        plan_dir / "trading_plan_stable.json",
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "seat_action_mode": "active_buy",
                    "confidence": 0.72,
                    "urgency": 0.63,
                    "target_position": 0.08,
                    "reasoning": "held_add_minimal(trend_ok=True)",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_add_minimal",
                        "current_position_ratio": 0.02,
                        "target_position": 0.08,
                        "approved_buying_power": 2000.0,
                        "deployable_cash": 8000.0,
                        "style_metrics": {"trend_strength": 0.05},
                    },
                }
            ],
            "diagnostics": {
                "trader": {
                    "seat_state_action_summary": {
                        "seat_action_mode_counts": {"active_buy": 1},
                        "held_reasoning_snapshot_reason_counts": {"held_add_minimal": 1},
                        "held_add_count": 1,
                    }
                }
            },
        },
    )
    _write_json(
        plan_dir / "trading_plan_trend.json",
        {
            "signals": [
                {
                    "symbol": "000002.SZ",
                    "owner_trader": "trend",
                    "seat_action_mode": "held_reduce",
                    "confidence": 0.6,
                    "reasoning": "held_reduce_minimal(trend_softened=True)",
                    "held_reasoning_snapshot": {
                        "reasoning_key": "held_reduce_minimal",
                        "current_position_ratio": 0.12,
                        "sellable_shares": 300.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.5,
                    },
                }
            ],
            "trader_evidence": {
                "diagnostics": {
                    "trader": {
                        "seat_state_action_summary": {
                            "seat_action_mode_counts": {"held_reduce": 1},
                            "held_reasoning_snapshot_reason_counts": {"held_reduce_minimal": 1},
                        }
                    }
                }
            },
        },
    )

    out = generate_held_action_score_report(
        output_root=output_root,
        reports_root=reports_root,
        as_of_date="2026-04-18",
        write=True,
        history_keep=3,
    )

    assert out["status"] == "ok"
    assert out["schema_version"] == "held_action_score_v0"
    assert out["evidence_mode"] == "shadow"
    assert out["formal_use_allowed"] is False
    assert out["rl_visibility"] == "readonly_candidate"
    assert out["summary"]["available_trader_count"] == 2
    assert out["summary"]["held_action_count"] == 2
    stable_action = out["per_trader"]["stable"]["actions"][0]
    assert stable_action["action_hint"] == "add_candidate"
    assert stable_action["formal_use_allowed"] is False
    assert stable_action["rl_visibility"] == "readonly_candidate"
    assert stable_action["snapshot_metrics"]["current_position_ratio"] == 0.02
    assert "target_position" not in _walk_keys(stable_action)
    trend_action = out["per_trader"]["trend"]["actions"][0]
    assert trend_action["action_hint"] == "reduce"
    assert trend_action["reasoning_key"] == "held_reduce_minimal"
    assert out["per_trader"]["opportunistic"]["status"] == "missing_held_action_inputs"
    assert (output_root / "tmp" / "held_action_score_report_last.json").exists()
    history_files = list((output_root / "tmp" / "held_action_score_report_history").glob("2026-04-18_*.json"))
    assert history_files


def test_generate_held_action_score_report_marks_missing_inputs(tmp_path: Path) -> None:
    out = generate_held_action_score_report(
        output_root=tmp_path / "runtime_data",
        reports_root=tmp_path / "reports" / "trader_plans",
        write=False,
    )

    assert out["status"] == "missing_held_action_score_inputs"
    assert out["formal_use_allowed"] is False
    assert out["summary"]["available_trader_count"] == 0
    assert out["per_trader"]["stable"]["status"] == "missing_held_action_inputs"
