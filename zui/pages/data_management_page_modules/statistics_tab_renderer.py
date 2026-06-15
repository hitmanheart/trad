"""文件路径: zui/pages/data_management_page_modules/statistics_tab_renderer.py
文件名: statistics_tab_renderer.py
主要功能/职责: 数据管理页的“统计分析”标签页渲染（只读事实展示；不生成模拟数据）。
"""

from __future__ import annotations

import streamlit as st

StatScanRow = dict[str, object]


def _safe_scan_dir(dir_path: str, *, prefix: str | None = None) -> StatScanRow:
    """Fast, best-effort directory scan (read-only).

    Hard constraint: do not fabricate stats. If scan fails, return an explicit error note.
    """

    from datetime import datetime
    from pathlib import Path

    p = Path(dir_path)
    if not p.exists():
        return {
            "path": dir_path,
            "exists": False,
            "file_count": 0,
            "latest": None,
            "latest_mtime": None,
            "note": "missing",
        }
    if not p.is_dir():
        return {
            "path": dir_path,
            "exists": True,
            "file_count": 0,
            "latest": None,
            "latest_mtime": None,
            "note": "not_dir",
        }

    files: list[Path] = []
    try:
        for it in p.iterdir():
            if not it.is_file():
                continue
            if prefix and not it.name.startswith(prefix):
                continue
            files.append(it)
            # Safety: avoid scanning extremely large dirs on every UI render.
            if len(files) >= 5000:
                break
    except OSError as e:
        return {
            "path": dir_path,
            "exists": True,
            "file_count": 0,
            "latest": None,
            "latest_mtime": None,
            "note": f"scan_error: {e}",
        }

    if not files:
        return {
            "path": dir_path,
            "exists": True,
            "file_count": 0,
            "latest": None,
            "latest_mtime": None,
            "note": "empty",
        }

    # Prefer name ordering (often embeds date); fallback to mtime if needed.
    latest_by_name = max(files, key=lambda x: x.name)
    try:
        ts = latest_by_name.stat().st_mtime
        latest_ts = datetime.fromtimestamp(ts).isoformat(sep=" ", timespec="seconds")
    except (OSError, ValueError):
        latest_ts = None

    note = "ok"
    if len(files) >= 5000:
        note = "many_files_sampled<=5000"

    return {
        "path": dir_path,
        "exists": True,
        "file_count": int(len(files)),
        "latest": latest_by_name.name,
        "latest_mtime": latest_ts,
        "note": note,
    }


def render_statistics_tab(page: object) -> None:
    """Render the statistics tab.

    约束：只展示“真实落盘事实”，不触发下载、不补缺、不提供任何模拟指标。
    """

    st.subheader("统计分析")
    st.caption("只读事实展示：用于快速检查本地落盘是否齐全；不生成模拟数据。")

    rows: list[StatScanRow] = []
    rows.append(
        {"data": "stock_basic", **_safe_scan_dir("trad_data/unified/raw/stock/basic", prefix="stock_basic_")}
    )
    rows.append(
        {"data": "stock_daily", **_safe_scan_dir("trad_data/unified/raw/stock/stock_daily/daily", prefix="daily_")}
    )
    rows.append(
        {"data": "index_daily", **_safe_scan_dir("trad_data/unified/raw/index/index_daily", prefix="index_daily_")}
    )
    rows.append({"data": "fundamental", **_safe_scan_dir("trad_data/unified/raw/stock/fundamental")})

    st.table(rows)

    _ = page  # reserved for future extension points without changing the signature
