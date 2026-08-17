"""
文件路径：tests/unit/zservices/data/test_trad_data_snapshot_runtime.py
文件名：test_trad_data_snapshot_runtime.py
文件职责：验证数据层快照运行时会在快照过旧时自动刷新，并把状态写成统一事实。
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import pytest

from zservices.data.trad_data_snapshot_runtime import (
    _write_json,
    build_snapshot_status,
    ensure_snapshot_ready,
    hold_unified_snapshot_read_lease,
)


def _write_daily_file(path: Path, name: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_text("x\n", encoding="utf-8")


def _write_trading_calendar(path: Path, days: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["cal_date,is_open"] + [f"{day.replace('-', '')},1" for day in days]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_sector_snapshot(path: Path, name: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_text("ts_code,type\n886110.TI,N\n", encoding="utf-8")


def test_snapshot_status_writes_do_not_share_a_fixed_temporary_path(tmp_path: Path) -> None:
    status_path = tmp_path / "trad_data_snapshot_status_last.json"
    payloads = [{"writer": index} for index in range(32)]

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda payload: _write_json(status_path, payload), payloads))

    assert json.loads(status_path.read_text(encoding="utf-8")) in payloads
    assert list(tmp_path.glob(f".{status_path.name}.*.tmp")) == []


def test_build_snapshot_status_detects_stale_snapshot(tmp_path: Path) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])

    out = build_snapshot_status(
        host_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test",
    )

    assert out["host_ready"] is True
    assert out["snapshot_ready"] is False
    assert out["status"] == "stale"


def test_ensure_snapshot_ready_refreshes_stale_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    lock_root = tmp_path / "runtime_data" / "tmp" / "locks"
    lock_path = str(lock_root / "trad_data_unified_snapshot_refresh.lock")
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])

    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)
    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_REFRESH_LOCK_PATH", lock_path)
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_READER_LOCK_DIR",
        lock_root / "trad_data_unified_snapshot_readers",
    )

    out = ensure_snapshot_ready(
        required_end_date="2026-03-23",
        refresh_reason="unit_test_refresh",
        host_root=host,
        snapshot_root=snapshot,
        wait_timeout_seconds=5,
        wait_poll_seconds=0.1,
    )

    assert out["status"] == "ready_after_refresh"
    assert json.loads(status_path.read_text(encoding="utf-8"))["status"] == "ready_after_refresh"
    snapshot_payload = cast(dict[str, Any], out.get("snapshot") or {})
    assert (
        str((cast(dict[str, Any], snapshot_payload.get("stock_daily") or {})).get("latest_trade_date") or "")
        == "20260323"
    )
    assert (
        str((cast(dict[str, Any], snapshot_payload.get("index_daily") or {})).get("latest_trade_date") or "")
        == "20260323"
    )
    assert (
        str((cast(dict[str, Any], snapshot_payload.get("trading_calendar") or {})).get("max_trade_date") or "")
        == "20260323"
    )
    assert out["calendar_in_sync"] is True


def test_ensure_snapshot_ready_reports_host_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])

    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)

    out = ensure_snapshot_ready(
        required_end_date="2026-03-23",
        refresh_reason="unit_test_host_not_ready",
        host_root=host,
        snapshot_root=snapshot,
        wait_timeout_seconds=5,
        wait_poll_seconds=0.1,
    )

    assert out["status"] == "host_not_ready"


def test_snapshot_refresh_refuses_to_wipe_while_reader_lease_is_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    status_path = tmp_path / "runtime_data" / "tmp" / "trad_data_snapshot_status_last.json"
    lock_root = tmp_path / "runtime_data" / "tmp" / "locks"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260313_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260313_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-10", "2026-03-13"])
    monkeypatch.setattr("zservices.data.trad_data_snapshot_runtime.SNAPSHOT_STATUS_LAST_PATH", status_path)
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_REFRESH_LOCK_PATH",
        str(lock_root / "refresh.lock"),
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.SNAPSHOT_READER_LOCK_DIR",
        lock_root / "readers",
    )

    with hold_unified_snapshot_read_lease(purpose="unit_test_reader"):
        out = ensure_snapshot_ready(
            required_end_date="2026-03-23",
            refresh_reason="unit_test_refresh",
            host_root=host,
            snapshot_root=snapshot,
            wait_timeout_seconds=1,
            wait_poll_seconds=0.1,
        )

    assert out["status"] == "snapshot_in_use"
    assert out["active_reader_count"] == 1
    assert (snapshot / "raw" / "stock" / "stock_daily" / "daily" / "20260313_stock_daily.csv").exists()


def test_build_snapshot_status_marks_snapshot_stale_when_only_calendar_differs(tmp_path: Path) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    _write_daily_file(host / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(host / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_daily_file(snapshot / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
    _write_daily_file(snapshot / "raw" / "index" / "daily", "20260323_index_daily.csv")
    _write_trading_calendar(host / "trading_calendar.csv", ["2026-03-20", "2026-03-21", "2026-03-23"])
    _write_trading_calendar(snapshot / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])

    out = build_snapshot_status(
        host_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test_calendar_only_diff",
    )

    assert out["host_market_ready"] is True
    assert out["snapshot_market_ready"] is True
    assert out["host_calendar_ready"] is True
    assert out["snapshot_calendar_ready"] is True
    assert out["calendar_in_sync"] is False
    assert out["snapshot_ready"] is False
    assert out["status"] == "stale"


def test_build_snapshot_status_marks_snapshot_stale_when_sector_dictionary_differs(tmp_path: Path) -> None:
    host = tmp_path / "host"
    snapshot = tmp_path / "snapshot"
    for root in (host, snapshot):
        _write_daily_file(root / "raw" / "stock" / "stock_daily" / "daily", "20260323_stock_daily.csv")
        _write_daily_file(root / "raw" / "index" / "daily", "20260323_index_daily.csv")
        _write_trading_calendar(root / "trading_calendar.csv", ["2026-03-20", "2026-03-23"])
        _write_sector_snapshot(root / "raw" / "sector" / "ths_member", "ths_member_20260319.csv")
    _write_sector_snapshot(host / "raw" / "sector" / "ths_index", "ths_index_20260323.csv")
    _write_sector_snapshot(snapshot / "raw" / "sector" / "ths_index", "ths_index_20260319.csv")

    out = build_snapshot_status(
        host_root=host,
        snapshot_root=snapshot,
        required_end_date="2026-03-23",
        refresh_reason="unit_test_sector_dictionary_diff",
    )

    assert out["calendar_in_sync"] is True
    assert out["sector_global_snapshots_in_sync"] is False
    assert out["snapshot_ready"] is False
    assert out["status"] == "stale"
