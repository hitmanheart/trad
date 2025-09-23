"""
MongoDB适配器，用于将进化结果保存到MongoDB数据库
实现BaseAdapter接口，提供完整的监控和持久化功能
"""

import logging
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database

from .base_adapter import BaseAdapter

logger = logging.getLogger(__name__)


class MongoAdapter(BaseAdapter):
    """
    MongoDB适配器，负责将进化结果保存到MongoDB数据库
    实现BaseAdapter接口
    """

    def __init__(
        self,
        connection_string: str,
        database_name: str,
        collection_name: str = "generation_results",
        monitoring_collection: str = "monitoring_data",
    ):
        """
        初始化MongoDB适配器

        Args:
            connection_string: MongoDB连接字符串
            database_name: 数据库名称
            collection_name: 结果集合名称
            monitoring_collection: 监控数据集合名称
        """
        try:
            self.client = MongoClient(connection_string)
            self.db: Database = self.client[database_name]
            self.collection: Collection = self.db[collection_name]
            self.monitoring_collection: Collection = self.db[monitoring_collection]
            logger.info(f"MongoAdapter connected to {database_name}")
        except Exception as e:
            logger.error(f"Failed to initialize MongoAdapter: {e}")
            raise

    def save_monitoring_data(self, generation: int, metrics: dict[str, dict[str, Any]]) -> None:
        """
        保存监控数据（实现BaseAdapter接口）

        Args:
            generation: 代数
            metrics: 监控指标数据
        """
        try:
            document = {
                "generation": generation,
                "timestamp": datetime.utcnow(),
                "metrics": metrics,
            }
            result = self.monitoring_collection.insert_one(document)
            logger.info(
                f"MongoAdapter saved monitoring data for generation {generation}, "
                f"ID: {result.inserted_id}"
            )
        except Exception as e:
            logger.error(
                f"MongoAdapter failed to save monitoring data for generation {generation}: {e}"
            )
            raise

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """
        保存单代进化结果（实现BaseAdapter接口）

        Args:
            generation_data: 包含代数、最佳策略和种群数据的字典

        Returns:
            str: 保存记录的唯一标识符
        """
        try:
            document = {**generation_data, "timestamp": datetime.utcnow()}
            result = self.collection.insert_one(document)
            logger.info(f"MongoAdapter saved generation results, ID: {result.inserted_id}")
            return str(result.inserted_id)
        except Exception as e:
            logger.error(f"MongoAdapter failed to save generation results: {e}")
            raise

    def get_monitoring_history(
        self,
        trader_type: str | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        获取监控历史数据（实现BaseAdapter接口）

        Args:
            trader_type: 交易者类型过滤
            start_generation: 起始代数
            end_generation: 结束代数

        Returns:
            List[Dict[str, Any]]: 监控历史数据列表
        """
        try:
            query = {}
            if start_generation is not None:
                query["generation"] = {"$gte": start_generation}
            if end_generation is not None:
                if "generation" in query:
                    query["generation"]["$lte"] = end_generation
                else:
                    query["generation"] = {"$lte": end_generation}

            cursor = self.monitoring_collection.find(query).sort("generation", 1)
            results = list(cursor)

            # 如果指定了trader_type，过滤结果
            if trader_type:
                filtered_results = []
                for result in results:
                    if trader_type in result.get("metrics", {}):
                        filtered_results.append(result)
                results = filtered_results

            logger.info(f"MongoAdapter retrieved {len(results)} monitoring records")
            return results
        except Exception as e:
            logger.error(f"MongoAdapter failed to retrieve monitoring history: {e}")
            raise

    def get_generation_results(
        self, generation: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """
        获取进化结果数据（实现BaseAdapter接口）

        Args:
            generation: 指定代数，None表示获取所有
            limit: 限制返回数量

        Returns:
            List[Dict[str, Any]]: 进化结果数据列表
        """
        try:
            query = {}
            if generation is not None:
                query["generation"] = generation

            cursor = self.collection.find(query).sort("generation", -1)
            if limit:
                cursor = cursor.limit(limit)

            results = list(cursor)
            logger.info(f"MongoAdapter retrieved {len(results)} generation results")
            return results
        except Exception as e:
            logger.error(f"MongoAdapter failed to retrieve generation results: {e}")
            raise

    def save_generation_results_legacy(self, generation_data: dict[str, Any]) -> ObjectId:
        """
        保存单代结果到MongoDB（兼容性方法）

        Args:
            generation_data (dict):
                包含代数、最佳策略和种群数据的字典

        Returns:
            ObjectId: 插入文档的ID
        """
        try:
            document = {**generation_data, "timestamp": datetime.utcnow()}
            result = self.collection.insert_one(document)
            logger.info(
                f"MongoAdapter saved generation data for generation "
                f"{generation_data.get('generation', 'unknown')}, ID: {result.inserted_id}"
            )
            return result.inserted_id
        except Exception as e:
            logger.error(f"MongoAdapter failed to save generation data: {e}")
            raise

    def close(self) -> None:
        """
        关闭数据库连接
        """
        self.client.close()
