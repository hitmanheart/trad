from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotPaths,
    AccountSnapshotService,
)


def test_build_account_config_from_manual_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "e_fill_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
            },
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    assert account_config["timezone"] == "Asia/Shanghai"
    assert account_config["positions"]["AAA"]["shares"] == 100.0
    assert account_config["risk_inputs"]["current_portfolio_value"] > 0.0
    assert (
        account_config["risk_inputs"]["intraday_peak_portfolio_value"]
        >= account_config["risk_inputs"]["current_portfolio_value"]
    )

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert snap_last["positions"]["AAA"]["shares"] == 100.0
    assert float(snap_last["current_portfolio_value"]) > 0.0
    assert float(snap_last["intraday_peak_portfolio_value"]) >= float(snap_last["current_portfolio_value"])


def test_missing_fees_is_fail_fast_no_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    # Missing fees_total on purpose (fail-fast).
    ledger.append_event(
        {
            "event_id": "e_fill_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {"symbol": "AAA", "side": "buy", "quantity": 100.0, "price": 10.0},
        }
    )

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([10.0], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert account_config is None

    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "no_data"
    assert "missing_fees_total" in (snap_last.get("reasons") or [])


def test_intraday_peak_is_monotonic_and_day_start_is_stable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )
    ledger.append_event(
        {
            "event_id": "e_fill_1",
            "event_time": "2025-01-02T10:00:00",
            "type": "fill",
            "payload": {
                "symbol": "AAA",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
            },
        }
    )

    last_close = {"v": 10.0}

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            return pd.DataFrame({"close": pd.Series([float(last_close["v"])], dtype="float64")})

    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _DummyDM())

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )

    # First run fixes day_start and initializes intraday_peak.
    _ = svc.try_build_account_config(as_of_date="2025-01-03")
    snap1 = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    day_start_1 = float(snap1["day_start_portfolio_value"])
    peak_day_1 = float(snap1["intraday_peak_portfolio_value"])

    # Second run: price up -> intraday_peak increases, day_start stays.
    last_close["v"] = 12.0
    _ = svc.try_build_account_config(as_of_date="2025-01-03")
    snap2 = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert float(snap2["day_start_portfolio_value"]) == pytest.approx(day_start_1)
    assert float(snap2["intraday_peak_portfolio_value"]) >= peak_day_1

    # Third run: price down from day peak -> intraday_peak remains, day_start stays.
    peak_day_2 = float(snap2["intraday_peak_portfolio_value"])
    last_close["v"] = 11.0
    _ = svc.try_build_account_config(as_of_date="2025-01-03")
    snap3 = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert float(snap3["day_start_portfolio_value"]) == pytest.approx(day_start_1)
    assert float(snap3["intraday_peak_portfolio_value"]) == pytest.approx(peak_day_2)


def test_cash_only_snapshot_does_not_require_data_manager(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snapshot_paths = AccountSnapshotPaths(base_dir=base_dir)

    ledger.append_event(
        {
            "event_id": "e_deposit_1",
            "event_time": "2025-01-01T09:00:00",
            "type": "deposit",
            "payload": {"amount": 100000.0},
        }
    )

    # Ensure the snapshot path is usable even when UnifiedDataManager is not.
    import zinfra.persistence.unified_data_manager as udm

    def _raise() -> None:
        raise RuntimeError("udm unavailable")

    monkeypatch.setattr(udm, "get_unified_data_manager", _raise)

    svc = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=snapshot_paths,
        timezone="Asia/Shanghai",
    )
    account_config = svc.try_build_account_config(as_of_date="2025-01-03")
    assert isinstance(account_config, dict)
    snap_last = json.loads(snapshot_paths.snapshot_last_path.read_text(encoding="utf-8"))
    assert snap_last["status"] == "ok"
    assert float(snap_last["cash"]) == pytest.approx(100000.0)
