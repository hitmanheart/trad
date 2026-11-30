"""
文件路径：tests/unit/test_unified_download_core_ths_sector_paths.py
文件名：test_unified_download_core_ths_sector_paths.py
文件职责：验证同花顺板块（THS_*）的落盘路径命名遵循 SSOT（唯一事实源）约定，避免口径漂移。
"""

from __future__ import annotations

import importlib
import os
from datetime import UTC, datetime as _real_datetime
from hashlib import file_digest
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock

import pandas as pd
import pytest

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore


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


@pytest.mark.parametrize("kind", [DataType.THS_INDEX, DataType.THS_MEMBER])
def test_board_publication_matches_persisted_csv_and_survives_reuse(
    kind: DataType,
    tmp_path: Path,
) -> None:
    version = "20260228"
    rel_path = f"sector/{kind.value}/{kind.value}_{version}.csv"
    metadata_root = tmp_path / "metadata"
    core = object.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(str(metadata_root))
    provider = Mock()
    provider.download.return_value = pd.DataFrame([{"ts_code": "885001.TI", "con_code": "000001.SZ"}])
    core.tushare_handler = provider
    core._get_global_versioned_rel_path = Mock(return_value=rel_path)

    started = _real_datetime.now(UTC)
    assert core.download_global_versioned(kind).status.value == "completed"
    entry = MetadataManager(str(metadata_root)).get_metadata(kind, version)
    assert entry is not None
    assert entry["file_path"] == rel_path
    publication = entry["snapshot_publication"]
    with (tmp_path / rel_path).open("rb") as csv_file:
        assert publication["sha256"] == file_digest(csv_file, "sha256").hexdigest()
    committed_at = _real_datetime.fromisoformat(publication["committed_at_utc"])
    assert started <= committed_at <= _real_datetime.now(UTC)

    assert core.download_global_versioned(kind).status.value == "completed"
    reused = MetadataManager(str(metadata_root)).get_metadata(kind, version)
    assert reused is not None
    assert reused["snapshot_publication"] == publication
    assert provider.download.call_count == 1


@pytest.mark.parametrize("kind", [DataType.THS_INDEX, DataType.THS_MEMBER])
def test_board_publication_failure_reaches_download_retry(
    kind: DataType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = "20260228"
    rel_path = f"sector/{kind.value}/{kind.value}_{version}.csv"
    metadata_root = tmp_path / "metadata"
    metadata_path = metadata_root / f"{kind.value}.meta.json"
    core = object.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(str(metadata_root))
    provider = Mock()
    provider.download.return_value = pd.DataFrame([{"ts_code": "885001.TI", "con_code": "000001.SZ"}])
    core.tushare_handler = provider
    core._get_global_versioned_rel_path = Mock(return_value=rel_path)
    replace = os.replace

    def fail_metadata_replace(source: Path, destination: Path) -> None:
        if destination == metadata_path:
            raise PermissionError("metadata storage temporarily unavailable")
        replace(source, destination)

    with monkeypatch.context() as injection:
        injection.setattr(os, "replace", fail_metadata_replace)
        failed = core.download_global_versioned(kind, force=True)
    assert failed.status.value == "failed"
    assert "publication metadata save failed" in str(failed.error_message)
    assert (tmp_path / rel_path).is_file()
    assert not metadata_path.exists()

    assert core.download_global_versioned(kind).status.value == "completed"
    reused = MetadataManager(str(metadata_root)).get_metadata(kind, version)
    assert reused is not None
    assert "snapshot_publication" not in reused

    assert core.download_global_versioned(kind, force=True).status.value == "completed"
    saved = MetadataManager(str(metadata_root)).get_metadata(kind, version)
    assert saved is not None
    assert saved["file_path"] == rel_path
    with (tmp_path / rel_path).open("rb") as csv_file:
        assert saved["snapshot_publication"]["sha256"] == file_digest(csv_file, "sha256").hexdigest()
    assert provider.download.call_count == 2
