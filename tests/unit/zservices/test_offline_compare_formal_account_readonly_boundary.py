"""
文件路径：tests/unit/zservices/test_offline_compare_formal_account_readonly_boundary.py
文件名：test_offline_compare_formal_account_readonly_boundary.py
文件职责：验证 offline compare 默认只读正式 exact-date 账户快照，不调用正式落盘构建接口。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

import pytest

from zservices.accounting.account_snapshot_service import AccountSnapshotPaths
from zservices.trading import (
    max_position_size_offline_compare_service,
    phase0_offline_compare_service,
    position_sizing_mode_offline_compare_service,
)


@pytest.mark.parametrize(
    "module",
    [
        phase0_offline_compare_service,
        max_position_size_offline_compare_service,
        position_sizing_mode_offline_compare_service,
    ],
)
def test_default_compare_account_fallback_is_readonly(
    module: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    day = "2026-05-08"
    history_path = (
        tmp_path
        / "runtime_data"
        / "accounting"
        / "account_snapshot_history"
        / f"{day}_account_snapshot.json"
    )
    history_path.parent.mkdir(parents=True)
    history_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "as_of_date": day,
                "cash": 12345.0,
                "current_portfolio_value": 23456.0,
                "positions": {"000001.SZ": {"shares": 100}},
                "seats": {"stable": {"cash": 12345.0, "positions": {}}},
                "epoch_id": "formal-test-epoch",
                "source_event_count": 0,
                "source_events_sha256": "digest",
            }
        ),
        encoding="utf-8",
    )

    class _ReadOnlySnapshotService:
        def __init__(self) -> None:
            self.paths = AccountSnapshotPaths.default()

        def validate_snapshot_provenance(
            self,
            *,
            snapshot: object,
            as_of_date: str,
            require_provenance: bool,
        ) -> None:
            assert isinstance(snapshot, dict)
            assert as_of_date == day
            assert require_provenance is True
            return None

        def try_build_account_config(self, *, as_of_date: str) -> object:
            raise AssertionError(f"write-capable builder must not run for {as_of_date}")

    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService",
        _ReadOnlySnapshotService,
    )

    out = module.try_build_compare_account_config(day=day, research_root="runtime_data/research/test")

    assert out["cash"] == 12345.0
    assert out["research_only"] is True
    assert str(out["source"]).startswith("formal_account_snapshot_history_readonly(")
    assert not (tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json").exists()
