from fastapi import APIRouter, Depends, HTTPException

from api.models.evolution_models import EvolutionRun, Generation, Strategy
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter

router = APIRouter()


# 模块级单例变量，避免在函数参数默认值中调用函数
_db_adapter_singleton = None


def get_db_adapter():
    """获取数据库适配器的单例实例。

    使用模块级单例变量避免重复创建连接。
    """
    global _db_adapter_singleton
    if _db_adapter_singleton is None:
        _db_adapter_singleton = MongoPersistenceAdapter()
    return _db_adapter_singleton


# 创建依赖注入的单例变量
_db_dependency = Depends(get_db_adapter)


@router.get("/runs", response_model=list[EvolutionRun])
def get_all_runs(db: MongoPersistenceAdapter = _db_dependency):
    """获取所有进化运行的列表。"""
    runs = db.get_all_runs()
    if not runs:
        raise HTTPException(status_code=404, detail="No evolution runs found")
    return runs


@router.get("/runs/{run_id}/generations", response_model=list[Generation])
def get_generations_for_run(run_id: str, db: MongoPersistenceAdapter = _db_dependency):
    """获取特定进化运行的所有代。"""
    generations = db.get_generations_by_run_id(run_id)
    if not generations:
        raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
    return generations


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(
    generation_id: str, db: MongoPersistenceAdapter = _db_dependency
):
    """获取特定代的最佳策略。"""
    strategy = db.get_best_strategy_by_generation_id(generation_id)
    if not strategy:
        raise HTTPException(
            status_code=404, detail=f"No strategy found for generation_id {generation_id}"
        )
    return strategy
