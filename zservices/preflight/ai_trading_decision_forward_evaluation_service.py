"""
文件路径：zservices/preflight/ai_trading_decision_forward_evaluation_service.py
文件名：ai_trading_decision_forward_evaluation_service.py
文件职责：只读构建 AI 组合决策 F/A 账户结果与 R RAW 动作归因同窗前瞻评价读模型。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.preflight.ai_trading_decision_exchange_service import (
    AI_TEST_ROOT,
    DEFAULT_RESEARCH_ROOT,
)
from zservices.preflight.ai_trading_decision_forward_evaluation_quality import (
    _portfolio_sources_by_symbol,
    _validated_decision_quality_facts,
)
from zservices.preflight.ai_trading_decision_selection_contract import (
    validate_ai_execution_selection_open_timing,
    validate_ai_execution_selection_revision_commit,
)
from zservices.trading.formal_daily_execution_service import _validate_formal_orders
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_SEMANTICS,
    _build_execution_input_identity,
    _normalise_execution_market_snapshot,
    interpret_execution_input_identity,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    _digest_payload,
    _seed_account_state,
    _seed_state_digest,
    load_unified_a_execution_receipt,
    validate_rolling_research_account_snapshot_provenance,
)
from zservices.trading.trade_gate_offline_compare_service import compute_basic_metrics
from zservices.trading.trading_plan_offline_evaluation_service import avg_nav

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _ForwardEvaluationUnavailable(ValueError):
    """表示评价证据不可用或不可比较，但不代表交易链失败。"""


FORWARD_EVALUATION_SCHEMA_VERSION = "ai_trading_decision_forward_evaluation_v1"
DEFAULT_FORMAL_ACCOUNT_ROOT = Path("runtime_data/accounting")
_TRADERS = tuple(str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_LANES = ("F", "R", "A")
_SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
_PREREGISTERED_LIMITS: dict[str, tuple[float, float, float, float]] = {
    "stable": (0.004822, 0.011226, 0.032690, 0.041180),
    "trend": (0.005115, 0.037826, 0.129441, 0.140272),
    "opportunistic": (0.004981, 0.028529, 0.096893, 0.111518),
    "explorer": (0.004537, 0.010000, 0.015178, 0.026357),
}


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _finite_float(value: object) -> float | None:
    try:
        number = float(value) if isinstance(value, (str, int, float)) else None
    except (TypeError, ValueError):
        return None
    return number if number is not None and math.isfinite(number) else None


def _finite_float_list(value: object) -> list[float]:
    result: list[float] = []
    for item in _list_or_empty(value):
        number = _finite_float(item)
        if number is not None:
            result.append(number)
    return result


def _is_fallback_plan_path(value: object) -> bool:
    """识别 A 账户成交是否引用了不可执行的 fallback 计划目录。"""

    normalized = str(value or "").strip().replace("\\", "/").lower()
    return "/plans/a/fallback/" in f"/{normalized.lstrip('/')}"


def _read_json(path: Path) -> JsonDict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None
    return dict(payload) if isinstance(payload, dict) else None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _content_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _plan_root_digest(plan_root: Path) -> str:
    files = sorted(path for path in plan_root.glob("trading_plan_*.json") if path.is_file())
    required = {f"trading_plan_{trader}.json" for trader in _TRADERS}
    observed = {path.name for path in files}
    missing = sorted(required - observed)
    if missing:
        raise ValueError(f"ai_forward_evaluation_plan_files_missing:{','.join(missing)}")
    return _content_digest({path.name: _file_digest(path) for path in files})


def _execution_order_signature(path: Path) -> tuple[tuple[str, str, str, float], ...]:
    payload = _read_json(path)
    if payload is None:
        raise ValueError(f"ai_forward_evaluation_plan_invalid:{path.as_posix()}")
    trading_plan = payload.get("trading_plan")
    if not isinstance(trading_plan, Mapping):
        raise ValueError(f"ai_forward_evaluation_trading_plan_invalid:{path.as_posix()}")
    orders = trading_plan.get("orders")
    if not isinstance(orders, list):
        raise ValueError(f"ai_forward_evaluation_orders_invalid:{path.as_posix()}")
    signature: list[tuple[str, str, str, float]] = []
    for raw in orders:
        if not isinstance(raw, Mapping):
            continue
        symbol = str(raw.get("symbol") or raw.get("asset_id") or "").strip()
        side = str(raw.get("action") or raw.get("action_type") or raw.get("side") or "").strip().lower()
        seat_id = str(raw.get("seat_id") or raw.get("owner_trader") or "").strip()
        quantity = _finite_float(raw.get("quantity"))
        if symbol and side in {"buy", "sell"} and seat_id and quantity is not None and quantity > 0.0:
            signature.append((symbol, side, seat_id, quantity))
    return tuple(signature)


def _account_order_signature(path: Path) -> tuple[tuple[str, str, float], ...]:
    """Normalize the unified account orders without inventing seat ownership."""
    payload = _read_json(path)
    if payload is None:
        raise ValueError(f"ai_forward_evaluation_plan_invalid:{path.as_posix()}")
    trading_plan = _dict_or_empty(payload.get("trading_plan"))
    orders = trading_plan.get("orders")
    if not isinstance(orders, list):
        raise ValueError(f"ai_forward_evaluation_orders_invalid:{path.as_posix()}")
    signature: list[tuple[str, str, float]] = []
    for raw in orders:
        order = _dict_or_empty(raw)
        symbol = str(order.get("symbol") or order.get("asset_id") or "").strip()
        side = str(
            order.get("action") or order.get("action_type") or order.get("side") or ""
        ).strip().lower()
        quantity = _finite_float(order.get("quantity"))
        if symbol and side in {"buy", "sell"} and quantity is not None and quantity > 0.0:
            signature.append((symbol, side, quantity))
    return tuple(sorted(signature))


def _discovery_symbols_by_trader(outbox: Mapping[str, object]) -> dict[str, set[str]]:
    compact = _dict_or_empty(outbox.get("compact_request"))
    model_input = _dict_or_empty(compact.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    result: dict[str, set[str]] = {trader: set() for trader in _TRADERS}
    for trader in _TRADERS:
        trader_input = _dict_or_empty(traders.get(trader))
        result[trader] = {
            str(_dict_or_empty(row).get("symbol") or "").strip() for row in _list_or_empty(trader_input.get("discovery_candidates")) if str(_dict_or_empty(row).get("symbol") or "").strip()
        }
    return result


def _evaluation_identity(outbox: Mapping[str, object]) -> JsonDict:
    policy = _dict_or_empty(outbox.get("policy"))
    bundle = _dict_or_empty(outbox.get("bundle"))
    identity: JsonDict = {
        "policy_version": str(policy.get("policy_version") or ""),
        "policy_sha256": str(outbox.get("policy_sha256") or ""),
        "transport": str(policy.get("transport") or ""),
        "provider": str(policy.get("provider") or ""),
        "model": str(policy.get("model") or ""),
        "reasoning_effort": str(policy.get("reasoning_effort") or ""),
        "bundle_sha256": str(bundle.get("bundle_sha256") or ""),
    }
    if any(not str(value) for value in identity.values()):
        raise ValueError("ai_forward_evaluation_identity_incomplete")
    return identity


def _research_evidence_attribution(manifest: Mapping[str, object]) -> JsonDict:
    """Project already-validated evidence provenance into the read-only evaluation."""

    evidence = _dict_or_empty(manifest.get("research_evidence"))
    runner = _dict_or_empty(manifest.get("runner_identity"))
    count = _finite_float(evidence.get("external_evidence_count"))
    event_count = _finite_float(runner.get("tool_event_count"))
    call_count = _finite_float(runner.get("tool_call_count"))
    completed_count = _finite_float(runner.get("tool_completed_count"))
    failed_count = _finite_float(runner.get("tool_failed_count"))
    incomplete_count = _finite_float(runner.get("tool_incomplete_count"))
    attribution: JsonDict = {
        "status": str(evidence.get("status") or "").strip() or "unknown",
        "external_evidence_count": int(count) if count is not None else None,
        "tool_activity_status": str(runner.get("tool_activity_status") or "").strip() or None,
        "tool_event_count": int(event_count) if event_count is not None else None,
        "tool_call_count": int(call_count) if call_count is not None else None,
        "tool_completed_count": int(completed_count) if completed_count is not None else None,
        "tool_failed_count": int(failed_count) if failed_count is not None else None,
        "tool_incomplete_count": int(incomplete_count) if incomplete_count is not None else None,
    }
    # Preserve legacy manifest shape so read-only projection cannot change sealed evidence.
    for key in ("capture_time", "capture_time_scope", "exact_tool_capture_time"):
        if key in evidence:
            attribution[key] = str(evidence[key] or "").strip() or None
    return attribution


def _fallback_without_request_identity() -> JsonDict:
    """Stable non-AI identity for a sealed fallback with no request artifact."""
    return {
        "policy_version": None,
        "policy_sha256": None,
        "transport": None,
        "provider": None,
        "model": None,
        "reasoning_effort": None,
        "bundle_sha256": None,
        "identity_status": "unavailable_fallback_without_request",
    }


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(parent.resolve(strict=False))
    except ValueError:
        return False
    return True


def _resolve_path(project_root: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else project_root / path


def _resolve_roots(
    *,
    project_root: Path,
    research_root: str | Path,
    formal_account_root: str | Path,
) -> tuple[Path, Path]:
    research = _resolve_path(project_root, research_root)
    formal = _resolve_path(project_root, formal_account_root)
    default_research = project_root / DEFAULT_RESEARCH_ROOT
    test_root = project_root / AI_TEST_ROOT
    if research.resolve(strict=False) != default_research.resolve(strict=False) and not _is_relative_to(research, test_root):
        raise ValueError("ai_forward_evaluation_research_root_invalid")
    default_formal = project_root / DEFAULT_FORMAL_ACCOUNT_ROOT
    if formal.resolve(strict=False) != default_formal.resolve(strict=False) and not _is_relative_to(formal, test_root):
        raise ValueError("ai_forward_evaluation_formal_account_root_invalid")
    if _is_relative_to(research, formal) or _is_relative_to(formal, research):
        raise ValueError("ai_forward_evaluation_account_roots_overlap")
    return research, formal


def _snapshot_days(account_root: Path) -> list[str]:
    history = account_root / "account_snapshot_history"
    days: list[str] = []
    for path in history.glob("*_account_snapshot.json"):
        value = path.name[:10]
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            continue
        days.append(parsed.isoformat())
    return sorted(set(days))


def _load_snapshots(account_root: Path, days: Sequence[str]) -> dict[str, JsonDict]:
    snapshots: dict[str, JsonDict] = {}
    for day in days:
        path = account_root / "account_snapshot_history" / f"{day}_account_snapshot.json"
        payload = _read_json(path)
        if payload is None or str(payload.get("status") or "").lower() != "ok":
            raise ValueError(f"ai_forward_evaluation_snapshot_invalid:{account_root.as_posix()}:{day}")
        snapshots[str(day)] = payload
    return snapshots


def _position_market_value(position: Mapping[str, object]) -> float | None:
    direct = _finite_float(position.get("market_value"))
    if direct is not None:
        return direct
    shares = _finite_float(position.get("shares_total"))
    if shares is None:
        shares = _finite_float(position.get("shares"))
    price = _finite_float(position.get("last_price"))
    if price is None:
        price = _finite_float(position.get("market_price"))
    if shares is None or price is None:
        return None
    return float(shares * price)


def _snapshot_value(snapshot: Mapping[str, object], trader: str | None) -> tuple[float, float]:
    if trader is None:
        value = _finite_float(snapshot.get("current_portfolio_value"))
        positions = _dict_or_empty(snapshot.get("positions"))
    else:
        seat = _dict_or_empty(_dict_or_empty(snapshot.get("seats")).get(trader))
        cash = _finite_float(seat.get("cash"))
        positions = _dict_or_empty(seat.get("positions"))
        if cash is None:
            raise ValueError(f"ai_forward_evaluation_seat_cash_missing:{trader}")
        market_values = [_position_market_value(_dict_or_empty(item)) for item in positions.values()]
        if any(item is None for item in market_values):
            raise ValueError(f"ai_forward_evaluation_seat_market_value_missing:{trader}")
        value = float(cash + sum(float(item or 0.0) for item in market_values))
    if value is None or value <= 0.0:
        raise ValueError("ai_forward_evaluation_portfolio_value_invalid")
    market_values = [_position_market_value(_dict_or_empty(item)) for item in positions.values()]
    if any(item is None for item in market_values):
        raise ValueError("ai_forward_evaluation_market_value_missing")
    return float(value), float(sum(float(item or 0.0) for item in market_values))


def _ledger_fill_fee(value: object) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        fee = _finite_float(value)
    except OverflowError:
        return None
    return fee if fee is not None and fee >= 0.0 else None


def _load_fill_events(account_root: Path, outcome_days: set[str], trader: str | None) -> JsonRows:
    path = account_root / "account_events.jsonl"
    if not path.is_file():
        return []
    rows: JsonRows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(event, dict) or str(event.get("type") or "") != "fill":
            continue
        event_day = str(event.get("event_time") or "")[:10]
        payload = _dict_or_empty(event.get("payload"))
        seat_id = str(payload.get("seat_id") or payload.get("owner_trader") or "")
        if event_day not in outcome_days or (trader is not None and seat_id != trader):
            continue
        quantity = _finite_float(payload.get("quantity")) or 0.0
        price = _finite_float(payload.get("price")) or 0.0
        rows.append(
            {
                "date": event_day,
                "seat_id": seat_id,
                "symbol": str(payload.get("symbol") or ""),
                "side": str(payload.get("side") or "").lower(),
                "quantity": float(quantity),
                "price": float(price),
                "notional": float(abs(quantity * price)),
                "fees_total": _ledger_fill_fee(payload.get("fees_total")),
            }
        )
    return rows


def _a_execution_evidence(
    *,
    account_root: Path,
    selected_root: Path,
    plan_day: str,
    outcome_day: str,
    research_root: Path,
    selection: Mapping[str, object],
) -> tuple[JsonDict, bool]:
    """Prove executable fills or an explicitly nonexecuting carry-forward.

    New unified A receipts prove completion even when every order was rejected.
    Historical plans without a receipt retain their original fill evidence.
    """

    final_path = selected_root / "trading_plan_final.json"
    legacy_paths = [selected_root / f"trading_plan_{trader}.json" for trader in _TRADERS]
    final_order_count = len(_execution_order_signature(final_path)) if final_path.is_file() else 0
    legacy_order_count = sum(
        len(_execution_order_signature(path)) for path in legacy_paths if path.is_file()
    )
    selected_is_fallback = _is_fallback_plan_path(selected_root.as_posix())
    selected_final = _read_json(final_path) or {}
    timing_error = validate_ai_execution_selection_open_timing(
        research_root=research_root, selection=selection,
    ) if not selected_is_fallback else None
    execution_allowed = (
        not selected_is_fallback
        and selection.get("execution_allowed") is True
        and selected_final.get("execution_allowed") is True
        and timing_error is None
    )
    # Nonexecutable orders are audit-only and cannot imply expected fills.
    expected_order_count = (
        0
        if not execution_allowed
        else (final_order_count if final_path.is_file() else legacy_order_count)
    )
    plan_hash_modes: dict[str, str] = {}
    if final_path.is_file():
        plan_hash_modes[_file_digest(final_path)] = "final"
    for path in legacy_paths:
        if path.is_file():
            plan_hash_modes[_file_digest(path)] = "legacy"

    matched_fill_count = 0
    observed_modes: set[str] = set()
    fallback_fill_event_ids: list[str] = []
    nonexecutable_fill_observed = False
    receipt_observed = False
    event_path = account_root / "account_events.jsonl"
    if event_path.is_file():
        for line in event_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(event, dict):
                continue
            payload = _dict_or_empty(event.get("payload"))
            event_on_outcome_day = (
                str(payload.get("source_execution_date") or "") == outcome_day
                or str(event.get("event_time") or "")[:10] == outcome_day
            )
            if (event.get("type") == "execution_receipt"
                    and payload.get("source_scope") == "research_track_plan"
                    and event_on_outcome_day):
                receipt_observed = True
            if event.get("type") != "fill":
                continue
            if not execution_allowed and event_on_outcome_day:
                nonexecutable_fill_observed = True
            if (
                event_on_outcome_day
                and _is_fallback_plan_path(payload.get("source_plan_path"))
            ):
                event_id = str(event.get("event_id") or "").strip()
                fallback_fill_event_ids.append(event_id or "<missing-event-id>")
            if (
                str(payload.get("source_plan_date") or "") != plan_day
                or str(payload.get("source_execution_date") or "") != outcome_day
            ):
                continue
            mode = plan_hash_modes.get(str(payload.get("source_plan_sha256") or ""))
            if mode is None:
                continue
            matched_fill_count += 1
            observed_modes.add(mode)

    receipt: JsonDict | None = None
    receipt_error: str | None = None
    snapshot_error: str | None = None
    if execution_allowed and receipt_observed:
        try:
            receipt = load_unified_a_execution_receipt(
                account_root=account_root, plan_root=selected_root,
                plan_date=plan_day, execution_date=outcome_day,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            receipt_error = str(exc)
        if receipt is None and receipt_error is None:
            receipt_error = "unified_a_execution_receipt_missing"

    if fallback_fill_event_ids:
        status = "fallback_fill_observed"
        valid = False
    elif nonexecutable_fill_observed:
        status = "execution_not_allowed_fill_observed"
        valid = False
    elif not execution_allowed:
        status = "not_required_no_orders" if selected_is_fallback else "not_required_execution_not_allowed"
        valid = True
    elif receipt_error is not None:
        status = "invalid_execution_receipt"
        valid = False
    elif receipt is not None:
        status = "execution_receipt_observed"
        valid = True
    elif expected_order_count == 0:
        # A historical cash carry may predate receipts. A snapshot that still
        # references a missing ledger event cannot prove that carry.
        snapshot = _read_json(account_root / "account_snapshot_history" / f"{outcome_day}_account_snapshot.json")
        if snapshot is None or snapshot.get("status") != "ok":
            snapshot_error = "account_snapshot_invalid"
        else:
            try:
                snapshot_error = validate_rolling_research_account_snapshot_provenance(
                    account_root=account_root, snapshot=snapshot, as_of_date=outcome_day, lane_id="A",
                )
            except (OSError, ValueError, RuntimeError) as exc:
                snapshot_error = str(exc) or "account_snapshot_provenance_unavailable"
        valid = snapshot_error is None
        status = "not_required_no_orders" if valid else "invalid_execution_snapshot"
    elif matched_fill_count > 0:
        status = "matched_fill_observed"
        valid = True
    else:
        status = "missing_corresponding_fill"
        valid = False
    evidence: JsonDict = {
        "status": status,
        "valid": valid,
        "expected_order_count": expected_order_count,
        "matched_fill_count": matched_fill_count,
        "observed_plan_file_modes": sorted(observed_modes),
        "fallback_fill_count": len(fallback_fill_event_ids),
        "fallback_fill_event_ids": fallback_fill_event_ids,
        "plan_date": plan_day,
        "execution_date": outcome_day,
    }
    if timing_error is not None:
        evidence["execution_boundary_reason"] = timing_error
    if receipt_error is not None:
        evidence["execution_boundary_reason"] = receipt_error
    if snapshot_error is not None:
        evidence["execution_boundary_reason"] = snapshot_error
    return evidence, execution_allowed


def _declared_cost_model(plan: Mapping[str, object]) -> tuple[str, float, float] | None:
    cost = _dict_or_empty(_dict_or_empty(plan.get("plan_metadata")).get("cost_model"))
    model_id = cost.get("model_id")
    commission_raw, slippage_raw = cost.get("commission"), cost.get("slippage")
    try:
        commission, slippage = _finite_float(commission_raw), _finite_float(slippage_raw)
    except OverflowError:
        return None
    if (
        not isinstance(model_id, str) or not model_id.strip()
        or isinstance(commission_raw, bool) or isinstance(slippage_raw, bool)
        or commission is None or slippage is None or commission < 0.0 or slippage < 0.0
    ):
        return None
    return model_id.strip(), commission, slippage


def _market_symbols_for_outcome(
    *, account: Path, plan: Mapping[str, object], plan_day: str,
    day: str, execution_allowed: bool, fills: Sequence[Mapping[str, object]],
) -> set[str]:
    symbols: set[str] = set()
    if execution_allowed:
        for row in _list_or_empty(_dict_or_empty(plan.get("trading_plan")).get("orders")):
            order = _dict_or_empty(row)
            symbol = str(order.get("symbol") or order.get("asset_id") or "").strip()
            if not symbol:
                raise ValueError("order_symbol_invalid")
            symbols.add(symbol)
    for fill in fills:
        symbol = str(fill.get("symbol") or "").strip()
        if not symbol:
            raise ValueError("fill_symbol_invalid")
        symbols.add(symbol)
    for snapshot_day in (plan_day, day):
        snapshot = _read_json(account / "account_snapshot_history" / f"{snapshot_day}_account_snapshot.json")
        if snapshot is None or snapshot.get("status") != "ok" or snapshot.get("as_of_date") != snapshot_day:
            raise ValueError("account_snapshot_invalid")
        positions = snapshot.get("positions")
        if not isinstance(positions, Mapping):
            raise ValueError("account_positions_invalid")
        for symbol, raw in positions.items():
            position = _dict_or_empty(raw)
            shares = _finite_float(position.get("shares_total", position.get("shares")))
            if shares is None or shares < 0.0:
                raise ValueError("account_position_shares_invalid")
            if shares > 0.0:
                symbols.add(str(symbol))
    return symbols


def _bound_execution_market(
    *, market: Mapping[str, object], identity: Mapping[str, object],
    symbols: set[str], plan_day: str, day: str, commission: float, slippage: float,
    account: Path,
) -> JsonDict:
    frozen = _normalise_execution_market_snapshot(
        market, required_symbols=sorted(symbols), plan_date=plan_day, execution_date=day,
    )
    interpretation = interpret_execution_input_identity(
        identity,
        expected_plan_date=plan_day,
        expected_execution_date=day,
    )
    if interpretation.get("status") != "ok":
        if interpretation.get("reason") == "identity_digest_mismatch":
            raise ValueError("market_identity_digest_invalid")
        raise ValueError("market_identity_binding_invalid")
    observed = dict(identity)
    observed.pop("digest", None)
    expected = _build_execution_input_identity(
        market_snapshot=frozen, parsed_orders=[], plan_date=plan_day,
        execution_date=day, commission=commission, slippage=slippage,
        buy_quantity_contract_version=str(identity.get("buy_quantity_contract_version", "")),
        identity_scope=str(identity.get("identity_scope") or ""),
    )
    if any(
        observed.get(key) != value
        for key, value in expected.items()
        if key not in {"digest", "plan_set_digest", "order_daily_digest"}
    ):
        raise ValueError("market_identity_binding_invalid")
    current = _read_json(account / "account_snapshot_history" / f"{day}_account_snapshot.json") or {}
    prices = _dict_or_empty(_dict_or_empty(current.get("evidence")).get("prices_used"))
    daily = _dict_or_empty(frozen.get("daily_by_symbol"))
    for symbol, raw in _dict_or_empty(current.get("positions")).items():
        position = _dict_or_empty(raw)
        shares = _finite_float(position.get("shares_total", position.get("shares")))
        if shares is None or shares <= 0.0:
            continue
        row = _dict_or_empty(daily.get(symbol))
        price = _finite_float(row.get("previous_close" if row.get("suspended_without_bar") else "close"))
        used = _finite_float(prices.get(symbol))
        value = _position_market_value(position)
        if price is None or price <= 0.0 or used is None or value is None or (
            not math.isclose(price, used, rel_tol=1e-10, abs_tol=1e-8)
            or not math.isclose(shares * price, value, rel_tol=1e-10, abs_tol=1e-6)
        ):
            raise ValueError("snapshot_valuation_market_mismatch")
    return frozen


def _f_a_market_evidence_error(
    *, selection: Mapping[str, object], receipt: Mapping[str, object],
    f_plan: Mapping[str, object], fills: Sequence[Mapping[str, object]],
    research: Path, formal: Path, f_cost: tuple[str, float, float],
) -> str | None:
    day = str(selection.get("execution_date") or "")
    plan_day = str(selection.get("plan_date") or "")
    prefix = f"ai_forward_evaluation_market_evidence_invalid:{day}:"
    a_account = research / "accounts" / "A"
    a_allowed = selection.get("selection_source") == "validated" and _dict_or_empty(
        selection.get("execution_evidence")
    ).get("status") != "not_required_execution_not_allowed"
    a_plan_root = research / "plans" / "A" / "validated" / plan_day / str(selection.get("request_id") or "")
    a_plan = (_read_json(a_plan_root / "trading_plan_final.json") or {}) if a_allowed else {}
    try:
        f_quantity_version = str(_dict_or_empty(receipt.get("execution_input_identity")).get("buy_quantity_contract_version", ""))
        formal_orders = _validate_formal_orders(
            plan=f_plan, plan_date=plan_day, buy_quantity_contract_version=f_quantity_version,
        )
        order_count = receipt.get("order_count")
        fill_count = receipt.get("fill_count")
        rejected_count = receipt.get("rejected_count")
        if (not isinstance(order_count, int) or not isinstance(fill_count, int)
                or not isinstance(rejected_count, int)
                or any(isinstance(value, bool) or value < 0 for value in (order_count, fill_count, rejected_count))):
            return prefix + "formal_execution_counts_invalid"
        if order_count != len(formal_orders) or fill_count != len(fills) or order_count != fill_count + rejected_count:
            return prefix + "formal_execution_counts_invalid"
        f_symbols = _market_symbols_for_outcome(
            account=formal, plan=f_plan, plan_day=plan_day, day=day,
            execution_allowed=True, fills=fills,
        )
        a_fills = _load_fill_events(a_account, {day}, None)
        if any(fill.get("fees_total") is None for fill in a_fills):
            return f"ai_forward_evaluation_cost_evidence_invalid:{day}:a_fill_fee_invalid"
        a_symbols = _market_symbols_for_outcome(
            account=a_account, plan=a_plan, plan_day=plan_day, day=day,
            execution_allowed=a_allowed, fills=a_fills,
        )
        a_receipt = None
        if a_allowed and (a_symbols or f_symbols):
            a_receipt = load_unified_a_execution_receipt(
                account_root=a_account, plan_root=a_plan_root,
                plan_date=plan_day, execution_date=day,
            )
            if a_receipt is None:
                return prefix + "a_market_receipt_missing"
            a_quantity_version = str(_dict_or_empty(a_receipt.get("execution_input_identity")).get("buy_quantity_contract_version", ""))
            if a_quantity_version != f_quantity_version:
                return prefix + "buy_quantity_contract_mismatch"
        markets: list[JsonDict] = []
        if f_symbols or "execution_market_snapshot" in receipt or "execution_input_identity" in receipt:
            market_raw = receipt.get("execution_market_snapshot")
            identity = _dict_or_empty(receipt.get("execution_input_identity"))
            if not isinstance(market_raw, Mapping):
                return prefix + "formal_market_missing"
            frozen = _bound_execution_market(
                market=market_raw, identity=identity, symbols=f_symbols,
                plan_day=plan_day, day=day, commission=f_cost[1], slippage=f_cost[2], account=formal,
            )
            orders = [dict(row, source_index=index) for index, row in enumerate(formal_orders)]
            expected = _build_execution_input_identity(
                market_snapshot=frozen, parsed_orders=orders, plan_date=plan_day,
                execution_date=day, commission=f_cost[1], slippage=f_cost[2],
                buy_quantity_contract_version=f_quantity_version,
                identity_scope=str(identity.get("identity_scope") or ""),
            )
            if identity != expected or receipt.get("fill_count") != len(fills) or any(
                fill.get("execution_input_digest") != identity.get("digest") for fill in fills
            ):
                return prefix + "formal_execution_binding_invalid"
            if f_symbols:
                markets.append(frozen)
        if a_symbols:
            if not a_allowed:
                return prefix + "a_carry_forward_market_unbound"
            a_market = _read_json(research / "execution_market_snapshots" / f"{day}.json")
            if a_receipt is None or a_market is None:
                return prefix + "a_market_receipt_missing"
            markets.append(_bound_execution_market(
                market=a_market, identity=_dict_or_empty(a_receipt.get("execution_input_identity")),
                symbols=a_symbols, plan_day=plan_day, day=day,
                commission=f_cost[1], slippage=f_cost[2], account=a_account,
            ))
        if len(markets) == 2:
            daily = [_dict_or_empty(market.get("daily_by_symbol")) for market in markets]
            union = f_symbols | a_symbols
            if not any(union <= set(rows) for rows in daily):
                return prefix + "common_market_coverage_missing"
            if any(markets[0].get(key) != markets[1].get(key) for key in (
                "limits", "suspended_symbols", "calendar",
            )) or any(daily[0][symbol] != daily[1][symbol] for symbol in union & set(daily[0]) & set(daily[1])):
                return prefix + "market_facts_mismatch"
    except (OSError, TypeError, ValueError, OverflowError) as exc:
        return prefix + str(exc)
    return None


def _f_a_execution_condition_evidence_error(
    *, project: Path, research: Path, formal: Path,
    selections: Sequence[Mapping[str, object]],
) -> str | None:
    """Check inherited F plan timing, costs, and frozen market inputs without writes."""
    if not selections:
        return None
    epoch = _read_json(formal / "account_epoch.json") or {}
    epoch_id = str(epoch.get("epoch_id") or "")
    receipts: dict[str, JsonRows] = {}
    fill_events: dict[str, JsonRows] = {}
    plans: dict[str, JsonDict] = {}
    costs: dict[str, tuple[str, float, float]] = {}
    try:
        for line in (formal / "account_events.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = _dict_or_empty(json.loads(line))
            payload = _dict_or_empty(event.get("payload"))
            day = str(payload.get("source_execution_date") or "")
            if event.get("type") == "fill":
                # Metrics consume the event date. Check it and the claimed date.
                event_day = str(event.get("event_time") or "")[:10]
                for reported_day in {day, event_day} - {""}:
                    fill_events.setdefault(reported_day, []).append(event)
            elif event.get("type") == "execution_receipt" and payload.get("source_scope") == "official_team_plan":
                receipts.setdefault(day, []).append(payload)
    except (OSError, ValueError):
        return "ai_forward_evaluation_cost_evidence_invalid:formal_events_unavailable"
    for selection in selections:
        day = str(selection.get("execution_date") or "")
        prefix = f"ai_forward_evaluation_cost_evidence_invalid:{day}:"
        daily_receipts = receipts.get(day, [])
        if len(daily_receipts) != 1:
            return prefix + "formal_receipt_missing_or_ambiguous"
        receipt = daily_receipts[0]
        plan_day = str(selection.get("plan_date") or "")
        if (
            not epoch_id or receipt.get("source_epoch_id") != epoch_id
            or receipt.get("source_plan_date") != plan_day
            or receipt.get("execution_semantics") != NAMED_SEAT_EXECUTION_SEMANTICS
        ):
            return prefix + "formal_receipt_identity_invalid"
        source = str(receipt.get("source_plan_path") or "")
        path = Path(source)
        if not path.is_absolute():
            path = project / path
        if not source or not _is_relative_to(path, project):
            return prefix + "formal_plan_source_invalid"
        try:
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != receipt.get("source_plan_sha256"):
                return prefix + "formal_plan_digest_mismatch"
            f_plan = _dict_or_empty(json.loads(content))
        except (OSError, ValueError):
            return prefix + "formal_plan_source_invalid"
        plan_metadata = _dict_or_empty(f_plan.get("plan_metadata"))
        if plan_metadata.get("as_of_date") != plan_day:
            return prefix + "formal_receipt_identity_invalid"
        timing_prefix = f"ai_forward_evaluation_formal_plan_open_timing:{day}:"
        try:
            generated_at = datetime.fromisoformat(str(plan_metadata.get("generated_at") or ""))
            market_open = datetime.combine(date.fromisoformat(day), time(9, 30), _SHANGHAI_TZ)
            if generated_at.utcoffset() is None:
                return timing_prefix + "unavailable"
            if generated_at >= market_open:
                return timing_prefix + "not_ready_before_open"
        except (ValueError, OverflowError):
            return timing_prefix + "unavailable"
        for event in fill_events.get(day, []):
            fill = _dict_or_empty(event.get("payload"))
            if str(event.get("event_time") or "")[:10] != day or any(fill.get(key) != receipt.get(key) for key in (
                "source_scope",
                "source_epoch_id", "source_plan_date", "source_execution_date",
                "source_plan_path", "source_plan_sha256", "execution_semantics",
            )):
                return prefix + "formal_receipt_identity_invalid"
            if _ledger_fill_fee(fill.get("fees_total")) is None:
                return prefix + "formal_fill_fee_invalid"
        f_cost = _declared_cost_model(f_plan)
        if f_cost is None:
            return prefix + "cost_model_invalid"
        plans[day] = f_plan
        costs[day] = f_cost
        evidence = _dict_or_empty(selection.get("execution_evidence"))
        if selection.get("selection_source") == "fallback" or evidence.get("status") == "not_required_execution_not_allowed":
            # Explicit carry-forward has no executable A cost declaration.
            continue
        selected = _read_json(
            research / "plans" / "A" / "validated" / plan_day
            / str(selection.get("request_id") or "") / "trading_plan_final.json"
        )
        a_cost = _declared_cost_model(selected or {})
        if a_cost is None:
            return prefix + "cost_model_invalid"
        if f_cost != a_cost:
            return prefix + "cost_model_mismatch"
    for selection in selections:
        day = str(selection.get("execution_date") or "")
        market_error = _f_a_market_evidence_error(
            selection=selection, receipt=receipts[day][0], f_plan=plans[day],
            fills=[_dict_or_empty(event.get("payload")) for event in fill_events.get(day, [])],
            research=research, formal=formal, f_cost=costs[day],
        )
        if market_error is not None:
            return market_error
    return None


def _lane_metrics(
    *,
    snapshots: Mapping[str, Mapping[str, object]],
    account_root: Path,
    dates: Sequence[str],
    trader: str | None,
) -> JsonDict:
    history: JsonRows = []
    exposures: list[float] = []
    values: list[float] = []
    for day in dates:
        value, market_value = _snapshot_value(snapshots[day], trader)
        values.append(value)
        exposures.append(float(market_value / value))
        history.append({"date": day, "portfolio_value": value})
    outcome_days = set(dates[1:])
    fills = _load_fill_events(account_root, outcome_days, trader)
    if len(history) < 2:
        return {
            "metric_source": "account_snapshot_preroll_only",
            "total_return_after_fee": None,
            "max_drawdown": None,
            "volatility": None,
            "sharpe_ratio": None,
            "worst_day_return": None,
            "cvar_20": None,
            "positive_day_rate": None,
            "fees_total": 0.0,
            "turnover_notional": 0.0,
            "turnover_ratio": None,
            "trade_count": 0,
            "average_exposure": None,
            "daily_returns": [],
            "portfolio_history": history,
        }
    basic = compute_basic_metrics({"portfolio_history": history, "trade_history": fills})
    if basic.get("success") is not True:
        raise ValueError(f"ai_forward_evaluation_basic_metrics_failed:{basic.get('reason')}")
    daily_returns = [float(values[index] / values[index - 1] - 1.0) for index in range(1, len(values))]
    tail_count = max(1, math.ceil(len(daily_returns) * 0.20)) if daily_returns else 0
    tail = sorted(daily_returns)[:tail_count] if tail_count else []
    average_nav = avg_nav(history) or 0.0
    turnover_notional = sum(_finite_float(row.get("notional")) or 0.0 for row in fills)
    fees = [_ledger_fill_fee(row.get("fees_total")) for row in fills]
    return {
        "metric_source": "trade_gate_offline_compare_service.compute_basic_metrics+account_fill_facts",
        "total_return_after_fee": float(_finite_float(basic.get("total_return")) or 0.0),
        "max_drawdown": abs(float(_finite_float(basic.get("max_drawdown")) or 0.0)),
        "volatility": _finite_float(basic.get("volatility")),
        "sharpe_ratio": _finite_float(basic.get("sharpe_ratio")),
        "worst_day_return": min(daily_returns) if daily_returns else None,
        "cvar_20": float(sum(tail) / len(tail)) if tail else None,
        "positive_day_rate": (float(sum(1 for item in daily_returns if item > 0.0) / len(daily_returns)) if daily_returns else None),
        "fees_total": None if None in fees else float(sum(fee for fee in fees if fee is not None)),
        "turnover_notional": float(turnover_notional),
        "turnover_ratio": float(turnover_notional / average_nav) if average_nav > 0.0 else None,
        "trade_count": len(fills),
        "average_exposure": float(sum(exposures[1:]) / len(exposures[1:])) if len(exposures) > 1 else None,
        "daily_returns": daily_returns,
        "portfolio_history": history,
    }


def _outbox_index(
    research_root: Path,
) -> tuple[dict[str, JsonDict], dict[str, list[str]]]:
    by_request_id: dict[str, JsonDict] = {}
    request_ids_by_plan_day: dict[str, list[str]] = {}
    for path in sorted((research_root / "outbox").glob("atd_*.json")):
        payload = _read_json(path)
        if payload is None:
            continue
        request_id = str(payload.get("request_id") or "")
        clock = _dict_or_empty(_dict_or_empty(payload.get("compact_request")).get("decision_clock"))
        plan_day = str(clock.get("as_of_date") or "")
        if not request_id or not plan_day:
            continue
        if path.stem != request_id:
            raise ValueError(f"ai_forward_evaluation_outbox_filename_mismatch:{request_id}")
        if request_id in by_request_id:
            raise ValueError(f"ai_forward_evaluation_duplicate_outbox_request:{request_id}")
        by_request_id[request_id] = payload
        request_ids_by_plan_day.setdefault(plan_day, []).append(request_id)
    return by_request_id, request_ids_by_plan_day


def _same_day_outbox_audit(
    *,
    research_root: Path,
    plan_day: str,
    request_ids: Sequence[str],
    selected_request_id: str,
) -> JsonRows:
    rows: JsonRows = []
    for request_id in sorted(request_ids):
        outbox = _read_json(research_root / "outbox" / f"{request_id}.json") or {}
        policy = _dict_or_empty(outbox.get("policy"))
        inbox_root = research_root / "inbox" / request_id
        runner = _read_json(inbox_root / "runner_receipt.json") or {}
        validator = _read_json(inbox_root / "validator_receipt.json") or {}
        finalizer = _read_json(inbox_root / "shadow_finalize_receipt.json") or {}
        manifest = _read_json(research_root / "history" / plan_day / request_id / "manifest.json") or {}
        rows.append(
            {
                "request_id": request_id,
                "policy_version": str(policy.get("policy_version") or "") or None,
                "selected_for_execution": request_id == selected_request_id,
                "runner_status": str(runner.get("status") or "") or None,
                "runner_failure_reason": str(runner.get("failure_reason") or "") or None,
                "validator_status": str(validator.get("status") or "") or None,
                "finalize_status": str(finalizer.get("status") or "") or None,
                "validated_history_present": str(manifest.get("status") or "") == "validated",
            }
        )
    return rows


def _selection_rows(
    *,
    research_root: Path,
    a_account_root: Path,
    outcome_days: Sequence[str],
    outbox_by_request_id: Mapping[str, Mapping[str, object]],
    outbox_request_ids_by_plan_day: Mapping[str, Sequence[str]],
) -> JsonRows:
    rows: JsonRows = []
    for outcome_day in outcome_days:
        selection_path = research_root / "execution_selections" / "A" / f"{outcome_day}.json"
        selection = _read_json(selection_path)
        if (
            selection is None
            or str(selection.get("status") or "") != "sealed"
            or selection.get("research_only") is not True
            or str(selection.get("track_id") or "") != "A"
            or str(selection.get("execution_date") or "") != outcome_day
        ):
            raise ValueError(f"ai_forward_evaluation_selection_missing:{outcome_day}")
        plan_day = str(selection.get("plan_date") or "")
        source = str(selection.get("selection_source") or "")
        if source not in {"validated", "fallback"}:
            raise ValueError(f"ai_forward_evaluation_selection_source_invalid:{outcome_day}")
        same_day_request_ids = list(outbox_request_ids_by_plan_day.get(plan_day, ()))
        selection_request_id = str(selection.get("request_id") or "")
        fallback_without_request = False
        if source == "validated":
            if not selection_request_id:
                raise ValueError(f"ai_forward_evaluation_selection_request_missing:{outcome_day}")
            outbox = _dict_or_empty(outbox_by_request_id.get(selection_request_id))
            if not outbox:
                raise ValueError(f"ai_forward_evaluation_selected_outbox_missing:{selection_request_id}")
        else:
            if selection_request_id:
                # Finalizer receipts may retain the request id even when the
                # validated target was unavailable and fallback was sealed.
                # The sealed request id is the provenance authority. Other
                # same-day attempts remain visible in the audit but cannot
                # make this exact selection ambiguous.
                if selection_request_id not in same_day_request_ids:
                    raise ValueError(f"ai_forward_evaluation_fallback_request_identity_invalid:{outcome_day}")
                outbox = _dict_or_empty(outbox_by_request_id.get(selection_request_id))
                if not outbox:
                    raise ValueError(f"ai_forward_evaluation_selected_outbox_missing:{selection_request_id}")
            else:
                # The sealed selection is authoritative. Historical anonymous
                # fallback days cannot acquire provenance by inference from
                # one or more unselected same-day attempts.
                fallback_without_request = True
                outbox = {}
        outbox_request_id = str(outbox.get("request_id") or "")
        if not outbox_request_id and not fallback_without_request:
            raise ValueError(f"ai_forward_evaluation_outbox_missing:{plan_day}")
        policy = _dict_or_empty(outbox.get("policy"))
        policy_version = str(policy.get("policy_version") or "")
        if not policy_version and not fallback_without_request:
            raise ValueError(f"ai_forward_evaluation_policy_version_missing:{outcome_day}")
        identity = _fallback_without_request_identity() if fallback_without_request else _evaluation_identity(outbox)
        identity_digest = _content_digest(identity)
        clock = _dict_or_empty(_dict_or_empty(outbox.get("compact_request")).get("decision_clock"))
        if not fallback_without_request and (str(clock.get("as_of_date") or "") != plan_day or str(clock.get("execution_date") or "") != outcome_day):
            raise ValueError(f"ai_forward_evaluation_outbox_clock_mismatch:{outcome_day}")
        cutoff_text = str(clock.get("decision_cutoff") or "")
        # A fallback carries no AI input, so it is not an AI-valid day, but
        # its sealed plan/date boundary is still safe for outcome accounting.
        leakage_safe = True
        if not fallback_without_request:
            try:
                cutoff = datetime.fromisoformat(cutoff_text)
                leakage_safe = cutoff.date().isoformat() <= plan_day < outcome_day
            except ValueError:
                leakage_safe = False
        selected_relative = Path(str(selection.get("selected_plan_path") or ""))
        revision_error = validate_ai_execution_selection_revision_commit(
            research_root=research_root,
            selection=selection,
        )
        if revision_error is not None:
            raise ValueError(
                f"ai_forward_evaluation_selection_revision_invalid:{outcome_day}:"
                f"{revision_error}"
            )
        selected_root = research_root / selected_relative
        path_safe = not selected_relative.is_absolute() and ".." not in selected_relative.parts and _is_relative_to(selected_root, research_root)
        fallback_root = research_root / "plans" / "A" / "fallback" / plan_day
        expected_root = research_root / "plans" / "A" / "validated" / plan_day / outbox_request_id if source == "validated" else fallback_root
        if not path_safe or selected_root.resolve(strict=False) != expected_root.resolve(strict=False):
            raise ValueError(f"ai_forward_evaluation_selection_path_invalid:{outcome_day}")
        actual_plan_digest = _plan_root_digest(selected_root)
        if actual_plan_digest != str(selection.get("selected_plan_content_digest") or ""):
            raise ValueError(f"ai_forward_evaluation_selection_digest_mismatch:{outcome_day}")
        ai_call_valid = False
        research_evidence_attribution: JsonDict = {
            "status": "not_applicable_fallback",
            "external_evidence_count": None,
            "tool_activity_status": None,
            "tool_event_count": None,
            "tool_call_count": None,
            "tool_completed_count": None,
            "tool_failed_count": None,
            "tool_incomplete_count": None,
        }
        decision_quality: JsonDict = {"status": "not_applicable_fallback"}
        decision_timing = str(selection.get("decision_timing") or "")
        # Older fallback selections predate the explicit alpha flag.  Treat
        # their source semantics as ineligible rather than interpreting a
        # missing field as a normal AI day.
        alpha_eligible = source == "validated"
        if source == "validated":
            compact = _dict_or_empty(outbox.get("compact_request"))
            fingerprint = str(compact.get("ai_input_fingerprint") or "")
            if (
                str(selection.get("request_id") or "") != outbox_request_id
                or str(selection.get("policy_version") or "") != policy_version
                or str(selection.get("ai_input_fingerprint") or "") != fingerprint
            ):
                raise ValueError(f"ai_forward_evaluation_selection_identity_mismatch:{outcome_day}")
            history_root = research_root / "history" / plan_day / outbox_request_id
            manifest = _read_json(history_root / "manifest.json")
            validator_receipt = _read_json(research_root / "inbox" / outbox_request_id / "validator_receipt.json")
            validator_receipt_valid = (
                validator_receipt is not None
                and validator_receipt.get("status") == "validated"
                and validator_receipt.get("request_id") == outbox_request_id
            )
            manifest_payload = _dict_or_empty(manifest)
            manifest_timing = str(manifest_payload.get("decision_timing") or "")
            decision_timing = (
                "authorized_rerun"
                if "authorized_rerun" in {manifest_timing, decision_timing}
                else manifest_timing or decision_timing or "premarket"
            )
            alpha_eligible = (
                manifest_payload.get("alpha_eligible") is not False
                and selection.get("alpha_eligible") is not False
                and decision_timing != "authorized_rerun"
            )
            runner = _dict_or_empty(manifest_payload.get("runner_identity"))
            manifest_bundle = _dict_or_empty(manifest_payload.get("bundle"))
            manifest_identity_valid = (
                manifest is not None
                and str(manifest_payload.get("request_id") or "") == outbox_request_id
                and str(manifest_payload.get("as_of_date") or "") == plan_day
                and str(manifest_payload.get("policy_version") or "") == policy_version
                and str(manifest_bundle.get("bundle_sha256") or "") == str(identity["bundle_sha256"])
                and str(runner.get("provider") or "") == str(identity["provider"])
                and str(runner.get("model") or "") == str(identity["model"])
                and str(runner.get("reasoning_effort") or "") == str(identity["reasoning_effort"])
            )
            # Only the current validator receipt for this selection can qualify the AI call.
            if not validator_receipt_valid and manifest_identity_valid:
                ai_call_valid = False
            elif not manifest_identity_valid or str(manifest_payload.get("status") or "") != "validated":
                raise ValueError(f"ai_forward_evaluation_manifest_identity_mismatch:{outcome_day}")
            else:
                ai_call_valid = True
            research_evidence_attribution = _research_evidence_attribution(manifest_payload)
            decision_quality = _validated_decision_quality_facts(
                history_root=history_root,
                selected_root=selected_root,
                manifest=manifest_payload,
                ai_call_valid=ai_call_valid,
                compact_request=compact,
            )
        execution_evidence, execution_allowed = _a_execution_evidence(
            account_root=a_account_root,
            selected_root=selected_root,
            plan_day=plan_day,
            outcome_day=outcome_day,
            research_root=research_root,
            selection={**selection, "decision_timing": decision_timing},
        )
        outcome_valid = leakage_safe and execution_evidence.get("valid") is True
        executable_ai_call = ai_call_valid and execution_allowed
        modified: JsonDict = {}
        executed_discovery: JsonDict = {}
        discovery_symbols = _discovery_symbols_by_trader(outbox)
        portfolio_sources = _portfolio_sources_by_symbol(decision_quality)
        selected_final = selected_root / "trading_plan_final.json"
        fallback_final = fallback_root / "trading_plan_final.json"
        account_plan_modified = False
        account_modified_symbols: list[str] = []
        current_unified_contract = (
            source == "validated"
            and str(
                _dict_or_empty(outbox.get("compact_request")).get("schema_version")
                or ""
            )
            == "ai_trading_decision_compact_request_v4"
        )
        if current_unified_contract:
            selected_account_signature = set(_account_order_signature(selected_final))
            fallback_account_signature = set(_account_order_signature(fallback_final))
            account_plan_modified = bool(
                executable_ai_call
                and selected_account_signature != fallback_account_signature
            )
            account_modified_symbols = sorted(
                {
                    item[0]
                    for item in selected_account_signature.symmetric_difference(
                        fallback_account_signature
                    )
                }
            )
            executed_symbols = {item[0] for item in selected_account_signature}
            raw_change_symbols = _dict_or_empty(
                decision_quality.get("seat_raw_change_symbols_by_trader")
            )
            for trader in _TRADERS:
                attributed_symbols = {
                    symbol
                    for symbol, sources in portfolio_sources.items()
                    if trader in sources
                }
                attributed_symbols.update(
                    str(item)
                    for item in _list_or_empty(raw_change_symbols.get(trader))
                    if str(item)
                )
                modified[trader] = bool(
                    account_plan_modified
                    and attributed_symbols.intersection(account_modified_symbols)
                )
                executed_discovery[trader] = (
                    sorted(
                        executed_symbols
                        & discovery_symbols[trader]
                        & attributed_symbols
                    )
                    if executable_ai_call
                    else []
                )
        else:
            # Compatibility for immutable histories that predate the unified
            # account final plan and portfolio source attribution.
            for trader in _TRADERS:
                selected_file = selected_root / f"trading_plan_{trader}.json"
                fallback_file = fallback_root / f"trading_plan_{trader}.json"
                selected_seat_signature = _execution_order_signature(selected_file)
                modified[trader] = bool(
                    executable_ai_call
                    and selected_seat_signature
                    != _execution_order_signature(fallback_file)
                )
                executed_symbols = {item[0] for item in selected_seat_signature}
                executed_discovery[trader] = (
                    sorted(executed_symbols & discovery_symbols[trader])
                    if executable_ai_call
                    else []
                )
            account_plan_modified = any(bool(value) for value in modified.values())
        market = _dict_or_empty(_dict_or_empty(outbox.get("compact_request")).get("model_input"))
        market_env = _dict_or_empty(_dict_or_empty(market.get("market")).get("market_env"))
        rows.append(
            {
                "execution_date": outcome_day,
                "plan_date": plan_day,
                "policy_version": policy_version or None,
                "evaluation_identity": identity,
                "evaluation_identity_digest": identity_digest,
                "selection_source": source,
                "request_id": outbox_request_id,
                "outcome_valid": outcome_valid,
                "ai_call_valid": ai_call_valid,
                "execution_evidence": execution_evidence,
                "research_evidence": research_evidence_attribution,
                "decision_quality": decision_quality,
                "account_plan_modified": account_plan_modified,
                "account_modified_symbols": account_modified_symbols,
                "portfolio_source_traders_by_symbol": {
                    symbol: sorted(sources)
                    for symbol, sources in sorted(portfolio_sources.items())
                },
                "fallback_used": source == "fallback",
                "technical_valid": executable_ai_call and outcome_valid,
                "decision_timing": decision_timing or None,
                "alpha_eligible": alpha_eligible,
                "leakage_safe": leakage_safe,
                "modified_by_trader": modified,
                "executed_ai_discovery_symbols_by_trader": executed_discovery,
                "market_state": str(market_env.get("probability_combined_state") or "") or None,
                "same_day_outbox_audit": _same_day_outbox_audit(
                    research_root=research_root,
                    plan_day=plan_day,
                    request_ids=same_day_request_ids,
                    selected_request_id=selection_request_id,
                ),
            }
        )
    return rows


def _current_policy_segment(
    *,
    account_days: Sequence[str],
    selection_rows: Sequence[Mapping[str, object]],
) -> tuple[str, str, list[str], JsonRows, JsonRows]:
    if not selection_rows:
        return "", account_days[-1], [], [], []
    policy_version = str(selection_rows[-1].get("policy_version") or "")
    identity_digest = str(selection_rows[-1].get("evaluation_identity_digest") or "")
    if not identity_digest:
        raise _ForwardEvaluationUnavailable("ai_forward_evaluation_identity_missing")
    start = len(selection_rows) - 1
    while start > 0:
        previous = selection_rows[start - 1]
        if (
            str(previous.get("policy_version") or "") == policy_version
            and str(previous.get("evaluation_identity_digest") or "") == identity_digest
        ):
            start -= 1
            continue
        if (
            str(previous.get("selection_source") or "") == "fallback"
            and _dict_or_empty(previous.get("execution_evidence")).get("valid") is True
        ):
            # A valid no-request fallback is part of the account outcome path,
            # but its unavailable AI identity must not count as an AI call.
            start -= 1
            continue
        break
    if any(
        _dict_or_empty(row.get("execution_evidence")).get("status")
        in {"execution_not_allowed_fill_observed", "fallback_fill_observed"}
        for row in selection_rows[:start]
    ):
        raise _ForwardEvaluationUnavailable("ai_forward_evaluation_alpha_preroll_execution_invalid")
    segment_rows = [dict(row) for row in selection_rows[start:]]
    outcomes = [str(row.get("execution_date") or "") for row in segment_rows]
    preroll = account_days[start]
    alpha_boundary_index = next(
        (
            index
            for index in range(len(segment_rows) - 1, -1, -1)
            # A fallback is an explicit continuity plan.  It must remain in
            # the outcome/accounting window, while being excluded from AI
            # attribution by its alpha_eligible/ai_call flags.  Only a
            # validated row that is explicitly ineligible (normally an
            # authorized rerun) creates a new alpha pre-roll boundary.
            if (
                str(segment_rows[index].get("selection_source") or "")
                == "validated"
                and segment_rows[index].get("alpha_eligible") is False
            )
            or str(segment_rows[index].get("decision_timing") or "")
            == "authorized_rerun"
        ),
        None,
    )
    alpha_ineligible_rows: JsonRows = []
    if alpha_boundary_index is not None:
        if any(
            _dict_or_empty(row.get("execution_evidence")).get("valid") is not True
            for row in segment_rows[: alpha_boundary_index + 1]
        ):
            raise _ForwardEvaluationUnavailable("ai_forward_evaluation_alpha_preroll_execution_invalid")
        alpha_ineligible_rows = [dict(row) for row in segment_rows[: alpha_boundary_index + 1]]
        preroll = outcomes[alpha_boundary_index]
        segment_rows = segment_rows[alpha_boundary_index + 1 :]
        outcomes = outcomes[alpha_boundary_index + 1 :]
    return policy_version, preroll, outcomes, segment_rows, alpha_ineligible_rows


def _comparison(left: Mapping[str, object], right: Mapping[str, object]) -> JsonDict:
    keys = (
        "total_return_after_fee",
        "max_drawdown",
        "worst_day_return",
        "cvar_20",
        "fees_total",
        "turnover_ratio",
        "average_exposure",
    )
    return {key: (float(left_value - right_value) if (left_value := _finite_float(left.get(key))) is not None and (right_value := _finite_float(right.get(key))) is not None else None) for key in keys}


def _modification_attribution(
    *,
    selection_rows: Sequence[Mapping[str, object]],
    metrics_by_lane: Mapping[str, Mapping[str, object]],
) -> JsonDict:
    result: JsonDict = {}
    for trader in _TRADERS:
        a_metrics = _dict_or_empty(_dict_or_empty(metrics_by_lane.get("A")).get(trader))
        r_metrics = _dict_or_empty(_dict_or_empty(metrics_by_lane.get("R")).get(trader))
        a_returns = _finite_float_list(a_metrics.get("daily_returns"))
        r_returns = _finite_float_list(r_metrics.get("daily_returns"))
        modified_days = [index for index, row in enumerate(selection_rows) if _dict_or_empty(row.get("modified_by_trader")).get(trader) is True]
        discovery_rows = [_list_or_empty(_dict_or_empty(row.get("executed_ai_discovery_symbols_by_trader")).get(trader)) for row in selection_rows]
        raw_available = len(r_returns) == len(selection_rows) == len(a_returns)
        correct = sum(1 for index in modified_days if a_returns[index] > r_returns[index]) if raw_available else None
        wrong = sum(1 for index in modified_days if a_returns[index] < r_returns[index]) if raw_available else None
        result[trader] = {
            "modified_day_count": len(modified_days),
            "ai_minus_raw_positive_day_count": correct,
            "ai_minus_raw_negative_day_count": wrong,
            "ai_minus_raw_flat_day_count": len(modified_days) - correct - wrong if correct is not None and wrong is not None else None,
            "raw_return_attribution_status": "available" if raw_available else "unavailable_f_raw_diagnostic_only",
            "ai_discovery_executed_day_count": sum(1 for symbols in discovery_rows if symbols),
            "ai_discovery_executed_symbol_count": sum(len(symbols) for symbols in discovery_rows),
        }
    return result


def _metric_views(
    *,
    lane_roots: Mapping[str, Path],
    snapshots_by_lane: Mapping[str, Mapping[str, Mapping[str, object]]],
    dates: Sequence[str],
) -> tuple[JsonDict, JsonDict]:
    metrics_by_lane: JsonDict = {}
    for lane in _LANES:
        if lane == "R":
            metrics_by_lane[lane] = {"status": "unavailable_f_raw_diagnostic_only"}
            continue
        snapshots = snapshots_by_lane[lane]
        lane_metrics: JsonDict = {
            "team": _lane_metrics(
                snapshots=snapshots,
                account_root=lane_roots[lane],
                dates=dates,
                trader=None,
            )
        }
        # A unified A account may retain the legacy seat keys as empty
        # compatibility placeholders.  Presence of a key alone must not make
        # those zero-value seats look like a four-seat account; otherwise a
        # historical A snapshot raises while computing a per-seat NAV.
        def _has_usable_legacy_named_seats(snapshot: Mapping[str, object]) -> bool:
            seats = _dict_or_empty(snapshot.get("seats"))
            if any(trader not in seats for trader in _TRADERS):
                return False
            for trader in _TRADERS:
                try:
                    value, _ = _snapshot_value(snapshot, trader)
                except ValueError:
                    return False
                if value <= 0.0:
                    return False
            return True

        has_legacy_named_seats = all(
            _has_usable_legacy_named_seats(snapshot) for snapshot in snapshots.values()
        )
        if lane != "A" or has_legacy_named_seats:
            for trader in _TRADERS:
                lane_metrics[trader] = _lane_metrics(
                    snapshots=snapshots,
                    account_root=lane_roots[lane],
                    dates=dates,
                    trader=trader,
                )
        metrics_by_lane[lane] = lane_metrics
    comparisons: JsonDict = {}
    for label, left_lane, right_lane in (("A-F", "A", "F"), ("F-R", "F", "R"), ("A-R", "A", "R")):
        if "status" in _dict_or_empty(metrics_by_lane.get(right_lane)):
            comparisons[label] = {"status": "unavailable_f_raw_diagnostic_only"}
            continue
        left_metrics = _dict_or_empty(metrics_by_lane[left_lane])
        right_metrics = _dict_or_empty(metrics_by_lane[right_lane])
        comparable_keys = [
            key for key in ("team", *_TRADERS) if key in left_metrics and key in right_metrics
        ]
        comparisons[label] = {
            key: _comparison(
                _dict_or_empty(left_metrics.get(key)),
                _dict_or_empty(right_metrics.get(key)),
            )
            for key in comparable_keys
        }
    return metrics_by_lane, comparisons


def _window_view(
    *,
    lane_roots: Mapping[str, Path],
    snapshots_by_lane: Mapping[str, Mapping[str, Mapping[str, object]]],
    preroll_date: str,
    outcome_dates: Sequence[str],
    selection_rows: Sequence[Mapping[str, object]],
) -> JsonDict:
    metrics_by_lane, comparisons = _metric_views(
        lane_roots=lane_roots,
        snapshots_by_lane=snapshots_by_lane,
        dates=[preroll_date, *outcome_dates],
    )
    modification = _modification_attribution(
        selection_rows=selection_rows,
        metrics_by_lane={lane: _dict_or_empty(metrics_by_lane[lane]) for lane in _LANES},
    )
    outcome_valid_count = sum(1 for row in selection_rows if row.get("outcome_valid") is True)
    ai_call_valid_count = sum(1 for row in selection_rows if row.get("ai_call_valid") is True)
    technical_valid_count = sum(1 for row in selection_rows if row.get("technical_valid") is True)
    fallback_count = sum(1 for row in selection_rows if row.get("fallback_used") is True)
    return {
        "preroll_date": preroll_date,
        "outcome_dates": list(outcome_dates),
        "outcome_day_count": len(outcome_dates),
        "outcome_valid_day_count": outcome_valid_count,
        "ai_call_valid_day_count": ai_call_valid_count,
        "technical_valid_day_count": technical_valid_count,
        "fallback_day_count": fallback_count,
        "future_leakage_zero": all(row.get("leakage_safe") is True for row in selection_rows),
        "metrics_by_lane": metrics_by_lane,
        "comparisons": comparisons,
        "modification_attribution_by_trader": modification,
        "market_states": sorted({str(row.get("market_state") or "") for row in selection_rows if str(row.get("market_state") or "")}),
    }


def _five_day_observations(window: Mapping[str, object]) -> JsonDict:
    metrics_by_lane = _dict_or_empty(window.get("metrics_by_lane"))
    modification = _dict_or_empty(window.get("modification_attribution_by_trader"))
    coverage_ok = int(_finite_float(window.get("outcome_valid_day_count")) or 0) == 5 and window.get("future_leakage_zero") is True
    result: JsonDict = {}
    for trader in _TRADERS:
        a_lane_metrics = _dict_or_empty(metrics_by_lane.get("A"))
        a_metrics = _dict_or_empty(a_lane_metrics.get(trader) or a_lane_metrics.get("team"))
        modified = _dict_or_empty(modification.get(trader))
        modified_day_count = int(_finite_float(modified.get("modified_day_count")) or 0)
        result[trader] = {
            "status": "observed" if coverage_ok else "insufficient_technical_evidence",
            "technical_coverage_ok": coverage_ok,
            "ai_call_valid_day_count": int(_finite_float(window.get("ai_call_valid_day_count")) or 0),
            "fallback_day_count": int(_finite_float(window.get("fallback_day_count")) or 0),
            "future_leakage_zero": window.get("future_leakage_zero") is True,
            "modified_day_count": modified_day_count,
            "actual_change_observed": modified_day_count > 0,
            "risk_observation": {
                "max_drawdown": a_metrics.get("max_drawdown"),
                "worst_day_return": a_metrics.get("worst_day_return"),
                "cvar_20": a_metrics.get("cvar_20"),
            },
            "alpha_decision_allowed": False,
            "rule_admission_allowed": False,
        }
    return result


def _twenty_day_decisions(
    *,
    window: Mapping[str, object],
) -> JsonDict:
    comparisons = _dict_or_empty(window.get("comparisons"))
    metrics_by_lane = _dict_or_empty(window.get("metrics_by_lane"))
    modification = _dict_or_empty(window.get("modification_attribution_by_trader"))
    af = _dict_or_empty(comparisons.get("A-F"))
    decisions: JsonDict = {}
    common_technical = (
        int(_finite_float(window.get("outcome_valid_day_count")) or 0) == 20
        and int(_finite_float(window.get("technical_valid_day_count")) or 0) >= 19
        and window.get("future_leakage_zero") is True
    )
    unified_a_account = not all(
        trader in _dict_or_empty(metrics_by_lane.get("A")) for trader in _TRADERS
    )
    for trader in _TRADERS:
        modified_count = int(_finite_float(_dict_or_empty(modification.get(trader)).get("modified_day_count")) or 0)
        if unified_a_account:
            decisions[trader] = {
                "decision": "unavailable_unified_account_threshold_not_preregistered",
                "return_mcid": None,
                "mdd_worsen_tolerance": None,
                "technical_ok": common_technical and modified_count >= 3,
                "modified_day_count": modified_count,
                "preregistered_threshold_available": False,
            }
            continue
        limits = _PREREGISTERED_LIMITS[trader]
        delta = _dict_or_empty(af.get(trader))
        a_metrics = _dict_or_empty(_dict_or_empty(metrics_by_lane.get("A")).get(trader))
        f_metrics = _dict_or_empty(_dict_or_empty(metrics_by_lane.get("F")).get(trader))
        r_metrics = _dict_or_empty(_dict_or_empty(metrics_by_lane.get("R")).get(trader))
        return_delta = float(_finite_float(delta.get("total_return_after_fee")) or 0.0)
        mdd_delta = float(_finite_float(delta.get("max_drawdown")) or 0.0)
        worst_a = float(_finite_float(a_metrics.get("worst_day_return")) or 0.0)
        worst_f = float(_finite_float(f_metrics.get("worst_day_return")) or 0.0)
        worst_r = float(_finite_float(r_metrics.get("worst_day_return")) or 0.0)
        technical_ok = common_technical and modified_count >= 3
        mdd_improved = mdd_delta <= -limits[1]
        mdd_not_too_worse = mdd_delta <= limits[1]
        tail_improved = worst_a >= max(worst_f, worst_r)
        if not technical_ok:
            decision = "insufficient_technical_evidence"
        elif return_delta <= -limits[0] and not mdd_improved and not tail_improved:
            decision = "stop"
        elif (return_delta >= limits[0] and mdd_not_too_worse) or (mdd_improved and return_delta >= -limits[0]):
            decision = "continue"
        else:
            decision = "narrow_observe"
        decisions[trader] = {
            "decision": decision,
            "return_mcid": limits[0],
            "mdd_worsen_tolerance": limits[1],
            "technical_ok": technical_ok,
            "modified_day_count": modified_count,
        }
    return decisions


def _af_direction(window: Mapping[str, object], trader: str) -> str:
    comparisons = _dict_or_empty(window.get("comparisons"))
    af = _dict_or_empty(comparisons.get("A-F"))
    delta = _dict_or_empty(af.get(trader) or af.get("team"))
    value = _finite_float(delta.get("total_return_after_fee")) or 0.0
    if value > 1e-12:
        return "positive"
    if value < -1e-12:
        return "negative"
    return "flat"


def _fixed_checkpoints(
    *,
    lane_roots: Mapping[str, Path],
    snapshots_by_lane: Mapping[str, Mapping[str, Mapping[str, object]]],
    preroll_date: str,
    outcome_dates: Sequence[str],
    selection_rows: Sequence[Mapping[str, object]],
) -> JsonDict:
    outcome_count = len(outcome_dates)
    checkpoints: JsonDict = {
        f"day_{horizon}": {
            "status": "not_due",
            "remaining_outcome_days": max(0, horizon - outcome_count),
        }
        for horizon in (5, 20, 60)
    }

    windows: list[JsonDict] = []
    for start, end in ((0, 20), (20, 40), (40, 60)):
        if outcome_count < end:
            break
        window_preroll = preroll_date if start == 0 else str(outcome_dates[start - 1])
        windows.append(
            _window_view(
                lane_roots=lane_roots,
                snapshots_by_lane=snapshots_by_lane,
                preroll_date=window_preroll,
                outcome_dates=outcome_dates[start:end],
                selection_rows=selection_rows[start:end],
            )
        )

    if outcome_count >= 5:
        day_5_window = _window_view(
            lane_roots=lane_roots,
            snapshots_by_lane=snapshots_by_lane,
            preroll_date=preroll_date,
            outcome_dates=outcome_dates[:5],
            selection_rows=selection_rows[:5],
        )
        checkpoints["day_5"] = {
            "status": "due",
            "scope": "technical_and_risk_observation_only",
            "window": day_5_window,
            "observations_by_trader": _five_day_observations(day_5_window),
            "alpha_decision_allowed": False,
            "rule_admission_allowed": False,
        }
    if windows:
        checkpoints["day_20"] = {
            "status": "due",
            "window": windows[0],
            "decisions_by_trader": _twenty_day_decisions(
                window=windows[0],
            ),
        }
    horizon = 60
    required_windows = 3
    if len(windows) >= required_windows:
        aggregate = _window_view(
            lane_roots=lane_roots,
            snapshots_by_lane=snapshots_by_lane,
            preroll_date=preroll_date,
            outcome_dates=outcome_dates[:horizon],
            selection_rows=selection_rows[:horizon],
        )
        aggregate_af = _dict_or_empty(_dict_or_empty(aggregate.get("comparisons")).get("A-F"))
        unified_a_account = not all(
            trader in _dict_or_empty(_dict_or_empty(aggregate.get("metrics_by_lane")).get("A"))
            for trader in _TRADERS
        )
        decisions: JsonDict = {}
        for trader in _TRADERS:
            directions = [_af_direction(window, trader) for window in windows[:required_windows]]
            modified_day_counts = [
                int(_finite_float(_dict_or_empty(_dict_or_empty(window.get("modification_attribution_by_trader")).get(trader)).get("modified_day_count")) or 0) for window in windows[:required_windows]
            ]
            aggregate_delta = float(
                _finite_float(
                    _dict_or_empty(aggregate_af.get(trader) or aggregate_af.get("team")).get(
                        "total_return_after_fee"
                    )
                )
                or 0.0
            )
            window_technical = all(
                int(_finite_float(window.get("outcome_valid_day_count")) or 0) == 20
                and int(_finite_float(window.get("technical_valid_day_count")) or 0) >= 19
                and window.get("future_leakage_zero") is True
                for window in windows[:required_windows]
            )
            directions_positive = all(value == "positive" for value in directions)
            override_evidence_ok = all(count >= 3 for count in modified_day_counts)
            market_states = {str(value) for window in windows[:required_windows] for value in _list_or_empty(window.get("market_states")) if str(value)}
            market_state_ok = len(market_states) >= 2
            threshold_available = not unified_a_account
            criteria_met = threshold_available and window_technical and override_evidence_ok and directions_positive and aggregate_delta > 0.0 and market_state_ok
            decisions[trader] = {
                "criteria_met": criteria_met,
                "window_directions": directions,
                "window_modified_day_counts": modified_day_counts,
                "override_evidence_ok": override_evidence_ok,
                "aggregate_a_minus_f_return": aggregate_delta,
                "window_technical_ok": window_technical,
                "market_state_count": len(market_states),
                "market_state_ok": market_state_ok,
                "preregistered_threshold_available": threshold_available,
                "rule_candidate_review_eligible": criteria_met,
            }
        checkpoints[f"day_{horizon}"] = {
            "status": "due",
            "windows": windows[:required_windows],
            "aggregate": aggregate,
            "decisions_by_trader": decisions,
            "separate_user_approval_required": True,
        }
    return checkpoints


def build_ai_trading_decision_forward_evaluation(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    formal_account_root: str | Path = DEFAULT_FORMAL_ACCOUNT_ROOT,
    outcome_end_date: str | None = None,
) -> JsonDict:
    """Build the current contiguous-policy F/R/A forward evaluation without writes."""
    outcome_cutoff: str | None = None
    if outcome_end_date is not None:
        try:
            outcome_cutoff = date.fromisoformat(outcome_end_date).isoformat()
        except ValueError as exc:
            raise ValueError("ai_forward_evaluation_outcome_end_date_invalid") from exc
    project = Path(project_root)
    research, formal = _resolve_roots(
        project_root=project,
        research_root=research_root,
        formal_account_root=formal_account_root,
    )
    lane_roots = {"F": formal, "A": research / "accounts" / "A"}
    a_epoch = _read_json(lane_roots["A"] / "account_epoch.json") or {}
    seed_date = str(a_epoch.get("seed_as_of_date") or "")
    if (
        str(a_epoch.get("lane_id") or "") != "A"
        or a_epoch.get("research_only") is not True
        or not str(a_epoch.get("seed_state_digest") or "")
        or not seed_date
    ):
        raise ValueError("ai_forward_evaluation_seed_identity_invalid")
    try:
        seed_date = date.fromisoformat(seed_date).isoformat()
    except ValueError as exc:
        raise ValueError("ai_forward_evaluation_seed_identity_invalid") from exc
    a_days = [
        day for day in _snapshot_days(lane_roots["A"])
        if day >= seed_date and (outcome_cutoff is None or day <= outcome_cutoff)
    ]
    formal_days = set(_snapshot_days(formal))
    missing_formal = [day for day in a_days if day not in formal_days]
    if not a_days or a_days[0] != seed_date or missing_formal:
        # A completed retro period may end before the A lane was seeded.  That
        # is a stable "no complete F/A window" fact, not a changing account
        # corruption signal; keep the reason idempotent across later reruns.
        no_a_window_reason = (
            "outcome_end_date_has_no_complete_f_a_window"
            if outcome_cutoff is not None and outcome_cutoff < seed_date
            else "a_epoch_seed_snapshot_missing"
        )
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "reasons": [
                f"formal_account_days_missing:{','.join(missing_formal)}"
                if missing_formal else no_a_window_reason
            ],
            "research_only": True,
            "write_performed": False,
        }
    # Never bridge a missing A day by intersecting dates; such a window would
    # hide a missing execution and attribute a multi-day return to one plan.
    missing_a = sorted(day for day in formal_days if seed_date <= day <= a_days[-1] and day not in a_days)
    if missing_a:
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "reasons": [f"a_account_days_missing:{','.join(missing_a)}"],
            "research_only": True,
            "write_performed": False,
        }
    all_outcomes = a_days[1:]
    outbox_by_request_id, outbox_request_ids_by_plan_day = _outbox_index(research)
    try:
        selection_rows = _selection_rows(
            research_root=research,
            a_account_root=lane_roots["A"],
            outcome_days=all_outcomes,
            outbox_by_request_id=outbox_by_request_id,
            outbox_request_ids_by_plan_day=outbox_request_ids_by_plan_day,
        )
    except _ForwardEvaluationUnavailable as exc:
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "research_only": True,
            "write_performed": False,
            "reasons": [str(exc)],
            "outcome_dates": list(all_outcomes),
            "outcome_day_count": len(all_outcomes),
            "ai_call_valid_day_count": 0,
            "technical_valid_day_count": 0,
            "selection_evidence": [],
        }
    invalid_validated_rows = [row for row in selection_rows if str(row.get("selection_source") or "") == "validated" and row.get("ai_call_valid") is not True]
    if invalid_validated_rows:
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "research_only": True,
            "write_performed": False,
            "reasons": ["validated_ai_artifact_not_currently_validated:" + ",".join(str(row.get("execution_date") or "") for row in invalid_validated_rows)],
            "outcome_dates": [str(row.get("execution_date") or "") for row in selection_rows],
            "outcome_day_count": len(selection_rows),
            "ai_call_valid_day_count": 0,
            "technical_valid_day_count": 0,
            "selection_evidence": selection_rows,
        }
    try:
        (
            policy_version,
            preroll,
            outcomes,
            segment_selections,
            alpha_ineligible_selections,
        ) = _current_policy_segment(
            account_days=a_days,
            selection_rows=selection_rows,
        )
    except _ForwardEvaluationUnavailable as exc:
        latest_policy_version = str(selection_rows[-1].get("policy_version") or "")
        start = len(selection_rows) - 1
        while start > 0 and str(selection_rows[start - 1].get("policy_version") or "") == latest_policy_version:
            start -= 1
        conflicting_rows = [dict(row) for row in selection_rows[start:]]
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "research_only": True,
            "write_performed": False,
            "reasons": [str(exc)],
            "policy_version": latest_policy_version or None,
            "outcome_dates": [str(row.get("execution_date") or "") for row in conflicting_rows],
            "outcome_day_count": len(conflicting_rows),
            "ai_call_valid_day_count": 0,
            "technical_valid_day_count": 0,
            "selection_evidence": conflicting_rows,
        }
    observed_segment_selections = list(segment_selections)
    excluded_selections: JsonRows = []
    first_invalid_index = next(
        (
            index
            for index, row in enumerate(segment_selections)
            if _dict_or_empty(row.get("execution_evidence")).get("valid") is not True
        ),
        None,
    )
    if first_invalid_index is not None:
        excluded_selections = [dict(row) for row in segment_selections[first_invalid_index:]]
        segment_selections = segment_selections[:first_invalid_index]
        outcomes = outcomes[:first_invalid_index]
    dates = [preroll, *outcomes]
    cost_error = _f_a_execution_condition_evidence_error(
        project=project, research=research, formal=formal,
        selections=[row for row in selection_rows if str(row.get("execution_date") or "") <= dates[-1]] if outcomes else [],
    )
    if cost_error is not None:
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "research_only": True,
            "write_performed": False,
            "reasons": [cost_error],
            "outcome_dates": list(outcomes),
            "outcome_day_count": len(outcomes),
            "ai_call_valid_day_count": 0,
            "technical_valid_day_count": 0,
            "selection_evidence": selection_rows,
        }
    snapshots_by_lane = {lane: _load_snapshots(root, dates) for lane, root in lane_roots.items()}
    seeds = (
        {lane: snapshots[seed_date] for lane, snapshots in snapshots_by_lane.items()}
        if seed_date == preroll
        else {lane: _load_snapshots(root, [seed_date])[seed_date] for lane, root in lane_roots.items()}
    )
    seed_error = None
    if _seed_state_digest(seeds["F"]) != a_epoch["seed_state_digest"]:
        seed_error = "ai_forward_evaluation_formal_seed_state_mismatch"
    elif _digest_payload(_seed_account_state(seeds["A"])) != _digest_payload(_seed_account_state(seeds["F"])):
        seed_error = "ai_forward_evaluation_a_seed_state_mismatch"
    if seed_error is not None:
        return {
            "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
            "status": "unavailable",
            "research_only": True,
            "write_performed": False,
            "reasons": [seed_error],
            "outcome_dates": list(outcomes),
            "outcome_day_count": len(outcomes),
            "ai_call_valid_day_count": 0,
            "technical_valid_day_count": 0,
            "selection_evidence": selection_rows,
        }
    metrics_by_lane, comparisons = _metric_views(
        lane_roots=lane_roots,
        snapshots_by_lane=snapshots_by_lane,
        dates=dates,
    )
    modification = _modification_attribution(
        selection_rows=segment_selections,
        metrics_by_lane={lane: _dict_or_empty(metrics_by_lane[lane]) for lane in _LANES},
    )
    outcome_valid_count = sum(1 for row in segment_selections if row.get("outcome_valid") is True)
    ai_call_valid_count = sum(1 for row in segment_selections if row.get("ai_call_valid") is True)
    technical_valid_count = sum(1 for row in segment_selections if row.get("technical_valid") is True)
    fallback_count = sum(1 for row in segment_selections if row.get("fallback_used") is True)
    outcome_count = len(outcomes)
    checkpoints = _fixed_checkpoints(
        lane_roots=lane_roots,
        snapshots_by_lane=snapshots_by_lane,
        preroll_date=preroll,
        outcome_dates=outcomes,
        selection_rows=segment_selections,
    )
    return {
        "schema_version": FORWARD_EVALUATION_SCHEMA_VERSION,
        "status": "ready" if outcome_count >= 20 else "collecting",
        "research_only": True,
        "write_performed": False,
        "policy_version": policy_version or None,
        "preroll_date": preroll,
        "outcome_dates": outcomes,
        "outcome_day_count": outcome_count,
        "observed_outcome_day_count": len(observed_segment_selections),
        "alpha_ineligible_outcome_dates": [
            str(row.get("execution_date") or "")
            for row in alpha_ineligible_selections
        ],
        "excluded_outcome_dates": [
            str(row.get("execution_date") or "") for row in excluded_selections
        ],
        "evaluation_gaps": [
            str(
                _dict_or_empty(row.get("execution_evidence")).get("status")
                or "outcome_invalid"
            )
            for row in excluded_selections
        ],
        "outcome_valid_day_count": outcome_valid_count,
        "ai_call_valid_day_count": ai_call_valid_count,
        "fallback_day_count": fallback_count,
        "technical_valid_day_count": technical_valid_count,
        "technical_coverage_ratio": (float(technical_valid_count / outcome_count) if outcome_count else None),
        "future_leakage_zero": all(row.get("leakage_safe") is True for row in segment_selections),
        "seed_state_digest": str(a_epoch.get("seed_state_digest") or ""),
        "metrics_by_lane": metrics_by_lane,
        "comparisons": comparisons,
        "modification_attribution_by_trader": modification,
        "checkpoints": checkpoints,
        "selection_evidence": segment_selections,
        "alpha_ineligible_selection_evidence": alpha_ineligible_selections,
        "excluded_selection_evidence": excluded_selections,
        "metric_semantics": {
            "max_drawdown": "positive_loss_magnitude",
            "main_comparison": "A-F",
            "diagnostic_comparisons": ["F-R", "A-R"],
            "failed_ai_days": "included_via_A_no_order_carry_forward_intention_to_treat",
            "statistical_unit": "daily_seat_portfolio_return",
        },
    }


__all__ = [
    "FORWARD_EVALUATION_SCHEMA_VERSION",
    "build_ai_trading_decision_forward_evaluation",
]
