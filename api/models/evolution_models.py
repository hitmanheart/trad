from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class Strategy(BaseModel):
    """定义单个策略的结构"""

    strategy_id: str = Field(..., description="策略的唯一标识符")
    code: str = Field(..., description="策略的Python代码")
    fitness: float = Field(..., description="策略的适应度分数")
    metrics: dict[str, Any] = Field(..., description="策略的性能指标")


class Generation(BaseModel):
    """定义一代（Generation）的结构，包含多个策略"""

    generation_id: str = Field(..., description="代的唯一标识符")
    run_id: str = Field(..., description="所属进化运行的ID")
    generation_number: int = Field(..., description="代号")
    strategies: list[Strategy] = Field(..., description="该代中的策略列表")


class EvolutionRun(BaseModel):
    """定义一次完整的进化运行（Evolution Run）的结构"""

    run_id: str = Field(..., description="进化运行的唯一标识符")
    start_time: datetime = Field(..., description="运行开始时间")
    end_time: datetime | None = Field(None, description="运行结束时间")
    status: str = Field("completed", description="运行状态 (e.g., running, completed)")
    generations: list[Generation] = Field(default_factory=list, description="该运行中的所有代")
