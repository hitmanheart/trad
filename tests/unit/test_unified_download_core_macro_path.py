"""
文件路径：tests/unit/test_unified_download_core_macro_path.py
文件名：test_unified_download_core_macro_path.py
主要功能：验证 macro 的 global_versioned 落盘路径遵循历史 SSOT 命名（{YYYYMMDD}_macro.csv）。
"""

from __future__ import annotations

import importlib
from datetime import datetime as _real_datetime

from share.types import DataType


def test_global_versioned_macro_path_uses_yyyymmdd_macro_csv(monkeypatch) -> None:
    mod = importlib.import_module("zservices.data.core.unified_download_core")

    class _FakeDatetime:
        @staticmethod
        def now() -> _real_datetime:  # pragma: no cover
            return _real_datetime(2026, 1, 20)

    monkeypatch.setattr(mod, "datetime", _FakeDatetime)

    core = object.__new__(mod.UnifiedDataDownloadCore)
    assert core._get_global_versioned_rel_path(data_type=DataType.MACRO) == "macro/20260120_macro.csv"
