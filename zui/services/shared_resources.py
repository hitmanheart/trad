"""Shared resource factories for UI layer."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar, cast

import streamlit as st

R = TypeVar("R")
R_co = TypeVar("R_co", covariant=True)


class _ContainerLike(Protocol):
    def get(self, key: str) -> object: ...

    def try_resolve(self, key: object) -> object | None: ...


class _CacheDecorator(Protocol):
    def __call__(
        self,
        *_args: object,
        **_kwargs: object,
    ) -> Callable[[Callable[..., R]], Callable[..., R]]: ...


class _ClearableCallable(Protocol[R_co]):
    clear: Callable[[], None]

    def __call__(self, *args: object, **kwargs: object) -> R_co: ...

_cache_resource = getattr(st, "cache_resource", None) or getattr(st, "cache_data", None)


def _noop_cache_decorator(
    *_args: object,
    **_kwargs: object,
) -> Callable[[Callable[..., R]], Callable[..., R]]:
    def decorator(func: Callable[..., R]) -> Callable[..., R]:
        def wrapper(*args: object, **kwargs: object) -> R:
            return func(*args, **kwargs)

        def clear() -> None:
            return None

        clearable_wrapper = cast(_ClearableCallable[R], wrapper)
        clearable_wrapper.clear = clear
        return wrapper

    return decorator


cache_resource = cast(_CacheDecorator, _cache_resource or _noop_cache_decorator)
_di_container_provider: Callable[[], _ContainerLike] | None = None


def configure_di_container(provider: Callable[[], _ContainerLike]) -> None:
    """Configure the UI container provider from the Web composition entrypoint."""
    global _di_container_provider
    _di_container_provider = provider


def clear_configured_di_container_for_tests() -> None:
    """Clear the UI container provider for test isolation only."""
    global _di_container_provider
    _di_container_provider = None


def _get_container() -> _ContainerLike:
    return get_di_container()


@cache_resource(show_spinner=False)
def get_di_container() -> _ContainerLike:
    """Return the container configured by the Web composition entrypoint."""
    provider = _di_container_provider
    if provider is None:
        raise RuntimeError("Web UI DI 尚未初始化")
    return provider()


@cache_resource(show_spinner=False)
def get_unified_config_manager() -> object:
    """Return a shared UnifiedConfigManagerV2 instance via DI container."""
    container = _get_container()
    try:
        # 尝试从DI容器获取
        return container.get("IConfigManager")
    except (ValueError, KeyError):
        # 降级到直接导入
        from config.unified_config_v2 import _unified_config_manager

        return _unified_config_manager


@cache_resource(show_spinner=False)
def get_catalog_service() -> object:
    """Return a shared CatalogService instance via DI container."""
    container = _get_container()
    return container.get("ICatalogService")


@cache_resource(show_spinner=False)
def get_gap_analysis_service() -> object:
    """Return the composition-root-owned GapAnalysisService instance."""
    from zservices.data.gap_analysis_service import get_gap_analysis_service as resolve_gap_service

    return resolve_gap_service()


@cache_resource(show_spinner=False)
def get_catalog_ui_service() -> object:
    """Return a shared CatalogUIDataService instance."""
    from zui.services.catalog_ui_data_service import CatalogUIDataService

    # UI 层 Catalog 展示不依赖缺口分析服务；避免引入较重依赖链路与隐式回退。
    return CatalogUIDataService(get_catalog_service())


@cache_resource(show_spinner=False)
def get_catalog_display() -> object:
    """Return a shared CatalogDataStatusDisplay instance."""
    from zui.components.catalog_data_status_display import CatalogDataStatusDisplay

    return CatalogDataStatusDisplay()


@cache_resource(show_spinner=False)
def get_service_orchestrator() -> object:
    """Return a shared ServiceOrchestrator instance via DI container."""
    container = _get_container()
    try:
        # 尝试从DI容器获取
        return container.get("ISystemStatus")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.governance.service_factory import resolve_service_factory
        from zservices.governance.service_orchestrator import ServiceOrchestrator
    return ServiceOrchestrator(service_factory=resolve_service_factory())


@cache_resource(show_spinner=False)
def get_data_status_checker_service() -> object:
    """Return a shared DataStatusChecker instance via DI container."""
    container = _get_container()
    try:
        # 尝试从DI容器获取
        return container.get("IDataStatusChecker")
    except (ValueError, KeyError):
        # 降级到直接创建
        from zservices.monitoring.data_status_checker import DataStatusChecker

        return DataStatusChecker()


@cache_resource(show_spinner=False)
def get_unified_data_downloader() -> object:
    """Return a shared UnifiedDataDownloadService instance via DI container.

    Note: historical name kept for UI backward-compat; callers should treat the
    returned object as the unified download *service* (not the legacy shim).
    """
    from zservices.data.download_facade import get_unified_data_download_service

    return get_unified_data_download_service()


def resolve_shared_refresh_manager(refresh_manager: object | None = None) -> object:
    """Resolve UI refresh manager through web_performance DI lifecycle."""
    if refresh_manager is not None:
        return refresh_manager

    from zinfra.web_performance import get_unified_refresh_manager
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        "zui.services.shared_resources.RefreshManager",
        get_unified_refresh_manager,
    )


@cache_resource(show_spinner=False)
def get_refresh_manager() -> object:
    """Return the shared refresh manager from unified web performance architecture."""
    return resolve_shared_refresh_manager()
