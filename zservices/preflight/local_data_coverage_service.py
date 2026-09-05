"""
文件路径: zservices/preflight/local_data_coverage_service.py
文件名: local_data_coverage_service.py
主要功能/职责: 仅基于本地落盘文件进行"数据覆盖率预检"，用于离线重跑/回测前的可用性评估（不触发任何下载）。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypedDict, cast

import pandas as pd

from config.path_manager import PathManager

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "local_data_coverage_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "local_data_coverage_history"

# Scheduler-facing, facts-only preflight cache/SSOT (distinct from the sampling-based coverage report above).
OUT_MARKET_PREFLIGHT_LAST = RUNTIME_DIR / "local_market_data_preflight_last.json"
OUT_MARKET_PREFLIGHT_HIST_DIR = RUNTIME_DIR / "local_market_data_preflight_history"


class LocalStockDailyMissingColumns(TypedDict):
    symbol: str
    missing: list[str]
    path: str


class LocalStockDailyInsufficientRange(TypedDict, total=False):
    symbol: str
    reason: str
    path: str
    min_date: str
    max_date: str
    need_start: str
    need_end: str


class LocalStockDailyCoverageStats(TypedDict):
    checked: int
    ok: int
    missing_files: int
    missing_cols: int
    insufficient_range: int
    missing_files_sample: list[str]
    missing_cols_sample: list[LocalStockDailyMissingColumns]
    insufficient_range_sample: list[LocalStockDailyInsufficientRange]
    required_columns: list[str]
    start_date: str
    end_date: str
    sample_limit: int
    generated_at: str
    source: str


class LocalStockDailyCoverageBlock(TypedDict):
    ok: bool
    stats: LocalStockDailyCoverageStats


class LocalDataCoverageInputs(TypedDict):
    end_date: str
    lookback_trading_days: int
    sample_limit: int
    calendar_path: str
    stock_basic_path: str


class LocalDataCoverageArtifacts(TypedDict, total=False):
    last: str
    history_dir: str


class LocalStockDailyCoverageReport(TypedDict, total=False):
    run_id: str
    generated_at: str
    facts_only: bool
    inputs: LocalDataCoverageInputs
    stock_daily: LocalStockDailyCoverageBlock
    artifacts: LocalDataCoverageArtifacts


class LocalMarketDataBehindSample(TypedDict, total=False):
    symbol: str
    path: str
    reason: str
    max_date: str
    need_date: str
    need_end: str


class LocalMarketDataWindowPolicy(TypedDict):
    max_insufficient_history_symbols: int
    max_behind_symbols: int
    missing_files: str
    behind: str
    insufficient_history: str


class LocalAsOfCoverageDiag(TypedDict, total=False):
    status: str
    as_of_date: str
    need_yyyymmdd: str | None
    checked: int
    missing_files: int
    behind_count: int
    max_date_global: str | None
    missing_files_sample: list[str]
    behind_sample: list[LocalMarketDataBehindSample]
    facts_only: bool
    source: str
    reason: str


class LocalMarketDataWindowDiag(TypedDict, total=False):
    status: str
    window_end: str
    horizon_trading_days: int
    calendar_lookback_days: int
    need_start_yyyymmdd: str
    need_start_by_trading_days_yyyymmdd: str
    need_start_by_calendar_lookback_yyyymmdd: str | None
    need_end_yyyymmdd: str
    window_start: str
    window_end_iso: str
    checked: int
    missing_files: int
    behind_count: int
    insufficient_history: int
    min_date_global: str | None
    max_date_global: str | None
    missing_files_sample: list[str]
    behind_sample: list[LocalMarketDataBehindSample]
    insufficient_history_sample: list[LocalStockDailyInsufficientRange]
    facts_only: bool
    source: str
    reason: str
    symbols_count: int
    symbols_hash: str
    symbols_preview: list[str]
    policy: LocalMarketDataWindowPolicy
    excluded_symbols: list[str]
    excluded_symbols_count: int
    excluded_symbols_behind: list[str]
    excluded_symbols_behind_count: int
    excluded_symbols_insufficient_history: list[str]
    excluded_symbols_insufficient_history_count: int
    degraded: bool
    error: str
    run_id: str
    generated_at: str
    cache_hit: bool


class LocalHistoryClassifierDiag(TypedDict, total=False):
    status: str
    facts_only: bool
    window_end: str
    calendar_lookback_days: int
    need_start_yyyymmdd: str | None
    checked: int
    kept: list[str]
    kept_count: int
    excluded_symbols: list[str]
    excluded_symbols_count: int
    excluded_insufficient_history: list[str]
    excluded_insufficient_history_count: int
    excluded_missing_file: list[str]
    excluded_missing_file_count: int
    excluded_unparseable_first_trade_date: list[str]
    excluded_unparseable_first_trade_date_count: int
    reason: str


class SnapshotAsOfDateDiag(TypedDict, total=False):
    status: str
    snapshot_count: int
    as_of_dates_by_key: dict[str, str]
    reason: str
    unique_as_of_dates: list[str]
    effective_as_of_date: str


@dataclass(frozen=True)
class LocalCoverageResult:
    ok: bool
    stats: LocalStockDailyCoverageStats


class LocalMarketDataCoverageError(RuntimeError):
    """Raised when local stock_daily does not cover the required as_of_date."""

    def __init__(
        self,
        message: str,
        *,
        diag: LocalAsOfCoverageDiag | LocalMarketDataWindowDiag,
    ) -> None:
        super().__init__(message)
        self.diag = diag


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root (kept for legacy callers / debugging).
    return Path(__file__).resolve().parents[2]


def _normalize_yyyymmdd(value: str) -> str:
    return str(value).replace("-", "").strip()


def _int_or_default(value: object, default: int) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        try:
            return int(value)
        except (ValueError, OverflowError):
            return int(default)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return int(default)
    return int(default)


def _yyyymmdd_today() -> str:
    return datetime.now().strftime("%Y%m%d")


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _pick_symbol_daily_file(symbol: str) -> Path | None:
    # Path SSOT: prefer PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    sym = str(symbol)

    # 优先：stock_daily/symbol（对齐 TushareLoader.get_daily_data 的本地口径）
    p1 = (
        raw_root
        / "stock"
        / "stock_daily"
        / "symbol"
        / f"{sym}_stock_daily.csv"
    )
    if p1.exists():
        return p1

    # 兼容：daily/{symbol}_daily.csv
    p2 = raw_root / "stock" / "daily" / f"{sym}_daily.csv"
    if p2.exists():
        return p2

    return None


def _read_local_trading_calendar_open_dates() -> list[str]:
    """Read local trading calendar SSOT and return open dates as YYYYMMDD strings."""
    pm = PathManager()
    p = pm.get_data_dir() / "trading_calendar.csv"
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
    except (KeyError, TypeError, ValueError):
        return []


def _resolve_open_day_range(*, end_date: str, lookback_trading_days: int) -> tuple[str, str]:
    """Resolve [start,end] dates for recent open days using local calendar."""
    end_ymd = _normalize_yyyymmdd(end_date)[:8]
    today_ymd = _yyyymmdd_today()
    if end_ymd > today_ymd:
        end_ymd = today_ymd
    open_days = _read_local_trading_calendar_open_dates()
    if not open_days:
        raise RuntimeError("local_trading_calendar_unavailable")
    open_days = [d for d in open_days if d <= end_ymd]
    if not open_days:
        raise RuntimeError(f"local_trading_calendar_no_open_days_leq_end:{end_ymd}")
    end_ymd = open_days[-1]
    lb = int(max(0, lookback_trading_days))
    if lb <= 0:
        return end_ymd, end_ymd
    start_idx = max(0, len(open_days) - lb)
    return open_days[start_idx], end_ymd


def _resolve_open_day_range_by_calendar_lookback(
    *,
    end_date: str,
    lookback_calendar_days: int,
) -> tuple[str, str]:
    """Resolve [start,end] using a calendar-day lookback, mapped onto local open days.

    Motivation:
    - Some consumers (e.g. plan generation) request OHLCV by calendar-day windows (e.g. 180 days),
      but the actual data series is on trading days.
    - We derive the earliest *open day* >= (end_date - lookback_calendar_days) and <= end_date.
    """
    end_ymd = _normalize_yyyymmdd(end_date)[:8]
    today_ymd = _yyyymmdd_today()
    if end_ymd > today_ymd:
        end_ymd = today_ymd

    lb = int(max(0, lookback_calendar_days))
    if lb <= 0:
        return end_ymd, end_ymd

    # Start threshold in calendar days (YYYYMMDD).
    try:
        end_dt = datetime.strptime(end_ymd, "%Y%m%d")
        start_min = (end_dt - pd.Timedelta(days=lb)).strftime("%Y%m%d")
    except (TypeError, ValueError):
        start_min = end_ymd

    open_days = _read_local_trading_calendar_open_dates()
    if not open_days:
        raise RuntimeError("local_trading_calendar_unavailable")
    open_days = [d for d in open_days if d <= end_ymd]
    if not open_days:
        raise RuntimeError(f"local_trading_calendar_no_open_days_leq_end:{end_ymd}")

    # Pick the first open day that is >= start_min; if none, fall back to the earliest available.
    start_ymd = None
    for d in open_days:
        if d >= start_min:
            start_ymd = d
            break
    if start_ymd is None:
        start_ymd = open_days[0]

    return str(start_ymd), str(end_ymd)


def _read_local_stock_basic_symbols(*, sample_limit: int) -> list[str]:
    pm = PathManager()
    p = pm.get_data_dir() / "stock_basic.csv"
    if not p.exists():
        return []
    try:
        df = pd.read_csv(p)
        if "symbol" not in df.columns:
            return []
        syms = [str(x).strip() for x in df["symbol"].astype(str).tolist() if str(x).strip()]
        return syms[: int(sample_limit)]
    except (KeyError, TypeError, ValueError):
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
    missing_cols: list[LocalStockDailyMissingColumns] = []
    insufficient_range: list[LocalStockDailyInsufficientRange] = []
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
        except (
            OSError,
            UnicodeDecodeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            insufficient_range.append({"symbol": sym, "reason": f"read_failed:{exc}", "path": str(fp)})

    total = len(checked)
    stats: LocalStockDailyCoverageStats = {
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
) -> LocalStockDailyCoverageReport:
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
    out: LocalStockDailyCoverageReport = {
        "run_id": f"local_data_coverage_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "end_date": str(end_date2),
            "lookback_trading_days": int(lookback_trading_days),
            "sample_limit": int(sample_limit),
            "calendar_path": "PathManager().get_data_dir()/trading_calendar.csv",
            "stock_basic_path": "PathManager().get_data_dir()/stock_basic.csv",
        },
        "stock_daily": {
            "ok": bool(pre.ok),
            "stats": pre.stats.copy(),
        },
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        suffix = str(end_date2).replace("-", "")
        _safe_write_json(OUT_HIST_DIR / f"{suffix}_{run_id}_local_data_coverage.json", out)
        out["artifacts"] = {
            "last": str(OUT_LAST).replace("\\\\", "/"),
            "history_dir": str(OUT_HIST_DIR).replace("\\\\", "/"),
        }

    return out


# --- Scheduler/plan preflight helpers (contract: local SSOT only; fail-fast) ---


def _normalize_trade_date(value: str) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    # Accept YYYY-MM-DD or YYYYMMDD and normalize to YYYYMMDD.
    s2 = s.replace("-", "")
    if len(s2) >= 8 and s2[:8].isdigit():
        return s2[:8]
    return None


def _try_read_csv_last_trade_date(path: Path) -> str | None:
    """Best-effort get the last trade_date from a local stock_daily CSV file.

    Used for cheap preflight checks in the scheduler. Assumes files are maintained
    in ascending trade_date order (downloader merge strategy enforces this).
    """
    try:
        if not path.exists():
            return None
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            chunk = 8192 if size > 8192 else size
            f.seek(max(0, size - chunk))
            data = f.read().decode("utf-8", errors="ignore")
        lines = [ln.strip() for ln in data.splitlines() if ln.strip()]
        if len(lines) < 2:
            return None
        last = lines[-1]
        trade_date = last.split(",", 1)[0].strip()
        return _normalize_trade_date(trade_date)
    except (OSError, UnicodeDecodeError):
        return None


def _try_read_csv_first_trade_date(path: Path) -> str | None:
    """Best-effort get the first trade_date from a local stock_daily CSV file.

    This is a cheap range preflight helper for the scheduler. Assumes files are
    maintained in ascending trade_date order (downloader merge strategy enforces this).
    """
    try:
        if not path.exists():
            return None
        # Read a small prefix; find the first non-header row.
        with path.open("rb") as f:
            data = f.read(8192).decode("utf-8", errors="ignore")
        lines = [ln.strip() for ln in data.splitlines() if ln.strip()]
        if len(lines) < 2:
            return None
        # Find first data line (skip header); tolerate potential blank/comment lines.
        for ln in lines[1:]:
            trade_date = ln.split(",", 1)[0].strip()
            ymd = _normalize_trade_date(trade_date)
            if ymd is not None:
                return ymd
        return None
    except (OSError, UnicodeDecodeError):
        return None


def classify_symbols_by_local_stock_daily_history_window(
    *,
    symbols: list[str],
    window_end: str,
    calendar_lookback_days: int,
) -> LocalHistoryClassifierDiag:
    """Facts-only classifier for execution candidate filtering (local SSOT only; non-raising).

    It classifies symbols into:
    - kept: local history starts on/before need_start (window_end - calendar_lookback_days)
    - excluded_insufficient_history: local history starts after need_start (newly listed / short history)
    - excluded_missing_file / excluded_unparseable_first_trade_date: local file missing or unreadable

    NOTE:
    - This does NOT check "behind" (max_date < window_end). That remains the scheduler/plan preflight's job.
    """
    out: LocalHistoryClassifierDiag = {
        "status": "success",
        "facts_only": True,
        "window_end": str(window_end or ""),
        "calendar_lookback_days": int(calendar_lookback_days),
        "need_start_yyyymmdd": None,
        "checked": int(len(symbols or [])),
        "kept": [],
        "excluded_symbols": [],
        "excluded_insufficient_history": [],
        "excluded_missing_file": [],
        "excluded_unparseable_first_trade_date": [],
    }

    try:
        end_raw = str(window_end or "").strip()
        end_ymd = _normalize_yyyymmdd(end_raw)[:8]
        if not end_ymd or len(end_ymd) < 8:
            out["status"] = "error"
            out["reason"] = "invalid_window_end"
            return out

        end_dt = datetime.strptime(end_ymd, "%Y%m%d")
        need_start = (end_dt - timedelta(days=int(calendar_lookback_days))).strftime(
            "%Y%m%d"
        )
        out["need_start_yyyymmdd"] = str(need_start)

        kept: list[str] = []
        excluded_insuf: list[str] = []
        excluded_missing: list[str] = []
        excluded_bad_first: list[str] = []

        for sym in list(symbols or []):
            s = str(sym or "").strip()
            if not s:
                continue
            fp = _pick_symbol_daily_file(s)
            if fp is None:
                excluded_missing.append(s)
                continue
            first = _try_read_csv_first_trade_date(fp)
            if first is None:
                excluded_bad_first.append(s)
                continue
            if str(first) > str(need_start):
                excluded_insuf.append(s)
                continue
            kept.append(s)

        out["kept"] = kept
        out["kept_count"] = int(len(kept))
        out["excluded_insufficient_history"] = excluded_insuf
        out["excluded_insufficient_history_count"] = int(len(excluded_insuf))
        out["excluded_missing_file"] = excluded_missing
        out["excluded_missing_file_count"] = int(len(excluded_missing))
        out["excluded_unparseable_first_trade_date"] = excluded_bad_first
        out["excluded_unparseable_first_trade_date_count"] = int(len(excluded_bad_first))

        # Stable-ish union (preserve per-category order for explainability)
        excluded_union: list[str] = []
        seen: set[str] = set()
        for x in [*excluded_insuf, *excluded_missing, *excluded_bad_first]:
            if x and x not in seen:
                seen.add(x)
                excluded_union.append(x)
        out["excluded_symbols"] = excluded_union
        out["excluded_symbols_count"] = int(len(excluded_union))

        return out
    except (OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        out["status"] = "error"
        out["reason"] = f"classifier_error:{exc}"
        return out


def extract_stock_selection_snapshot_symbols_and_as_of_date(
    *, payload: dict[str, object]
) -> tuple[list[str], str | None]:
    """Extract selected symbols and as_of_date (YYYYMMDD) from a stock selection snapshot payload."""
    as_of = payload.get("as_of_date")
    as_of_ymd = _normalize_trade_date(str(as_of or "")) if as_of else None

    symbols: list[str] = []
    by_trader = payload.get("stock_selection_by_trader")
    if isinstance(by_trader, dict):
        for _k, v in by_trader.items():
            if not isinstance(v, dict):
                continue
            sel = v.get("selected_symbols")
            if isinstance(sel, list):
                for s in sel:
                    sym = str(s or "").strip()
                    if sym:
                        symbols.append(sym)
    top_sel = payload.get("selected_symbols")
    if isinstance(top_sel, list):
        for s in top_sel:
            sym = str(s or "").strip()
            if sym:
                symbols.append(sym)

    out: list[str] = []
    seen: set[str] = set()
    for s in symbols:
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out, as_of_ymd


def resolve_effective_as_of_date_from_snapshot_paths(
    *,
    snapshot_paths: dict[str, str],
) -> tuple[str | None, SnapshotAsOfDateDiag]:
    """Resolve a single effective as_of_date (YYYY-MM-DD) from snapshot JSON paths.

    If snapshots disagree on as_of_date, returns None with diagnostics (caller should fail-fast).
    """
    diag: SnapshotAsOfDateDiag = {
        "status": "skipped",
        "snapshot_count": 0,
        "as_of_dates_by_key": {},
        "reason": "",
    }
    if not isinstance(snapshot_paths, dict) or not snapshot_paths:
        diag["reason"] = "no_snapshot_paths"
        return None, diag

    as_of_by_key: dict[str, str] = {}
    for k, raw in snapshot_paths.items():
        p = Path(str(raw))
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(obj, dict):
            continue
        _syms, as_of_ymd = extract_stock_selection_snapshot_symbols_and_as_of_date(payload=obj)
        if as_of_ymd:
            as_of_by_key[str(k)] = str(as_of_ymd)

    diag["snapshot_count"] = int(len(snapshot_paths))
    diag["as_of_dates_by_key"] = dict(as_of_by_key)
    if not as_of_by_key:
        diag["status"] = "skipped"
        diag["reason"] = "snapshot_missing_as_of_date"
        return None, diag

    uniq = sorted(set(as_of_by_key.values()))
    if len(uniq) != 1:
        diag["status"] = "error"
        diag["reason"] = "snapshot_as_of_date_mismatch"
        diag["unique_as_of_dates"] = uniq
        return None, diag

    ymd = uniq[0]
    diag["status"] = "success"
    diag["effective_as_of_date"] = ymd
    iso = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
    return iso, diag


def ensure_local_stock_daily_covers_as_of_date(
    *,
    symbols: list[str] | None,
    as_of_date: str,
    sample_limit: int = 200,
) -> LocalAsOfCoverageDiag:
    """Fail-fast preflight: ensure local stock_daily for symbols covers the given as_of_date.

    Returns a facts-only diagnostics dict; raises RuntimeError on failure.
    """
    need_ymd = _normalize_trade_date(as_of_date)
    diag: LocalAsOfCoverageDiag = {
        "status": "skipped",
        "as_of_date": str(as_of_date),
        "need_yyyymmdd": need_ymd,
        "checked": 0,
        "missing_files": 0,
        "behind_count": 0,
        "max_date_global": None,
        "missing_files_sample": [],
        "behind_sample": [],
        "facts_only": True,
        "source": "zservices.preflight.local_data_coverage_service",
    }
    if need_ymd is None:
        raise RuntimeError(f"invalid as_of_date (expect YYYY-MM-DD or YYYYMMDD): {as_of_date!r}")

    syms = [str(s).strip() for s in (symbols or []) if str(s).strip()]
    out: list[str] = []
    seen: set[str] = set()
    for s in syms:
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    syms = out[: int(sample_limit)]

    if not syms:
        diag["status"] = "error"
        diag["reason"] = "empty_symbols"
        raise LocalMarketDataCoverageError(
            "local_market_data_empty_symbols: no symbols supplied for coverage preflight",
            diag=diag,
        )

    missing: list[str] = []
    behind: list[LocalMarketDataBehindSample] = []
    max_dates: list[str] = []

    for sym in syms:
        fp = _pick_symbol_daily_file(sym)
        if fp is None:
            missing.append(sym)
            continue
        last_ymd = _try_read_csv_last_trade_date(fp)
        if last_ymd is None:
            behind.append({"symbol": sym, "path": str(fp), "reason": "no_last_date"})
            continue
        max_dates.append(last_ymd)
        if last_ymd < need_ymd:
            behind.append(
                {
                    "symbol": sym,
                    "path": str(fp),
                    "max_date": last_ymd,
                    "need_date": need_ymd,
                }
            )

    diag["checked"] = int(len(syms))
    diag["missing_files"] = int(len(missing))
    diag["behind_count"] = int(len(behind))
    diag["missing_files_sample"] = list(missing[:10])
    diag["behind_sample"] = list(behind[:10])
    diag["max_date_global"] = max(max_dates) if max_dates else None

    if missing or behind:
        diag["status"] = "error"
        raise LocalMarketDataCoverageError(
            "local_market_data_missing_or_behind: "
            f"need={need_ymd} "
            f"max_date_global={diag['max_date_global']} "
            f"missing_files={len(missing)} "
            f"behind={len(behind)}",
            diag=diag,
        )

    diag["status"] = "success"
    return diag


def ensure_local_stock_daily_covers_trading_day_window(
    *,
    symbols: list[str] | None,
    window_end: str,
    horizon_trading_days: int,
    calendar_lookback_days: int | None = None,
    max_insufficient_history_symbols: int = 0,
    max_behind_symbols: int = 0,
    sample_limit: int = 200,
    use_cache: bool = True,
    write_report: bool = False,
) -> LocalMarketDataWindowDiag:
    """Fail-fast preflight: ensure local stock_daily covers the trading-day window.

    This extends the as_of_date-only check to ensure offline-eval/backtest windows are replayable.
    Window start is derived from the local trading calendar SSOT (trading_calendar.csv).

    Policy:
    - missing_files is ALWAYS fail-fast (systemic storage/SSOT issue).
    - behind (max_date < need_end) may be tolerated by excluding up to `max_behind_symbols`;
      beyond the threshold we fail-fast to avoid emitting misleading artifacts.
    - insufficient_history (min_date > need_start) may be tolerated by excluding up to
      `max_insufficient_history_symbols` (explainable degradation for a few newly-listed stocks).

    Returns a facts-only diagnostics dict; raises LocalMarketDataCoverageError on failure.
    """
    need_end = _normalize_trade_date(window_end)
    if need_end is None:
        raise RuntimeError(f"invalid window_end (expect YYYY-MM-DD or YYYYMMDD): {window_end!r}")

    hz = int(horizon_trading_days)
    start_by_trading, end_ymd = _resolve_open_day_range(end_date=str(need_end), lookback_trading_days=hz)
    need_start = start_by_trading

    cal_lb = int(calendar_lookback_days or 0)
    start_by_calendar: str | None = None
    if cal_lb > 0:
        start_by_calendar, _ = _resolve_open_day_range_by_calendar_lookback(
            end_date=str(need_end),
            lookback_calendar_days=cal_lb,
        )
        # Require coverage from the earliest requested start (more conservative).
        if start_by_calendar and start_by_calendar < need_start:
            need_start = str(start_by_calendar)

    def _iso(ymd: str) -> str:
        y = str(ymd)[:8]
        return f"{y[:4]}-{y[4:6]}-{y[6:8]}"

    diag: LocalMarketDataWindowDiag = {
        "status": "skipped",
        "window_end": str(window_end),
        "horizon_trading_days": int(hz),
        "calendar_lookback_days": int(cal_lb),
        "need_start_yyyymmdd": str(need_start),
        "need_start_by_trading_days_yyyymmdd": str(start_by_trading),
        "need_start_by_calendar_lookback_yyyymmdd": str(start_by_calendar) if start_by_calendar else None,
        "need_end_yyyymmdd": str(end_ymd),
        "window_start": _iso(need_start),
        "window_end_iso": _iso(end_ymd),
        "checked": 0,
        "missing_files": 0,
        "behind_count": 0,
        "insufficient_history": 0,
        "min_date_global": None,
        "max_date_global": None,
        "missing_files_sample": [],
        "behind_sample": [],
        "insufficient_history_sample": [],
        "facts_only": True,
        "source": "zservices.preflight.local_data_coverage_service",
    }

    syms = [str(s).strip() for s in (symbols or []) if str(s).strip()]
    out: list[str] = []
    seen: set[str] = set()
    for s in syms:
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    syms = out[: int(sample_limit)]

    if not syms:
        diag["status"] = "error"
        diag["reason"] = "empty_symbols"
        raise LocalMarketDataCoverageError(
            "local_market_data_empty_symbols: no symbols supplied for coverage preflight",
            diag=diag,
        )

    # Optional cache: safe only when the symbols set and window params match.
    symbols_key = "|".join(syms)
    symbols_hash = hashlib.sha256(symbols_key.encode("utf-8")).hexdigest()
    diag["symbols_count"] = int(len(syms))
    diag["symbols_hash"] = str(symbols_hash)
    diag["symbols_preview"] = list(syms[:10])
    diag["policy"] = {
        "max_insufficient_history_symbols": int(max(0, int(max_insufficient_history_symbols))),
        "max_behind_symbols": int(max(0, int(max_behind_symbols))),
        "missing_files": "fail_fast",
        "behind": "exclude_then_continue_or_fail_fast",
        "insufficient_history": "exclude_then_continue_or_fail_fast",
    }

    if use_cache and OUT_MARKET_PREFLIGHT_LAST.exists():
        try:
            cached = json.loads(OUT_MARKET_PREFLIGHT_LAST.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                if (
                    str(cached.get("status") or "").strip().lower() == "success"
                    and str(cached.get("need_start_yyyymmdd") or "")
                    == str(diag.get("need_start_yyyymmdd") or "")
                    and str(cached.get("need_end_yyyymmdd") or "") == str(diag.get("need_end_yyyymmdd") or "")
                    and int(cached.get("horizon_trading_days") or -1) == int(diag.get("horizon_trading_days") or -2)
                    and _int_or_default(cached.get("calendar_lookback_days"), -1)
                    == _int_or_default(diag.get("calendar_lookback_days"), -2)
                    and str(cached.get("symbols_hash") or "") == str(symbols_hash)
                    and int(cached.get("policy", {}).get("max_insufficient_history_symbols") or 0)
                    == int(diag.get("policy", {}).get("max_insufficient_history_symbols") or 0)
                    and int(cached.get("policy", {}).get("max_behind_symbols") or 0)
                    == int(diag.get("policy", {}).get("max_behind_symbols") or 0)
                ):
                    cached_payload = cast(LocalMarketDataWindowDiag, dict(cached))
                    cached_payload["cache_hit"] = True
                    return cached_payload
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            pass

    def _try_write_market_preflight_report(
        *,
        payload: LocalMarketDataWindowDiag,
        end_ymd2: str,
        cache_hit: bool,
    ) -> None:
        """Best-effort write of local market data preflight SSOT (facts-only).

        IMPORTANT: must not affect business semantics. This is used for UI/ops explainability.
        """
        try:
            OUT_MARKET_PREFLIGHT_HIST_DIR.mkdir(parents=True, exist_ok=True)
            run_id = uuid.uuid4().hex[:12]
            diag2 = dict(payload)
            diag2["run_id"] = f"local_market_data_preflight_{run_id}"
            diag2["generated_at"] = datetime.now().isoformat(timespec="seconds")
            diag2["facts_only"] = True
            diag2["cache_hit"] = bool(cache_hit)
            _safe_write_json(OUT_MARKET_PREFLIGHT_LAST, diag2)
            suffix = str(end_ymd2).replace("-", "")
            _safe_write_json(
                OUT_MARKET_PREFLIGHT_HIST_DIR / f"{suffix}_{run_id}_local_market_data_preflight.json",
                diag2,
            )
        except (OSError, TypeError, ValueError):
            # Facts-only artifact writing must not affect scheduler semantics.
            pass

    missing: list[str] = []
    behind: list[LocalMarketDataBehindSample] = []
    insufficient: list[LocalStockDailyInsufficientRange] = []
    min_dates: list[str] = []
    max_dates: list[str] = []

    for sym in syms:
        fp = _pick_symbol_daily_file(sym)
        if fp is None:
            missing.append(sym)
            continue
        first_ymd = _try_read_csv_first_trade_date(fp)
        last_ymd = _try_read_csv_last_trade_date(fp)
        if first_ymd is not None:
            min_dates.append(first_ymd)
        if last_ymd is not None:
            max_dates.append(last_ymd)

        if last_ymd is None:
            behind.append({"symbol": sym, "path": str(fp), "reason": "no_last_date"})
            continue
        if last_ymd < end_ymd:
            behind.append({"symbol": sym, "path": str(fp), "max_date": last_ymd, "need_end": end_ymd})
            continue

        if first_ymd is None:
            insufficient.append({"symbol": sym, "path": str(fp), "reason": "no_first_date"})
            continue
        if first_ymd > need_start:
            insufficient.append(
                {"symbol": sym, "path": str(fp), "min_date": first_ymd, "need_start": need_start}
            )
            continue

    diag["checked"] = int(len(syms))
    diag["missing_files"] = int(len(missing))
    diag["behind_count"] = int(len(behind))
    diag["insufficient_history"] = int(len(insufficient))
    diag["missing_files_sample"] = list(missing[:10])
    diag["behind_sample"] = list(behind[:10])
    diag["insufficient_history_sample"] = list(insufficient[:10])
    diag["min_date_global"] = min(min_dates) if min_dates else None
    diag["max_date_global"] = max(max_dates) if max_dates else None

    # Fail-fast on systemic storage issues.
    if missing:
        diag["status"] = "error"
        msg = (
            "local_market_data_missing_files: "
            f"need_start={need_start} "
            f"need_end={end_ymd} "
            f"missing_files={len(missing)} "
            f"behind={len(behind)} "
            f"insufficient_history={len(insufficient)}"
        )
        diag["error"] = str(msg)
        if write_report:
            _try_write_market_preflight_report(payload=diag, end_ymd2=str(end_ymd), cache_hit=False)
        raise LocalMarketDataCoverageError(
            msg,
            diag=diag,
        )

    # Explainable degradation: exclude a few behind symbols (local snapshots lagging), fail-fast if too many.
    max_behind = int(max(0, int(max_behind_symbols)))
    excluded_behind = [str(x.get("symbol") or "") for x in behind if str(x.get("symbol") or "")]
    if excluded_behind and len(excluded_behind) > max_behind:
        diag["status"] = "error"
        msg = (
            "local_market_data_behind_over_threshold: "
            f"need_end={end_ymd} "
            f"behind={len(excluded_behind)} "
            f"max_allowed={max_behind}"
        )
        diag["error"] = str(msg)
        if write_report:
            _try_write_market_preflight_report(payload=diag, end_ymd2=str(end_ymd), cache_hit=False)
        raise LocalMarketDataCoverageError(
            msg,
            diag=diag,
        )

    # Explainable degradation: exclude a few insufficient-history symbols; fail-fast if too many.
    max_insuf = int(max(0, int(max_insufficient_history_symbols)))
    if insufficient and len(insufficient) > max_insuf:
        diag["status"] = "error"
        msg = (
            "local_market_data_insufficient_history_over_threshold: "
            f"need_start={need_start} "
            f"need_end={end_ymd} "
            f"insufficient_history={len(insufficient)} "
            f"max_allowed={max_insuf}"
        )
        diag["error"] = str(msg)
        if write_report:
            _try_write_market_preflight_report(payload=diag, end_ymd2=str(end_ymd), cache_hit=False)
        raise LocalMarketDataCoverageError(
            msg,
            diag=diag,
        )

    excluded_insuf = [str(x.get("symbol") or "") for x in insufficient if str(x.get("symbol") or "")]
    # Backward-compatible union list for callers that only need a single exclusion set.
    # Keep order stable-ish for diagnostics/UI.
    excluded_union: list[str] = []
    _seen_excl: set[str] = set()
    for s in [*excluded_behind, *excluded_insuf]:
        ss = str(s).strip()
        if not ss or ss in _seen_excl:
            continue
        _seen_excl.add(ss)
        excluded_union.append(ss)
    diag["excluded_symbols"] = excluded_union
    diag["excluded_symbols_count"] = int(len(excluded_union))
    diag["excluded_symbols_behind"] = excluded_behind
    diag["excluded_symbols_behind_count"] = int(len(excluded_behind))
    diag["excluded_symbols_insufficient_history"] = excluded_insuf
    diag["excluded_symbols_insufficient_history_count"] = int(len(excluded_insuf))
    diag["degraded"] = bool(excluded_union)

    diag["status"] = "success"

    if write_report:
        _try_write_market_preflight_report(payload=diag, end_ymd2=str(end_ymd), cache_hit=False)

    return diag


__all__ = [
    "LocalCoverageResult",
    "LocalMarketDataCoverageError",
    "LocalAsOfCoverageDiag",
    "LocalDataCoverageInputs",
    "LocalHistoryClassifierDiag",
    "LocalMarketDataWindowDiag",
    "LocalStockDailyCoverageReport",
    "LocalStockDailyCoverageStats",
    "SnapshotAsOfDateDiag",
    "preflight_local_stock_daily_coverage",
    "generate_local_stock_daily_coverage_report",
    "classify_symbols_by_local_stock_daily_history_window",
    "extract_stock_selection_snapshot_symbols_and_as_of_date",
    "resolve_effective_as_of_date_from_snapshot_paths",
    "ensure_local_stock_daily_covers_as_of_date",
    "ensure_local_stock_daily_covers_trading_day_window",
    "OUT_LAST",
    "OUT_HIST_DIR",
    "OUT_MARKET_PREFLIGHT_LAST",
    "OUT_MARKET_PREFLIGHT_HIST_DIR",
]
