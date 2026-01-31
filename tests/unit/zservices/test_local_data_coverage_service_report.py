"""
文件路径：tests/unit/zservices/test_local_data_coverage_service_report.py
文件名：test_local_data_coverage_service_report.py
主要功能/职责：回归保护：本地数据覆盖率预检应只读本地文件，且输出 facts-only 的稳定结构。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def _write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")


def test_generate_local_stock_daily_coverage_report_smoke(tmp_path: Path, monkeypatch) -> None:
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
