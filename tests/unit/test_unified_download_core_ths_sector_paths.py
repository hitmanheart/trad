"""
文件路径：tests/unit/test_unified_download_core_ths_sector_paths.py
文件名：test_unified_download_core_ths_sector_paths.py
文件职责：验证同花顺板块（THS_*）的落盘路径命名遵循 SSOT（唯一事实源）约定，避免口径漂移。
"""

from __future__ import annotations

import importlib
from datetime import datetime as _real_datetime
from typing import Any, cast

import pytest

from share.types import DataType


def test_global_versioned_ths_index_path_uses_sector_subdir_and_prefix_date_csv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 2, 28)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core = cast(Any, object.__new__(mod.UnifiedDataDownloadCore))
    assert (
        core._get_global_versioned_rel_path(data_type=DataType.THS_INDEX)
        == "sector/ths_index/ths_index_20260228.csv"
    )


def test_global_versioned_ths_member_path_uses_sector_subdir_and_prefix_date_csv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 2, 28)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core = cast(Any, object.__new__(mod.UnifiedDataDownloadCore))
    assert (
        core._get_global_versioned_rel_path(data_type=DataType.THS_MEMBER)
        == "sector/ths_member/ths_member_20260228.csv"
    )


def test_snapshot_ths_daily_path_uses_sector_ths_daily_daily_yyyymmdd_file() -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")
    core = cast(Any, object.__new__(mod.UnifiedDataDownloadCore))
    assert (
        core._get_snapshot_rel_path(data_type=DataType.THS_DAILY, trade_date="20260228")
        == "sector/ths_daily/daily/20260228_ths_daily.csv"
    )


def test_snapshot_scan_spec_matches_ths_daily_snapshot_contract() -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")
    rel_dir, pat = mod.UnifiedDataDownloadCore._get_snapshot_scan_spec(DataType.THS_DAILY)
    assert rel_dir == "sector/ths_daily/daily"
    assert pat.match("20260228_ths_daily.csv")
