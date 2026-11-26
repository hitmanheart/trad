"""
文件路径：share/utils/tradability_snapshot_loaders.py
文件名：tradability_snapshot_loaders.py
文件职责：
- 从本地 SSOT（trad_data/unified/raw/...）加载"当日可交易性相关快照"；
- 作为选股过滤与回测撮合的共用 loader，避免路径/字段口径脑裂。
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

from config.path_manager import PathManager

# Tushare uses this pair for instruments without a statutory price limit on
# their first trading day (for example, a newly listed Beijing exchange stock).
# It is distinct from a missing/invalid lower limit: ordinary limits remain
# strictly positive below.
NO_PRICE_LIMIT_UPPER_SENTINEL = 99999.0


class _PathManagerLike(Protocol):
    def get_data_dir(self, subdir: str | None = None) -> Path: ...


@lru_cache(maxsize=32)
def _resolve_raw_root_cached(raw_root: str) -> str:
    return raw_root


def _resolve_raw_root() -> str:
    path_manager_cls = cast(type[_PathManagerLike], PathManager)
    pm = path_manager_cls()
    return _resolve_raw_root_cached(str(pm.get_data_dir("raw")))


@lru_cache(maxsize=2048)
def _load_stk_limit_snapshot_cached(
    raw_root_str: str, trade_date_yyyymmdd: str, snapshot_content: bytes | None,
) -> dict[str, dict[str, float]]:
    """Cache by source root, date and actual file version.

    Notes:
    - This cache is process-local and runtime-only.
    - It only avoids repeated CSV parsing; identity and parsing use the same bytes.
    """
    if snapshot_content is None:
        return {}
    columns = ["symbol", "date", "up_limit", "down_limit"]
    try:
        df = pd.read_csv(
            BytesIO(snapshot_content), usecols=columns, dtype={"symbol": "string", "date": "string"},
        )
        require_stk_limit_snapshot(df, trade_date_yyyymmdd, required_symbols=set())
    except (OSError, ValueError):
        return {}
    return {
        str(sym): {"up_limit": float(up), "down_limit": float(down)}
        for sym, up, down in df[["symbol", "up_limit", "down_limit"]].itertuples(index=False, name=None)
    }


@lru_cache(maxsize=2048)
def _load_suspend_snapshot_cached(
    raw_root_str: str, trade_date_yyyymmdd: str, snapshot_content: bytes | None,
) -> frozenset[str] | None:
    """Read the exact-day symbols, or None when the file is unavailable."""
    if snapshot_content is None:
        return None
    try:
        frame = pd.read_csv(
            BytesIO(snapshot_content), usecols=lambda col: col in {"symbol", "ts_code", "date", "trade_date"},
            dtype="string",
        )
        return frozenset(require_suspend_snapshot(frame, trade_date_yyyymmdd))
    except (OSError, ValueError):
        return None


def clear_tradability_snapshot_loader_caches() -> None:
    """Test/helper hook: clear process-local caches to avoid cross-test pollution."""
    _resolve_raw_root_cached.cache_clear()
    _load_stk_limit_snapshot_cached.cache_clear()
    _load_suspend_snapshot_cached.cache_clear()


def _read_snapshot_content(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def load_stk_limit_snapshot(trade_date_yyyymmdd: str) -> dict[str, dict[str, float]]:
    """Load stk_limit snapshot for a trading day -> {symbol: {up_limit, down_limit}}.

    Facts-only:
    - 若文件缺失或不符合采集的同日快照契约 -> 返回空 dict，由上游处理缺证。
    """
    # Path SSOT: resolve raw root via PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    raw_root = _resolve_raw_root()
    path = Path(raw_root) / "stock" / "stk_limit" / "daily" / f"{trade_date_yyyymmdd}_stk_limit.csv"
    cached = _load_stk_limit_snapshot_cached(str(raw_root), str(trade_date_yyyymmdd), _read_snapshot_content(path))
    return {symbol: dict(limits) for symbol, limits in cached.items()}


def load_suspend_snapshot(trade_date_yyyymmdd: str, *, require_valid: bool = False) -> set[str]:
    """Load suspend snapshot for a trading day -> set of suspended symbols.

    Facts-only:
    - 返回经过同日校验的停牌标的。要求完整性时，缺失或无效文件抛出异常，合法空名单仍可用。
    """
    # Path SSOT: resolve raw root via PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    raw_root = _resolve_raw_root()
    path = Path(raw_root) / "stock" / "suspend" / "daily" / f"{trade_date_yyyymmdd}_suspend.csv"
    symbols = _load_suspend_snapshot_cached(str(raw_root), trade_date_yyyymmdd, _read_snapshot_content(path))
    if require_valid and symbols is None:
        raise ValueError(f"suspend_snapshot_unavailable:{trade_date_yyyymmdd}")
    return set(symbols or ())


def read_same_day_stock_symbols(path: Path, trade_date_yyyymmdd: str) -> set[str]:
    """Read the symbols in the exact trading day's stock snapshot."""
    try:
        stock = pd.read_csv(path, usecols=["trade_date", "symbol"], dtype="string")
        expected_iso = datetime.strptime(trade_date_yyyymmdd, "%Y%m%d").date().isoformat()
        dates = stock["trade_date"].str.strip()
        symbols = stock["symbol"]
        if (
            dates.empty
            or not dates.isin((trade_date_yyyymmdd, expected_iso)).all()
            or symbols.isna().any()
            or symbols.str.strip().eq("").any()
        ):
            raise ValueError("stock daily snapshot has an invalid date or symbol")
    except (OSError, ValueError) as exc:
        raise ValueError(f"stk_limit_stock_reference_unavailable:{trade_date_yyyymmdd}") from exc
    return set(symbols.tolist())


def require_suspend_snapshot(frame: pd.DataFrame, trade_date_yyyymmdd: str) -> set[str]:
    """Validate the suspension snapshot before publication, reuse, or execution."""
    date_column = "date" if "date" in frame.columns else "trade_date"
    symbol_column = "symbol" if "symbol" in frame.columns else "ts_code"
    if date_column not in frame.columns or symbol_column not in frame.columns:
        raise ValueError(f"suspend_snapshot_columns_missing:{trade_date_yyyymmdd}")
    expected_iso = datetime.strptime(trade_date_yyyymmdd, "%Y%m%d").date().isoformat()
    dates = frame[date_column].astype("string").str.strip()
    if not dates.isin((trade_date_yyyymmdd, expected_iso)).all():
        raise ValueError(f"suspend_snapshot_trade_date_mismatch:{trade_date_yyyymmdd}")
    symbols = frame[symbol_column].astype("string").str.strip()
    if symbols.isna().any() or symbols.eq("").any():
        raise ValueError(f"suspend_snapshot_symbols_invalid:{trade_date_yyyymmdd}")
    return set(symbols.tolist())


def require_stk_limit_snapshot(
    frame: pd.DataFrame, trade_date_yyyymmdd: str, required_symbols: set[str],
) -> None:
    if not {"symbol", "date", "up_limit", "down_limit"}.issubset(frame.columns):
        raise ValueError(f"stk_limit_snapshot_columns_missing:{trade_date_yyyymmdd}")
    expected_iso = datetime.strptime(trade_date_yyyymmdd, "%Y%m%d").date().isoformat()
    dates = frame["date"].astype("string").str.strip()
    if not dates.isin((trade_date_yyyymmdd, expected_iso)).all():
        raise ValueError(f"stk_limit_snapshot_trade_date_mismatch:{trade_date_yyyymmdd}")
    symbols = frame["symbol"].astype("string")
    up = pd.to_numeric(frame["up_limit"], errors="coerce")
    down = pd.to_numeric(frame["down_limit"], errors="coerce")
    valid_limits = (up > down) & (up < float("inf")) & (
        (down > 0) | ((down == 0) & (up >= NO_PRICE_LIMIT_UPPER_SENTINEL))
    )
    if (
        symbols.isna().any()
        or symbols.str.strip().eq("").any()
        or symbols.duplicated().any()
        or not valid_limits.fillna(False).all()
    ):
        raise ValueError(f"stk_limit_snapshot_rows_invalid:{trade_date_yyyymmdd}")
    missing = required_symbols.difference(symbols)
    if missing:
        sample = ",".join(sorted(missing)[:8])
        raise ValueError(
            f"stk_limit_snapshot_coverage_missing:{trade_date_yyyymmdd}:"
            f"count={len(missing)}:sample={sample}"
        )


__all__ = [
    "load_stk_limit_snapshot",
    "load_suspend_snapshot",
    "clear_tradability_snapshot_loader_caches",
]
