#!/usr/bin/env python3
"""
Event Queue

Provides thread-safe event queue for event storage and distribution
in event-driven backtesting framework.
Designed based on usage patterns in backtest_engine.py.
"""

import asyncio
import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .event_types import EventType

logger = logging.getLogger(__name__)


@dataclass
class Event:
    """Event data structure"""

    event_type: EventType
    data: dict[str, Any]
    timestamp: datetime
    source: str
    priority: int = 0


class EventQueue:
    """Thread-safe event queue"""

    def __init__(self, max_size: int = 1000):
        """Initialize event queue

        Args:
            max_size: Maximum queue size
        """
        self.max_size = max_size
        self.queue: deque[Event] = deque(maxlen=max_size)
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.subscribers: dict[EventType, list[Callable[[Event], None]]] = {}
        self.is_running = True

    def publish(self, event: Event) -> bool:
        """Publish event to queue

        Args:
            event: Event to publish

        Returns:
            True if published successfully, False if queue is full
        """
        with self.lock:
            if len(self.queue) >= self.max_size:
                logger.warning("Event queue is full, dropping event")
                return False

            self.queue.append(event)
            self.condition.notify_all()
            logger.debug(f"Published event: {event.event_type}")
            return True

    def subscribe(self, event_type: EventType, callback: Callable[[Event], None]) -> None:
        """Subscribe to specific event type

        Args:
            event_type: Event type to subscribe to
            callback: Callback function to handle event
        """
        with self.lock:
            if event_type not in self.subscribers:
                self.subscribers[event_type] = []
            self.subscribers[event_type].append(callback)
            logger.debug(f"Subscribed to event type: {event_type}")

    def unsubscribe(self, event_type: EventType, callback: Callable[[Event], None]) -> None:
        """Unsubscribe from event type

        Args:
            event_type: Event type to unsubscribe from
            callback: Callback function to remove
        """
        with self.lock:
            if event_type in self.subscribers:
                if callback in self.subscribers[event_type]:
                    self.subscribers[event_type].remove(callback)
                    logger.debug(f"Unsubscribed from event type: {event_type}")

    async def process_events(self) -> None:
        """Process events asynchronously"""
        while self.is_running:
            event = await self.get_next_event()
            if event:
                await self.dispatch_event(event)

    async def get_next_event(self) -> Event | None:
        """Get next event from queue

        Returns:
            Next event or None if queue is empty
        """
        with self.condition:
            while not self.queue and self.is_running:
                await asyncio.sleep(0.1)

            if self.queue:
                return self.queue.popleft()
            return None

    async def dispatch_event(self, event: Event) -> None:
        """Dispatch event to subscribers

        Args:
            event: Event to dispatch
        """
        callbacks = self.subscribers.get(event.event_type, [])

        if not callbacks:
            logger.debug(f"No subscribers for event type: {event.event_type}")
            return

        # Execute callbacks asynchronously
        tasks = []
        for callback in callbacks:
            try:
                # Check if callback is async
                if asyncio.iscoroutinefunction(callback):
                    tasks.append(callback(event))
                else:
                    # Run synchronous callback in thread pool
                    loop = asyncio.get_event_loop()
                    tasks.append(loop.run_in_executor(None, callback, event))
            except Exception as e:
                logger.error(f"Error in event callback: {e}")

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def stop(self) -> None:
        """Stop event processing"""
        self.is_running = False
        with self.condition:
            self.condition.notify_all()

    def get_queue_size(self) -> int:
        """Get current queue size

        Returns:
            Current queue size
        """
        with self.lock:
            return len(self.queue)

    def clear(self) -> None:
        """Clear all events from queue"""
        with self.lock:
            self.queue.clear()
            logger.info("Event queue cleared")

    def wait_for_completion(self) -> None:
        """Wait for all tasks in queue to complete"""
        with self.condition:
            while self.queue:
                self.condition.wait()
