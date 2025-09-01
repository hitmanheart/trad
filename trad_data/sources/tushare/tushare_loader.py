import secrets
import threading
import time

import pandas as pd
import tushare as ts

from config.config_manager import get_config
from core.logging.log_config import get_logger
from trad_data.data_mapper import DataSourceMapper
from trad_data.loader.data_interface import DataInterface
from trad_data.standard_data_format import StandardDataFormat

logger = get_logger(__name__)

# 🔧 全局共享限频控制 - 模块级别，所有TushareLoader实例共享
_GLOBAL_RATE_LOCK = threading.Lock()
_GLOBAL_LAST_CALL_TS = 0.0
_GLOBAL_CALL_INTERVAL = 60 / 490  # 490次/分钟，约0.1224秒/次，预留安全余量
_GLOBAL_CALL_COUNT = 0  # 用于统计每分钟调用次数
_GLOBAL_MINUTE_START = time.time()


class TushareLoader(DataInterface):
    """
    Tushare数据源加载器，用于获取股票、指数等金融数据。
    """

    def __init__(self, cfg=None):
        """
        初始化TushareLoader。

        Args:
            cfg (dict, optional): 配置信息. Defaults to None.
        """
        super().__init__(cfg)
        # 修复配置获取方式，从完整的配置字典中获取tushare_token
        config = get_config()
        self.token = config.get("tushare_token")
        if not self.token:
            # 如果全局配置中没有找到，尝试从tushare子配置中获取
            data_sources_config = config.get("data_sources", {})
            tushare_config = data_sources_config.get("tushare", {})
            self.token = tushare_config.get("token")

        if not self.token:
            raise ValueError("Tushare token is not configured in config.json")
        self.pro = ts.pro_api(self.token)

        # 实例级配置（用于重试策略，但限频使用全局共享）
        self.rate_limit_retry_count = 3  # 最大重试次数
        self.base_retry_delay = 20  # 基础重试延迟（秒）
        self.max_retry_delay = 120  # 最大重试延迟（秒）

        self.mapper = DataSourceMapper()
        logger.info(
            f"TushareLoader initialized with global 480 calls/minute limit and exponential backoff retry (base={self.base_retry_delay}s, max={self.max_retry_delay}s)"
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
        global _GLOBAL_RATE_LOCK, _GLOBAL_LAST_CALL_TS, _GLOBAL_CALL_INTERVAL
        global _GLOBAL_CALL_COUNT, _GLOBAL_MINUTE_START

        with _GLOBAL_RATE_LOCK:
            now = time.time()

            # 统计每分钟调用次数（用于监控）
            if now - _GLOBAL_MINUTE_START >= 60:
                if _GLOBAL_CALL_COUNT > 0:
                    logger.debug(f"过去1分钟Tushare调用次数: {_GLOBAL_CALL_COUNT}")
                _GLOBAL_CALL_COUNT = 0
                _GLOBAL_MINUTE_START = now

            # 限频控制：确保调用间隔不小于全局设定
            if now - _GLOBAL_LAST_CALL_TS < _GLOBAL_CALL_INTERVAL:
                sleep_time = _GLOBAL_CALL_INTERVAL - (now - _GLOBAL_LAST_CALL_TS)
                time.sleep(sleep_time)

            _GLOBAL_LAST_CALL_TS = time.time()
            _GLOBAL_CALL_COUNT += 1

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
                # 指数退避：base_delay * (2 ^ attempt) + 随机抖动
                exponential_delay = min(self.base_retry_delay * (2**attempt), self.max_retry_delay)
                # 添加0-30%的随机抖动，避免多线程同时重试
                jitter = secrets.SystemRandom().uniform(0, exponential_delay * 0.3)
                total_delay = exponential_delay + jitter

                logger.warning(
                    f"频率限制触发，指数退避等待 {total_delay:.1f}秒后重试 "
                    f"(第{attempt + 1}/{max_attempts}次，基础延迟={exponential_delay:.1f}s，抖动={jitter:.1f}s)"
                )
                time.sleep(total_delay)
                return True
            else:
                logger.error(f"达到最大重试次数{max_attempts}次，跳过该股票")
                return False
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
        # 对于指数等其他情况，直接返回
        return symbol

    def load_stock_daily(self, stock_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        """
        从Tushare获取A股日线行情数据。
        """
        ts_code = self._to_ts_symbol(stock_code)
        max_attempts = self.rate_limit_retry_count + 1

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching daily stock data for {ts_code} from Tushare... (尝试{attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = self.pro.daily(ts_code=ts_code, start_date=start_date, end_date=end_date)
                if df.empty:
                    logger.warning(f"No daily stock data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_tushare_fields(df)
                stock_fields = StandardDataFormat.get_stock_fields_mapping()
                df = StandardDataFormat.standardize_data(df, stock_fields)

                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(f"Successfully fetched {len(df)} rows of daily stock data for {ts_code} from Tushare.")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts - 1, str(e)):
                    logger.error(f"Failed to fetch daily stock data for {ts_code} from Tushare: {e}")
                    return None

    def load_stock_minute(
        self, stock_code: str, start_date: str, end_date: str, freq: str = "1min", **kwargs
    ) -> pd.DataFrame | None:
        """
        从Tushare获取A股分钟级行情数据。
        """
        ts_code = self._to_ts_symbol(stock_code)
        max_attempts = self.rate_limit_retry_count + 1

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching {freq} stock data for {ts_code} from Tushare... (尝试{attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = self.pro.stk_mins(ts_code=ts_code, start_date=start_date, end_date=end_date, freq=freq)
                if df.empty:
                    logger.warning(f"No {freq} stock data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_tushare_fields(df)
                stock_fields = StandardDataFormat.get_stock_fields_mapping()
                df = StandardDataFormat.standardize_data(df, stock_fields)

                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code} minute data")
                    return pd.DataFrame()

                logger.info(f"Successfully fetched {len(df)} rows of {freq} stock data for {ts_code} from Tushare.")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts - 1, str(e)):
                    logger.error(f"Failed to fetch {freq} stock data for {ts_code} from Tushare: {e}")
                    return None

    def load_index_daily(self, index_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        """
        从Tushare获取指数日线行情数据。
        """
        ts_code = self._to_ts_symbol(index_code)
        max_attempts = self.rate_limit_retry_count + 1

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching daily index data for {ts_code} from Tushare... (尝试{attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = self.pro.index_daily(ts_code=ts_code, start_date=start_date, end_date=end_date)
                if df.empty:
                    logger.warning(f"No daily index data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_tushare_fields(df)
                index_fields = StandardDataFormat.get_index_fields_mapping()
                df = StandardDataFormat.standardize_data(df, index_fields)

                if not StandardDataFormat.validate_standard_schema(df, "index"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(f"Successfully fetched {len(df)} rows of daily index data for {ts_code} from Tushare.")
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts - 1, str(e)):
                    logger.error(f"Failed to fetch daily index data for {ts_code} from Tushare: {e}")
                    return None

    def load_stock_basic(self, exchange: str = "", list_status: str = "L", fields: str = "") -> pd.DataFrame | None:
        """
        从Tushare获取A股股票基本信息列表。

        Args:
            exchange (str): 交易所代码，如SSE上交所、SZSE深交所，默认为空表示所有交易所
            list_status (str): 上市状态，L上市，D退市，P暂停上市，默认为L
            fields (str): 指定返回字段，默认为空表示返回所有字段

        Returns:
            pd.DataFrame: 股票基本信息DataFrame，包含股票代码、名称、上市日期等
        """
        max_attempts = self.rate_limit_retry_count + 1

        for attempt in range(max_attempts):
            try:
                logger.info(f"Fetching A股股票基本信息列表 from Tushare... (尝试{attempt + 1}/{max_attempts})")
                self._wait_rate_limit()

                # 调用Tushare pro接口获取股票基本信息
                df = self.pro.stock_basic(
                    exchange=exchange,
                    list_status=list_status,
                    fields=fields
                    or "ts_code,symbol,name,area,industry,list_date,fullname,enname,cnspell,market,exchange,curr_type,list_status,delist_date,is_hs",
                )

                if df.empty:
                    logger.warning("No stock basic data returned from Tushare")
                    return pd.DataFrame()

                # 转换股票代码格式为标准格式（去掉交易所后缀）
                df["symbol"] = df["ts_code"].str.replace(r"\.[A-Z]+$", "", regex=True)

                # 重命名列名以符合标准格式
                df = df.rename(
                    columns={
                        "ts_code": "code",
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
                columns_to_keep = ["code", "name", "industry", "area", "list_date", "market", "exchange"]
                df = df[[col for col in columns_to_keep if col in df.columns]]

                logger.info(f"Successfully fetched {len(df)} stocks basic info from Tushare")
                return df

            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts - 1, str(e)):
                    logger.error(f"Failed to fetch stock basic data from Tushare: {e}")
                    return None
