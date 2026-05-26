"""MongoDB 持久化适配器，为zapi提供MongoDB持久化功能的适配器模块"""

from datetime import datetime
from typing import Any

from bson.errors import InvalidId
from bson.objectid import ObjectId
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, resolve_mongo_uri

RECOVERABLE_PERSISTENCE_EXCEPTIONS = (
    PyMongoError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)



class MongoPersistenceAdapter:
    """扩展MongoDB持久化适配器,提供API数据格式转换"""

    def __init__(
        self,
        connection_string: str | None = None,
        database_name: str = "autogen_results",
        collection_name: str = "generations",
    ) -> None:
        mongo_uri = connection_string or resolve_mongo_uri(default=DEFAULT_MONGO_URI)
        self.client = MongoClient(mongo_uri)
        self.db = self.client[database_name]
        self.collection = self.db[collection_name]

    def get_all_runs(self) -> list[dict[str, Any]]:
        """获取进化运行记录,返回API格式数据"""
        try:
            pipeline = [
                {"$match": {"run_id": {"$ne": None}}},
                {"$sort": {"saved_at": 1}},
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
            # 转换为API期望格式
            api_runs = []
            for run in runs:
                api_run = {
                    "run_id": run.get("run_id", ""),
                    "start_time": run.get("start_time", datetime.utcnow()),
                    "end_time": None,
                    "status": "completed",
                    "generations": [],
                }
                api_runs.append(api_run)
            return api_runs
        except RECOVERABLE_PERSISTENCE_EXCEPTIONS:
            return []

    def get_generations_by_run_id(self, run_id: str) -> list[dict[str, Any]]:
        """根据run_id获取世代,返回API格式数据"""
        try:
            generations = list(self.collection.find({"run_id": run_id}))
            api_generations = []
            for gen in generations:
                generation_id = gen.get("_id")
                api_run = {
                    "generation_id": str(generation_id) if generation_id is not None else "",
                    "run_id": gen.get("run_id", run_id),
                    "generation_number": gen.get("generation", 0),
                    "strategies": gen.get("strategies", []),
                }
                api_generations.append(api_run)
            return api_generations
        except RECOVERABLE_PERSISTENCE_EXCEPTIONS:
            return []

    def get_best_strategy_by_generation_id(self, generation_id: str) -> dict[str, Any] | None:
        """根据generation_id获取最佳策略,返回API格式数据"""
        try:
            object_id = ObjectId(generation_id)
            generation = self.collection.find_one({"_id": object_id})
            strategy = generation.get("best_strategy") if generation else None
            if not strategy:
                return None
            return {
                "strategy_id": strategy.get("strategy_id", ""),
                "code": strategy.get("code", ""),
                "fitness": strategy.get("fitness", 0.0),
                "metrics": strategy.get("metrics", {}),
            }
        except (InvalidId, *RECOVERABLE_PERSISTENCE_EXCEPTIONS):
            return None

    def close(self) -> None:
        try:
            self.client.close()
        except (PyMongoError, AttributeError, TypeError):
            pass


# 全局单例实例
_db_adapter_instance = None


def get_db_adapter() -> MongoPersistenceAdapter:
    """获取数据库适配器实例(单例模式)

    Returns:
        MongoPersistenceAdapter: MongoDB持久化适配器实例

    """
    global _db_adapter_instance
    if _db_adapter_instance is None:
        mongo_uri = resolve_mongo_uri(default=DEFAULT_MONGO_URI)
        _db_adapter_instance = MongoPersistenceAdapter(
            connection_string=mongo_uri,
            database_name="evolution_data",
            collection_name="runs",
        )
    return _db_adapter_instance


# 导出主要类和函数
__all__ = ["MongoPersistenceAdapter", "get_db_adapter"]
