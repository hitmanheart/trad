"""
文件路径：tests/unit/zservices/preflight/test_distribution_risk_shared_loader.py
文件名：test_distribution_risk_shared_loader.py
文件职责：
- 验证出货风险 shared loader 的 latest/history 回放口径稳定；
- 锁住上一交易日解析只取严格早于 as_of_date 的开市日。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from zservices.preflight import distribution_risk_shared_loader as shared_loader
from zservices.preflight.distribution_risk_shared_loader import (
    calc_cached_symbol_future_return,
    clear_stock_daily_read_caches,
    list_cached_stock_daily_trade_days,
    load_cached_stock_daily_day_frame,
    load_cached_stock_daily_symbol_day_frame,
    resolve_previous_open_day,
    resolve_runtime_latest_or_history_payload,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_stock_daily_csv(root: Path, day: str, rows: list[str]) -> None:
    path = root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily" / f"{day}_stock_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "trade_date,symbol,open,high,low,close\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


def test_resolve_runtime_latest_or_history_payload_prefers_same_day_history(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(runtime_root / "distribution_risk_fact_last.json", {"status": "latest"})
    _write_json(
        runtime_root / "distribution_risk_fact_history" / "2026-05-29__demo.json",
        {"status": "history", "as_of_date": "2026-05-29"},
    )

    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date="2026-05-29",
    )

    assert payload == {"status": "history", "as_of_date": "2026-05-29"}
    assert str(path or "").endswith("distribution_risk_fact_history/2026-05-29__demo.json")


def test_resolve_runtime_latest_or_history_payload_checks_content_date(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    latest = {"status": "latest", "as_of_date": "2026-05-28"}
    _write_json(runtime_root / "distribution_risk_fact_last.json", latest)
    _write_json(runtime_root / "distribution_risk_fact_history/2026-05-29__demo.json", latest)

    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date="2026-05-29",
    )

    assert (payload, path) == (None, None)
    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date="2026-05-28",
    )
    assert payload == latest
    assert str(path or "").endswith("distribution_risk_fact_last.json")


def test_resolve_previous_open_day_uses_strictly_previous_open_day(tmp_path: Path) -> None:
    calendar_path = tmp_path / "trading_calendar.csv"
    calendar_path.write_text(
        "cal_date,is_open\n"
        "20260526,1\n"
        "20260527,0\n"
        "20260528,1\n"
        "20260529,0\n"
        "20260530,1\n",
        encoding="utf-8",
    )

    assert resolve_previous_open_day(calendar_path=calendar_path, as_of_date="2026-05-30") == "2026-05-28"


def test_load_cached_stock_daily_day_frame_reuses_cache_without_reopening_file(tmp_path: Path, monkeypatch) -> None:
    clear_stock_daily_read_caches()
    _write_stock_daily_csv(
        tmp_path,
        "20260528",
        ["20260528,AAA.SZ,10,10.1,9.9,10.0"],
    )
    frame_first = load_cached_stock_daily_day_frame(tmp_path, "20260528")
    target_path = (
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily" / "20260528_stock_daily.csv"
    )
    path_cls = type(target_path)
    original_open = path_cls.open

    def _guard_open(self, *args, **kwargs):  # noqa: ANN001, ANN202
        if Path(self) == target_path:
            raise AssertionError("stock_daily day frame should have been served from cache")
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(path_cls, "open", _guard_open)
    frame_second = load_cached_stock_daily_day_frame(tmp_path, "20260528")

    assert frame_first.to_dict("records") == frame_second.to_dict("records")


def test_list_cached_stock_daily_trade_days_and_day_frame_invalidate_after_file_change(tmp_path: Path) -> None:
    clear_stock_daily_read_caches()
    _write_stock_daily_csv(
        tmp_path,
        "20260528",
        ["20260528,AAA.SZ,10,10.1,9.9,10.0"],
    )

    assert list_cached_stock_daily_trade_days(tmp_path) == ["20260528"]
    frame_first = load_cached_stock_daily_day_frame(tmp_path, "20260528")
    assert float(frame_first.iloc[0]["close"]) == 10.0

    time.sleep(0.01)
    _write_stock_daily_csv(
        tmp_path,
        "20260529",
        ["20260529,AAA.SZ,11,11.1,10.9,11.0"],
    )
    _write_stock_daily_csv(
        tmp_path,
        "20260528",
        ["20260528,AAA.SZ,12,12.1,11.9,12.0"],
    )

    assert list_cached_stock_daily_trade_days(tmp_path) == ["20260528", "20260529"]
    frame_second = load_cached_stock_daily_day_frame(tmp_path, "20260528")
    assert float(frame_second.iloc[0]["close"]) == 12.0


def test_load_cached_stock_daily_symbol_day_frame_invalidate_after_file_change(tmp_path: Path) -> None:
    clear_stock_daily_read_caches()
    _write_stock_daily_csv(
        tmp_path,
        "20260528",
        [
            "20260528,AAA.SZ,10,10.1,9.9,10.0",
            "20260528,BBB.SZ,20,20.1,19.9,20.0",
        ],
    )

    frame_first = load_cached_stock_daily_symbol_day_frame(tmp_path, "20260528", "AAA.SZ")
    assert frame_first["symbol"].tolist() == ["AAA.SZ"]
    assert float(frame_first.iloc[0]["close"]) == 10.0

    time.sleep(0.01)
    _write_stock_daily_csv(
        tmp_path,
        "20260528",
        [
            "20260528,AAA.SZ,12,12.1,11.9,12.0",
            "20260528,BBB.SZ,20,20.1,19.9,20.0",
        ],
    )

    frame_second = load_cached_stock_daily_symbol_day_frame(tmp_path, "20260528", "AAA.SZ")
    assert frame_second["symbol"].tolist() == ["AAA.SZ"]
    assert float(frame_second.iloc[0]["close"]) == 12.0


def test_calc_cached_symbol_future_return_reuses_cache_for_same_request(tmp_path: Path, monkeypatch) -> None:
    clear_stock_daily_read_caches()
    _write_stock_daily_csv(tmp_path, "20260528", ["20260528,AAA.SZ,10,10.1,9.9,10.0"])
    _write_stock_daily_csv(tmp_path, "20260529", ["20260529,AAA.SZ,10,10.1,9.9,10.0"])
    _write_stock_daily_csv(tmp_path, "20260601", ["20260601,AAA.SZ,11,11.1,10.9,11.0"])

    call_count = {"value": 0}

    def _fake_label(**kwargs):  # noqa: ANN003, ANN202
        call_count["value"] += 1
        ohlcv_df = kwargs["ohlcv_df"]
        return float(ohlcv_df["close"].iloc[-1])

    monkeypatch.setattr(shared_loader, "build_open_to_open_return_label", _fake_label)

    value_first = calc_cached_symbol_future_return(
        repo_root=tmp_path,
        symbol="AAA.SZ",
        as_of_date="2026-05-28",
        horizon_days=1,
        entry_delay_days=1,
        commission=0.0,
        slippage=0.0,
    )
    value_second = calc_cached_symbol_future_return(
        repo_root=tmp_path,
        symbol="AAA.SZ",
        as_of_date="2026-05-28",
        horizon_days=1,
        entry_delay_days=1,
        commission=0.0,
        slippage=0.0,
    )

    assert value_first == 11.0
    assert value_second == 11.0
    assert call_count["value"] == 1


def test_calc_cached_symbol_future_return_invalidates_after_relevant_file_change(tmp_path: Path, monkeypatch) -> None:
    clear_stock_daily_read_caches()
    _write_stock_daily_csv(tmp_path, "20260528", ["20260528,AAA.SZ,10,10.1,9.9,10.0"])
    _write_stock_daily_csv(tmp_path, "20260529", ["20260529,AAA.SZ,10,10.1,9.9,10.0"])
    _write_stock_daily_csv(tmp_path, "20260601", ["20260601,AAA.SZ,11,11.1,10.9,11.0"])

    call_count = {"value": 0}

    def _fake_label(**kwargs):  # noqa: ANN003, ANN202
        call_count["value"] += 1
        ohlcv_df = kwargs["ohlcv_df"]
        return float(ohlcv_df["close"].iloc[-1])

    monkeypatch.setattr(shared_loader, "build_open_to_open_return_label", _fake_label)

    value_first = calc_cached_symbol_future_return(
        repo_root=tmp_path,
        symbol="AAA.SZ",
        as_of_date="2026-05-28",
        horizon_days=1,
        entry_delay_days=1,
        commission=0.0,
        slippage=0.0,
    )
    time.sleep(0.01)
    _write_stock_daily_csv(tmp_path, "20260601", ["20260601,AAA.SZ,13,13.1,12.9,13.0"])
    value_second = calc_cached_symbol_future_return(
        repo_root=tmp_path,
        symbol="AAA.SZ",
        as_of_date="2026-05-28",
        horizon_days=1,
        entry_delay_days=1,
        commission=0.0,
        slippage=0.0,
    )

    assert value_first == 11.0
    assert value_second == 13.0
    assert call_count["value"] == 2
