"""MongoDB 持久化适配器，为zapi提供MongoDB持久化功能的适配器模块"""

from datetime import datetime
from typing import Any

from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, resolve_mongo_uri
from zservices.autogen.persistence import MongoPersistenceAdapter as BaseMongoPersistenceAdapter


class MongoPersistenceAdapter(BaseMongoPersistenceAdapter):
    """扩展MongoDB持久化适配器,提供API数据格式转换"""

    def get_all_runs(self) -> list[dict[str, Any]]:
        """获取进化运行记录,返回API格式数据"""
        try:
            runs = super().get_all_runs()
            # 转换为API期望格式
            api_runs = []
            for run in runs:
                api_run = {
                    "run_id": run.get("run_id", ""),
                    "start_time": run.get("start_time", datetime.utcnow()),
                    "end_time": None,  # 暂时设为None,可以后续扩展
                    "status": "completed",  # 默认状态
                    "generations": [],  # 空列表,可以通过其他API获取
                }
                api_runs.append(api_run)
            return api_runs
        except Exception:
            # 如果数据库连接失败或没有数据,返回空列表
            return []

    def get_generations_by_run_id(self, run_id: str) -> list[dict[str, Any]]:
        """根据run_id获取世代,返回API格式数据"""
        try:
            generations = super().get_generations_by_run_id(run_id)
            # 转换为API期望格式
            api_generations = []
            for gen in generations:
                api_gen = {
                    "generation_id": str(gen.get("_id", "")),
                    "run_id": gen.get("run_id", run_id),
                    "generation_number": gen.get("generation", 0),
                    "strategies": gen.get("strategies", []),
                }
                api_generations.append(api_gen)
            return api_generations
        except Exception:
            # 如果数据库连接失败或没有数据,返回空列表
            return []

    def get_best_strategy_by_generation_id(self, generation_id: str) -> dict[str, Any] | None:
        """根据generation_id获取最佳策略,返回API格式数据"""
        try:
            strategy = super().get_best_strategy_by_generation_id(generation_id)
            if not strategy:
                return None
            # 转换为API期望格式
            api_strategy = {
                "strategy_id": strategy.get("strategy_id", ""),
                "code": strategy.get("code", ""),
                "fitness": strategy.get("fitness", 0.0),
                "metrics": strategy.get("metrics", {}),
            }
            return api_strategy
        except Exception:
            # 如果数据库连接失败或没有数据,返回None
            return None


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
