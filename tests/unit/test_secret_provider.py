"""
文件路径：tests/unit/test_secret_provider.py
文件名：test_secret_provider.py
文件职责：保护统一密钥读取器的基础语义，避免未来再次出现空值静默、引用名漂移或掩码泄露。
"""

from __future__ import annotations

import pytest

from zinfra.config.secret_provider import SecretProvider


def test_secret_provider_required_and_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNIT_TEST_SECRET", "secret-value")
    provider = SecretProvider(auto_load_dotenv=False)

    assert provider.get_required("UNIT_TEST_SECRET") == "secret-value"
    assert provider.get_optional("UNIT_TEST_SECRET", default="x") == "secret-value"
    assert provider.resolve_secret_ref("env:UNIT_TEST_SECRET", default="") == "secret-value"
    assert provider.get_optional("UNIT_TEST_SECRET_MISSING", default="fallback") == "fallback"


def test_secret_provider_rejects_blank_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNIT_TEST_SECRET_EMPTY", "   ")
    provider = SecretProvider(auto_load_dotenv=False)

    with pytest.raises(ValueError, match="Secret env var is set but empty"):
        provider.get_required("UNIT_TEST_SECRET_EMPTY")


def test_secret_provider_mask_hides_middle() -> None:
    assert SecretProvider.mask("") == ""
    assert SecretProvider.mask("12345678") == "********"
    assert SecretProvider.mask("sk-test-12345678").startswith("sk-t")
    assert SecretProvider.mask("sk-test-12345678").endswith("5678")
