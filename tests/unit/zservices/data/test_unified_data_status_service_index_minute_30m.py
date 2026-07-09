"""
文件路径：tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py
文件名：test_unified_data_status_service_index_minute_30m.py
文件职责：验证 INDEX_MINUTE_30M 只读 metadata 状态可见性。
"""

import ast
from pathlib import Path
from typing import Any, cast

from config.data_download_config import (
    D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES,
    D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES,
    DAILY_UPDATE_DATA_TYPES,
)
from share.types import DataStatusLevel
from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.data_download_web_service import DataDownloadWebService
from zservices.data.unified_data_status_service import DataGapInfo
from zservices.data.unified_data_status_service import DataStatusInfo
from zservices.data.unified_data_status_service import UnifiedDataStatusService
from zservices.data.unified_data_status_service import resolve_data_status_cache_manager


class _MemoryStatusCache:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def get(self, key: str, default: object = None) -> object:
        return self.values.get(key, default)

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        self.values[key] = value
        return True

    def delete(self, key: str) -> bool:
        self.values.pop(key, None)
        return True

    def clear(self, pattern: str | None = None) -> int:
        if pattern is None:
            count = len(self.values)
            self.values.clear()
            return count
        keys = [key for key in self.values if pattern in key]
        for key in keys:
            self.values.pop(key, None)
        return len(keys)

    def get_keys(self) -> list[str]:
        return list(self.values)

    def get_stats(self) -> dict[str, object]:
        return {"total_keys": len(self.values)}


def test_unified_data_status_service_import_surface_stays_readout_scoped() -> None:
    root = Path(__file__).resolve().parents[4]
    service_module = "zservices.data.unified_data_status_service"
    allowed_paths = {
        Path("zservices/data/data_download_web_service.py"),
        Path("zservices/data/data_operation_service_orchestration_mixin.py"),
        Path("zui/components/data_status_display.py"),
        Path("zui/mixins/download_mixin.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "unified_data_status_service" not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == service_module:
                            violations.append(f"{relative_path.as_posix()}: import {service_module}")
                elif isinstance(node, ast.ImportFrom) and node.module == service_module:
                    violations.append(f"{relative_path.as_posix()}: from {service_module} import ...")

    assert not violations, (
        "unified_data_status_service 只允许 data web / data operation / UI readout 消费；"
        "新消费者应优先通过 DataDownloadFacade、DataDownloadWebService 或明确 readout adapter 接入。\n"
        + "\n".join(violations)
    )


def test_data_status_cache_manager_prefers_explicit_injection() -> None:
    cache = _MemoryStatusCache()

    resolved = resolve_data_status_cache_manager(cache)
    service = UnifiedDataStatusService(gap_analysis_service=object(), cache_manager=cache)

    assert resolved is cache
    assert service.cache_manager is cache


def test_data_status_service_uses_persistence_cache_resolver_not_web_strategy_manager() -> None:
    source = Path("zservices/data/unified_data_status_service.py").read_text(encoding="utf-8")

    assert "zinfra.web_performance.unified_cache_engine.cache_strategy_manager" not in source
    assert "resolve_cache_strategy_manager" in source


def test_data_status_cache_manager_uses_persistence_data_status_strategy() -> None:
    cache = resolve_data_status_cache_manager()

    assert cache is not None
    cache.set("stock_probe", {"ok": True})
    try:
        assert cache.get("stock_probe") == {"ok": True}
        assert "stock_probe" in cache.get_keys()
    finally:
        cache.delete("stock_probe")


def test_data_status_cache_clear_and_stats_use_current_cache_contract() -> None:
    cache = _MemoryStatusCache()
    cache.set("stock_a", 1)
    cache.set("fund_data_b", 2)
    service = UnifiedDataStatusService(gap_analysis_service=object(), cache_manager=cache)

    assert service.clear_cache("stock") is True
    assert cache.get("stock_a") is None
    assert cache.get("fund_data_b") == 2

    stats = service.get_cache_stats()
    assert stats["total_keys"] == 1
    assert stats["keys_by_type"] == {"fund": 1}


def test_metadata_status_summary_default_excludes_retired_index_minute_30m(tmp_path: Path) -> None:
    service = cast(Any, UnifiedDataStatusService)()
    service.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    assert service.get_metadata_status_summary() == []


def test_index_minute_30m_metadata_status_summary_reports_missing_metadata(tmp_path: Path) -> None:
    service = cast(Any, UnifiedDataStatusService)()
    service.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    rows = service.get_metadata_status_summary([DataType.INDEX_MINUTE_30M])

    assert rows == [
        {
            "data_type": "index_minute_30m",
            "storage_mode": "symbol_based",
            "available": False,
            "missing_reason": "metadata_missing",
            "file_count": 0,
            "latest_date": None,
        }
    ]


def test_index_minute_30m_metadata_status_summary_reports_minute_fields(tmp_path: Path) -> None:
    metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    metadata_manager.update_metadata(
        DataType.INDEX_MINUTE_30M,
        "000300.SH",
        file_path="index/minute_30m/000300.SH_minute_30m.csv",
        start_date="20260520",
        end_date="20260522",
        record_count=18,
        downloaded=True,
        latest_trade_time="2026-05-22 15:00:00",
        bars_per_day_min=9,
        bars_per_day_median=9.0,
        time_grid_version="cn_a_share_index_30m_v1",
    )
    metadata_manager.update_metadata(
        DataType.INDEX_MINUTE_30M,
        "399006.SZ",
        file_path="index/minute_30m/399006.SZ_minute_30m.csv",
        start_date="20260520",
        end_date="20260521",
        record_count=18,
        downloaded=True,
        latest_trade_time="2026-05-21 15:00:00",
        bars_per_day_min=8,
        bars_per_day_median=9.0,
        time_grid_version="cn_a_share_index_30m_v1",
    )
    metadata_manager.save(DataType.INDEX_MINUTE_30M)

    service = cast(Any, UnifiedDataStatusService)()
    service.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    rows = service.get_metadata_status_summary(["index_minute_30m"])

    assert len(rows) == 1
    row = rows[0]
    assert row["data_type"] == "index_minute_30m"
    assert row["storage_mode"] == "symbol_based"
    assert row["available"] is True
    assert row["missing_reason"] is None
    assert row["file_count"] == 2
    assert row["latest_date"] == "2026-05-22"
    assert row["latest_trade_time"] == "2026-05-22 15:00:00"
    assert row["bars_per_day_min"] == 8
    assert row["bars_per_day_median"] == 9.0
    assert row["time_grid_version"] == "cn_a_share_index_30m_v1"
    assert row["time_grid_versions"] == ["cn_a_share_index_30m_v1"]


def test_data_download_web_service_exposes_index_minute_30m_metadata_status_summary(
    tmp_path: Path,
) -> None:
    service = DataDownloadWebService.__new__(DataDownloadWebService)
    service.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    rows = service.get_metadata_status_summary([DataType.INDEX_MINUTE_30M])

    assert rows[0]["data_type"] == "index_minute_30m"
    assert rows[0]["available"] is False
    assert rows[0]["missing_reason"] == "metadata_missing"


def test_index_minute_30m_stays_out_of_default_download_sets() -> None:
    assert DataType.INDEX_MINUTE_30M not in DAILY_UPDATE_DATA_TYPES
    assert DataType.INDEX_MINUTE_30M not in D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES
    assert DataType.INDEX_MINUTE_30M not in D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES


def test_build_unknown_data_type_status_row() -> None:
    row = UnifiedDataStatusService._build_unknown_data_type_status_row("mystery_type")

    assert row == {
        "data_type": "mystery_type",
        "available": False,
        "missing_reason": "unknown_data_type",
    }


def test_convert_gaps_to_ui_format_keeps_legacy_gap_days_compatible() -> None:
    class LegacyGap:
        symbol = "000002.SZ"
        start_date = "2026-01-03"
        end_date = "2026-01-04"
        gap_days = "2"
        priority = "high"
        data_type = "stock"

    rows = UnifiedDataStatusService.convert_gaps_to_ui_format(
        [
            {"symbol": "000001.SZ", "gap_days": "3", "priority": "medium"},
            DataGapInfo(
                symbol="000300.SH",
                start_date="2026-01-01",
                end_date="2026-01-02",
                missing_days=1,
                priority="low",
            ),
            LegacyGap(),
        ]
    )

    assert rows == [
        {"symbol": "000001.SZ", "priority": "medium", "missing_days": "3"},
        {
            "symbol": "000300.SH",
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
            "missing_days": 1,
            "priority": "low",
        },
        {
            "symbol": "000002.SZ",
            "start_date": "2026-01-03",
            "end_date": "2026-01-04",
            "missing_days": 2,
            "priority": "high",
            "data_type": "stock",
        },
    ]


def test_data_status_info_to_dict_accepts_ui_gap_rows() -> None:
    status = DataStatusInfo(
        status_level=DataStatusLevel.PARTIAL,
        message="发现缺口",
        gaps=[
            {
                "symbol": "000001.SZ",
                "start_date": "2026-01-01",
                "end_date": "2026-01-02",
                "missing_days": 1,
                "priority": "medium",
            }
        ],
        total_symbols=1,
        symbols_with_gaps=1,
        total_missing_days=1,
    )

    payload = status.to_dict()

    assert payload["gaps"] == [
        {
            "symbol": "000001.SZ",
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
            "missing_days": 1,
            "priority": "medium",
        }
    ]


def test_generate_bucket_stats_handles_json_like_missing_days() -> None:
    service = cast(Any, UnifiedDataStatusService)()

    stats = service._generate_bucket_stats(
        [
            {"missing_days": "1"},
            {"missing_days": 5},
            {"missing_days": 20},
            {"missing_days": "21"},
            {"missing_days": "bad"},
        ]
    )

    assert stats.to_dict() == {
        "1_day": 1,
        "2_5_days": 1,
        "6_20_days": 1,
        ">20_days": 1,
        "total": 4,
    }
