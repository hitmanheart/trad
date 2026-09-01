"""
文件路径：tests/tools/test_check_financial_snapshot_freshness.py
文件名：test_check_financial_snapshot_freshness.py
文件职责：验证财务快照新鲜度诊断按 as-of 内存重建 PIT，避免误读滞后缓存。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

import tools.diagnostics.check_financial_snapshot_freshness as freshness


def test_load_pit_frame_as_of_prefers_in_memory_quarterly_provider(
    monkeypatch, tmp_path: Path
) -> None:
    frame = pd.DataFrame(
        [
            {
                "symbol": "600519.SH",
                "pit_date": "20260828",
                "ann_date": "20260815",
                "end_date": "20260630",
            }
        ]
    )

    class FakeProvider:
        def __init__(self, *, data_root: Path) -> None:
            assert data_root == tmp_path

        def build_snapshot_frame(self, *, as_of_date: str) -> pd.DataFrame:
            assert as_of_date == "20260828"
            return frame

    monkeypatch.setattr(freshness, "FinaIndicatorPitProvider", FakeProvider)

    stamp, actual, source = freshness._load_pit_frame_as_of(
        raw_root=tmp_path,
        as_of=date(2026, 8, 28),
    )

    assert stamp == "20260828"
    assert source == "in_memory_quarterly_pit"
    assert actual.equals(frame)
