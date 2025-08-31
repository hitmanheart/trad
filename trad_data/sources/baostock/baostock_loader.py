import baostock as bs
import pandas as pd

from core.logging.log_config import get_logger
from trad_data.data_mapper import DataSourceMapper
from trad_data.loader.data_interface import DataInterface
from trad_data.standard_data_format import StandardDataFormat

logger = get_logger(__name__)


class BaostockLoader(DataInterface):
    """
    Baostock数据源加载器。
    """

    def __init__(self, cfg=None):
        super().__init__(cfg)
        self.mapper = DataSourceMapper()
        self.bs_connected = False
        self._ensure_baostock_connection()

    def _ensure_baostock_connection(self) -> bool:
        if self.bs_connected:
            return True
        try:
            lg = bs.login()
            if lg.error_code != "0":
                logger.error(f"Baostock login failed: {lg.error_msg}")
                self.bs_connected = False
                return False
            logger.info("Baostock login successful")
            self.bs_connected = True
            return True
        except Exception as e:
            logger.error(f"Failed to initialize Baostock: {e}")
            self.bs_connected = False
            return False

    def _convert_to_baostock_symbol(self, symbol: str) -> str:
        if symbol.startswith(("sh.", "sz.")):
            return symbol
        if "." in symbol:
            parts = symbol.split(".")
            code = parts[0]
            market = parts[1].upper()
            if market == "SH":
                return f"sh.{code}"
            elif market == "SZ":
                return f"sz.{code}"
        if len(symbol) == 6 and symbol.isdigit():
            if symbol.startswith("6"):
                return f"sh.{symbol}"
            else:
                return f"sz.{symbol}"
        return f"sh.{symbol}"  # Default to SH

    def load_stock_daily(
        self, stock_code: str, start_date: str, end_date: str, adjust: str = "qfq"
    ) -> pd.DataFrame | None:
        if not self._ensure_baostock_connection():
            return None

        adjust_map = {"hfq": "1", "qfq": "2"}
        adjustflag = adjust_map.get(adjust, "3")
        bs_symbol = self._convert_to_baostock_symbol(stock_code)

        try:
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag=adjustflag,
            )
            if rs.error_code != "0":
                logger.error(f"Baostock query failed for {stock_code}: {rs.error_msg}")
                return None

            df = rs.get_data()
            if df.empty:
                return None

            df = self.mapper.map_baostock_fields(df)
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"BaostockLoader: schema validation failed for {stock_code}")
                return pd.DataFrame()

            df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
            df = df.drop(columns=["date"])
            return df
        except Exception as e:
            logger.error(f"Failed to load daily stock data for {stock_code} from Baostock: {e}")
            return None

    def load_index_daily(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame | None:
        if not self._ensure_baostock_connection():
            return None

        bs_symbol = self._convert_to_baostock_symbol(index_code)
        try:
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="3",  # No adjustment for index
            )
            if rs.error_code != "0":
                logger.error(f"Baostock query failed for {index_code}: {rs.error_msg}")
                return None

            df = rs.get_data()
            if df.empty:
                return None

            df = self.mapper.map_baostock_index_fields(df)
            index_fields = StandardDataFormat.get_index_fields_mapping()
            df = StandardDataFormat.standardize_data(df, index_fields)

            if not StandardDataFormat.validate_standard_schema(df, "index"):
                logger.warning(f"BaostockLoader: schema validation failed for {index_code}")
                return pd.DataFrame()

            df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
            df = df.drop(columns=["date"])
            return df
        except Exception as e:
            logger.error(f"Failed to load daily index data for {index_code} from Baostock: {e}")
            return None

    def load_stock_minute(self, stock_code: str, period: str = "5", adjust: str = "qfq") -> pd.DataFrame | None:
        if not self._ensure_baostock_connection():
            return None

        frequency_map = {"1": "1", "5": "5", "15": "15", "30": "30", "60": "60"}
        bs_frequency = frequency_map.get(period)
        if not bs_frequency:
            logger.error(f"Unsupported frequency for Baostock: {period}")
            return None

        adjust_map = {"hfq": "1", "qfq": "2"}
        adjustflag = adjust_map.get(adjust, "3")
        bs_symbol = self._convert_to_baostock_symbol(stock_code)

        try:
            # Note: Baostock minute data might have limitations on date range
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,time,open,high,low,close,volume,amount",
                frequency=bs_frequency,
                adjustflag=adjustflag,
            )
            if rs.error_code != "0":
                logger.error(f"Baostock query failed for {stock_code} minute data: {rs.error_msg}")
                return None

            df = rs.get_data()
            if df.empty:
                return None

            def parse_baostock_datetime(row):
                try:
                    date_str = row["date"]
                    time_str = str(row["time"])
                    if len(time_str) >= 14:
                        hour = time_str[8:10]
                        minute = time_str[10:12]
                        second = time_str[12:14]
                        time_part = f"{hour}:{minute}:{second}"
                    else:
                        time_part = "00:00:00"
                    datetime_str = f"{date_str} {time_part}"
                    return pd.to_datetime(datetime_str)
                except Exception:
                    return pd.NaT

            df["datetime"] = df.apply(parse_baostock_datetime, axis=1)
            df = df.drop(columns=["date", "time"])
            df = df.rename(columns={"datetime": "date"})
            df = df.dropna(subset=["date"])

            df = self.mapper.map_baostock_fields(df)
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"BaostockLoader: schema validation failed for {stock_code} minute data")
                return pd.DataFrame()

            df["trade_date"] = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d %H:%M:%S")
            df = df.drop(columns=["date"])
            return df
        except Exception as e:
            logger.error(f"Failed to load minute stock data for {stock_code} from Baostock: {e}")
            return None

    def load_stock_basic(self, exchange: str = "", list_status: str = "L", fields: str = "") -> pd.DataFrame | None:
        """
        从Baostock获取A股股票基本信息列表。

        Args:
            exchange (str): 交易所代码，如上交所、深交所，默认为空表示所有交易所
            list_status (str): 上市状态，L上市，D退市，P暂停上市，默认为L
            fields (str): 指定返回字段，默认为空表示返回所有字段

        Returns:
            pd.DataFrame: 股票基本信息DataFrame，包含股票代码、名称、行业等
        """
        if not self._ensure_baostock_connection():
            return None

        try:
            logger.info("Fetching A股股票基本信息列表 from Baostock...")

            # 使用Baostock获取股票基本信息
            rs = bs.query_stock_basic()
            if rs.error_code != "0":
                logger.error(f"Baostock query stock basic failed: {rs.error_msg}")
                return None

            df = rs.get_data()
            if df.empty:
                logger.warning("No stock basic data returned from Baostock")
                return pd.DataFrame()

            # 标准化列名和格式
            df = df.rename(
                columns={
                    "code": "code",
                    "code_name": "name",
                    "ipoDate": "list_date",
                    "outDate": "delist_date",
                    "type": "type",
                    "status": "status",
                }
            )

            # 过滤上市状态
            if list_status == "L":
                df = df[df["status"] == "1"]  # 1表示上市
            elif list_status == "D":
                df = df[df["status"] == "2"]  # 2表示退市

            # 过滤交易所
            if exchange:
                if exchange.upper() == "SSE":
                    df = df[df["code"].str.startswith("sh")]
                elif exchange.upper() == "SZSE":
                    df = df[df["code"].str.startswith("sz")]

            # 提取纯股票代码（去掉前缀）
            df["code"] = df["code"].str.replace("sh", "", regex=False).str.replace("sz", "", regex=False)

            # 添加默认值
            df["industry"] = "未知"
            df["area"] = "未知"
            df["market"] = "主板"
            df["exchange"] = df["code"].apply(lambda x: "SSE" if x.startswith("6") else "SZSE")

            # 只保留需要的列
            columns_to_keep = ["code", "name", "industry", "area", "list_date", "market", "exchange"]
            df = df[[col for col in columns_to_keep if col in df.columns]]

            logger.info(f"Successfully fetched {len(df)} stocks basic info from Baostock")
            return df

        except Exception as e:
            logger.error(f"Failed to fetch stock basic data from Baostock: {e}")
            return None

    def __del__(self):
        if self.bs_connected:
            try:
                bs.logout()
                logger.info("Baostock connection closed")
            except Exception as e:
                logger.error(f"Error closing Baostock connection: {e}")
