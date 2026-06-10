"""
文件路径：share/utils/stock_basic_snapshot.py
文件名：stock_basic_snapshot.py
文件职责：
- 统一加载 `stock_basic` 的 global_versioned 快照；
- 统一行业名清洗语义（空值/NaN/None -> `unknown`）；
- 默认只读取 `<= as_of` 的历史快照，避免正式链发生时间穿越数据污染。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from config.path_manager import PathManager

_EMPTY_INDUSTRY_TOKENS = {"", "nan", "none", "null", "nat"}


def normalize_industry_name(v: Any) -> str:
    if pd.isna(v):
        return "unknown"
    s = str(v or "").strip()
    if not s:
        return "unknown"
    return "unknown" if s.lower() in _EMPTY_INDUSTRY_TOKENS else s


def _parse_snapshot_yyyymmdd(name: str) -> str:
    if not name.startswith("stock_basic_") or not name.endswith(".csv"):
        return ""
    mid = name[len("stock_basic_") : -len(".csv")]
    if len(mid) < 8 or not mid[:8].isdigit():
        return ""
    return mid[:8]


def _days_between(lhs_yyyymmdd: str, rhs_yyyymmdd: str) -> int | None:
    try:
        lhs = datetime.strptime(str(lhs_yyyymmdd), "%Y%m%d")
        rhs = datetime.strptime(str(rhs_yyyymmdd), "%Y%m%d")
    except ValueError:
        return None
    return int((lhs - rhs).days)


def load_latest_stock_basic_snapshot(
    *,
    as_of_yyyymmdd: str,
    basic_dir: Path | None = None,
    max_future_days: int = 7,
    allow_future_fallback: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """加载最新可用的 stock_basic 快照。

    业务语义：
    - 优先使用 `<= as_of_yyyymmdd` 的最新快照；
    - 默认禁止读取未来版本；研究/测试兼容必须显式打开 `allow_future_fallback`；
    - 行业字段统一清洗到 `unknown` 语义，避免 `NaN` 字符串混入“伪有效行业”。
    """
    d = basic_dir or (PathManager().get_data_dir("raw") / "stock" / "basic")
    diag: dict[str, Any] = {
        "dir": str(d).replace("\\", "/"),
        "path": "",
        "status": "missing",
        "as_of_yyyymmdd": str(as_of_yyyymmdd),
        "fallback_used": False,
        "fallback_reason": "",
        "allow_future_fallback": bool(allow_future_fallback),
        "max_future_days": int(max_future_days),
    }
    if not d.exists():
        return pd.DataFrame(), diag

    historical: list[tuple[str, Path]] = []
    future: list[tuple[str, Path]] = []
    for p in d.glob("stock_basic_*.csv"):
        ymd = _parse_snapshot_yyyymmdd(p.name)
        if not ymd:
            continue
        if ymd <= str(as_of_yyyymmdd):
            historical.append((ymd, p))
        else:
            future.append((ymd, p))

    best: Path | None = None
    best_ymd = ""
    relation = "historical"

    if historical:
        best_ymd, best = sorted(historical, key=lambda x: x[0])[-1]
    elif bool(allow_future_fallback) and future:
        future.sort(key=lambda x: x[0])
        cand_ymd, cand_path = future[0]
        gap_days = _days_between(cand_ymd, str(as_of_yyyymmdd))
        if gap_days is not None and gap_days <= int(max_future_days):
            best_ymd, best = cand_ymd, cand_path
            relation = "future_fallback"
            diag["fallback_used"] = True
            diag["fallback_reason"] = "nearest_future_global_versioned_snapshot"

    if best is None:
        return pd.DataFrame(), diag

    try:
        df = pd.read_csv(best, usecols=["ts_code", "industry"])
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError):
        return pd.DataFrame(), diag

    if df is None or df.empty or "ts_code" not in df.columns:
        return pd.DataFrame(), diag

    df = df.copy()
    df["ts_code"] = df["ts_code"].astype(str)
    if "industry" in df.columns:
        df["industry"] = df["industry"].map(normalize_industry_name)

    gap_days = _days_between(str(best_ymd), str(as_of_yyyymmdd))
    diag.update(
        {
            "path": str(best).replace("\\", "/"),
            "status": "ok",
            "snapshot_yyyymmdd": str(best_ymd),
            "snapshot_relation": relation,
            "snapshot_gap_days": gap_days,
        }
    )
    return df, diag


__all__ = ["load_latest_stock_basic_snapshot", "normalize_industry_name"]
