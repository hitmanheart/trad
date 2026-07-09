"""
文件路径：zservices/data/data_download_web_service_helpers.py
文件名：data_download_web_service_helpers.py
文件职责：
- 承载 `data_download_web_service.py` 中低风险、纯 helper 型逻辑；
- 保持 `DataDownloadWebService` 作为稳定主入口；
- 不直接暴露为正式对外服务入口。
"""

from __future__ import annotations
from zinfra.logging import get_logger

import calendar as _calendar
import csv
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol, cast

from config.data_download_config import INDEX_MINUTE_30M_SYMBOLS, STORAGE_MODE_CONFIG
from share.types import DataType

logger = get_logger(__name__)


class _StockPoolManagerFactoryLike(Protocol):
    def get_stock_pool_manager(
        self,
        config_manager: object | None = None,
        force_recreate: bool = False,
    ) -> "_StockPoolManagerLike": ...


class _StockPoolManagerLike(Protocol):
    is_initialized: bool

    def initialize(self) -> None: ...

    def get_stock_pool(self) -> object: ...


class _MetadataManagerLike(Protocol):
    def get_all_keys(self, data_type: DataType) -> list[str]: ...


class _SymbolUniverseServiceLike(Protocol):
    metadata_manager: _MetadataManagerLike


def _get_stock_pool_factory(
    stock_pool_factory: _StockPoolManagerFactoryLike | None = None,
) -> _StockPoolManagerFactoryLike:
    if stock_pool_factory is not None:
        return stock_pool_factory

    from trad_data.stock_pool_factory import get_stock_pool_manager_factory

    return cast(_StockPoolManagerFactoryLike, get_stock_pool_manager_factory())


def load_base_stock_pool_symbols(
    stock_pool_factory: _StockPoolManagerFactoryLike | None = None,
) -> list[str]:
    try:
        factory = _get_stock_pool_factory(stock_pool_factory)
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not getattr(spm, "is_initialized", False):
            spm.initialize()
        import pandas as pd

        df_obj = spm.get_stock_pool()
        if not isinstance(df_obj, pd.DataFrame) or df_obj.empty:
            return []
        if "symbol" in df_obj.columns:
            raw = df_obj["symbol"].astype(str).tolist()
        else:
            raw = [str(x) for x in list(df_obj.index)]
        out = [str(s).strip() for s in raw if str(s).strip()]
        seen: set[str] = set()
        uniq: list[str] = []
        for sym in out:
            if sym in seen:
                continue
            seen.add(sym)
            uniq.append(sym)
        return uniq
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError):
        logger.debug("load base stock pool symbols failed", exc_info=True)
        return []


def resolve_symbols_for_data_type(
    *,
    service: _SymbolUniverseServiceLike,
    current_type: DataType,
    snapshot_first_types: set[DataType],
    record_fallback: Callable[[str], int],
) -> list[str] | None:
    storage_mode = STORAGE_MODE_CONFIG.get(current_type, "symbol_based")
    if current_type in snapshot_first_types or storage_mode in ["date_based", "global_versioned"]:
        return None

    if current_type == DataType.INDEX_DAILY:
        from config.data_download_config import DEFAULT_INDEX_SYMBOLS

        return list(DEFAULT_INDEX_SYMBOLS)

    if current_type == DataType.INDEX_MINUTE_30M:
        return list(INDEX_MINUTE_30M_SYMBOLS)

    if current_type == DataType.CYQ_PERF:
        load_base = getattr(service, "_load_base_stock_pool_symbols", None)
        symbols = load_base() if callable(load_base) else load_base_stock_pool_symbols()
        if symbols:
            return list(symbols)
        count = record_fallback("cyq_base_stock_pool_missing_failfast")
        logger.error(
            "base stock pool unavailable for %s; failing this data_type (count=%d). "
            "Provide a valid stock_pool_manager output before running cyq daily update.",
            current_type.value,
            count,
        )
        return None

    stock_basic_dir = Path("trad_data/unified/raw/stock/basic")
    candidates = sorted(stock_basic_dir.glob("stock_basic_*.csv"), reverse=True)
    if candidates:
        try:
            import pandas as pd

            df = pd.read_csv(candidates[0])
            if "symbol" in df.columns:
                symbols_any = df["symbol"].tolist()
                if isinstance(symbols_any, list) and all(isinstance(item, str) for item in symbols_any):
                    return symbols_any
            record_fallback("symbol_universe_stock_basic_invalid")
        except (ImportError, OSError, csv.Error, TypeError, ValueError, AttributeError):
            record_fallback("symbol_universe_stock_basic_exception")

    try:
        keys = service.metadata_manager.get_all_keys(DataType.STOCK)
        if keys:
            return [k for k in keys if isinstance(k, str)]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        record_fallback("symbol_universe_unified_metadata_exception")

    count = record_fallback("symbol_universe_missing_failfast")
    logger.error(
        "symbol universe unavailable for %s; failing this data_type (count=%d). "
        "Provide trad_data/unified/raw/stock/basic/stock_basic_*.csv or metadata symbol_index. "
        "If unified metadata SSOT is missing, consider running: "
        "python tools/diagnostics/backfill_unified_metadata_ssot.py --sample-n 50.",
        current_type.value,
        count,
    )
    return None


def add_months(dt: datetime, months: int) -> datetime:
    year = dt.year + (dt.month - 1 + months) // 12
    month = (dt.month - 1 + months) % 12 + 1
    last_day = _calendar.monthrange(year, month)[1]
    day = min(dt.day, last_day)
    return dt.replace(year=year, month=month, day=day)


def write_trading_calendar_csv(file_path: str, trading_days: list[str]) -> None:
    if not trading_days:
        raise ValueError("trading_days is empty")

    normalized: list[str] = []
    for d in trading_days:
        s = str(d).strip()
        if not s:
            continue
        normalized.append(datetime.strptime(s, "%Y-%m-%d").strftime("%Y%m%d"))
    normalized = sorted(set(normalized))
    if not normalized:
        raise ValueError("no valid trading days after normalization")

    p = Path(file_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f)
        w.writerow(["cal_date", "is_open"])
        for d in normalized:
            w.writerow([d, "1"])
    tmp.replace(p)


def derive_trading_days_from_local_index_daily(
    start_date: str,
    end_date: str,
) -> list[str]:
    start_ymd = start_date.replace("-", "")
    end_ymd = end_date.replace("-", "")
    dataset_dir = Path("trad_data") / "unified" / "raw" / "index" / "daily"
    if not dataset_dir.exists():
        return []

    dates: list[str] = []
    pat = re.compile(r"^(\d{8})_index_daily\.csv$")
    for f in dataset_dir.glob("*.csv"):
        m = pat.match(f.name)
        if not m:
            continue
        dates.append(m.group(1))

    if not dates:
        return []

    dates = sorted(set(dates))
    min_local, max_local = dates[0], dates[-1]
    start_eff = max(start_ymd, min_local)
    end_eff = min(end_ymd, max_local)
    if start_eff > end_eff:
        return []

    window = [d for d in dates if start_eff <= d <= end_eff]
    return [datetime.strptime(d, "%Y%m%d").strftime("%Y-%m-%d") for d in window]
