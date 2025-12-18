"""UnifiedDataDownloader service interface shim.

Provides a stable import path for UI/governance callers while the legacy downloader
is being phased out. This shim is intentionally concrete (instantiable) and fail-fast.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from share.types import DataType
from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir


class UnifiedDataDownloader:
    """Compat downloader facade used by legacy callers.

    Contract (minimum):
    - `download_stock_data(symbols, start_date=None, end_date=None, **kwargs) -> dict`
    - `analyze_data_gaps(symbols=None, use_full_market=True, data_type="stock") -> dict`
    - `get_data_status() -> dict`
    - `stop_current_task() -> bool`

    This shim does not attempt to preserve every detail of the removed legacy API.
    Unsupported parameters (e.g. date-range download) fail fast with a clear error.
    """

    def __init__(self, config_manager: Any = None, **kwargs: Any):
        self._config_manager = config_manager
        self._facade = None
        self._status_checker = None
        self._last_task_id: str | None = None
        _ = kwargs  # reserved for legacy call sites

    def _get_data_dir(self) -> str:
        if self._config_manager is None:
            return resolve_data_dir(default=DEFAULT_DATA_DIR)

        get_config = getattr(self._config_manager, "get_config", None)
        if callable(get_config):
            try:
                # Common patterns: get_config("data_dir", default) or get_config().get(...)
                value = get_config("data_dir", DEFAULT_DATA_DIR)
                if isinstance(value, dict):
                    return str(value.get("data_dir", DEFAULT_DATA_DIR))
                return str(value)
            except TypeError:
                value = get_config()
                if isinstance(value, dict):
                    return str(value.get("data_dir", DEFAULT_DATA_DIR))

        return resolve_data_dir(default=DEFAULT_DATA_DIR)

    def _get_facade(self):
        if self._facade is None:
            from zservices.data.download_facade import DataDownloadFacade
            self._facade = DataDownloadFacade()
        return self._facade

    def _get_status_checker(self):
        if self._status_checker is None:
            from zservices.utils.data_status_checker import DataStatusChecker
            self._status_checker = DataStatusChecker(
                data_dir=self._get_data_dir(), config_manager=self._config_manager,
            )
        return self._status_checker

    def download_stock_data(
        self,
        symbols: list[str],
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        if start_date is not None or end_date is not None:
            raise ValueError(
                "Date-range download is not supported in UnifiedDataDownloader shim. "
                "Use the new UnifiedDataDownloadService/DataDownloadFacade API instead.",
            )

        facade = self._get_facade()
        result = facade.download_stock_data(
            symbols=symbols,
            use_full_market=False,
            dry_run=bool(kwargs.get("dry_run", False)),
            trace_id=kwargs.get("trace_id"),
        )

        status = result.get("status", "unknown")
        return {
            "success": status in {"completed", "dry_run"},
            "status": status,
            "symbols_count": len(symbols),
            "errors": [result.get("error_message")] if result.get("error_message") else [],
            "result": result,
        }

    def analyze_data_gaps(
        self,
        symbols: list[str] | None = None,
        use_full_market: bool = True,
        data_type: str = "stock",
        **kwargs: Any,
    ) -> dict[str, Any]:
        data_type_key = (data_type or "stock").lower()
        mapping: dict[str, DataType] = {
            "stock": DataType.STOCK,
            "stock_daily": DataType.STOCK,
            "fund": DataType.FUND_DATA,
            "fund_data": DataType.FUND_DATA,
            "index": DataType.INDEX_DAILY,
        }
        if data_type_key not in mapping:
            raise ValueError(f"Unsupported data_type: {data_type!r}")

        return self._get_facade().analyze_data_gaps(
            data_type=mapping[data_type_key],
            symbols=symbols,
            use_full_market=use_full_market,
            **kwargs,
        )

    def get_data_status(self) -> dict[str, Any]:
        raw = self._get_status_checker().check()
        return {
            "total_files": raw.get("file_count", 0),
            "latest_date": raw.get("latest_update", raw.get("last_check", "unknown")),
            "details": raw,
        }

    def stop_current_task(self) -> bool:
        if not self._last_task_id:
            return False

        try:
            service = self._get_facade().get_service()
            return bool(service.cancel_task(self._last_task_id))
        except Exception:
            return False
