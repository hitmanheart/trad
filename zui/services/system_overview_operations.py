"""
文件路径：zui/services/system_overview_operations.py
文件名：system_overview_operations.py
文件职责：为系统总览页面提供索引刷新、训练活动和服务治理 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from typing import Any


def ServiceOrchestrator(*args: Any, **kwargs: Any) -> Any:
    from zservices.governance.service_orchestrator import ServiceOrchestrator as _ServiceOrchestrator

    return _ServiceOrchestrator(*args, **kwargs)


def build_trad_data_asset_documents(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
    from zservices.data.trad_data_asset_index.index_service import (
        build_trad_data_asset_documents as _build_trad_data_asset_documents,
    )

    return _build_trad_data_asset_documents(*args, **kwargs)


def generate_context_hub_manifest(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from zservices.preflight.asset_manifest.index_service import (
        generate_context_hub_manifest as _generate_context_hub_manifest,
    )

    return _generate_context_hub_manifest(*args, **kwargs)


def get_context_hub_mongo_collection(*args: Any, **kwargs: Any) -> Any:
    from zservices.preflight.context_hub_mongo.index_service import (
        get_context_hub_mongo_collection as _get_context_hub_mongo_collection,
    )

    return _get_context_hub_mongo_collection(*args, **kwargs)


def get_service_factory() -> Any:
    from zservices.governance.service_factory import get_service_factory as _get_service_factory

    return _get_service_factory()


def get_trad_data_asset_index_collection(*args: Any, **kwargs: Any) -> Any:
    from zservices.data.trad_data_asset_index.index_service import (
        get_trad_data_asset_index_collection as _get_trad_data_asset_index_collection,
    )

    return _get_trad_data_asset_index_collection(*args, **kwargs)


def list_active_training_tasks() -> list[dict[str, Any]]:
    from zservices.training.training_activity_runtime import list_active_training_tasks as _list_active_training_tasks

    return _list_active_training_tasks()


def query_context_hub_mongo_index(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
    from zservices.preflight.context_hub_mongo.index_service import (
        query_context_hub_mongo_index as _query_context_hub_mongo_index,
    )

    return _query_context_hub_mongo_index(*args, **kwargs)


def summarize_trad_data_asset_index(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from zservices.data.trad_data_asset_index.index_service import (
        summarize_trad_data_asset_index as _summarize_trad_data_asset_index,
    )

    return _summarize_trad_data_asset_index(*args, **kwargs)

__all__ = [
    "ServiceOrchestrator",
    "build_trad_data_asset_documents",
    "generate_context_hub_manifest",
    "get_context_hub_mongo_collection",
    "get_service_factory",
    "get_trad_data_asset_index_collection",
    "list_active_training_tasks",
    "query_context_hub_mongo_index",
    "summarize_trad_data_asset_index",
]
