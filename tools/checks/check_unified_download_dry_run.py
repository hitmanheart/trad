#!/usr/bin/env python3
"""
文件路径：tools/checks/check_unified_download_dry_run.py
文件名：check_unified_download_dry_run.py
文件职责：对"统一数据下载"做最小 dry-run 验证，不触发真实下载，并输出可读摘要。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bootstrap_app_services import register_di_lifecycle_services
from zinfra.base.audit import generate_trace_id
from zinfra.di.bootstrap import get_container
from zservices.data.download_facade import DataDownloadFacade


@dataclass(frozen=True)
class _DryRunResult:
    name: str
    result: dict[str, Any]

    def summary(self) -> dict[str, Any]:
        keys = (
            "status",
            "action",
            "total_gaps",
            "missing_count",
            "symbols_checked",
            "trace_id",
            "message",
        )
        return {key: self.result.get(key) for key in keys if key in self.result}


def main() -> int:
    trace_id = (
        f"manual_dry_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_"
        f"{generate_trace_id()}"
    )
    print("[dry_run] trace_id:", trace_id)

    # The facade is a DI adapter; initialize the same composition root used by
    # the application before constructing it, otherwise this check fails before
    # reaching its no-write download calls.
    register_di_lifecycle_services(get_container())
    facade = DataDownloadFacade()
    print("[download_facade]", type(facade).__name__)
    print("[download_service]", type(facade.get_service()).__name__)

    results: list[_DryRunResult] = [
        _DryRunResult(
            name="stock",
            result=facade.download_stock_data(
                symbols=["000001.SZ"],
                use_full_market=False,
                dry_run=True,
                trace_id=trace_id,
            ),
        ),
        _DryRunResult(
            name="index_daily",
            result=facade.download_index_data(
                symbols=["000001.SH"],
                dry_run=True,
                trace_id=trace_id,
            ),
        ),
    ]

    for item in results:
        print(f"[dry_run:{item.name}]", item.summary())

    print("[dry_run] done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
