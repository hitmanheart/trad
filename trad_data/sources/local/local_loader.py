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
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from config.path_manager import PathManager
from zinfra.base import BaseDataLoader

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

        logger.info("LocalLoader initialized with data_root=%s", self.data_root)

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
