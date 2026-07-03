"""
文件路径：tests/unit/zservices/data/test_gap_analysis_ssot_priority.py
文件名：test_gap_analysis_ssot_priority.py
文件职责：
- 验证 GapAnalysisService 的元数据读取为 SSOT-only（B2）：
  - 优先且仅使用 unified metadata SSOT（MetadataManager）
  - 不再支持/不再触发 legacy MetaManagerFactory（避免静默口径漂移与重复扫盘）
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast
from unittest.mock import Mock

import pytest


class _DotenvModule(Protocol):
    load_dotenv: object


class _PsutilModule(Protocol):
    cpu_percent: object
    virtual_memory: object


class _JiebaModule(Protocol):
    cut: object
    lcut: object


# Optional deps stubs (keep this test isolated from environment differences).
if "dotenv" not in sys.modules:
    dotenv_mod = ModuleType("dotenv")
    cast(_DotenvModule, dotenv_mod).load_dotenv = lambda *_, **__: None
    sys.modules["dotenv"] = dotenv_mod

if "psutil" not in sys.modules:
    psutil_mod = ModuleType("psutil")
    psutil_stub = cast(_PsutilModule, psutil_mod)
    psutil_stub.cpu_percent = lambda *_, **__: 0.0
    psutil_stub.virtual_memory = lambda: types.SimpleNamespace(percent=0.0)
    sys.modules["psutil"] = psutil_mod

if "jieba" not in sys.modules:
    jieba_mod = ModuleType("jieba")
    jieba_stub = cast(_JiebaModule, jieba_mod)
    jieba_stub.cut = lambda text, *_, **__: text.split()
    jieba_stub.lcut = lambda text, *_, **__: text.split()
    sys.modules["jieba"] = jieba_mod


from share.types import DataType as GapDataType  # noqa: E402
from zservices.data.core.metadata_manager import MetadataManager  # noqa: E402
from zservices.data.gap_analysis_service import GapAnalysisService  # noqa: E402


class _GapAnalysisServiceForTest(Protocol):
    logger: object
    metadata_manager: object
    cache_manager: object
    meta_factory: object

    def get_existing_dates(
        self,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
    ) -> list[str] | None: ...

    def get_expected_dates(self, data_type: GapDataType, start_date: str, end_date: str) -> list[str]: ...

    def check_metadata_integrity(
        self,
        symbols: list[str],
        data_type: GapDataType,
        *,
        trace_id: str,
        force_refresh: bool,
    ) -> dict[str, Any]: ...


def _new_gap_service() -> _GapAnalysisServiceForTest:
    return cast(_GapAnalysisServiceForTest, GapAnalysisService.__new__(GapAnalysisService))


class _GapAnalysisServiceWithExpectedDates(GapAnalysisService):
    def get_expected_dates(self, data_type: GapDataType, start_date: str, end_date: str) -> list[str]:
        return [start_date] if start_date == end_date else [start_date, end_date]


def _new_gap_service_with_expected_dates() -> _GapAnalysisServiceForTest:
    return cast(_GapAnalysisServiceForTest, _GapAnalysisServiceWithExpectedDates.__new__(_GapAnalysisServiceWithExpectedDates))


def _write_symbol_based_meta(*, root: Path, data_type: GapDataType, symbol: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "data_type": data_type.value,
        "storage_mode": "symbol_based",
        "version": "1.0",
        "created_at": "2026-02-14T00:00:00",
        "last_updated": "2026-02-14T00:00:00",
        "config": {},
        "statistics": {"total_files": 1},
        "symbol_index": {
            symbol: {
                "file_path": f"stock/stock_daily/symbol/{symbol}_stock_daily.csv",
                "start_date": "20250102",
                "end_date": "20250102",
                "record_count": 1,
                "file_size_kb": 1.0,
                "downloaded": True,
                "last_updated": "2026-02-14T00:00:00",
            }
        },
    }
    (root / f"{data_type.value.lower()}.meta.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def test_get_existing_dates_prefers_ssot_and_avoids_legacy(tmp_path, monkeypatch) -> None:
    """SSOT 存在时，不应触发 legacy meta_factory，也不应写 fallback 证据。"""
    symbol = "000001.SZ"
    meta_root = tmp_path / "metadata"
    _write_symbol_based_meta(root=meta_root, data_type=GapDataType.STOCK, symbol=symbol)

    mm = MetadataManager(metadata_root=str(meta_root))

    svc = _new_gap_service_with_expected_dates()
    svc.logger = Mock()
    svc.metadata_manager = mm

    class _LegacyFactory:
        def get_manager(self, *_args, **_kwargs):
            raise AssertionError("legacy meta_factory should not be used when SSOT is available")

    svc.meta_factory = _LegacyFactory()

    out = svc.get_existing_dates(symbol, GapDataType.STOCK, "2025-01-02", "2025-01-02")
    assert out == ["2025-01-02"]


def test_get_existing_dates_returns_none_when_metadata_manager_missing(monkeypatch) -> None:
    """metadata_manager 缺失时返回 None（避免产生虚假缺口）。"""
    symbol = "000001.SZ"

    svc = _new_gap_service()
    svc.logger = Mock()
    svc.metadata_manager = None

    out = svc.get_existing_dates(symbol, GapDataType.STOCK, "2025-01-02", "2025-01-02")
    assert out is None


def test_metadata_integrity_check_prefers_ssot(tmp_path, monkeypatch) -> None:
    """check_metadata_integrity 也应优先用 SSOT，避免触发 legacy。"""
    symbol = "000001.SZ"
    meta_root = tmp_path / "metadata"
    _write_symbol_based_meta(root=meta_root, data_type=GapDataType.STOCK, symbol=symbol)
    mm = MetadataManager(metadata_root=str(meta_root))

    svc = _new_gap_service()
    svc.logger = Mock()
    svc.metadata_manager = mm
    svc.cache_manager = None

    class _LegacyFactory:
        def get_manager(self, *_args, **_kwargs):
            raise AssertionError("legacy should not be used when SSOT is available")

    svc.meta_factory = _LegacyFactory()

    res = svc.check_metadata_integrity([symbol], GapDataType.STOCK, trace_id="t", force_refresh=True)
    assert res["status"] in {"healthy", "warning", "unknown"}
    assert res.get("metadata_mode") in {"symbol_based", "event_based", "date_based", "period_based", "unknown"}


def test_get_existing_dates_symbol_based_uses_index_mapping_cache(tmp_path) -> None:
    symbol = "000001.SZ"
    meta_root = tmp_path / "metadata"
    _write_symbol_based_meta(root=meta_root, data_type=GapDataType.STOCK, symbol=symbol)
    mm = MetadataManager(metadata_root=str(meta_root))

    class _NoPerSymbolMetadataMM:
        def __init__(self, delegate: MetadataManager) -> None:
            self._delegate = delegate
            self.index_calls = 0

        def _get_storage_mode(self, data_type):  # noqa: ANN001
            return self._delegate._get_storage_mode(data_type)

        def get_index_mapping(self, data_type):  # noqa: ANN001
            self.index_calls += 1
            return self._delegate.get_index_mapping(data_type)

        def get_metadata(self, data_type, key):  # noqa: ANN001, ANN201
            raise AssertionError("symbol_based SSOT path should not call get_metadata per symbol")

    svc = _new_gap_service_with_expected_dates()
    svc.logger = Mock()
    svc.metadata_manager = _NoPerSymbolMetadataMM(mm)

    out1 = svc.get_existing_dates(symbol, GapDataType.STOCK, "2025-01-02", "2025-01-02")
    out2 = svc.get_existing_dates(symbol, GapDataType.STOCK, "2025-01-02", "2025-01-02")

    assert out1 == ["2025-01-02"]
    assert out2 == ["2025-01-02"]
    assert svc.metadata_manager.index_calls == 1
