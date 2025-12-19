"""DataServiceCoordinator (migration shim).

Legacy path: `zservices.data_service_coordinator.DataServiceCoordinator`.
This is intentionally minimal: it only stores injected dependencies and does not
implement business rules.
"""

from __future__ import annotations

from typing import Any


class DataServiceCoordinator:
    def __init__(
        self,
        data_service: Any | None = None,
        cache_service: Any | None = None,
        validation_service: Any | None = None,
        **_kwargs: Any,
    ) -> None:
        self.data_service = data_service
        self.cache_service = cache_service
        self.validation_service = validation_service

