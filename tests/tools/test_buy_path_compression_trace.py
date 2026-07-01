"""
文件路径：tests/tools/test_buy_path_compression_trace.py
文件名：test_buy_path_compression_trace.py
文件职责：验证 buy_path_compression_trace 只读工具契约稳定，确保逐层压缩读法不新造第二套语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from tests.fixtures.common import JsonFileWriter


def _as_dict(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _as_list_of_dict(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [cast(dict[str, Any], item) for item in value if isinstance(item, dict)]


def test_generate_buy_path_compression_trace(tmp_path: Path, json_file_writer: JsonFileWriter) -> None:
    from zservices.review.buy_path_compression_trace_service import generate_buy_path_compression_trace

    plan_root = tmp_path / "plans"
    day_dir = plan_root / "2026-05-14"
    payload = {
        "signals": [
            {
                "symbol": "AAA.SZ",
                "owner_trader": "trend",
                "seat_id": "trend",
                "seat_action_mode": "active_buy",
                "current_position": 0.02,
                "local_intended_target_position_before_position_sizing": 0.20,
                "policy_original_target_position": 0.12,
                "final_target_position": 0.08,
                "target_position": 0.08,
            },
            {
                "symbol": "BBB.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "seat_action_mode": "active_buy",
                "local_intended_target_position_before_position_sizing": 0.10,
                "policy_original_target_position": 0.10,
                "final_target_position": 0.10,
                "target_position": 0.10,
            },
        ],
        "diagnostics": {
            "rebalance_scheduler": {
                "per_symbol": {
                    "AAA.SZ": {
                        "current_position": 0.02,
                        "desired_delta_position": 0.06,
                        "scheduled_target_today": 0.05,
                        "target_position_source": "upstream_final_target_position",
                        "local_urgency_source": "learning_intent_successor_v1",
                    },
                    "BBB.SZ": {
                        "current_position": 0.00,
                        "desired_delta_position": 0.10,
                        "scheduled_target_today": 0.10,
                        "target_position_source": "upstream_final_target_position",
                        "local_urgency_source": "learning_intent_successor_v1",
                    },
                }
            }
        },
        "trading_plan": {
            "orders": [
                {"symbol": "BBB.SZ", "action": "buy", "quantity": 100, "value": 1000.0, "policy_scope": "seat", "owner_trader": "stable", "seat_id": "stable"},
            ]
        },
    }
    json_file_writer(day_dir / "trading_plan_default.json", payload)

    out = generate_buy_path_compression_trace(
        as_of_date="2026-05-14",
        input_root=plan_root,
        output_root=tmp_path / "runtime_data" / "test",
        write=True,
    )

    assert out.get("schema_id") == "buy_path_compression_trace_v1"
    assert out.get("facts_only") is True
    assert out.get("read_only") is True
    assert out.get("status") == "ok"
    rows = _as_list_of_dict(out.get("rows"))
    assert len(rows) == 2

    aaa = next(row for row in rows if row.get("symbol") == "AAA.SZ")
    assert abs(float(_as_dict(aaa.get("learning_intent")).get("local_intended_target_position_before_position_sizing") or 0.0) - 0.20) < 1e-9
    assert abs(float(_as_dict(aaa.get("position_sizing")).get("final_target_position") or 0.0) - 0.08) < 1e-9
    assert abs(float(_as_dict(aaa.get("rebalance_scheduler")).get("scheduled_target_today") or 0.0) - 0.05) < 1e-9
    assert str(_as_dict(aaa.get("compression_judgement")).get("dominant_layer") or "") == "order_builder_or_execution_constraint"

    bbb = next(row for row in rows if row.get("symbol") == "BBB.SZ")
    orders_preview = _as_list_of_dict(_as_dict(bbb.get("execution")).get("orders_preview"))
    assert str(orders_preview[0].get("action") or "") == "buy"

    written = json.loads((tmp_path / "runtime_data" / "test" / "review" / "buy_path_compression_trace_last.json").read_text(encoding="utf-8"))
    assert written.get("status") == "ok"
    assert _as_dict(written.get("usage_contract")).get("result_usage_scope") == "buy_path_readonly_trace_only"


def test_generate_buy_path_compression_trace_filters_symbols(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    from zservices.review.buy_path_compression_trace_service import generate_buy_path_compression_trace

    plan_root = tmp_path / "plans"
    day_dir = plan_root / "2026-05-15"
    payload = {
        "signals": [
            {
                "symbol": "AAA.SZ",
                "owner_trader": "trend",
                "local_intended_target_position_before_position_sizing": 0.20,
                "policy_original_target_position": 0.12,
                "final_target_position": 0.08,
            },
            {
                "symbol": "BBB.SZ",
                "owner_trader": "stable",
                "local_intended_target_position_before_position_sizing": 0.10,
                "policy_original_target_position": 0.10,
                "final_target_position": 0.10,
            },
        ],
        "diagnostics": {"rebalance_scheduler": {"per_symbol": {}}},
        "trading_plan": {"orders": []},
    }
    json_file_writer(day_dir / "trading_plan_default.json", payload)

    out = generate_buy_path_compression_trace(
        as_of_date="2026-05-15",
        input_root=plan_root,
        output_root=tmp_path / "runtime_data" / "test",
        symbols=["BBB.SZ", "MISS.SZ"],
        write=False,
    )

    rows = _as_list_of_dict(out.get("rows"))
    assert [str(row.get("symbol") or "") for row in rows] == ["BBB.SZ"]
    assert _as_dict(out.get("summary")).get("symbol_count") == 1


def test_generate_buy_path_compression_trace_reads_final_only_historical_sample(
    tmp_path: Path,
    json_file_writer: JsonFileWriter,
) -> None:
    from zservices.review.buy_path_compression_trace_service import generate_buy_path_compression_trace

    plan_root = tmp_path / "plans"
    day_dir = plan_root / "2026-06-18"
    payload = {
        "signals": [
            {
                "symbol": "AAA.SZ",
                "owner_trader": "trend",
                "local_intended_target_position_before_position_sizing": 0.15,
                "policy_original_target_position": 0.10,
                "final_target_position": 0.08,
            }
        ],
        "diagnostics": {"rebalance_scheduler": {"per_symbol": {}}},
        "trading_plan": {"orders": []},
    }
    json_file_writer(day_dir / "trading_plan_final.json", payload)

    out = generate_buy_path_compression_trace(
        as_of_date="2026-06-18",
        input_root=plan_root,
        output_root=tmp_path / "runtime_data" / "test",
        write=False,
    )

    assert out.get("status") == "ok"
    rows = _as_list_of_dict(out.get("rows"))
    assert len(rows) == 1
    assert str(rows[0].get("symbol") or "") == "AAA.SZ"
