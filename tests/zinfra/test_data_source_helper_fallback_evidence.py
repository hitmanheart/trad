"""
文件路径: tests/zinfra/test_data_source_helper_fallback_evidence.py
文件名: test_data_source_helper_fallback_evidence.py
主要功能/职责: 验证 DataSourceHelper 在配置获取失败时保持返回值不变，并 best-effort 写入 legacy fallback 证据。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import NoReturn

import pytest

import zinfra.config.data_source_helper as helper


def test_get_preferred_data_source_records_evidence_on_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.chdir(tmp_path)

    def boom() -> NoReturn:
        raise RuntimeError("boom")

    monkeypatch.setattr(helper, "get_data_source_config", boom)
    caplog.set_level(logging.WARNING)

    got = helper.DataSourceHelper.get_preferred_data_source(data_type="stock_basic", fallback="tushare")
    assert got == "tushare"
    assert "从配置获取数据源失败，使用降级数据源 tushare" in caplog.text

    evidence_path = tmp_path / "runtime_data" / "legacy_fallback_counters.json"
    raw = json.loads(evidence_path.read_text(encoding="utf-8"))

    assert raw["schema_version"] == 1
    assert "modules" in raw

    module_key = "zinfra.config.data_source_helper"
    assert module_key in raw["modules"]
    assert raw["modules"][module_key]["get_preferred_data_source_exception"] == 1
