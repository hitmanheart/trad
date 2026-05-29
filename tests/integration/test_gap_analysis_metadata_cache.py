#!/usr/bin/env python3

from share.types import DataType as GapDataType
from zservices.data.gap_analysis_service import GapAnalysisService


def test_metadata_cache_hit_after_refresh() -> None:
    service = GapAnalysisService()
    symbols = ["000001"]

    # 第一次强制刷新，确保计算并写入缓存
    r1 = service._check_metadata_integrity(
        symbols=symbols,
        data_type=GapDataType.STOCK,
        trace_id="test-cache",
        force_refresh=True,
    )

    assert isinstance(r1, dict)
    assert "status" in r1

    # 第二次不强制刷新，应命中缓存
    r2 = service._check_metadata_integrity(
        symbols=symbols,
        data_type=GapDataType.STOCK,
        trace_id="test-cache",
        force_refresh=False,
    )

    assert isinstance(r2, dict)
    assert r2.get("cache_used") is True
    assert r2.get("status") in {"healthy", "warning", "unknown"}
