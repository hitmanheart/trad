"""
高级持久化服务 ResultPersistence

说明:
- 为自动生成系统提供统一的结果持久化服务入口。
- 这是一个轻量的占位实现，默认使用 MongoPersistenceAdapter，
  如果需要可替换为 FileSystemAdapter。
"""

from __future__ import annotations

from typing import Any

from .base_adapter import BaseAdapter, PersistenceError
from .mongo_adapter import MongoPersistenceAdapter


class ResultPersistence:
    """结果持久化服务(占位实现)

    提供统一的持久化入口，内部使用适配器完成具体持久化逻辑。
    当前默认适配器为 MongoPersistenceAdapter，占位实现不依赖外部数据库。
    """

    def __init__(self, adapter: BaseAdapter | None = None) -> None:
        self.adapter: BaseAdapter = adapter or MongoPersistenceAdapter()

    # ---- 对外暴露的简化方法 ----
    def save_monitoring(self, data: dict[str, Any]) -> str:
        return self.adapter.save_monitoring_data(data)

    def save_generation(self, generation_data: dict[str, Any]) -> str:
        return self.adapter.save_generation_results(generation_data)

    def list_generations(self, run_id: str | None = None) -> list[dict[str, Any]]:
        return self.adapter.get_generation_results(run_id=run_id)

    def list_monitoring(self, limit: int | None = None) -> list[dict[str, Any]]:
        return self.adapter.get_monitoring_history(limit=limit)

    def close(self) -> None:
        self.adapter.close()


__all__ = ["ResultPersistence", "PersistenceError"]
