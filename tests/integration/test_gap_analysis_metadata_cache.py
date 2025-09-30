#!/usr/bin/env python3
import pytest

from core.services.gap_analysis_service import GapAnalysisService
from trad_data.data_type_definitions import DataType as GapDataType


def test_metadata_cache_hit_after_refresh():
    service = GapAnalysisService()
    symbols = ["000001"]

    # 第一次强制刷新，确保计算并写入缓存
    r1 = service._check_metadata_integrity(
        symbols=symbols,
        data_type=GapDataType.STOCK_DAILY,
        trace_id="test-cache",
        force_refresh=True,
    )

    assert isinstance(r1, dict)
    assert "status" in r1

    # 第二次不强制刷新，应命中缓存
    r2 = service._check_metadata_integrity(
        symbols=symbols,
        data_type=GapDataType.STOCK_DAILY,
        trace_id="test-cache",
        force_refresh=False,
    )

    assert isinstance(r2, dict)
    assert r2.get("cache_used") is True
    assert r2.get("status") in {"healthy", "warning", "unknown"}