import contextlib
import logging

import pandas as pd

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("DataSourceMapper")


class DataSourceMapper:
    """
    数据源字段映射器，负责将不同数据源的字段映射到标准格式
    """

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
            "vol": "volume",
            "amount": "amount",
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
        """
        将akshare返回的数据字段映射到标准格式
        :param df: akshare返回的DataFrame
        :return: 映射后的DataFrame
        """
        try:
            logger.info(f"Original akshare columns: {list(df.columns)}")

            # 重命名列
            df = df.rename(columns=self.akshare_mapping)
            logger.info(
                f"Mapped akshare fields: {list(self.akshare_mapping.keys())} -> {list(self.akshare_mapping.values())}"
            )
            logger.info(f"Columns after mapping: {list(df.columns)}")

            # 确保date列存在
            if "date" not in df.columns:
                logger.error("'date' column not found after initial mapping")
                # 扩展搜索，查找所有可能的日期列
                date_columns = [
                    col
                    for col in df.columns
                    if any(keyword in col.lower() for keyword in ["date", "日期", "time", "datetime"])
                ]
                if date_columns:
                    for col in date_columns:
                        logger.info(f"Found potential date column: {col}")
                        try:
                            # 尝试转换为datetime以验证
                            pd.to_datetime(df[col])
                            df = df.rename(columns={col: "date"})
                            logger.info(f"Successfully renamed {col} to 'date'")
                            break
                        except Exception as e:
                            logger.warning(f"Column {col} cannot be converted to datetime, skipping: {e}")
                else:
                    logger.error("No potential date column found in akshare data")
                    # 创建一个基于索引的日期列作为最后的手段
                    if not df.empty:
                        logger.warning("Creating date column from index")
                        df["date"] = df.index
                        try:
                            df["date"] = pd.to_datetime(df["date"])
                            logger.info("Successfully converted index to 'date' column")
                        except Exception as e:
                            logger.error(f"Failed to convert index to 'date' column: {e}")

            # 确保date列是datetime类型
            if "date" in df.columns:
                with contextlib.suppress(Exception):
                    df["date"] = pd.to_datetime(df["date"])

            return df
        except Exception as e:
            logger.error(f"Error mapping akshare fields: {e}")
            return df

    def map_tushare_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        将tushare返回的数据字段映射到标准格式
        :param df: tushare返回的DataFrame
        :return: 映射后的DataFrame
        """
        try:
            # 重命名列
            df = df.rename(columns=self.tushare_mapping)
            logger.info(
                f"Mapped tushare fields: {list(self.tushare_mapping.keys())} -> {list(self.tushare_mapping.values())}"
            )
            return df
        except Exception as e:
            logger.error(f"Error mapping tushare fields: {e}")
            return df

    def map_baostock_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        将baostock返回的数据字段映射到标准格式
        :param df: baostock返回的DataFrame
        :return: 映射后的DataFrame
        """
        try:
            # 重命名列
            df = df.rename(columns=self.baostock_mapping)
            logger.info(
                f"Mapped baostock fields: {list(self.baostock_mapping.keys())} -> {list(self.baostock_mapping.values())}"
            )
            return df
        except Exception as e:
            logger.error(f"Error mapping baostock fields: {e}")
            return df

    def map_general_fields(self, df: pd.DataFrame, source: str) -> pd.DataFrame:
        """
        根据数据源类型映射字段
        :param df: 原始DataFrame
        :param source: 数据源名称
        :return: 映射后的DataFrame
        """
        if source == "akshare":
            return self.map_akshare_fields(df)
        elif source == "tushare":
            return self.map_tushare_fields(df)
        elif source == "baostock":
            return self.map_baostock_fields(df)
        else:
            logger.warning(f"Unsupported data source for mapping: {source}")
            return df

    # 新增：AkShare 指数数据字段映射，保证与 data_interface 中的标准一致
    def map_akshare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        try:
            index_mapping = {
                "日期": "date",
                "time": "date",
                "datetime": "date",
                "开盘": "open",
                "最高": "high",
                "最低": "low",
                "收盘": "close",
                "成交量": "volume",
                "成交额": "amount",
            }
            # 先按指数映射重命名
            df = df.rename(columns=index_mapping)
            # 回退：若仍未包含 date，则复用通用 akshare 映射尝试
            if "date" not in df.columns:
                df = df.rename(columns=self.akshare_mapping)
            # 规范日期
            if "date" in df.columns:
                with contextlib.suppress(Exception):
                    df["date"] = pd.to_datetime(df["date"])
            return df
        except Exception as e:
            logger.error(f"Error mapping akshare index fields: {e}")
            return df

    def map_tushare_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        将Tushare指数数据字段映射到标准格式
        """
        try:
            index_mapping = {
                "trade_date": "date",
                "ts_code": "symbol",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "vol": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=index_mapping)
            # 规范日期
            if "date" in df.columns:
                with contextlib.suppress(Exception):
                    df["date"] = pd.to_datetime(df["date"])
            return df
        except Exception as e:
            logger.error(f"Error mapping tushare index fields: {e}")
            return df

    def map_baostock_index_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        将Baostock指数数据字段映射到标准格式
        """
        try:
            # Baostock指数数据格式与股票数据基本一致
            index_mapping = {
                "date": "date",
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
                "amount": "amount",
            }
            df = df.rename(columns=index_mapping)
            # 规范日期
            if "date" in df.columns:
                with contextlib.suppress(Exception):
                    df["date"] = pd.to_datetime(df["date"])
            return df
        except Exception as e:
            logger.error(f"Error mapping baostock index fields: {e}")
            return df

    def map_tushare_financial_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        将Tushare财务数据字段映射到标准格式
        """
        try:
            # 导入 TushareMapper 的财务字段映射
            from data.sources.tushare.tushare_mapper import TushareMapper

            df = TushareMapper.map_financial(df)
            logger.info(
                f"Mapped tushare financial fields: {list(TushareMapper.financial_mapping.keys())} -> {list(TushareMapper.financial_mapping.values())}"
            )
            # 规范日期
            if "end_date" in df.columns:
                with contextlib.suppress(Exception):
                    df["end_date"] = pd.to_datetime(df["end_date"])
            return df
        except Exception as e:
            logger.error(f"Error mapping tushare financial fields: {e}")
            return df
