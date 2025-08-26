import akshare as ak
import pandas as pd

from data.data_interface import StandardDataFormat
from data.data_mapper import DataSourceMapper
from utils.log_config import get_logger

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
