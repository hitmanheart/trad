import pandas as pd
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import PyMongoError

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class PerformanceRetriever:
    """负责从性能数据库（如MongoDB）中检索策略的历史表现数据。"""

    def __init__(self, db_config: dict | None):
        """初始化数据库连接。

        Args:
            db_config (dict): 包含数据库连接信息的字典，例如 host, port, database, collection。
            如果为 None，则该检索器将处于禁用状态。

        """
        self.db_config = db_config
        self.client: MongoClient | None = None
        self.db: Database | None = None
        self.collection: Collection | None = None
        if self.db_config:
            self._connect()
        else:
            logger.warning("PerformanceRetriever 未提供数据库配置，将处于禁用状态。")

    def _connect(self) -> None:
        """建立到MongoDB的连接。"""
        if not self.db_config:
            logger.error("无法连接，因为数据库配置缺失。")
            return
        try:
            self.client = MongoClient(
                self.db_config["host"],
                self.db_config["port"],
                serverSelectionTimeoutMS=5000,  # 设置连接超时
            )
            # The ismaster command is cheap and does not require auth.
            self.client.admin.command("ismaster")
            self.db = self.client[self.db_config["database"]]
            self.collection = self.db[self.db_config["collection"]]
            logger.info(
                "成功连接到性能数据库: %s:%s",
                self.db_config["host"],
                self.db_config["port"],
            )
        except (PyMongoError, KeyError, TypeError, ValueError) as e:
            logger.error("连接性能数据库失败: %s", e, exc_info=True)
            self.client = None

    def get_performance(
        self,
        strategy_id: str,
        start_date: object | None = None,
        end_date: object | None = None,
    ) -> pd.DataFrame:
        """获取指定策略在特定时间范围内的每日表现数据。

        Args:
            strategy_id (str): 策略的唯一标识符。
            start_date: 开始日期 (可选)。
            end_date: 结束日期 (可选)。

        Returns:
            pd.DataFrame: 包含每日收益率、波动率等指标的DataFrame，
            如果找不到数据则返回空的DataFrame。

        """
        if not self.client or self.collection is None:
            logger.error("数据库未连接，无法获取性能数据。")
            return pd.DataFrame()

        query: dict[str, object] = {"strategy_id": strategy_id}
        if start_date and end_date:
            query["date"] = {"$gte": start_date, "$lte": end_date}
        elif start_date:
            query["date"] = {"$gte": start_date}
        elif end_date:
            query["date"] = {"$lte": end_date}

        try:
            cursor = self.collection.find(query)
            df = pd.DataFrame(list(cursor))
            if df.empty:
                logger.warning("在数据库中未找到策略ID为 '%s' 的性能数据。", strategy_id)
                return pd.DataFrame()

            # 假设数据中包含 'daily_return' 字段
            if "daily_return" not in df.columns:
                logger.warning(
                    "策略 '%s' 的性能数据中缺少 'daily_return' 字段。",
                    strategy_id,
                )

            # 删除MongoDB的内部_id字段
            if "_id" in df.columns:
                df = df.drop(columns=["_id"])

            # 也可以选择性删除 strategy_id，因为调用时已经知道
            if "strategy_id" in df.columns:
                df = df.drop(columns=["strategy_id"])

            return df
        except (PyMongoError, TypeError, ValueError, KeyError) as e:
            logger.error(
                "从数据库检索策略 '%s' 的性能数据时出错: %s",
                strategy_id,
                e,
                exc_info=True,
            )
            return pd.DataFrame()

    def close(self) -> None:
        """关闭数据库连接。"""
        if self.client:
            self.client.close()
            logger.info("性能数据库连接已关闭。")
