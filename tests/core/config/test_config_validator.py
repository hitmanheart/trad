"""
File: tests/core/config/test_config_validator.py
Purpose: Real (non-fake) tests for zinfra.config.config_validator.

Policy:
- No fallback implementations in tests. If the production module is missing,
  tests must fail (fail-fast) to surface real regressions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zinfra.config.config_validator import (
    load_and_validate_config,
    validate_cache_config,
    validate_config_structure,
    validate_data_config,
    validate_services_config,
)


def test_validate_config_structure_valid() -> None:
    cfg = {
        "cache": {"type": "memory", "size": 1000},
        "data": {"batch_size": 100, "timeout": 30},
        "services": {"enabled": True, "port": 8080},
    }
    assert validate_config_structure(cfg) is True


@pytest.mark.parametrize(
    "invalid_cfg",
    [
        None,
        "string",
        [],
        {},
        {"cache": {}},
    ],
)
def test_validate_config_structure_invalid(invalid_cfg: object) -> None:
    assert validate_config_structure(invalid_cfg) is False


@pytest.mark.parametrize(
    "cfg",
    [
        {"type": "memory", "size": 1000},
        {"type": "redis", "host": "localhost", "port": 6379},
        {"type": "file", "path": "/tmp/cache"},
    ],
)
def test_validate_cache_config_valid(cfg: dict[str, Any]) -> None:
    assert validate_cache_config(cfg) is True


@pytest.mark.parametrize(
    "cfg",
    [
        {},
        {"size": 1000},
        {"type": "invalid"},
        {"type": "memory", "size": -1},
    ],
)
def test_validate_cache_config_invalid(cfg: dict[str, Any]) -> None:
    with pytest.raises(AssertionError):
        validate_cache_config(cfg)


@pytest.mark.parametrize(
    "cfg",
    [
        {"batch_size": 100, "timeout": 30},
        {"batch_size": 50, "timeout": 60, "cache_enabled": True},
        {"batch_size": 200, "timeout": 10, "retry_count": 3},
    ],
)
def test_validate_data_config_valid(cfg: dict[str, Any]) -> None:
    assert validate_data_config(cfg) is True


@pytest.mark.parametrize(
    "cfg",
    [
        {},
        {"timeout": 30},
        {"batch_size": 0},
        {"batch_size": 100, "timeout": -1},
    ],
)
def test_validate_data_config_invalid(cfg: dict[str, Any]) -> None:
    with pytest.raises(AssertionError):
        validate_data_config(cfg)


@pytest.mark.parametrize(
    "cfg",
    [
        {"enabled": True, "port": 8080},
        {"enabled": False, "port": 9000, "timeout": 30},
        {"enabled": True, "port": 8080, "workers": 4},
    ],
)
def test_validate_services_config_valid(cfg: dict[str, Any]) -> None:
    assert validate_services_config(cfg) is True


@pytest.mark.parametrize(
    "cfg",
    [
        {},
        {"port": 8080},
        {"enabled": True},
        {"enabled": True, "port": -1},
        {"enabled": True, "port": 70000},
    ],
)
def test_validate_services_config_invalid(cfg: dict[str, Any]) -> None:
    with pytest.raises(AssertionError):
        validate_services_config(cfg)


def test_load_and_validate_config_file(tmp_path: Path) -> None:
    cfg = {
        "cache": {"type": "memory", "size": 1000},
        "data": {"batch_size": 100, "timeout": 30},
        "services": {"enabled": True, "port": 8080},
    }
    p = tmp_path / "test_config.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")

    loaded = load_and_validate_config(str(p))
    assert loaded == cfg

    with pytest.raises(FileNotFoundError):
        load_and_validate_config(str(tmp_path / "missing.json"))
