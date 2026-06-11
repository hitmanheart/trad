"""
文件路径：tests/unit/zservices/data/test_stock_daily_gap_repair_recent.py
文件名：test_stock_daily_gap_repair_recent.py
文件职责：验证“最近交易日 stock_daily 快照缺口”检测/自动补齐逻辑（复用核心下载器，不改变落盘口径）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest


@dataclass
class _DummyStatus:
    value: str


@dataclass
class _DummyDownloadResult:
    status: _DummyStatus
    error_message: str | None = None


class _DummyCalendar:
    def __init__(self, trading_days: list[str]):
        self._days = list(trading_days)

    def get_trading_dates(self, start_date: str, end_date: str):  # noqa: ARG002 - stub
        return list(self._days)

    def is_trading_day(self, check_date: str) -> bool:
        return check_date in set(self._days)


class _DummyCore:
    def __init__(self, *, data_root: Path):
        self.data_root = data_root
        self.calls: list[tuple[str, str, bool]] = []

    def download_date_snapshot(self, *, data_type, trade_date: str, force: bool):  # noqa: ARG002 - stub
        self.calls.append(("download_date_snapshot", trade_date, bool(force)))
        p = self.data_root / "stock" / "stock_daily" / "daily" / f"{trade_date}_stock_daily.csv"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("symbol,trade_date,open\n000001.SZ,2026-02-10,10.0\n", encoding="utf-8")
        return _DummyDownloadResult(status=_DummyStatus("success"))

    def convert_date_snapshot_to_symbol_store(self, data_type, *, trade_date: str):  # noqa: ARG002 - stub
        self.calls.append(("convert_date_snapshot_to_symbol_store", trade_date, False))
        return None


def _make_service(tmp_path: Path, *, trading_days: list[str], preexisting_yyyymmdd: list[str]):
    # Avoid heavy init: build a minimal DataDownloadWebService object with stubs.
    from zservices.data.data_download_web_service import DataDownloadWebService

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar(trading_days)

    core = _DummyCore(data_root=tmp_path / "trad_data" / "unified" / "raw")

    class _Svc:  # noqa: D401 - tiny stub
        def __init__(self, core):
            self.core = core

    class _Facade:
        def __init__(self, core):
            self.service = _Svc(core)

    svc.facade = _Facade(core)

    for td in preexisting_yyyymmdd:
        p = core.data_root / "stock" / "stock_daily" / "daily" / f"{td}_stock_daily.csv"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("symbol,trade_date,open\n", encoding="utf-8")

    return svc, core


def test_repair_recent_stock_daily_snapshot_gaps_repairs_missing_day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    trading_days = ["2026-02-09", "2026-02-10", "2026-02-11"]
    # Pre-create 02-09 and 02-11, leave 02-10 missing.
    svc, core = _make_service(
        tmp_path,
        trading_days=trading_days,
        preexisting_yyyymmdd=["20260209", "20260211"],
    )

    diag = svc.repair_recent_stock_daily_snapshot_gaps(
        end_date="2026-02-11",
        lookback_trading_days=3,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["missing_before"] == ["2026-02-10"]
    assert diag["repaired_days"] == ["2026-02-10"]
    assert diag["still_missing_after"] == []
    assert ("download_date_snapshot", "20260210", False) in core.calls
    assert ("convert_date_snapshot_to_symbol_store", "20260210", False) in core.calls


def test_repair_recent_stock_daily_snapshot_gaps_detect_only_does_not_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    trading_days = ["2026-02-10", "2026-02-11"]
    svc, core = _make_service(
        tmp_path,
        trading_days=trading_days,
        preexisting_yyyymmdd=["20260211"],  # 02-10 missing
    )

    diag = svc.repair_recent_stock_daily_snapshot_gaps(
        end_date="2026-02-11",
        lookback_trading_days=2,
        max_repair_days=0,  # detect-only
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "detected"
    assert diag["missing_before"] == ["2026-02-10"]
    assert diag["still_missing_after"] == ["2026-02-10"]
    assert core.calls == []


def test_repair_recent_stock_daily_snapshot_gaps_offline_mode_skips_repair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: True)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    trading_days = ["2026-02-10", "2026-02-11"]
    svc, core = _make_service(
        tmp_path,
        trading_days=trading_days,
        preexisting_yyyymmdd=["20260211"],  # 02-10 missing
    )

    diag = svc.repair_recent_stock_daily_snapshot_gaps(
        end_date="2026-02-11",
        lookback_trading_days=2,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "skipped"
    assert diag["skip_reason"] == "offline_mode"
    assert diag["missing_before"] == ["2026-02-10"]
    assert diag["still_missing_after"] == ["2026-02-10"]
    assert core.calls == []


def test_repair_recent_stock_daily_snapshot_gaps_fails_when_calendar_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    svc, core = _make_service(
        tmp_path,
        trading_days=[],
        preexisting_yyyymmdd=["20260211"],
    )

    def _unexpected_derive(*_args, **_kwargs):
        raise AssertionError("local index_daily calendar fallback must not run")

    svc._derive_trading_days_from_local_index_daily = _unexpected_derive

    diag = svc.repair_recent_stock_daily_snapshot_gaps(
        end_date="2026-02-11",
        lookback_trading_days=2,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "failed"
    assert diag["error"] == "trading_days_unavailable:calendar_empty_or_unavailable"
    assert diag["trading_days_checked"] == []
    assert core.calls == []
