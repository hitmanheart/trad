"""
Event queue implementation.

Provides a thread-safe queue for events used by the event-driven backtest framework.
Designed based on the usage patterns in backtest_engine.py.
"""

import queue

from .events import Event


class EventQueue:
    """
    Thread-safe event queue.
    Supports storing, retrieving, and dispatching events.
    Used to coordinate communication among components in an event-driven backtest framework.
    """

    def __init__(self, maxsize: int = 0) -> None:
        """
        Initialize the event queue.
        Args:
            maxsize: Maximum queue size. 0 means unlimited.
        """
        self._queue: queue.Queue[Event] = queue.Queue(maxsize=maxsize)

    def put(self, event: Event, block: bool = True, timeout: float | None = None) -> None:
        """
        Put an event into the queue.

        Args:
            event: The event to add.
            block: Whether to block while waiting.
            timeout: Timeout in seconds.
        """
        self._queue.put(event, block=block, timeout=timeout)

    def get(self, block: bool = True, timeout: float | None = None) -> Event:
        """
        Get an event from the queue.

        Args:
            block: Whether to block while waiting.
            timeout: Timeout in seconds.
        Returns:
            Event: The retrieved event.

        Raises:
            queue.Empty: When the queue is empty and not blocking.
        """
        return self._queue.get(block=block, timeout=timeout)

    def empty(self) -> bool:
        """
        Check whether the queue is empty.
        Returns:
            bool: True if the queue is empty.
        """
        return self._queue.empty()

    def qsize(self) -> int:
        """
        Get the queue size.

        Returns:
            int: The number of events in the queue.
        """
        return self._queue.qsize()

    def task_done(self) -> None:
        """
        Mark a task as done.
        """
        self._queue.task_done()

    def join(self) -> None:
        """
        Wait until all tasks have been processed.
        """
        self._queue.join()
