import os
import random
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pandas as pd
import tushare as ts

from trad_data.data_interface import StandardDataFormat
from zinfra.logging.log_config import get_logger

# 导入兼容的数据加载器基类
try:
    from zinfra.base.base_data_loader import BaseDataLoader
except ImportError as e:
    raise ImportError(
        "Missing dependency: zinfra.base.base_data_loader.BaseDataLoader. "
        "This project requires zinfra to be installed and importable.",
    ) from e

from .fund_data_processors import FundDataProcessorFactory, RateLimiter
from .tushare_config import TushareConfig

logger = get_logger(__name__)

# 模块级全局变量，用于所有TushareLoader实例共享
_GLOBAL_RATE_LOCK = threading.Lock()
_GLOBAL_CALL_COUNT = 0
_LAST_CALL_TIME = time.time()
_GLOBAL_CALL_INTERVAL = 60 / 480  # 480 calls per minute
_OFFLINE_NOTICE_SENT = False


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


class TushareLoader(BaseDataLoader):
    """Tushare数据源加载器，用于获取股票、指数等金融数据"""

    def __init__(self, cfg: TushareConfig):
        """初始化TushareLoader
        Args:
            cfg (TushareConfig): Tushare特定配置
        """
        # 调用父类初始化，传递name和config
        super().__init__(name="TushareLoader", config={})
        self.token = cfg.token or os.getenv("TUSHARE_TOKEN", "")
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
            f"TushareLoader initialized with global "
            f"{1 / _GLOBAL_CALL_INTERVAL:.1f} calls/minute limit "
            f"and exponential backoff retry "
            f"(base={self.base_retry_delay}s, max={self.max_retry_delay}s)",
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
        logger.warning(f"Unsupported data type: {data_type}")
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

            if _GLOBAL_CALL_COUNT >= 480:
                wait_time = 60 - (current_time - _LAST_CALL_TIME)
                logger.warning(
                    f"Tushare API rate limit reached. Waiting for {wait_time:.2f} seconds.",
                )
                if wait_time > 0:
                    time.sleep(wait_time)
                # Reset after waiting
                _LAST_CALL_TIME = time.time()
                _GLOBAL_CALL_COUNT = 0

            _GLOBAL_CALL_COUNT += 1
            logger.debug(f"Tushare API calls in last minute: {_GLOBAL_CALL_COUNT}")

    def _handle_rate_limit_error(self, attempt: int, max_attempts: int, error_msg: str) -> bool:
        """处理频率限制错误 - 使用指数退避+随机抖动策略

        Args:
            attempt: 当前尝试次数 (0-based)
            max_attempts: 最大重试次数
            error_msg: 错误信息

        Returns:
            是否应该继续尝试

        """
        if "每分钟最多访问" in str(error_msg) or "429" in str(error_msg):
            if attempt < max_attempts:
                exponential_delay = self.base_retry_delay * (2**attempt)
                jitter = random.uniform(0, 5)  # noqa: S311
                total_delay = min(exponential_delay + jitter, self.max_retry_delay)
                logger.warning(
                    f"Rate limit error. Retrying in {total_delay:.1f}s... "
                    f"(Attempt {attempt + 1}/{max_attempts}, Base Delay: {exponential_delay:.1f}s, "
                    f"Jitter: {jitter:.1f}s)",
                )
                time.sleep(total_delay)
                return True

        logger.error(f"Reached max retries ({max_attempts}) or non-rate-limit error occurred.")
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
        # 主脚本模式：调用子模块实现
        from .tushare_loader_stock import load_stock_daily_impl

        if start_date is None or end_date is None:
            end_date = end_date or datetime.now().strftime("%Y%m%d")
            start_date = start_date or (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")

        start_date = self._normalize_yyyymmdd(start_date) or start_date
        end_date = self._normalize_yyyymmdd(end_date) or end_date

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

    def load_stock_minute(
        self,
        symbol: str,
        start_date: str | None,
        end_date: str | None,
        freq: str = "1min",
        **kwargs,
    ) -> pd.DataFrame | None:
        """从Tushare获取A股分钟行情数据"""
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
                    f"Fetching {freq} stock data for {ts_code} "
                    f"from Tushare... (Attempt {attempt + 1}/{max_attempts})",
                )
                self._wait_rate_limit()
                df = ts.pro_bar(
                    ts_code=ts_code,
                    start_date=formatted_start_date,
                    end_date=formatted_end_date,
                    freq=freq,
                )

                if df.empty:
                    logger.warning(f"No {freq} stock data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_general_fields(df, "tushare")

                # 确保日期升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(
                        f"TushareLoader: schema validation failed for {ts_code} minute data",
                    )
                    return pd.DataFrame()

                logger.info(
                    f"Successfully fetched {len(df)} rows of {freq} stock "
                    f"data for {ts_code} from Tushare.",
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        f"Failed to fetch {freq} stock data for {ts_code} from Tushare: {e}",
                    )
                    break
        return None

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
                    f"Fetching daily index data for {ts_code} "
                    f"from Tushare... (Attempt {attempt + 1}/{max_attempts})",
                )
                self._wait_rate_limit()
                df = self.pro.index_daily(
                    ts_code=ts_code,
                    start_date=formatted_start_date,
                    end_date=formatted_end_date,
                )

                if df.empty:
                    logger.warning(f"No daily index data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_data_fields(df, "tushare")

                # 确保日期升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "index"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(
                    f"Successfully fetched {len(df)} rows of daily index "
                    f"data for {ts_code} from Tushare.",
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        f"Failed to fetch daily index data for {ts_code} from Tushare: {e}",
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
        max_attempts = self.rate_limit_retry_count
        fields = "ts_code,symbol,name,area,industry,list_date,market,exchange"

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching A-share stock basic info from Tushare... "
                    f"(Attempt {attempt + 1}/{max_attempts})",
                )
                self._wait_rate_limit()
                df = self.pro.stock_basic(exchange=exchange, list_status="L", fields=fields)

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
                    },
                )

                # 只保留需要的列
                df = df[["symbol", "name", "area", "industry", "list_date", "market", "exchange"]]

                logger.info(f"Successfully fetched {len(df)} stocks basic info from Tushare")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(f"Failed to fetch stock basic data from Tushare: {e}")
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

    def get_fund_data(
        self,
        start_date: str,
        end_date: str,
        data_types: list[str] | None = None,
        **kwargs: Any,
    ) -> dict[str, pd.DataFrame]:
        """从Tushare获取资金数据，包括融资融券、大宗交易、北向资金等
        重构后使用处理器模式，降低复杂度并提高可维护性

        Args:
            start_date (str): 开始日期，格式为YYYYMMDD
            end_date (str): 结束日期，格式为YYYYMMDD
            data_types (list): 数据类型列表，默认四种基础类型：
                - 'margin': 融资融券数据
                - 'block_trade': 大宗交易数据
                - 'moneyflow': 资金流向数据
                - 'hsgt_flow': 沪深港通资金流向
              兼容支持的扩展类型（按需选择）：
                - 'dragon_tiger_list': 龙虎榜
                - 'enhanced_money_flow': 增强资金流（若数据源不可用将返回空集）
                - 'institutional_flow': 机构资金流（兼容增强资金流）
            **kwargs: 其他参数

        Returns:
            dict: 包含各类资金数据的字典

        """
        if isinstance(data_types, str):
            data_types = [data_types]

        # 设置默认数据类型
        if data_types is None:
            data_types = FundDataProcessorFactory.get_supported_types()

        # 验证数据类型
        supported_types = FundDataProcessorFactory.get_supported_types()
        invalid_types = [dt for dt in data_types if dt not in supported_types]
        if invalid_types:
            logger.warning(f"不支持的数据类型将被忽略: {invalid_types}")
            data_types = [dt for dt in data_types if dt in supported_types]

        if not data_types:
            logger.warning("没有有效的数据类型，返回空结果")
            return {}

        # 创建频率限制器
        rate_limiter = RateLimiter(self._wait_rate_limit)

        # 处理各类数据
        result = {}
        for data_type in data_types:
            try:
                processor = FundDataProcessorFactory.create_processor(
                    data_type,
                    self.pro_api,
                    rate_limiter,
                    self.rate_limit_retry_count,
                )
                result[data_type] = processor.process(start_date, end_date, **kwargs)
            except Exception as e:
                logger.error(f"处理{data_type}数据时发生错误: {e}")
                result[data_type] = pd.DataFrame()

        logger.info(f"资金数据获取完成，共获取{len(result)}种数据类型")
        return result

    def get_share_capital_data(
        self,
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        data_types: list[str] | None = None,
        save_to_file: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """获取股本数据，包含总股本、流通股本、限售股解禁等信息
        Args:
            symbols: 股票代码列表，如果为None则获取全市场数据
            start_date: 开始日期，格式YYYYMMDD
            end_date: 结束日期，格式YYYYMMDD
            data_types: 数据类型列表，支持['daily_basic', 'share_float']
            save_to_file: 是否保存到文件，默认True

        Returns:
            Dict[str, pd.DataFrame]: 包含不同类型股本数据的字典

        """
        if data_types is None:
            data_types = ["daily_basic"]  # 默认获取基础股本数据

        if start_date is None:
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
        if end_date is None:
            end_date = datetime.now().strftime("%Y%m%d")

        result = {}
        max_attempts = self.rate_limit_retry_count

        # 获取每日基本数据（包含股本信息）
        if "daily_basic" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching daily basic data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})",
                    )
                    self._wait_rate_limit()

                    if symbols:
                        # 批量获取特定股票数据
                        all_basic_data = []
                        for symbol in symbols:
                            ts_code = self._to_ts_symbol(symbol)
                            basic_df = self.pro.daily_basic(
                                ts_code=ts_code,
                                start_date=start_date,
                                end_date=end_date,
                            )
                            if not basic_df.empty:
                                all_basic_data.append(basic_df)
                            self._wait_rate_limit()

                        if all_basic_data:
                            basic_df = pd.concat(all_basic_data, ignore_index=True)
                        else:
                            basic_df = pd.DataFrame()
                    else:
                        # 获取全市数据（单日）
                        basic_df = self.pro.daily_basic(trade_date=end_date)

                    if not basic_df.empty:
                        # 标准化列名
                        basic_df = basic_df.rename(
                            columns={
                                "trade_date": "date",
                                "ts_code": "symbol",
                                "total_share": "total_shares",  # 总股本(万股)
                                "float_share": "float_shares",  # 流通股本(万股)
                                "free_share": "free_shares",  # 自由流通股本(万股)
                                "total_mv": "total_market_value",  # 总市值(万元)
                                "circ_mv": "float_market_value",  # 流通市值(万元)
                                "pe": "pe_ratio",  # 市盈率
                                "pb": "pb_ratio",  # 市净率
                                "ps": "ps_ratio",  # 市销率
                                "pcf": "pcf_ratio",  # 市现率
                                "turnover_rate": "turnover_rate",  # 换手率(%)
                                "turnover_rate_f": "turnover_rate_free",  # 自由流通换手率(%)
                                "volume_ratio": "volume_ratio",  # 量比
                            },
                        )
                        result["daily_basic"] = basic_df
                        logger.info(
                            f"Successfully fetched {len(basic_df)} rows "
                            f"of daily basic data from Tushare",
                        )
                    else:
                        result["daily_basic"] = pd.DataFrame()
                        logger.info("Received empty daily basic data from Tushare")
                    break
                except Exception as e:
                    if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                        logger.error(f"Failed to fetch daily basic data from Tushare: {e}")
                        result["daily_basic"] = pd.DataFrame()
                        break

        # 获取限售股解禁数据（T0000级别）
        if "share_float" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching share float data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})",
                    )
                    self._wait_rate_limit()

                    if symbols:
                        # 批量获取特定股票解禁数据
                        all_float_data = []
                        for symbol in symbols:
                            ts_code = self._to_ts_symbol(symbol)
                            float_df = self.pro.share_float(
                                ts_code=ts_code,
                                start_date=start_date,
                                end_date=end_date,
                            )
                            if not float_df.empty:
                                all_float_data.append(float_df)
                            self._wait_rate_limit()

                        if all_float_data:
                            float_df = pd.concat(all_float_data, ignore_index=True)
                        else:
                            float_df = pd.DataFrame()
                    else:
                        # 获取全市解禁数据（日期范围）
                        float_df = self.pro.share_float(start_date=start_date, end_date=end_date)

                    if not float_df.empty:
                        # 标准化列名
                        float_df = float_df.rename(
                            columns={
                                "ann_date": "announce_date",  # 公告日期
                                "float_date": "float_date",  # 解禁日期
                                "ts_code": "symbol",  # 股票代码
                                "float_share": "float_shares",  # 解禁股数(万股)
                                "float_ratio": "float_ratio",  # 解禁股数占总股本比例(%)
                                "holder_name": "holder_name",  # 股东名称
                                "share_type": "share_type",  # 股份类型
                            },
                        )
                        result["share_float"] = float_df
                        logger.info(
                            f"Successfully fetched {len(float_df)} rows "
                            f"of share float data from Tushare",
                        )
                    else:
                        result["share_float"] = pd.DataFrame()
                        logger.info("Received empty share float data from Tushare")
                    break
                except Exception as e:
                    if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                        logger.error(f"Failed to fetch share float data from Tushare: {e}")
                        result["share_float"] = pd.DataFrame()
                        break

        # 保存数据到统一存储路径
        if save_to_file and result:
            self._save_share_capital_data(result, symbols, start_date, end_date)

        logger.info(
            f"Tushare share capital data fetch completed. Retrieved {len(result)} data types.",
        )
        return result

    def _save_share_capital_data(
        self,
        data_dict: dict[str, pd.DataFrame],
        symbols: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> None:
        """保存股本数据到统一存储路径

        Args:
            data_dict: 包含不同类型股本数据的字典
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        """
        try:
            from datetime import datetime

            fundamental_path = (
                Path(__file__).resolve().parents[2] / "unified" / "raw" / "stock" / "fundamental"
            )
            fundamental_path.mkdir(parents=True, exist_ok=True)

            # 生成文件时间戳
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            for data_type, df in data_dict.items():
                if df.empty:
                    continue

                # 将数据类型映射为清晰的文件名标识
                data_type_mapping = {
                    "daily_basic": "share_capital",  # 股本数据
                    "share_float": "float_unlock",  # 限售股解禁数据
                }
                file_data_type = data_type_mapping.get(data_type, data_type)

                # 根据数据类型和股票代码生成文件名
                if symbols and len(symbols) == 1:
                    # 单个股票
                    filename = f"{symbols[0]}_{file_data_type}_{start_date}_{end_date}.csv"
                elif symbols and len(symbols) > 1:
                    # 多个股票
                    filename = (
                        f"multi_stocks_{file_data_type}_{start_date}_{end_date}_{timestamp}.csv"
                    )
                else:
                    # 全市数据
                    filename = f"market_{file_data_type}_{start_date}_{end_date}_{timestamp}.csv"

                file_path = fundamental_path / filename

                # 保存CSV文件
                df.to_csv(file_path, index=False, encoding="utf-8")
                logger.info(f"Saved {data_type} data to {file_path} ({len(df)} rows)")

        except Exception as e:
            logger.error(f"Failed to save share capital data: {e}")
            raise RuntimeError(
                "Failed to save share capital data while save_to_file=True.",
            ) from e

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
                    logger.info(f"成功获取龙虎榜数据: {trade_date}, 共{len(df)}条记录")
                    return df
                logger.warning(f"龙虎榜数据为空: {trade_date}")
                return pd.DataFrame()

            except Exception as e:
                if attempt < max_attempts - 1:
                    delay = min(self.base_retry_delay * (2**attempt), self.max_retry_delay)
                    logger.warning(
                        f"获取龙虎榜数据失败 "
                        f"(尝试 {attempt + 1}/{max_attempts}): {e}, {delay}秒后重试",
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"获取龙虎榜数据最终失败: {e}")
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
                        f"成功获取增强资金流数据: {symbol} "
                        f"({start_date}-{end_date}), 共{len(df)}条记录",
                    )
                    return df
                logger.warning(f"增强资金流数据为空: {symbol} ({start_date}-{end_date})")
                return pd.DataFrame()

            except Exception as e:
                if attempt < max_attempts - 1:
                    delay = min(self.base_retry_delay * (2**attempt), self.max_retry_delay)
                    logger.warning(
                        f"获取增强资金流数据失败 "
                        f"(尝试 {attempt + 1}/{max_attempts}): {e}, {delay}秒后重试",
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"获取增强资金流数据最终失败: {e}")
                    break

        return pd.DataFrame()
