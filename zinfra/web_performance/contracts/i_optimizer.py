"""Optimizer interface definition.

Provides a unified abstraction for optimizers and integrates the existing
performance_optimizer, ContainerOptimizer, and related capabilities.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any


class OptimizationType(Enum):
    """Supported optimization categories."""

    UI_RENDERING = "ui_rendering"       # Optimize UI rendering
    DATA_LOADING = "data_loading"       # Optimize data loading
    MEMORY_USAGE = "memory_usage"       # Optimize memory usage
    CPU_USAGE = "cpu_usage"             # Optimize CPU usage
    NETWORK_IO = "network_io"           # Optimize network IO
    DATABASE_IO = "database_io"         # Optimize database IO
    CONTAINER = "container"             # Optimize container-related workloads


@dataclass
class OptimizationResult:
    """Result of a single optimization run."""

    optimization_type: OptimizationType
    success: bool
    improvement_percentage: float
    before_metrics: dict[str, Any]
    after_metrics: dict[str, Any]
    execution_time: float
    message: str


class IOptimizer(ABC):
    """Base contract for optimization components."""

    @abstractmethod
    def optimize(
        self,
        optimization_type: OptimizationType,
        target: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> OptimizationResult:
        """Execute an optimization for the given type and target."""

    @abstractmethod
    def optimize_all(
        self,
        exclude_types: list[OptimizationType] | None = None,
    ) -> list[OptimizationResult]:
        """Run optimizations for every available type except the excluded ones."""

    @abstractmethod
    def get_optimization_suggestions(self) -> list[dict[str, Any]]:
        """Return suggested optimization actions based on current metrics."""

    @abstractmethod
    def register_optimization_strategy(
        self,
        optimization_type: OptimizationType,
        strategy: Callable,
    ) -> None:
        """Register a strategy callable for the given optimization type."""

    @abstractmethod
    def unregister_optimization_strategy(
        self,
        optimization_type: OptimizationType,
    ) -> None:
        """Remove the strategy associated with the provided optimization type."""

    @abstractmethod
    def get_available_optimizations(self) -> list[OptimizationType]:
        """Return the list of optimization types supported by the optimizer."""

    @abstractmethod
    def measure_performance(
        self,
        func: Callable,
        *args: Any,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Measure performance metrics for the given callable."""

    @abstractmethod
    def create_performance_decorator(
        self,
        optimization_type: OptimizationType,
    ) -> Callable:
        """Create a decorator that measures and applies the given optimization type."""

    @abstractmethod
    def get_optimization_history(
        self,
        optimization_type: OptimizationType | None = None,
    ) -> list[OptimizationResult]:
        """Return the historical optimization results, optionally filtered by type."""

    @abstractmethod
    def rollback_optimization(self, optimization_id: str) -> bool:
        """Rollback a previous optimization by its identifier."""

    @abstractmethod
    def set_optimization_threshold(
        self,
        optimization_type: OptimizationType,
        threshold: dict[str, Any],
    ) -> None:
        """Configure the threshold that triggers an optimization run."""

    @abstractmethod
    def auto_optimize(self, enable: bool = True) -> None:
        """Toggle automatic optimization execution on or off."""
