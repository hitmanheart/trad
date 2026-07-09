"""Optimizer interface definition.

Provides a unified abstraction for optimizers and integrates the existing
performance_optimizer, ContainerOptimizer, and related capabilities.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping

from zinfra.web_performance.contracts.optimization_types import (
    OptimizationResult,
    OptimizationType,
)


class IOptimizer(ABC):
    """Base contract for optimization components."""

    @abstractmethod
    def optimize(
        self,
        optimization_type: OptimizationType,
        target: str | None = None,
        params: Mapping[str, object] | None = None,
    ) -> OptimizationResult:
        """Execute an optimization for the given type and target."""

    @abstractmethod
    def optimize_all(
        self,
        exclude_types: list[OptimizationType] | None = None,
    ) -> list[OptimizationResult]:
        """Run optimizations for every available type except the excluded ones."""

    @abstractmethod
    def get_optimization_suggestions(self) -> list[dict[str, object]]:
        """Return suggested optimization actions based on current metrics."""

    @abstractmethod
    def register_optimization_strategy(
        self,
        optimization_type: OptimizationType,
        strategy: Callable[..., object],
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
        func: Callable[..., object],
        *args: object,
        **kwargs: object,
    ) -> dict[str, object]:
        """Measure performance metrics for the given callable."""

    @abstractmethod
    def create_performance_decorator(
        self,
        optimization_type: OptimizationType,
    ) -> Callable[..., object]:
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
        threshold: Mapping[str, object],
    ) -> None:
        """Configure the threshold that triggers an optimization run."""

    @abstractmethod
    def auto_optimize(self, enable: bool = True) -> None:
        """Toggle automatic optimization execution on or off."""
