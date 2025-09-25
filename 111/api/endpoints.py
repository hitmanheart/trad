from typing import List

from fastapi import APIRouter, HTTPException

from api.models.evolution_models import EvolutionRun, Generation, Strategy
from autogen.persistence.mongo_adapter import MongoPersistenceAdapter

router = APIRouter()


# 依赖注入，获取数据库适配器实例
def get_db_adapter():
    """获取MongoDB适配器实例"""
    db = MongoPersistenceAdapter()
    try:
        yield db
    finally:
        db.close()


@router.get("/runs", response_model=List[EvolutionRun])
def get_all_runs():
    """获取所有进化运行的列表。"""
    db = MongoPersistenceAdapter()
    try:
        runs = db.get_all_runs()
        if not runs:
            raise HTTPException(status_code=404, detail="No evolution runs found")
        return runs
    finally:
        db.close()


@router.get("/runs/{run_id}/generations", response_model=List[Generation])
def get_generations_for_run(run_id: str):
    """获取特定进化运行的所有代。"""
    db = MongoPersistenceAdapter()
    try:
        generations = db.get_generations_by_run_id(run_id)
        if not generations:
            raise HTTPException(status_code=404, detail=f"No generations found for run_id {run_id}")
        return generations
    finally:
        db.close()


@router.get("/generations/{generation_id}/best_strategy", response_model=Strategy)
def get_best_strategy_for_generation(generation_id: str):
    """获取特定代的最佳策略。"""
    db = MongoPersistenceAdapter()
    try:
        strategy = db.get_best_strategy_by_generation_id(generation_id)
        if not strategy:
            raise HTTPException(status_code=404, detail=f"No strategy found for generation_id {generation_id}")
        return strategy
    finally:
        db.close()
