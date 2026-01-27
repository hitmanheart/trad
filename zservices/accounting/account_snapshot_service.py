"""
文件路径：zservices/accounting/account_snapshot_service.py
文件名：account_snapshot_service.py
主要功能/职责：从成交回执/出入金账本（SSOT）派生账户快照（SSOT），并输出 account_config 供计划链路消费。

设计约束：
- SSOT：runtime_data/accounting/*
- UI 只负责录入“初始资金/出入金/成交回执”，禁止手填仓位/可用现金/总资产。
- fail-fast：关键字段缺失（如 fees/价格）时，快照应显式 status=no_data/error。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .account_ledger import AccountLedger, AccountLedgerPaths


@dataclass(frozen=True)
class AccountSnapshotPaths:
    base_dir: Path

    @staticmethod
    def default() -> "AccountSnapshotPaths":
        return AccountSnapshotPaths(base_dir=Path("runtime_data") / "accounting")

    @property
    def snapshot_last_path(self) -> Path:
        return self.base_dir / "account_snapshot_last.json"

    @property
    def snapshot_history_dir(self) -> Path:
        return self.base_dir / "account_snapshot_history"

    def snapshot_history_path(self, *, as_of_date: str) -> Path:
        return self.snapshot_history_dir / f"{as_of_date}_account_snapshot.json"


def _json_load(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _try_parse_date(s: str) -> date | None:
    try:
        return date.fromisoformat(str(s))
    except Exception:
        return None


class AccountSnapshotService:
    def __init__(
        self,
        *,
        ledger: AccountLedger | None = None,
        ledger_paths: AccountLedgerPaths | None = None,
        snapshot_paths: AccountSnapshotPaths | None = None,
        timezone: str | None = None,
    ) -> None:
        self.ledger = ledger or AccountLedger(paths=ledger_paths)
        self.paths = snapshot_paths or AccountSnapshotPaths.default()
        if timezone:
            self.timezone = str(timezone)
        else:
            from config.unified_config_v2 import get_system_config

            self.timezone = str(get_system_config().timezone)

    def try_build_account_config(self, *, as_of_date: str) -> dict[str, Any] | None:
        """Build and persist snapshot; return account_config if status ok."""
        # PaperTrading SSOT path (preferred when available): it is the canonical replayable
        # account state in this repo's current phase. Ledger remains supported as a
        # secondary source (manual fills + deposits/withdraws).
        snap = self._try_build_snapshot_from_paper_trading(as_of_date=str(as_of_date))
        if not isinstance(snap, dict):
            snap = self._try_build_snapshot(as_of_date=str(as_of_date))
        if not isinstance(snap, dict):
            return None
        _write_json_atomic(self.paths.snapshot_last_path, snap)
        # Per-day history is append-only in concept; we overwrite the same date
        # deterministically to keep day_start stable.
        _write_json_atomic(self.paths.snapshot_history_path(as_of_date=str(as_of_date)), snap)

        if str(snap.get("status") or "").lower() != "ok":
            return None

        cash = float(snap.get("cash") or 0.0)
        total_value = float(snap.get("current_portfolio_value") or 0.0)
        positions = snap.get("positions") or {}
        if not isinstance(positions, dict):
            positions = {}

        account_config: dict[str, Any] = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "source": "ssot(runtime_data/accounting)",
            "total_value": float(total_value),
            "cash": float(cash),
            "available_cash": float(cash),
            "positions": dict(positions),
            "risk_inputs": {
                "current_portfolio_value": float(snap.get("current_portfolio_value") or 0.0),
                "peak_portfolio_value": float(snap.get("peak_portfolio_value") or 0.0),
                "day_start_portfolio_value": float(snap.get("day_start_portfolio_value") or 0.0),
                # Optional (long-term): distinguish intraday drawdown vs day loss.
                "intraday_peak_portfolio_value": float(
                    snap.get("intraday_peak_portfolio_value") or 0.0
                ),
            },
        }
        return account_config

    def _try_build_snapshot_from_paper_trading(self, *, as_of_date: str) -> dict[str, Any] | None:
        """Derive an account snapshot from paper_trading_last.json (facts-only)."""
        d = _try_parse_date(str(as_of_date))
        if d is None:
            return None

        paper_path = Path("runtime_data") / "paper_trading_last.json"
        raw = _json_load(paper_path)
        if not isinstance(raw, dict):
            return None

        status = str(raw.get("status") or "").strip().lower()
        if status not in {"ok", "partial_data"}:
            return None

        result = raw.get("result") if isinstance(raw.get("result"), dict) else {}
        portfolio_history = (
            result.get("portfolio_history")
            if isinstance(result.get("portfolio_history"), list)
            else []
        )
        if not portfolio_history:
            return None

        # Pick the matching day row; fallback to latest <= as_of_date (best-effort).
        picked: dict[str, Any] | None = None
        for row in portfolio_history:
            if not isinstance(row, dict):
                continue
            if str(row.get("date") or "") == str(as_of_date):
                picked = row
                break
        if picked is None:
            # fallback to latest <= as_of_date
            for row in reversed(portfolio_history):
                if not isinstance(row, dict):
                    continue
                dd = _try_parse_date(str(row.get("date") or ""))
                if dd is not None and dd <= d:
                    picked = row
                    break
        if picked is None:
            return None

        try:
            cash = float(picked.get("cash") or 0.0)
            current_value = float(picked.get("portfolio_value") or 0.0)
        except Exception:
            return None

        pos_raw = picked.get("positions") if isinstance(picked.get("positions"), dict) else {}
        positions: dict[str, Any] = {}
        for sym, qty in pos_raw.items():
            try:
                q = float(qty or 0.0)
            except Exception:
                q = 0.0
            if q <= 0.0:
                continue
            # cost_price is best-effort only; plan sizing uses local close prices.
            positions[str(sym)] = {"shares": float(q), "cost_price": 0.0}

        # day_start / intraday_peak: keep stable within the same as_of_date.
        day_start = current_value
        intraday_peak = current_value
        existing = _json_load(self.paths.snapshot_history_path(as_of_date=str(as_of_date)))
        if isinstance(existing, dict) and existing.get("as_of_date") == str(as_of_date):
            try:
                day_start = float(existing.get("day_start_portfolio_value") or day_start)
            except Exception:
                day_start = current_value
            try:
                prev_intraday = float(
                    existing.get("intraday_peak_portfolio_value")
                    or existing.get("current_portfolio_value")
                    or intraday_peak
                )
            except Exception:
                prev_intraday = intraday_peak
            intraday_peak = max(float(prev_intraday), float(current_value))

        # all-time peak: keep monotonic via last snapshot.
        peak = current_value
        last = _json_load(self.paths.snapshot_last_path)
        if isinstance(last, dict):
            try:
                prev_peak = float(last.get("peak_portfolio_value") or 0.0)
            except Exception:
                prev_peak = 0.0
            peak = max(prev_peak, current_value)

        out: dict[str, Any] = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "status": "ok",
            "reasons": [],
            "cash": float(cash),
            "positions": dict(positions),
            "current_portfolio_value": float(current_value),
            "peak_portfolio_value": float(peak),
            "day_start_portfolio_value": float(day_start),
            "intraday_peak_portfolio_value": float(intraday_peak),
            "evidence": {
                "source": "ssot(runtime_data/paper_trading_last.json)",
                "paper_trading_status": str(status),
                "paper_run_id": raw.get("run_id"),
                "paper_window_end": raw.get("window_end"),
                "paper_inputs": raw.get("inputs"),
                "paper_path": str(paper_path).replace("\\", "/"),
            },
        }
        return out

    def _try_build_snapshot(self, *, as_of_date: str) -> dict[str, Any]:
        out: dict[str, Any] = {
            "as_of_date": str(as_of_date),
            "timezone": str(self.timezone),
            "status": "no_data",
            "reasons": [],
            "cash": 0.0,
            "positions": {},
            "current_portfolio_value": 0.0,
            "peak_portfolio_value": 0.0,
            "day_start_portfolio_value": 0.0,
            "intraday_peak_portfolio_value": 0.0,
            "evidence": {},
        }

        d = _try_parse_date(str(as_of_date))
        if d is None:
            out["status"] = "error"
            out["reasons"].append("invalid_as_of_date")
            return out

        events = self.ledger.load_events()
        if not events:
            out["reasons"].append("ledger_empty")
            return out

        # Build portfolio state from events (up to as_of_date).
        try:
            from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingPortfolio, PaperTradingTrade
        except Exception as exc:
            out["status"] = "error"
            out["reasons"].append(f"import_error:{exc}")
            return out

        pt = PaperTradingPortfolio(initial_capital=0.0)
        missing_fees: list[str] = []

        for ev in events:
            try:
                dt = datetime.fromisoformat(str(ev.get("event_time")).replace("Z", "+00:00"))
            except Exception:
                out["status"] = "error"
                out["reasons"].append("invalid_event_time")
                return out
            if dt.date() > d:
                continue

            typ = str(ev.get("type") or "")
            payload = ev.get("payload") or {}
            if typ == "deposit":
                pt.cash += float(payload.get("amount") or 0.0)
            elif typ == "withdraw":
                pt.cash -= float(payload.get("amount") or 0.0)
            elif typ == "fill":
                sym = str(payload.get("symbol") or "")
                side = str(payload.get("side") or "").lower()
                qty = float(payload.get("quantity") or 0.0)
                px = float(payload.get("price") or 0.0)
                fees = payload.get("fees_total")
                if fees is None:
                    missing_fees.append(str(ev.get("event_id") or ""))
                    continue
                fee_v = float(fees or 0.0)

                order = PaperTradingOrder(
                    asset_id=sym,
                    quantity=qty,
                    limit_price=px,
                    order_type="limit",
                    side=side,
                    timestamp=dt,
                )
                trade = PaperTradingTrade(
                    order=order,
                    executed_quantity=qty,
                    executed_price=px,
                    execution_time=dt,
                    fees=fee_v,
                )
                pt.update_on_fill(trade)

        if missing_fees:
            out["status"] = "no_data"
            out["reasons"].append("missing_fees_total")
            out["evidence"]["missing_fees_event_ids"] = missing_fees[:50]
            return out

        # Aggregate positions.
        positions: dict[str, Any] = {}
        holding_symbols: list[str] = []
        for sym, lots in (pt.positions or {}).items():
            total_shares = 0.0
            total_cost = 0.0
            for lot in lots or []:
                q = float(getattr(lot, "quantity", 0.0) or 0.0)
                c = float(getattr(lot, "cost_price", 0.0) or 0.0)
                total_shares += q
                total_cost += q * c
            if total_shares <= 0:
                continue
            avg_cost = (total_cost / total_shares) if total_shares > 0 else 0.0
            positions[str(sym)] = {"shares": float(total_shares), "cost_price": float(avg_cost)}
            holding_symbols.append(str(sym))

        # Fast path: cash-only portfolio does not require market data.
        # This keeps the UI/manual-ledger workflow usable even when local OHLCV
        # data is not available yet.
        if not holding_symbols:
            current_value = float(pt.cash)

            # day_start policy (A): first snapshot generated for the day fixes it.
            day_start = current_value
            intraday_peak = current_value
            existing = _json_load(self.paths.snapshot_history_path(as_of_date=str(as_of_date)))
            if isinstance(existing, dict) and existing.get("as_of_date") == str(as_of_date):
                try:
                    day_start = float(existing.get("day_start_portfolio_value") or day_start)
                except Exception:
                    day_start = current_value
                try:
                    prev_intraday = float(
                        existing.get("intraday_peak_portfolio_value")
                        or existing.get("current_portfolio_value")
                        or intraday_peak
                    )
                except Exception:
                    prev_intraday = intraday_peak
                intraday_peak = max(float(prev_intraday), float(current_value))

            # peak policy (A): all-time peak-to-current, derived from last snapshot.
            peak = current_value
            last = _json_load(self.paths.snapshot_last_path)
            if isinstance(last, dict):
                try:
                    prev_peak = float(last.get("peak_portfolio_value") or 0.0)
                except Exception:
                    prev_peak = 0.0
                peak = max(prev_peak, current_value)

            out["status"] = "ok"
            out["cash"] = float(pt.cash)
            out["positions"] = dict(positions)
            out["current_portfolio_value"] = float(current_value)
            out["day_start_portfolio_value"] = float(day_start)
            out["peak_portfolio_value"] = float(peak)
            out["intraday_peak_portfolio_value"] = float(intraday_peak)
            out["evidence"]["prices_used"] = {}
            out["evidence"]["holding_symbols"] = []
            return out

        # Price snapshot for valuation (local SSOT only).
        prices: dict[str, float] = {}
        missing_price: list[str] = []
        try:
            from zinfra.persistence.unified_data_manager import get_unified_data_manager

            dm = get_unified_data_manager()
        except Exception as exc:
            dm = None
            out["status"] = "no_data"
            out["reasons"].append(f"data_manager_missing:{exc}")
            return out

        def try_last_close(symbol: str) -> float | None:
            if dm is None:
                return None
            start = (d - timedelta(days=30)).isoformat()
            try:
                df = dm.get_stock_data(symbol, start_date=start, end_date=str(as_of_date), with_indicators=False)
            except Exception:
                return None
            if df is None or getattr(df, "empty", True):
                return None
            try:
                if "close" in df.columns:
                    v = df["close"].iloc[-1]
                    p = float(v)
                    return p if p > 0 else None
            except Exception:
                return None
            return None

        for sym in holding_symbols:
            p = try_last_close(str(sym))
            if p is None:
                missing_price.append(str(sym))
            else:
                prices[str(sym)] = float(p)

        if missing_price:
            out["status"] = "no_data"
            out["reasons"].append("missing_local_prices")
            out["evidence"]["missing_price_symbols"] = missing_price[:50]
            out["cash"] = float(pt.cash)
            out["positions"] = dict(positions)
            return out

        cash = float(pt.cash)
        holdings_value = 0.0
        for sym, row in positions.items():
            try:
                sh = float((row or {}).get("shares") or 0.0)
            except Exception:
                sh = 0.0
            px = float(prices.get(sym) or 0.0)
            if sh > 0 and px > 0:
                holdings_value += sh * px

        current_value = cash + float(holdings_value)

        # day_start policy (A): first snapshot generated for the day fixes it.
        day_start = current_value
        intraday_peak = current_value
        existing = _json_load(self.paths.snapshot_history_path(as_of_date=str(as_of_date)))
        if isinstance(existing, dict) and existing.get("as_of_date") == str(as_of_date):
            try:
                day_start = float(existing.get("day_start_portfolio_value") or day_start)
            except Exception:
                day_start = current_value
            try:
                prev_intraday = float(
                    existing.get("intraday_peak_portfolio_value")
                    or existing.get("current_portfolio_value")
                    or intraday_peak
                )
            except Exception:
                prev_intraday = intraday_peak
            intraday_peak = max(float(prev_intraday), float(current_value))

        # peak policy (A): all-time peak-to-current, derived from last snapshot.
        peak = current_value
        last = _json_load(self.paths.snapshot_last_path)
        if isinstance(last, dict):
            try:
                prev_peak = float(last.get("peak_portfolio_value") or 0.0)
            except Exception:
                prev_peak = 0.0
            peak = max(prev_peak, current_value)

        out["status"] = "ok"
        out["cash"] = float(cash)
        out["positions"] = dict(positions)
        out["current_portfolio_value"] = float(current_value)
        out["day_start_portfolio_value"] = float(day_start)
        out["peak_portfolio_value"] = float(peak)
        out["intraday_peak_portfolio_value"] = float(intraday_peak)
        out["evidence"]["prices_used"] = dict(prices)
        out["evidence"]["holding_symbols"] = list(holding_symbols)
        return out


__all__ = ["AccountSnapshotService", "AccountSnapshotPaths"]
