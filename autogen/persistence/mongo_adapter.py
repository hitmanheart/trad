import json
import os
from datetime import datetime

import numpy as np
import pandas as pd
from bson.objectid import ObjectId
from pymongo import MongoClient


class MongoPersistenceAdapter:
    """
    用于将进化算法的结果持久化到 MongoDB 的适配器。
    """

    def __init__(self, db_name="autogen_results", collection_name="generations"):
        """
        初始化 MongoDB 连接。
        Args:
            db_name (str): 数据库名称。
            collection_name (str): 集合名称。
        """
        mongo_host = os.getenv("MONGO_HOST", "mongo")
        mongo_port = int(os.getenv("MONGO_PORT", 27017))
        self.client = MongoClient(mongo_host, mongo_port)
        self.db = self.client[db_name]
        self.collection = self.db[collection_name]

    def save_generation_results(self, generation_data):
        """
        将单代的结果保存到 MongoDB。
        Args:
            generation_data (dict): 包含代数、最佳策略和种群数据的字典。
        Returns:
            ObjectId: 插入文档的 ID。
        """
        # 为MongoDB准备数据，确保所有数据都是可序列化的
        data_to_insert = self._prepare_for_mongo(generation_data)
        data_to_insert["saved_at"] = datetime.utcnow()
        result = self.collection.insert_one(data_to_insert)
        return result.inserted_id

    def get_all_runs(self):
        """
        获取所有进化运行的摘要列表。
        一个"运行"由具有相同 `run_id` 的所有代组成。
        """
        pipeline = [
            {"$match": {"run_id": {"$ne": None}}},
            {"$sort": {"saved_at": 1}},  # 按时间排序，以确定首次运行时间
            {
                "$group": {
                    "_id": "$run_id",
                    "start_time": {"$first": "$saved_at"},
                    "generation_count": {"$sum": 1},
                }
            },
            {
                "$project": {
                    "run_id": "$_id",
                    "start_time": "$start_time",
                    "generation_count": "$generation_count",
                    "_id": 0,
                }
            },
        ]
        runs = list(self.collection.aggregate(pipeline))
        return runs

    def get_generations_by_run_id(self, run_id):
        """
        根据 run_id 获取所有代。
        """
        return list(self.collection.find({"run_id": run_id}))

    def get_best_strategy_by_generation_id(self, generation_id):
        """
        根据 generation_id 获取最佳策略。
        """
        try:
            object_id = ObjectId(generation_id)
        except Exception:
            return None
        generation = self.collection.find_one({"_id": object_id})
        return generation.get("best_strategy") if generation else None

    def _prepare_for_mongo(self, data):
        """
        递归清理数据，以便安全地存入 MongoDB。
        - 将numpy类型转换为python原生类型。
        - 将无法直接序列化的对象转换为字符串。
        """
        if isinstance(data, dict):
            return {key: self._prepare_for_mongo(value) for key, value in data.items()}
        elif isinstance(data, list):
            return [self._prepare_for_mongo(item) for item in data]
        elif hasattr(data, "to_dict"):
            # 如果对象有 to_dict 方法，使用它
            return self._prepare_for_mongo(data.to_dict())
        elif isinstance(data, (np.integer, np.floating, np.bool_)):
            return data.item()
        elif isinstance(data, (np.ndarray, pd.Series)):
            return data.tolist()
        elif isinstance(data, (datetime, ObjectId)):
            return data
        else:
            # 对于其他无法处理的类型，转换为字符串
            try:
                json.dumps(data)
                return data
            except (TypeError, OverflowError):
                return str(data)

    def close(self):
        """
        关闭 MongoDB 连接。
        """
        self.client.close()
