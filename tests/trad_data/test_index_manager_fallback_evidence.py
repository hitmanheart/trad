"""
文件路径: tests/trad_data/test_index_manager_fallback_evidence.py
文件名: test_index_manager_fallback_evidence.py
主要功能/职责: 验证 IndexManager 在索引/别名文件异常时保持回退语义不变，并 best-effort 写入 legacy fallback 证据。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from trad_data.index_manager import IndexManager


def test_index_manager_records_evidence_on_invalid_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    alias_path = tmp_path / "aliases.json"
    index_path = tmp_path / "index.json"

    alias_path.write_text("{bad json", encoding="utf-8")
    index_path.write_text("{bad json", encoding="utf-8")

    mgr = IndexManager(
        "index_manager",
        auto_initialize=False,
        config={
            "index_manager": {
                "index_file_path": str(index_path),
                "alias_file_path": str(alias_path),
            },
        },
    )
    mgr.initialize(index_file_path=str(index_path), alias_file_path=str(alias_path))

    # Load failures should fall back to empty structures
    assert mgr.index_cache == {}

    evidence_path = tmp_path / "runtime_data" / "legacy_fallback_counters.json"
    raw = json.loads(evidence_path.read_text(encoding="utf-8"))

    module_key = "trad_data.index_manager"
    assert raw["schema_version"] == 1
    assert module_key in raw["modules"]
    assert raw["modules"][module_key]["load_symbol_aliases_error"] == 1
    assert raw["modules"][module_key]["load_index_error"] == 1
