"""Mongo 配置解析工具（env 优先，fail-fast）。

目的：
- 将运行时/测试链路中重复的 Mongo env 解析逻辑收敛到一处；
- 保持默认行为不变（仅在 env 显式提供时覆盖）；
- env 被设置但为空串时必须 fail-fast，避免“静默失效/隐性回退”。
"""

from __future__ import annotations

import os

ENV_MONGO_URI_NAMES: tuple[str, ...] = ("TRAD_MONGO_URI", "MONGODB_URI", "MONGO_URI")
ENV_MONGO_DB_NAME_NAMES: tuple[str, ...] = (
    "TRAD_MONGO_DB_NAME",
    "MONGODB_DATABASE",
    "MONGO_DB_NAME",
)

DEFAULT_MONGO_URI = "mongodb://mongo:27017"
DEFAULT_MONGO_URI_SLASH = "mongodb://mongo:27017/"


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


def mongo_uri_from_env() -> str | None:
    return _get_first_env_non_empty(ENV_MONGO_URI_NAMES, label="Mongo URI")


def mongo_db_name_from_env() -> str | None:
    return _get_first_env_non_empty(ENV_MONGO_DB_NAME_NAMES, label="Mongo DB name")


def resolve_mongo_uri(*, default: str = DEFAULT_MONGO_URI) -> str:
    return mongo_uri_from_env() or default


def resolve_mongo_db_name(*, default: str) -> str:
    return mongo_db_name_from_env() or default
