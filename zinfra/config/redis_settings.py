"""Redis settings helpers (env-first, fail-fast on empty values).

This module is the SSOT for Redis connection settings in runtime code.
It keeps default behavior unchanged while allowing explicit env overrides.
"""

from __future__ import annotations

import os

ENV_REDIS_HOST_NAMES: tuple[str, ...] = ("TRAD_REDIS_HOST",)
ENV_REDIS_PORT_NAMES: tuple[str, ...] = ("TRAD_REDIS_PORT",)
ENV_REDIS_DB_NAMES: tuple[str, ...] = ("TRAD_REDIS_DB",)

# Legacy keys removed (Option A): keep a single SSOT to avoid split-brain.
LEGACY_REDIS_ENV_NAMES: tuple[str, ...] = (
    "REDIS_HOST",
    "REDIS_PORT",
    "REDIS_DB",
    "REDIS_PASSWORD",
)

DEFAULT_REDIS_HOST = "localhost"
DEFAULT_REDIS_PORT = 6379
DEFAULT_REDIS_DB = 0


def _get_first_env_non_empty(names: tuple[str, ...], *, label: str) -> str | None:
    for env_name in names:
        value = os.getenv(env_name)
        if value is None:
            continue
        stripped = value.strip()
        if stripped == "":
            raise ValueError(f"{label} env var is set but empty: {env_name}")
        return stripped
    return None


def redis_host_from_env() -> str | None:
    _fail_if_legacy_env_present()
    return _get_first_env_non_empty(ENV_REDIS_HOST_NAMES, label="Redis host")


def redis_port_from_env() -> int | None:
    _fail_if_legacy_env_present()
    raw = _get_first_env_non_empty(ENV_REDIS_PORT_NAMES, label="Redis port")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError as e:
        raise ValueError(f"Redis port env var is not an int: {raw!r}") from e


def redis_db_from_env() -> int | None:
    _fail_if_legacy_env_present()
    raw = _get_first_env_non_empty(ENV_REDIS_DB_NAMES, label="Redis db")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError as e:
        raise ValueError(f"Redis db env var is not an int: {raw!r}") from e


def resolve_redis_host(*, default: str = DEFAULT_REDIS_HOST) -> str:
    return redis_host_from_env() or default


def resolve_redis_port(*, default: int = DEFAULT_REDIS_PORT) -> int:
    return redis_port_from_env() or default


def resolve_redis_db(*, default: int = DEFAULT_REDIS_DB) -> int:
    return redis_db_from_env() or default


def _fail_if_legacy_env_present() -> None:
    present = [name for name in LEGACY_REDIS_ENV_NAMES if os.getenv(name) is not None]
    if not present:
        return
    present_sorted = ", ".join(sorted(present))
    raise ValueError(
        "Legacy Redis env vars are no longer supported in this repo. "
        f"Found: {present_sorted}. "
        "Please migrate to: TRAD_REDIS_HOST, TRAD_REDIS_PORT, TRAD_REDIS_DB."
    )
