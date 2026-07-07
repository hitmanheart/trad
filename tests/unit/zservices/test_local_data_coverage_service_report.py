"""
文件路径：tests/unit/zservices/test_local_data_coverage_service_report.py
文件名：test_local_data_coverage_service_report.py
主要功能/职责：回归保护：本地数据覆盖率预检应只读本地文件，且输出 facts-only 的稳定结构。
"""

from __future__ import annotations

from pathlib import Path
from typing import get_type_hints

import pandas as pd
import pytest


def _write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")


def test_local_data_coverage_public_return_contracts_are_typed() -> None:
    from zservices.preflight.local_data_coverage_service import (
        LocalAsOfCoverageDiag,
        LocalHistoryClassifierDiag,
        LocalMarketDataWindowDiag,
        LocalStockDailyCoverageReport,
        SnapshotAsOfDateDiag,
        classify_symbols_by_local_stock_daily_history_window,
        ensure_local_stock_daily_covers_as_of_date,
        ensure_local_stock_daily_covers_trading_day_window,
        generate_local_stock_daily_coverage_report,
        resolve_effective_as_of_date_from_snapshot_paths,
    )

    assert get_type_hints(generate_local_stock_daily_coverage_report)["return"] is LocalStockDailyCoverageReport
    assert get_type_hints(classify_symbols_by_local_stock_daily_history_window)["return"] is LocalHistoryClassifierDiag
    assert get_type_hints(resolve_effective_as_of_date_from_snapshot_paths)["return"] == tuple[str | None, SnapshotAsOfDateDiag]
    assert get_type_hints(ensure_local_stock_daily_covers_as_of_date)["return"] is LocalAsOfCoverageDiag
    assert get_type_hints(ensure_local_stock_daily_covers_trading_day_window)["return"] is LocalMarketDataWindowDiag


def test_generate_local_stock_daily_coverage_report_smoke(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import local_data_coverage_service as svc

    # SSOT: PathManager resolves data root from env (TRAD_DATA_DIR/TEST_DATA_DIR/DATA_DIR).
    # In pytest, PathManager routes to {TRAD_DATA_DIR}/test_unified/*.
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    base = tmp_path / "trad_data" / "test_unified"

    # Minimal local SSOT inputs.
    _write_csv(
        base / "trading_calendar.csv",
        pd.DataFrame(
            {
                "cal_date": [20260106, 20260107, 20260108, 20260109],
                "is_open": [1, 1, 1, 1],
            }
        ),
    )
    _write_csv(
        base / "stock_basic.csv",
        pd.DataFrame(
            {
                "symbol": ["000001.SZ", "000002.SZ"],
                "name": ["a", "b"],
            }
        ),
    )

    for sym in ["000001.SZ", "000002.SZ"]:
        _write_csv(
            base
            / "raw"
            / "stock"
            / "stock_daily"
            / "symbol"
            / f"{sym}_stock_daily.csv",
            pd.DataFrame(
                {
                    "trade_date": ["2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"],
                    "symbol": [sym] * 4,
                    "open": [1, 1, 1, 1],
                    "high": [1, 1, 1, 1],
                    "low": [1, 1, 1, 1],
                    "close": [1, 1, 1, 1],
                    "volume": [1, 1, 1, 1],
                }
            ),
        )

    out = svc.generate_local_stock_daily_coverage_report(
        end_date="2026-01-09",
        lookback_trading_days=4,
        sample_limit=2,
        write=False,
    )
    assert out["facts_only"] is True
    assert out["inputs"]["end_date"] == "20260109"
    sd = out["stock_daily"]
    assert sd["ok"] is True
    stats = sd["stats"]
    assert stats["checked"] == 2
    assert stats["missing_files"] == 0


def test_ensure_local_stock_daily_window_writes_error_report_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.preflight import local_data_coverage_service as svc

    # Keep runtime_data writes isolated (facts-only artifacts should not pollute repo runtime_data/).
    monkeypatch.chdir(tmp_path)

    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    base = tmp_path / "trad_data" / "test_unified"

    # Minimal trading calendar SSOT; required by window range resolution.
    _write_csv(
        base / "trading_calendar.csv",
        pd.DataFrame(
            {
                "cal_date": [20260106, 20260107, 20260108, 20260109],
                "is_open": [1, 1, 1, 1],
            }
        ),
    )

    # Intentionally DO NOT create stock_daily files -> missing_files should fail-fast.
    with pytest.raises(svc.LocalMarketDataCoverageError):
        _ = svc.ensure_local_stock_daily_covers_trading_day_window(
            symbols=["000001.SZ"],
            window_end="2026-01-09",
            horizon_trading_days=4,
            calendar_lookback_days=0,
            max_insufficient_history_symbols=0,
            max_behind_symbols=0,
            sample_limit=1,
            use_cache=False,
            write_report=True,
        )

    last = tmp_path / "runtime_data" / "local_market_data_preflight_last.json"
    assert last.exists()
    payload = last.read_text(encoding="utf-8")
    assert "local_market_data_missing_files" in payload
