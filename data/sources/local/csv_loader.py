import pandas as pd

from core.logging.log_config import get_logger

logger = get_logger(__name__)


class LocalCsvLoader:
    def __init__(self, config: dict | None = None):
        self.config = config or {}

    def load_daily(self, file_path: str, start_date: str, end_date: str, adjust: str = "") -> pd.DataFrame:
        """
        从本地CSV文件加载日线数据。
        :param file_path: CSV文件的完整路径。
        :param start_date: 开始日期, 格式'YYYY-MM-DD'
        :param end_date: 结束日期, 格式'YYYY-MM-DD'
        :param adjust: 复权类型 (此加载器中未使用)
        :return: 包含股票数据的DataFrame
        """
        logger.info(f"Loading daily data from local CSV: {file_path}")
        try:
            df = pd.read_csv(file_path)

            if "date" not in df.columns:
                logger.error(f"'date' column not found in CSV file: {file_path}")
                return pd.DataFrame()

            # 确保date列是datetime类型
            df["date"] = pd.to_datetime(df["date"])

            # 根据日期范围进行筛选
            df = df[(df["date"] >= start_date) & (df["date"] <= end_date)]

            # 为了与系统中其他部分保持一致，将'date'列重命名为'trade_date'
            if "date" in df.columns:
                df = df.rename(columns={"date": "trade_date"})

            return df
        except FileNotFoundError:
            logger.error(f"Local CSV file not found: {file_path}")
            return pd.DataFrame()
        except Exception as e:
            logger.error(f"Failed to load data from local CSV file {file_path}: {e}")
            return pd.DataFrame()
