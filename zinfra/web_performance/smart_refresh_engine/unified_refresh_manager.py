"""Unified refresh manager.

Provides a unified interface over refresh scheduling and strategy decisions.
This clean ASCII implementation avoids encoding issues and keeps a minimal
yet functional API surface used by the application.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..contracts.i_refresh_manager import IRefreshManager, RefreshCondition, RefreshTrigger
from .refresh_scheduler import RefreshScheduler, TaskType
from .refresh_strategy import (
    AdaptiveRefreshStrategy,
    EventBasedRefreshStrategy,
    HybridRefreshStrategy,
    RefreshContext,
    RefreshStrategy,
    StateBasedRefreshStrategy,
    TimeBasedRefreshStrategy,
)


@dataclass
class ComponentInfo:
    """Component registration information."""

    component_id: str
    refresh_callback: Callable[[], Any]
    refresh_condition: RefreshCondition
    strategy: RefreshStrategy

    # State
    is_active: bool = True
    last_refresh_time: datetime | None = None
    refresh_count: int = 0
    last_state: Any = None

    # Stats
    total_refresh_time: float = 0.0
    average_refresh_time: float = 0.0
    success_count: int = 0
    failure_count: int = 0

    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RefreshStats:
    """Manager statistics."""

    total_components: int = 0
    active_components: int = 0
    total_refreshes: int = 0
    successful_refreshes: int = 0
    failed_refreshes: int = 0

    total_refresh_time: float = 0.0
    average_refresh_time: float = 0.0

    refreshes_per_second: float = 0.0
    success_rate: float = 0.0

    start_time: datetime = field(default_factory=datetime.now)
    last_update_time: datetime = field(default_factory=datetime.now)


class UnifiedRefreshManager(IRefreshManager):
    """Unified manager combining strategies and scheduling."""

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # Component registry
        self.components: dict[str, ComponentInfo] = {}
        self.components_lock = threading.RLock()

        # Global config
        self.global_refresh_interval = float(self.config.get("global_refresh_interval", 5.0))
        self.is_paused = False
        self.pause_lock = threading.Lock()

        # Scheduler
        scheduler_config = self.config.get("scheduler", {})
        self.scheduler = RefreshScheduler(scheduler_config)

        # Default strategy config
        self.default_strategy_config = self.config.get(
            "default_strategy",
            {
                "type": "hybrid",
                "strategies": {
                    "time_based": {"min_interval": 1.0, "max_interval": 30.0},
                    "state_based": {"min_interval": 0.5, "change_threshold": 0.01},
                    "event_based": {},
                },
            },
        )

        # Stats
        self.stats = RefreshStats()
        self.stats_lock = threading.Lock()

        # Start scheduler
        self.scheduler.start()
        self.logger.info("UnifiedRefreshManager initialized")

    def _create_refresh_strategy(self, strategy_config: dict[str, Any] | None) -> RefreshStrategy:
        cfg = strategy_config or self.default_strategy_config
        stype = str(cfg.get("type", "hybrid")).lower()
        if stype == "time_based":
            return TimeBasedRefreshStrategy(cfg.get("strategies", {}).get("time_based", {}))
        if stype == "state_based":
            return StateBasedRefreshStrategy(cfg.get("strategies", {}).get("state_based", {}))
        if stype == "event_based":
            return EventBasedRefreshStrategy(cfg.get("strategies", {}).get("event_based", {}))
        if stype == "adaptive":
            return AdaptiveRefreshStrategy(cfg.get("strategies", {}).get("adaptive", {}))
        # default hybrid
        return HybridRefreshStrategy(cfg.get("strategies", {}))

    def register_component(
        self,
        component_id: str,
        refresh_callback: Callable[[], Any],
        refresh_condition: RefreshCondition | None = None,
        strategy_config: dict[str, Any] | None = None,
    ) -> bool:
        """Register a component for refresh management."""
        try:
            with self.components_lock:
                # Default condition
                if refresh_condition is None:
                    refresh_condition = RefreshCondition(
                        min_interval=self.global_refresh_interval,
                        max_interval=self.global_refresh_interval * 6,
                        condition_func=None,
                    )

                # Strategy
                strategy = self._create_refresh_strategy(strategy_config)

                # Component info
                component_info = ComponentInfo(
                    component_id=component_id,
                    refresh_callback=refresh_callback,
                    refresh_condition=refresh_condition,
                    strategy=strategy,
                )

                self.components[component_id] = component_info

                # Update stats
                with self.stats_lock:
                    self.stats.total_components += 1
                    self.stats.active_components += 1

            self.logger.info(f"Component registered: {component_id}")
            return True
        except Exception as e:
            self.logger.error(f"register_component failed: {component_id}, error: {e}")
            return False

    def unregister_component(self, component_id: str) -> bool:
        """Unregister a component."""
        try:
            with self.components_lock:
                if component_id not in self.components:
                    return False

                # Cancel scheduled tasks
                component_tasks = self.scheduler.get_component_tasks(component_id)
                for task in component_tasks:
                    self.scheduler.cancel_task(task.task_id)

                # Remove component
                del self.components[component_id]

                # Update stats
                with self.stats_lock:
                    self.stats.total_components -= 1
                    self.stats.active_components -= 1

            self.logger.info(f"Component unregistered: {component_id}")
            return True
        except Exception as e:
            self.logger.error(f"unregister_component failed: {component_id}, error: {e}")
            return False

    def _get_trigger_priority(self, trigger: RefreshTrigger) -> int:
        mapping = {
            RefreshTrigger.MANUAL: 5,
            getattr(RefreshTrigger, "SCHEDULED", RefreshTrigger.MANUAL): 3,
            getattr(RefreshTrigger, "STATE_CHANGE", RefreshTrigger.MANUAL): 4,
            getattr(RefreshTrigger, "EVENT", RefreshTrigger.MANUAL): 4,
        }
        return mapping.get(trigger, 1)

    def should_refresh(
        self, component_id: str, trigger: RefreshTrigger, current_state: Any = None
    ) -> bool:
        """Decide whether a component should refresh now."""
        if self.is_paused:
            return False

        with self.components_lock:
            component = self.components.get(component_id)
            if not component or not component.is_active:
                return False

            context = RefreshContext(
                component_id=component_id,
                trigger=trigger,
                current_state=current_state,
                last_refresh_time=component.last_refresh_time,
                refresh_count=component.refresh_count,
                metadata=component.metadata,
            )

            decision = component.strategy.should_refresh(context)
            return decision.should_refresh

    def refresh_component(self, component_id: str, trigger: RefreshTrigger) -> bool:
        """Schedule a refresh task for a component."""
        with self.components_lock:
            component = self.components.get(component_id)
            if not component or not component.is_active:
                return False

        task_id = self.scheduler.schedule_task(
            component_id=component_id,
            callback=component.refresh_callback,
            task_type=TaskType.IMMEDIATE,
            priority=self._get_trigger_priority(trigger),
            metadata={"trigger": getattr(trigger, "value", str(trigger))},
        )
        self.logger.debug(f"Refresh scheduled: {component_id}, task_id={task_id}")
        return True

    def refresh_all(self, trigger: RefreshTrigger) -> int:
        """Schedule refresh for all active components."""
        refreshed = 0
        with self.components_lock:
            active = [cid for cid, comp in self.components.items() if comp.is_active]
        for cid in active:
            if self.refresh_component(cid, trigger):
                refreshed += 1
        self.logger.info(f"Refresh all: {refreshed}/{len(active)} components")
        return refreshed
