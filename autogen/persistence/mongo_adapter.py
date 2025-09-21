"""
MongoDB适配器，用于将进化结果保存到MongoDB数据库
"""

import logging
from typing import Any

from bson import ObjectId
from pymongo import MongoClient

logger = logging.getLogger(__name__)


class MongoAdapter:
    """
    MongoDB适配器，负责将进化结果保存到MongoDB数据库
    """

    def __init__(self, connection_string: str, database_name: str, collection_name: str):
        """
        初始化MongoDB适配器

        Args:
            connection_string: MongoDB连接字符串
            database_name: 数据库名称
            collection_name: 集合名称
        """
        self.client = MongoClient(connection_string)
        self.db = self.client[database_name]
        self.collection = self.db[collection_name]

    def save_generation_results(self, generation_data: dict[str, Any]) -> ObjectId:
        """
        保存单代结果到MongoDB

        Args:
            generation_data (dict):
                包含代数、最佳策略和种群数据的字典

        Returns:
            ObjectId: 插入文档的ID
        """
        try:
            result = self.collection.insert_one(generation_data)
            logger.info(
                f"Successfully saved generation {generation_data['generation']} "
                f"results to MongoDB with ID: {result.inserted_id}"
            )
            return result.inserted_id
        except Exception as e:
            logger.error(f"Failed to save generation results to MongoDB: {e}")
            raise

    def close(self) -> None:
        """
        关闭数据库连接
        """
        self.client.close()
