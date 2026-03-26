"""
文件路径：share/utils/tradability_snapshot_loaders.py
文件名：tradability_snapshot_loaders.py
文件职责：
- 从本地 SSOT（trad_data/unified/raw/...）加载“当日可交易性相关快照”；
- 作为选股过滤与回测撮合的共用 loader，避免路径/字段口径脑裂。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

from config.path_manager import PathManager


@lru_cache(maxsize=2048)
def _load_stk_limit_snapshot_cached(raw_root_str: str, trade_date_yyyymmdd: str) -> dict[str, dict[str, float]]:
    """Cached core loader (keyed by raw_root + date).

    Notes:
    - This cache is process-local and runtime-only.
    - It MUST NOT change trading semantics; it only avoids repeated CSV reads within a long run.
    """
    raw_root = Path(str(raw_root_str))
    p = raw_root / "stock" / "stk_limit" / "daily" / f"{trade_date_yyyymmdd}_stk_limit.csv"
    if not p.exists():
        return {}
    try:
        df = pd.read_csv(p)
    except Exception:
        return {}
    if df is None or df.empty:
        return {}
    sym_col = "symbol" if "symbol" in df.columns else "ts_code"
    if sym_col not in df.columns or "up_limit" not in df.columns or "down_limit" not in df.columns:
        return {}
    result: dict[str, dict[str, float]] = {}
    for _, row in df.iterrows():
        sym = str(row[sym_col])
        try:
            result[sym] = {"up_limit": float(row["up_limit"]), "down_limit": float(row["down_limit"])}
        except (ValueError, TypeError):
            continue
    return result


@lru_cache(maxsize=2048)
def _load_suspend_snapshot_cached(raw_root_str: str, trade_date_yyyymmdd: str) -> frozenset[str]:
    """Cached core loader (keyed by raw_root + date)."""
    raw_root = Path(str(raw_root_str))
    p = raw_root / "stock" / "suspend" / "daily" / f"{trade_date_yyyymmdd}_suspend.csv"
    if not p.exists():
        return frozenset()
    try:
        df = pd.read_csv(p)
    except Exception:
        return frozenset()
    if df is None or df.empty:
        return frozenset()
    sym_col = "symbol" if "symbol" in df.columns else "ts_code"
    if sym_col not in df.columns:
        return frozenset()
    return frozenset(df[sym_col].astype(str).tolist())


def clear_tradability_snapshot_loader_caches() -> None:
    """Test/helper hook: clear process-local caches to avoid cross-test pollution."""
    _load_stk_limit_snapshot_cached.cache_clear()
    _load_suspend_snapshot_cached.cache_clear()


def load_stk_limit_snapshot(trade_date_yyyymmdd: str) -> dict[str, dict[str, float]]:
    """Load stk_limit snapshot for a trading day -> {symbol: {up_limit, down_limit}}.

    Facts-only:
    - 若文件缺失/读取失败/列缺失 -> 返回空 dict（由上游决定是否 fail-fast）。
    """
    # Path SSOT: resolve raw root via PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return _load_stk_limit_snapshot_cached(str(raw_root), str(trade_date_yyyymmdd))


def load_suspend_snapshot(trade_date_yyyymmdd: str) -> set[str]:
    """Load suspend snapshot for a trading day -> set of suspended symbols.

    Facts-only:
    - 若文件缺失/读取失败/列缺失 -> 返回空 set（由上游决定是否 fail-fast）。
    """
    # Path SSOT: resolve raw root via PathManager (supports TRAD_DATA_DIR override + test_unified isolation).
    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    return set(_load_suspend_snapshot_cached(str(raw_root), str(trade_date_yyyymmdd)))


__all__ = [
    "load_stk_limit_snapshot",
    "load_suspend_snapshot",
    "clear_tradability_snapshot_loader_caches",
]
