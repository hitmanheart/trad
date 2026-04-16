"""
文件路径：tests/unit/zservices/data/test_stock_behavior_runtime.py
文件名：test_stock_behavior_runtime.py
文件职责：验证 stock_behavior 正式派生层可生成 daily / manifest / pointer，并能被 provider 正常读取。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from config.path_manager import get_path_manager, reset_path_manager
from zservices.data.stock_behavior_runtime import (
    _list_snapshot_days_in_range,
    backfill_stock_behavior_range,
    ensure_stock_behavior_ready,
    ensure_stock_behavior_range_ready,
    load_stock_behavior_daily_frame,
)
from zservices.providers.stock_behavior_provider import StockBehaviorProvider


def _write_snapshot(root: Path, ymd: str, prices: list[float]) -> None:
    rows = []
    for idx, price in enumerate(prices, start=1):
        rows.append(
            {
                "trade_date": int(ymd),
                "symbol": f"S{idx:03d}",
                "open": price,
                "high": price * 1.02,
                "low": price * 0.98,
                "close": price * 1.01,
                "volume": 1000 + idx * 10,
            }
        )
    pd.DataFrame(rows).to_csv(root / f"{ymd}_stock_daily.csv", index=False)


def test_stock_behavior_runtime_writes_daily_manifest_and_pointer(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))
    reset_path_manager()
    pm = get_path_manager()
    daily_root = pm.get_data_dir("raw/stock/stock_daily/daily")
    days = pd.date_range("2026-01-01", periods=70, freq="D")
    for i, day in enumerate(days):
        _write_snapshot(
            daily_root,
            day.strftime("%Y%m%d"),
            [10.0 + i * 0.1, 20.0 + i * 0.1],
        )

    out = ensure_stock_behavior_ready(
        required_end_date="2026-03-11",
        allow_refresh=True,
        refresh_reason="unit_test",
    )
    assert out.get("status") == "ready"
    assert out.get("success") is True

    pointer = json.loads((pm.get_runtime_dir() / "stock_behavior_last.json").read_text(encoding="utf-8"))
    assert pointer["trade_date"] == "20260311"

    frame, diag = load_stock_behavior_daily_frame(trade_date="20260311")
    assert diag["status"] == "ready"
    assert not frame.empty
    assert "amplitude_mean_20d" in frame.columns


def test_stock_behavior_provider_attachs_features(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))
    reset_path_manager()
    daily_root = get_path_manager().get_data_dir("raw/stock/stock_daily/daily")
    days = pd.date_range("2026-01-01", periods=70, freq="D")
    for i, day in enumerate(days):
        _write_snapshot(
            daily_root,
            day.strftime("%Y%m%d"),
            [10.0 + i * 0.1],
        )
    backfill = backfill_stock_behavior_range(start_date="20260101", end_date="20260311")
    assert backfill["total_days"] >= 1

    provider = StockBehaviorProvider()
    stock_df = pd.DataFrame(
        {
            "close": [10.0, 10.2, 10.4],
        },
        index=pd.to_datetime(["2026-03-09", "2026-03-10", "2026-03-11"]),
    )
    out = provider.attach_stock_behavior_features_to_stock_df(stock_df=stock_df, symbol="S001")
    assert "amplitude_mean_20d" in out.columns
    feat = provider.get_stock_behavior_features(symbol="S001", trade_date="2026-03-11")
    assert feat.ready_flag in {0, 1}


def test_stock_behavior_range_ready_only_refreshes_missing_days(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))
    reset_path_manager()
    pm = get_path_manager()
    daily_root = pm.get_data_dir("raw/stock/stock_daily/daily")
    days = pd.date_range("2026-01-01", periods=80, freq="D")
    for i, day in enumerate(days):
        _write_snapshot(
            daily_root,
            day.strftime("%Y%m%d"),
            [10.0 + i * 0.1, 20.0 + i * 0.1],
        )

    out_first = ensure_stock_behavior_range_ready(
        start_date="2026-03-01",
        end_date="2026-03-05",
        allow_refresh=True,
        refresh_reason="unit_test_range_first",
    )
    assert out_first["success"] is True
    assert out_first["expected_days"] == 5
    assert out_first["ready_days"] == 5

    missing_path = pm.get_data_dir("derived/stock_behavior/daily") / "20260303_stock_behavior.csv"
    missing_path.unlink()

    out_second = ensure_stock_behavior_range_ready(
        start_date="2026-03-01",
        end_date="2026-03-05",
        allow_refresh=True,
        refresh_reason="unit_test_range_second",
    )
    assert out_second["success"] is True
    assert out_second["missing_days"] == 0
    assert out_second["refreshed_days"] == 1
    assert missing_path.exists() is True


def test_stock_behavior_runtime_resolves_unified_root_without_cwd_dependency(tmp_path, monkeypatch) -> None:
    trad_root = tmp_path / "trad_data_root"
    monkeypatch.setenv("TRAD_DATA_DIR", str(trad_root))
    other_cwd = tmp_path / "other_cwd"
    other_cwd.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(other_cwd)
    reset_path_manager()
    try:
        daily_root = get_path_manager().get_data_dir("raw/stock/stock_daily/daily")
        _write_snapshot(daily_root, "20260311", [10.0, 20.0])
        days = _list_snapshot_days_in_range(start_date="20260311", end_date="20260311")
        assert days == ["20260311"]
    finally:
        reset_path_manager()
