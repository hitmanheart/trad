"""
文件路径：share/utils/tradability_snapshot_loaders.py
文件名：tradability_snapshot_loaders.py
文件职责：
- 从本地 SSOT（trad_data/unified/raw/...）加载"当日可交易性相关快照"；
- 作为选股过滤与回测撮合的共用 loader，避免路径/字段口径脑裂。
"""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Protocol, cast

import pandas as pd

from config.path_manager import PathManager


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
    try:
        df = pd.read_csv(BytesIO(snapshot_content), usecols=lambda col: str(col) in {"symbol", "ts_code", "up_limit", "down_limit"})
    except (FileNotFoundError, ValueError, OSError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return {}
    if df is None or df.empty:
        return {}
    sym_col = "symbol" if "symbol" in df.columns else "ts_code"
    if sym_col not in df.columns or "up_limit" not in df.columns or "down_limit" not in df.columns:
        return {}
    symbols = df[sym_col].astype(str)
    up_limits = pd.to_numeric(df["up_limit"], errors="coerce")
    down_limits = pd.to_numeric(df["down_limit"], errors="coerce")
    valid = symbols.notna() & up_limits.notna() & down_limits.notna()
    if not bool(valid.any()):
        return {}
    return {
        str(sym): {"up_limit": float(up), "down_limit": float(down)}
        for sym, up, down in zip(
            symbols[valid].to_numpy(),
            up_limits[valid].to_numpy(),
            down_limits[valid].to_numpy(),
            strict=False,
        )
    }


@lru_cache(maxsize=2048)
def _load_suspend_snapshot_cached(
    raw_root_str: str, trade_date_yyyymmdd: str, snapshot_content: bytes | None,
) -> frozenset[str]:
    """Cache by source root, date and actual file version."""
    if snapshot_content is None:
        return frozenset()
    try:
        df = pd.read_csv(BytesIO(snapshot_content), usecols=lambda col: str(col) in {"symbol", "ts_code"})
    except (FileNotFoundError, ValueError, OSError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return frozenset()
    if df is None or df.empty:
        return frozenset()
    sym_col = "symbol" if "symbol" in df.columns else "ts_code"
    if sym_col not in df.columns:
        return frozenset()
    return frozenset(df[sym_col].astype(str).tolist())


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
    - 若文件缺失/读取失败/列缺失 -> 返回空 dict（由上游决定是否 fail-fast）。
    """
    # Path SSOT: resolve raw root via PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    raw_root = _resolve_raw_root()
    path = Path(raw_root) / "stock" / "stk_limit" / "daily" / f"{trade_date_yyyymmdd}_stk_limit.csv"
    cached = _load_stk_limit_snapshot_cached(str(raw_root), str(trade_date_yyyymmdd), _read_snapshot_content(path))
    return {symbol: dict(limits) for symbol, limits in cached.items()}


def load_suspend_snapshot(trade_date_yyyymmdd: str) -> set[str]:
    """Load suspend snapshot for a trading day -> set of suspended symbols.

    Facts-only:
    - 若文件缺失/读取失败/列缺失 -> 返回空 set（由上游决定是否 fail-fast）。
    """
    # Path SSOT: resolve raw root via PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    raw_root = _resolve_raw_root()
    path = Path(raw_root) / "stock" / "suspend" / "daily" / f"{trade_date_yyyymmdd}_suspend.csv"
    return set(_load_suspend_snapshot_cached(str(raw_root), str(trade_date_yyyymmdd), _read_snapshot_content(path)))


__all__ = [
    "load_stk_limit_snapshot",
    "load_suspend_snapshot",
    "clear_tradability_snapshot_loader_caches",
]
