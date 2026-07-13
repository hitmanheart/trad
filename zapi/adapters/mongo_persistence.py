"""MongoDB 持久化适配器，为zapi提供MongoDB持久化功能的适配器模块"""

from typing import Any

from bson.errors import InvalidId
from bson.objectid import ObjectId
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from share.utils.utc_time import utc_now
from zapi.models.evolution_models import EvolutionRun, Generation, Strategy
from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, resolve_mongo_uri

RECOVERABLE_PERSISTENCE_EXCEPTIONS = (
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)
BACKEND_UNAVAILABLE_EXCEPTIONS = (PyMongoError, OSError)


class EvolutionDatabaseUnavailableError(RuntimeError):
    """MongoDB cannot currently serve Evolution API requests."""


class MongoPersistenceAdapter:
    """扩展MongoDB持久化适配器,提供API数据格式转换"""

    def __init__(
        self,
        connection_string: str | None = None,
        database_name: str = "autogen_results",
        collection_name: str = "generations",
    ) -> None:
        mongo_uri = connection_string or resolve_mongo_uri(default=DEFAULT_MONGO_URI)
        self.client: MongoClient[dict[str, Any]] = MongoClient(mongo_uri)
        self.db = self.client[database_name]
        self.collection = self.db[collection_name]

    def ping(self) -> None:
        """Verify the MongoDB dependency without querying Evolution records."""
        try:
            self.client.admin.command("ping")
        except BACKEND_UNAVAILABLE_EXCEPTIONS as exc:
            raise EvolutionDatabaseUnavailableError("MongoDB unavailable") from exc

    def get_all_runs(self) -> list[EvolutionRun]:
        """获取进化运行记录,返回API格式数据"""
        try:
            pipeline: list[dict[str, Any]] = [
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
            api_runs: list[EvolutionRun] = []
            for run in runs:
                api_runs.append(
                    EvolutionRun(
                        run_id=str(run.get("run_id", "")),
                        start_time=run.get("start_time", utc_now()),
                        end_time=None,
                        status="completed",
                        generations=[],
                    )
                )
            return api_runs
        except BACKEND_UNAVAILABLE_EXCEPTIONS as exc:
            raise EvolutionDatabaseUnavailableError("MongoDB unavailable") from exc
        except RECOVERABLE_PERSISTENCE_EXCEPTIONS:
            return []

    def get_generations_by_run_id(self, run_id: str) -> list[Generation]:
        """根据run_id获取世代,返回API格式数据"""
        try:
            generations = list(self.collection.find({"run_id": run_id}))
            api_generations: list[Generation] = []
            for gen in generations:
                generation_id = gen.get("_id")
                api_generations.append(
                    Generation(
                        generation_id=str(generation_id) if generation_id is not None else "",
                        run_id=str(gen.get("run_id", run_id)),
                        generation_number=int(gen.get("generation", 0)),
                        strategies=[
                            Strategy.model_validate(item) for item in gen.get("strategies", [])
                        ],
                    )
                )
            return api_generations
        except BACKEND_UNAVAILABLE_EXCEPTIONS as exc:
            raise EvolutionDatabaseUnavailableError("MongoDB unavailable") from exc
        except RECOVERABLE_PERSISTENCE_EXCEPTIONS:
            return []

    def get_best_strategy_by_generation_id(self, generation_id: str) -> Strategy | None:
        """根据generation_id获取最佳策略,返回API格式数据"""
        try:
            object_id = ObjectId(generation_id)
            generation = self.collection.find_one({"_id": object_id})
            strategy = generation.get("best_strategy") if generation else None
            if not strategy:
                return None
            return Strategy(
                strategy_id=str(strategy.get("strategy_id", "")),
                code=str(strategy.get("code", "")),
                fitness=float(strategy.get("fitness", 0.0)),
                metrics=dict(strategy.get("metrics", {})),
            )
        except InvalidId:
            return None
        except BACKEND_UNAVAILABLE_EXCEPTIONS as exc:
            raise EvolutionDatabaseUnavailableError("MongoDB unavailable") from exc
        except RECOVERABLE_PERSISTENCE_EXCEPTIONS:
            return None

    def close(self) -> None:
        try:
            self.client.close()
        except (PyMongoError, AttributeError, TypeError):
            pass


# 导出主要类和函数
__all__ = ["EvolutionDatabaseUnavailableError", "MongoPersistenceAdapter"]
