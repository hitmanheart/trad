"""
文件路径：zservices/trading/held_action_replay_sandbox_service.py
文件名：held_action_replay_sandbox_service.py
文件职责：
- 编排“隔离 replay -> 隔离 paper -> 隔离账户快照 -> 第二轮 replay -> held evidence”的最小研究闭环；
- 所有产物只落在隔离 sandbox 目录，禁止污染正式 `runtime_data/accounting/*` 和 `reports/trader_plans/*`；
- 为 held_action_score 补研究样本，不直接改变正式持仓裁决。
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from zservices.preflight.held_action_formal_candidate_evidence_service import (
    generate_held_action_formal_candidate_evidence,
)
from zservices.trading.max_position_size_offline_compare_service import build_research_account_snapshots
from zservices.trading.production_aligned_replay_service import (
    _load_trading_days,
    generate_production_aligned_replay_report,
)
from zservices.trading.trading_plan_offline_evaluation_service import (
    generate_paper_trading_last_report,
)

DEFAULT_RUNTIME_INPUT_ROOT = Path("runtime_data")
DEFAULT_SANDBOX_ROOT = DEFAULT_RUNTIME_INPUT_ROOT / "held_action_replay_sandboxes"
DEFAULT_TRADER_TYPES = ["default", "stable", "trend", "opportunistic", "explorer"]
SUPPORTED_ROUND1_REPLAY_MODES = {
    "rebuild_all_with_current_incumbents",
    "historical_artifacts_only",
}

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_dict(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _dict_rows(value: object) -> JsonRows:
    return [_safe_dict(row) for row in _safe_list(value) if isinstance(row, Mapping)]


def _is_path_equal_or_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_held_action_replay_sandbox_root(sandbox_root: Path) -> None:
    resolved = sandbox_root.resolve()
    protected_roots = {
        "formal_trading_plan_root": Path("reports/trader_plans").resolve(),
        "formal_accounting_root": Path("runtime_data/accounting").resolve(),
    }
    for name, root in protected_roots.items():
        if _is_path_equal_or_under(resolved, root):
            raise ValueError(
                "held_action_replay_sandbox_root_points_to_formal_root:"
                f"{name}:{resolved.as_posix()}"
            )


def _normalize_trader_types(trader_types: list[str] | None) -> list[str]:
    rows = [str(item).strip() for item in (trader_types or DEFAULT_TRADER_TYPES) if str(item).strip()]
    out: list[str] = []
    seen: set[str] = set()
    for item in rows:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out or list(DEFAULT_TRADER_TYPES)


def _normalize_trace_id(trace_id: str | None) -> str:
    text = str(trace_id or "").strip()
    if not text:
        text = f"held_action_replay_{uuid.uuid4().hex[:12]}"
    safe = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in text)
    return safe[:64] or f"held_action_replay_{uuid.uuid4().hex[:12]}"


def _normalize_paper_trader_type(*, paper_trader_type: str | None, trader_types: list[str]) -> str:
    trader = str(paper_trader_type or "").strip().lower()
    if not trader:
        raise ValueError("paper_trader_type_required_for_held_action_replay")
    if trader == "default":
        raise ValueError("paper_trader_type_default_not_allowed_for_held_action_replay")
    allowed = {str(item).strip().lower() for item in trader_types if str(item).strip()}
    if trader not in allowed:
        raise ValueError(
            f"paper_trader_type_not_in_trader_types:{trader}:allowed={sorted(allowed)}"
        )
    return trader


def _normalize_round1_replay_mode(round1_replay_mode: str | None) -> str:
    mode = str(round1_replay_mode or "rebuild_all_with_current_incumbents").strip().lower()
    if mode not in SUPPORTED_ROUND1_REPLAY_MODES:
        raise ValueError(
            "unsupported_round1_replay_mode:"
            f"{mode}:allowed={sorted(SUPPORTED_ROUND1_REPLAY_MODES)}"
        )
    return mode


def _build_paper_diagnostics_summary(paper_payload: Mapping[str, object]) -> JsonDict:
    inputs = _safe_dict(paper_payload.get("inputs"))
    result = _safe_dict(paper_payload.get("result"))
    execution = _safe_dict(result.get("execution_diagnostics"))
    portfolio_history = _dict_rows(result.get("portfolio_history"))
    trade_history = _dict_rows(result.get("trade_history"))
    order_history = _dict_rows(result.get("order_history"))
    signals_window = _safe_dict(execution.get("signals_window"))
    signals_last_day = _safe_dict(execution.get("signals_last_day"))
    cash_utilization = _safe_dict(execution.get("cash_utilization"))
    plan_coverage = _safe_dict(execution.get("plan_coverage"))
    portfolio_positions_nonzero_days = 0
    for row in portfolio_history:
        if not isinstance(row, dict):
            continue
        positions = _safe_dict(row.get("positions"))
        if any(_safe_float(qty, 0.0) > 0.0 for qty in positions.values()):
            portfolio_positions_nonzero_days += 1
    hints = _safe_list(execution.get("hints"))
    root_cause_tags: list[str] = []
    if int(len(trade_history)) == 0:
        root_cause_tags.append("trade_history_empty")
    if portfolio_positions_nonzero_days == 0:
        root_cause_tags.append("portfolio_never_held")
    valid_decision_days = _optional_int(signals_window.get("days_with_valid_decision"))
    if (
        _safe_int(signals_window.get("days_with_any_signal")) <= 1
        and valid_decision_days is not None
        and valid_decision_days <= 1
        and (int(len(trade_history)) == 0 or portfolio_positions_nonzero_days == 0)
    ):
        root_cause_tags.append("signals_concentrated_or_sparse")
    if int(order_history and len(order_history) or 0) == 0 and _safe_int(signals_last_day.get("nonzero_count")) > 0:
        root_cause_tags.append("last_day_signals_not_filled_within_window")
    if _safe_float(cash_utilization.get("avg_cash_ratio"), 0.0) >= 0.99:
        root_cause_tags.append("cash_almost_unused")
    return {
        "status": str(paper_payload.get("status") or ""),
        "window_end": str(paper_payload.get("window_end") or ""),
        "plan_root": str(inputs.get("plan_root") or ""),
        "plan_days_available": _safe_int(inputs.get("plan_days_available")),
        "calendar_days_available": _safe_int(inputs.get("calendar_days_available")),
        "portfolio_days": int(len(portfolio_history)),
        "portfolio_nonzero_position_days": int(portfolio_positions_nonzero_days),
        "trade_count": int(len(trade_history)),
        "order_count": int(len(order_history)),
        "signals_days_total": _safe_int(signals_window.get("days_total")),
        "signals_days_with_any_signal": _safe_int(signals_window.get("days_with_any_signal")),
        "signals_days_with_valid_decision": valid_decision_days,
        "signals_last_day_nonzero_count": _safe_int(signals_last_day.get("nonzero_count")),
        "avg_cash_ratio": _safe_float(cash_utilization.get("avg_cash_ratio"), 0.0),
        "avg_invested_ratio": _safe_float(cash_utilization.get("avg_invested_ratio"), 0.0),
        "plan_window_start": str(plan_coverage.get("window_start") or ""),
        "plan_window_end": str(plan_coverage.get("window_end") or ""),
        "hints": [str(item) for item in hints[:5]],
        "root_cause_tags": root_cause_tags,
        "headline": (
            f"paper窗口 {str(plan_coverage.get('window_start') or '')}→"
            f"{str(plan_coverage.get('window_end') or str(paper_payload.get('window_end') or ''))}，"
            f"非hold活跃日 {_safe_int(signals_window.get('days_with_any_signal'))}/"
            f"{_safe_int(signals_window.get('days_total'))}，"
            f"成交 {int(len(trade_history))} 笔，"
            f"持仓非空日 {int(portfolio_positions_nonzero_days)} 天"
        ),
        "facts_only": True,
    }


def _safe_float(value: object, default: float = 0.0) -> float:
    try:
        if value in {None, ""}:
            return float(default)
        if not isinstance(value, str | bytes | bytearray | int | float):
            return float(default)
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _safe_int(value: object, default: int = 0) -> int:
    try:
        if value in {None, ""}:
            return int(default)
        if not isinstance(value, str | bytes | bytearray | int | float):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _optional_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        if not isinstance(value, str | bytes | bytearray | int | float):
            return None
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _list_formal_named_seats() -> list[str]:
    try:
        from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

        return [str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES if str(item)]
    except (ImportError, OSError, TypeError, ValueError, AttributeError):
        return []


def _build_formal_named_seat_cash_map(*, total_cash: float) -> tuple[dict[str, float], JsonDict]:
    formal_seats = _list_formal_named_seats()
    if not formal_seats:
        raise RuntimeError("formal_named_seats_missing_for_held_action_replay")

    normalized_cash = float(max(0.0, float(total_cash)))
    if normalized_cash <= 0.0:
        return (
            {seat_id: 0.0 for seat_id in formal_seats},
            {
                "source": "held_action_replay_named_seat_cash_seed",
                "mode": "zero_cash_named_seats_v1",
                "trader_types": list(formal_seats),
                "seed_total_cash": 0.0,
            },
        )

    from zservices.accounting.account_snapshot_service import _build_reset_formal_seat_cash_seed

    seat_cash_by_id, evidence = _build_reset_formal_seat_cash_seed(total_value=normalized_cash)

    if seat_cash_by_id:
        normalized = {
            seat_id: float(max(0.0, _safe_float((seat_cash_by_id or {}).get(seat_id), 0.0)))
            for seat_id in formal_seats
        }
        evidence_out = dict(evidence or {})
        evidence_out["source"] = "held_action_replay_named_seat_cash_seed"
        evidence_out["upstream_source"] = str((evidence or {}).get("source") or "")
        evidence_out["seed_total_cash"] = float(normalized_cash)
        return normalized, evidence_out

    raise RuntimeError("formal_named_seat_cash_seed_missing_for_held_action_replay")


def _resolve_snapshot_owner_trader(*, owner_trader: str, formal_seats: set[str]) -> tuple[str, str]:
    owner = str(owner_trader or "").strip()
    if not owner:
        raise ValueError("held_action_replay_owner_trader_missing")
    if owner == "default":
        raise ValueError("held_action_replay_owner_trader_default_not_allowed")
    if owner in formal_seats:
        return owner, "named_seat_owner"
    raise ValueError(f"held_action_replay_owner_trader_not_formal_named_seat:{owner}")


def _build_remaining_purchase_lots_by_date(
    *,
    order_history: Sequence[Mapping[str, object]],
    owner_trader: str,
) -> dict[str, dict[str, JsonRows]]:
    lots_by_symbol: defaultdict[str, JsonRows] = defaultdict(list)
    lots_by_date: dict[str, dict[str, JsonRows]] = {}
    rows = sorted(
        [row for row in order_history if isinstance(row, dict)],
        key=lambda row: (
            str(row.get("engine_trading_date") or ""),
            str(row.get("timestamp") or ""),
            str(row.get("order_id") or ""),
        ),
    )
    for row in rows:
        side = str(row.get("side") or "").strip().lower()
        symbol = str(row.get("asset_id") or row.get("symbol") or "").strip()
        trade_date = str(row.get("engine_trading_date") or "").strip()
        qty = float(max(0.0, _safe_float(row.get("executed_quantity"), _safe_float(row.get("quantity"), 0.0))))
        price = float(max(0.0, _safe_float(row.get("executed_price"), _safe_float(row.get("limit_price"), 0.0))))
        if not symbol or not trade_date or side not in {"buy", "sell"} or qty <= 0.0:
            continue
        if side == "buy":
            lots_by_symbol[str(symbol)].append(
                {
                    "buy_date": str(trade_date),
                    "quantity": float(qty),
                    "cost_price": float(price),
                    "owner_trader": str(owner_trader),
                    "seat_id": str(owner_trader),
                }
            )
        else:
            remaining = float(qty)
            lots = lots_by_symbol.get(str(symbol)) or []
            idx = 0
            while remaining > 1e-9 and idx < len(lots):
                lot = lots[idx]
                lot_qty = float(max(0.0, _safe_float(lot.get("quantity"), 0.0)))
                if lot_qty <= 1e-9:
                    idx += 1
                    continue
                consumed = min(float(remaining), float(lot_qty))
                lot["quantity"] = float(max(0.0, lot_qty - consumed))
                remaining -= float(consumed)
                if float(max(0.0, _safe_float(lot.get("quantity"), 0.0))) <= 1e-9:
                    idx += 1
            lots_by_symbol[str(symbol)] = [
                dict(lot)
                for lot in lots
                if float(max(0.0, _safe_float(lot.get("quantity"), 0.0))) > 1e-9
            ]
        lots_by_date[str(trade_date)] = {
            str(sym): [dict(lot) for lot in lots]
            for sym, lots in lots_by_symbol.items()
            if lots
        }
    return lots_by_date


def build_isolated_account_snapshots_from_portfolio_history(
    *,
    portfolio_history: Sequence[Mapping[str, object]],
    order_history: Sequence[Mapping[str, object]] | None = None,
    snapshot_root: Path,
    trace_id: str,
    paper_payload_path: str,
    owner_trader: str,
    cash_allocation_mode: str = "single_named_owner_full_cash_v1",
) -> JsonDict:
    snapshot_root.mkdir(parents=True, exist_ok=True)
    written = 0
    latest_path: Path | None = None
    peak_value = 0.0
    dates: list[str] = []
    purchase_lots_by_date = _build_remaining_purchase_lots_by_date(
        order_history=list(order_history or []),
        owner_trader=str(owner_trader),
    )
    for row in portfolio_history or []:
        if not isinstance(row, dict):
            continue
        as_of_date = str(row.get("date") or "").strip()
        if not as_of_date:
            continue
        try:
            portfolio_value = float(row.get("portfolio_value") or 0.0)
            cash = float(row.get("cash") or 0.0)
        except (TypeError, ValueError):
            continue
        peak_value = max(float(peak_value), float(portfolio_value))
        formal_seat_cash_by_id, seat_seed_evidence = _build_formal_named_seat_cash_map(total_cash=float(cash))
        formal_seats = set(formal_seat_cash_by_id.keys())
        resolved_owner_trader, owner_mode = _resolve_snapshot_owner_trader(
            owner_trader=str(owner_trader),
            formal_seats=formal_seats,
        )
        if cash_allocation_mode == "formal_named_seed_from_cash_v1":
            seat_cash_by_id = dict(formal_seat_cash_by_id)
            seat_cash_mode = "formal_named_seed_from_cash_v1"
        elif cash_allocation_mode == "single_named_owner_full_cash_v1":
            seat_cash_by_id = {seat_id: 0.0 for seat_id in formal_seats}
            seat_cash_by_id[str(resolved_owner_trader)] = float(max(0.0, cash))
            seat_cash_mode = "single_named_owner_full_cash_v1"
        else:
            raise ValueError(f"held_action_replay_cash_allocation_mode_invalid:{cash_allocation_mode}")
        seat_reserved_cash_by_id = {seat_id: 0.0 for seat_id in seat_cash_by_id}
        seat_deployable_cash_by_id = {seat_id: float(value) for seat_id, value in seat_cash_by_id.items()}
        positions_raw = _safe_dict(row.get("positions"))
        positions: JsonDict = {}
        for symbol, qty in positions_raw.items():
            symbol_text = str(symbol or "").strip()
            if not symbol_text:
                continue
            shares = _safe_float(qty, 0.0)
            if shares <= 0.0:
                continue
            purchase_lots = [
                dict(lot)
                for lot in ((purchase_lots_by_date.get(as_of_date) or {}).get(symbol_text) or [])
                if float(max(0.0, _safe_float((lot or {}).get("quantity"), 0.0))) > 1e-9
            ]
            if purchase_lots:
                shares = float(
                    sum(float(max(0.0, _safe_float((lot or {}).get("quantity"), 0.0))) for lot in purchase_lots)
                )
            avg_cost = 0.0
            if purchase_lots:
                total_qty = float(
                    sum(float(max(0.0, _safe_float((lot or {}).get("quantity"), 0.0))) for lot in purchase_lots)
                )
                total_cost = float(
                    sum(
                        float(max(0.0, _safe_float((lot or {}).get("quantity"), 0.0)))
                        * float(max(0.0, _safe_float((lot or {}).get("cost_price"), 0.0)))
                        for lot in purchase_lots
                    )
                )
                avg_cost = float(total_cost / total_qty) if total_qty > 0.0 else 0.0
            sellable_shares = float(
                sum(
                    float(max(0.0, _safe_float((lot or {}).get("quantity"), 0.0)))
                    for lot in purchase_lots
                    if str((lot or {}).get("buy_date") or "").strip() < as_of_date
                )
            )
            locked_shares_today = float(max(0.0, shares - sellable_shares))
            if not purchase_lots:
                sellable_shares = float(shares)
            positions[symbol_text] = {
                "shares": float(shares),
                "cost_price": float(avg_cost),
                "seat_holdings": [
                    {
                        "owner_trader": str(resolved_owner_trader),
                        "seat_id": str(resolved_owner_trader),
                        "shares_total": float(shares),
                        "sellable_shares": float(max(0.0, min(shares, sellable_shares))),
                        "locked_shares_today": float(max(0.0, locked_shares_today)),
                        "avg_cost": float(avg_cost),
                        "purchase_lots": list(purchase_lots),
                    }
                ],
            }
        seats: dict[str, JsonDict] = {
            seat_id: {"cash": float(value), "positions": {}}
            for seat_id, value in seat_cash_by_id.items()
        }
        payload: JsonDict = {
            "as_of_date": as_of_date,
            "timezone": "Asia/Shanghai",
            "status": "ok",
            "positions_schema_version": "account_positions_v1",
            "cash": float(cash),
            "positions": positions,
            "seats": seats,
            "seat_cash_by_id": dict(seat_cash_by_id),
            "seat_reserved_cash_by_id": dict(seat_reserved_cash_by_id),
            "seat_deployable_cash_by_id": dict(seat_deployable_cash_by_id),
            "current_portfolio_value": float(portfolio_value),
            "peak_portfolio_value": float(peak_value),
            "day_start_portfolio_value": float(portfolio_value),
            "intraday_peak_portfolio_value": float(portfolio_value),
            "evidence": {
                "source": "held_action_replay_sandbox.paper_trading",
                "trace_id": str(trace_id),
                "paper_payload_path": str(paper_payload_path),
                "snapshot_owner_mode": str(owner_mode),
                "seat_cash_mode": str(seat_cash_mode),
                "formal_named_seat_cash_seed": dict(seat_seed_evidence or {}),
            },
        }
        for pos_symbol, raw_position in positions.items():
            pos = _safe_dict(raw_position)
            raw_holdings = pos.get("seat_holdings")
            holdings = raw_holdings if isinstance(raw_holdings, list) else []
            for raw_holding in holdings:
                holding = _safe_dict(raw_holding)
                seat_id = str(holding.get("seat_id") or resolved_owner_trader)
                seat = seats.setdefault(seat_id, {"cash": 0.0, "positions": {}})
                seat_positions = _safe_dict(seat.get("positions"))
                seat_positions[pos_symbol] = dict(holding)
                seat["positions"] = seat_positions
        latest_path = snapshot_root / f"{as_of_date}_account_snapshot.json"
        _safe_write_json(latest_path, payload)
        written += 1
        dates.append(as_of_date)

    last_payload = {
        "generated_at": _utc_now_iso(),
        "trace_id": str(trace_id),
        "status": "ok" if written else "no_portfolio_history",
        "snapshot_count": int(written),
        "snapshot_dates": list(dates[-20:]),
        "snapshot_root": snapshot_root.as_posix(),
        "paper_payload_path": str(paper_payload_path),
        "owner_trader": str(owner_trader),
    }
    _safe_write_json(snapshot_root.parent / "account_snapshot_build_last.json", last_payload)
    if latest_path is not None and latest_path.exists():
        snapshot_last = json.loads(latest_path.read_text(encoding="utf-8"))
        _safe_write_json(snapshot_root.parent / "account_snapshot_last.json", snapshot_last)

    return {
        "status": "ok" if written else "no_portfolio_history",
        "snapshot_count": int(written),
        "snapshot_root": snapshot_root.as_posix(),
        "latest_snapshot_path": latest_path.as_posix() if latest_path is not None else "",
        "facts_only": True,
    }


def run_held_action_replay_sandbox(
    *,
    start_date: str,
    end_date: str,
    plan_root: str = "reports/trader_plans",
    round1_replay_mode: str = "rebuild_all_with_current_incumbents",
    snapshot_root: str = "runtime_data/stock_selection_history",
    runtime_input_root: str = str(DEFAULT_RUNTIME_INPUT_ROOT),
    sandbox_root_base: str = str(DEFAULT_SANDBOX_ROOT),
    trader_types: list[str] | None = None,
    max_dates_per_root: int = 120,
    paper_horizon: int = 120,
    example_limit: int = 20,
    paper_trader_type: str = "",
    enable_opportunistic_research_candidate_a: bool = False,
    trace_id: str | None = None,
) -> JsonDict:
    normalized_trace_id = _normalize_trace_id(trace_id)
    trader_types_resolved = _normalize_trader_types(trader_types)
    round1_replay_mode_resolved = _normalize_round1_replay_mode(round1_replay_mode)
    round1_alignment_mode = (
        "formal-current"
        if round1_replay_mode_resolved == "rebuild_all_with_current_incumbents"
        else "historical-baseline"
    )
    runtime_input_root_path = Path(runtime_input_root)
    sandbox_root = Path(sandbox_root_base) / normalized_trace_id
    _validate_held_action_replay_sandbox_root(sandbox_root)
    paper_trader_type_resolved = _normalize_paper_trader_type(
        paper_trader_type=paper_trader_type,
        trader_types=trader_types_resolved,
    )
    sandbox_root.mkdir(parents=True, exist_ok=True)

    round1_dir = sandbox_root / "round1"
    round2_dir = sandbox_root / "round2"
    paper_dir = sandbox_root / "paper"
    snapshots_dir = sandbox_root / "accounting" / "account_snapshot_history"
    round1_account_snapshot_root = ""
    round1_research_account: JsonDict = {}
    if round1_alignment_mode == "formal-current":
        round1_days = _load_trading_days(start_date=str(start_date), end_date=str(end_date))
        if not round1_days:
            raise RuntimeError("held_action_replay_round1_trading_days_missing")
        round1_research_account = build_research_account_snapshots(
            days=list(round1_days),
            initial_cash=200000.0,
            fp_sha12=f"held_round1_{normalized_trace_id[:24]}",
            base_dir=round1_dir / "research_accounts",
        )
        round1_account_snapshot_root = str(round1_research_account.get("account_snapshot_root") or "")
        if not round1_account_snapshot_root:
            raise RuntimeError("held_action_replay_round1_account_snapshot_root_missing")

    round1 = generate_production_aligned_replay_report(
        start_date=str(start_date),
        end_date=str(end_date),
        trader_types=list(trader_types_resolved),
        replay_mode=str(round1_replay_mode_resolved),
        alignment_mode=str(round1_alignment_mode),
        window_sampling="latest_only",
        plan_root=str(plan_root),
        snapshot_root=str(snapshot_root),
        account_snapshot_root=round1_account_snapshot_root or None,
        generated_plan_root_base=str(round1_dir / "generated_plans"),
        prepare_only=True,
        write_reports=False,
        write_last=False,
        write_history=False,
        runtime_channel=f"held_action_replay_{normalized_trace_id[:24]}_r1",
        trace_id=f"{normalized_trace_id}__round1",
    )

    round1_results = _safe_dict(round1.get("results"))
    round1_plan_root = Path(str(round1_results.get("effective_plan_root") or "")).resolve()
    paper_payload = generate_paper_trading_last_report(
        plan_root=str(round1_plan_root),
        trader_type=str(paper_trader_type_resolved),
        window_end=str(end_date),
        horizon=int(paper_horizon),
        apply_epoch_reset=False,
        write=False,
    )
    paper_payload_path = paper_dir / "paper_trading_last.json"
    _safe_write_json(paper_payload_path, paper_payload)

    paper_history_path = paper_dir / f"{str(end_date)}_{normalized_trace_id}_paper_trading.json"
    _safe_write_json(paper_history_path, paper_payload)

    paper_result = _safe_dict(paper_payload.get("result"))
    portfolio_history = _dict_rows(paper_result.get("portfolio_history"))
    order_history = _dict_rows(paper_result.get("order_history"))
    snapshots = build_isolated_account_snapshots_from_portfolio_history(
        portfolio_history=portfolio_history,
        order_history=order_history,
        snapshot_root=snapshots_dir,
        trace_id=normalized_trace_id,
        paper_payload_path=paper_payload_path.as_posix(),
        owner_trader=str(paper_trader_type_resolved),
    )

    round2 = generate_production_aligned_replay_report(
        start_date=str(start_date),
        end_date=str(end_date),
        trader_types=list(trader_types_resolved),
        replay_mode="rebuild_all_with_current_incumbents",
        alignment_mode="formal-current",
        window_sampling="latest_only",
        plan_root=str(plan_root),
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(snapshots_dir),
        generated_plan_root_base=str(round2_dir / "generated_plans"),
        prepare_only=True,
        write_reports=False,
        write_last=False,
        write_history=False,
        runtime_channel=f"held_action_replay_{normalized_trace_id[:24]}_r2",
        trace_id=f"{normalized_trace_id}__round2",
        research_experiment_flags={
            "opportunistic_research_candidate_a": bool(enable_opportunistic_research_candidate_a),
        },
    )
    round2_results = _safe_dict(round2.get("results"))
    round2_plan_root = Path(str(round2_results.get("effective_plan_root") or "")).resolve()

    evidence_output_root = round2_dir / "evidence"
    evidence = generate_held_action_formal_candidate_evidence(
        input_root=runtime_input_root_path,
        output_root=evidence_output_root,
        reports_roots=[round2_plan_root],
        reports_root_contexts={
            round2_plan_root.as_posix(): {
                "source_lane": "replay",
                "trace_id": normalized_trace_id,
                "effective_plan_root": round2_plan_root.as_posix(),
            }
        },
        max_dates_per_root=int(max_dates_per_root),
        write=True,
        example_limit=int(example_limit),
    )
    evidence_artifacts = _safe_dict(evidence.get("artifacts"))
    paper_summary = _build_paper_diagnostics_summary(paper_payload)

    payload: JsonDict = {
        "schema_version": "held_action_replay_sandbox_v0",
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "trace_id": normalized_trace_id,
        "source_lane": "replay",
        "inputs": {
            "start_date": str(start_date),
            "end_date": str(end_date),
            "trader_types": list(trader_types_resolved),
            "plan_root": str(plan_root),
            "round1_replay_mode": str(round1_replay_mode_resolved),
            "round1_account_snapshot_root": round1_account_snapshot_root,
            "snapshot_root": str(snapshot_root),
            "runtime_input_root": runtime_input_root_path.as_posix(),
            "paper_horizon": int(paper_horizon),
            "max_dates_per_root": int(max_dates_per_root),
            "paper_trader_type": str(paper_trader_type_resolved),
            "round2_research_experiment_flags": {
                "opportunistic_research_candidate_a": bool(enable_opportunistic_research_candidate_a),
            },
        },
        "artifacts": {
            "sandbox_root": sandbox_root.as_posix(),
            "round1_plan_root": round1_plan_root.as_posix(),
            "paper_payload_path": paper_payload_path.as_posix(),
            "paper_history_path": paper_history_path.as_posix(),
            "account_snapshot_root": snapshots_dir.as_posix(),
            "round1_research_account_snapshot_root": round1_account_snapshot_root,
            "round2_plan_root": round2_plan_root.as_posix(),
            "evidence_last_path": str(evidence_artifacts.get("last_path") or ""),
        },
        "round1": round1,
        "round1_research_account": dict(round1_research_account),
        "paper_trading": {
            **paper_summary,
            "paper_trader_type": str(paper_trader_type_resolved),
        },
        "snapshots": snapshots,
        "round2": round2,
        "evidence": evidence,
    }

    _safe_write_json(sandbox_root / "held_action_replay_sandbox_last.json", payload)
    return payload


__all__ = [
    "DEFAULT_RUNTIME_INPUT_ROOT",
    "DEFAULT_SANDBOX_ROOT",
    "DEFAULT_TRADER_TYPES",
    "build_isolated_account_snapshots_from_portfolio_history",
    "run_held_action_replay_sandbox",
]
