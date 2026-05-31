"""
文件路径：tests/unit/test_unified_download_core_macro_path.py
文件名：test_unified_download_core_macro_path.py
主要功能：验证 macro 的 global_versioned 落盘路径遵循历史 SSOT 命名（{YYYYMMDD}_macro.csv）。
"""

from __future__ import annotations

import importlib
from datetime import datetime as _real_datetime
from typing import Any

import pytest

from share.types import DataType


def test_global_versioned_macro_path_uses_yyyymmdd_macro_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 1, 20)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core: Any = object.__new__(mod.UnifiedDataDownloadCore)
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
