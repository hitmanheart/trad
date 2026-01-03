"""Path settings helpers (env-first, fail-fast on empty values).

This module is the SSOT for runtime path settings such as data_dir.
"""

from __future__ import annotations

import os

ENV_DATA_DIR_NAMES: tuple[str, ...] = ("TRAD_DATA_DIR", "TEST_DATA_DIR", "DATA_DIR")

DEFAULT_DATA_DIR = "/app/trad_data"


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


def data_dir_from_env() -> str | None:
    return _get_first_env_non_empty(ENV_DATA_DIR_NAMES, label="Data dir")


def resolve_data_dir(*, default: str = DEFAULT_DATA_DIR) -> str:
    resolved = data_dir_from_env() or default
    normalized = resolved.replace("\\", "/").rstrip("/")
    if normalized.endswith("/unified") or normalized.endswith("/test_unified"):
        raise ValueError(
            "Data dir env must point to the trad_data root (NOT to a unified subdir). "
            f"Got: {resolved!r}. Example: TRAD_DATA_DIR=/app/trad_data",
        )
    return resolved
