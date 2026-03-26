"""
文件路径：tests/tools/test_unified_metadata_recent_consistency_check.py
文件名：test_unified_metadata_recent_consistency_check.py
主要功能/职责：
- 验证 unified_metadata_recent_consistency_check 的核心逻辑能发现：
  - raw 新文件存在但 meta 缺失（raw_only_dates_recent）
  - meta 指向的文件不存在（missing_raw_files / meta_only_dates_recent）
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager


def _load_tool_module() -> object:
    tool_path = Path("tools/diagnostics/unified_metadata_recent_consistency_check.py").resolve()
    spec = importlib.util.spec_from_file_location("unified_metadata_recent_consistency_check", str(tool_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_recent_consistency_detects_raw_only_and_meta_only(tmp_path: Path) -> None:
    raw_root = tmp_path / "unified" / "raw"
    meta_root = tmp_path / "unified" / "metadata"
    raw_root.mkdir(parents=True, exist_ok=True)
    meta_root.mkdir(parents=True, exist_ok=True)

    # Arrange: margin (date_based) uses a single directory with daily snapshots.
    dt = DataType.MARGIN
    base = raw_root / "stock" / "margin" / "daily"
    base.mkdir(parents=True, exist_ok=True)

    # Create raw files for two dates; only one is indexed in meta.
    f1 = base / "margin_20260201.csv"
    f2 = base / "margin_20260202.csv"
    f1.write_text("trade_date,x\n20260201,1\n", encoding="utf-8")
    f2.write_text("trade_date,x\n20260202,1\n", encoding="utf-8")

    mm = MetadataManager(metadata_root=str(meta_root))
    mm.update_metadata(
        data_type=dt,
        key="20260201",
        file_path="stock/margin/daily/margin_20260201.csv",
        start_date="20260201",
        end_date="20260201",
        record_count=1,
        file_size_kb=1.0,
        downloaded=True,
    )
    # Also add a meta-only date that doesn't exist on disk.
    mm.update_metadata(
        data_type=dt,
        key="20260203",
        file_path="stock/margin/daily/margin_20260203.csv",
        start_date="20260203",
        end_date="20260203",
        record_count=1,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.save(dt)

    tool = _load_tool_module()
    out = tool.run_recent_consistency_check(  # type: ignore[attr-defined]
        raw_root=raw_root,
        metadata_root=meta_root,
        data_types=[dt],
        recent_days=7,
        sample_symbols=10,
        seed=7,
    )

    per = out["per_type"][dt.value]
    assert per["status"] == "findings"
    findings = per["findings"]

    # raw-only: file exists but meta missing
    assert "raw_only_dates_recent" in findings
    assert "20260202" in findings["raw_only_dates_recent"]

    # meta-only: meta exists but file missing on disk
    assert "meta_only_dates_recent" in findings
    assert "20260203" in findings["meta_only_dates_recent"]
    assert "missing_raw_files" in findings
    assert any("20260203" in s for s in findings["missing_raw_files"])
