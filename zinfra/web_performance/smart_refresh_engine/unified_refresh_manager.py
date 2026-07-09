"""Unified refresh manager.

Provides a unified interface over refresh scheduling and strategy decisions.
This clean ASCII implementation avoids encoding issues and keeps a minimal
yet functional API surface used by the application.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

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

JsonDict = dict[str, object]


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _dict_from_mapping(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _float_value(value: object, default: float) -> float:
    return float(value) if isinstance(value, (int, float, str)) else default


@dataclass
class ComponentInfo:
    """Component registration information."""

    component_id: str
    refresh_callback: Callable[[], object]
    refresh_condition: RefreshCondition
    strategy: RefreshStrategy
    conditions: list[RefreshCondition] = field(default_factory=list)

    # State
    is_active: bool = True
    last_refresh_time: datetime | None = None
    refresh_count: int = 0
    last_state: object = None

    # Stats
    total_refresh_time: float = 0.0
    average_refresh_time: float = 0.0
    success_count: int = 0
    failure_count: int = 0

    metadata: JsonDict = field(default_factory=dict)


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

    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        self.config: JsonDict = dict(config or {})
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # Component registry
        self.components: dict[str, ComponentInfo] = {}
        self.components_lock = threading.RLock()

        # Global config
        self.global_refresh_interval = _float_value(
            self.config.get("global_refresh_interval"),
            5.0,
        )
        self.is_paused = False
        self.pause_lock = threading.Lock()

        # Scheduler
        scheduler_config = _dict_from_mapping(self.config.get("scheduler"))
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

    def _create_refresh_strategy(self, strategy_config: Mapping[str, object] | None) -> RefreshStrategy:
        cfg = _mapping_or_empty(strategy_config) or _mapping_or_empty(self.default_strategy_config)
        stype = str(cfg.get("type", "hybrid")).lower()
        strategies = _mapping_or_empty(cfg.get("strategies"))
        if stype == "time_based":
            return TimeBasedRefreshStrategy(_dict_from_mapping(strategies.get("time_based")))
        if stype == "state_based":
            return StateBasedRefreshStrategy(_dict_from_mapping(strategies.get("state_based")))
        if stype == "event_based":
            return EventBasedRefreshStrategy(_dict_from_mapping(strategies.get("event_based")))
        if stype == "adaptive":
            return AdaptiveRefreshStrategy(_dict_from_mapping(strategies.get("adaptive")))
        # default hybrid
        return HybridRefreshStrategy(dict(strategies))

    def register_component(
        self,
        component_id: str,
        refresh_func: Callable[..., object],
        conditions: list[RefreshCondition],
    ) -> None:
        """Register a component for refresh management."""
        with self.components_lock:
            if not conditions:
                conditions = [
                    RefreshCondition(
                        trigger=RefreshTrigger.MANUAL,
                        min_interval=self.global_refresh_interval,
                        max_interval=self.global_refresh_interval * 6,
                        condition_func=None,
                    )
                ]

            # Pick the highest-priority condition as the primary one.
            primary = max(conditions, key=lambda c: c.priority)

            # The scheduler expects a zero-arg callback.
            def refresh_callback() -> object:
                return refresh_func()

            strategy = self._create_refresh_strategy(None)

            component_info = ComponentInfo(
                component_id=component_id,
                refresh_callback=refresh_callback,
                refresh_condition=primary,
                conditions=list(conditions),
                strategy=strategy,
            )

            self.components[component_id] = component_info

            with self.stats_lock:
                self.stats.total_components += 1
                self.stats.active_components += 1

        self.logger.info("Component registered: %s", component_id)

    def unregister_component(self, component_id: str) -> None:
        """Unregister a component."""
        with self.components_lock:
            if component_id not in self.components:
                return

            component_tasks = self.scheduler.get_component_tasks(component_id)
            for task in component_tasks:
                self.scheduler.cancel_task(task.task_id)

            del self.components[component_id]

            with self.stats_lock:
                self.stats.total_components -= 1
                self.stats.active_components -= 1

        self.logger.info("Component unregistered: %s", component_id)

    def _get_trigger_priority(self, trigger: RefreshTrigger) -> int:
        mapping = {
            RefreshTrigger.MANUAL: 5,
            getattr(RefreshTrigger, "SCHEDULED", RefreshTrigger.MANUAL): 3,
            getattr(RefreshTrigger, "STATE_CHANGE", RefreshTrigger.MANUAL): 4,
            getattr(RefreshTrigger, "EVENT", RefreshTrigger.MANUAL): 4,
        }
        return mapping.get(trigger, 1)

    def should_refresh(self, component_id: str, trigger: RefreshTrigger) -> bool:
        """Decide whether a component should refresh now."""
        if self.is_paused:
            return False

        with self.components_lock:
            component = self.components.get(component_id)
            if not component or not component.is_active:
                return False

            # Condition gate (trigger + min_interval + optional function)
            conditions = component.conditions or [component.refresh_condition]
            matched = [c for c in conditions if c.trigger == trigger]
            if not matched:
                return False

            selected = max(matched, key=lambda c: c.priority)
            if component.last_refresh_time is not None:
                elapsed = (datetime.now() - component.last_refresh_time).total_seconds()
                if elapsed < float(selected.min_interval):
                    return False
            if selected.condition_func is not None and not selected.condition_func():
                return False

            context = RefreshContext(
                component_id=component_id,
                trigger=trigger,
                current_state=None,
                last_refresh_time=component.last_refresh_time,
                refresh_count=component.refresh_count,
                metadata=component.metadata,
            )

            decision = component.strategy.should_refresh(context)
            return decision.should_refresh

    def refresh_component(
        self, component_id: str, force: bool | RefreshTrigger = False
    ) -> bool:
        """Schedule a refresh task for a component.

        兼容：
        - IRefreshManager.refresh_component(component_id, force=False)
        - 旧调用 refresh_component(component_id, trigger)
        """
        trigger = RefreshTrigger.MANUAL
        force_obj: object = force
        if isinstance(force_obj, RefreshTrigger):
            trigger = force_obj
            force = False

        with self.components_lock:
            component = self.components.get(component_id)
            if not component or not component.is_active:
                return False

        if not force and not self.should_refresh(component_id, trigger):
            return False

        task_id = self.scheduler.schedule_task(
            component_id=component_id,
            callback=component.refresh_callback,
            task_type=TaskType.IMMEDIATE,
            priority=self._get_trigger_priority(trigger),
            metadata={"trigger": getattr(trigger, "value", str(trigger))},
        )
        self.logger.debug("Refresh scheduled: %s, task_id=%s", component_id, task_id)
        return True

    def refresh_all(self, trigger: RefreshTrigger = RefreshTrigger.MANUAL) -> dict[str, bool]:
        """Refresh all active components."""
        results: dict[str, bool] = {}
        with self.components_lock:
            active = [cid for cid, comp in self.components.items() if comp.is_active]
        for cid in active:
            if trigger == RefreshTrigger.MANUAL:
                results[cid] = bool(self.refresh_component(cid, force=True))
            else:
                results[cid] = bool(self.refresh_component(cid, force=trigger))
        self.logger.info(
            "Refresh all: %s/%s components",
            sum(1 for ok in results.values() if ok),
            len(active),
        )
        return results

    def set_global_refresh_interval(self, min_interval: float, max_interval: float) -> None:
        """Set global refresh interval bounds."""
        self.global_refresh_interval = float(min_interval)
        with self.components_lock:
            for comp in self.components.values():
                comp.refresh_condition.min_interval = float(min_interval)
                comp.refresh_condition.max_interval = float(max_interval)

    def get_refresh_status(self, component_id: str | None = None) -> JsonDict:
        """Get refresh status for a component or all components."""
        with self.components_lock:
            if component_id is not None:
                comp = self.components.get(component_id)
                if not comp:
                    return {"component_id": component_id, "exists": False}
                return {
                    "component_id": component_id,
                    "exists": True,
                    "is_active": comp.is_active,
                    "last_refresh_time": comp.last_refresh_time.isoformat()
                    if comp.last_refresh_time
                    else None,
                    "refresh_count": comp.refresh_count,
                    "success_count": comp.success_count,
                    "failure_count": comp.failure_count,
                }

            return {
                "total_components": len(self.components),
                "active_components": sum(1 for c in self.components.values() if c.is_active),
                "is_paused": self.is_paused,
            }

    def pause_refresh(self, component_id: str | None = None) -> None:
        """Pause refresh globally or for one component."""
        if component_id is None:
            self.is_paused = True
            return
        with self.components_lock:
            comp = self.components.get(component_id)
            if comp:
                comp.is_active = False

    def resume_refresh(self, component_id: str | None = None) -> None:
        """Resume refresh globally or for one component."""
        if component_id is None:
            self.is_paused = False
            return
        with self.components_lock:
            comp = self.components.get(component_id)
            if comp:
                comp.is_active = True

    def clear_refresh_history(self, component_id: str | None = None) -> None:
        """Clear refresh history for a component or all components."""
        with self.components_lock:
            targets = (
                [self.components.get(component_id)]
                if component_id is not None
                else list(self.components.values())
            )
            for comp in targets:
                if comp is None:
                    continue
                comp.last_refresh_time = None
                comp.refresh_count = 0
                comp.total_refresh_time = 0.0
                comp.average_refresh_time = 0.0
                comp.success_count = 0
                comp.failure_count = 0
