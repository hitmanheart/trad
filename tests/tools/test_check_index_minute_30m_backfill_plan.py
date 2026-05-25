"""
文件路径：tests/tools/test_check_index_minute_30m_backfill_plan.py
文件名：test_check_index_minute_30m_backfill_plan.py
文件职责：验证 INDEX_MINUTE_30M 回填 dry-run 工具只读生成覆盖摘要和分段计划。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

from config.data_download_config import INDEX_MINUTE_30M_SYMBOLS
from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager


def _load_tool_module() -> object:
    tool_path = Path("tools/checks/check_index_minute_30m_backfill_plan.py").resolve()
    spec = importlib.util.spec_from_file_location("check_index_minute_30m_backfill_plan", str(tool_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_backfill_plan_uses_fixed_four_symbols_and_does_not_download(tmp_path: Path) -> None:
    tool = _load_tool_module()

    plan = tool.build_backfill_plan(  # type: ignore[attr-defined]
        raw_root=tmp_path / "raw",
        metadata_root=tmp_path / "metadata",
        as_of_date=date(2026, 5, 22),
    )

    assert plan["mode"] == "dry_run_no_download"
    assert plan["fixed_symbols"] == INDEX_MINUTE_30M_SYMBOLS
    assert plan["ready_count"] == 0
    assert plan["required_count"] == 4
    assert set(plan["symbols"]) == set(INDEX_MINUTE_30M_SYMBOLS)
    assert all(item["status"] == "missing" for item in plan["symbols"].values())
    assert all(item["planned_segments"] for item in plan["symbols"].values())


def test_backfill_segments_respect_row_cap() -> None:
    tool = _load_tool_module()

    segments = tool.build_backfill_segments(  # type: ignore[attr-defined]
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        max_rows_per_request=160,
        bars_per_trade_day=8,
    )

    assert len(segments) > 1
    assert all(item["estimated_rows"] <= 160 for item in segments)
    assert segments[0]["start_date"] == "20260101"
    assert segments[-1]["end_date"] == "20260331"


def test_backfill_plan_reads_existing_csv_and_metadata(tmp_path: Path) -> None:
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

    mm = MetadataManager(metadata_root=str(metadata_root))
    mm.update_metadata(
        DataType.INDEX_MINUTE_30M,
        "000300.SH",
        file_path="index/minute_30m/000300.SH_minute_30m.csv",
        start_date="20230522",
        end_date="20260522",
        record_count=2,
        downloaded=True,
        latest_trade_time="2026-05-22 15:00:00",
        bars_per_day_min=1,
        bars_per_day_median=1.0,
        time_grid_version="cn_a_share_index_30m_v1",
    )
    mm.save(DataType.INDEX_MINUTE_30M)

    tool = _load_tool_module()
    plan = tool.build_backfill_plan(  # type: ignore[attr-defined]
        raw_root=raw_root,
        metadata_root=metadata_root,
        as_of_date=date(2026, 5, 22),
    )

    hs300 = plan["symbols"]["000300.SH"]
    assert hs300["status"] == "ready"
    assert hs300["planned_segments"] == []
    assert hs300["coverage"]["row_count"] == 2
    assert hs300["coverage"]["trade_time_min"] == "2023-05-22 10:00:00"
    assert hs300["coverage"]["trade_time_max"] == "2026-05-22 15:00:00"
    assert hs300["metadata"]["latest_trade_time"] == "2026-05-22 15:00:00"
    assert plan["ready_count"] == 1


def test_backfill_plan_cli_outputs_json(tmp_path: Path, capsys) -> None:
    tool = _load_tool_module()

    code = tool.main(  # type: ignore[attr-defined]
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
    assert out["mode"] == "dry_run_no_download"
