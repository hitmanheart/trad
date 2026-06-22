"""
文件路径：tests/tools/test_tmp_selector_probe_import_boundaries.py
文件名：test_tmp_selector_probe_import_boundaries.py
文件职责：兼容保留旧测试文件名；实际退役护栏集中在 test_tmp_probe_import_boundaries.py。
"""

from __future__ import annotations

from tests.tools.test_tmp_probe_import_boundaries import RETIRED_TMP_PROBE_PATHS


def test_selector_tmp_probe_subset_stays_retired() -> None:
    selector_probe_names = {
        "tmp_stable_selector_boundary_feature_probe_20260520.py",
        "tmp_trend_selector_propagation_probe_20260520.py",
    }
    existing = [
        path.as_posix()
        for path in RETIRED_TMP_PROBE_PATHS
        if path.name in selector_probe_names and path.exists()
    ]

    assert existing == []
