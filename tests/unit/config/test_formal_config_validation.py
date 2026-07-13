"""
文件路径：tests/unit/config/test_formal_config_validation.py
文件名：test_formal_config_validation.py
文件职责：保护 config.json 的统一加载链不会再绕过最小配置契约校验。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import config.unified_config_v2 as unified_config_module
from config.config_validator import ConfigValidator
from config.unified_config_v2 import UnifiedConfigManagerV2
from share.exceptions.core_exceptions import ConfigurationError


def test_formal_config_document_passes_minimum_validation() -> None:
    payload = json.loads(Path("config/config.json").read_text(encoding="utf-8"))

    valid, errors = ConfigValidator().validate_all_configs(payload)

    assert valid is True
    assert errors == []


def test_minimum_validation_rejects_invalid_section_type() -> None:
    valid, errors = ConfigValidator().validate_all_configs({"training": []})

    assert valid is False
    assert errors == ["配置段 training 必须是对象"]


def test_unified_loader_enforces_minimum_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        unified_config_module,
        "validate_config_document",
        lambda _config: (False, ["forced_validation_failure"]),
    )

    with pytest.raises(ConfigurationError, match="统一配置校验失败"):
        UnifiedConfigManagerV2().get_unified_config()
