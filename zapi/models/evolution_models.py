"""Evolution API models for zapi layer."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class Strategy(BaseModel):
    """Definition of a single strategy's structure"""

    strategy_id: str = Field(..., description="Unique identifier of the strategy")
    code: str = Field(..., description="Python code of the strategy")
    fitness: float = Field(..., description="Fitness score of the strategy")
    metrics: dict[str, Any] = Field(..., description="Performance metrics of the strategy")


class Generation(BaseModel):
    """Definition of a generation's structure, containing multiple strategies"""

    generation_id: str = Field(..., description="Unique identifier of the generation")
    run_id: str = Field(..., description="ID of the evolution run it belongs to")
    generation_number: int = Field(..., description="Generation number")
    strategies: list[Strategy] = Field(..., description="List of strategies in this generation")


class EvolutionRun(BaseModel):
    """Definition of a complete evolution run structure"""

    run_id: str = Field(..., description="Unique identifier of the evolution run")
    start_time: datetime = Field(..., description="Run start time")
    end_time: datetime | None = Field(None, description="Run end time")
    status: str = Field("completed", description="Run status (e.g., running, completed)")
    generations: list[Generation] = Field(
        default_factory=list,
        description="All generations in this run",
    )
