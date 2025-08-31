import time

import pandas as pd
import tushare as ts

from config.config_manager import get_config
from core.logging.log_config import get_logger
from trad_data.data_mapper import DataSourceMapper
from trad_data.loader.data_interface import DataInterface
from trad_data.standard_data_format import StandardDataFormat

logger = get_logger(__name__)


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
        self.last_call_ts = 0.0
        # Tushare pro接口每分钟调用次数限制，这里设置为每秒最多调用5次
        self.call_interval = 1 / 5
        self.mapper = DataSourceMapper()
        logger.info("TushareLoader initialized.")

    def _wait_rate_limit(self):
        """等待直到满足API调用频率限制"""
        now = time.time()
        if now - self.last_call_ts < self.call_interval:
            time.sleep(self.call_interval - (now - self.last_call_ts))
        self.last_call_ts = time.time()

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
        try:
            ts_code = self._to_ts_symbol(stock_code)
            logger.info(f"Fetching daily stock data for {ts_code} from Tushare...")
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
            logger.error(f"Failed to fetch daily stock data for {ts_code} from Tushare: {e}")
            return None

    def load_stock_minute(
        self, stock_code: str, start_date: str, end_date: str, freq: str = "1min", **kwargs
    ) -> pd.DataFrame | None:
        """
        从Tushare获取A股分钟级行情数据。
        """
        try:
            ts_code = self._to_ts_symbol(stock_code)
            logger.info(f"Fetching {freq} stock data for {ts_code} from Tushare...")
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
            logger.error(f"Failed to fetch {freq} stock data for {ts_code} from Tushare: {e}")
            return None

    def load_index_daily(self, index_code: str, start_date: str, end_date: str, **kwargs) -> pd.DataFrame | None:
        """
        从Tushare获取指数日线行情数据。
        """
        try:
            ts_code = self._to_ts_symbol(index_code)
            logger.info(f"Fetching daily index data for {ts_code} from Tushare...")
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
        try:
            logger.info("Fetching A股股票基本信息列表 from Tushare...")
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
            logger.error(f"Failed to fetch stock basic data from Tushare: {e}")
            return None
