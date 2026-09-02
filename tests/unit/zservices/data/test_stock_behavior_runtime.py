"""
文件路径：tests/unit/zservices/data/test_stock_behavior_runtime.py
文件名：test_stock_behavior_runtime.py
文件职责：验证 stock_behavior 正式派生层可生成 daily / manifest / pointer，并能被 provider 正常读取。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from config.path_manager import get_path_manager, reset_path_manager
import zservices.data.stock_behavior_runtime as stock_behavior_runtime
from zservices.data.stock_behavior_runtime import (
    _stock_behavior_daily_dir,
    _stock_behavior_last_path,
    _stock_behavior_manifest_dir,
    _list_snapshot_days_in_range,
    backfill_stock_behavior_range,
    ensure_stock_behavior_ready,
    ensure_stock_behavior_range_ready,
    load_stock_behavior_daily_frame,
)


def test_research_derived_root_isolated_by_environment(monkeypatch, tmp_path):
    research_root = tmp_path / "research-derived"
    monkeypatch.setenv("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT", str(research_root))
    assert _stock_behavior_daily_dir() == research_root / "stock_behavior" / "daily"
    assert _stock_behavior_manifest_dir() == research_root / "stock_behavior" / "manifest"
    assert _stock_behavior_last_path() == research_root / "stock_behavior_last.json"
from zservices.providers.stock_behavior_provider import StockBehaviorProvider


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _required_int(value: object) -> int:
    assert isinstance(value, int)
    return value


@pytest.fixture(autouse=True)
def _stub_stock_behavior_asset_index_refresh(monkeypatch):
    def _fake_refresh(*, daily_path: Path, manifest_path: Path) -> dict:
        return {
            "status": "ok",
            "upserted_count": 2,
            "indexed_files": 2,
            "collection": "trad_data_asset_index",
            "formal_consumer_changed": False,
        }

    monkeypatch.setattr(stock_behavior_runtime, "_refresh_stock_behavior_asset_index_best_effort", _fake_refresh)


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
                "amount": price * 1.01 * (1000 + idx * 10),
            }
        )
    pd.DataFrame(rows).to_csv(root / f"{ymd}_stock_daily.csv", index=False)


def _write_snapshot_rows(root: Path, ymd: str, rows: list[dict]) -> None:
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
    asset_index_refresh = _required_dict(out.get("trad_data_asset_index_refresh"))
    assert asset_index_refresh.get("upserted_count") == 2

    pointer = json.loads((pm.get_runtime_dir() / "stock_behavior_last.json").read_text(encoding="utf-8"))
    assert pointer["trade_date"] == "20260311"

    frame, diag = load_stock_behavior_daily_frame(trade_date="20260311")
    assert diag["status"] == "ready"
    assert not frame.empty
    assert "amplitude_mean_20d" in frame.columns
    assert "volume_ratio_10d" in frame.columns
    assert "relative_strength_20d" in frame.columns
    assert "amount_ratio_10v10" in frame.columns
    assert "energy_confirm_uptrend" in frame.columns
    assert "energy_stall_risk" in frame.columns
    assert "quiet_pullback_quality" in frame.columns


def test_stock_behavior_relative_strength_uses_cross_section_market_return(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))
    reset_path_manager()
    daily_root = get_path_manager().get_data_dir("raw/stock/stock_daily/daily")
    days = pd.date_range("2026-01-01", periods=70, freq="D")
    for i, day in enumerate(days):
        ymd = day.strftime("%Y%m%d")
        _write_snapshot_rows(
            daily_root,
            ymd,
            [
                {
                    "trade_date": ymd,
                    "symbol": "S001",
                    "open": 10.0 + i * 0.20,
                    "high": (10.0 + i * 0.20) * 1.02,
                    "low": (10.0 + i * 0.20) * 0.98,
                    "close": 10.0 + i * 0.20,
                    "volume": 1000 + i,
                    "amount": (10.0 + i * 0.20) * (1000 + i),
                },
                {
                    "trade_date": ymd,
                    "symbol": "S002",
                    "open": 20.0 + i * 0.02,
                    "high": (20.0 + i * 0.02) * 1.02,
                    "low": (20.0 + i * 0.02) * 0.98,
                    "close": 20.0 + i * 0.02,
                    "volume": 2000 + i,
                    "amount": (20.0 + i * 0.02) * (2000 + i),
                },
            ],
        )

    out = ensure_stock_behavior_ready(
        required_end_date="2026-03-11",
        allow_refresh=True,
        refresh_reason="unit_test_relative_strength",
    )
    assert out.get("status") == "ready"

    frame, diag = load_stock_behavior_daily_frame(trade_date="20260311")
    assert diag["status"] == "ready"
    by_symbol = frame.set_index("symbol")["relative_strength_20d"].astype(float).to_dict()
    assert by_symbol["S001"] > 0.0
    assert by_symbol["S002"] < 0.0
    assert len({round(value, 8) for value in by_symbol.values()}) > 1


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
    assert _required_int(backfill["total_days"]) >= 1

    provider = StockBehaviorProvider()
    stock_df = pd.DataFrame(
        {
            "close": [10.0, 10.2, 10.4],
        },
        index=pd.to_datetime(["2026-03-09", "2026-03-10", "2026-03-11"]),
    )
    out = provider.attach_stock_behavior_features_to_stock_df(stock_df=stock_df, symbol="S001")
    assert "amplitude_mean_20d" in out.columns
    assert "volume_ratio_10d" in out.columns
    assert "relative_strength_20d" in out.columns
    assert "amount_ratio_10v10" in out.columns
    assert "energy_confirm_uptrend" in out.columns
    feat = provider.get_stock_behavior_features(symbol="S001", trade_date="2026-03-11")
    assert feat.ready_flag in {0, 1}
    assert hasattr(feat, "amount_ratio_10v10")
    assert hasattr(feat, "quiet_pullback_quality")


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


def test_stock_behavior_range_ready_refreshes_stale_schema_days(tmp_path, monkeypatch) -> None:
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
        refresh_reason="unit_test_stale_schema_first",
    )
    assert out_first["success"] is True

    stale_path = pm.get_data_dir("derived/stock_behavior/daily") / "20260303_stock_behavior.csv"
    stale = pd.read_csv(stale_path)
    stale = stale.drop(columns=["volume_ratio_10d", "relative_strength_20d", "amount_ratio_10v10"])
    stale.to_csv(stale_path, index=False)

    out_second = ensure_stock_behavior_range_ready(
        start_date="2026-03-01",
        end_date="2026-03-05",
        allow_refresh=True,
        refresh_reason="unit_test_stale_schema_second",
    )
    assert out_second["success"] is True
    assert _required_int(out_second["stale_schema_days"]) >= 1
    refreshed, diag = load_stock_behavior_daily_frame(trade_date="20260303")
    assert diag["status"] == "ready"
    assert "volume_ratio_10d" in refreshed.columns
    assert "relative_strength_20d" in refreshed.columns
    assert "amount_ratio_10v10" in refreshed.columns
    assert "energy_stall_risk" in refreshed.columns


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
