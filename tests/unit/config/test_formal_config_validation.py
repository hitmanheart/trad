"""
文件路径：tests/unit/config/test_formal_config_validation.py
文件名：test_formal_config_validation.py
文件职责：保护 config.json 的统一加载链不会再绕过最小配置契约校验。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

import config.unified_config_v2 as unified_config_module
from config.config_validator import ConfigValidator
from config.unified_config_v2 import UnifiedConfigManagerV2
from share.exceptions.core_exceptions import ConfigurationError

REPO_ROOT = Path(__file__).resolve().parents[3]
LEGACY_VALIDATOR_MODULE = "zinfra.config.config_validator"
PRODUCTION_SOURCE_ROOTS = (
    "backtest",
    "config",
    "share",
    "strategies",
    "trad_data",
    "zcore",
    "zinfra",
    "zservices",
    "zui",
)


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


def test_formal_config_validator_does_not_manage_version_history() -> None:
    validator = ConfigValidator()
    source = (REPO_ROOT / "config/config_validator.py").read_text(encoding="utf-8")

    assert not hasattr(validator, "current_version")
    assert not hasattr(validator, "version_history_file")
    assert "save_config_version" not in source
    assert "config_version_history" not in source


def test_production_code_does_not_import_legacy_config_validator() -> None:
    offenders: list[str] = []
    legacy_implementation = "zinfra/config/config_validator.py"
    legacy_source = (REPO_ROOT / legacy_implementation).read_text(encoding="utf-8")

    assert "Legacy compatibility surface" in legacy_source
    assert "正式主配置必须使用" in legacy_source

    for root_name in PRODUCTION_SOURCE_ROOTS:
        for path in sorted((REPO_ROOT / root_name).rglob("*.py")):
            relative_path = path.relative_to(REPO_ROOT).as_posix()
            if relative_path == legacy_implementation:
                continue

            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
            imports_legacy_validator = any(
                isinstance(node, ast.ImportFrom) and node.module == LEGACY_VALIDATOR_MODULE
                for node in ast.walk(tree)
            )
            imports_legacy_module = any(
                isinstance(node, ast.Import)
                and any(alias.name == LEGACY_VALIDATOR_MODULE for alias in node.names)
                for node in ast.walk(tree)
            )
            dynamically_imports_legacy_validator = any(
                isinstance(node, ast.Constant) and node.value == LEGACY_VALIDATOR_MODULE
                for node in ast.walk(tree)
            )
            if (
                imports_legacy_validator
                or imports_legacy_module
                or dynamically_imports_legacy_validator
            ):
                offenders.append(relative_path)

    assert offenders == []
