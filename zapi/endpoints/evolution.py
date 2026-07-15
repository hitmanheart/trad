from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import PyMongoError

from zapi.adapters.mongo_persistence import (
    EvolutionDatabaseUnavailableError,
    MongoPersistenceAdapter as _MongoPersistenceAdapter,
)
from zapi.models.evolution_models import EvolutionRun, Generation, Strategy
from zinfra.di.container import Container, DependencyResolutionError, LifecycleScope

router = APIRouter(prefix="/api/v1", tags=["evolution"])
EVOLUTION_DB_ADAPTER_DI_KEY = "zapi_evolution_db_adapter"
_db_adapter_provider: Callable[[], EvolutionDatabaseAdapter] | None = None


class EvolutionDatabaseAdapter(_MongoPersistenceAdapter):
    """Compatibility alias for legacy tests and patch points."""


RECOVERABLE_DB_INIT_EXCEPTIONS = (
    PyMongoError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)


def create_db_adapter() -> EvolutionDatabaseAdapter:
    """创建 evolution API DB adapter，供 zapi 组合根注册到 DI。"""
    return EvolutionDatabaseAdapter()


def register_evolution_api_dependencies(container: Container) -> None:
    """Register evolution API dependencies in the project DI container."""
    container.register(
        EVOLUTION_DB_ADAPTER_DI_KEY,
        create_db_adapter,
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )
    configure_db_adapter_provider(
        lambda: cast(EvolutionDatabaseAdapter, container.resolve(EVOLUTION_DB_ADAPTER_DI_KEY))
    )


def configure_db_adapter_provider(
    provider: Callable[[], EvolutionDatabaseAdapter],
) -> None:
    """Configure the endpoint dependency from the API composition root."""
    global _db_adapter_provider
    _db_adapter_provider = provider


def get_db_adapter() -> EvolutionDatabaseAdapter:
    """Return the adapter configured by the API composition root."""
    try:
        provider = _db_adapter_provider
        if provider is None:
            raise DependencyResolutionError(EVOLUTION_DB_ADAPTER_DI_KEY)
        return provider()
    except DependencyResolutionError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Evolution DB adapter is not registered in DI: {EVOLUTION_DB_ADAPTER_DI_KEY}",
        ) from exc
    except RECOVERABLE_DB_INIT_EXCEPTIONS as exc:  # pragma: no cover - 保护性转换为 HTTP 异常
        raise HTTPException(status_code=500, detail=str(exc)) from exc


def get_db() -> EvolutionDatabaseAdapter:
    """FastAPI 依赖注入入口（间接调用，便于 patch）。"""
    try:
        return get_db_adapter()
    except HTTPException:
        raise
    except RECOVERABLE_DB_INIT_EXCEPTIONS as exc:
        raise HTTPException(status_code=500, detail="Database connection failed") from exc


# 创建依赖注入类型名（在函数定义后注册，便于依赖覆盖）
DbDependency = Annotated["EvolutionDatabaseAdapter", Depends(get_db)]


def _database_unavailable_response() -> HTTPException:
    return HTTPException(status_code=503, detail="Evolution database unavailable")


@router.get("/", response_model=dict)
def root() -> dict[str, str]:
    """Root endpoint for API health check."""
    return {"message": "Evolution API is running", "version": "1.0.0"}


@router.get("/runs", response_model=list[EvolutionRun])
def get_all_runs(db: DbDependency) -> list[EvolutionRun]:
    """Get list of all evolution runs."""
    try:
        runs = db.get_all_runs()
    except EvolutionDatabaseUnavailableError as exc:
        raise _database_unavailable_response() from exc
    if not runs:
        raise HTTPException(status_code=404, detail="No evolution runs found")
    return [EvolutionRun.model_validate(run) for run in runs]


@router.get("/runs/{run_id}/generations", response_model=list[Generation])
def get_generations_for_run(run_id: str, db: DbDependency) -> list[Generation]:
    """Get all generations for a specific evolution run."""
    try:
        generations = db.get_generations_by_run_id(run_id)
    except EvolutionDatabaseUnavailableError as exc:
        raise _database_unavailable_response() from exc
    if not generations:
        raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
    return [Generation.model_validate(generation) for generation in generations]


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(generation_id: str, db: DbDependency) -> Strategy:
    """Get the best strategy for a specific generation."""
    try:
        strategy = db.get_best_strategy_by_generation_id(generation_id)
    except EvolutionDatabaseUnavailableError as exc:
        raise _database_unavailable_response() from exc
    if not strategy:
        raise HTTPException(
            status_code=404,
            detail=f"No best strategy found for generation_id {generation_id}",
        )
    return Strategy.model_validate(strategy)
