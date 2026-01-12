"""
文件路径: zservices/preflight/local_data_coverage_service.py
文件名: local_data_coverage_service.py
主要功能/职责: 仅基于本地落盘文件进行“数据覆盖率预检”，用于离线重跑/回测前的可用性评估（不触发任何下载）。
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "local_data_coverage_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "local_data_coverage_history"


@dataclass(frozen=True)
class LocalCoverageResult:
    ok: bool
    stats: dict[str, Any]


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root
    return Path(__file__).resolve().parents[2]


def _normalize_yyyymmdd(value: str) -> str:
    return str(value).replace("-", "").strip()


def _yyyymmdd_today() -> str:
    return datetime.now().strftime("%Y%m%d")


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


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


def _read_local_trading_calendar_open_dates() -> list[str]:
    """Read local trading calendar SSOT and return open dates as YYYYMMDD strings."""
    root = _resolve_repo_root()
    p = root / "trad_data" / "unified" / "trading_calendar.csv"
    if not p.exists():
        return []
    try:
        df = pd.read_csv(p)
        if "cal_date" not in df.columns:
            return []
        if "is_open" in df.columns:
            df = df[df["is_open"].astype(int) == 1]
        s = df["cal_date"].astype(str).str.replace("-", "", regex=False)
        s = s[s.str.len() >= 8]
        return sorted({str(x)[:8] for x in s.tolist()})
    except Exception:
        return []


def _resolve_open_day_range(*, end_date: str, lookback_trading_days: int) -> tuple[str, str]:
    """Resolve [start,end] dates for recent open days using local calendar."""
    end_ymd = _normalize_yyyymmdd(end_date)[:8]
    today_ymd = _yyyymmdd_today()
    if end_ymd > today_ymd:
        end_ymd = today_ymd
    open_days = [d for d in _read_local_trading_calendar_open_dates() if d <= end_ymd]
    if not open_days:
        return end_ymd, end_ymd
    end_ymd = open_days[-1]
    lb = int(max(0, lookback_trading_days))
    if lb <= 0:
        return end_ymd, end_ymd
    start_idx = max(0, len(open_days) - lb)
    return open_days[start_idx], end_ymd


def _read_local_stock_basic_symbols(*, sample_limit: int) -> list[str]:
    root = _resolve_repo_root()
    p = root / "trad_data" / "unified" / "stock_basic.csv"
    if not p.exists():
        return []
    try:
        df = pd.read_csv(p)
        if "symbol" not in df.columns:
            return []
        syms = [str(x).strip() for x in df["symbol"].astype(str).tolist() if str(x).strip()]
        return syms[: int(sample_limit)]
    except Exception:
        return []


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


def generate_local_stock_daily_coverage_report(
    *,
    end_date: str,
    lookback_trading_days: int,
    sample_limit: int = 200,
    write: bool = True,
) -> dict[str, Any]:
    """Generate a facts-only SSOT report for local stock daily coverage.

    Constraints:
    - local files only; no downloader/loader calls;
    - output is facts-only; does not change trading behavior.
    """
    start_date, end_date2 = _resolve_open_day_range(
        end_date=str(end_date),
        lookback_trading_days=int(lookback_trading_days),
    )
    symbols = _read_local_stock_basic_symbols(sample_limit=int(sample_limit))
    pre = preflight_local_stock_daily_coverage(
        symbols=symbols,
        start_date=start_date,
        end_date=end_date2,
        sample_limit=int(sample_limit),
    )

    run_id = uuid.uuid4().hex[:12]
    out: dict[str, Any] = {
        "run_id": f"local_data_coverage_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "end_date": str(end_date2),
            "lookback_trading_days": int(lookback_trading_days),
            "sample_limit": int(sample_limit),
            "calendar_path": "trad_data/unified/trading_calendar.csv",
            "stock_basic_path": "trad_data/unified/stock_basic.csv",
        },
        "stock_daily": {
            "ok": bool(pre.ok),
            "stats": dict(pre.stats),
        },
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        suffix = str(end_date2).replace("-", "")
        _safe_write_json(OUT_HIST_DIR / f"{suffix}_{run_id}_local_data_coverage.json", out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\\\", "/")
            out["artifacts"]["history_dir"] = str(OUT_HIST_DIR).replace("\\\\", "/")

    return out


__all__ = [
    "LocalCoverageResult",
    "preflight_local_stock_daily_coverage",
    "generate_local_stock_daily_coverage_report",
    "OUT_LAST",
    "OUT_HIST_DIR",
]
