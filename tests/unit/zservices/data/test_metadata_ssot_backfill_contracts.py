"""
文件路径：tests/unit/zservices/data/test_metadata_ssot_backfill_contracts.py
文件名：test_metadata_ssot_backfill_contracts.py
文件职责：
- 验证 unified metadata SSOT 的关键"读侧契约"不回归（B0/B1）
"""

from __future__ import annotations

import json
from pathlib import Path

from share.types import DataType
from config.data_download_config import (
    DAILY_UPDATE_DATA_TYPES,
    D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES,
    D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES,
    STORAGE_MODE_CONFIG,
)
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
from zservices.data.core.unified_storage_layout import get_file_suffix, get_raw_subdir


def test_metadata_manager_storage_modes_cover_key_types(tmp_path: Path) -> None:
    mm = MetadataManager(metadata_root=str(tmp_path / "meta"))
    assert mm._get_storage_mode(DataType.STOCK) == "symbol_based"
    assert mm._get_storage_mode(DataType.ENHANCED_MONEY_FLOW) == "symbol_based"
    assert mm._get_storage_mode(DataType.CYQ_PERF) == "symbol_based"
    assert mm._get_storage_mode(DataType.FUND_DATA) == "date_based"
    assert mm._get_storage_mode(DataType.MARGIN) == "date_based"
    assert mm._get_storage_mode(DataType.MONEYFLOW_IND_THS) == "date_based"
    assert mm._get_storage_mode(DataType.MONEYFLOW_CNT_THS) == "date_based"
    assert mm._get_storage_mode(DataType.FINA_INDICATOR) == "period_based"
    assert mm._get_storage_mode(DataType.MACRO) == "global_versioned"
    assert mm._get_storage_mode(DataType.THS_INDEX) == "global_versioned"
    assert mm._get_storage_mode(DataType.THS_MEMBER) == "global_versioned"
    assert mm._get_storage_mode(DataType.THS_DAILY) == "date_based"


def test_metadata_manager_storage_modes_follow_download_config_ssot(tmp_path: Path) -> None:
    mm = MetadataManager(metadata_root=str(tmp_path / "meta"))
    for data_type, storage_mode in STORAGE_MODE_CONFIG.items():
        assert mm._get_storage_mode(data_type) == storage_mode


def test_new_d_stage_data_types_have_registered_raw_paths() -> None:
    assert get_raw_subdir(DataType.MONEYFLOW_IND_THS) == "sector/moneyflow_ind_ths/daily"
    assert get_raw_subdir(DataType.MONEYFLOW_CNT_THS) == "sector/moneyflow_cnt_ths/daily"
    assert get_raw_subdir(DataType.CYQ_PERF) == "stock/cyq_perf/symbol"
    assert get_raw_subdir(DataType.INDEX_MINUTE_30M) == "index/minute_30m"
    assert get_file_suffix(DataType.MONEYFLOW_IND_THS) == "moneyflow_ind_ths"
    assert get_file_suffix(DataType.MONEYFLOW_CNT_THS) == "moneyflow_cnt_ths"
    assert get_file_suffix(DataType.CYQ_PERF) == "cyq_perf"
    assert get_file_suffix(DataType.INDEX_MINUTE_30M) == "minute_30m"


def test_d_stage_safe_initial_download_types_keep_cyq_perf_outside_default_full_market() -> None:
    assert D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES == [
        DataType.MONEYFLOW_IND_THS,
        DataType.MONEYFLOW_CNT_THS,
    ]


def test_d_stage_optional_initial_download_types_expose_cyq_perf_with_base_pool_semantics() -> None:
    assert D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES == [
        DataType.CYQ_PERF,
    ]


def test_cyq_perf_is_in_daily_update_types_for_base_pool_incremental_refresh() -> None:
    assert DataType.CYQ_PERF in DAILY_UPDATE_DATA_TYPES


def test_metadata_manager_compat_file_count_and_latest_date(tmp_path: Path) -> None:
    mm = MetadataManager(metadata_root=str(tmp_path))

    # Symbol-based
    mm.update_metadata(
        data_type=DataType.STOCK,
        key="000001.SZ",
        file_path="stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        start_date="20240101",
        end_date="20240103",
        record_count=3,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.save(DataType.STOCK)
    assert mm.get_file_count(DataType.STOCK) == 1
    latest = mm.get_latest_data_date(DataType.STOCK)
    assert latest is not None
    assert latest.strftime("%Y%m%d") == "20240103"

    # Date-based: only downloaded=true counts as file
    mm.update_metadata(
        data_type=DataType.MARGIN,
        key="20240102",
        file_path="stock/margin/daily/20240102_margin.csv",
        start_date="20240102",
        end_date="20240102",
        record_count=10,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.update_metadata(
        data_type=DataType.MARGIN,
        key="20240103",
        file_path="stock/margin/daily/20240103_margin.csv",
        start_date="20240103",
        end_date="20240103",
        record_count=0,
        file_size_kb=0.0,
        downloaded=False,
    )
    mm.save(DataType.MARGIN)
    assert mm.get_file_count(DataType.MARGIN) == 1
    latest2 = mm.get_latest_data_date(DataType.MARGIN)
    assert latest2 is not None
    assert latest2.strftime("%Y%m%d") == "20240102"


def test_metadata_manager_get_index_mapping_returns_storage_mode_specific_index(tmp_path: Path) -> None:
    mm = MetadataManager(metadata_root=str(tmp_path))

    mm.update_metadata(
        data_type=DataType.STOCK,
        key="000001.SZ",
        file_path="stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        start_date="20240101",
        end_date="20240103",
        record_count=3,
        file_size_kb=1.0,
        downloaded=True,
    )
    mm.update_metadata(
        data_type=DataType.MARGIN,
        key="20240102",
        file_path="stock/margin/daily/20240102_margin.csv",
        start_date="20240102",
        end_date="20240102",
        record_count=10,
        file_size_kb=1.0,
        downloaded=True,
    )

    stock_index = mm.get_index_mapping(DataType.STOCK)
    margin_index = mm.get_index_mapping(DataType.MARGIN)

    assert "000001.SZ" in stock_index
    assert stock_index["000001.SZ"]["end_date"] == "20240103"
    assert "20240102" in margin_index
    assert margin_index["20240102"]["record_count"] == 10


def test_metadata_manager_macro_statistics_prefer_yearly_layout(tmp_path: Path) -> None:
    mm = MetadataManager(metadata_root=str(tmp_path))

    mm.update_metadata(
        data_type=DataType.MACRO,
        key="20260202",
        file_path="macro/20260202_macro.csv",
        start_date="20260202",
        end_date="20260202",
        record_count=1,
        file_size_kb=0.17,
        downloaded=True,
    )
    mm.update_metadata(
        data_type=DataType.MACRO,
        key="2025",
        file_path="macro/yearly/2025_macro.csv",
        start_date="20250101",
        end_date="20251231",
        record_count=1408,
        file_size_kb=125.79,
        downloaded=True,
    )
    mm.update_metadata(
        data_type=DataType.MACRO,
        key="2026",
        file_path="macro/yearly/2026_macro.csv",
        start_date="20260101",
        end_date="20261231",
        record_count=685,
        file_size_kb=61.3,
        downloaded=True,
    )

    stats = mm.get_statistics(DataType.MACRO)
    assert stats["total_versions"] == 2
    assert stats["latest_version_date"] == "2026"
    assert stats["total_records"] == 685


def test_update_metadata_no_data_preserves_existing_symbol_file_metadata(tmp_path: Path) -> None:
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "trad_data" / "unified" / "raw"
    core.data_root.mkdir(parents=True, exist_ok=True)
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "meta"))

    rel_path = "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv"
    full_path = core.data_root / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_text(
        "trade_date,ts_code,winner_rate,cost_15pct,cost_50pct,cost_85pct\n"
        "20260311,000001.SZ,0.5,9.0,10.0,11.0\n"
        "20260312,000001.SZ,0.6,9.1,10.1,11.1\n",
        encoding="utf-8",
    )

    core.metadata_manager.update_metadata(
        data_type=DataType.CYQ_PERF,
        key="000001.SZ",
        file_path=None,
        start_date="20260313",
        end_date="20260313",
        record_count=0,
        file_size_kb=0,
        downloaded=False,
        note="no_data_or_not_downloaded",
    )
    core.metadata_manager.save(DataType.CYQ_PERF)

    core._update_metadata_no_data(
        data_type=DataType.CYQ_PERF,
        key="000001.SZ",
        start_date="20260313",
        end_date="20260313",
    )

    entry = core.metadata_manager.get_metadata(DataType.CYQ_PERF, "000001.SZ")
    assert isinstance(entry, dict)
    assert entry["file_path"] == rel_path
    assert entry["start_date"] == "20260311"
    assert entry["end_date"] == "20260312"
    record_count = entry["record_count"]
    assert isinstance(record_count, (str, int, float))
    assert int(record_count) == 2
    assert bool(entry["downloaded"]) is True
    assert entry["note"] == "no_data_existing_local_file_preserved"


def test_metadata_manager_update_repairs_legacy_storage_shape(tmp_path: Path) -> None:
    meta_root = tmp_path / "meta"
    meta_root.mkdir(parents=True, exist_ok=True)
    legacy = {
        "data_type": DataType.FUND_DATA.value,
        "storage_mode": "symbol_based",
        "version": "1.0",
        "created_at": "2026-05-29T00:00:00",
        "last_updated": "2026-05-29T00:00:00",
        "config": {},
        "statistics": {},
        "symbol_index": {},
    }
    (meta_root / "fund_data.meta.json").write_text(
        json.dumps(legacy, ensure_ascii=False),
        encoding="utf-8",
    )

    mm = MetadataManager(metadata_root=str(meta_root))
    mm.update_metadata(
        data_type=DataType.FUND_DATA,
        key="20260529",
        file_path="fund/flow/fund_flow_20260529.csv",
        start_date="20260529",
        end_date="20260529",
        record_count=10,
        file_size_kb=1.0,
        downloaded=True,
    )

    md = mm._cache[DataType.FUND_DATA.value]
    assert md["storage_mode"] == "date_based"
    assert md["legacy_storage_mode"] == "symbol_based"
    date_index = md["date_index"]
    assert isinstance(date_index, dict)
    date_entry = date_index["20260529"]
    assert isinstance(date_entry, dict)
    assert date_entry["downloaded"] is True


def test_unified_download_core_metadata_key_coercion() -> None:
    # date_based / period_based => key should be trade_date (normalized to YYYYMMDD)
    k = UnifiedDataDownloadCore._coerce_metadata_key(
        data_type=DataType.FUND_DATA,
        symbol="ALL",
        trade_date="2026-02-11",
        file_path="fund/flow/fund_flow_20260211.csv",
        storage_mode="date_based",
    )
    assert k == "20260211"

    start, end = UnifiedDataDownloadCore._coerce_metadata_date_range(
        key=k, start_date=None, end_date=None, storage_mode="date_based"
    )
    assert start == "20260211"
    assert end == "20260211"

    # global_versioned => parse from file name when possible
    k2 = UnifiedDataDownloadCore._coerce_metadata_key(
        data_type=DataType.MACRO,
        symbol="macro",
        trade_date=None,
        file_path="macro/20260209_macro.csv",
        storage_mode="global_versioned",
    )
    assert k2 == "20260209"


def test_unified_download_core_metadata_key_coercion_falls_back_when_version_missing() -> None:
    k = UnifiedDataDownloadCore._coerce_metadata_key(
        data_type=DataType.MACRO,
        symbol="macro",
        trade_date=None,
        file_path="macro/latest_macro.csv",
        storage_mode="global_versioned",
    )
    assert k == "macro"

    start, end = UnifiedDataDownloadCore._coerce_metadata_date_range(
        key=k,
        start_date="20260101",
        end_date="20260131",
        storage_mode="symbol_based",
    )
    assert start == "20260101"
    assert end == "20260131"
