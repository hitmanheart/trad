"""
文件路径：zservices/accounting/account_ledger.py
文件名：account_ledger.py
主要功能/职责：账户事件账本（出入金/成交回执）SSOT：append-only JSONL。

设计约束：
- SSOT 在 runtime_data 下；允许人工录入成交回执，但禁止手填“仓位/现金/总资产”。
- fail-fast：账本若损坏/字段缺失，应显式报错（由上层决定是否阻断计划生成）。
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, TextIO, cast

AccountEventType = Literal["deposit", "withdraw", "fill"]
JsonDict = dict[str, object]


@dataclass(frozen=True)
class AccountLedgerPaths:
    """SSOT paths for account ledger/snapshots."""

    base_dir: Path

    @staticmethod
    def default() -> AccountLedgerPaths:
        return AccountLedgerPaths(base_dir=Path("runtime_data") / "accounting")

    @property
    def events_path(self) -> Path:
        return self.base_dir / "account_events.jsonl"


class AccountLedger:
    def __init__(self, *, paths: AccountLedgerPaths | None = None) -> None:
        self.paths = paths or AccountLedgerPaths.default()

    def append_event(self, event: Mapping[str, object]) -> None:
        """Durably append one idempotent event as a JSON line (UTF-8, no BOM)."""
        norm = self._normalize_event(event)
        self.paths.base_dir.mkdir(parents=True, exist_ok=True)
        line = json.dumps(norm, ensure_ascii=False, sort_keys=True)
        with self._locked_events_file() as f:
            for existing in self.load_events():
                if existing.get("event_id") != norm["event_id"]:
                    continue
                if existing != norm:
                    raise ValueError(f"event_id collision with different content: {norm['event_id']}")
                os.fsync(f.fileno())
                return
            f.write(line)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())

    @contextmanager
    def _locked_events_file(self) -> Iterator[TextIO]:
        """Serialize official ledger writes in the Linux container runtime."""
        try:
            import fcntl
        except ImportError as exc:
            raise RuntimeError("account ledger writes require the Linux scheduler container") from exc

        with self.paths.events_path.open("a+", encoding="utf-8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                yield f
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)

    def load_events(self) -> list[JsonDict]:
        """Load all events (strict)."""
        p = self.paths.events_path
        if not p.exists():
            return []
        out: list[JsonDict] = []
        with p.open("r", encoding="utf-8") as f:
            for idx, raw in enumerate(f, start=1):
                s = raw.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except (json.JSONDecodeError, TypeError, ValueError) as exc:
                    raise ValueError(f"invalid jsonl line: {p}:{idx}: {exc}") from exc
                if not isinstance(obj, dict):
                    raise ValueError(f"invalid event type: {p}:{idx}: expected dict")
                out.append(self._normalize_event(obj))
        return out

    def _normalize_event(self, event: Mapping[str, object]) -> JsonDict:
        if not isinstance(event, dict):
            raise TypeError("event must be a dict")

        event_id = str(event.get("event_id") or "").strip()
        if not event_id:
            raise ValueError("event_id is required")

        event_time = str(event.get("event_time") or "").strip()
        if not event_time:
            raise ValueError("event_time is required (ISO8601)")
        # Validate format early for fail-fast.
        try:
            datetime.fromisoformat(event_time.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"invalid event_time: {event_time}") from exc

        typ = str(event.get("type") or "").strip()
        if typ not in {"deposit", "withdraw", "fill"}:
            raise ValueError(f"invalid type: {typ}")

        payload = event.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dict")

        payload_out: JsonDict = dict(cast(JsonDict, payload))
        normalized: JsonDict = {
            "event_id": event_id,
            "event_time": event_time,
            "type": typ,
            "payload": payload_out,
        }
        if "timezone" in event and str(event.get("timezone") or "").strip():
            normalized["timezone"] = str(event.get("timezone"))

        if typ in {"deposit", "withdraw"}:
            if "amount" not in payload:
                raise ValueError("payload.amount is required for deposit/withdraw")
            try:
                payload_out["amount"] = float(payload.get("amount") or 0.0)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("payload.amount must be a number") from exc

        if typ == "fill":
            for k in ("symbol", "side", "quantity", "price"):
                if k not in payload:
                    raise ValueError(f"payload.{k} is required for fill")
            sym = str(payload.get("symbol") or "").strip()
            side = str(payload.get("side") or "").strip().lower()
            if not sym:
                raise ValueError("payload.symbol is required")
            if side not in {"buy", "sell"}:
                raise ValueError("payload.side must be buy/sell")
            try:
                qty = float(payload.get("quantity") or 0.0)
                px = float(payload.get("price") or 0.0)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("payload.quantity/price must be numbers") from exc
            if qty <= 0 or px <= 0:
                raise ValueError("payload.quantity/price must be > 0")

            payload_out["symbol"] = sym
            payload_out["side"] = side
            payload_out["quantity"] = float(qty)
            payload_out["price"] = float(px)

            # fees_total: strongly recommended. If missing, upper layer may choose
            # to fail-fast (no snapshot) to avoid fake cash.
            if "fees_total" in payload and payload.get("fees_total") is not None:
                try:
                    payload_out["fees_total"] = float(payload.get("fees_total") or 0.0)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("payload.fees_total must be a number") from exc

            # Phase A seat fields (optional during compatibility period).
            owner_trader = str(payload.get("owner_trader") or "").strip()
            seat_id = str(payload.get("seat_id") or "").strip()
            policy_scope = str(payload.get("policy_scope") or "").strip()
            override_reason = str(payload.get("override_reason") or "").strip()
            if owner_trader:
                payload_out["owner_trader"] = owner_trader
            if seat_id:
                payload_out["seat_id"] = seat_id
            if policy_scope:
                if policy_scope not in {"seat", "global"}:
                    raise ValueError("payload.policy_scope must be seat/global")
                payload_out["policy_scope"] = policy_scope
            if override_reason:
                payload_out["override_reason"] = override_reason

        return normalized


__all__ = ["AccountLedger", "AccountLedgerPaths", "AccountEventType"]
