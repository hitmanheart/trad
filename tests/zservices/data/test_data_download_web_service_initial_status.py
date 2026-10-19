"""
文件路径：tests/zservices/data/test_data_download_web_service_initial_status.py
文件名：test_data_download_web_service_initial_status.py
文件职责：验证初始/历史下载聚合状态不会掩盖任一失败分支。
"""

from __future__ import annotations

from types import SimpleNamespace

from share.types import DataType
from zservices.data.data_download_web_service import DataDownloadWebService


class _Calendar:
    def get_trading_dates(self, start: str, end: str) -> list[str]:  # noqa: ARG002
        return []


class _StatusManager:
    def record_download_attempt(self, **kwargs: object) -> None:
        _ = kwargs


class _Core:
    def __init__(self, result: object) -> None:
        self.result = result
        self.conversion_calls: list[tuple[str, str, str]] = []

    def download_global_versioned(self, *, data_type: DataType, force: bool) -> object:  # noqa: ARG002
        return self.result

    def convert_date_snapshots_to_symbol_store(
        self,
        data_type: DataType,
        *,
        start_date: str,
        end_date: str,
    ) -> dict[str, object]:  # noqa: ARG002
        self.conversion_calls.append((data_type.value, start_date, end_date))
        return {"status": "success"}


def _service(*, core: object) -> DataDownloadWebService:
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _Calendar()
    svc.status_manager = _StatusManager()
    svc.facade = SimpleNamespace(service=SimpleNamespace(core=core))
    return svc


def test_initial_download_global_failure_is_not_reported_as_success() -> None:
    failed = SimpleNamespace(
        status=SimpleNamespace(value="failed"),
        error_message="provider unavailable",
        metadata={},
        duration_seconds=0.1,
    )
    svc = _service(core=_Core(failed))

    result = svc.download_initial_data(years=0.01, data_types=[DataType.THS_INDEX])

    assert result["status"] == "failed"
    assert "failed_global=1" in str(result["error"])
    assert result["global_results"][0]["status"] == "failed"


def test_initial_download_failed_trading_day_is_not_reported_as_success() -> None:
    core = _Core(SimpleNamespace())
    svc = _service(core=core)
    svc.calendar = SimpleNamespace(
        get_trading_dates=lambda start, end: ["2026-09-01"],
    )
    svc.download_single_day = lambda *args, **kwargs: {
        "status": "failed",
        "results": [{"data_type": "stock", "status": "failed", "error": "provider unavailable"}],
    }

    result = svc.download_initial_data(years=0.01, data_types=[DataType.STOCK])

    assert result["status"] == "failed"
    assert result["failed_days"] == 1
    assert "failed_days=1" in str(result["error"])
    assert core.conversion_calls == []
