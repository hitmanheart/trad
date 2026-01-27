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

import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from config.path_manager import PathManager
from zinfra.base import BaseDataLoader
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.fallback_evidence import write_fallback_evidence

logger = logging.getLogger(__name__)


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

        logger.info("LocalLoader initialized with data_root=%s", self.data_root)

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
    def _yyyymmdd_from_timestamp(value: Any) -> str | None:
        try:
            ts = pd.to_datetime(value, errors="coerce")
            if pd.isna(ts):
                return None
            return ts.strftime("%Y%m%d")
        except Exception:
            return None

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
            except Exception:
                try:
                    df = pd.read_csv(p)
                except Exception:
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
        new = new.drop_duplicates(subset=["date"], keep="last")
        new = new.sort_values("date").reset_index(drop=True)

        # Rebuild a stable unified frame then recompute pre_close/change.
        base = existing.copy()
        base["date"] = pd.to_datetime(base["date"], errors="coerce")
        base = base.dropna(subset=["date"]).reset_index(drop=True)
        for col in ("open", "high", "low", "close", "pct_chg", "volume", "amount"):
            if col not in base.columns:
                base[col] = 0.0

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
        except Exception as exc:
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
                except Exception:
                    # Some historical files might have a slightly different schema; fall back to full read.
                    try:
                        df = pd.read_csv(p)
                    except Exception:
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
            except Exception as exc:
                self._record_fallback("index_rebuild_write_error")
                logger.warning("Failed to write rebuilt index_daily for %s: %s", sym, exc)
                return False

    # ---- Compatibility surface expected by UnifiedDataManager ----

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | None:
        """兼容接口：UnifiedDataManager 会优先调用 data_loader.load_stock_data()."""
        _ = kwargs
        return self._load_from_source(symbol=str(symbol), start_date=start_date, end_date=end_date)

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        **kwargs: Any,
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

    def load_index_data(  # type: ignore[override]
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | None:
        """占位：本地 index 数据读取尚未纳入 SSOT（避免误用，显式返回 None）。"""
        # Local SSOT: index/daily/{symbol}_daily.csv (per-symbol).
        _ = kwargs
        return self._load_index_from_source(symbol=str(symbol), start_date=start_date, end_date=end_date)

    def get_index_data(  # type: ignore[override]
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        **kwargs: Any,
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

    def _load_data(self, source: str | Path, **kwargs: Any) -> pd.DataFrame:
        """实现 BaseDataLoader 抽象方法：从本地文件加载数据。"""

        symbol = kwargs.get("symbol", str(source))
        start_date = kwargs.get("start_date")
        end_date = kwargs.get("end_date")

        df = self._load_from_source(symbol, start_date, end_date, **kwargs)
        if df is None:
            return pd.DataFrame()
        return df

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **_: Any,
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
            df = pd.read_csv(csv_file)

            if "trade_date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["trade_date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["trade_date"] <= end_dt]

            logger.info("Loaded %s records for %s from %s", len(df), symbol, csv_file.name)
            return df

        except Exception as exc:
            logger.error("Failed to load stock %s data from local files: %s", symbol, exc)
            return None

    def _load_index_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **_: Any,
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
                    except Exception:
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
                df = df.sort_values("date").reset_index(drop=True)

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
                            except Exception:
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
                            except Exception:
                                pass

                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["date"] <= end_dt]

            logger.info("Loaded %s records for index %s from %s", len(df), sym, csv_file.name)
            return df

        except Exception as exc:
            logger.error("Failed to load index %s data from local files: %s", symbol, exc)
            return None

    def _cleanup_old_stock_basic_files(
        self,
        basic_dir: Path,
        all_files: list[Path],
        latest_file: Path,
    ) -> None:
        """清理超过 10 天的旧 stock_basic_*.csv（保留最新文件）。"""

        try:
            cutoff_timestamp = (datetime.now() - timedelta(days=10)).timestamp()

            deleted_count = 0
            for file in all_files:
                if file == latest_file:
                    continue

                try:
                    if file.stat().st_mtime < cutoff_timestamp:
                        file.unlink()
                        deleted_count += 1
                        logger.info("Deleted old stock basic file: %s", file.name)
                except Exception as exc:
                    logger.warning("Failed to delete old file %s: %s", file.name, exc)

            if deleted_count:
                logger.info("Cleaned up %s old stock basic files (older than 10 days)", deleted_count)

        except Exception as exc:
            logger.warning("Failed to cleanup old stock basic files: %s", exc)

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

                stock_basic_files = [p for _, p in candidates]
                if stock_basic_files:
                    # 优先按“文件名中的日期”选最新，避免 mtime 不稳定导致读到旧快照。
                    latest_file = max(candidates, key=lambda x: x[0])[1]
                    logger.info("Loading stock basic info from %s", latest_file.name)

                    df = pd.read_csv(latest_file, dtype=str)
                    if not df.empty:
                        if "symbol" in df.columns:
                            df["symbol"] = df["symbol"].astype(str).str.zfill(6)
                        if "ts_code" in df.columns:
                            df["ts_code"] = df["ts_code"].astype(str)

                        self._cleanup_old_stock_basic_files(basic_dir, stock_basic_files, latest_file)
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

            stock_info: list[dict[str, Any]] = []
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

                except Exception as exc:
                    logger.warning("Failed to parse filename %s: %s", csv_file.name, exc)

            if not stock_info:
                logger.warning("No valid stock information extracted from filenames")
                return pd.DataFrame()

            return pd.DataFrame(stock_info)

        except Exception as exc:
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
        """加载单只股票的日线数据。"""

        try:
            if not self.stock_daily_dir.exists():
                logger.warning("Stock daily directory not found: %s", self.stock_daily_dir)
                return pd.DataFrame()

            csv_file_new = self.stock_daily_dir / f"{symbol}_daily.csv"
            if csv_file_new.exists():
                csv_files = [csv_file_new]
            else:
                csv_files = list(self.stock_daily_dir.glob(f"{symbol}_*_daily.csv"))

            if not csv_files:
                logger.warning("No data file found for symbol %s", symbol)
                return pd.DataFrame()

            csv_file = csv_files[0]
            df = pd.read_csv(csv_file)

            if "trade_date" in df.columns:
                df["trade_date"] = pd.to_datetime(df["trade_date"], errors="coerce")
                if start_date:
                    start_dt = pd.to_datetime(start_date)
                    df = df[df["trade_date"] >= start_dt]
                if end_date:
                    end_dt = pd.to_datetime(end_date)
                    df = df[df["trade_date"] <= end_dt]

            logger.info("Loaded %s records for %s", len(df), symbol)
            return df

        except Exception as exc:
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

        except Exception as exc:
            logger.error("Failed to get available symbols: %s", exc)
            return []

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        with_indicators: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """兼容性方法：保持与其他数据源接口一致。"""

        _ = (with_indicators, kwargs)
        return self.load_stock_daily(symbol, start_date, end_date)

    def get_data_info(self) -> dict[str, Any]:
        """获取数据信息统计。"""

        try:
            symbols = self.get_available_symbols()

            return {
                "total_symbols": len(symbols),
                "data_source": "local_csv",
                "data_root": str(self.data_root),
                "last_updated": datetime.now().isoformat(),
            }

        except Exception as exc:
            logger.error("Failed to get data info: %s", exc)
            return {}
