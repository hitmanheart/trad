"""
文件路径：zservices/accounting/account_reconciliation_service.py
文件名：account_reconciliation_service.py
主要功能/职责：生成“账户对账证据”SSOT。

设计目标：
- 让项目具备真实业务能力：成交回执/出入金驱动账户状态；对账报告用于发现真实问题。
- 避免脑裂：reference snapshot 仅用于对账证据，不参与交易计划生成。
- fail-fast：当账本/快照缺关键数据时，报告显式 status=no_data/error。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

from .account_ledger import AccountLedger, AccountLedgerPaths
from .account_snapshot_service import (
    AccountSnapshotPaths,
    AccountSnapshotService,
    get_account_snapshot_service,
)

JsonObject = dict[str, object]


@dataclass(frozen=True)
class AccountReconcilePaths:
    base_dir: Path

    @staticmethod
    def default() -> AccountReconcilePaths:
        return AccountReconcilePaths(base_dir=Path("runtime_data") / "accounting")

    @property
    def reconcile_last_path(self) -> Path:
        return self.base_dir / "account_reconcile_last.json"

    @property
    def reconcile_history_dir(self) -> Path:
        return self.base_dir / "account_reconcile_history"

    def reconcile_history_path(self, *, as_of_date: str) -> Path:
        return self.reconcile_history_dir / f"{as_of_date}_account_reconcile.json"

    @property
    def reference_snapshot_last_path(self) -> Path:
        # Reference snapshot is optional and must NOT be consumed by trading plan.
        return self.base_dir / "account_reference_snapshot_last.json"


def _json_load(path: Path) -> object | None:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _json_object_or_none(value: object) -> JsonObject | None:
    if not isinstance(value, dict):
        return None
    return {str(k): v for k, v in value.items()}


def _json_object_or_empty(value: object) -> JsonObject:
    obj = _json_object_or_none(value)
    return obj if obj is not None else {}


def _string_list_or_empty(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _as_float(v: object) -> float | None:
    if v is None or not isinstance(v, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return None
    try:
        x = float(v)
        return x
    except (TypeError, ValueError, OverflowError):
        return None


class AccountReconciliationService:
    def __init__(
        self,
        *,
        snapshot_service: AccountSnapshotService | None = None,
        ledger: AccountLedger | None = None,
        ledger_paths: AccountLedgerPaths | None = None,
        snapshot_paths: AccountSnapshotPaths | None = None,
        paths: AccountReconcilePaths | None = None,
    ) -> None:
        self.snapshot_paths = snapshot_paths or AccountSnapshotPaths.default()
        # Keep ledger/snapshot base_dir consistent when callers override paths (tests).
        if snapshot_service is not None:
            self.snapshot_service = snapshot_service
        elif ledger is None and ledger_paths is None and snapshot_paths is None:
            self.snapshot_service = get_account_snapshot_service()
        else:
            self.snapshot_service = AccountSnapshotService(
                ledger=ledger,
                ledger_paths=ledger_paths,
                snapshot_paths=self.snapshot_paths,
            )
        self.paths = paths or AccountReconcilePaths.default()

    def build_and_persist_report(self, *, as_of_date: str) -> JsonObject:
        # Ensure snapshot is up-to-date.
        _ = self.snapshot_service.try_build_account_config(as_of_date=str(as_of_date))
        snap = _json_object_or_none(_json_load(self.snapshot_paths.snapshot_last_path))

        reasons: list[str] = []
        report: JsonObject = {
            "as_of_date": str(as_of_date),
            "status": "no_data",
            "reasons": reasons,
            "snapshot": snap,
            "reference_snapshot": None,
            "diff": {},
            "invariants": {},
        }

        if snap is None:
            report["status"] = "no_data"
            reasons.append("missing_account_snapshot")
            self._persist(report)
            return report

        snap_status = str(snap.get("status") or "").lower()
        if snap_status != "ok":
            report["status"] = snap_status or "no_data"
            reasons.extend(_string_list_or_empty(snap.get("reasons")))
            self._persist(report)
            return report

        report["status"] = "ok"

        # Invariants from ledger-derived snapshot.
        cash = _as_float(snap.get("cash"))
        positions = _json_object_or_empty(snap.get("positions"))
        violations: list[str] = []
        if cash is not None and cash < -1e-6:
            violations.append("negative_cash")
        for sym, row in positions.items():
            row_obj = _json_object_or_none(row)
            if row_obj is None:
                continue
            sh = _as_float(row_obj.get("shares"))
            if sh is not None and sh < -1e-6:
                violations.append(f"negative_shares:{sym}")

        report["invariants"] = {
            "cash": float(cash) if cash is not None else None,
            "position_symbols": int(len(positions)),
            "violations": list(violations),
        }

        # Optional broker/reference snapshot diff (evidence only).
        ref = _json_object_or_none(_json_load(self.paths.reference_snapshot_last_path))
        if ref is not None:
            report["reference_snapshot"] = ref
            ref_cash = _as_float(ref.get("cash"))
            ref_positions = _json_object_or_empty(ref.get("positions"))

            diff: JsonObject = {}
            if cash is not None and ref_cash is not None:
                diff["cash_delta"] = float(cash - ref_cash)

            sym_set = set(str(s) for s in positions.keys()) | set(str(s) for s in ref_positions.keys())
            pos_delta: JsonObject = {}
            for sym in sorted(sym_set):
                a = _json_object_or_empty(positions.get(sym))
                b = _json_object_or_empty(ref_positions.get(sym))
                a_sh = _as_float(a.get("shares"))
                b_sh = _as_float(b.get("shares"))
                if a_sh is None and b_sh is None:
                    continue
                if a_sh is None:
                    a_sh = 0.0
                if b_sh is None:
                    b_sh = 0.0
                d = float(a_sh - b_sh)
                if abs(d) > 1e-9:
                    pos_delta[sym] = {"shares_delta": d, "ledger": float(a_sh), "reference": float(b_sh)}

            diff["positions_delta"] = pos_delta
            diff["positions_delta_count"] = int(len(pos_delta))
            report["diff"] = diff

        self._persist(report)
        return report

    def _persist(self, report: JsonObject) -> None:
        _write_json_atomic(self.paths.reconcile_last_path, report)
        _write_json_atomic(self.paths.reconcile_history_path(as_of_date=str(report.get("as_of_date") or "")), report)


__all__ = ["AccountReconcilePaths", "AccountReconciliationService"]
