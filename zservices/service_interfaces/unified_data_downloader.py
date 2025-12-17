"""UnifiedDataDownloader service interface shim.

This module exists to provide a stable import path for governance adapters and callers.
It intentionally keeps the runtime import of the legacy implementation lazy to avoid
import-time side effects.
"""

from __future__ import annotations

from typing import Any


class UnifiedDataDownloader:
    """Compatibility wrapper for the legacy UnifiedDataDownloader implementation.

    Notes:
    - The legacy implementation lives at `zservices.data.unified_data_downloader`.
    - Import is delayed until instantiation to avoid import-time side effects.
    - If the legacy implementation cannot be imported, we fail fast with a clear error.
    """

    def __init__(self, config_manager: Any = None, **kwargs: Any):
        try:
            from zservices.data.unified_data_downloader import UnifiedDataDownloader as _Legacy
        except Exception as e:  # pragma: no cover
            raise ImportError(
                "Legacy UnifiedDataDownloader is not available. "
                "Migrate callers to the new download facade/service, or restore the legacy module.",
            ) from e

        # Support both positional and keyword config_manager usage patterns.
        try:
            self._impl = _Legacy(config_manager=config_manager, **kwargs)
        except TypeError:
            self._impl = _Legacy(config_manager, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._impl, name)
