"""
文件路径: tests/trad_data/test_data_meta_manager_export_metadata.py
文件名: test_data_meta_manager_export_metadata.py
主要功能/职责: 回归测试 DataMetaManager.export_metadata 的原子写入实现，避免错误导入导致运行时崩溃。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from trad_data.metadata.data_meta_manager import DataMetaManager


class _TestMetaManager(DataMetaManager):
    """最小可初始化子类：用于覆盖 export_metadata 的文件写入路径。"""

    def __init__(self, *, metadata_dir: Path):
        super().__init__(config={"metadata_dir": str(metadata_dir), "enable_cache": False})

    def _initialize(self) -> None:
        # 使用固定 data_type，避免依赖真实数据目录结构
        self._initialize_common("test")


def test_export_metadata_uses_atomic_writer(tmp_path: Path, monkeypatch) -> None:
    mgr = _TestMetaManager(metadata_dir=tmp_path)

    fake_metadata: dict[str, Any] = {"hello": "world", "count": 1}
    monkeypatch.setattr(mgr, "get_metadata", lambda *_, **__: fake_metadata)

    out_path = tmp_path / "out.json"
    got = mgr.export_metadata(out_path)

    assert got == out_path
    assert out_path.exists()

    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded == fake_metadata
