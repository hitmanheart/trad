"""
文件路径：tests/tools/test_check_index_minute_30m_backfill_plan.py
文件名：test_check_index_minute_30m_backfill_plan.py
文件职责：验证 INDEX_MINUTE_30M 回填工具只读输出退役状态，不再生成补数计划。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from config.data_download_config import INDEX_MINUTE_30M_SYMBOLS


def _load_tool_module() -> Any:
    tool_path = Path("tools/checks/check_index_minute_30m_backfill_plan.py").resolve()
    spec = importlib.util.spec_from_file_location("check_index_minute_30m_backfill_plan", str(tool_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)
    return mod


def test_backfill_plan_reports_retired_and_does_not_download(tmp_path: Path) -> None:
    tool = _load_tool_module()

    plan = tool.build_backfill_plan(
        raw_root=tmp_path / "raw",
        metadata_root=tmp_path / "metadata",
        as_of_date=date(2026, 5, 22),
    )

    assert plan["mode"] == "retired_no_download_no_backfill"
    assert plan["status"] == "retired"
    assert plan["reason"] == "idx_mins_permission_unavailable_retired"
    assert plan["fixed_symbols"] == INDEX_MINUTE_30M_SYMBOLS
    assert plan["ready_count"] == 0
    assert plan["required_count"] == 4
    assert set(plan["symbols"]) == set(INDEX_MINUTE_30M_SYMBOLS)
    assert all(item["status"] == "retired" for item in plan["symbols"].values())
    assert all(item["planned_segments"] == [] for item in plan["symbols"].values())


def test_backfill_segments_respect_row_cap() -> None:
    tool = _load_tool_module()

    segments = tool.build_backfill_segments(
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        max_rows_per_request=160,
        bars_per_trade_day=8,
    )

    assert len(segments) > 1
    assert all(item["estimated_rows"] <= 160 for item in segments)
    assert segments[0]["start_date"] == "20260101"
    assert segments[-1]["end_date"] == "20260331"


def test_backfill_plan_reads_existing_csv_but_still_plans_no_backfill(tmp_path: Path) -> None:
    raw_root = tmp_path / "raw"
    metadata_root = tmp_path / "metadata"
    csv_path = raw_root / "index" / "minute_30m" / "000300.SH_minute_30m.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_text(
        "\n".join(
            [
                "ts_code,trade_time,open,high,low,close",
                "000300.SH,2023-05-22 10:00:00,1,1,1,1",
                "000300.SH,2026-05-22 15:00:00,2,2,2,2",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    tool = _load_tool_module()
    plan = tool.build_backfill_plan(
        raw_root=raw_root,
        metadata_root=metadata_root,
        as_of_date=date(2026, 5, 22),
    )

    hs300 = plan["symbols"]["000300.SH"]
    assert hs300["status"] == "retired"
    assert hs300["reason"] == "idx_mins_permission_unavailable_retired"
    assert hs300["planned_segments"] == []
    assert hs300["coverage"]["row_count"] == 2
    assert hs300["coverage"]["trade_time_min"] == "2023-05-22 10:00:00"
    assert hs300["coverage"]["trade_time_max"] == "2026-05-22 15:00:00"
    assert hs300["metadata"] is None
    assert plan["ready_count"] == 0


def test_backfill_plan_cli_outputs_json(tmp_path: Path, capsys: Any) -> None:
    tool = _load_tool_module()

    code = tool.main(
        [
            "--raw-root",
            str(tmp_path / "raw"),
            "--metadata-root",
            str(tmp_path / "metadata"),
            "--as-of-date",
            "2026-05-22",
        ]
    )

    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["data_type"] == "index_minute_30m"
    assert out["mode"] == "retired_no_download_no_backfill"
