"""
文件路径：zinfra/config/secret_provider.py
文件名：secret_provider.py
文件职责：
- 提供项目敏感密钥的统一读取入口，避免业务代码散落 `os.getenv(...)`；
- 统一处理 `.env` 加载、空值 fail-fast、引用名解析与掩码展示；
- 作为密钥治理契约的最小实现，不替代外部专业 Secret Manager。
"""

from __future__ import annotations

import os
from os import PathLike
from typing import IO

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - import-time optional dependency
    def load_dotenv(
        dotenv_path: str | PathLike[str] | None = None,
        stream: IO[str] | None = None,
        verbose: bool = False,
        override: bool = False,
        interpolate: bool = True,
        encoding: str | None = "utf-8",
    ) -> bool:
        _ = (dotenv_path, stream, verbose, override, interpolate, encoding)
        return False


class SecretProvider:
    """统一密钥读取器。"""

    def __init__(self, *, auto_load_dotenv: bool = True) -> None:
        if auto_load_dotenv:
            load_dotenv()

    @staticmethod
    def normalize_secret_ref(secret_ref: str | None) -> str:
        raw = str(secret_ref or "").strip()
        if raw.lower().startswith("env:"):
            raw = raw[4:].strip()
        return raw

    def _read_env_secret(self, secret_name: str | None) -> str | None:
        normalized = self.normalize_secret_ref(secret_name)
        if not normalized:
            raise ValueError("secret_name_empty")
        value = os.getenv(normalized)
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError(f"Secret env var is set but empty: {normalized}")
        return stripped

    def get_required(self, secret_name: str | None) -> str:
        normalized = self.normalize_secret_ref(secret_name)
        value = self._read_env_secret(normalized)
        if value is None:
            raise ValueError(f"Missing required secret env var: {normalized}")
        return value

    def get_optional(self, secret_name: str | None, *, default: str = "") -> str:
        normalized = self.normalize_secret_ref(secret_name)
        if not normalized:
            return str(default)
        value = self._read_env_secret(normalized)
        return value if value is not None else str(default)

    def resolve_secret_ref(self, secret_ref: str | None, *, default: str = "") -> str:
        normalized = self.normalize_secret_ref(secret_ref)
        if not normalized:
            return str(default)
        return self.get_optional(normalized, default=default)

    @staticmethod
    def mask(secret_value: str | None) -> str:
        raw = str(secret_value or "")
        if not raw:
            return ""
        if len(raw) <= 8:
            return "*" * len(raw)
        return f"{raw[:4]}***{raw[-4:]}"


_secret_provider = SecretProvider()


def get_secret_provider() -> SecretProvider:
    return _secret_provider


__all__ = [
    "SecretProvider",
    "get_secret_provider",
]
