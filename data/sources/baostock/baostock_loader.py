import baostock as bs
import pandas as pd

from data.data_interface import StandardDataFormat
from data.data_mapper import DataSourceMapper
from utils.log_config import get_logger

logger = get_logger(__name__)


class BaostockLoader:
    def __init__(self, cfg=None):
        self.cfg = cfg or {}
        self.data_mapper = DataSourceMapper()
        self.bs_connected = False
        self._ensure_baostock_connection()

    def _ensure_baostock_connection(self) -> bool:
        try:
            lg = bs.login()
            if lg.error_code != "0":
                logger.error(f"BaostockLoader - Baostock login failed: {lg.error_msg}")
                self.bs_connected = False
                return False
            logger.info("BaostockLoader - Baostock login successful")
            self.bs_connected = True
            return True
        except Exception as e:
            logger.error(f"BaostockLoader - Failed to initialize Baostock: {e}")
            self.bs_connected = False
            return False

    @staticmethod
    def _convert_to_baostock_symbol(symbol: str) -> str:
        # 复用 DataLoader 的逻辑（复制一份以免循环依赖）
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
            else:
                return f"sh.{code}"
        if len(symbol) == 6 and symbol.isdigit():
            if symbol.startswith("000"):
                major_sh_indices = [
                    "000001",
                    "000002",
                    "000003",
                    "000008",
                    "000009",
                    "000010",
                    "000016",
                    "000300",
                    "000905",
                    "000852",
                ]
                if symbol in major_sh_indices:
                    return f"sh.{symbol}"
                else:
                    return f"sz.{symbol}"
            elif symbol.startswith("399"):
                return f"sz.{symbol}"
            elif symbol.startswith("6"):
                return f"sh.{symbol}"
            elif symbol.startswith(("0", "2", "3")):
                return f"sz.{symbol}"
            else:
                return f"sh.{symbol}"
        import re

        numbers = re.findall(r"\d+", symbol)
        if numbers:
            code = numbers[0]
            return ("sh." if code.startswith("6") else "sz.") + code
        return symbol

    def load_daily(self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq") -> pd.DataFrame:
        try:
            if not self.bs_connected and not self._ensure_baostock_connection():
                logger.error("BaostockLoader: not connected")
                return pd.DataFrame()

            # 映射 adjust 参数到 Baostock 的 adjustflag
            # 1:后复权, 2:前复权, 3:不复权
            adjust_map = {"hfq": "1", "qfq": "2"}
            adjustflag = adjust_map.get(adjust, "3")

            bs_symbol = self._convert_to_baostock_symbol(symbol)
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag=adjustflag,  # 使用映射后的复权标志
            )
            if rs.error_code != "0":
                logger.error(f"BaostockLoader: query failed: {rs.error_msg}")
                return pd.DataFrame()

            df = rs.get_data()
            if df.empty:
                return pd.DataFrame()

            for col in ["open", "high", "low", "close", "volume", "amount"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")

            # 字段映射与标准化
            df = self.data_mapper.map_baostock_fields(df)
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"BaostockLoader: schema validation failed for {symbol}")
                return pd.DataFrame()

            return df
        except Exception as e:
            logger.error(f"BaostockLoader: failed to load daily data for {symbol}: {e}")
            return pd.DataFrame()

    def load_index_daily(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        try:
            if not self.bs_connected and not self._ensure_baostock_connection():
                logger.error("BaostockLoader: not connected")
                return pd.DataFrame()

            bs_index_code = self._convert_to_baostock_symbol(index_code)
            rs = bs.query_history_k_data_plus(
                bs_index_code,
                "date,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="3",
            )
            if rs.error_code != "0":
                logger.error(f"BaostockLoader: index query failed: {rs.error_msg}")
                return pd.DataFrame()

            df = rs.get_data()
            if df.empty:
                return pd.DataFrame()

            for col in ["open", "high", "low", "close", "volume", "amount"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")

            # 字段映射与标准化
            df = self.data_mapper.map_baostock_index_fields(df)
            index_fields = StandardDataFormat.get_index_fields_mapping()
            df = StandardDataFormat.standardize_data(df, index_fields)

            if not StandardDataFormat.validate_standard_schema(df, "index"):
                logger.warning(f"BaostockLoader: index schema validation failed for {index_code}")
                return pd.DataFrame()

            return df
        except Exception as e:
            logger.error(f"BaostockLoader: failed to load index daily data for {index_code}: {e}")
            return pd.DataFrame()
