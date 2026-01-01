"""
文件路径: zservices/preflight/local_data_coverage_service.py
文件名: local_data_coverage_service.py
主要功能/职责: 仅基于本地落盘文件进行“数据覆盖率预检”，用于离线重跑/回测前的可用性评估（不触发任何下载）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class LocalCoverageResult:
    ok: bool
    stats: dict[str, Any]


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root
    return Path(__file__).resolve().parents[2]


def _normalize_yyyymmdd(value: str) -> str:
    return str(value).replace("-", "").strip()


def _pick_symbol_daily_file(symbol: str) -> Path | None:
    root = _resolve_repo_root()
    sym = str(symbol)

    # 优先：stock_daily/symbol（对齐 TushareLoader.get_daily_data 的本地口径）
    p1 = (
        root
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "symbol"
        / f"{sym}_stock_daily.csv"
    )
    if p1.exists():
        return p1

    # 兼容：daily/{symbol}_daily.csv
    p2 = root / "trad_data" / "unified" / "raw" / "stock" / "daily" / f"{sym}_daily.csv"
    if p2.exists():
        return p2

    return None


def preflight_local_stock_daily_coverage(
    *,
    symbols: list[str],
    start_date: str,
    end_date: str,
    required_columns: tuple[str, ...] = ("open", "high", "low", "close", "volume"),
    sample_limit: int = 200,
) -> LocalCoverageResult:
    """
    本地行情覆盖预检（仅检查文件存在/关键列存在/日期范围可覆盖）。

    约束：
    - 不调用 UnifiedDataManager/DataLoader，以避免触发下载；
    - 只读取 CSV 的表头 + trade_date 列（尽量小 IO）。
    """

    start_ymd = _normalize_yyyymmdd(start_date)
    end_ymd = _normalize_yyyymmdd(end_date)

    checked = [str(s) for s in symbols if str(s).strip()]
    checked = checked[: int(sample_limit)]

    missing_files: list[str] = []
    missing_cols: list[dict[str, Any]] = []
    insufficient_range: list[dict[str, Any]] = []
    ok_count = 0

    for sym in checked:
        fp = _pick_symbol_daily_file(sym)
        if fp is None:
            missing_files.append(sym)
            continue

        try:
            header = pd.read_csv(fp, nrows=0)
            cols = {str(c) for c in header.columns}

            needed = [c for c in required_columns if c not in cols]
            if needed:
                missing_cols.append({"symbol": sym, "missing": needed, "path": str(fp)})
                continue

            date_col = "trade_date" if "trade_date" in cols else ("date" if "date" in cols else None)
            if date_col is None:
                missing_cols.append({"symbol": sym, "missing": ["trade_date|date"], "path": str(fp)})
                continue

            d = pd.read_csv(fp, usecols=[date_col])
            if d.empty:
                insufficient_range.append({"symbol": sym, "reason": "empty_file", "path": str(fp)})
                continue

            s = d[date_col].astype(str).str.replace("-", "", regex=False)
            s = s[s.str.len() >= 8]
            if s.empty:
                insufficient_range.append({"symbol": sym, "reason": "no_valid_dates", "path": str(fp)})
                continue

            min_d = s.min()
            max_d = s.max()
            if min_d > start_ymd or max_d < end_ymd:
                insufficient_range.append(
                    {
                        "symbol": sym,
                        "min_date": min_d,
                        "max_date": max_d,
                        "need_start": start_ymd,
                        "need_end": end_ymd,
                        "path": str(fp),
                    }
                )
                continue

            ok_count += 1
        except Exception as exc:
            insufficient_range.append({"symbol": sym, "reason": f"read_failed:{exc}", "path": str(fp)})

    total = len(checked)
    stats = {
        "checked": total,
        "ok": ok_count,
        "missing_files": len(missing_files),
        "missing_cols": len(missing_cols),
        "insufficient_range": len(insufficient_range),
        "missing_files_sample": missing_files[:10],
        "missing_cols_sample": missing_cols[:5],
        "insufficient_range_sample": insufficient_range[:5],
        "required_columns": list(required_columns),
        "start_date": start_date,
        "end_date": end_date,
        "sample_limit": int(sample_limit),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "zservices.preflight.local_data_coverage_service",
    }
    ok = (total > 0) and (ok_count / total >= 0.95)
    return LocalCoverageResult(ok=ok, stats=stats)


__all__ = [
    "LocalCoverageResult",
    "preflight_local_stock_daily_coverage",
]
