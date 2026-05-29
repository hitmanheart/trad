"""
文件路径：tests/unit/zservices/preflight/test_local_stock_daily_history_classifier.py
文件名：test_local_stock_daily_history_classifier.py
文件职责：
- 验证“短历史新股过滤”所依赖的 facts-only 分类器：
  `classify_symbols_by_local_stock_daily_history_window` 的语义稳定、可解释、且不触发下载。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest


def test_classify_symbols_by_local_stock_daily_history_window(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        classify_symbols_by_local_stock_daily_history_window,
    )

    pm = cast(Any, PathManager)()
    raw = pm.get_data_dir("raw")
    sym_dir = raw / "stock" / "stock_daily" / "symbol"
    sym_dir.mkdir(parents=True, exist_ok=True)

    # as_of=2026-02-04, lookback=180 calendar days -> need_start=2025-08-08
    (sym_dir / "000001.SZ_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,volume\n"
        "2025-08-08,000001.SZ,1,1,1,1,1\n"
        "2026-02-04,000001.SZ,1,1,1,1,1\n",
        encoding="utf-8",
    )
    (sym_dir / "688809.SH_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,volume\n"
        "2025-12-30,688809.SH,1,1,1,1,1\n"
        "2026-02-04,688809.SH,1,1,1,1,1\n",
        encoding="utf-8",
    )

    diag = classify_symbols_by_local_stock_daily_history_window(
        symbols=["000001.SZ", "688809.SH"],
        window_end="2026-02-04",
        calendar_lookback_days=180,
    )
    assert diag["status"] == "success"
    assert diag["need_start_yyyymmdd"] == "20250808"
    assert "688809.SH" in (diag.get("excluded_insufficient_history") or [])
    assert "000001.SZ" in (diag.get("kept") or [])
