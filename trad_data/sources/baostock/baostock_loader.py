import baostock as bs
import pandas as pd

from core.exception_handlers import (
    exception_context,
)
from core.logging.log_config import get_logger
from trad_data.data_interface import StandardDataFormat

# 导入新的基础数据加载器
try:
    from core.base.base_data_loader import BaseDataLoader
except ImportError:
    # 向后兼容：如果新基类不存在，使用原有接口
    from trad_data.loader.loader_interface import DataInterface as BaseDataLoader

logger = get_logger(__name__)


class BaostockLoader(BaseDataLoader):
    """
    Baostock数据源加载器。
    """

    def __init__(self, cfg=None):
        super().__init__(cfg)
        try:
            with exception_context("generic_operation", "data_module", "default") as ctx:
                ctx.add_context("operation", "initialization")
                import baostock as bs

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
            market = parts[1] if len(parts) > 1 else ""
            if market == "SH":
                return f"sh.{code}"
            elif market == "SZ":
                return f"sz.{code}"
        if len(symbol) == 6 and symbol.isdigit() and symbol.startswith("6"):
            return f"sh.{symbol}"
        else:
            return f"sz.{symbol}"

    def load_stock_daily(
        self, stock_code: str, start_date: str, end_date: str, adjust: str = "qfq"
    ) -> pd.DataFrame | None:
        if not self._ensure_baostock_connection():
            return None
        adjust_map = {"hfq": "1", "qfq": "2", "": "3"}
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
            stock_fields = {
                "date": "trade_date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=stock_fields)
            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"BaostockLoader: schema validation failed for {stock_code}")
                return pd.DataFrame()
            df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y%m%d")
            return df
        except Exception as e:
            logger.error(f"Failed to load daily stock data for {stock_code} from Baostock: {e}")
            return None

    def load_index_daily(
        self, index_code: str, start_date: str, end_date: str
    ) -> pd.DataFrame | None:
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
                adjustflag="3",  # 指数数据通常不需要复权
            )
            if rs.error_code != "0":
                logger.error(f"Baostock query failed for {index_code}: {rs.error_msg}")
                return None
            df = rs.get_data()
            if df.empty:
                return None
            index_fields = {
                "date": "trade_date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=index_fields)
            if not StandardDataFormat.validate_standard_schema(df, "index"):
                logger.warning(f"BaostockLoader: schema validation failed for {index_code}")
                return pd.DataFrame()
            df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.strftime("%Y%m%d")
            return df
        except Exception as e:
            logger.error(f"Failed to load daily index data for {index_code} from Baostock: {e}")
            return None

    def load_stock_minute(
        self, stock_code: str, period: str = "5", adjust: str = "qfq"
    ) -> pd.DataFrame | None:
        if not self._ensure_baostock_connection():
            return None
        # Baostock分钟数据功能暂未实现
        logger.warning("Baostock minute data loading is not implemented yet")
        return None

    def load_stock_basic(
        self, exchange: str = "", list_status: str = "L", fields: str = ""
    ) -> pd.DataFrame | None:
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
                    "code": "symbol",  # 统一使用symbol字段
                    "code_name": "name",
                    "ipoDate": "list_date",
                    "outDate": "delist_date",
                    "type": "type",
                    "status": "status",
                }
            )
            # 过滤上市状态
            if list_status == "L":
                df = df[df["status"] == "1"]
            elif list_status == "D":
                df = df[df["status"] == "0"]
            # 过滤交易所
            if exchange and exchange.upper() == "SSE":
                df = df[df["symbol"].str.startswith("sh")]
            elif exchange and exchange.upper() == "SZSE":
                df = df[df["symbol"].str.startswith("sz")]
            df["symbol"] = (
                df["symbol"].str.replace("sh.", "", regex=False).str.replace("sz.", "", regex=False)
            )
            # 添加默认值
            df["industry"] = "未知"
            df["area"] = "未知"
            df["market"] = "主板"
            df["exchange"] = df["symbol"].apply(lambda x: "SSE" if x.startswith("6") else "SZSE")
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
