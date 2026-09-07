"""
文件路径：tests/unit/test_unified_download_core_write_guard.py
文件名：test_unified_download_core_write_guard.py
文件职责：验证写盘型下载在只读目标目录上会提前显式失败，避免误跑只读 runner 仍去请求外部接口。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest


class _StubTushareHandler:
    def __init__(self) -> None:
        self.calls = 0

    def download(self, *, data_type: object, trade_date: str | None = None) -> pd.DataFrame:
        self.calls += 1
        if trade_date:
            return pd.DataFrame([{"trade_date": trade_date, "ts_code": "000001.SZ", "rzye": 1.0}])
        return pd.DataFrame([{"ts_code": "885001.TI", "name": "概念A", "count": 2, "exchange": "A", "list_date": "20200101", "type": "N"}])


def test_download_global_versioned_fails_fast_when_target_parent_not_writable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    stub_handler = _StubTushareHandler()
    core_any.tushare_handler = stub_handler

    target_parent = tmp_path / "sector" / "ths_index"
    original_access = __import__("os").access

    def _fake_access(path: str | Path, mode: int) -> bool:
        if Path(path) == target_parent:
            return False
        return bool(original_access(path, mode))

    monkeypatch.setattr("zservices.data.core.unified_download_core.os.access", _fake_access)

    result = core.download_global_versioned(DataType.THS_INDEX, force=True)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert "target_path_not_writable" in str(result.error_message)
    assert stub_handler.calls == 0


def test_download_global_versioned_does_not_reuse_zero_byte_target(
    tmp_path: Path,
) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.metadata_manager = type(
        "_Metadata",
        (),
        {"update_metadata": lambda *args, **kwargs: None, "save": lambda *args, **kwargs: None},
    )()
    stub_handler = _StubTushareHandler()
    core_any.tushare_handler = stub_handler

    target = tmp_path / core._get_global_versioned_rel_path(data_type=DataType.THS_INDEX)
    target.parent.mkdir(parents=True)
    target.write_bytes(b"")

    result = core.download_global_versioned(DataType.THS_INDEX, force=False)

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert stub_handler.calls == 1
    assert target.stat().st_size > 0


def test_download_global_versioned_reuse_refreshes_actual_record_count(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    class _Metadata:
        def __init__(self) -> None:
            self.updates: list[dict[str, object]] = []

        def update_metadata(self, **kwargs: object) -> None:
            self.updates.append(dict(kwargs))

        def save(self, data_type: DataType) -> None:  # noqa: ARG002
            return None

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    metadata = _Metadata()
    core_any.metadata_manager = metadata
    stub_handler = _StubTushareHandler()
    core_any.tushare_handler = stub_handler

    rel_path = core._get_global_versioned_rel_path(data_type=DataType.THS_INDEX)
    target = tmp_path / rel_path
    target.parent.mkdir(parents=True)
    pd.DataFrame([{"ts_code": "885001.TI", "name": "概念A"}]).to_csv(target, index=False)

    result = core.download_global_versioned(DataType.THS_INDEX, force=False)

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert stub_handler.calls == 0
    assert metadata.updates
    assert metadata.updates[-1]["record_count"] == 1
    assert result.metadata["record_count"] == 1


def test_download_global_versioned_does_not_reuse_unreadable_nonempty_target(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core_any = cast(Any, core)
    core_any.data_root = tmp_path
    core_any.metadata_manager = type(
        "_Metadata",
        (),
        {"update_metadata": lambda *args, **kwargs: None, "save": lambda *args, **kwargs: None},
    )()
    stub_handler = _StubTushareHandler()
    core_any.tushare_handler = stub_handler

    target = tmp_path / core._get_global_versioned_rel_path(data_type=DataType.THS_INDEX)
    target.parent.mkdir(parents=True)
    target.write_text('"unterminated\n', encoding="utf-8")

    result = core.download_global_versioned(DataType.THS_INDEX, force=False)

    assert str(getattr(result.status, "value", result.status)) == "completed"
    assert stub_handler.calls == 1
