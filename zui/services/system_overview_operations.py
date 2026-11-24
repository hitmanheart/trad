"""
文件路径：zui/services/system_overview_operations.py
文件名：system_overview_operations.py
文件职责：为系统总览页面提供索引刷新、训练活动和服务治理 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _dict_rows_or_empty(value: object) -> JsonRows:
    if not isinstance(value, list):
        return []
    return [_dict_or_empty(item) for item in value if isinstance(item, dict)]


class _ServiceOrchestratorLike(Protocol):
    def get_orchestration_status(self) -> object: ...


class _CloseableClientLike(Protocol):
    def close(self) -> None: ...


def ServiceOrchestrator(*args: object, **kwargs: object) -> _ServiceOrchestratorLike:
    from zservices.governance.service_orchestrator import ServiceOrchestrator as _ServiceOrchestrator

    factory = cast(Callable[..., _ServiceOrchestratorLike], _ServiceOrchestrator)
    return factory(*args, **kwargs)


def build_trad_data_asset_documents(*args: object, **kwargs: object) -> JsonRows:
    from zservices.data.trad_data_asset_index.index_service import (
        build_trad_data_asset_documents as _build_trad_data_asset_documents,
    )

    builder = cast(Callable[..., object], _build_trad_data_asset_documents)
    return _dict_rows_or_empty(builder(*args, **kwargs))


def describe_exit_order_formation(*, order_count: object, missing_count: object) -> str:
    from zservices.trading.promotion_evidence_readout_helpers import (
        describe_exit_order_formation as describe,
    )

    return describe(order_count=order_count, missing_count=missing_count)


def generate_context_hub_manifest(*args: object, **kwargs: object) -> JsonDict:
    from zservices.preflight.asset_manifest.index_service import (
        generate_context_hub_manifest as _generate_context_hub_manifest,
    )

    generator = cast(Callable[..., object], _generate_context_hub_manifest)
    return _dict_or_empty(generator(*args, **kwargs))


def get_context_hub_mongo_collection(
    *args: object,
    **kwargs: object,
) -> tuple[_CloseableClientLike, object]:
    from zservices.preflight.context_hub_mongo.index_service import (
        get_context_hub_mongo_collection as _get_context_hub_mongo_collection,
    )

    getter = cast(Callable[..., tuple[_CloseableClientLike, object]], _get_context_hub_mongo_collection)
    return getter(*args, **kwargs)


def get_service_factory() -> object:
    from zservices.governance.service_factory import resolve_service_factory

    return resolve_service_factory()


def get_trad_data_asset_index_collection(
    *args: object,
    **kwargs: object,
) -> tuple[_CloseableClientLike, object]:
    from zservices.data.trad_data_asset_index.index_service import (
        get_trad_data_asset_index_collection as _get_trad_data_asset_index_collection,
    )

    getter = cast(Callable[..., tuple[_CloseableClientLike, object]], _get_trad_data_asset_index_collection)
    return getter(*args, **kwargs)


def list_active_training_tasks() -> JsonRows:
    from zservices.training.training_activity_runtime import list_active_training_tasks as _list_active_training_tasks

    return _dict_rows_or_empty(_list_active_training_tasks())


def query_context_hub_mongo_index(*args: object, **kwargs: object) -> JsonRows:
    from zservices.preflight.context_hub_mongo.index_service import (
        query_context_hub_mongo_index as _query_context_hub_mongo_index,
    )

    query = cast(Callable[..., object], _query_context_hub_mongo_index)
    return _dict_rows_or_empty(query(*args, **kwargs))


def summarize_trad_data_asset_index(*args: object, **kwargs: object) -> JsonDict:
    from zservices.data.trad_data_asset_index.index_service import (
        summarize_trad_data_asset_index as _summarize_trad_data_asset_index,
    )

    summarize = cast(Callable[..., object], _summarize_trad_data_asset_index)
    return _dict_or_empty(summarize(*args, **kwargs))

__all__ = [
    "ServiceOrchestrator",
    "build_trad_data_asset_documents",
    "describe_exit_order_formation",
    "generate_context_hub_manifest",
    "get_context_hub_mongo_collection",
    "get_service_factory",
    "get_trad_data_asset_index_collection",
    "list_active_training_tasks",
    "query_context_hub_mongo_index",
    "summarize_trad_data_asset_index",
]
