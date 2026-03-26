"""
文件路径：tests/unit/zservices/data/test_no_circular_imports_core_gap_analysis.py
文件名：test_no_circular_imports_core_gap_analysis.py
文件职责：
- 防回归：确保 gap analysis / core 模块导入不会因为 re-export/副作用触发循环导入。
- 只做 import-level 验证，不触发下载/回测语义。
"""

from __future__ import annotations


def test_import_gap_analysis_service_does_not_crash() -> None:
    # Should not raise ImportError due to circular imports.
    import zservices.data.gap_analysis_service as _  # noqa: F401


def test_import_core_and_lazy_unified_download_core_does_not_crash() -> None:
    # zservices.data.core uses lazy import for UnifiedDataDownloadCore.
    from zservices.data import core as core_mod

    _ = core_mod.UnifiedDataDownloadCore  # triggers __getattr__
