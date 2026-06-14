import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pandas as pd
import tushare as ts

from trad_data.data_interface import StandardDataFormat
from zinfra.config.secret_provider import get_secret_provider
from zinfra.logging.log_config import get_logger

# 导入兼容的数据加载器基类
try:
    from zinfra.base.base_data_loader import BaseDataLoader
except ImportError as e:
    raise ImportError(
        "Missing dependency: zinfra.base.base_data_loader.BaseDataLoader. "
        "This project requires zinfra to be installed and importable.",
    ) from e

from .tushare_config import TushareConfig

logger = get_logger(__name__)

# 模块级全局变量，用于所有TushareLoader实例共享
_GLOBAL_RATE_LOCK = threading.Lock()
_GLOBAL_CALL_COUNT = 0
_LAST_CALL_TIME = time.time()
_GLOBAL_CALL_INTERVAL = 60 / 450  # 450 calls per minute
_GLOBAL_MAX_CALLS_PER_MINUTE = 450
_OFFLINE_NOTICE_SENT = False
_RECOVERABLE_LOCAL_READ_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    OverflowError,
    RuntimeError,
    TypeError,
    ValueError,
)


class UnifiedMapper:
    """trad_data 层的最小字段映射器。

    目标：仅提供 TushareLoader 需要的方法集合，避免依赖 zservices/zcore，防止上层出现反向依赖。
    """

    _TUSHARE_MAPPING = {
        "trade_date": "date",
        "ts_code": "symbol",
        "open": "open",
        "high": "high",
        "low": "low",
        "close": "close",
        "pre_close": "pre_close",
        "change": "change",
        "pct_chg": "pct_chg",
        "vol": "volume",
        "amount": "amount",
        "turnover_rate": "turnover_rate",
        "market_cap": "market_cap",
        "circ_mv": "circ_mv",
    }

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        if source != "tushare":
            raise ValueError(f"Unsupported data source for mapping: {source}")

        mapped = df.rename(columns=self._TUSHARE_MAPPING)
        if "date" in mapped.columns:
            mapped["date"] = pd.to_datetime(mapped["date"], errors="coerce")
        return mapped

    def map_data_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        return self.map_general_fields(df, source)

    def standardize_dataframe(self, df: pd.DataFrame, field_spec) -> pd.DataFrame:
        if df is None or not isinstance(df, pd.DataFrame):
            return pd.DataFrame()

        standardized = df.copy()

        if isinstance(field_spec, dict):
            rename_map = {k: v for k, v in field_spec.items() if k in standardized.columns}
            if rename_map:
                standardized = standardized.rename(columns=rename_map)
        elif isinstance(field_spec, list):
            cols_to_keep = [c for c in field_spec if c in standardized.columns]
            if cols_to_keep:
                standardized = standardized.loc[:, cols_to_keep]
        else:
            raise TypeError(
                "field_spec must be a dict(raw->standard) or a list of standard fields.",
            )

        for date_col in ("date", "trade_date", "datetime", "timestamp"):
            if date_col in standardized.columns:
                standardized[date_col] = pd.to_datetime(standardized[date_col], errors="coerce")

        return standardized


from trad_data.sources.tushare.tushare_loader_heavy_mixin import TushareLoaderHeavyMixin


class TushareLoader(TushareLoaderHeavyMixin, BaseDataLoader):
    """Tushare数据源加载器，用于获取股票、指数等金融数据"""

    def __init__(self, cfg: TushareConfig):
        """初始化TushareLoader
        Args:
            cfg (TushareConfig): Tushare特定配置
        """
        # 调用父类初始化，传递name和config
        super().__init__(name="TushareLoader", config={})
        self.token = str(cfg.token or "").strip() or get_secret_provider().get_optional("TUSHARE_TOKEN", default="")
        self.offline_mode = bool(os.getenv("TS_OFFLINE")) or bool(os.getenv("PYTEST_CURRENT_TEST"))
        if not self.token and not self.offline_mode:
            raise ValueError("Tushare token is not configured.")

        if self.offline_mode:
            global _OFFLINE_NOTICE_SENT
            if not _OFFLINE_NOTICE_SENT:
                if self.token:
                    logger.info("Tushare offline/mock mode enabled (tests)，已有 token，跳过网络请求。")
                else:
                    logger.warning("Tushare token not set; running in offline/mock mode for tests.")
                _OFFLINE_NOTICE_SENT = True
            self.pro = Mock(name="tushare_mock_api")
        else:
            self.pro = ts.pro_api(self.token)
        self.pro_api = self.pro
        self.mapper = UnifiedMapper()

        # 实例级配置（用于重试策略）
        self.rate_limit_retry_count = 3  # 最大重试次数
        self.base_retry_delay = 20  # 基础重试延迟（秒）
        self.max_retry_delay = 120  # 最大重试延迟（秒）

        logger.info(
            "TushareLoader initialized with global %.1f calls/minute limit "
            "and exponential backoff retry (base=%ss, max=%ss)",
            1 / _GLOBAL_CALL_INTERVAL,
            self.base_retry_delay,
            self.max_retry_delay,
        )

    def _load_data(self, source: str | Path, **kwargs: Any) -> pd.DataFrame:
        """加载数据的抽象方法实现（BaseDataLoader要求）

        Args:
            source: 数据源标识（如股票代码）
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame
        """
        symbol = str(source)
        start_date = self._normalize_yyyymmdd(kwargs.get("start_date"))
        end_date = self._normalize_yyyymmdd(kwargs.get("end_date"))

        # 使用_load_from_source实现
        return self._load_from_source(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )

    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """从Tushare数据源加载数据的抽象方法实现

        Args:
            symbol: 股票代码
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame

        """
        data_type = kwargs.get("data_type", "daily")

        if data_type == "daily":
            df = self.load_stock_daily(symbol, start_date, end_date)
            return df if df is not None else pd.DataFrame()
        if data_type == "basic":
            return self.load_stock_basic()
        if data_type == "index_daily":
            df = self.load_index_daily(symbol, start_date, end_date)
            return df if df is not None else pd.DataFrame()
        logger.warning("Unsupported data type: %s", data_type)
        return pd.DataFrame()

    @property
    def rate_limit_retry_delay(self) -> float:
        """向后兼容：返回基础重试延迟，实际使用指数退避策略"""
        return self.base_retry_delay

    @property
    def call_interval(self) -> float:
        """向后兼容：返回全局频率调用间隔（秒）。所有实例共享该值"""
        return _GLOBAL_CALL_INTERVAL

    def _wait_rate_limit(self):
        """全局共享频率控制 - 所有TushareLoader实例使用一个限频状态"""
        global _GLOBAL_CALL_COUNT, _LAST_CALL_TIME
        with _GLOBAL_RATE_LOCK:
            current_time = time.time()
            if current_time - _LAST_CALL_TIME >= 60:
                _LAST_CALL_TIME = current_time
                _GLOBAL_CALL_COUNT = 0
                logger.debug("Tushare API call count reset.")

            if _GLOBAL_CALL_COUNT >= _GLOBAL_MAX_CALLS_PER_MINUTE:
                wait_time = 60 - (current_time - _LAST_CALL_TIME)
                logger.warning(
                    "Tushare API rate limit reached. Waiting for %.2f seconds.",
                    wait_time,
                )
                if wait_time > 0:
                    time.sleep(wait_time)
                # Reset after waiting
                _LAST_CALL_TIME = time.time()
                _GLOBAL_CALL_COUNT = 0

            _GLOBAL_CALL_COUNT += 1
            logger.debug("Tushare API calls in last minute: %s", _GLOBAL_CALL_COUNT)

    def _handle_rate_limit_error(self, attempt: int, max_attempts: int, error_msg: str) -> bool:
        """处理频率限制/超时/连接错误 - 使用指数退避+确定性抖动策略（避免引入随机污染）

        Args:
            attempt: 当前尝试次数 (0-based)
            max_attempts: 最大重试次数
            error_msg: 错误信息

        Returns:
            是否应该继续尝试

        """
        err_lower = str(error_msg).lower()
        retryable_keywords = ("每分钟最多访问", "429", "timed out", "timeout",
                              "connectionerror", "connection reset", "too many requests")
        is_retryable = any(kw in err_lower for kw in retryable_keywords)

        if is_retryable and attempt < max_attempts:
            exponential_delay = self.base_retry_delay * (2**attempt)
            # Deterministic jitter in [0.0, 4.9]s, derived from attempt index.
            # Purpose: spread retries to reduce thundering herd, without random().
            jitter = float((attempt * 137) % 50) / 10.0
            total_delay = min(exponential_delay + jitter, self.max_retry_delay)
            logger.warning(
                "Retryable error detected. Retrying in %.1fs... "
                "(Attempt %s/%s, Base Delay: %.1fs, Jitter: %.1fs)",
                total_delay,
                attempt + 1,
                max_attempts,
                exponential_delay,
                jitter,
            )
            time.sleep(total_delay)
            return True

        logger.error("Reached max retries (%s) or non-retryable error occurred.", max_attempts)
        return False

    @staticmethod
    def _to_ts_symbol(symbol: str) -> str:
        """将标准股票代码转换为Tushare格式"""
        if "." in symbol:
            return symbol
        if symbol.startswith(("000", "001", "002", "003", "300")):
            return f"{symbol}.SZ"
        if symbol.startswith("6"):
            return f"{symbol}.SH"
        return symbol

    @staticmethod
    def _normalize_yyyymmdd(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.strftime("%Y%m%d")
        if isinstance(value, str):
            return value.replace("-", "")
        return None

    def load_stock_daily(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        adjust: str = "qfq",
        **kwargs,
    ) -> pd.DataFrame | None:
        """从Tushare获取A股日线行情数据
        Args:
            symbol (str): 股票代码，6位数字格式，如'000001'
            start_date (str): 开始日期，格式为'YYYYMMDD'
            end_date (str): 结束日期，格式为'YYYYMMDD'
            adjust (str): 复权类型，默认为'qfq'前复权
            **kwargs: 其他参数

        Returns:
            pd.DataFrame | None: 包含以下字段的DataFrame：
                - symbol: 股票代码，统一格式，如'000001'
                - trade_date: 交易日期，格式：'YYYYMMDD'
                - open: 开盘价
                - high: 最高价
                - low: 最低价
                - close: 收盘价
                - vol: 成交量
                - amount: 成交额
        当请求的数据范围无数据时，会自动尝试获取最近30天的数据

        """
        if start_date is None or end_date is None:
            end_date = end_date or datetime.now().strftime("%Y%m%d")
            start_date = start_date or (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")

        start_date = self._normalize_yyyymmdd(start_date) or start_date
        end_date = self._normalize_yyyymmdd(end_date) or end_date

        prefer_local = bool(kwargs.get("prefer_local", True))

        def _standardize_local_daily_df(df_local: pd.DataFrame) -> pd.DataFrame:
            """Standardize local cache to the trad_data contract: `symbol` + `date` (datetime64).

            Local cache files may use raw fields (trade_date/ts_code) or already-standard fields (date/symbol).
            """
            df = df_local.copy()

            if "date" not in df.columns and "trade_date" in df.columns:
                df = df.rename(columns={"trade_date": "date"})

            if "symbol" not in df.columns and "ts_code" in df.columns:
                df = df.rename(columns={"ts_code": "symbol"})

            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"], errors="coerce")

            if "symbol" in df.columns:
                df["symbol"] = df["symbol"].astype(str)

            return df

        # 0) 本地优先：读取 unified/raw 的 per-symbol 文件，避免评估/回测链路隐式下载
        ts_code = self._to_ts_symbol(str(symbol))
        if prefer_local:
            try:
                sym_path = (
                    self._unified_raw_stock_dir()
                    / "stock_daily"
                    / "symbol"
                    / f"{ts_code}_stock_daily.csv"
                )
                if sym_path.exists():
                    df_local = pd.read_csv(sym_path)
                    if not df_local.empty:
                        df_local = _standardize_local_daily_df(df_local)
                        if "date" in df_local.columns:
                            if start_date:
                                sd = pd.to_datetime(str(start_date), errors="coerce")
                                df_local = df_local[df_local["date"] >= sd]
                            if end_date:
                                ed = pd.to_datetime(str(end_date), errors="coerce")
                                df_local = df_local[df_local["date"] <= ed]
                        return df_local
            except RuntimeError:
                # SSOT-only enforcement (legacy detection) must be hard-error.
                raise
            except _RECOVERABLE_LOCAL_READ_EXCEPTIONS:
                pass

            try:
                # Legacy path (forbidden): unified/raw/stock/daily/{SYMBOL}_daily.csv or {SYMBOL}_*_daily.csv.
                # Contract: stock daily SSOT must be {SYMBOL}_stock_daily.csv only.
                legacy_dir = self._unified_raw_stock_dir() / "daily"
                legacy_exact = legacy_dir / f"{ts_code}_daily.csv"
                legacy_wild = []
                try:
                    legacy_wild = sorted(list(legacy_dir.glob(f"{ts_code}_*_daily.csv")), key=lambda p: p.name)
                except _RECOVERABLE_LOCAL_READ_EXCEPTIONS:
                    legacy_wild = []

                legacy_found = []
                if legacy_exact.exists():
                    legacy_found.append(legacy_exact)
                legacy_found.extend([p for p in legacy_wild if p.exists()])

                if legacy_found:
                    raise RuntimeError(
                        "TushareLoader prefer_local SSOT-only: detected legacy stock daily files under unified/raw/stock/daily "
                        f"but SSOT file is missing. symbol={ts_code!r}, legacy_found={[p.name for p in legacy_found[:10]]}. "
                        "请迁移/重命名为 unified/raw/stock/stock_daily/symbol/{SYMBOL}_stock_daily.csv。"
                    )
            except RuntimeError:
                raise
            except _RECOVERABLE_LOCAL_READ_EXCEPTIONS:
                pass

        # 离线模式下禁止网络请求：本地没有则直接返回空
        if getattr(self, "offline_mode", False):
            return pd.DataFrame()

        # 在线回退：调用子模块实现
        from .tushare_loader_stock import load_stock_daily_impl

        return load_stock_daily_impl(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            adjust=adjust,
            pro_api=self.pro,
            rate_limiter=self._wait_rate_limit,
            mapper=self.mapper,
            schema_validator=StandardDataFormat,
            symbol_converter=self._to_ts_symbol,
            rate_limit_retry_count=self.rate_limit_retry_count,
            **kwargs,
        )

    def load_stock_data(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """获取股票数据（别名方法，用于保持接口兼容）
        Args:
            symbol: 股票代码（统一使用symbol参数）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            pd.DataFrame | None: 股票数据DataFrame或None

        """
        return self.load_stock_daily(symbol, start_date, end_date, **kwargs)

    def get_stock_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        **kwargs,
    ) -> pd.DataFrame | None:
        """向后兼容：旧接口期望 `get_stock_data`。

        约束：薄别名，仅做参数归一化与委托，不引入新业务规则。
        """

        def _norm_date(d: str | datetime | None) -> str | None:
            if d is None:
                return None
            if isinstance(d, datetime):
                return d.strftime("%Y%m%d")
            return d

        start_date = _norm_date(start_date)
        end_date = _norm_date(end_date)

        if frequency in ("daily", "day", "d"):
            return self.load_stock_daily(symbol, start_date, end_date, **kwargs)

        if frequency in ("1min", "5min", "15min", "30min", "60min"):
            return self.load_stock_minute(symbol, start_date, end_date, freq=frequency, **kwargs)

        return self.load_stock_data(symbol, start_date, end_date, **kwargs)


    def load_index_daily(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载指数日线数据
        Args:
            symbol: 指数代码，支持格式：000001.SH, 399001.SZ等
            start_date: 开始日期，格式为YYYY-MM-DD
            end_date: 结束日期，格式为YYYY-MM-DD
            **kwargs: 其他参数

        Returns:
            包含symbol字段的DataFrame或None

        """
        return self._load_index_data_impl(symbol, start_date, end_date, **kwargs)

    def load_index_data(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        frequency: str = "daily",
        **kwargs,
    ) -> pd.DataFrame | None:
        """加载指数数据（兼容接口）"""
        if frequency == "daily":
            return self.load_index_daily(symbol, start_date, end_date, **kwargs)
        raise ValueError(f"不支持的频率: {frequency}")

    def get_index_data(
        self,
        symbol: str,
        start_date: str | datetime | None = None,
        end_date: str | datetime | None = None,
        frequency: str = "daily",
        **kwargs,
    ) -> pd.DataFrame | None:
        """向后兼容：旧接口期望 `get_index_data`。"""

        def _norm_date(d: str | datetime | None) -> str | None:
            if d is None:
                return None
            if isinstance(d, datetime):
                return d.strftime("%Y%m%d")
            return d

        start_date = _norm_date(start_date)
        end_date = _norm_date(end_date)
        return self.load_index_data(symbol, start_date, end_date, frequency=frequency, **kwargs)

    def _load_index_data_impl(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        **kwargs,
    ) -> pd.DataFrame | None:
        """从Tushare获取指数日线行情数据"""
        ts_code = self._to_ts_symbol(symbol)
        max_attempts = self.rate_limit_retry_count

        # 转换日期格式 YYYY-MM-DD -> YYYYMMDD
        if start_date is None or end_date is None:
            end_date = end_date or datetime.now().strftime("%Y%m%d")
            start_date = start_date or (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")

        formatted_start_date = str(start_date).replace("-", "") if start_date else None
        formatted_end_date = str(end_date).replace("-", "") if end_date else None

        for attempt in range(max_attempts):
            try:
                logger.info(
                    "Fetching daily index data for %s from Tushare... (Attempt %s/%s)",
                    ts_code,
                    attempt + 1,
                    max_attempts,
                )
                self._wait_rate_limit()
                df = self.pro.index_daily(
                    ts_code=ts_code,
                    start_date=formatted_start_date,
                    end_date=formatted_end_date,
                )

                if df.empty:
                    logger.warning("No daily index data returned from Tushare for %s", ts_code)
                    return None

                df = self.mapper.map_data_fields(df, "tushare")

                # 确保日期升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "index"):
                    logger.warning("TushareLoader: schema validation failed for %s", ts_code)
                    return pd.DataFrame()

                logger.info(
                    "Successfully fetched %s rows of daily index data for %s from Tushare.",
                    len(df),
                    ts_code,
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        "Failed to fetch daily index data for %s from Tushare: %s",
                        ts_code,
                        e,
                    )
                    break
        return None

    def load_stock_basic(self, exchange: str = "", **kwargs) -> pd.DataFrame:
        """从Tushare获取A股股票基本信息
        Args:
            exchange (str): 交易所代码，如SSE上交所、SZSE深交所，默认为空表示所有交易所

        Returns:
            pd.DataFrame: 股票基本信息DataFrame

        """
        prefer_local = bool(kwargs.get("prefer_local", True))

        # 0) 本地优先（强约束：评估/回测链路禁止隐式下载）
        # - 离线模式：仅允许读取本地落盘；
        # - 在线模式：仍优先复用本地，避免不必要的 API 调用。
        if prefer_local:
            try:
                basic_dir = self._unified_raw_stock_dir() / "basic"
                if basic_dir.exists():
                    candidates = sorted(
                        [
                            p
                            for p in basic_dir.glob("*_stock_basic.csv")
                            if p.is_file() and p.name[:8].isdigit()
                        ],
                        key=lambda p: p.stat().st_mtime,
                        reverse=True,
                    )
                    if candidates:
                        local_df = pd.read_csv(candidates[0], dtype=str)
                        if not local_df.empty:
                            df = local_df.copy()
                            if "ts_code" in df.columns:
                                df["symbol"] = df["ts_code"].astype(str)
                            elif "symbol" in df.columns:
                                df["symbol"] = df["symbol"].astype(str)

                            if "exchange" not in df.columns and "symbol" in df.columns:
                                def _infer_exchange(sym: str) -> str:
                                    s = str(sym or "")
                                    if s.endswith(".SZ"):
                                        return "SZSE"
                                    if s.endswith(".SH"):
                                        return "SSE"
                                    return ""

                                df["exchange"] = df["symbol"].map(_infer_exchange)

                            keep = [
                                c
                                for c in [
                                    "ts_code",
                                    "symbol",
                                    "name",
                                    "area",
                                    "industry",
                                    "list_date",
                                    "market",
                                    "exchange",
                                    "list_status",
                                    "delist_date",
                                    "is_hs",
                                ]
                                if c in df.columns
                            ]
                            if keep and "symbol" in keep:
                                return df.loc[:, keep].copy()
            except _RECOVERABLE_LOCAL_READ_EXCEPTIONS:
                pass

        # 离线模式下禁止网络请求：本地没有则直接返回空
        if getattr(self, "offline_mode", False):
            return pd.DataFrame()

        max_attempts = self.rate_limit_retry_count
        fields = "ts_code,symbol,name,area,industry,list_date,market,exchange,list_status,delist_date,is_hs"

        for attempt in range(max_attempts):
            try:
                logger.info(
                    "Fetching A-share stock basic info from Tushare... (Attempt %s/%s)",
                    attempt + 1,
                    max_attempts,
                )
                parts: list[pd.DataFrame] = []
                for status in ["L", "P", "D"]:
                    self._wait_rate_limit()
                    df_one = self.pro.stock_basic(
                        exchange=exchange,
                        list_status=status,
                        fields=fields,
                    )
                    if isinstance(df_one, pd.DataFrame) and not df_one.empty:
                        parts.append(df_one)

                df = pd.concat(parts, ignore_index=True, copy=False) if parts else pd.DataFrame()

                if df.empty:
                    logger.warning("No stock basic data returned from Tushare")
                    return pd.DataFrame()

                # 使用完整ts_code作为symbol，与load_stock_daily/load_stock_minute保持一致
                df["symbol"] = df["ts_code"]

                # 重命名列以符合标准格式
                df = df.rename(
                    columns={
                        "symbol": "symbol",
                        "name": "name",
                        "area": "area",
                        "industry": "industry",
                        "list_date": "list_date",
                        "market": "market",
                        "exchange": "exchange",
                        "list_status": "list_status",
                        "delist_date": "delist_date",
                        "is_hs": "is_hs",
                    },
                )

                # 只保留需要的列
                keep_cols = [
                    "ts_code",
                    "symbol",
                    "name",
                    "area",
                    "industry",
                    "list_date",
                    "market",
                    "exchange",
                    "list_status",
                    "delist_date",
                    "is_hs",
                ]
                df = df[[c for c in keep_cols if c in df.columns]]

                # 去重：同一 ts_code 可能在不同 list_status 结果中重复出现时，优先保留 L > P > D
                if "symbol" in df.columns and "list_status" in df.columns:
                    rank = {"L": 0, "P": 1, "D": 2}
                    df["_status_rank"] = (
                        df["list_status"].astype(str).str.upper().map(rank).fillna(9)
                    )
                    df = (
                        df.sort_values(["symbol", "_status_rank"])
                        .drop_duplicates(subset=["symbol"], keep="first")
                        .drop(columns=["_status_rank"])
                    )

                logger.info("Successfully fetched %s stocks basic info from Tushare", len(df))
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error("Failed to fetch stock basic data from Tushare: %s", e)
                    break
        return pd.DataFrame()

    def get_stock_basic(self, **kwargs) -> pd.DataFrame:
        """获取股票基本信息（别名方法，用于保持接口兼容）
        Args:
            **kwargs: 传递给load_stock_basic的参数
        Returns:
            pd.DataFrame: 股票基本信息DataFrame
        """
        return self.load_stock_basic(**kwargs)




    def get_daily_basic_data(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        save_to_file: bool = True,
    ) -> pd.DataFrame | None:
        """便捷方法用于获取股票基本面数据(daily_basic)

        Args:
            symbols: 股票代码列表
            start_date: 开始日期(YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)
            save_to_file: 是否保存到文件，默认True

        Returns:
            pd.DataFrame | None: 基本数据DataFrame或None

        Example:
            >>> loader = TushareLoader(cfg)
            >>> data = loader.get_daily_basic_data(['000001.SZ'], '20241201', '20241205')
            >>> print(data[['symbol', 'date', 'total_shares', 'float_shares']].head())

        """
        return self.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=["daily_basic"],
            save_to_file=save_to_file,
        ).get("daily_basic")

    def _unified_raw_stock_dir(self) -> Path:
        # .../trad_data/sources/tushare/tushare_loader.py -> parents[2] == trad_data
        return Path(__file__).resolve().parents[2] / "unified" / "raw" / "stock"

    def _pick_latest_daily_csv(self, *, dataset_dir: Path, suffix: str) -> Path | None:
        try:
            candidates = sorted(dataset_dir.glob(f"*_{suffix}.csv"))
        except _RECOVERABLE_LOCAL_READ_EXCEPTIONS:
            return None
        if not candidates:
            return None
        return candidates[-1]

    @staticmethod
    def _normalize_symbol_set(symbols: list[str]) -> tuple[set[str], set[str]]:
        full = {str(s) for s in symbols if s is not None and str(s)}
        base = {str(s).split(".")[0].zfill(6) for s in symbols if s is not None and str(s)}
        return full, base

    @staticmethod
    def _filter_by_symbols(df: pd.DataFrame, symbols: list[str]) -> pd.DataFrame:
        if df.empty or not symbols:
            return df
        if "symbol" not in df.columns:
            return df

        allowed_full, allowed_base = TushareLoader._normalize_symbol_set(symbols)
        sym = df["symbol"].astype(str)
        base = sym.str.split(".").str[0].str.zfill(6)
        return df[sym.isin(allowed_full) | base.isin(allowed_base)]

    @staticmethod
    def _safe_float(value: Any) -> float | None:
        try:
            if value is None:
                return None
            return float(value)
        except (OverflowError, TypeError, ValueError):
            return None

    def get_market_cap(self, symbols: list, source: str | None = None, **kwargs: Any) -> Any:
        """用于 StockPoolManager 的最小接口：返回包含 symbol + circ_mv(万元) 的 DataFrame。

        说明：优先读取本地落盘的 share_capital（日频）数据；仅在本地不可用时才尝试走 API 路径。
        """
        _ = source
        _ = kwargs
        if not symbols:
            return pd.DataFrame(columns=["symbol", "circ_mv"])

        # 1) 优先：本地 share_capital 日频聚合文件（全市场/大批量更快）
        try:
            dataset_dir = self._unified_raw_stock_dir() / "share_capital" / "daily"
            latest = self._pick_latest_daily_csv(dataset_dir=dataset_dir, suffix="share_capital")
            if latest is not None and latest.exists():
                df = pd.read_csv(latest)
                if not df.empty:
                    df = self._filter_by_symbols(df, [str(s) for s in symbols])
                    if not df.empty:
                        if "float_market_value" in df.columns and "circ_mv" not in df.columns:
                            df = df.rename(columns={"float_market_value": "circ_mv"})
                        if "circ_mv" in df.columns:
                            out = df.loc[:, ["symbol", "circ_mv"]].copy()
                            out["circ_mv"] = pd.to_numeric(out["circ_mv"], errors="coerce")
                            return out.dropna(subset=["symbol", "circ_mv"])
        except _RECOVERABLE_LOCAL_READ_EXCEPTIONS as exc:
            logger.debug("get_market_cap: failed local share_capital daily fast path: %s", exc)

        # 2) 回退：API 路径（可能较慢；在离线/测试环境中直接返回空）
        if getattr(self, "offline_mode", False):
            return pd.DataFrame(columns=["symbol", "circ_mv"])

        try:
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = end_date
            daily_basic = self.get_daily_basic_data(
                symbols=[str(s) for s in symbols],
                start_date=start_date,
                end_date=end_date,
                save_to_file=False,
            )
            if daily_basic is None or daily_basic.empty:
                return pd.DataFrame(columns=["symbol", "circ_mv"])
            df = daily_basic.copy()
            if "float_market_value" in df.columns and "circ_mv" not in df.columns:
                df = df.rename(columns={"float_market_value": "circ_mv"})
            if "circ_mv" not in df.columns:
                return pd.DataFrame(columns=["symbol", "circ_mv"])
            out = df.loc[:, ["symbol", "circ_mv"]].copy()
            out["circ_mv"] = pd.to_numeric(out["circ_mv"], errors="coerce")
            return out.dropna(subset=["symbol", "circ_mv"])
        except Exception as exc:
            logger.warning("get_market_cap fallback failed: %s", exc)
            return pd.DataFrame(columns=["symbol", "circ_mv"])

    def get_latest_prices(self, symbols: list, source: str | None = None, **kwargs: Any) -> Any:
        """用于 StockPoolManager 的最小接口：返回包含 symbol + close 的 DataFrame。

        说明：优先读取本地落盘的 stock_daily（日频）数据；仅在本地不可用时才尝试走 API 路径。
        """
        _ = source
        _ = kwargs
        if not symbols:
            return pd.DataFrame(columns=["symbol", "close"])

        # 1) 优先：本地 stock_daily 日频聚合文件（全市场/大批量更快）
        try:
            dataset_dir = self._unified_raw_stock_dir() / "stock_daily" / "daily"
            latest = self._pick_latest_daily_csv(dataset_dir=dataset_dir, suffix="stock_daily")
            if latest is not None and latest.exists():
                df = pd.read_csv(latest)
                if not df.empty:
                    df = self._filter_by_symbols(df, [str(s) for s in symbols])
                    if not df.empty and "close" in df.columns and "symbol" in df.columns:
                        out = df.loc[:, ["symbol", "close"]].copy()
                        out["close"] = pd.to_numeric(out["close"], errors="coerce")
                        return out.dropna(subset=["symbol", "close"])
        except _RECOVERABLE_LOCAL_READ_EXCEPTIONS as exc:
            logger.debug("get_latest_prices: failed local stock_daily daily fast path: %s", exc)

        # 2) 回退：逐个 symbol 读取（会较慢）
        rows: list[dict[str, Any]] = []
        for s in [str(x) for x in symbols]:
            try:
                df = self.get_daily_data(s, start_date=None, end_date=None)
                if df is None or df.empty:
                    continue
                if "close" not in df.columns:
                    continue
                last = df.tail(1).iloc[0]
                rows.append({"symbol": s, "close": self._safe_float(last.get("close"))})
            except _RECOVERABLE_LOCAL_READ_EXCEPTIONS:
                continue
        if not rows:
            return pd.DataFrame(columns=["symbol", "close"])
        return pd.DataFrame(rows).dropna(subset=["symbol", "close"])

    def get_daily_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """用于 StockPoolManager 的最小接口：返回包含 amount 等列的日线数据 DataFrame。

        说明：优先读取本地落盘的 per-symbol stock_daily 文件；仅在本地不可用时才回退到 load_stock_data。
        """
        _ = kwargs
        sym = str(symbol)
        try:
            sym_path = self._unified_raw_stock_dir() / "stock_daily" / "symbol" / f"{sym}_stock_daily.csv"
            if sym_path.exists():
                df = pd.read_csv(sym_path)
                if df.empty:
                    return pd.DataFrame()

                # 统一日期过滤口径：start_date/end_date 允许 YYYYMMDD 或 YYYY-MM-DD
                if "trade_date" in df.columns:
                    td = pd.to_datetime(df["trade_date"].astype(str), errors="coerce")
                    df = df.assign(trade_date=td)
                    if start_date:
                        sd = pd.to_datetime(str(start_date), errors="coerce")
                        df = df[df["trade_date"] >= sd]
                    if end_date:
                        ed = pd.to_datetime(str(end_date), errors="coerce")
                        df = df[df["trade_date"] <= ed]
                if "amount" in df.columns:
                    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
                if "close" in df.columns:
                    df["close"] = pd.to_numeric(df["close"], errors="coerce")
                return df.dropna(subset=["symbol"]) if "symbol" in df.columns else df
        except _RECOVERABLE_LOCAL_READ_EXCEPTIONS as exc:
            logger.debug("get_daily_data: local per-symbol fast path failed: %s", exc)

        try:
            df = self.load_stock_data(
                symbol=sym,
                start_date=start_date,
                end_date=end_date,
                with_indicators=False,
            )
            if df is None or not isinstance(df, pd.DataFrame) or df.empty:
                return pd.DataFrame()
            return df
        except Exception as exc:
            logger.warning("get_daily_data fallback failed for %s: %s", sym, exc)
            return pd.DataFrame()

    def get_share_float_data(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
        save_to_file: bool = True,
    ) -> pd.DataFrame | None:
        """便捷方法用于获取限售股解禁数据(share_float)
        注意此接口为T0000级别权限

        Args:
            symbols: 股票代码列表
            start_date: 开始日期(YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)
            save_to_file: 是否保存到文件，默认True

        Returns:
            pd.DataFrame | None: 限售股解禁数据DataFrame或None

        Example:
            >>> loader = TushareLoader(cfg)
            >>> data = loader.get_share_float_data(['000001.SZ'], '20241201', '20241205')
            >>> print(data[['symbol', 'date', 'float_date', 'float_share']].head())

        """
        return self.get_share_capital_data(
            symbols=symbols,
            start_date=start_date,
            end_date=end_date,
            data_types=["share_float"],
            save_to_file=save_to_file,
        ).get("share_float")

    def get_dragon_tiger_list(self, trade_date: str) -> pd.DataFrame:
        """获取龙虎榜数据

        Args:
            trade_date (str): 交易日期，格式为YYYYMMDD

        Returns:
            pd.DataFrame: 龙虎榜数据DataFrame，包含以下字段：
                - trade_date: 交易日期
                - ts_code: 股票代码
                - name: 股票名称
                - close: 收盘价
                - pct_chg: 涨跌幅
                - turnover_rate: 换手率
                - amount: 总成交额
                - l_sell: 龙虎榜卖出额
                - l_buy: 龙虎榜买入额
                - l_amount: 龙虎榜成交额
                - net_amount: 龙虎榜净买入额
                - net_rate: 净买入额占总成交额比
                - amount_rate: 龙虎榜成交额占总成交额比
                - float_values: 流通市值
                - reason: 上榜原因

        """
        max_attempts = self.rate_limit_retry_count

        for attempt in range(max_attempts):
            try:
                self._wait_rate_limit()

                # 调用Tushare API获取龙虎榜数据
                df = self.pro.top_list(trade_date=trade_date)

                if df is not None and not df.empty:
                    # 数据格式标准化
                    df = self.mapper.standardize_dataframe(df, StandardDataFormat.DRAGON_TIGER_LIST)
                    logger.info("成功获取龙虎榜数据: %s, 共%s条记录", trade_date, len(df))
                    return df
                logger.warning("龙虎榜数据为空: %s", trade_date)
                return pd.DataFrame()

            except Exception as e:
                if attempt < max_attempts - 1:
                    delay = min(self.base_retry_delay * (2**attempt), self.max_retry_delay)
                    logger.warning(
                        "获取龙虎榜数据失败 (尝试 %s/%s): %s, %s秒后重试",
                        attempt + 1,
                        max_attempts,
                        e,
                        delay,
                    )
                    time.sleep(delay)
                else:
                    logger.error("获取龙虎榜数据最终失败: %s", e)
                    break

        return pd.DataFrame()

    def get_enhanced_money_flow(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """获取增强资金流数据

        Args:
            symbol (str): 股票代码，如'000001.SZ'
            start_date (str): 开始日期，格式为YYYYMMDD
            end_date (str): 结束日期，格式为YYYYMMDD

        Returns:
            pd.DataFrame: 增强资金流数据DataFrame，包含以下字段：
                - trade_date: 交易日期
                - ts_code: 股票代码
                - buy_sm_amount: 小单买入金额(万元)
                - sell_sm_amount: 小单卖出金额(万元)
                - buy_md_amount: 中单买入金额(万元)
                - sell_md_amount: 中单卖出金额(万元)
                - buy_lg_amount: 大单买入金额(万元)
                - sell_lg_amount: 大单卖出金额(万元)
                - buy_elg_amount: 超大单买入金额(万元)
                - sell_elg_amount: 超大单卖出金额(万元)
                - net_mf_amount: 净流入金额(万元)
                - net_mf_rate: 净流入率(%)

        """
        max_attempts = self.rate_limit_retry_count

        for attempt in range(max_attempts):
            try:
                self._wait_rate_limit()

                # 调用Tushare API获取资金流向数据
                df = self.pro.moneyflow(ts_code=symbol, start_date=start_date, end_date=end_date)

                if df is not None and not df.empty:
                    # 数据格式标准化
                    df = self.mapper.standardize_dataframe(
                        df,
                        StandardDataFormat.ENHANCED_MONEY_FLOW,
                    )
                    logger.info(
                        "成功获取增强资金流数据: %s (%s-%s), 共%s条记录",
                        symbol,
                        start_date,
                        end_date,
                        len(df),
                    )
                    return df
                logger.warning("增强资金流数据为空: %s (%s-%s)", symbol, start_date, end_date)
                return pd.DataFrame()

            except Exception as e:
                if attempt < max_attempts - 1:
                    delay = min(self.base_retry_delay * (2**attempt), self.max_retry_delay)
                    logger.warning(
                        "获取增强资金流数据失败 (尝试 %s/%s): %s, %s秒后重试",
                        attempt + 1,
                        max_attempts,
                        e,
                        delay,
                    )
                    time.sleep(delay)
                else:
                    logger.error("获取增强资金流数据最终失败: %s", e)
                    break

        return pd.DataFrame()
