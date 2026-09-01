"""
文件路径：tests/tools/test_unified_metadata_recent_consistency_check.py
文件名：test_unified_metadata_recent_consistency_check.py
主要功能/职责：
- 验证 unified_metadata_recent_consistency_check 的核心逻辑能发现：
  - raw 新文件存在但 meta 缺失（raw_only_dates_recent）
  - meta 指向的文件不存在（missing_raw_files / meta_only_dates_recent）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from share.types import DataType
from tools.diagnostics import unified_metadata_recent_consistency_check as tool
from zservices.data.core.metadata_manager import MetadataManager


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

    out = tool.run_recent_consistency_check(
        raw_root=raw_root,
        metadata_root=meta_root,
        data_types=[dt],
        recent_days=7,
        sample_symbols=10,
        seed=7,
    )

    per_type = cast(dict[str, Any], out["per_type"])
    per = cast(dict[str, Any], per_type[dt.value])
    assert per["status"] == "findings"
    findings = cast(dict[str, Any], per["findings"])

    # raw-only: file exists but meta missing
    assert "raw_only_dates_recent" in findings
    assert "20260202" in findings["raw_only_dates_recent"]

    # meta-only: meta exists but file missing on disk
    assert "meta_only_dates_recent" in findings
    assert "20260203" in findings["meta_only_dates_recent"]
    assert "missing_raw_files" in findings
    assert any("20260203" in s for s in findings["missing_raw_files"])


def test_fina_indicator_ignores_pit_namespace_when_checking_quarterly(tmp_path: Path) -> None:
    raw_root = tmp_path / "unified" / "raw"
    meta_root = tmp_path / "unified" / "metadata"
    quarterly = raw_root / "stock" / "fina_indicator" / "quarterly"
    pit = raw_root / "stock" / "fina_indicator" / "pit"
    quarterly.mkdir(parents=True, exist_ok=True)
    pit.mkdir(parents=True, exist_ok=True)
    (quarterly / "20260630_fina_indicator.csv").write_text(
        "ts_code,end_date\n000001.SZ,20260630\n", encoding="utf-8"
    )
    (pit / "20260828_fina_pit.csv").write_text(
        "symbol,pit_date\n000001.SZ,20260828\n", encoding="utf-8"
    )

    mm = MetadataManager(metadata_root=str(meta_root))
    mm.update_metadata(
        data_type=DataType.FINA_INDICATOR,
        key="20260630",
        file_path="stock/fina_indicator/quarterly/20260630_fina_indicator.csv",
        start_date="20260630",
        end_date="20260630",
        record_count=1,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.update_metadata(
        data_type=DataType.FINA_INDICATOR,
        key="20260828",
        file_path="stock/fina_indicator/pit/20260828_fina_pit.csv",
        start_date="20260828",
        end_date="20260828",
        record_count=1,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.save(DataType.FINA_INDICATOR)

    out = tool.run_recent_consistency_check(
        raw_root=raw_root,
        metadata_root=meta_root,
        data_types=[DataType.FINA_INDICATOR],
        recent_days=7,
        sample_symbols=10,
        seed=7,
    )
    per = cast(dict[str, Any], cast(dict[str, Any], out["per_type"])[DataType.FINA_INDICATOR.value])
    assert per["status"] == "ok"


def test_margin_detects_partial_exchange_coverage_even_when_metadata_matches(tmp_path: Path) -> None:
    raw_root = tmp_path / "unified" / "raw"
    meta_root = tmp_path / "unified" / "metadata"
    base = raw_root / "stock" / "margin" / "daily"
    base.mkdir(parents=True, exist_ok=True)
    (base / "20260828_margin.csv").write_text(
        "symbol,date,margin_balance\n600001.SH,20260828,1\n",
        encoding="utf-8",
    )

    mm = MetadataManager(metadata_root=str(meta_root))
    mm.update_metadata(
        data_type=DataType.MARGIN,
        key="20260828",
        file_path="stock/margin/daily/20260828_margin.csv",
        start_date="20260828",
        end_date="20260828",
        record_count=1,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.save(DataType.MARGIN)

    out = tool.run_recent_consistency_check(
        raw_root=raw_root,
        metadata_root=meta_root,
        data_types=[DataType.MARGIN],
        recent_days=7,
        sample_symbols=10,
        seed=7,
    )
    per = cast(dict[str, Any], cast(dict[str, Any], out["per_type"])[DataType.MARGIN.value])
    assert per["status"] == "findings"
    findings = cast(dict[str, Any], per["findings"])
    coverage = cast(dict[str, Any], findings["margin_exchange_coverage"])["20260828"]
    assert coverage["status"] == "partial"
    assert coverage["observed_exchanges"] == ["SH"]
    assert coverage["missing_exchanges"] == ["SZ", "BJ"]


def test_margin_accepts_complete_exchange_coverage(tmp_path: Path) -> None:
    raw_root = tmp_path / "unified" / "raw"
    meta_root = tmp_path / "unified" / "metadata"
    base = raw_root / "stock" / "margin" / "daily"
    base.mkdir(parents=True, exist_ok=True)
    (base / "20260828_margin.csv").write_text(
        "symbol,date,margin_balance\n"
        "600001.SH,20260828,1\n"
        "000001.SZ,20260828,1\n"
        "920001.BJ,20260828,1\n",
        encoding="utf-8",
    )

    mm = MetadataManager(metadata_root=str(meta_root))
    mm.update_metadata(
        data_type=DataType.MARGIN,
        key="20260828",
        file_path="stock/margin/daily/20260828_margin.csv",
        start_date="20260828",
        end_date="20260828",
        record_count=3,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.save(DataType.MARGIN)

    out = tool.run_recent_consistency_check(
        raw_root=raw_root,
        metadata_root=meta_root,
        data_types=[DataType.MARGIN],
        recent_days=7,
        sample_symbols=10,
        seed=7,
    )
    per = cast(dict[str, Any], cast(dict[str, Any], out["per_type"])[DataType.MARGIN.value])
    assert per["status"] == "ok"
