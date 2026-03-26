"""
文件路径: tests/unit/zservices/data/test_metadata_manager_atomic_save.py
文件名: test_metadata_manager_atomic_save.py
文件职责: 回归测试 unified metadata SSOT 的原子写入（不依赖 legacy DataMetaManager）。
"""

from __future__ import annotations

import json
from pathlib import Path

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager


def test_metadata_manager_save_is_atomic_and_writes_expected_content(tmp_path: Path) -> None:
    mm = MetadataManager(metadata_root=str(tmp_path))

    dt = DataType.STOCK
    mm.load(dt)
    mm.update_metadata(
        data_type=dt,
        key="000001.SZ",
        file_path="stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        start_date="2024-01-01",
        end_date="2024-01-02",
        record_count=2,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.save(dt)

    out = tmp_path / "stock.meta.json"
    assert out.exists()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload.get("data_type") == dt.value
    assert isinstance(payload.get("symbol_index"), dict)
    assert "000001.SZ" in payload["symbol_index"]

    # 原子写入约束：不应残留临时文件
    assert list(tmp_path.glob("*.tmp")) == []
