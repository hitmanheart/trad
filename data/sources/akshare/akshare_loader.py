import akshare as ak
import pandas as pd

from core.logging.log_config import get_logger
from data.data_interface import StandardDataFormat
from data.data_mapper import DataSourceMapper

logger = get_logger(__name__)


class AkshareLoader:
    def __init__(self, cfg=None, ak_module=None):
        self.cfg = cfg or {}
        self.data_mapper = DataSourceMapper()
        # 允许依赖注入 ak 模块，便于测试时在上层打桩
        self.ak = ak_module if ak_module is not None else ak

    def load_daily(self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq") -> pd.DataFrame:
        """
        加载日线股票数据，确保输出符合标准契约
        """
        try:
            logger.info(f"AkshareLoader: loading daily data for {symbol} with adjust={adjust}")
            # Akshare 的 adjust 参数："" (不复权), "qfq" (前复权), "hfq" (后复权)
            df = self.ak.stock_zh_a_daily(symbol=symbol, start_date=start_date, end_date=end_date, adjust=adjust)

            if df.empty:
                logger.warning(f"AkshareLoader: no data returned for {symbol}")
                return pd.DataFrame()

            # 字段映射标准化
            df = self.data_mapper.map_akshare_fields(df)

            # 标准化数据格式：date 作为普通列，升序排序
            stock_fields = StandardDataFormat.get_stock_fields_mapping()
            df = StandardDataFormat.standardize_data(df, stock_fields)

            # schema 校验
            if not StandardDataFormat.validate_standard_schema(df, "stock"):
                logger.warning(f"AkshareLoader: schema validation failed for {symbol}")
                return pd.DataFrame()

            logger.info(f"AkshareLoader: successfully loaded {len(df)} rows for {symbol}")
            return df

        except Exception as e:
            logger.error(f"AkshareLoader: failed to load daily data for {symbol}: {e}")
            return pd.DataFrame()

    def load_index_daily(self, index_code: str, start_date: str, end_date: str) -> pd.DataFrame:
        """
        加载日线指数数据，确保输出符合标准契约
        """
        try:
            logger.info(f"AkshareLoader: loading index daily data for {index_code}")
            df = self.ak.stock_zh_index_daily(symbol=index_code)

            if df.empty:
                logger.warning(f"AkshareLoader: no index data returned for {index_code}")
                return pd.DataFrame()

            # The date column from akshare is string, so we can filter directly
            # before converting to datetime objects for performance.
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            df = df[(df["date"] >= start_date) & (df["date"] <= end_date)]

            if df.empty:
                logger.warning(f"AkshareLoader: no index data for {index_code} in range {start_date}-{end_date}")
                return pd.DataFrame()

            # 指数字段映射标准化
            df = self.data_mapper.map_akshare_index_fields(pd.DataFrame(df))

            # 标准化数据格式：date 作为普通列，升序排序
            index_fields = StandardDataFormat.get_index_fields_mapping()
            df = StandardDataFormat.standardize_data(df, index_fields)

            # schema 校验
            if not StandardDataFormat.validate_standard_schema(df, "index"):
                logger.warning(f"AkshareLoader: index schema validation failed for {index_code}")
                return pd.DataFrame()

            logger.info(f"AkshareLoader: successfully loaded {len(df)} index rows for {index_code}")
            return df

        except Exception as e:
            logger.error(f"AkshareLoader: failed to load index daily data for {index_code}: {e}")
            return pd.DataFrame()

    def load_minute(self, symbol: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        从Akshare加载分钟级K线数据
        :param frequency: 分钟频率，支持'5min', '15min'等
        """
        try:
            # 将 frequency 转换为 AKShare 支持的格式
            # frequency_map: 系统格式 -> AKShare 格式
            frequency_map = {"5min": "5", "15min": "15", "30min": "30", "60min": "60"}

            akshare_period = frequency_map.get(frequency)
            if not akshare_period:
                logger.error(f"Unsupported frequency for AKShare: {frequency}")
                return pd.DataFrame()

            # 转换股票代码格式：tushare format -> akshare format
            # 从 "000001.SZ" -> "sz000001" 或 "600000.SH" -> "sh600000"
            if "." in symbol:
                code, exchange = symbol.split(".")
                if exchange.upper() == "SZ":
                    akshare_symbol = f"sz{code}"
                elif exchange.upper() == "SH":
                    akshare_symbol = f"sh{code}"
                else:
                    akshare_symbol = symbol
            else:
                # 如果没有后缀，尝试智能判断
                if symbol.startswith(("000", "001", "002", "003", "300")):
                    akshare_symbol = f"sz{symbol}"
                elif symbol.startswith("6"):
                    akshare_symbol = f"sh{symbol}"
                else:
                    akshare_symbol = symbol

            # 转换日期格式：从 'YYYY-MM-DD' -> 'YYYY-MM-DD HH:MM:SS'
            start_datetime = f"{start_date} 09:30:00"
            end_datetime = f"{end_date} 15:00:00"

            logger.info(f"Fetching {frequency} data from AKShare for {akshare_symbol} (period={akshare_period})")

            # 使用 AKShare 东方财富分钟数据接口
            df = self.ak.stock_zh_a_hist_min_em(
                symbol=akshare_symbol.replace("sh", "").replace("sz", ""),  # AKShare 只需要6位代码
                start_date=start_datetime,
                end_date=end_datetime,
                period=akshare_period,
                adjust="",  # 不复权
            )

            if df.empty:
                logger.warning(f"No {frequency} data returned from AKShare for {symbol}")
                return pd.DataFrame()

            logger.info(f"Original AKShare minute columns: {list(df.columns)}")
            logger.info(f"AKShare minute data shape: {df.shape}")

            # AKShare 分钟数据的标准列名映射
            # 基于网络搜索结果，AKShare 分钟数据列名通常是：时间、开盘、收盘、最高、最低、成交量、成交额
            akshare_minute_mapping = {
                "时间": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume",
                "成交额": "amount",
            }

            # 执行字段映射
            df = df.rename(columns=akshare_minute_mapping)

            # 处理时间列
            if "date" in df.columns:
                try:
                    df["date"] = pd.to_datetime(df["date"])
                except Exception as e:
                    logger.error(f"Failed to convert 'date' column: {e}")
                    return pd.DataFrame()
            else:
                logger.error("Missing 'date' column after mapping")
                return pd.DataFrame()

            # 添加 symbol 列
            df["symbol"] = symbol

            # 过滤交易时间（9:30-11:30, 13:00-15:00）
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

            # 检查必需的列
            required_columns = ["date", "open", "close", "high", "low", "volume", "amount", "symbol"]
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                logger.warning(f"Missing columns in AKShare minute data: {missing_columns}")
                # 为缺失的列填充默认值
                for col in missing_columns:
                    if col == "symbol":
                        df[col] = symbol
                    else:
                        df[col] = 0

            # 按时间排序
            df = df.sort_values("date").reset_index(drop=True)

            logger.info(f"Successfully processed {frequency} data from AKShare for {symbol}, shape: {df.shape}")
            return df
        except Exception as e:
            logger.error(f"Failed to load {frequency} data from AKShare for {symbol}: {e}")
            return pd.DataFrame()

    def load_index_minute(self, index_code: str, start_date: str, end_date: str, frequency: str) -> pd.DataFrame:
        """
        从Akshare加载指数分钟级K线数据
        """
        try:
            # 频率映射到AKShare period
            frequency_map = {"5min": "5", "15min": "15", "30min": "30", "60min": "60"}
            ak_period = frequency_map.get(frequency)
            if not ak_period:
                logger.error(f"Unsupported frequency for AKShare index: {frequency}")
                return pd.DataFrame()

            # 将指数代码转换为东方财富需要的6位数字，不带交易所前缀
            raw_code = index_code.split(".")[0] if "." in index_code else index_code

            start_datetime = f"{start_date} 09:30:00"
            end_datetime = f"{end_date} 15:00:00"

            logger.info(
                f"Fetching index {frequency} data from AKShare for {index_code} (code={raw_code}, period={ak_period})"
            )

            # 尝试AKShare指数分钟接口，如果不可用则使用股票接口作为回退
            ak_df = pd.DataFrame()
            try:
                if hasattr(self.ak, "index_zh_a_hist_min_em"):
                    ak_df = self.ak.index_zh_a_hist_min_em(
                        symbol=raw_code, start_date=start_datetime, end_date=end_datetime, period=ak_period
                    )
                else:
                    logger.warning("index_zh_a_hist_min_em not available, using stock minute API as fallback")
                    ak_df = self.ak.stock_zh_a_hist_min_em(
                        symbol=raw_code,
                        start_date=start_datetime,
                        end_date=end_datetime,
                        period=ak_period,
                        adjust="",
                    )
            except Exception as e:
                logger.warning(f"AKShare index/stock minute API failed: {e}")
                ak_df = pd.DataFrame()

            if ak_df is None or ak_df.empty:
                logger.warning(f"No {frequency} minute index data returned from AKShare for {index_code}")
                return pd.DataFrame()

            # 字段映射
            mapping = {
                "时间": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume",
                "成交额": "amount",
            }
            ak_df = ak_df.rename(columns=mapping)

            # 规范日期
            if "date" not in ak_df.columns:
                logger.error("Missing 'date' column for index minute data")
                return pd.DataFrame()
            try:
                ak_df["date"] = pd.to_datetime(ak_df["date"])
            except Exception as e:
                logger.error(f"Failed to convert 'date' for index minute data: {e}")
                return pd.DataFrame()

            # 添加 symbol 列
            ak_df["symbol"] = index_code

            # 过滤交易时段
            ak_df["hour"] = ak_df["date"].dt.hour
            ak_df["minute"] = ak_df["date"].dt.minute
            morning_mask = (
                ((ak_df["hour"] == 9) & (ak_df["minute"] >= 30))
                | (ak_df["hour"] == 10)
                | ((ak_df["hour"] == 11) & (ak_df["minute"] <= 30))
            )
            afternoon_mask = ((ak_df["hour"] >= 13) & (ak_df["hour"] < 15)) | (
                (ak_df["hour"] == 15) & (ak_df["minute"] == 0)
            )
            ak_df = ak_df[morning_mask | afternoon_mask].copy()
            ak_df = ak_df.drop(columns=["hour", "minute"]).reset_index(drop=True)

            # 确保必需列
            required_columns = ["date", "open", "close", "high", "low", "volume", "amount", "symbol"]
            missing_columns = [col for col in required_columns if col not in ak_df.columns]
            if missing_columns:
                logger.warning(f"Missing columns in index minute data: {missing_columns}")
                for col in missing_columns:
                    if col == "symbol":
                        ak_df[col] = index_code
                    else:
                        ak_df[col] = 0

            # 排序
            df = ak_df.sort_values("date").reset_index(drop=True)
            logger.info(f"Processed index minute {frequency} data for {index_code} via AKShare, shape={df.shape}")
            return df
        except Exception as e:
            logger.error(f"AKShare failed to load index {frequency} data for {index_code}: {e}")
            return pd.DataFrame()

            start_datetime = f"{start_date} 09:30:00"
            end_datetime = f"{end_date} 15:00:00"

            logger.info(
                f"Fetching index {frequency} data from AKShare for {index_code} (code={raw_code}, period={ak_period})"
            )

            # 尝试AKShare指数分钟接口，如果不可用则使用股票接口作为回退
            ak_df = pd.DataFrame()
            try:
                if hasattr(self.ak, "index_zh_a_hist_min_em"):
                    ak_df = self.ak.index_zh_a_hist_min_em(
                        symbol=raw_code, start_date=start_datetime, end_date=end_datetime, period=ak_period
                    )
                else:
                    logger.warning("index_zh_a_hist_min_em not available, using stock minute API as fallback")
                    ak_df = self.ak.stock_zh_a_hist_min_em(
                        symbol=raw_code,
                        start_date=start_datetime,
                        end_date=end_datetime,
                        period=ak_period,
                        adjust="",
                    )
            except Exception as e:
                logger.warning(f"AKShare index/stock minute API failed: {e}")
                ak_df = pd.DataFrame()

            if ak_df is None or ak_df.empty:
                logger.warning(f"No {frequency} minute index data returned from AKShare for {index_code}")
                return pd.DataFrame()

            # 字段映射
            mapping = {
                "时间": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume",
                "成交额": "amount",
            }
            ak_df = ak_df.rename(columns=mapping)

            # 规范日期
            if "date" not in ak_df.columns:
                logger.error("Missing 'date' column for index minute data")
                return pd.DataFrame()
            try:
                ak_df["date"] = pd.to_datetime(ak_df["date"])
            except Exception as e:
                logger.error(f"Failed to convert 'date' for index minute data: {e}")
                return pd.DataFrame()

            # 添加 symbol 列
            ak_df["symbol"] = index_code

            # 过滤交易时段
            ak_df["hour"] = ak_df["date"].dt.hour
            ak_df["minute"] = ak_df["date"].dt.minute
            morning_mask = (
                ((ak_df["hour"] == 9) & (ak_df["minute"] >= 30))
                | (ak_df["hour"] == 10)
                | ((ak_df["hour"] == 11) & (ak_df["minute"] <= 30))
            )
            afternoon_mask = ((ak_df["hour"] >= 13) & (ak_df["hour"] < 15)) | (
                (ak_df["hour"] == 15) & (ak_df["minute"] == 0)
            )
            ak_df = ak_df[morning_mask | afternoon_mask].copy()
            ak_df = ak_df.drop(columns=["hour", "minute"]).reset_index(drop=True)

            # 确保必需列
            required_columns = ["date", "open", "close", "high", "low", "volume", "amount", "symbol"]
            missing_columns = [col for col in required_columns if col not in ak_df.columns]
            if missing_columns:
                logger.warning(f"Missing columns in index minute data: {missing_columns}")
                for col in missing_columns:
                    if col == "symbol":
                        ak_df[col] = index_code
                    else:
                        ak_df[col] = 0

            # 排序
            df = ak_df.sort_values("date").reset_index(drop=True)
            logger.info(f"Processed index minute {frequency} data for {index_code} via AKShare, shape={df.shape}")
            return df
        except Exception as e:
            logger.error(f"AKShare failed to load index {frequency} data for {index_code}: {e}")
            return pd.DataFrame()

            start_datetime = f"{start_date} 09:30:00"
            end_datetime = f"{end_date} 15:00:00"

            logger.info(
                f"Fetching index {frequency} data from AKShare for {index_code} (code={raw_code}, period={ak_period})"
            )

            # 尝试AKShare指数分钟接口，如果不可用则使用股票接口作为回退
            ak_df = pd.DataFrame()
            try:
                if hasattr(self.ak, "index_zh_a_hist_min_em"):
                    ak_df = self.ak.index_zh_a_hist_min_em(
                        symbol=raw_code, start_date=start_datetime, end_date=end_datetime, period=ak_period
                    )
                else:
                    logger.warning("index_zh_a_hist_min_em not available, using stock minute API as fallback")
                    ak_df = self.ak.stock_zh_a_hist_min_em(
                        symbol=raw_code,
                        start_date=start_datetime,
                        end_date=end_datetime,
                        period=ak_period,
                        adjust="",
                    )
            except Exception as e:
                logger.warning(f"AKShare index/stock minute API failed: {e}")
                ak_df = pd.DataFrame()

            if ak_df is None or ak_df.empty:
                logger.warning(f"No {frequency} minute index data returned from AKShare for {index_code}")
                return pd.DataFrame()

            # 字段映射
            mapping = {
                "时间": "date",
                "开盘": "open",
                "收盘": "close",
                "最高": "high",
                "最低": "low",
                "成交量": "volume",
                "成交额": "amount",
            }
            ak_df = ak_df.rename(columns=mapping)

            # 规范日期
            if "date" not in ak_df.columns:
                logger.error("Missing 'date' column for index minute data")
                return pd.DataFrame()
            try:
                ak_df["date"] = pd.to_datetime(ak_df["date"])
            except Exception as e:
                logger.error(f"Failed to convert 'date' for index minute data: {e}")
                return pd.DataFrame()

            # 添加 symbol 列
            ak_df["symbol"] = index_code

            # 过滤交易时段
            ak_df["hour"] = ak_df["date"].dt.hour
            ak_df["minute"] = ak_df["date"].dt.minute
            morning_mask = (
                ((ak_df["hour"] == 9) & (ak_df["minute"] >= 30))
                | (ak_df["hour"] == 10)
                | ((ak_df["hour"] == 11) & (ak_df["minute"] <= 30))
            )
            afternoon_mask = ((ak_df["hour"] >= 13) & (ak_df["hour"] < 15)) | (
                (ak_df["hour"] == 15) & (ak_df["minute"] == 0)
            )
            ak_df = ak_df[morning_mask | afternoon_mask].copy()
            ak_df = ak_df.drop(columns=["hour", "minute"]).reset_index(drop=True)

            # 确保必需列
            required_columns = ["date", "open", "close", "high", "low", "volume", "amount", "symbol"]
            missing_columns = [col for col in required_columns if col not in ak_df.columns]
            if missing_columns:
                logger.warning(f"Missing columns in index minute data: {missing_columns}")
                for col in missing_columns:
                    if col == "symbol":
                        ak_df[col] = index_code
                    else:
                        ak_df[col] = 0

            # 排序
            df = ak_df.sort_values("date").reset_index(drop=True)
            logger.info(f"Processed index minute {frequency} data for {index_code} via AKShare, shape={df.shape}")
            return df
        except Exception as e:
            logger.error(f"AKShare failed to load index {frequency} data for {index_code}: {e}")
            return pd.DataFrame()
