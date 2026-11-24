from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from share.types import DataType
from zservices.data.core.download_types import DownloadResult, DownloadStatus, GapAnalysisResult, GapInfo


@pytest.mark.parametrize(
    ("dry_run", "failed_type"),
    [(True, None), (False, None), (False, DataType.FUND_DATA)],
)
def test_unified_download_uses_facade_results(dry_run: bool, failed_type: DataType | None) -> None:
    pytest.importorskip("pymongo")
    pytest.importorskip("redis")

    from zservices.data.data_operation_service import DataOperationService
    from zservices.data.unified_download_service import UnifiedDataDownloadService

    expected = {"stock": DataType.STOCK, "fund": DataType.FUND_DATA, "index": DataType.INDEX_DAILY}
    symbols = {
        DataType.STOCK: ["000001.SZ"],
        DataType.FUND_DATA: ["000002.SZ"],
        DataType.INDEX_DAILY: ["000300.SH"],
    }
    downloader = Mock(spec=UnifiedDataDownloadService)
    downloader.analyze_gaps.side_effect = [
        GapAnalysisResult(kind.value, [symbol], [GapInfo(symbol, "2026-11-20", "2026-11-20", 1)], 1, 0.0, 0)
        for kind, (symbol,) in symbols.items()
    ]
    downloader.download_data.side_effect = [
        DownloadResult(
            DownloadStatus.FAILED if kind == failed_type else DownloadStatus.COMPLETED,
            kind.value,
            total_symbols=1,
            completed_symbols=int(kind != failed_type),
        )
        for kind in expected.values()
    ]
    with patch("zservices.data.download_facade.get_unified_data_download_service", return_value=downloader):
        result = DataOperationService().trigger_unified_download(dry_run=dry_run, trace_id="download-test")

    assert result["dry_run"] is dry_run
    assert result["success"] is (failed_type is None)
    assert result["trace_id"] == "download-test"
    assert result["action"] == "gap_based_download"
    assert [call.kwargs["data_type"] for call in downloader.analyze_gaps.call_args_list] == list(expected.values())

    if dry_run:
        downloader.download_data.assert_not_called()
    else:
        assert [call.kwargs["symbols"] for call in downloader.download_data.call_args_list] == list(symbols.values())
    for label, kind in expected.items():
        item = result[f"{label}_analysis" if dry_run else f"{label}_result"]
        assert isinstance(item, dict)
        assert item["data_type"] == kind.value
        expected_status = "failed" if kind == failed_type else "completed"
        assert item["status"] == ("dry_run" if dry_run else expected_status)
        assert item["total_gaps"] == 1
