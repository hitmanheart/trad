"""Shim module to expose UnifiedDataManager under zinfra.data for legacy tests."""

from zinfra.persistence.unified_data_manager import UnifiedDataManager

__all__ = ["UnifiedDataManager"]
