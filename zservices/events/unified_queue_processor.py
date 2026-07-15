"""Unified queue processor.

Integrates event-driven and file-watcher sources to provide:
- Debounce and batch processing
- Fingerprint de-duplication
- WAL (write-ahead log) crash recovery
- Atomic file operations
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol, TypedDict

from zinfra.logging import get_logger

from .event_queue import EventQueue
from .event_types import EventType
from .events import DataSaveEvent, Event

QUEUE_PROCESSOR_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

logger = get_logger(__name__)
_UNIFIED_QUEUE_PROCESSOR_KEY = "zservices.events.unified_queue_processor.UnifiedQueueProcessor"
_UNIFIED_QUEUE_PROCESSOR_LOCK = threading.RLock()
_unified_queue_processor_provider: Callable[[], UnifiedQueueProcessor] | None = None


class EventProcessor(Protocol):
    def __call__(self, events: list[Event], batch_id: str | None) -> None: ...


def _object_dict_with_str_keys(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items() if isinstance(key, str)}


class WalTaskEntry(TypedDict):
    file_path: str
    event_type: str
    fingerprint: str
    data_type: str | None
    metadata: dict[str, object]


class WalEntry(TypedDict):
    timestamp: str
    batch_id: str
    tasks: list[WalTaskEntry]


class QueueProcessorStats(TypedDict):
    events_received: int
    events_deduplicated: int
    batches_processed: int
    files_processed: int
    errors: int


@dataclass
class FileFingerprint:
    """File fingerprint for de-duplication."""

    path: str
    mtime: float
    size: int
    hash_sha256: str | None = None  # optional file content hash

    def __str__(self) -> str:
        return f"{self.path}:{self.mtime}:{self.size}:{self.hash_sha256 or 'no_hash'}"


@dataclass
class ProcessingTask:
    """Processing task bundled with its fingerprint."""

    event: DataSaveEvent
    fingerprint: FileFingerprint
    timestamp: datetime = field(default_factory=datetime.now)
    retry_count: int = 0


class UnifiedQueueProcessor:
    """Unified queue processor.

    Core features:
    1) Debounce + batch processing: merge repeated changes to the same file
    2) Fingerprint de-duplication: avoid repeated processing via (mtime, size, hash)
    3) WAL crash recovery: ensure atomicity of processing via write-ahead log
    4) Atomic file operations: prevent half-written files from being processed
    """

    def __init__(
        self,
        event_queue: EventQueue,
        debounce_seconds: float = 2.0,
        batch_window_seconds: float = 10.0,
        max_batch_size: int = 100,
        wal_file_path: str | None = None,
        enable_file_hash: bool = False,
    ) -> None:
        self.event_queue = event_queue
        self.debounce_seconds = debounce_seconds
        self.batch_window_seconds = batch_window_seconds
        self.max_batch_size = max_batch_size
        self.enable_file_hash = enable_file_hash

        # WAL write-ahead log file path
        self.wal_file_path = wal_file_path or "data_cache/metadata_update.wal"

        # Internal state
        self._pending_tasks: dict[str, ProcessingTask] = {}  # file_path -> task
        self._processed_fingerprints: set[str] = set()  # processed fingerprint set
        self._batch_timer: threading.Timer | None = None
        self._lock = threading.RLock()
        self._running = False
        self._worker_thread: threading.Thread | None = None

        # Stats
        self._stats: QueueProcessorStats = {
            "events_received": 0,
            "events_deduplicated": 0,
            "batches_processed": 0,
            "files_processed": 0,
            "errors": 0,
        }

        # Registered processors: event_type -> callable
        self._processors: dict[EventType, EventProcessor] = {}

    def register_processor(self, event_type: EventType, processor: EventProcessor) -> None:
        """Register an event processor for a given event type."""
        self._processors[event_type] = processor

    def start(self) -> None:
        """Start the processor."""
        with self._lock:
            if self._running:
                return

            self._running = True
            # Recover unfinished tasks from WAL
            self._recover_from_wal()

            # Start worker thread
            self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
            self._worker_thread.start()

    def stop(self) -> None:
        """Stop the processor."""
        with self._lock:
            self._running = False
            if self._batch_timer:
                self._batch_timer.cancel()

        if self._worker_thread:
            self._worker_thread.join(timeout=5.0)

    def submit_event(self, event: object) -> bool:
        """Submit an event to the processor.
        Returns:
            bool: True if accepted, False if deduplicated and dropped.
        """
        with self._lock:
            if not self._running:
                return False

            self._stats["events_received"] += 1

            # Only special-handle DataSaveEvent; others go to the normal queue
            if not isinstance(event, DataSaveEvent):
                if not isinstance(event, Event):
                    return False
                self.event_queue.put(event)
                return True

            # Generate fingerprint
            fingerprint = self._generate_fingerprint(event.file_path)
            if not fingerprint:
                return False

            # Check if the same fingerprint has already been processed
            fingerprint_str = str(fingerprint)
            if fingerprint_str in self._processed_fingerprints:
                self._stats["events_deduplicated"] += 1
                return False

            # Create processing task
            task = ProcessingTask(event=event, fingerprint=fingerprint)

            # If repeated events for the same file, update the task (debounce)
            if event.file_path in self._pending_tasks:
                old_task = self._pending_tasks[event.file_path]
                task.retry_count = old_task.retry_count

            self._pending_tasks[event.file_path] = task

            # Start or reset batch processing timer
            self._schedule_batch_processing()

            return True

    def _generate_fingerprint(self, file_path: str) -> FileFingerprint | None:
        """Generate file fingerprint."""
        try:
            path_obj = Path(file_path)
            if not path_obj.exists():
                return None

            stat = path_obj.stat()
            fingerprint = FileFingerprint(path=file_path, mtime=stat.st_mtime, size=stat.st_size)

            # Optionally compute file content hash (for small files)
            if self.enable_file_hash and stat.st_size < 10 * 1024 * 1024:  # < 10MB
                try:
                    with open(file_path, "rb") as f:
                        content = f.read()
                        fingerprint.hash_sha256 = hashlib.sha256(content).hexdigest()
                except OSError:
                    pass  # hash computation failure does not block main flow

            return fingerprint

        except (OSError, TypeError, ValueError):
            return None

    def _schedule_batch_processing(self) -> None:
        """Schedule batch processing."""
        if self._batch_timer:
            self._batch_timer.cancel()

        # Check if batch processing conditions are met
        should_process_now = len(self._pending_tasks) >= self.max_batch_size or any(
            datetime.now() - task.timestamp > timedelta(seconds=self.batch_window_seconds)
            for task in self._pending_tasks.values()
        )

        if should_process_now:
            self._process_batch()
        else:
            # Set debounce timer
            self._batch_timer = threading.Timer(self.debounce_seconds, self._process_batch)
            self._batch_timer.start()

    def _process_batch(self) -> None:
        """Process the current batch."""
        with self._lock:
            if not self._pending_tasks:
                return

            # Get current batch tasks and clear pending
            current_batch = dict(self._pending_tasks)
            self._pending_tasks.clear()

            # Write WAL entry
            wal_entry: WalEntry = {
                "timestamp": datetime.now().isoformat(),
                "batch_id": f"batch_{int(time.time() * 1000)}",
                "tasks": [
                    {
                        "file_path": task.fingerprint.path,
                        "event_type": task.event.type.value,
                        "fingerprint": str(task.fingerprint),
                        "data_type": getattr(task.event, "data_type", None),
                        "metadata": dict(task.event.metadata or {}),
                    }
                    for task in current_batch.values()
                ],
            }

            self._write_wal_entry(wal_entry)

        try:
            # Execute the batch
            self._execute_batch(current_batch, str(wal_entry["batch_id"]))

            # Update processed fingerprint set and stats
            with self._lock:
                for task in current_batch.values():
                    self._processed_fingerprints.add(str(task.fingerprint))

                self._stats["batches_processed"] += 1
                self._stats["files_processed"] += len(current_batch)

            # Clear WAL entry
            self._clear_wal_entry(str(wal_entry["batch_id"]))

        except QUEUE_PROCESSOR_RECOVERABLE_EXCEPTIONS as e:
            # Record error
            with self._lock:
                self._stats["errors"] += 1

            logger.exception("Batch processing failed: %s", e)

    def _execute_batch(self, batch: dict[str, ProcessingTask], batch_id: str) -> None:
        """Execute batch tasks."""
        # Group events by type
        events_by_type: defaultdict[EventType, list[Event]] = defaultdict(list)
        for task in batch.values():
            if isinstance(task.event, Event):
                events_by_type[task.event.type].append(task.event)

        # Call corresponding processors
        for event_type, events in events_by_type.items():
            if event_type in self._processors:
                processor = self._processors[event_type]
                processor(events, batch_id)

    def _write_wal_entry(self, entry: WalEntry) -> None:
        """Write WAL entry."""
        try:
            os.makedirs(os.path.dirname(self.wal_file_path), exist_ok=True)
            with open(self.wal_file_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except (OSError, TypeError, ValueError) as e:
            logger.exception("WAL write failed: %s", e)

    def _clear_wal_entry(self, batch_id: str) -> None:
        """Clear completed WAL entry."""
        try:
            if not os.path.exists(self.wal_file_path):
                return

            remaining_entries: list[str] = []
            with open(self.wal_file_path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        entry = json.loads(line)
                        if entry.get("batch_id") != batch_id:
                            remaining_entries.append(line)

            # Rewrite file
            with open(self.wal_file_path, "w", encoding="utf-8") as f:
                f.writelines(remaining_entries)

        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            logger.exception("WAL clear failed: %s", e)

    def _recover_from_wal(self) -> int:
        """Recover unfinished tasks from WAL."""
        recovered_count = 0
        try:
            if not os.path.exists(self.wal_file_path):
                return 0

            with open(self.wal_file_path, encoding="utf-8") as f:
                lines = f.readlines()

            # Process each WAL entry
            for line in lines:
                if line.strip():
                    try:
                        raw_entry = json.loads(line)
                        entry = dict(raw_entry) if isinstance(raw_entry, dict) else {}
                        batch_id = str(entry.get("batch_id") or "")
                        raw_tasks_data = entry.get("tasks")
                        tasks_data = list(raw_tasks_data) if isinstance(raw_tasks_data, list) else []

                        # Rebuild event objects
                        recovered_events: list[Event] = []
                        for raw_task in tasks_data:
                            t = dict(raw_task) if isinstance(raw_task, dict) else {}
                            etype_value = t.get("event_type")
                            try:
                                event_type = EventType(etype_value)
                            except (TypeError, ValueError):
                                continue

                            if event_type == EventType.DATA_SAVE:
                                event = DataSaveEvent(
                                    file_path=str(t.get("file_path") or ""),
                                    data_type=str(t.get("data_type") or ""),
                                    metadata=_object_dict_with_str_keys(t.get("metadata")),
                                )
                                recovered_events.append(event)

                        # Re-process recovered events
                        if recovered_events:
                            event_type = recovered_events[0].type
                            if event_type in self._processors:
                                processor = self._processors[event_type]
                                processor(recovered_events, batch_id)
                                recovered_count += 1
                                logger.info(
                                    "Recovered WAL entry: %s (%s events)",
                                    batch_id,
                                    len(recovered_events),
                                )

                    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as entry_error:
                        logger.warning("WAL recovery entry failed: %s", entry_error)

            # Clear WAL file (recovery completed)
            if recovered_count > 0:
                open(self.wal_file_path, "w").close()
                logger.info(
                    "WAL recovery completed, recovered %s batches",
                    recovered_count,
                )

        except (OSError, TypeError, ValueError) as e:
            logger.exception("WAL recovery failed: %s", e)

        return recovered_count

    def _worker_loop(self) -> None:
        """Worker thread main loop."""
        while self._running:
            try:
                # Process normal events from the event queue
                if not self.event_queue.empty():
                    event = self.event_queue.get()
                    if not isinstance(event, Event):
                        continue
                    if event.type in self._processors:
                        processor = self._processors[event.type]
                        processor([event], f"single_{int(time.time() * 1000)}")

                time.sleep(0.1)  # avoid high CPU usage

            except QUEUE_PROCESSOR_RECOVERABLE_EXCEPTIONS as e:
                logger.exception("Worker thread error: %s", e)
                time.sleep(1.0)

    def get_stats(self) -> QueueProcessorStats:
        """Get statistics."""
        with self._lock:
            return QueueProcessorStats(**self._stats)

    def clear_fingerprint_cache(self) -> None:
        """Clear fingerprint cache (for tests or reset)."""
        with self._lock:
            self._processed_fingerprints.clear()

    def is_running(self) -> bool:
        """Return whether the worker loop has been started."""
        with self._lock:
            return self._running


def resolve_unified_queue_processor(
    processor: UnifiedQueueProcessor | None = None,
    *,
    owner: object | None = None,
) -> UnifiedQueueProcessor | None:
    """Return an explicitly supplied or composition-root configured processor."""
    if processor is not None:
        return processor

    if owner is not None:
        for attr_name in ("unified_queue_processor", "queue_processor", "_unified_queue_processor"):
            candidate = getattr(owner, attr_name, None)
            if isinstance(candidate, UnifiedQueueProcessor):
                return candidate

    with _UNIFIED_QUEUE_PROCESSOR_LOCK:
        provider = _unified_queue_processor_provider
    return provider() if provider is not None else None


def get_unified_queue_processor() -> UnifiedQueueProcessor | None:
    """获取已注册的进程内统一队列处理器。"""
    return resolve_unified_queue_processor()


def set_unified_queue_processor(instance: UnifiedQueueProcessor | None) -> None:
    """Compatibility test hook; production ownership belongs to the composition root."""
    with _UNIFIED_QUEUE_PROCESSOR_LOCK:
        global _unified_queue_processor_provider
        _unified_queue_processor_provider = (lambda: instance) if instance is not None else None


def configure_unified_queue_processor(
    provider: Callable[[], UnifiedQueueProcessor],
) -> None:
    """Configure the compatibility facade from the sole composition root."""
    global _unified_queue_processor_provider
    with _UNIFIED_QUEUE_PROCESSOR_LOCK:
        _unified_queue_processor_provider = provider


def clear_configured_unified_queue_processor_for_tests() -> None:
    """Clear the configured provider for isolation tests only."""
    global _unified_queue_processor_provider
    with _UNIFIED_QUEUE_PROCESSOR_LOCK:
        _unified_queue_processor_provider = None
