from __future__ import annotations

from typing import Any

import pytest

from share.di import ServiceNotFoundError, get_global_registry, reset_global_registry
from share.interfaces.i_audit_service import IAuditService
from share.interfaces.i_logger import ILogger


class _TestLogger(ILogger):
    def debug(self, message: str, **kwargs: Any) -> None:  # pragma: no cover
        return None

    def info(self, message: str, **kwargs: Any) -> None:
        return None

    def warning(self, message: str, **kwargs: Any) -> None:  # pragma: no cover
        return None

    def error(
        self, message: str, exception: Exception | None = None, **kwargs: Any
    ) -> None:  # pragma: no cover
        return None

    def critical(
        self, message: str, exception: Exception | None = None, **kwargs: Any
    ) -> None:  # pragma: no cover
        return None

    def log(self, level: str, message: str, **kwargs: Any) -> None:  # pragma: no cover
        return None

    def set_context(self, **kwargs: Any) -> None:  # pragma: no cover
        return None

    def clear_context(self) -> None:  # pragma: no cover
        return None


def test_global_registry_bootstraps_core_services() -> None:
    reset_global_registry()
    registry = get_global_registry()

    logger = registry.get_service(ILogger)
    audit = registry.get_service(IAuditService)

    assert logger is not None
    assert audit is not None
    assert hasattr(logger, "info")
    assert hasattr(audit, "log_audit")


def test_global_registry_can_be_reset() -> None:
    reset_global_registry()
    r1 = get_global_registry()
    reset_global_registry()
    r2 = get_global_registry()
    assert r1 is not r2


def test_register_service_can_override_existing_singleton() -> None:
    reset_global_registry()
    registry = get_global_registry()

    new_logger = _TestLogger()
    registry.register_service(ILogger, new_logger, singleton=True)

    assert registry.get_service(ILogger) is new_logger


def test_get_service_raises_when_missing() -> None:
    reset_global_registry()
    registry = get_global_registry()

    with pytest.raises(ServiceNotFoundError):
        registry.get_service("missing_service")
