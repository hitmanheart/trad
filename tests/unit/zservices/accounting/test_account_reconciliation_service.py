from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_reconciliation_service import (
    AccountReconcilePaths,
    AccountReconciliationService,
)
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths


def test_reconcile_report_includes_reference_delta(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base_dir = tmp_path / "accounting"
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=base_dir))
    snap_paths = AccountSnapshotPaths(base_dir=base_dir)
    rec_paths = AccountReconcilePaths(base_dir=base_dir)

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

    # Reference snapshot is evidence-only.
    ref = {"cash": 98999.0, "positions": {"AAA": {"shares": 100.0}}}
    rec_paths.reference_snapshot_last_path.write_text(
        json.dumps(ref, ensure_ascii=False, indent=2),
        encoding="utf-8",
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

    svc = AccountReconciliationService(
        ledger_paths=AccountLedgerPaths(base_dir=base_dir),
        snapshot_paths=snap_paths,
        paths=rec_paths,
    )
    report = svc.build_and_persist_report(as_of_date="2025-01-03")
    assert report["status"] == "ok"
    assert report["reference_snapshot"] is not None
    diff = report.get("diff")
    assert isinstance(diff, dict)
    assert "cash_delta" in diff
