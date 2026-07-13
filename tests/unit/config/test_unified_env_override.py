"""
文件路径：tests/unit/config/test_unified_env_override.py
文件名：test_unified_env_override.py
文件职责：保护统一配置环境变量覆盖的既有 fail-fast、嵌套赋值与标量转换语义。
"""

from __future__ import annotations

import pytest

from config.unified_env_override import apply_env_overrides, convert_env_value
from share.exceptions.core_exceptions import ConfigurationError


def test_apply_env_overrides_preserves_typed_nested_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_REDIS_PORT", "6380")
    monkeypatch.setenv("LEARNING_RATE", "0.025")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    payload: dict[str, object] = {}

    apply_env_overrides(payload)

    redis = payload.get("redis")
    training = payload.get("training")
    system = payload.get("system")
    assert isinstance(redis, dict)
    assert isinstance(training, dict)
    assert isinstance(system, dict)
    assert redis["port"] == 6380
    assert training["learning_rate"] == 0.025
    assert system["log_level"] == "DEBUG"


def test_apply_env_overrides_rejects_legacy_environment_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MONGO_HOST", "legacy-mongo")

    with pytest.raises(ConfigurationError, match="Legacy env vars"):
        apply_env_overrides({})


def test_apply_env_overrides_rejects_empty_redis_contract_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_REDIS_HOST", "")

    with pytest.raises(ValueError, match="TRAD_REDIS_HOST must not be empty"):
        apply_env_overrides({})


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("7", 7), ("0.5", 0.5), ("true", True), ("False", False), ("value", "value")],
)
def test_convert_env_value_preserves_legacy_scalar_conversion(raw: str, expected: object) -> None:
    assert convert_env_value(raw) == expected
