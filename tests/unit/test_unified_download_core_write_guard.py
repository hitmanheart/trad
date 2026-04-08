"""
文件路径：tests/unit/test_unified_download_core_write_guard.py
文件名：test_unified_download_core_write_guard.py
文件职责：验证写盘型下载在只读目标目录上会提前显式失败，避免误跑只读 runner 仍去请求外部接口。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


class _StubTushareHandler:
    def __init__(self):
        self.calls = 0

    def download(self, *, data_type, trade_date: str | None = None):  # noqa: ANN001
        self.calls += 1
        if trade_date:
            return pd.DataFrame([{"trade_date": trade_date, "ts_code": "000001.SZ", "rzye": 1.0}])
        return pd.DataFrame([{"ts_code": "885001.TI", "name": "概念A", "count": 2, "exchange": "A", "list_date": "20200101", "type": "N"}])


def test_download_global_versioned_fails_fast_when_target_parent_not_writable(tmp_path: Path, monkeypatch) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.tushare_handler = _StubTushareHandler()

    target_parent = tmp_path / "sector" / "ths_index"
    original_access = __import__("os").access

    def _fake_access(path, mode):  # noqa: ANN001
        if Path(path) == target_parent:
            return False
        return original_access(path, mode)

    monkeypatch.setattr("zservices.data.core.unified_download_core.os.access", _fake_access)

    result = core.download_global_versioned(DataType.THS_INDEX, force=True)

    assert str(getattr(result.status, "value", result.status)) == "failed"
    assert "target_path_not_writable" in str(result.error_message)
    assert core.tushare_handler.calls == 0
