from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ServiceGovernanceBase(Protocol):
    """Legacy compatibility surface for governance-style services.

    This is intentionally a structural (runtime-checkable) Protocol so older
    tests/callers can use `isinstance(x, ServiceGovernanceBase)` without
    requiring a specific inheritance chain.
    """

    service_name: str
    logger: Any
    is_initialized: Any

