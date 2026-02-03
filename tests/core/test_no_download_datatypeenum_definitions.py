"""
文件路径：tests/core/test_no_download_datatypeenum_definitions.py
文件名：test_no_download_datatypeenum_definitions.py
主要功能/职责：
- 治理门禁：禁止在下载接口侧重新引入 DataTypeEnum 定义，防止数据类型口径再次分裂。
"""

from __future__ import annotations

from pathlib import Path


def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def test_no_datatypeenum_definition_in_download_interfaces() -> None:
    # Keep the guard narrowly scoped to download interface modules; other "DataTypeEnum"
    # identifiers may exist legitimately in the codebase (e.g. market data enums).
    paths = [
        "zcore/interfaces/i_data_download_service.py",
        "zinfra/interfaces/i_data_download_service.py",
    ]
    for p in paths:
        assert "class DataTypeEnum" not in _read(p), f"unexpected DataTypeEnum definition found in {p}"
