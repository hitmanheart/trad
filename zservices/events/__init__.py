"""
Core event system for the event-driven backtest framework.
This module provides all required event types, the event queue,
and core components for the data change event system.
Designed based on the architecture planning in README.md and temp_refactor_all_sections.py.
"""

from .event_publisher import EventPublisher, PublishedEvent
from .event_queue import EventQueue
from .event_types import EventType
from .events import (
    BatchOperationEvent,
    DataSaveEvent,
    Event,
    FillEvent,
    MarketEvent,
    MetadataUpdateEvent,
    OrderEvent,
    SignalEvent,
)
from .fingerprint_manager import FingerprintManager
from .unified_queue_processor import (
    UnifiedQueueProcessor,
    get_unified_queue_processor,
    resolve_unified_queue_processor,
    set_unified_queue_processor,
)

__all__ = [
    "BatchOperationEvent",
    "DataSaveEvent",
    "Event",
    "EventQueue",
    "EventPublisher",
    "EventType",
    "FillEvent",
    "FingerprintManager",
    "MarketEvent",
    "MetadataUpdateEvent",
    "OrderEvent",
    "PublishedEvent",
    "SignalEvent",
    "UnifiedQueueProcessor",
    "get_unified_queue_processor",
    "resolve_unified_queue_processor",
    "set_unified_queue_processor",
]
