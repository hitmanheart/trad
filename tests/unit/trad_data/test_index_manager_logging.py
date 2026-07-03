"""
文件路径：tests/unit/trad_data/test_index_manager_logging.py
文件名：test_index_manager_logging.py
文件职责：验证 trad_data.index_manager 在加载、保存和批量更新路径使用参数化日志。
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pytest

from trad_data import index_manager as index_manager_module
from trad_data.index_manager import IndexManager


def _build_manager(tmp_path: Path) -> IndexManager:
    index_path = tmp_path / "index.json"
    alias_path = tmp_path / "aliases.json"
    return IndexManager(
        "index_manager",
        auto_initialize=False,
        config={
            "index_manager": {
                "index_file_path": str(index_path),
                "alias_file_path": str(alias_path),
            },
        },
    )


@pytest.fixture
def isolated_fallback_counters() -> Generator[None, None, None]:
    saved = dict(index_manager_module._FALLBACK_COUNTERS)
    index_manager_module._FALLBACK_COUNTERS.clear()
    yield
    index_manager_module._FALLBACK_COUNTERS.clear()
    index_manager_module._FALLBACK_COUNTERS.update(saved)


def test_index_manager_load_symbol_aliases_logs_parameterized_info(tmp_path: Path) -> None:
    alias_path = tmp_path / "aliases.json"
    alias_path.write_text('{"000001.SZ":"000001.SZ","000002.SZ":"000002.SZ"}', encoding="utf-8")
    mgr = _build_manager(tmp_path)

    with patch.object(mgr.logger, "info") as mock_info:
        mgr.initialize(index_file_path=str(tmp_path / "index.json"), alias_file_path=str(alias_path))

    assert any(call.args == ("Loaded %s symbol aliases from %s", 2, alias_path) for call in mock_info.call_args_list)


def test_index_manager_load_index_logs_parameterized_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_fallback_counters,
) -> None:
    monkeypatch.chdir(tmp_path)
    index_path = tmp_path / "index.json"
    index_path.write_text("{bad json", encoding="utf-8")
    mgr = _build_manager(tmp_path)

    with patch.object(mgr.logger, "error") as mock_error:
        mgr.initialize(index_file_path=str(index_path), alias_file_path=str(tmp_path / "aliases.json"))

    assert mock_error.call_args_list[0].args[0] == "Failed to load index file: %s"


def test_index_manager_save_index_logs_parameterized_info(tmp_path: Path) -> None:
    mgr = _build_manager(tmp_path)
    mgr.initialize(
        index_file_path=str(tmp_path / "index.json"),
        alias_file_path=str(tmp_path / "aliases.json"),
    )
    mgr.index_cache = {"000001.SZ_daily": {"symbol": "000001.SZ"}}

    with patch.object(mgr.logger, "info") as mock_info:
        mgr.save_index()

    assert any(call.args == ("Successfully saved index with %s entries.", 1) for call in mock_info.call_args_list)
