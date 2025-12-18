"""Base adapter contract for UnifiedDataDownloader governance wrappers (zcore-local).

This mirrors the minimal API expected by legacy adapters under `zcore.rules.governance.adapters`
without importing `zservices` (to keep layered architecture constraints intact).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from zinfra.interfaces.i_config_manager import IConfigManager


class BaseUnifiedDataDownloaderAdapter(ABC):
    """Minimal base adapter contract for UnifiedDataDownloader adapters."""

    def __init__(self, config_manager: IConfigManager, service_name: str):
        self.config_manager = config_manager
        self.service_name = service_name
        self._metrics: dict[str, Any] = {
            "total_downloads": 0,
            "successful_downloads": 0,
            "failed_downloads": 0,
            "last_download_time": None,
            "average_download_time": 0.0,
            "total_download_time": 0.0,
        }

    def health_check(self) -> dict[str, Any]:
        """Return a health payload suitable for callers/monitors."""
        try:
            details = self._collect_detailed_health_info()
            return {
                "service": self.service_name,
                "status": details.get("status", "unknown"),
                "details": details,
                "checked_at": datetime.now().isoformat(),
            }
        except Exception as e:  # pragma: no cover
            return {
                "service": self.service_name,
                "status": "unhealthy",
                "error": str(e),
                "checked_at": datetime.now().isoformat(),
            }

    def shutdown(self) -> bool:
        """Shutdown the adapter and release resources."""
        return self._perform_shutdown()

    @abstractmethod
    def _collect_detailed_health_info(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def _perform_shutdown(self) -> bool:
        raise NotImplementedError
