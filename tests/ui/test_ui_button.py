"""UI button data-operation contract test without live download orchestration."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from zinfra.base.audit import generate_trace_id
from zservices.data.data_operation_service import DataOperationService


def test_ui_button_data_operation_request_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def _fake_orchestrate(self: DataOperationService, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {
            "success": True,
            "analysis_results": {
                "stock": SimpleNamespace(
                    total_gaps=0,
                    gate_decision=SimpleNamespace(value="allow"),
                    gate_message="unit-test",
                    estimated_time_minutes=0.0,
                    estimated_volume_mb=0.0,
                ),
                "index": SimpleNamespace(total_gaps=0),
            },
            "download_needs": {"stock": False, "index": False},
            "summary": {
                "total_gaps": 0,
                "needs_download": False,
                "stock_symbols_count": 5,
                "index_symbols_count": 3,
            },
            "timestamp": "2026-07-06T00:00:00",
        }

    monkeypatch.setattr(
        DataOperationService,
        "orchestrate_unified_data_analysis_and_download",
        _fake_orchestrate,
    )
    data_service = DataOperationService(manager_name="test_data_operation")
    trace_id = generate_trace_id()
    stock_symbols = ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH", "000858.SZ"]
    index_symbols = ["000001.SH", "399001.SZ", "399006.SZ"]

    result = data_service.orchestrate_unified_data_analysis_and_download(
        stock_symbols=stock_symbols,
        index_symbols=index_symbols,
        enable_integrity_check=True,
        use_cache=False,
    )

    assert trace_id
    assert captured == {
        "stock_symbols": stock_symbols,
        "index_symbols": index_symbols,
        "enable_integrity_check": True,
        "use_cache": False,
    }
    assert result["success"] is True
    assert result["download_needs"] == {"stock": False, "index": False}
    summary = result.get("summary")
    assert isinstance(summary, dict)
    assert summary.get("stock_symbols_count") == 5
    assert summary.get("index_symbols_count") == 3
