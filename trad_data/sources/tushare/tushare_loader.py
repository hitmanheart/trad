import random
import threading
import time
from datetime import datetime, timedelta

import pandas as pd
import tushare as ts

from core.logging.log_config import get_logger
from core.mapping.unified_mapper import UnifiedMapper
from trad_data.data_interface import StandardDataFormat

# 导入新的基础数据加载器
try:
    from core.base.base_data_loader import BaseDataLoader
except ImportError:
    # 向后兼容：如果新基类不存在，使用原有接口
    from trad_data.loader.loader_interface import DataInterface as BaseDataLoader

from .tushare_config import TushareConfig

logger = get_logger(__name__)

# 模块级全局变量，用于所有TushareLoader实例共享
_GLOBAL_RATE_LOCK = threading.Lock()
_GLOBAL_CALL_COUNT = 0
_LAST_CALL_TIME = time.time()
_GLOBAL_CALL_INTERVAL = 60 / 480  # 480 calls per minute


class TushareLoader(BaseDataLoader):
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
        self.mapper = UnifiedMapper()

        # 实例级配置（用于重试策略）
        self.rate_limit_retry_count = 3  # 最大重试次数
        self.base_retry_delay = 20  # 基础重试延迟（秒）
        self.max_retry_delay = 120  # 最大重试延迟（秒）

        logger.info(
            f"TushareLoader initialized with global "
            f"{1 / _GLOBAL_CALL_INTERVAL:.1f} calls/minute limit "
            f"and exponential backoff retry "
            f"(base={self.base_retry_delay}s, max={self.max_retry_delay}s)"
        )

    def _load_from_source(
        self, symbol: str, start_date: str = None, end_date: str = None, **kwargs
    ) -> pd.DataFrame:
        """
        从Tushare数据源加载数据的抽象方法实现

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
            return self.load_stock_daily(symbol, start_date, end_date)
        elif data_type == "basic":
            return self.load_stock_basic()
        elif data_type == "index_daily":
            return self.load_index_daily(symbol, start_date, end_date)
        else:
            logger.warning(f"Unsupported data type: {data_type}")
            return pd.DataFrame()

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
                logger.warning(
                    f"Tushare API rate limit reached. Waiting for {wait_time:.2f} seconds."
                )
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

    def load_stock_daily(
        self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq", **kwargs
    ) -> pd.DataFrame | None:
        """
        从Tushare获取A股日线行情数据。

        Args:
            symbol (str): 股票代码，6位数字格式，如 '000001'
            start_date (str): 开始日期，格式为 'YYYYMMDD'
            end_date (str): 结束日期，格式为 'YYYYMMDD'
            adjust (str): 复权类型，默认为 'qfq'（前复权）
            **kwargs: 其他参数

        Returns:
            pd.DataFrame | None: 包含以下字段的DataFrame：
                - symbol: 股票代码（统一格式，如 '000001'）
                - trade_date: 交易日期（格式：'YYYYMMDD'）
                - open: 开盘价
                - high: 最高价
                - low: 最低价
                - close: 收盘价
                - vol: 成交量
                - amount: 成交额

        当请求的数据范围无数据时，自动尝试获取最近30天的数据。
        """
        ts_code = self._to_ts_symbol(symbol)
        max_attempts = self.rate_limit_retry_count

        # 转换日期格式：YYYY-MM-DD -> YYYYMMDD
        formatted_start_date = start_date.replace("-", "") if start_date else start_date
        formatted_end_date = end_date.replace("-", "") if end_date else end_date

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching daily stock data for {ts_code} "
                    f"from Tushare... (Attempt {attempt + 1}/{max_attempts})"
                )
                logger.debug(
                    f"Requesting data range: {start_date} to {end_date} "
                    f"(formatted: {formatted_start_date} to {formatted_end_date})"
                )
                self._wait_rate_limit()
                df = self.pro.daily(
                    ts_code=ts_code, start_date=formatted_start_date, end_date=formatted_end_date
                )

                if df.empty:
                    logger.warning(
                        f"No daily stock data returned from Tushare "
                        f"for {ts_code} in range {start_date}-{end_date}."
                    )
                    # 尝试获取最近30天的数据
                    logger.info("Attempting to fetch recent data to check availability.")
                    recent_start = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
                    recent_end = datetime.now().strftime("%Y%m%d")
                    self._wait_rate_limit()
                    recent_df = self.pro.daily(
                        ts_code=ts_code, start_date=recent_start, end_date=recent_end
                    )
                    if not recent_df.empty:
                        logger.info(
                            f"Found recent data for {ts_code}, but original range was empty."
                        )
                    else:
                        logger.warning(f"No recent data available for {ts_code} either.")
                    return None  # 返回None因为指定日期范围没有数据

                df = self.mapper.map_general_fields(df, "tushare")

                # 确保日期按升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(
                    f"Successfully fetched {len(df)} rows of daily stock "
                    f"data for {ts_code} from Tushare."
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        f"Failed to fetch daily stock data for {ts_code} from Tushare: {e}"
                    )
                    break
        return None

    def load_stock_data(
        self, symbol: str, start_date: str, end_date: str, **kwargs
    ) -> pd.DataFrame | None:
        """
        获取股票数据的别名方法，用于保持接口兼容性。

        Args:
            symbol: 股票代码（统一使用symbol参数名）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            pd.DataFrame | None: 股票数据DataFrame或None
        """
        return self.load_stock_daily(symbol, start_date, end_date, **kwargs)

    def load_stock_minute(
        self, symbol: str, start_date: str, end_date: str, freq: str = "1min", **kwargs
    ) -> pd.DataFrame | None:
        """
        从Tushare获取A股分钟级行情数据。
        """
        ts_code = self._to_ts_symbol(symbol)
        max_attempts = self.rate_limit_retry_count

        # 转换日期格式：YYYY-MM-DD -> YYYYMMDD
        formatted_start_date = start_date.replace("-", "") if start_date else start_date
        formatted_end_date = end_date.replace("-", "") if end_date else end_date

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching {freq} stock data for {ts_code} "
                    f"from Tushare... (Attempt {attempt + 1}/{max_attempts})"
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

                # 确保日期按升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "stock"):
                    logger.warning(
                        f"TushareLoader: schema validation failed for {ts_code} minute data"
                    )
                    return pd.DataFrame()

                logger.info(
                    f"Successfully fetched {len(df)} rows of {freq} stock "
                    f"data for {ts_code} from Tushare."
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        f"Failed to fetch {freq} stock data for {ts_code} from Tushare: {e}"
                    )
                    break
        return None

    def load_index_daily(
        self, symbol: str, start_date: str, end_date: str, **kwargs
    ) -> pd.DataFrame | None:
        """
        加载指数日线数据。
        
        Args:
            symbol: 指数代码，支持格式：000001.SH, 399001.SZ 等
            start_date: 开始日期，格式：YYYY-MM-DD
            end_date: 结束日期，格式：YYYY-MM-DD
            **kwargs: 其他参数
            
        Returns:
            包含symbol字段的DataFrame或None
        """
        return self._load_index_data_impl(symbol, start_date, end_date, **kwargs)

    def load_index_data(
        self, symbol: str, start_date: str, end_date: str, frequency: str = "daily", **kwargs
    ) -> pd.DataFrame | None:
        """加载指数数据（兼容接口）"""
        if frequency == "daily":
            return self.load_index_daily(symbol, start_date, end_date, **kwargs)
        else:
            raise ValueError(f"不支持的频率: {frequency}")

    def _load_index_data_impl(
        self, symbol: str, start_date: str, end_date: str, **kwargs
    ) -> pd.DataFrame | None:
        """
        从Tushare获取指数日线行情数据。
        """
        ts_code = self._to_ts_symbol(symbol)
        max_attempts = self.rate_limit_retry_count

        # 转换日期格式：YYYY-MM-DD -> YYYYMMDD
        formatted_start_date = start_date.replace("-", "") if start_date else start_date
        formatted_end_date = end_date.replace("-", "") if end_date else end_date

        for attempt in range(max_attempts):
            try:
                logger.info(
                    f"Fetching daily index data for {ts_code} "
                    f"from Tushare... (Attempt {attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = self.pro.index_daily(
                    ts_code=ts_code, start_date=formatted_start_date, end_date=formatted_end_date
                )

                if df.empty:
                    logger.warning(f"No daily index data returned from Tushare for {ts_code}")
                    return None

                df = self.mapper.map_data_fields(df, "tushare")

                # 确保日期按升序排列以通过schema验证
                if "date" in df.columns:
                    df = df.sort_values("date").reset_index(drop=True)

                if not StandardDataFormat.validate_standard_schema(df, "index"):
                    logger.warning(f"TushareLoader: schema validation failed for {ts_code}")
                    return pd.DataFrame()

                logger.info(
                    f"Successfully fetched {len(df)} rows of daily index "
                    f"data for {ts_code} from Tushare."
                )
                return df
            except Exception as e:
                if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                    logger.error(
                        f"Failed to fetch daily index data for {ts_code} from Tushare: {e}"
                    )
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
                logger.info(
                    f"Fetching A-share stock basic info from Tushare... "
                    f"(Attempt {attempt + 1}/{max_attempts})"
                )
                self._wait_rate_limit()
                df = self.pro.stock_basic(exchange=exchange, list_status="L", fields=fields)

                if df.empty:
                    logger.warning("No stock basic data returned from Tushare")
                    return pd.DataFrame()

                # 使用完整ts_code作为symbol，与load_stock_daily/load_stock_minute保持一致
                df["symbol"] = df["ts_code"]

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

    def get_stock_basic(self, **kwargs) -> pd.DataFrame:
        """
        获取股票基本信息的别名方法，用于保持接口兼容性。

        Args:
            **kwargs: 传递给load_stock_basic的参数

        Returns:
            pd.DataFrame: 股票基本信息DataFrame
        """
        return self.load_stock_basic(**kwargs)

    def get_fund_data(
        self, start_date: str, end_date: str, data_types: list = None, **kwargs
    ) -> dict:
        """
        从Tushare获取资金数据，包括融资融券、大宗交易、北向资金等。

        Args:
            start_date (str): 开始日期，格式为YYYYMMDD
            end_date (str): 结束日期，格式为YYYYMMDD
            data_types (list): 数据类型列表，可选值：
                - 'margin': 融资融券数据
                - 'block_trade': 大宗交易数据
                - 'moneyflow': 资金流向数据
                - 'hsgt_flow': 沪深港通资金流向
            **kwargs: 其他参数

        Returns:
            dict: 包含各类资金数据的字典
        """
        if data_types is None:
            data_types = ["margin", "block_trade", "moneyflow", "hsgt_flow"]

        result = {}
        max_attempts = self.rate_limit_retry_count

        # 获取融资融券数据
        if "margin" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching margin data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})"
                    )
                    self._wait_rate_limit()
                    margin_df = self.pro.margin(start_date=start_date, end_date=end_date)

                    if not margin_df.empty:
                        # 标准化列名
                        margin_df = margin_df.rename(
                            columns={
                                "trade_date": "date",
                                "ts_code": "symbol",
                                "rzye": "margin_balance",  # 融资余额
                                "rqye": "short_balance",  # 融券余额
                                "rzmre": "margin_buy",  # 融资买入额
                                "rqmcl": "short_sell",  # 融券卖出量
                            }
                        )
                        result["margin"] = margin_df
                        logger.info(
                            f"Successfully fetched {len(margin_df)} rows "
                            f"of margin data from Tushare"
                        )
                    else:
                        # 即使是空数据也要设置到结果中
                        result["margin"] = pd.DataFrame(
                            columns=[
                                "date",
                                "symbol",
                                "margin_balance",
                                "short_balance",
                                "margin_buy",
                                "short_sell",
                            ]
                        )
                        logger.info("Received empty margin data from Tushare")
                    break
                except Exception as e:
                    if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                        logger.error(f"Failed to fetch margin data from Tushare: {e}")
                        result["margin"] = pd.DataFrame()
                        break

        # 获取大宗交易数据
        # <mcreference link="https://www.nowcoder.com/discuss/580390905417322496"
        # index="3">3</mcreference>
        if "block_trade" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching block trade data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})"
                    )
                    self._wait_rate_limit()
                    block_df = self.pro.block_trade(start_date=start_date, end_date=end_date)

                    if not block_df.empty:
                        # 标准化列名
                        block_df = block_df.rename(
                            columns={
                                "trade_date": "date",
                                "ts_code": "symbol",
                                "price": "block_price",
                                "vol": "block_volume",
                                "amount": "block_amount",
                            }
                        )
                        result["block_trade"] = block_df
                        logger.info(
                            f"Successfully fetched {len(block_df)} rows "
                            f"of block trade data from Tushare"
                        )
                    break
                except Exception as e:
                    if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                        logger.error(f"Failed to fetch block trade data from Tushare: {e}")
                        result["block_trade"] = pd.DataFrame()
                        break

        # 获取资金流向数据
        # <mcreference link="https://zhuanlan.zhihu.com/p/629474667"
        # index="2">2</mcreference>
        if "moneyflow" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching money flow data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})"
                    )
                    self._wait_rate_limit()
                    flow_df = self.pro.moneyflow(start_date=start_date, end_date=end_date)

                    if not flow_df.empty:
                        # 标准化列名
                        flow_df = flow_df.rename(
                            columns={
                                "trade_date": "date",
                                "ts_code": "symbol",
                                "buy_sm_amount": "small_buy",  # 小单买入金额
                                "sell_sm_amount": "small_sell",  # 小单卖出金额
                                "buy_md_amount": "medium_buy",  # 中单买入金额
                                "sell_md_amount": "medium_sell",  # 中单卖出金额
                                "buy_lg_amount": "large_buy",  # 大单买入金额
                                "sell_lg_amount": "large_sell",  # 大单卖出金额
                                "buy_elg_amount": "xlarge_buy",  # 特大单买入金额
                                "sell_elg_amount": "xlarge_sell",  # 特大单卖出金额
                            }
                        )
                        result["moneyflow"] = flow_df
                        logger.info(
                            f"Successfully fetched {len(flow_df)} rows "
                            f"of money flow data from Tushare"
                        )
                    break
                except Exception as e:
                    if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                        logger.error(f"Failed to fetch money flow data from Tushare: {e}")
                        result["moneyflow"] = pd.DataFrame()
                        break

        # 获取沪深港通资金流向数据
        if "hsgt_flow" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching HSGT flow data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})"
                    )
                    self._wait_rate_limit()
                    hsgt_df = self.pro.hsgt_top10(start_date=start_date, end_date=end_date)

                    if not hsgt_df.empty:
                        # 标准化列名
                        hsgt_df = hsgt_df.rename(
                            columns={
                                "trade_date": "date",
                                "ts_code": "symbol",
                                "buy_amount": "hsgt_buy",
                                "sell_amount": "hsgt_sell",
                                "net_amount": "hsgt_net",
                            }
                        )
                        result["hsgt_flow"] = hsgt_df
                        logger.info(
                            f"Successfully fetched {len(hsgt_df)} rows "
                            f"of HSGT flow data from Tushare"
                        )
                    break
                except Exception as e:
                    if not self._handle_rate_limit_error(attempt, max_attempts, str(e)):
                        logger.error(f"Failed to fetch HSGT flow data from Tushare: {e}")
                        result["hsgt_flow"] = pd.DataFrame()
                        break

        logger.info(f"Tushare fund data fetch completed. Retrieved {len(result)} data types.")
        return result

    def get_share_capital_data(
        self,
        symbols: list = None,
        start_date: str = None,
        end_date: str = None,
        data_types: list = None,
        save_to_file: bool = True,
    ) -> dict[str, pd.DataFrame]:
        """
        获取股本数据，包括总股本、流通股本、限售股解禁等信息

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

        # 获取每日基本面数据（包含股本信息）
        if "daily_basic" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching daily basic data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})"
                    )
                    self._wait_rate_limit()

                    if symbols:
                        # 分批获取指定股票的数据
                        all_basic_data = []
                        for symbol in symbols:
                            ts_code = self._to_ts_symbol(symbol)
                            basic_df = self.pro.daily_basic(
                                ts_code=ts_code, start_date=start_date, end_date=end_date
                            )
                            if not basic_df.empty:
                                all_basic_data.append(basic_df)
                            self._wait_rate_limit()

                        if all_basic_data:
                            basic_df = pd.concat(all_basic_data, ignore_index=True)
                        else:
                            basic_df = pd.DataFrame()
                    else:
                        # 获取全市场数据（按日期）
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
                            }
                        )
                        result["daily_basic"] = basic_df
                        logger.info(
                            f"Successfully fetched {len(basic_df)} rows "
                            f"of daily basic data from Tushare"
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

        # 获取限售股解禁数据（需要3000积分）
        if "share_float" in data_types:
            for attempt in range(max_attempts):
                try:
                    logger.info(
                        f"Fetching share float data from Tushare... "
                        f"(Attempt {attempt + 1}/{max_attempts})"
                    )
                    self._wait_rate_limit()

                    if symbols:
                        # 分批获取指定股票的解禁数据
                        all_float_data = []
                        for symbol in symbols:
                            ts_code = self._to_ts_symbol(symbol)
                            float_df = self.pro.share_float(
                                ts_code=ts_code, start_date=start_date, end_date=end_date
                            )
                            if not float_df.empty:
                                all_float_data.append(float_df)
                            self._wait_rate_limit()

                        if all_float_data:
                            float_df = pd.concat(all_float_data, ignore_index=True)
                        else:
                            float_df = pd.DataFrame()
                    else:
                        # 获取全市场解禁数据（按日期范围）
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
                            }
                        )
                        result["share_float"] = float_df
                        logger.info(
                            f"Successfully fetched {len(float_df)} rows "
                            f"of share float data from Tushare"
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
            f"Tushare share capital data fetch completed. Retrieved {len(result)} data types."
        )
        return result

    def _save_share_capital_data(
        self,
        data_dict: dict[str, pd.DataFrame],
        symbols: list = None,
        start_date: str = None,
        end_date: str = None,
    ) -> None:
        """
        保存股本数据到统一存储路径

        Args:
            data_dict: 包含不同类型股本数据的字典
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
        """
        try:
            # 导入UnifiedDataManager获取统一存储路径
            import os
            from datetime import datetime

            from core.unified_data_manager import EnhancedDataManager as UnifiedDataManager

            # 获取基本面数据存储路径
            fundamental_path = UnifiedDataManager.get_data_path(
                "unified", "raw", "stock", "fundamental"
            )
            os.makedirs(fundamental_path, exist_ok=True)

            # 生成文件名时间戳
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            for data_type, df in data_dict.items():
                if df.empty:
                    continue

                # 将数据类型映射为更清晰的文件名标识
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
                    # 全市场数据
                    filename = f"market_{file_data_type}_{start_date}_{end_date}_{timestamp}.csv"

                file_path = fundamental_path / filename

                # 保存CSV文件
                df.to_csv(file_path, index=False, encoding="utf-8")
                logger.info(f"Saved {data_type} data to {file_path} ({len(df)} rows)")

        except Exception as e:
            logger.error(f"Failed to save share capital data: {e}")
            # 不抛出异常，避免影响数据获取功能

    def get_daily_basic_data(
        self, symbols: list[str], start_date: str, end_date: str, save_to_file: bool = True
    ) -> pd.DataFrame | None:
        """
        便捷方法：获取股票基本面数据（daily_basic）

        Args:
            symbols: 股票代码列表
            start_date: 开始日期 (YYYYMMDD)
            end_date: 结束日期 (YYYYMMDD)
            save_to_file: 是否保存到文件，默认True

        Returns:
            pd.DataFrame | None: 基本面数据DataFrame或None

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
        self, symbols: list[str], start_date: str, end_date: str, save_to_file: bool = True
    ) -> pd.DataFrame | None:
        """
        便捷方法：获取限售股解禁数据（share_float）
        注意：此接口需要3000积分权限

        Args:
            symbols: 股票代码列表
            start_date: 开始日期 (YYYYMMDD)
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
