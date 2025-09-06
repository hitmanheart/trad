import random
import threading
import time

from datetime import datetime, timedelta

import pandas as pd
import tushare as ts

from core.logging.log_config import get_logger
from trad_data.data_interface import StandardDataFormat
from trad_data.data_mapper import DataSourceMapper
from trad_data.loader.loader_interface import DataInterface

from .tushare_config import TushareConfig

logger = get_logger(__name__)

# 模块级全局变量，用于所有TushareLoader实例共享
_GLOBAL_RATE_LOCK = threading.Lock()
_GLOBAL_CALL_COUNT = 0
_LAST_CALL_TIME = time.time()
_GLOBAL_CALL_INTERVAL = 60 / 480  # 480 calls per minute


class TushareLoader(DataInterface):
    """
    Tushare数据源加载器，用于获取股票、指数等金融数据。
    """

    def __init__(self, cfg: TushareConfig):
        """
        初始化TushareLoader。

        Args:
            cfg (TushareConfig): Tushare的特定配置。
        """
        super().__init__(cfg)
        self.token = cfg.token
        if not self.token:
            raise ValueError("Tushare token is not configured.")

        self.pro = ts.pro_api(self.token)
        self.mapper = DataSourceMapper()

        # 实例级配置（用于重试策略）
        self.rate_limit_retry_count = 3  # 最大重试次数
        self.base_retry_delay = 20  # 基础重试延迟（秒）
        self.max_retry_delay = 120  # 最大重试延迟（秒）

        logger.info(
            f"TushareLoader initialized with global {1/_GLOBAL_CALL_INTERVAL:.1f} calls/minute limit "
            f"and exponential backoff retry (base={self.base_retry_delay}s, max={self.max_retry_delay}s)"
        )

    @property
    def rate_limit_retry_delay(self) -> float:
        """向后兼容性：返回基础重试延迟，实际使用指数退避策略"""
        return self.base_retry_delay

    @property
    def call_interval(self) -> float:
        """向后兼容性：返回全局限频的调用间隔（秒）。所有实例共享该值。"""
        return _GLOBAL_CALL_INTERVAL

    def _wait_rate_limit(self):
        """全局共享限频控制 - 所有TushareLoader实例使用同一份限频状态"""
        global _GLOBAL_CALL_COUNT, _LAST_CALL_TIME
        with _GLOBAL_RATE_LOCK:
            current_time = time.time()
            if current_time - _LAST_CALL_TIME >= 60:
                _LAST_CALL_TIME = current_time
                _GLOBAL_CALL_COUNT = 0
                logger.debug("Tushare API call count reset.")

            if _GLOBAL_CALL_COUNT >= 480:
                wait_time = 60 - (current_time - _LAST_CALL_TIME)
                logger.warning(f"Tushare API rate limit reached. Waiting for {wait_time:.2f} seconds.")
                if wait_time > 0:
                    time.sleep(wait_time)
                # Reset after waiting
                _LAST_CALL_TIME = time.time()
                _GLOBAL_CALL_COUNT = 0

            _GLOBAL_CALL_COUNT += 1
            logger.debug(f"Tushare API calls in last minute: {_GLOBAL_CALL_COUNT}")

    def _handle_rate_limit_error(self, attempt: int, max_attempts: int, error_msg: str) -> bool:
        """
        处理频率限制错误 - 使用指数退避 + 随机抖动策略

        Args:
            attempt: 当前重试次数 (0-based)
            max_attempts: 最大重试次数
            error_msg: 错误信息

        Returns:
            bool: 是否应该继续重试
        """
        if "每分钟最多访问" in str(error_msg) or "429" in str(error_msg):
            if attempt < max_attempts:
                exponential_delay = self.base_retry_delay * (2**attempt)
                jitter = random.uniform(0, 5)  # noqa: S311
                total_delay = min(exponential_delay + jitter, self.max_retry_delay)
                logger.warning(
                    f"Rate limit error. Retrying in {total_delay:.1f}s... "
                    f"(Attempt {attempt + 1}/{max_attempts}, Base Delay: {exponential_delay:.1f}s, "
                    f"Jitter: {jitter:.1f}s)"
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

    def load_stock_daily(self, stock_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        """
        从Tushare获取A股日线行情数据。
        当请求的数据范围无数据时，自动尝试获取最近30天的数据。
        """
        ts_code = self._to_ts_symbol(stock_code)
        max_attempts = self.rate_limit_retry_count

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching daily stock data for {ts_code} from Tushare... (Attempt {attempt + 1}/{max_attempts})"
                )
                logger.debug(f"Requesting data range: {start_date} to {end_date}")
                self._wait_rate_limit()
                df = self.pro.daily(ts_code=ts_code, start_date=start_date, end_date=end_date)

                if df.empty:
                    logger.warning(
                        f"No daily stock data returned from Tushare for {ts_code} in range {start_date}-{end_date}."
                    )
                    # 尝试获取最近30天的数据
                    logger.info("Attempting to fetch recent data to check availability.")
                    recent_start = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
                    recent_end = datetime.now().strftime("%Y%m%d")
                    self._wait_rate_limit()
                    recent_df = self.pro.daily(ts_code=ts_code, start_date=recent_start, end_date=recent_end)
                    if not recent_df.empty:
                        logger.info(f"Found recent data for {ts_code}, but original range was empty.")
                    else:
                        logger.warning(f"No recent data available for {ts_code} either.")
                    return None  # 返回None因为指定日期范围没有数据

                df = self.mapper.map_general_fields(df, "tushare")
                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(f"Successfully fetched {len(df)} rows of daily stock data for {ts_code} from Tushare.")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(f"Failed to fetch daily stock data for {ts_code} from Tushare: {e}")
                    break
        return None

    def load_stock_minute(
        self, stock_code: str, start_date: str, end_date: str, freq: str = "1min", **kwargs
    ) -> pd.DataFrame | None:
        """
        从Tushare获取A股分钟级行情数据。
        """
        ts_code = self._to_ts_symbol(stock_code)
        max_attempts = self.rate_limit_retry_count

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching {freq} stock data for {ts_code} from Tushare... (Attempt {attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = ts.pro_bar(ts_code=ts_code, start_date=start_date, end_date=end_date, freq=freq)

                if df.empty:
                    logger.warning(f"No {freq} stock data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_general_fields(df, "tushare")
                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code} minute data")
                    return pd.DataFrame()

                logger.info(f"Successfully fetched {len(df)} rows of {freq} stock data for {ts_code} from Tushare.")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(f"Failed to fetch {freq} stock data for {ts_code} from Tushare: {e}")
                    break
        return None

    def load_index_daily(self, index_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        """
        从Tushare获取指数日线行情数据。
        """
        ts_code = self._to_ts_symbol(index_code)
        max_attempts = self.rate_limit_retry_count

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching daily index data for {ts_code} from Tushare... (Attempt {attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = self.pro.index_daily(ts_code=ts_code, start_date=start_date, end_date=end_date)

                if df.empty:
                    logger.warning(f"No daily index data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_index_data(df, "tushare")
                if not StandardDataFormat.validate_standard_schema(df, "index"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(f"Successfully fetched {len(df)} rows of daily index data for {ts_code} from Tushare.")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(f"Failed to fetch daily index data for {ts_code} from Tushare: {e}")
                    break
        return None

    def load_stock_basic(self, exchange: str = "", **kwargs) -> pd.DataFrame:
        """
        从Tushare获取A股股票基本信息列表。

        Args:
            exchange (str): 交易所代码，如SSE上交所、SZSE深交所，默认为空表示所有交易所

        Returns:
            pd.DataFrame: 股票基本信息DataFrame
        """
        max_attempts = self.rate_limit_retry_count
        fields = "ts_code,symbol,name,area,industry,list_date,market,exchange"

        for attempt in range(max_attempts):
            try:
                logger.info(f"Fetching A-share stock basic info from Tushare... (Attempt {attempt + 1}/{max_attempts})")
                self._wait_rate_limit()
                df = self.pro.stock_basic(exchange=exchange, list_status="L", fields=fields)

                if df.empty:
                    logger.warning("No stock basic data returned from Tushare")
                    return pd.DataFrame()

                # 转换股票代码格式为标准格式
                df["symbol"] = df["ts_code"].str.replace(r"\.[A-Z]+$", "", regex=True)

                # 重命名列名以符合标准格式
                df = df.rename(
                    columns={
                        "symbol": "symbol",
                        "name": "name",
                        "area": "area",
                        "industry": "industry",
                        "list_date": "list_date",
                        "market": "market",
                        "exchange": "exchange",
                    }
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
