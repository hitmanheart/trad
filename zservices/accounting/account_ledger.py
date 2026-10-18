"""
文件路径：zservices/accounting/account_ledger.py
文件名：account_ledger.py
主要功能/职责：账户事件账本（出入金/成交回执）SSOT：append-only JSONL。

设计约束：
- 正式账户起点由 account_epoch.json 定义；本文件只维护 account_events.jsonl 事件事实。
- 现金、持仓、四席与 lots 只由 AccountSnapshotService 重放派生，禁止手填或从 paper 报告恢复。
- fail-fast：账本若损坏/字段缺失，应显式报错（由上层决定是否阻断计划生成）。
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, TextIO, cast

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

AccountEventType = Literal["deposit", "withdraw", "fill", "execution_receipt"]
JsonDict = dict[str, object]


def _parse_number(value: object) -> float:
    if isinstance(value, (str, int, float)):
        return float(value)
    raise TypeError("value is not numeric")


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

    def append_event(self, event: Mapping[str, object]) -> int:
        """Durably append one idempotent event and return the actual append count."""
        return self.append_events_atomically([event])

    def append_events_atomically(self, events: Sequence[Mapping[str, object]]) -> int:
        """Append a validated batch under one lock and return new durable events."""
        normalized = [self._normalize_event(event) for event in events]
        batch_by_id: dict[str, JsonDict] = {}
        for event in normalized:
            event_id = str(event["event_id"])
            previous = batch_by_id.get(event_id)
            if previous is not None and previous != event:
                raise ValueError(f"event_id collision with different content: {event_id}")
            batch_by_id[event_id] = event

        self.paths.base_dir.mkdir(parents=True, exist_ok=True)
        with self._locked_events_file() as f:
            f.seek(0)
            existing_events = self._load_events_stream(f, source=str(self.paths.events_path))
            existing_by_id = {str(event["event_id"]): event for event in existing_events}
            self._assert_execution_slot_compatible(existing_events + normalized)
            pending: list[JsonDict] = []
            for event_id, event in batch_by_id.items():
                existing = existing_by_id.get(event_id)
                if existing is not None:
                    if existing != event:
                        raise ValueError(f"event_id collision with different content: {event_id}")
                    continue
                pending.append(event)
            f.seek(0, os.SEEK_END)
            for event in pending:
                f.write(json.dumps(event, ensure_ascii=False, sort_keys=True, allow_nan=False))
                f.write("\n")
            f.flush()
            os.fsync(f.fileno())
            return len(pending)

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
        with p.open("r", encoding="utf-8") as f:
            return self._load_events_stream(f, source=str(p))

    def _load_events_stream(self, stream: TextIO, *, source: str) -> list[JsonDict]:
        out: list[JsonDict] = []
        for idx, raw in enumerate(stream, start=1):
            s = raw.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid jsonl line: {source}:{idx}: {exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"invalid event type: {source}:{idx}: expected dict")
            out.append(self._normalize_event(obj))
        return out

    @staticmethod
    def _assert_execution_slot_compatible(events: list[JsonDict]) -> None:
        hashes_by_slot: dict[tuple[str, str, str, str], set[str]] = {}
        for event in events:
            payload = event.get("payload")
            if not isinstance(payload, dict):
                continue
            source_scope = str(payload.get("source_scope") or "")
            unified_a = (
                source_scope == "research_track_plan"
                and str(payload.get("execution_scope") or "") == "unified_a_account"
                and str(event.get("type") or "") in {"fill", "execution_receipt"}
            )
            if source_scope != "official_team_plan" and not unified_a:
                continue
            slot = (
                source_scope,
                str(payload.get("source_epoch_id") or ""),
                str(payload.get("source_plan_date") or ""),
                str(payload.get("source_execution_date") or ""),
            )
            plan_hash = str(payload.get("source_plan_sha256") or "").strip()
            if all(slot) and plan_hash:
                hashes_by_slot.setdefault(slot, set()).add(plan_hash)
        conflicts = [slot for slot, hashes in hashes_by_slot.items() if len(hashes) > 1]
        if conflicts:
            source_scope, epoch_id, plan_date, execution_date = conflicts[0]
            reason = (
                "unified_a_execution_plan_hash_conflict"
                if source_scope == "research_track_plan"
                else "formal_daily_execution_plan_hash_conflict"
            )
            raise RuntimeError(
                f"{reason}:"
                f"epoch={epoch_id}:plan_date={plan_date}:execution_date={execution_date}"
            )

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
        if typ not in {"deposit", "withdraw", "fill", "execution_receipt"}:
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
                amount = _parse_number(payload.get("amount") or 0.0)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("payload.amount must be a number") from exc
            if not math.isfinite(amount) or amount <= 0.0:
                raise ValueError("payload.amount must be finite and > 0")
            payload_out["amount"] = amount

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
            if not math.isfinite(qty) or not math.isfinite(px) or qty <= 0 or px <= 0:
                raise ValueError("payload.quantity/price must be finite and > 0")

            payload_out["symbol"] = sym
            payload_out["side"] = side
            payload_out["quantity"] = float(qty)
            payload_out["price"] = float(px)

            # fees_total: strongly recommended. If missing, upper layer may choose
            # to fail-fast (no snapshot) to avoid fake cash.
            if "fees_total" in payload and payload.get("fees_total") is not None:
                try:
                    fees_total = _parse_number(payload.get("fees_total") or 0.0)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("payload.fees_total must be a number") from exc
                if not math.isfinite(fees_total) or fees_total < 0.0:
                    raise ValueError("payload.fees_total must be finite and >= 0")
                payload_out["fees_total"] = fees_total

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
            if str(payload_out.get("source_scope") or "") == "official_team_plan":
                formal_seats = {str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
                if owner_trader not in formal_seats or seat_id not in formal_seats or owner_trader != seat_id:
                    raise ValueError("official fill requires matching formal owner_trader/seat_id")
                for key in (
                    "source_epoch_id",
                    "source_plan_date",
                    "source_execution_date",
                    "source_plan_path",
                    "source_plan_sha256",
                ):
                    value = str(payload.get(key) or "").strip()
                    if not value:
                        raise ValueError(f"official fill payload.{key} is required")
                    payload_out[key] = value

        if typ == "execution_receipt":
            required_text = (
                "source_scope",
                "source_epoch_id",
                "source_plan_date",
                "source_execution_date",
                "source_plan_path",
                "source_plan_sha256",
                "execution_semantics",
            )
            for key in required_text:
                value = str(payload.get(key) or "").strip()
                if not value:
                    raise ValueError(f"payload.{key} is required for execution_receipt")
                payload_out[key] = value
            research_receipt = payload_out["source_scope"] == "research_track_plan"
            if research_receipt:
                if str(payload.get("execution_scope") or "").strip() != "unified_a_account":
                    raise ValueError("research execution_receipt requires execution_scope=unified_a_account")
                payload_out["execution_scope"] = "unified_a_account"
                formal_root = AccountLedgerPaths.default().base_dir.resolve()
                if self.paths.base_dir.resolve().is_relative_to(formal_root):
                    raise ValueError("research execution_receipt cannot enter the formal account root")
            elif payload_out["source_scope"] != "official_team_plan":
                raise ValueError("execution_receipt source_scope must be official_team_plan/research_track_plan")
            counts: dict[str, int] = {}
            for key in ("order_count", "fill_count", "rejected_count"):
                count_value = payload.get(key)
                if isinstance(count_value, bool) or not isinstance(count_value, int) or count_value < 0:
                    raise ValueError(f"payload.{key} must be a non-negative integer")
                payload_out[key] = count_value
                counts[key] = count_value
            if research_receipt and counts["fill_count"] + counts["rejected_count"] != counts["order_count"]:
                raise ValueError("research execution_receipt counts must satisfy fill_count+rejected_count=order_count")

        return normalized


__all__ = ["AccountLedger", "AccountLedgerPaths", "AccountEventType"]
