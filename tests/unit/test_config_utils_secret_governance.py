"""
文件路径：tests/unit/test_config_utils_secret_governance.py
文件名：test_config_utils_secret_governance.py
文件职责：保护缺失配置文件时不会把真实 Tushare 密钥回写进新生成的配置文件。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from config.config_utils import load_config


def test_load_config_missing_file_does_not_persist_tushare_secret(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-env")

    config_path = tmp_path / "generated_config.json"
    loaded = load_config(str(config_path))
    raw = json.loads(config_path.read_text(encoding="utf-8"))

    assert isinstance(loaded, dict)
    assert raw["api_keys"]["tushare"] == ""
    assert "token-from-env" not in config_path.read_text(encoding="utf-8")
