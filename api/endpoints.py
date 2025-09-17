from fastapi import APIRouter, Depends, HTTPException

from api.models.evolution_models import EvolutionRun, Generation, Strategy
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter

router = APIRouter()


# 模块级单例变量，避免在函数参数默认值中调用函数
_db_adapter_singleton = None


def get_db_adapter():
    """获取MongoDB适配器实例"""
    global _db_adapter_singleton
    if _db_adapter_singleton is None:
        _db_adapter_singleton = MongoPersistenceAdapter()

    try:
        yield _db_adapter_singleton
    finally:
        if _db_adapter_singleton:
            _db_adapter_singleton.close()


@router.get("/runs", response_model=list[EvolutionRun])
def get_all_runs(db: MongoPersistenceAdapter = Depends(get_db_adapter)):
    """获取所有进化运行的列表。"""

    runs = db.get_all_runs()
    if not runs:
        raise HTTPException(status_code=404, detail="No evolution runs found")
    return runs


@router.get("/runs/{run_id}/generations", response_model=list[Generation])
def get_generations_for_run(run_id: str, db: MongoPersistenceAdapter = Depends(get_db_adapter)):
    """获取特定进化运行的所有代。"""

    generations = db.get_generations_by_run_id(run_id)
    if not generations:
        raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
    return generations


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(
    generation_id: str, db: MongoPersistenceAdapter = Depends(get_db_adapter)
):
    """获取特定代的最佳策略。"""

    strategy = db.get_best_strategy_by_generation_id(generation_id)
    if not strategy:
        raise HTTPException(
            status_code=404, detail=f"No strategy found for generation_id {generation_id}"
        )
    return strategy
