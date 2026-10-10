#!/usr/bin/env python3
"""本地数据加载器

文件路径: trad_data/sources/local/local_loader.py
文件名: local_loader.py
职责: 从本地 CSV 读取股票数据（基础信息 + 日线），避免依赖外部 API。

说明:
- 本模块只做 I/O 读取与最小口径整理；不引入新业务规则。
- 失败时优先返回空 DataFrame（保持业务链路可运行），并记录日志。
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

import pandas as pd

from config.path_manager import PathManager
from trad_data.data_validation_utils import filter_valid_index_daily_ohlcv_rows
from zinfra.base import BaseDataLoader
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.fallback_evidence import write_fallback_evidence

logger = logging.getLogger(__name__)
JsonDict = dict[str, object]


def _timestamp_yyyymmdd(value: object) -> str | None:
    if not isinstance(value, (str, int, float, datetime, pd.Timestamp)):
        return None
    try:
        ts = pd.to_datetime(value, errors="coerce")
        if pd.isna(ts):
            return None
        return ts.strftime("%Y%m%d")
    except (TypeError, ValueError, AttributeError):
        return None


def _env_int(name: str, default: int) -> int:
    """Safely parse an int env var (facts-only; must not change business semantics)."""
    try:
        raw = os.getenv(str(name))
        if raw is None or str(raw).strip() == "":
            return int(default)
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return int(default)


class LocalLoader(BaseDataLoader):
    """本地数据加载器：直接从本地 CSV 文件读取股票数据。"""

    def __init__(self, data_root: str | Path | None = None):
        super().__init__(name="LocalLoader", config={}, logger=logger)

        if data_root is None:
            # Path SSOT: align with PathManager (supports TRAD_DATA_DIR and test_unified isolation).
            pm = PathManager()
            data_root = pm.get_data_dir("raw")

        self.data_root = Path(data_root)
        # SSOT: 股票日线已收敛到 stock/stock_daily（date snapshot + per-symbol）。
        # - date snapshots: stock/stock_daily/daily/{YYYYMMDD}_stock_daily.csv
        # - per-symbol:      stock/stock_daily/symbol/{SYMBOL}_stock_daily.csv
        # legacy: stock/daily/{SYMBOL}_daily.csv（清零删除窗口）
        self.stock_daily_dir = self.data_root / "stock" / "stock_daily" / "symbol"
        # Index SSOT: index/daily/{SYMBOL}_daily.csv (e.g. 000300.SH_daily.csv)
        # Note: also exists as date snapshots: index/daily/{YYYYMMDD}_index_daily.csv
        self.index_daily_dir = self.data_root / "index" / "daily"

        # Best-effort guard to avoid rebuild loops when the underlying snapshots are missing/corrupted.
        self._index_rebuild_attempted: set[str] = set()
        self._index_rebuild_lock = threading.Lock()
        self._fallback_counters: dict[str, int] = {}

        # Perf: per-symbol stock_daily CSVs are read extremely frequently in backtests/compare loops.
        # Local LRU cache reduces repeated pd.read_csv() of the same {SYMBOL}_stock_daily.csv.
        # - Set LOCAL_LOADER_STOCK_DAILY_LRU_MAX=0 to disable.
        # - Cache is invalidated by (mtime, size) changes.
        self._stock_daily_lru_max: int = int(max(0, _env_int("LOCAL_LOADER_STOCK_DAILY_LRU_MAX", 256)))
        self._stock_daily_lru: OrderedDict[str, tuple[float, int, pd.DataFrame]] = OrderedDict()
        self._stock_daily_lru_lock = threading.Lock()

        # 高频调用时会反复初始化（如回测/对比报告），降为 debug 避免日志噪音。
        logger.debug("LocalLoader initialized with data_root=%s", self.data_root)

    def _stock_daily_lru_get(self, csv_file: Path) -> pd.DataFrame | None:
        if self._stock_daily_lru_max <= 0:
            return None
        try:
            st = csv_file.stat()
            mtime = float(st.st_mtime)
            size = int(st.st_size)
        except (OSError, TypeError, ValueError):
            return None

        key = str(csv_file)
        with self._stock_daily_lru_lock:
            ent = self._stock_daily_lru.get(key)
            if not ent:
                return None
            ent_mtime, ent_size, ent_df = ent
            if (float(ent_mtime) != float(mtime)) or (int(ent_size) != int(size)):
                # stale entry; drop it
                try:
                    del self._stock_daily_lru[key]
                except KeyError:
                    pass
                return None
            try:
                self._stock_daily_lru.move_to_end(key)
            except KeyError:
                pass
            return ent_df

    def _stock_daily_lru_put(self, csv_file: Path, df_full: pd.DataFrame) -> None:
        if self._stock_daily_lru_max <= 0:
            return
        try:
            st = csv_file.stat()
            mtime = float(st.st_mtime)
            size = int(st.st_size)
        except (OSError, TypeError, ValueError):
            return

        key = str(csv_file)
        with self._stock_daily_lru_lock:
            self._stock_daily_lru[key] = (mtime, size, df_full)
            try:
                self._stock_daily_lru.move_to_end(key)
            except KeyError:
                pass
            while len(self._stock_daily_lru) > int(self._stock_daily_lru_max):
                try:
                    self._stock_daily_lru.popitem(last=False)
                except KeyError:
                    break

    def _record_fallback(self, counter_name: str) -> int:
        self._fallback_counters[counter_name] = self._fallback_counters.get(counter_name, 0) + 1
        write_fallback_evidence(
            module_key="trad_data.sources.local.local_loader",
            counters=self._fallback_counters,
        )
        return self._fallback_counters[counter_name]

    def _list_index_snapshot_files(self) -> list[Path]:
        """List local index daily snapshot files: {YYYYMMDD}_index_daily.csv (facts-only)."""
        if not self.index_daily_dir.exists():
            return []
        out: list[Path] = []
        for p in self.index_daily_dir.glob("*_index_daily.csv"):
            name = p.name
            if len(name) >= 8 and name[:8].isdigit() and name.endswith("_index_daily.csv"):
                out.append(p)
        return sorted(out, key=lambda x: x.name)

    def _index_snapshot_day_range(self) -> tuple[str | None, str | None]:
        files = self._list_index_snapshot_files()
        if not files:
            return None, None
        first = files[0].name[:8]
        last = files[-1].name[:8]
        return first, last

    @staticmethod
    def _yyyymmdd_from_timestamp(value: object) -> str | None:
        return _timestamp_yyyymmdd(value)

    def _refresh_index_symbol_daily_from_snapshots(
        self,
        *,
        symbol: str,
        existing: pd.DataFrame,
    ) -> bool:
        """Incrementally append missing days into per-symbol index file from snapshot SSOT."""
        sym = str(symbol).strip()
        if not sym:
            return False
        if existing is None or existing.empty:
            return self._rebuild_index_symbol_daily_from_snapshots(symbol=sym)

        if "date" not in existing.columns:
            return self._rebuild_index_symbol_daily_from_snapshots(symbol=sym)

        last_day = self._yyyymmdd_from_timestamp(existing["date"].max())
        if not last_day:
            return self._rebuild_index_symbol_daily_from_snapshots(symbol=sym)

        snaps = [p for p in self._list_index_snapshot_files() if p.name[:8] > last_day]
        if not snaps:
            return False

        rows: list[pd.DataFrame] = []
        usecols = ["trade_date", "symbol", "open", "high", "low", "close", "pct_chg", "volume", "amount"]
        for p in snaps:
            try:
                df = pd.read_csv(p, usecols=usecols)
            except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
                try:
                    df = pd.read_csv(p)
                except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
                    continue
            if df.empty or "symbol" not in df.columns or "trade_date" not in df.columns:
                continue
            sub = df[df["symbol"].astype(str) == sym]
            if sub.empty:
                continue
            sub = sub.copy()
            raw_td = sub["trade_date"].astype(str).str.strip()
            ok_mask = raw_td.str.match(r"^(\d{8}|\d{4}-\d{2}-\d{2})$")
            raw_td = raw_td.where(ok_mask, "")
            sub["date"] = pd.to_datetime(raw_td, errors="coerce")
            sub = sub.dropna(subset=["date"])
            if sub.empty:
                continue
            sub["symbol"] = sym
            rows.append(sub)

        if not rows:
            self._record_fallback("index_refresh_no_new_rows")
            return False

        new = pd.concat(rows, ignore_index=True)
        new = filter_valid_index_daily_ohlcv_rows(new)
        new = new.drop_duplicates(subset=["date"], keep="last")
        new = new.sort_values("date").reset_index(drop=True)

        # Rebuild a stable unified frame then recompute pre_close/change.
        base = existing.copy()
        base["date"] = pd.to_datetime(base["date"], errors="coerce")
        base = base.dropna(subset=["date"]).reset_index(drop=True)
        for col in ("open", "high", "low", "close", "pct_chg", "volume", "amount"):
            if col not in base.columns:
                base[col] = 0.0
        base = filter_valid_index_daily_ohlcv_rows(base)

        merged = pd.concat([base, new], ignore_index=True)
        merged["date"] = pd.to_datetime(merged["date"], errors="coerce")
        merged = merged.dropna(subset=["date"])
        merged = merged.drop_duplicates(subset=["date"], keep="last")
        merged = merged.sort_values("date").reset_index(drop=True)
        merged["symbol"] = sym

        merged["pre_close"] = merged["close"].shift(1)
        merged["pre_close"] = merged["pre_close"].fillna(merged["close"])
        merged["change"] = merged["close"] - merged["pre_close"]

        cols = [
            "symbol",
            "date",
            "close",
            "open",
            "high",
            "low",
            "pre_close",
            "change",
            "pct_chg",
            "volume",
            "amount",
        ]
        for col in cols:
            if col not in merged.columns:
                merged[col] = 0.0
        merged = merged[cols]

        target = self.index_daily_dir / f"{sym}_daily.csv"
        try:
            AtomicFileWriter.write_csv(merged, target, index=False)
            self._record_fallback("index_refresh_success")
            logger.info(
                "Refreshed per-symbol index_daily from snapshots: %s appended_files=%s last_day=%s",
                target.name,
                len(snaps),
                last_day,
            )
            return True
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            self._record_fallback("index_refresh_write_error")
            logger.warning("Failed to refresh index_daily for %s: %s", sym, exc)
            return False

    def _rebuild_index_symbol_daily_from_snapshots(self, *, symbol: str) -> bool:
        """Rebuild per-symbol index daily SSOT from local snapshot SSOT.

        Inputs:
        - snapshots: index/daily/{YYYYMMDD}_index_daily.csv (multi-symbol)
        Output:
        - per-symbol: index/daily/{SYMBOL}_daily.csv

        Notes:
        - This is facts-only stitching: no external downloads, no DB access.
        - It is a best-effort self-heal path to keep consumers stable.
        """
        sym = str(symbol).strip()
        if not sym:
            return False

        with self._index_rebuild_lock:
            # Double-check guard to avoid repeated rebuild attempts in the same process.
            if sym in self._index_rebuild_attempted:
                return False
            self._index_rebuild_attempted.add(sym)

            snaps = self._list_index_snapshot_files()
            if not snaps:
                self._record_fallback("index_rebuild_no_snapshots")
                return False

            rows: list[pd.DataFrame] = []
            usecols = ["trade_date", "symbol", "open", "high", "low", "close", "pct_chg", "volume", "amount"]
            for p in snaps:
                try:
                    df = pd.read_csv(p, usecols=usecols)
                except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
                    # Some historical files might have a slightly different schema; fall back to full read.
                    try:
                        df = pd.read_csv(p)
                    except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
                        continue

                if df.empty:
                    continue

                if "symbol" not in df.columns:
                    continue

                sub = df[df["symbol"].astype(str) == sym]
                if sub.empty:
                    continue

                # Normalize trade_date
                if "trade_date" not in sub.columns:
                    continue
                sub = sub.copy()
                # Guard: pandas treats numeric 0 as Unix epoch (1970-01-01). We only accept
                # YYYYMMDD or YYYY-MM-DD-like values; everything else becomes NaT.
                raw_td = sub["trade_date"].astype(str).str.strip()
                ok_mask = raw_td.str.match(r"^(\d{8}|\d{4}-\d{2}-\d{2})$")
                raw_td = raw_td.where(ok_mask, "")
                sub["trade_date"] = pd.to_datetime(raw_td, errors="coerce")
                sub = sub.dropna(subset=["trade_date"])
                if sub.empty:
                    continue

                rows.append(sub)

            if not rows:
                self._record_fallback("index_rebuild_no_rows_for_symbol")
                return False

            out = pd.concat(rows, ignore_index=True)
            out = filter_valid_index_daily_ohlcv_rows(out)
            out = out.drop_duplicates(subset=["trade_date"], keep="last")
            out = out.sort_values("trade_date").reset_index(drop=True)

            # Align with existing per-symbol schema: use `date` as Timestamp.
            out["date"] = pd.to_datetime(out["trade_date"], errors="coerce")
            out = out.dropna(subset=["date"]).reset_index(drop=True)

            # Derive back-compat fields used by some callers/tests.
            out["pre_close"] = out["close"].shift(1)
            out["pre_close"] = out["pre_close"].fillna(out["close"])
            out["change"] = out["close"] - out["pre_close"]

            # Ensure stable column order (superset; missing columns filled with defaults).
            for col in ("pct_chg", "volume", "amount", "open", "high", "low", "close"):
                if col not in out.columns:
                    out[col] = 0.0
            out["symbol"] = sym

            cols = [
                "symbol",
                "date",
                "close",
                "open",
                "high",
                "low",
                "pre_close",
                "change",
                "pct_chg",
                "volume",
                "amount",
            ]
            out = out[cols]

            target = self.index_daily_dir / f"{sym}_daily.csv"
            try:
                AtomicFileWriter.write_csv(out, target, index=False)
                self._record_fallback("index_rebuild_success")
                logger.warning(
                    "Rebuilt per-symbol index_daily from snapshots: %s rows=%s range=%s..%s",
                    target.name,
                    len(out),
                    str(out["date"].min())[:10] if not out.empty else None,
                    str(out["date"].max())[:10] if not out.empty else None,
                )
                return True
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                self._record_fallback("index_rebuild_write_error")
                logger.warning("Failed to write rebuilt index_daily for %s: %s", sym, exc)
                return False

    # ---- Compatibility surface expected by UnifiedDataManager ----

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """兼容接口：旧调用方期望 data_loader.get_stock_data()."""

        def _norm_date(d: str | datetime | None) -> str | None:
            if d is None:
                return None
            if isinstance(d, datetime):
                return d.strftime("%Y-%m-%d")
            return str(d)

        _ = kwargs
        if frequency not in {"daily", "day", "d"}:
            logger.warning("LocalLoader only supports daily frequency; got %s", frequency)
            return None
        return self.load_stock_data(
            symbol=str(symbol),
            start_date=_norm_date(start_date),
            end_date=_norm_date(end_date),
        )

    def load_index_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        """占位：本地 index 数据读取尚未纳入 SSOT（避免误用，显式返回 None）。"""
        # Local SSOT: index/daily/{symbol}_daily.csv (per-symbol).
        _ = kwargs
        if frequency not in {"daily", "day", "d"}:
            logger.warning("LocalLoader only supports daily frequency; got %s", frequency)
            return None
        return self._load_index_from_source(symbol=str(symbol), start_date=start_date, end_date=end_date)

    def get_index_data(
        self,
        symbol: str | object,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame | None:
        def _norm_date(d: str | datetime | None) -> str | None:
            if d is None:
                return None
            if isinstance(d, datetime):
                return d.strftime("%Y-%m-%d")
            return str(d)

        _ = kwargs
        if frequency not in {"daily", "day", "d"}:
            logger.warning("LocalLoader only supports daily frequency; got %s", frequency)
            return None
        return self.load_index_data(
            symbol=str(symbol),
            start_date=_norm_date(start_date),
            end_date=_norm_date(end_date),
        )

    def _load_data(self, source: str | Path, **kwargs: object) -> pd.DataFrame:
        """实现 BaseDataLoader 抽象方法：从本地文件加载数据。"""

        symbol = kwargs.get("symbol", str(source))
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")

        symbol_str = str(symbol)
        start_date_str = str(start_date) if start_date is not None else None
        end_date_str = str(end_date) if end_date is not None else None
        df = self._load_from_source(symbol_str, start_date_str, end_date_str, **kwargs)
        if df is None:
            return pd.DataFrame()
        return df

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **_: object,
    ) -> pd.DataFrame | None:
        """从本地 CSV 读取单标的日线数据（历史接口：允许返回 None）。"""

        try:
            if not self.stock_daily_dir.exists():
                logger.warning("Stock daily directory not found: %s", self.stock_daily_dir)
                return None

            # Canonical filename: {SYMBOL}_stock_daily.csv (e.g. 000001.SZ_stock_daily.csv)
            sym = str(symbol).strip()
            candidates: list[Path] = []
            if "." in sym:
                p = self.stock_daily_dir / f"{sym}_stock_daily.csv"
                if p.exists():
                    candidates = [p]
            else:
                # Best-effort fallback: search both SH/SZ, but avoid ambiguity.
                candidates = list(self.stock_daily_dir.glob(f"{sym}.*_stock_daily.csv"))

            if not candidates:
                logger.warning(
                    "No local stock_daily file found for symbol %s (dir=%s)",
                    sym,
                    self.stock_daily_dir,
                )
                return None
            if len(candidates) > 1:
                logger.warning(
                    "Ambiguous local stock_daily files for symbol %s: %s",
                    sym,
                    [p.name for p in candidates[:5]],
                )
                return None

            csv_file = candidates[0]
            # Prefer deterministic dtypes to avoid pandas inference drift under different global settings
            # (tests can otherwise become order-dependent when dtype inference changes).
            try:
                df = pd.read_csv(csv_file, dtype={"trade_date": "string", "symbol": "string"})
            except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
                df = pd.read_csv(csv_file)

            if "trade_date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
                df = df.dropna(subset=["trade_date"])
                df = df.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")
                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["trade_date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["trade_date"] <= end_dt]

            # 高频调用路径（如周度对比/批量选股）会触发大量逐标的加载；这里降为 debug 避免日志风暴。
            logger.debug("Loaded %s records for %s from %s", len(df), symbol, csv_file.name)
            return df

        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as exc:
            logger.error("Failed to load stock %s data from local files: %s", symbol, exc)
            return None

    def _load_index_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **_: object,
    ) -> pd.DataFrame | None:
        """从本地 CSV 读取指数日线数据（SSOT）。

        Canonical path (per-symbol):
        - index/daily/{SYMBOL}_daily.csv  (e.g. 000300.SH_daily.csv)

        Note:
        - date snapshots (index/daily/{YYYYMMDD}_index_daily.csv) 主要用于下载完整性/覆盖率审计；
          ranged query 更适合走 per-symbol 文件，因此这里不做 snapshot 拼接回退。
        """
        try:
            if not self.index_daily_dir.exists():
                logger.warning("Index daily directory not found: %s", self.index_daily_dir)
                return None

            sym = str(symbol).strip()
            candidates: list[Path] = []
            if "." in sym:
                p = self.index_daily_dir / f"{sym}_daily.csv"
                if p.exists():
                    candidates = [p]
            else:
                # Best-effort fallback: search both SH/SZ, but avoid ambiguity.
                candidates = list(self.index_daily_dir.glob(f"{sym}.*_daily.csv"))

            if not candidates:
                logger.warning(
                    "No local index_daily file found for symbol %s (dir=%s)",
                    sym,
                    self.index_daily_dir,
                )
                return None
            if len(candidates) > 1:
                logger.warning(
                    "Ambiguous local index_daily files for symbol %s: %s",
                    sym,
                    [p.name for p in candidates[:5]],
                )
                return None

            csv_file = candidates[0]
            df = pd.read_csv(csv_file)

            if df.empty:
                logger.warning("Local index_daily file is empty: %s", csv_file.name)
                # Best-effort self-heal (local-only): rebuild per-symbol file from snapshots if available.
                if self._rebuild_index_symbol_daily_from_snapshots(symbol=sym):
                    try:
                        df = pd.read_csv(csv_file)
                    except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
                        return pd.DataFrame()
                else:
                    return pd.DataFrame()

            if "symbol" not in df.columns:
                df["symbol"] = sym

            # Normalize date column: some legacy datasets might use trade_date.
            if "date" not in df.columns and "trade_date" in df.columns:
                df = df.rename(columns={"trade_date": "date"})

            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"], errors="coerce")
                df = df.dropna(subset=["date"])
                df = filter_valid_index_daily_ohlcv_rows(df)
                df = df.sort_values("date").drop_duplicates(subset=["date"], keep="last").reset_index(drop=True)

                # If per-symbol file looks suspiciously short, but snapshot SSOT indicates
                # longer history exists, rebuild once (facts-only; no downloads).
                if sym not in self._index_rebuild_attempted and len(df) < 200:
                    snap_min, snap_max = self._index_snapshot_day_range()
                    df_min = str(df["date"].min())[:10] if not df.empty else None
                    # Trigger rebuild only when snapshot SSOT is meaningfully older than current file.
                    if snap_min and df_min and snap_min < df_min.replace("-", "")[:8]:
                        self._record_fallback("index_daily_suspiciously_short_trigger_rebuild")
                        if self._rebuild_index_symbol_daily_from_snapshots(symbol=sym):
                            try:
                                df = pd.read_csv(csv_file)
                                if "date" in df.columns:
                                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                                    df = df.dropna(subset=["date"])
                                    df = df.sort_values("date").reset_index(drop=True)
                            except (
                                OSError,
                                UnicodeError,
                                TypeError,
                                ValueError,
                                KeyError,
                                pd.errors.EmptyDataError,
                                pd.errors.ParserError,
                            ):
                                pass
                # If snapshot SSOT has newer days than per-symbol, refresh incrementally.
                if sym not in self._index_rebuild_attempted:
                    snap_min, snap_max = self._index_snapshot_day_range()
                    df_max = self._yyyymmdd_from_timestamp(df["date"].max()) if not df.empty else None
                    if snap_max and df_max and snap_max > df_max:
                        self._record_fallback("index_daily_stale_trigger_refresh")
                        if self._refresh_index_symbol_daily_from_snapshots(symbol=sym, existing=df):
                            try:
                                df = pd.read_csv(csv_file)
                                if "date" in df.columns:
                                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                                    df = df.dropna(subset=["date"])
                                    df = df.sort_values("date").reset_index(drop=True)
                            except (
                                OSError,
                                UnicodeError,
                                TypeError,
                                ValueError,
                                KeyError,
                                pd.errors.EmptyDataError,
                                pd.errors.ParserError,
                            ):
                                pass

                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["date"] <= end_dt]

            logger.debug("Loaded %s records for index %s from %s", len(df), sym, csv_file.name)
            return df

        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as exc:
            logger.error("Failed to load index %s data from local files: %s", symbol, exc)
            return None

    def load_stock_basic(self) -> pd.DataFrame:
        """从本地文件加载股票基本信息。

        优先读取 basic 目录下最新的 stock_basic_*.csv；如果不存在则扫描 daily 目录推导。
        """

        try:
            basic_dir = self.data_root / "stock" / "basic"

            if basic_dir.exists():
                # 仅使用“按日期落盘”的全量文件，避免误用 stock_basic_test.csv 等小样本文件
                candidates: list[tuple[str, Path]] = []

                # 历史口径：{YYYYMMDD}_stock_basic.csv
                for p in basic_dir.glob("*_stock_basic.csv"):
                    if not p.is_file():
                        continue
                    name = p.name
                    if len(name) >= 8 and name[:8].isdigit():
                        candidates.append((name[:8], p))

                # 新口径：stock_basic_{YYYYMMDD}.csv
                for p in basic_dir.glob("stock_basic_*.csv"):
                    if not p.is_file():
                        continue
                    name = p.name
                    prefix = "stock_basic_"
                    if name.startswith(prefix) and len(name) >= len(prefix) + 8 and name[len(prefix) : len(prefix) + 8].isdigit():
                        ymd = name[len(prefix) : len(prefix) + 8]
                        candidates.append((ymd, p))

                if candidates:
                    # 优先按“文件名中的日期”选最新，避免 mtime 不稳定导致读到旧快照。
                    latest_ymd = max(ymd for ymd, _ in candidates)
                    latest_candidates = [path for ymd, path in candidates if ymd == latest_ymd]
                    if len(latest_candidates) > 1:
                        # 两种历史命名可能同时存在。若内容完全一致，固定优先
                        # 新命名；若内容不同，不能让 glob/目录顺序决定股票全集。
                        digests: dict[Path, str] = {}
                        try:
                            for path in latest_candidates:
                                digests[path] = hashlib.sha256(path.read_bytes()).hexdigest()
                        except (OSError, TypeError, ValueError) as exc:
                            logger.error(
                                "Unable to compare same-date stock basic snapshots for %s: %s",
                                latest_ymd,
                                exc,
                            )
                            return pd.DataFrame()
                        if len(set(digests.values())) != 1:
                            logger.error(
                                "Conflicting same-date stock basic snapshots for %s: %s",
                                latest_ymd,
                                ", ".join(sorted(path.name for path in latest_candidates)),
                            )
                            return pd.DataFrame()
                        preferred = [
                            path
                            for path in latest_candidates
                            if path.name.startswith("stock_basic_")
                        ]
                        latest_file = sorted(preferred or latest_candidates, key=lambda path: path.name)[0]
                    else:
                        latest_file = latest_candidates[0]
                    logger.info("Loading stock basic info from %s", latest_file.name)

                    df = pd.read_csv(latest_file, dtype=str)
                    if not df.empty:
                        if "symbol" in df.columns:
                            df["symbol"] = df["symbol"].astype(str).str.zfill(6)
                        if "ts_code" in df.columns:
                            df["ts_code"] = df["ts_code"].astype(str)

                        logger.info("Successfully loaded %s stocks from %s", len(df), latest_file.name)
                        return df

                    logger.warning("Basic file is empty: %s", latest_file.name)

            if not self.stock_daily_dir.exists():
                logger.error("Stock daily directory not found: %s", self.stock_daily_dir)
                return pd.DataFrame()

            # per-symbol SSOT: stock/stock_daily/symbol/*.csv
            csv_files = list(self.stock_daily_dir.glob("*.csv"))
            if not csv_files:
                logger.warning("No CSV files found in %s", self.stock_daily_dir)
                return pd.DataFrame()

            logger.info("Found %s stock data files, extracting info from filenames", len(csv_files))

            stock_info: list[JsonDict] = []
            for csv_file in csv_files:
                try:
                    filename = csv_file.stem
                    parts = filename.split("_")
                    if not parts:
                        continue

                    symbol = parts[0]
                    code = symbol
                    market = ""
                    if "." in symbol:
                        code, market = symbol.split(".", 1)

                    if code.isdigit():
                        code = code.zfill(6)

                    if market == "SZ":
                        exchange = "深交所"
                    elif market == "SH":
                        exchange = "上交所"
                    else:
                        exchange = "未知"

                    if code.startswith("00"):
                        area = "中小板" if code.startswith("002") else "主板"
                    elif code.startswith("30"):
                        area = "创业板"
                    elif code.startswith("60"):
                        area = "主板"
                    elif code.startswith("68"):
                        area = "科创板"
                    else:
                        area = "其他"

                    stock_info.append(
                        {
                            "symbol": symbol,
                            "code": code,
                            "exchange": exchange,
                            "market": market,
                            "area": area,
                        }
                    )

                except (TypeError, ValueError, AttributeError) as exc:
                    logger.warning("Failed to parse filename %s: %s", csv_file.name, exc)

            if not stock_info:
                logger.warning("No valid stock information extracted from filenames")
                return pd.DataFrame()

            return pd.DataFrame(stock_info)

        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as exc:
            logger.error("Failed to load stock basic info from local files: %s", exc)
            return pd.DataFrame()

    def get_stock_basic(self) -> pd.DataFrame:
        """获取股票基本信息（兼容别名）。"""

        return self.load_stock_basic()

    def load_stock_daily(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        """加载单只股票的日线数据。

        SSOT（唯一允许）：
        - {SYMBOL}_stock_daily.csv

        legacy（禁止读取）：
        - {SYMBOL}_daily.csv
        - {SYMBOL}_*_daily.csv

        若发现 legacy 文件但缺少 SSOT 文件，本方法将 hard-error，
        以强制全仓仅保留 SSOT 命名口径（避免同类数据多套格式并存）。

        约束：
        - 必须做到确定性（避免 glob 顺序导致 flaky）
        - 只做本地 I/O，不触发下载/远端访问
        """

        try:
            if not self.stock_daily_dir.exists():
                logger.warning("Stock daily directory not found: %s", self.stock_daily_dir)
                return pd.DataFrame()

            sym = str(symbol).strip()
            if not sym:
                return pd.DataFrame()

            # SSOT: exact canonical filename.
            ssot = self.stock_daily_dir / f"{sym}_stock_daily.csv"
            csv_file: Path | None = ssot if ssot.exists() else None

            # Best-effort: allow callers to pass "000001" without exchange suffix, but avoid ambiguity.
            if csv_file is None and "." not in sym:
                ssot_candidates = sorted(
                    list(self.stock_daily_dir.glob(f"{sym}.*_stock_daily.csv")),
                    key=lambda p: p.name,
                )
                if len(ssot_candidates) == 1:
                    csv_file = ssot_candidates[0]
                elif len(ssot_candidates) > 1:
                    raise RuntimeError(
                        "LocalLoader SSOT: ambiguous stock_daily files for symbol without exchange suffix: "
                        f"symbol={sym!r}, candidates={[p.name for p in ssot_candidates[:10]]}. "
                        "请传入完整 SYMBOL（如 000001.SZ）。"
                    )

            # Hard-error on legacy *when SSOT is missing*.
            if csv_file is None:
                legacy_exact = self.stock_daily_dir / f"{sym}_daily.csv"
                legacy_wild = sorted(
                    list(self.stock_daily_dir.glob(f"{sym}_*_daily.csv")),
                    key=lambda p: p.name,
                )
                legacy_found: list[Path] = []
                if legacy_exact.exists():
                    legacy_found.append(legacy_exact)
                legacy_found.extend([p for p in legacy_wild if p.exists()])

                if legacy_found:
                    raise RuntimeError(
                        "LocalLoader SSOT-only: detected legacy local daily files but SSOT file is missing. "
                        f"symbol={sym!r}, expected={ssot.name!r}, legacy_found={[p.name for p in legacy_found[:10]]}. "
                        "请将 legacy 文件迁移/重命名为 {SYMBOL}_stock_daily.csv（并确保列/日期口径一致）。"
                    )

                logger.warning("No SSOT data file found for symbol %s (expected=%s)", sym, ssot.name)
                return pd.DataFrame()

            # Optional cleanup hint: legacy should not coexist in SSOT directories.
            try:
                legacy_exact = self.stock_daily_dir / f"{sym}_daily.csv"
                # NOTE: `{sym}_stock_daily.csv` also matches the wildcard `{sym}_*_daily.csv`;
                # treat it as SSOT, not legacy, to avoid noisy false warnings.
                legacy_wild = [
                    p for p in self.stock_daily_dir.glob(f"{sym}_*_daily.csv")
                    if not str(p.name).endswith("_stock_daily.csv")
                ]
                if legacy_exact.exists() or legacy_wild:
                    logger.warning(
                        "Legacy local daily files detected for %s under %s (SSOT will be used, but please cleanup): %s",
                        sym,
                        self.stock_daily_dir,
                        [p.name for p in ([legacy_exact] if legacy_exact.exists() else []) + legacy_wild][:10],
                    )
            except (OSError, TypeError, ValueError, AttributeError):
                pass

            cached = self._stock_daily_lru_get(csv_file)
            if cached is None or getattr(cached, "empty", False):
                df = pd.read_csv(csv_file)
                # Normalize the date column once and keep it in cache (semantics unchanged).
                if "trade_date" in df.columns:
                    df = df.copy()
                    df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
                elif "date" in df.columns:
                    df = df.copy()
                    df["date"] = pd.to_datetime(df["date"], errors="coerce")
                self._stock_daily_lru_put(csv_file, df)
            else:
                df = cached

            if "trade_date" in df.columns:
                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["trade_date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["trade_date"] <= end_dt]
            elif "date" in df.columns:
                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["date"] <= end_dt]

            logger.debug("Loaded %s records for %s from %s", len(df), sym, csv_file.name)
            return df

        except RuntimeError:
            # Contract: SSOT-only enforcement must be hard-error so legacy files cannot silently pass through.
            raise
        except (
            OSError,
            UnicodeError,
            TypeError,
            ValueError,
            KeyError,
            AttributeError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
        ) as exc:
            logger.error("Failed to load daily data for %s: %s", symbol, exc)
            return pd.DataFrame()

    def get_available_symbols(self) -> list[str]:
        """获取所有可用的股票代码（从 daily 目录文件名推导）。"""

        try:
            if not self.stock_daily_dir.exists():
                return []

            csv_files = list(self.stock_daily_dir.glob("*.csv"))
            symbols: list[str] = []

            for csv_file in csv_files:
                filename = csv_file.stem
                parts = filename.split("_")
                if parts:
                    symbols.append(parts[0])

            return sorted(set(symbols))

        except (OSError, TypeError, ValueError, AttributeError) as exc:
            logger.error("Failed to get available symbols: %s", exc)
            return []

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        **kwargs: object,
    ) -> pd.DataFrame:
        """兼容性方法：保持与其他数据源接口一致。

        注意：必须走确定性的本地文件选择逻辑（见 load_stock_daily），
        避免在 shared test_unified 下因多候选文件导致的 flaky。
        """

        _ = (with_indicators, kwargs)
        return self.load_stock_daily(symbol, start_date, end_date)

    def get_data_info(self) -> JsonDict:
        """获取数据信息统计。"""

        try:
            symbols = self.get_available_symbols()

            return {
                "total_symbols": len(symbols),
                "data_source": "local_csv",
                "data_root": str(self.data_root),
                "last_updated": datetime.now().isoformat(),
            }

        except (TypeError, ValueError, AttributeError) as exc:
            logger.error("Failed to get data info: %s", exc)
            return {}
