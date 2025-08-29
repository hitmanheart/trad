import baostock as bs
import pandas as pd

from core.logging.log_config import get_logger
from data.data_interface import StandardDataFormat
from data.data_mapper import DataSourceMapper

logger = get_logger(__name__)


class BaostockLoader:
    def __init__(self, cfg=None, minute_cfg=None):
        self.cfg = cfg or {}
        self.minute_cfg = minute_cfg or {}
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

    def load_minute(self, symbol: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        从Baostock加载分钟级K线数据
        :param frequency: 分钟频率，支持'5min', '15min', '30min', '60min'
        """
        try:
            # 功能开关：如果未启用，直接返回空并提示
            if not self.minute_cfg.get("minute_data_settings", {}).get("enabled", False):
                logger.warning(f"BaostockLoader - 分钟级数据功能未启用，跳过Baostock {frequency} 拉取")
                return pd.DataFrame()

            # 检查是否支持该频率
            supported_frequencies = self.minute_cfg.get("minute_data_settings", {}).get("supported_frequencies", [])
            if frequency not in supported_frequencies:
                logger.warning(f"BaostockLoader - 频率 {frequency} 不在支持列表中 {supported_frequencies}，跳过")
                return pd.DataFrame()

            # 检查Baostock连接状态
            if not self.bs_connected and not self._ensure_baostock_connection():
                logger.error("BaostockLoader: not connected")
                return pd.DataFrame()

            # 转换股票代码格式为Baostock标准格式
            bs_symbol = self._convert_to_baostock_symbol(symbol)

            # 将系统频率格式转换为Baostock格式
            frequency_map = {"5min": "5", "15min": "15", "30min": "30", "60min": "60"}

            bs_frequency = frequency_map.get(frequency)
            if not bs_frequency:
                logger.error(f"Unsupported frequency for Baostock: {frequency}")
                return pd.DataFrame()

            logger.info(f"Fetching {frequency} data from Baostock for {bs_symbol} (period={bs_frequency})")

            # 调用Baostock API获取分钟数据
            rs = bs.query_history_k_data_plus(
                bs_symbol,
                "date,time,open,high,low,close,volume,amount",
                start_date=start_date,
                end_date=end_date,
                frequency=bs_frequency,
                adjustflag="3",  # 3表示不复权
            )

            df = rs.get_data()
            if df.empty:
                logger.warning(f"No {frequency} data returned from Baostock for {symbol}")
                return pd.DataFrame()

            # 处理Baostock分钟数据的日期时间格式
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

            numeric_columns = ["open", "high", "low", "close", "volume", "amount"]
            for col in numeric_columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

            # 字段映射与标准化
            df = self.data_mapper.map_baostock_fields(df)
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            # 添加symbol列
            df["symbol"] = symbol

            # 过滤交易时间
            df["hour"] = df["date"].dt.hour
            df["minute"] = df["date"].dt.minute
            morning_mask = (
                ((df["hour"] == 9) & (df["minute"] >= 30))
                | (df["hour"] == 10)
                | ((df["hour"] == 11) & (df["minute"] <= 30))
            )
            afternoon_mask = ((df["hour"] >= 13) & (df["hour"] < 15)) | ((df["hour"] == 15) & (df["minute"] == 0))
            df = df[morning_mask | afternoon_mask].copy()
            df = df.drop(columns=["hour", "minute"]).reset_index(drop=True)

            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"BaostockLoader: schema validation failed for {symbol} on minute data")

            df = df.sort_values("date").reset_index(drop=True)
            logger.info(f"Successfully processed {frequency} data from Baostock for {symbol}, shape: {df.shape}")
            return df

        except Exception as e:
            logger.error(f"BaostockLoader: failed to load minute data for {symbol}: {e}")
            return pd.DataFrame()
