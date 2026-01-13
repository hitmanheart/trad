import json
import logging
import os
import warnings
from collections import Counter
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from bson.objectid import ObjectId
from pymongo import MongoClient

from zinfra.utils.legacy_fallback_evidence import write_legacy_fallback_evidence

from .base_adapter import BaseAdapter, PersistenceError

_logger = logging.getLogger(__name__)

_INVALID_OBJECT_ID_FALLBACKS: Counter[str] = Counter()


def _invalid_object_id_counts() -> dict[str, int]:
    return {str(k): int(v) for k, v in dict(_INVALID_OBJECT_ID_FALLBACKS).items()}


def _record_invalid_object_id(*, kind: str, raw_value: str, exc: Exception) -> None:
    _INVALID_OBJECT_ID_FALLBACKS[str(kind)] += 1
    kind_count = _INVALID_OBJECT_ID_FALLBACKS[str(kind)]

    if kind_count == 1 or (kind_count % 10 == 0):
        write_legacy_fallback_evidence(
            module_key="autogen.persistence.mongo_adapter.invalid_object_id_fallbacks",
            counters=_invalid_object_id_counts(),
            runtime_dir=None,
        )

    if kind_count == 1:
        _logger.warning(
            "MongoPersistenceAdapter 收到非法 ObjectId 输入，已按兼容语义降级为“无数据”返回（首次告警）: kind=%s raw=%r err=%s",
            kind,
            raw_value,
            exc,
        )
    else:
        _logger.debug(
            "MongoPersistenceAdapter 收到非法 ObjectId 输入，已降级为“无数据”返回: kind=%s raw=%r count=%d err=%s",
            kind,
            raw_value,
            int(kind_count),
            exc,
        )


class MongoPersistenceAdapter(BaseAdapter):
    """用于将进化算法的结果持久化到 MongoDB 的适配器。"""

    def __init__(
        self,
        connection_string=None,
        database_name="autogen_results",
        collection_name="generations",
        db_name=None,
    ):
        """初始化 MongoDB 连接。
        Args:
            connection_string (str, optional): MongoDB连接字符串，如果提供则使用此连接
            database_name (str): 数据库名称（新参数名）
            collection_name (str): 集合名称
            db_name (str, optional): 数据库名称（向后兼容的旧参数名）
        """
        # 向后兼容：如果提供了db_name，使用它作为database_name
        if db_name is not None:
            if database_name != db_name:
                _logger.warning(
                    "MongoPersistenceAdapter: db_name(legacy)=%r overrides database_name=%r",
                    db_name,
                    database_name,
                )
            database_name = db_name

        if connection_string:
            self.client = MongoClient(connection_string)
        else:
            mongo_host = os.getenv("MONGO_HOST", "mongo")
            mongo_port = int(os.getenv("MONGO_PORT", 27017))
            self.client = MongoClient(mongo_host, mongo_port)

        self.db = self.client[database_name]
        self.collection = self.db[collection_name]

    def save_monitoring_data(self, data: dict[str, Any]) -> str:
        """保存监控数据到MongoDB

        Args:
            data: 监控数据字典

        Returns:
            str: 保存记录的ObjectId字符串

        """
        try:
            # 准备保存的数据
            save_data = {
                "type": "monitoring",
                "timestamp": datetime.utcnow(),
                "data": self._prepare_for_mongo(data),
            }

            result = self.collection.insert_one(save_data)
            return str(result.inserted_id)

        except Exception as e:
            raise PersistenceError(f"Failed to save monitoring data: {e}", e) from e

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """将单代的结果保存到 MongoDB。
        Args:
            generation_data (dict): 包含代数、最佳策略和种群数据的字典。
        Returns:
            str: 插入文档的ObjectId字符串。
        """
        try:
            # 为MongoDB准备数据，确保所有数据都是可序列化的
            data_to_insert = self._prepare_for_mongo(generation_data)
            data_to_insert["saved_at"] = datetime.utcnow()
            result = self.collection.insert_one(data_to_insert)
            return str(result.inserted_id)
        except Exception as e:
            raise PersistenceError(f"Failed to save generation results: {e}", e) from e

    def get_monitoring_history(
        self,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """获取监控历史数据

        Args:
            start_time: 开始时间 (ISO格式字符串)
            end_time: 结束时间 (ISO格式字符串)
            limit: 返回记录数量限制

        Returns:
            List[Dict]: 监控数据列表

        """
        try:
            query: dict[str, Any] = {"type": "monitoring"}

            # 构建时间范围查询
            if start_time or end_time:
                time_query: dict[str, Any] = {}
                if start_time:
                    time_query["$gte"] = datetime.fromisoformat(start_time)
                if end_time:
                    time_query["$lte"] = datetime.fromisoformat(end_time)
                query["timestamp"] = time_query

            cursor = self.collection.find(query).sort("timestamp", 1)
            if limit:
                cursor = cursor.limit(limit)

            return list(cursor)

        except Exception as e:
            raise PersistenceError(f"Failed to get monitoring history: {e}", e) from e

    def get_generation_results(
        self,
        run_id: str | None = None,
        generation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """获取代际进化结果

        Args:
            run_id: 运行标识符
            generation_id: 代际标识符

        Returns:
            List[Dict]: 代际结果列表

        """
        try:
            query: dict[str, Any] = {}

            if generation_id:
                # 按generation_id查询
                try:
                    query["_id"] = ObjectId(generation_id)
                except Exception as e:
                    _record_invalid_object_id(
                        kind="generation_id",
                        raw_value=str(generation_id),
                        exc=e,
                    )
                    return []
            elif run_id:
                # 按run_id查询
                query["run_id"] = run_id

            # 排除监控数据
            query["type"] = {"$ne": "monitoring"}

            return list(self.collection.find(query).sort("saved_at", 1))

        except Exception as e:
            raise PersistenceError(f"Failed to get generation results: {e}", e) from e

    def get_all_runs(self):
        """获取所有进化运行的摘要列表。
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
                },
            },
        ]
        runs = list(self.collection.aggregate(pipeline))
        return runs

    def get_generations_by_run_id(self, run_id):
        """根据 run_id 获取所有代。"""
        return list(self.collection.find({"run_id": run_id}))

    def get_best_strategy_by_generation_id(self, generation_id):
        """根据 generation_id 获取最佳策略。"""
        try:
            object_id = ObjectId(generation_id)
        except Exception as e:
            _record_invalid_object_id(
                kind="best_strategy_generation_id",
                raw_value=str(generation_id),
                exc=e,
            )
            return None
        generation = self.collection.find_one({"_id": object_id})
        return generation.get("best_strategy") if generation else None

    def _prepare_for_mongo(self, data):
        """递归清理数据，以便安全地存入 MongoDB。
        - 将numpy类型转换为python原生类型。
        - 将无法直接序列化的对象转换为字符串。
        """
        if isinstance(data, dict):
            return {key: self._prepare_for_mongo(value) for key, value in data.items()}
        if isinstance(data, list):
            return [self._prepare_for_mongo(item) for item in data]
        if hasattr(data, "to_dict"):
            # 如果对象有 to_dict 方法，使用它
            return self._prepare_for_mongo(data.to_dict())
        if isinstance(data, (np.integer, np.floating, np.bool_)):
            return data.item()
        if isinstance(data, (np.ndarray, pd.Series)):
            return data.tolist()
        if isinstance(data, (datetime, ObjectId)):
            return data
        # 对于其他无法处理的类型，转换为字符串
        try:
            json.dumps(data)
            return data
        except (TypeError, OverflowError):
            return str(data)

    def close(self) -> None:
        """关闭 MongoDB 连接。"""
        try:
            self.client.close()
        except Exception as e:
            raise PersistenceError(f"Failed to close MongoDB connection: {e}", e) from e


def __getattr__(name: str):  # pragma: no cover
    if name != "MongoAdapter":
        raise AttributeError(name)

    warnings.warn(
        "autogen.persistence.mongo_adapter.MongoAdapter 是迁移期兼容别名；请迁移为 MongoPersistenceAdapter。",
        DeprecationWarning,
        stacklevel=2,
    )
    return MongoPersistenceAdapter


def __dir__() -> list[str]:  # pragma: no cover
    return sorted(set(globals().keys()) | {"MongoAdapter"})
