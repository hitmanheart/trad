import contextlib
import logging

import pandas as pd

from zinfra.exception_handlers import (
    exception_context,
)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


class DataSourceMapper:
    """数据源字段映射器，负责将不同数据源的字段映射到标准格式"""

    def __init__(self):
        # 定义各个数据源的字段映射
        self.akshare_mapping = {
            "日期": "date",
            "交易日期": "date",
            "time": "date",
            "datetime": "date",
            "Date": "date",
            "DATE": "date",
            "trading_date": "date",
            "timestamp": "date",
            "开盘": "open",
            "开盘价": "open",
            "open_price": "open",
            "收盘": "close",
            "收盘价": "close",
            "close_price": "close",
            "最高": "high",
            "最高价": "high",
            "high_price": "high",
            "最低": "low",
            "最低价": "low",
            "low_price": "low",
            "成交量": "volume",
            "volume": "volume",
            "成交额": "amount",
            "amount": "amount",
        }

        self.tushare_mapping = {
            "trade_date": "date",
            "ts_code": "symbol",
            "open": "open",
            "high": "high",
            "low": "low",
            "close": "close",
            "pre_close": "pre_close",
            "change": "change",
            "pct_chg": "pct_chg",
            "vol": "volume",
            "amount": "amount",
            "turnover_rate": "turnover_rate",
            "market_cap": "market_cap",
            "circ_mv": "circ_mv",
        }

        self.baostock_mapping = {
            "date": "date",
            "open": "open",
            "high": "high",
            "low": "low",
            "close": "close",
            "volume": "volume",
            "amount": "amount",
        }

    def map_akshare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """将akshare返回的数据字段映射到标准格式
        :param df: akshare返回的DataFrame
        :return: 映射后的DataFrame
        """
        try:
            with exception_context("generic_operation", "data_module", "default") as ctx:
                ctx["operation_detail"] = "akshare_field_mapping"
                df = df.rename(columns=self.akshare_mapping)
                logger.info("Mapped akshare fields. Columns after mapping: %s", list(df.columns))
                if "date" not in df.columns:
                    logger.error("'date' column not found after initial mapping")
                    date_columns = [
                        col
                        for col in df.columns
                        if any(
                            keyword in col.lower()
                            for keyword in ["date", "日期", "time", "datetime"]
                        )
                    ]
                    for col in date_columns:
                        logger.info("Found potential date column: %s", col)
                        try:
                            pd.to_datetime(df[col])
                            df = df.rename(columns={col: "date"})
                            logger.info("Successfully renamed '%s' to 'date'", col)
                            break
                        except (TypeError, ValueError, AttributeError):
                            continue
                if "date" in df.columns:
                    with contextlib.suppress(TypeError, ValueError, AttributeError):
                        df["date"] = pd.to_datetime(df["date"])
                return df
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping akshare fields: %s", e)
            return df

    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """将tushare返回的数据字段映射到标准格式
        :param df: tushare返回的DataFrame
        :return: 映射后的DataFrame
        """
        try:
            df = df.rename(columns=self.tushare_mapping)
            logger.info("Mapped tushare fields. Columns after mapping: %s", list(df.columns))
            return df
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping tushare fields: %s", e)
            return df

    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """将baostock返回的数据字段映射到标准格式
        :param df: baostock返回的DataFrame
        :return: 映射后的DataFrame
        """
        try:
            df = df.rename(columns=self.baostock_mapping)
            logger.info("Mapped baostock fields. Columns after mapping: %s", list(df.columns))
            return df
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping baostock fields: %s", e)
            return df

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """根据数据源类型映射字段
        :param df: 原始DataFrame
        :param source: 数据源名称
        :return: 映射后的DataFrame
        """
        if source == "akshare":
            return self.map_akshare_fields(df)
        if source == "tushare":
            return self.map_tushare_fields(df)
        if source == "baostock":
            return self.map_baostock_fields(df)
        logger.warning("Unsupported data source for mapping: %s", source)
        return df

    def map_akshare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """新增：AkShare 指数数据字段映射，保证与 data_interface 中的标准一致"""
        try:
            akshare_index_mapping = {
                "time": "date",
                "datetime": "date",
                "开盘": "open",
                "最高": "high",
                "最低": "low",
                "收盘": "close",
                "成交量": "volume",
                "成交额": "amount",
            }
            df = df.rename(columns=akshare_index_mapping)
            with contextlib.suppress(TypeError, ValueError, KeyError, AttributeError):
                df["date"] = pd.to_datetime(df["date"])
            return df
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping akshare index fields: %s", e)
            return df

    def map_tushare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """将Tushare指数数据字段映射到标准格式"""
        try:
            tushare_index_mapping = {
                "trade_date": "date",
                "ts_code": "symbol",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "vol": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=tushare_index_mapping)
            with contextlib.suppress(TypeError, ValueError, KeyError, AttributeError):
                df["date"] = pd.to_datetime(df["date"])
            return df
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping tushare index fields: %s", e)
            return df

    def map_baostock_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """将Baostock指数数据字段映射到标准格式"""
        try:
            # Baostock指数数据格式与股票数据基本一致
            baostock_index_mapping = {
                "date": "date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=baostock_index_mapping)
            with contextlib.suppress(TypeError, ValueError, KeyError, AttributeError):
                df["date"] = pd.to_datetime(df["date"])
            return df
        except (TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping baostock index fields: %s", e)
            return df

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """将Tushare财务数据字段映射到标准格式"""
        try:
            # 使用统一映射器的财务字段映射
            from zcore.mapping.unified_mapper import UnifiedMapper

            mapper = UnifiedMapper()
            df = mapper.map_tushare_financial_fields(df)
            logger.info("Mapped tushare financial fields.")
            # 规范日期
            if "end_date" in df.columns:
                with contextlib.suppress(TypeError, ValueError, KeyError, AttributeError):
                    df["end_date"] = pd.to_datetime(df["end_date"])
            return df
        except (ImportError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("Error mapping tushare financial fields: %s", e)
            return df
