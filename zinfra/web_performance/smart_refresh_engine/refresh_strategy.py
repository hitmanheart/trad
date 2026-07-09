"""Refresh strategies and decision logic.

Defines different refresh strategies:
- Time-based strategy: refresh based on time intervals
- State-based strategy: refresh based on state changes
- Event-based strategy: refresh based on specific events
- Adaptive strategy: adjusts based on performance metrics
- Hybrid strategy: combines multiple strategies
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import cast

from ..contracts.i_refresh_manager import RefreshTrigger

JsonDict = dict[str, object]
StateComparator = Callable[[object, object], bool]


class RefreshStrategyType(Enum):
    """Refresh strategy types."""

    TIME_BASED = "time_based"
    STATE_BASED = "state_based"
    EVENT_BASED = "event_based"
    ADAPTIVE = "adaptive"
    HYBRID = "hybrid"


@dataclass
class RefreshDecision:
    """Decision result for whether a component should refresh."""

    should_refresh: bool
    reason: str
    delay: float = 0.0
    priority: int = 1
    metadata: JsonDict = field(default_factory=dict)


@dataclass
class RefreshContext:
    """Refresh context information."""

    component_id: str
    trigger: RefreshTrigger
    current_state: object | None = None
    last_refresh_time: datetime | None = None
    refresh_count: int = 0
    metadata: JsonDict = field(default_factory=dict)


class RefreshStrategy(ABC):
    """Abstract base class for refresh strategies."""

    def __init__(
        self, strategy_type: RefreshStrategyType, config: Mapping[str, object] | None = None
    ) -> None:
        self.strategy_type = strategy_type
        self.config: JsonDict = dict(config or {})
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # Strategy stats
        self.decision_count = 0
        self.refresh_count = 0
        self.last_decision_time: datetime | None = None

    @abstractmethod
    def should_refresh(self, context: RefreshContext) -> RefreshDecision:
        """Return a decision on whether to refresh."""
        raise NotImplementedError

    def get_strategy_stats(self) -> JsonDict:
        """Get strategy stats."""
        return {
            "strategy_type": self.strategy_type.value,
            "decision_count": self.decision_count,
            "refresh_count": self.refresh_count,
            "last_decision_time": self.last_decision_time.isoformat()
            if self.last_decision_time
            else None,
            "config": self.config,
        }

    def _float_config_value(self, key: str, default: float) -> float:
        value = self.config.get(key)
        return _float_value(value, default)

    def _int_config_value(self, key: str, default: int) -> int:
        value = self.config.get(key)
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                return default
        return default

    def reset_stats(self) -> None:
        """Reset internal stats."""
        self.decision_count = 0
        self.refresh_count = 0
        self.last_decision_time = None


def _float_value(value: object, default: float) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _float_mapping(value: object) -> dict[str, float]:
    if not isinstance(value, Mapping):
        return {}
    result: dict[str, float] = {}
    for key, item in value.items():
        if isinstance(key, str):
            result[key] = _float_value(item, 0.0)
    return result


class TimeBasedRefreshStrategy(RefreshStrategy):
    """Time-based refresh strategy."""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        super().__init__(RefreshStrategyType.TIME_BASED, config)

        # Defaults
        self.min_interval = self._float_config_value("min_interval", 1.0)
        self.max_interval = self._float_config_value("max_interval", 60.0)
        self.default_interval = self._float_config_value("default_interval", 5.0)

        # Component-specific intervals
        self.component_intervals = _float_mapping(self.config.get("component_intervals"))

    def should_refresh(self, context: RefreshContext) -> RefreshDecision:
        """Decide based on time intervals."""
        self.decision_count += 1
        self.last_decision_time = datetime.now()

        current_time = datetime.now()

        # Get component-specific interval or default
        interval = float(self.component_intervals.get(context.component_id, self.default_interval))
        interval = max(self.min_interval, min(interval, self.max_interval))

        # Check time interval
        if context.last_refresh_time is None:
            # First refresh
            decision = RefreshDecision(should_refresh=True, reason="first refresh", priority=5)
        else:
            time_since_last = (current_time - context.last_refresh_time).total_seconds()
            if time_since_last >= interval:
                decision = RefreshDecision(
                    should_refresh=True,
                    reason=f"interval reached {interval}s",
                    priority=3,
                    metadata={"time_since_last": time_since_last, "interval": interval},
                )
            else:
                remaining_time = interval - time_since_last
                decision = RefreshDecision(
                    should_refresh=False,
                    reason=f"interval not reached, wait {remaining_time:.1f}s",
                    delay=remaining_time,
                    metadata={"time_since_last": time_since_last, "interval": interval},
                )

        if decision.should_refresh:
            self.refresh_count += 1

        return decision


class StateBasedRefreshStrategy(RefreshStrategy):
    """State-based refresh strategy."""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        super().__init__(RefreshStrategyType.STATE_BASED, config)

        # Comparator for state changes
        comparator = self.config.get("state_comparator")
        self.state_comparator: StateComparator = (
            cast(StateComparator, comparator)
            if callable(comparator)
            else self._default_state_comparator
        )

        # Change threshold
        self.change_threshold = self._float_config_value("change_threshold", 0.01)

        # Minimum interval to avoid over-refresh
        self.min_interval = self._float_config_value("min_interval", 0.5)

        # State history per component
        self.state_history: dict[str, list[object]] = {}

    def _default_state_comparator(self, old_state: object, new_state: object) -> bool:
        """Default comparator: True if change exceeds threshold or values differ."""
        if old_state is None or new_state is None:
            return old_state != new_state

        # Numbers
        if isinstance(old_state, (int, float)) and isinstance(new_state, (int, float)):
            return abs(old_state - new_state) > self.change_threshold

        # Strings
        if isinstance(old_state, str) and isinstance(new_state, str):
            return old_state != new_state

        # Dicts
        if isinstance(old_state, dict) and isinstance(new_state, dict):
            return old_state != new_state

        # Lists
        if isinstance(old_state, list) and isinstance(new_state, list):
            return old_state != new_state

        # Fallback
        return old_state != new_state

    def should_refresh(self, context: RefreshContext) -> RefreshDecision:
        """Decide based on state changes."""
        self.decision_count += 1
        self.last_decision_time = datetime.now()

        current_time = datetime.now()

        # Minimum interval
        if (
            context.last_refresh_time
            and (current_time - context.last_refresh_time).total_seconds() < self.min_interval
        ):
            return RefreshDecision(
                should_refresh=False,
                reason=f"min interval limit ({self.min_interval}s)",
                delay=self.min_interval,
            )

        # Get history
        component_history = self.state_history.get(context.component_id, [])

        if not component_history:
            # First state record
            self.state_history[context.component_id] = [context.current_state]
            decision = RefreshDecision(should_refresh=True, reason="first state", priority=5)
        else:
            last_state = component_history[-1]

            # Compare change
            if self.state_comparator(last_state, context.current_state):
                # State changed
                self.state_history[context.component_id].append(context.current_state)

                # Limit history length
                max_history = self._int_config_value("max_history", 10)
                if len(self.state_history[context.component_id]) > max_history:
                    self.state_history[context.component_id] = self.state_history[
                        context.component_id
                    ][-max_history:]
                decision = RefreshDecision(
                    should_refresh=True,
                    reason="state changed",
                    priority=4,
                    metadata={
                        "old_state": last_state,
                        "new_state": context.current_state,
                    },
                )
            else:
                decision = RefreshDecision(should_refresh=False, reason="state unchanged")

        if decision.should_refresh:
            self.refresh_count += 1

        return decision


class EventBasedRefreshStrategy(RefreshStrategy):
    """Event-based refresh strategy (minimal implementation)."""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        super().__init__(RefreshStrategyType.EVENT_BASED, config)

    def should_refresh(self, context: RefreshContext) -> RefreshDecision:
        self.decision_count += 1
        self.last_decision_time = datetime.now()
        # Simple rule: refresh on explicit event trigger
        if context.trigger and getattr(context.trigger, "force_refresh", False):
            self.refresh_count += 1
            return RefreshDecision(should_refresh=True, reason="event trigger")
        return RefreshDecision(should_refresh=False, reason="no event trigger")


class AdaptiveRefreshStrategy(RefreshStrategy):
    """Adaptive refresh strategy (minimal implementation)."""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        super().__init__(RefreshStrategyType.ADAPTIVE, config)

    def should_refresh(self, context: RefreshContext) -> RefreshDecision:
        self.decision_count += 1
        self.last_decision_time = datetime.now()
        # Example heuristic: adapt interval based on refresh_count
        base = self._float_config_value("base_interval", 5.0)
        factor = max(1.0, min(3.0, 1.0 + (context.refresh_count / 10.0)))
        next_interval = base * factor
        if not context.last_refresh_time:
            self.refresh_count += 1
            return RefreshDecision(should_refresh=True, reason="first refresh")
        elapsed = (datetime.now() - context.last_refresh_time).total_seconds()
        if elapsed >= next_interval:
            self.refresh_count += 1
            return RefreshDecision(
                should_refresh=True,
                reason="adaptive interval reached",
                metadata={"elapsed": elapsed, "next_interval": next_interval},
            )
        return RefreshDecision(should_refresh=False, reason="adaptive interval not reached")


class HybridRefreshStrategy(RefreshStrategy):
    """Hybrid refresh strategy combining time and state."""

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        super().__init__(RefreshStrategyType.HYBRID, config)
        self.time_strategy = TimeBasedRefreshStrategy(config)
        self.state_strategy = StateBasedRefreshStrategy(config)

    def should_refresh(self, context: RefreshContext) -> RefreshDecision:
        self.decision_count += 1
        self.last_decision_time = datetime.now()

        # First check state changes
        state_decision = self.state_strategy.should_refresh(context)
        if state_decision.should_refresh:
            self.refresh_count += 1
            return RefreshDecision(
                should_refresh=True, reason="hybrid: state", metadata=state_decision.metadata
            )

        # Then check time-based interval
        time_decision = self.time_strategy.should_refresh(context)
        if time_decision.should_refresh:
            self.refresh_count += 1
            return RefreshDecision(
                should_refresh=True, reason="hybrid: time", metadata=time_decision.metadata
            )

        # No refresh
        return RefreshDecision(should_refresh=False, reason="hybrid: no refresh")
