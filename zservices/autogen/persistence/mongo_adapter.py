"""
MongoDB 持久化适配器占位实现

说明:
- 为了修复 API 启动时的模块导入错误，提供一个最小可运行的
  MongoPersistenceAdapter 实现，统一接口但不依赖外部数据库。
- 如需接入真正的 MongoDB，请在此类中补充 PyMongo 连接与读写逻辑。

当前行为:
- 所有读取方法返回空结果，写入方法返回生成的占位 ID。
- 这样可以保证 API 服务正常启动并通过健康检查，不影响开发流程。
"""

from __future__ import annotations

import uuid
from typing import Any

from zinfra.config.mongo_settings import resolve_mongo_uri

from .base_adapter import BaseAdapter, PersistenceError


class MongoPersistenceAdapter(BaseAdapter):
    """MongoDB 持久化适配器的最小实现

    注意: 这是一个占位实现，用于避免导入错误导致 API 无法启动。
    如需真实的数据库读写，请将内部逻辑替换为 PyMongo 实现。
    """

    def __init__(
        self,
        connection_string: str | None = None,
        database_name: str | None = None,
        collection_name: str | None = None,
    ) -> None:
        self.connection_string = connection_string or resolve_mongo_uri(
            default="mongodb://localhost:27017"
        )
        self.database_name = database_name or "evolution_data"
        self.collection_name = collection_name or "runs"
        # 占位存储(内存)，仅用于最小运行
        self._monitoring_buffer: list[dict[str, Any]] = []
        self._generation_buffer: list[dict[str, Any]] = []

    # ---- BaseAdapter 标准接口 ----
    def save_monitoring_data(self, data: dict[str, Any]) -> str:
        try:
            record_id = str(uuid.uuid4())
            self._monitoring_buffer.append({"id": record_id, "data": data})
            return record_id
        except Exception as e:
            raise PersistenceError("Failed to save monitoring data", e) from e

    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        try:
            record_id = str(uuid.uuid4())
            self._generation_buffer.append({"id": record_id, "data": generation_data})
            return record_id
        except Exception as e:
            raise PersistenceError("Failed to save generation results", e) from e

    def get_monitoring_history(
        self, start_time: str | None = None, end_time: str | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        # 占位实现: 不做时间过滤
        results = list(self._monitoring_buffer)
        return results[: limit or len(results)]

    def get_generation_results(
        self, run_id: str | None = None, generation_id: str | None = None
    ) -> list[dict[str, Any]]:
        # 占位实现: 简单返回全部
        results = list(self._generation_buffer)
        if generation_id:
            results = [r for r in results if r.get("id") == generation_id]
        return results

    def close(self) -> None:  # noqa: D401 - 简单实现无需文档字符串
        # 占位实现: 无需清理
        pass

    # ---- 适配器扩展方法(API 侧使用) ----
    def get_all_runs(self) -> list[dict[str, Any]]:
        """返回所有运行记录(占位实现)"""
        return []

    def get_generations_by_run_id(self, run_id: str) -> list[dict[str, Any]]:
        """根据 run_id 返回世代列表(占位实现)"""
        return []

    def get_best_strategy_by_generation_id(self, generation_id: str) -> dict[str, Any] | None:
        """根据 generation_id 返回最佳策略(占位实现)"""
        return None


__all__ = ["MongoPersistenceAdapter", "PersistenceError"]
