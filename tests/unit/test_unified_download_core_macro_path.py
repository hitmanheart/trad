"""
文件路径：tests/unit/test_unified_download_core_macro_path.py
文件名：test_unified_download_core_macro_path.py
主要功能：验证 macro_v2 按自然年分区落盘，不再使用运行日快照文件作为正式长期口径。
"""

from __future__ import annotations

import importlib
from datetime import datetime as _real_datetime
from pathlib import Path
from typing import Any

import pytest

from share.types import DataType


def test_global_versioned_macro_legacy_helper_is_not_yearly_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 1, 20)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core: Any = object.__new__(mod.UnifiedDataDownloadCore)
    # 该 helper 保留给 legacy 兼容；macro_v2 正式写盘由 _download_macro_yearly() 负责。
    assert core._get_global_versioned_rel_path(data_type=DataType.MACRO) == "macro/20260120_macro.csv"


def test_default_global_versioned_path_uses_subdir_and_data_type_value() -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")
    core: Any = object.__new__(mod.UnifiedDataDownloadCore)

    out = core._get_default_global_versioned_rel_path(
        data_type=DataType.STOCK_BASIC,
        version="20260120",
    )

    assert out == "stock/basic/stock_basic_20260120.csv"


def test_resolve_storage_rel_path_uses_global_versioned_stock_basic_name(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 1, 20)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core: Any = object.__new__(mod.UnifiedDataDownloadCore)
    out = core._resolve_storage_rel_path(
        data_type=DataType.STOCK_BASIC,
        storage_mode="global_versioned",
        symbol="ALL",
        trade_date=None,
    )

    assert out == "stock/basic/stock_basic_20260120.csv"


def test_resolve_storage_rel_path_reuses_global_versioned_helper_for_macro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 1, 20)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core: Any = object.__new__(mod.UnifiedDataDownloadCore)
    out = core._resolve_storage_rel_path(
        data_type=DataType.MACRO,
        storage_mode="global_versioned",
        symbol="macro",
        trade_date=None,
    )

    assert out == core._get_global_versioned_rel_path(data_type=DataType.MACRO)
    assert out == "macro/20260120_macro.csv"


def test_download_macro_yearly_writes_year_partition_files(tmp_path: Path) -> None:
    import pandas as pd

    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _Meta:
        def __init__(self) -> None:
            self.updated: list[dict[str, object]] = []
            self.saved: list[DataType] = []

        def update_metadata(self, *, data_type: DataType, key: str, **kwargs: object) -> None:
            self.updated.append({"data_type": data_type, "key": key, **kwargs})

        def save(self, data_type: DataType) -> None:
            self.saved.append(data_type)

    class _Handler:
        def download(self, *, data_type: DataType):
            assert data_type == DataType.MACRO
            return pd.DataFrame(
                [
                    {
                        "as_of_date": "20260704",
                        "period": "202501",
                        "frequency": "monthly",
                        "indicator_name": "m2_yoy",
                        "value": 7.0,
                        "unit": "pct",
                        "source": "tushare",
                        "api_name": "cn_m",
                        "schema_version": "macro_v2",
                        "publish_lag_policy": "available_as_reported",
                    },
                    {
                        "as_of_date": "20260704",
                        "period": "20260703",
                        "frequency": "daily",
                        "indicator_name": "shibor_3m",
                        "value": 1.4,
                        "unit": "pct",
                        "source": "tushare",
                        "api_name": "shibor",
                        "schema_version": "macro_v2",
                        "publish_lag_policy": "available_as_reported",
                    },
                ]
            )

    root = tmp_path / "raw"
    core: Any = object.__new__(mod.UnifiedDataDownloadCore)
    core.data_root = root
    core.tushare_handler = _Handler()
    core.metadata_manager = _Meta()

    out = core._download_macro_yearly(force=True, start_time=_real_datetime(2026, 7, 4))

    assert getattr(out.status, "value", out.status) == "completed"
    assert (root / "macro" / "yearly" / "2025_macro.csv").exists()
    assert (root / "macro" / "yearly" / "2026_macro.csv").exists()
    assert [item["key"] for item in core.metadata_manager.updated] == ["2025", "2026"]
    assert core.metadata_manager.updated[0]["file_path"] == "macro/yearly/2025_macro.csv"
    assert core.metadata_manager.updated[1]["file_path"] == "macro/yearly/2026_macro.csv"
