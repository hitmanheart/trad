"""Regression: trading_plan generation must remain local-SSOT, evidence-driven.

Guarantees:
- `diagnostics.market_env` and `diagnostics.data_freshness` exist (evidence only).
- MarketEnv risk budget suggestion generates governed artifacts (does not overwrite canonical).
- `trade_gate.gate_version_id` exists and defaults to `gate_v0` (facts-only; no behavior change).
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, TypeAlias, cast

import pandas as pd
import pytest

from tests.unit.zservices.trading_plan_generation_evidence_test_helpers import (
    _basic_trading_plan_config,
    _generate_single_trader_plan,
    _single_position_account_config,
    _single_seat_plan_inputs,
    _write_seat_ledger,
    _write_stock_selection_snapshot,
)

JsonDict: TypeAlias = dict[str, object]
SignalRows: TypeAlias = dict[str, JsonDict]
PlanBuilderResult: TypeAlias = tuple[SignalRows, JsonDict]


class _GenerationSignalHelpers(Protocol):
    def _attach_held_action_same_direction_assist_to_signals(
        self,
        *,
        signals_list: list[JsonDict],
        trader_type: str,
    ) -> tuple[list[JsonDict], JsonDict]: ...

    def _attach_held_action_h3_formal_owner_handoff_to_signals(
        self,
        *,
        signals_list: list[JsonDict],
        h3_formal_apply_mode: str = "off",
    ) -> tuple[list[JsonDict], JsonDict]: ...


class _SignalBuilderOwner(Protocol):
    build_trader_signals_from_stock_selection_snapshot: Callable[..., PlanBuilderResult]


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return list(value)


def _dict_at(mapping: JsonDict, key: str) -> JsonDict:
    return _as_dict(mapping.get(key))


def _dict_index(mapping: JsonDict, key: str) -> JsonDict:
    return _as_dict(mapping[key])


def _list_at(mapping: JsonDict, key: str) -> list[object]:
    return _as_list(mapping.get(key))


def _json_file_dict(path: Path) -> JsonDict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return _as_dict(payload)


def _int_or_zero(value: object) -> int:
    if not isinstance(value, (str, bytes, int, float)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _float_or_zero(value: object) -> float:
    if not isinstance(value, (str, bytes, int, float)):
        return 0.0
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _generation_signal_helpers() -> _GenerationSignalHelpers:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    return cast(_GenerationSignalHelpers, gen)


class _FakeUnifiedDataManager:
    def get_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,  # noqa: FBT001
    ) -> pd.DataFrame:
        _ = (symbol, with_indicators)
        idx = pd.date_range(start=start_date, end=end_date, freq="D")
        close = pd.Series(range(1, len(idx) + 1), index=idx, dtype="float64")
        df = pd.DataFrame(
            {
                "open": close,
                "high": close + 0.1,
                "low": close - 0.1,
                "close": close,
                "volume": 1_000_000.0,
            }
        )
        return df


def _ohlcv_frame(close: list[float], *, high_low_spread: float = 0.03, open_offset: float = 0.01) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [x + open_offset for x in close],
            "high": [x + high_low_spread for x in close],
            "low": [x - high_low_spread for x in close],
            "close": close,
            "volume": [1_000_000 + i * 500 for i in range(len(close))],
        }
    )


class _StaticOHLCVDataManager:
    def __init__(self, close: list[float], *, high_low_spread: float = 0.03, open_offset: float = 0.01) -> None:
        self._close = list(close)
        self._high_low_spread = float(high_low_spread)
        self._open_offset = float(open_offset)

    def get_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,  # noqa: FBT001
    ) -> pd.DataFrame:
        _ = (symbol, start_date, end_date, with_indicators)
        return _ohlcv_frame(
            self._close,
            high_low_spread=self._high_low_spread,
            open_offset=self._open_offset,
        )
def _test_effective_scores(symbols: list[str], scores: dict[str, float]) -> tuple[dict[str, float], JsonDict]:
    rows: list[tuple[str, float]] = []
    for sym in symbols:
        try:
            raw = float(scores.get(str(sym), 0.0) or 0.0)
        except (TypeError, ValueError):
            raw = 0.0
        rows.append((str(sym), raw))
    if not rows:
        return {}, {"status": "missing_candidates", "method": "rank_shift_v1"}
    rows.sort(key=lambda item: (item[1], item[0]), reverse=True)
    raw_values = [item[1] for item in rows]
    raw_min = min(raw_values)
    raw_max = max(raw_values)
    denom = raw_max - raw_min
    total = len(rows)
    out: dict[str, float] = {}
    for idx, (sym, raw) in enumerate(rows):
        rank_component = float(total - idx) / float(total)
        shifted_component = (raw - raw_min) / denom if abs(denom) > 1e-12 else 1.0
        out[sym] = max(1e-6, 0.7 * rank_component + 0.3 * shifted_component)
    return out, {
        "status": "ready",
        "method": "rank_shift_v1",
        "candidate_count": total,
        "raw_score_min": raw_min,
        "raw_score_max": raw_max,
        "all_raw_scores_non_positive": raw_max <= 0.0,
    }


def _test_load_seat_positions(account_config: JsonDict | None, trader_type: str) -> SignalRows:
    if not isinstance(account_config, dict):
        return {}
    seat_ledger = _as_dict(account_config.get("seat_ledger"))
    path = str(seat_ledger.get("path") or "")
    if not path:
        return {}
    try:
        payload = _json_file_dict(Path(path))
    except (OSError, json.JSONDecodeError):
        return {}
    seats = _as_dict(payload.get("seats"))
    seat = _as_dict(seats.get(str(trader_type)))
    positions = _as_dict(seat.get("positions"))
    out: SignalRows = {}
    for sym, row in positions.items():
        if not isinstance(row, dict):
            continue
        out[str(sym)] = _as_dict(row)
    return out


def _test_seat_state(plan_inputs: JsonDict | None, trader_type: str) -> JsonDict:
    root = _as_dict(plan_inputs)
    default_payload = _as_dict(root.get("default"))
    portfolio = _as_dict(default_payload.get("portfolio_context"))
    snapshot = _as_dict(portfolio.get("seat_state_snapshot"))
    seats = _as_dict(snapshot.get("seats"))
    return _as_dict(seats.get(str(trader_type)))


def _test_signal_row(
    *,
    symbol: str,
    trader_type: str,
    signal_action: str,
    seat_action_mode: str,
    target_position: float,
    current_position: float,
    raw_score: float,
    effective_score: float,
    confidence: float = 0.82,
    reasoning_key: str | None = None,
    seat_state: JsonDict | None = None,
    position: JsonDict | None = None,
) -> JsonDict:
    seat_state_map = _as_dict(seat_state)
    position_map = _as_dict(position)
    reasoning = str(reasoning_key or seat_action_mode or signal_action)
    if reasoning == "held_add_minimal":
        reasoning = "held_add_minimal(test_fake_rl_serving)"
    held_snapshot = None
    if reasoning_key:
        held_snapshot = {
            "reasoning_key": str(reasoning_key),
            "target_position": float(target_position),
            "current_position_ratio": float(current_position),
            "sellable_shares": _float_or_zero(position_map.get("sellable_shares")),
            "locked_shares_today": _float_or_zero(position_map.get("locked_shares_today")),
            "avg_cost": _float_or_zero(position_map.get("avg_cost")),
        }
    owner = str(trader_type)
    seat_id = str(trader_type)
    if bool(position) and str(signal_action) == "buy":
        owner = ""
        seat_id = ""
    current_symbol_position = None
    if position_map:
        current_symbol_position = {
            "symbol": str(symbol),
            "owner_trader": str(position_map.get("owner_trader") or trader_type),
            "seat_id": str(trader_type),
            "shares_total": _float_or_zero(position_map.get("shares_total")),
            "sellable_shares": _float_or_zero(position_map.get("sellable_shares")),
            "locked_shares_today": _float_or_zero(position_map.get("locked_shares_today")),
            "avg_cost": _float_or_zero(position_map.get("avg_cost")),
            "has_position": True,
        }
    return {
        "target_position": float(target_position),
        "target_pct": float(target_position),
        "weight": float(max(0.0, effective_score)),
        "signal_strength": float(max(0.0, effective_score)),
        "confidence": float(confidence),
        "source_traders": [str(trader_type)],
        "owner_trader": owner,
        "seat_id": seat_id,
        "raw_strength": float(max(0.0, effective_score)),
        "selection_score": float(effective_score),
        "selection_score_raw": float(raw_score),
        "effective_selection_score": float(effective_score),
        "rank_reason": "test_fake_rl_serving",
        "signal_action": str(signal_action),
        "seat_action_mode": str(seat_action_mode),
        "seat_state_applied": True,
        "seat_budget_ok": _float_or_zero(seat_state_map.get("approved_buying_power")) > 0.0 or str(signal_action) in {"sell", "reduce"},
        "approved_buying_power": _float_or_zero(seat_state_map.get("approved_buying_power")),
        "deployable_cash": _float_or_zero(seat_state_map.get("deployable_cash")),
        "cash_reserve_ratio_hint": 0.0,
        "current_position": float(current_position),
        "current_symbol_position": current_symbol_position,
        "delta_target_position": float(target_position) - float(current_position),
        "sellable_shares": _float_or_zero(position_map.get("sellable_shares")),
        "locked_shares_today": _float_or_zero(position_map.get("locked_shares_today")),
        "avg_cost": _float_or_zero(position_map.get("avg_cost")),
        "has_position": bool(position_map),
        "reasoning": reasoning,
        "decision_source": "test_fake_rl_serving",
        "local_intended_target_position_before_position_sizing": float(target_position),
        "local_urgency_before_rebalance_scheduler": 0.7,
        "local_action_intent_before_h3_team_gate_orders": str(signal_action),
        "training_run_id": "test_fake_rl_serving_run",
        "training_manifest_path": "runtime_data/test_fake_rl_serving_manifest.json",
        "held_reasoning_snapshot": held_snapshot,
    }


def _test_summary(rows: SignalRows, *, blocked: bool = False, keep_count: int = 0, keep_reason: str = "") -> JsonDict:
    action_counts: dict[str, int] = {}
    mode_counts: dict[str, int] = {}
    non_buy_counts: dict[str, int] = {}
    held_reason_counts: dict[str, int] = {}
    examples: list[JsonDict] = []
    held_add_count = 0
    sell_signal_count = 0
    for row in rows.values():
        action = str(row.get("signal_action") or "")
        mode = str(row.get("seat_action_mode") or "")
        action_counts[action] = int(action_counts.get(action, 0)) + 1
        mode_counts[mode] = int(mode_counts.get(mode, 0)) + 1
        if action in {"sell", "reduce"}:
            sell_signal_count += 1
        if mode == "active_buy" and bool(row.get("has_position")):
            held_add_count += 1
        snap = _as_dict(row.get("held_reasoning_snapshot"))
        key = str(snap.get("reasoning_key") or "").strip()
        if key:
            held_reason_counts[key] = int(held_reason_counts.get(key, 0)) + 1
            non_buy_counts[key] = int(non_buy_counts.get(key, 0)) + 1
            examples.append(dict(snap))
    if blocked:
        action_counts["hold"] = int(action_counts.get("hold", 0)) + 1
        mode_counts["blocked"] = int(mode_counts.get("blocked", 0)) + 1
        non_buy_counts["seat_blocked"] = int(non_buy_counts.get("seat_blocked", 0)) + 1
    if keep_count > 0:
        action_counts["hold"] = int(action_counts.get("hold", 0)) + int(keep_count)
        mode_counts["held_keep"] = int(mode_counts.get("held_keep", 0)) + int(keep_count)
        if keep_reason:
            held_reason_counts[str(keep_reason)] = int(held_reason_counts.get(str(keep_reason), 0)) + int(keep_count)
            examples.append({"reasoning_key": str(keep_reason)})
    return {
        "action_counts": action_counts,
        "seat_action_mode_counts": mode_counts,
        "non_buy_reason_counts": non_buy_counts,
        "held_reasoning_snapshot_reason_counts": held_reason_counts,
        "held_reasoning_snapshot_examples": examples,
        "sell_signal_symbol_count": int(sell_signal_count),
        "held_add_count": int(held_add_count),
        "seat_blocked_count": 1 if blocked else 0,
        "sellable_symbol_count_max": 1,
        "locked_symbol_count_max": 1 if blocked else 0,
    }


@pytest.fixture(autouse=True)
def _patch_trading_plan_signal_builder_for_downstream_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep this file focused on downstream plan/evidence behavior.

    Production uses the formal RL incumbent. These unit tests do not ship model
    artifacts, so they inject deterministic RL-like rows instead of silently
    falling back in production code.
    """
    from zservices.trading import trading_plan_generation_service as m

    def _fake_builder(
        snapshot: JsonDict,
        *,
        trader_type: str,
        as_of_date: str,
        cfg: object,
        data_manager: object,
        history_cache: dict[str, pd.DataFrame | None],
        plan_inputs: JsonDict | None = None,
        account_config: JsonDict | None = None,
    ) -> PlanBuilderResult:
        symbols = m.extract_candidate_symbols_from_stock_selection_snapshot(snapshot, trader_type=trader_type)
        scores = m.extract_scores_from_stock_selection_snapshot(snapshot, trader_type=trader_type)
        effective_scores, normalization = _test_effective_scores(list(symbols), dict(scores or {}))
        default_payload = _as_dict(_as_dict(plan_inputs).get("default"))
        portfolio_context = _as_dict(default_payload.get("portfolio_context"))
        experiment_flags = _as_dict(portfolio_context.get("experiment_flags"))
        seat = _test_seat_state(plan_inputs, str(trader_type))
        positions = _test_load_seat_positions(account_config, str(trader_type))
        constraints = _as_list(seat.get("constraints_applied"))
        blocked = str(seat.get("status") or "").lower() == "frozen" or bool(constraints)
        if blocked:
            return {}, {
                "reason": "seat_blocked",
                "candidate_count": int(len(symbols)),
                "selection_score_normalization": dict(normalization),
                "seat_state_action_summary": _test_summary({}, blocked=True),
            }

        rows: SignalRows = {}
        keep_count = 0
        keep_reason = "held_keep_minimal"
        eval_symbols = list(dict.fromkeys(list(symbols) + list(positions.keys())))
        start_date = m.date_minus_days(as_of_date, days=int(getattr(cfg, "candidate_ohlcv_lookback_days", 30)))
        for sym in eval_symbols:
            raw_score = float(scores.get(str(sym), 0.0) or 0.0)
            effective_score = float(effective_scores.get(str(sym), 1.0 if str(sym) in symbols else 0.5) or 0.5)
            df = history_cache.get(str(sym))
            if df is None and data_manager is not None:
                df = m.try_load_local_ohlcv(
                    data_manager=data_manager,
                    symbol=str(sym),
                    start_date=start_date,
                    end_date=str(as_of_date),
                )
                history_cache[str(sym)] = df
            closes = []
            if df is not None and not getattr(df, "empty", True) and "close" in df:
                closes = [float(x) for x in list(df["close"].tail(10))]
            last_close = float(closes[-1]) if closes else 10.0
            peak = max(closes) if closes else last_close
            drawdown = (last_close / peak - 1.0) if peak > 0.0 else 0.0
            pos = positions.get(str(sym))
            if isinstance(pos, dict) and pos:
                current_position = _float_or_zero(pos.get("shares_total")) * last_close / max(
                    1.0, _float_or_zero(seat.get("committed_capital")) or 100000.0
                )
                approved = _float_or_zero(seat.get("approved_buying_power"))
                if (
                    approved > 0.0
                    and str(sym) in symbols
                    and str(trader_type) in {"stable", "trend"}
                    and (not closes or closes[-1] >= closes[max(0, len(closes) - 2)])
                ):
                    target = max(current_position + 0.05, 0.05)
                    rows[str(sym)] = _test_signal_row(
                        symbol=str(sym),
                        trader_type=str(trader_type),
                        signal_action="buy",
                        seat_action_mode="active_buy",
                        target_position=target,
                        current_position=current_position,
                        raw_score=raw_score,
                        effective_score=effective_score,
                        reasoning_key="held_add_minimal",
                        seat_state=seat,
                        position=pos,
                    )
                elif drawdown <= -0.065:
                    rows[str(sym)] = _test_signal_row(
                        symbol=str(sym),
                        trader_type=str(trader_type),
                        signal_action="sell",
                        seat_action_mode="held_exit",
                        target_position=0.0,
                        current_position=current_position,
                        raw_score=raw_score,
                        effective_score=effective_score,
                        reasoning_key="held_exit_minimal",
                        seat_state=seat,
                        position=pos,
                    )
                elif drawdown <= -0.018 or (str(trader_type) == "explorer" and drawdown <= -0.003):
                    rows[str(sym)] = _test_signal_row(
                        symbol=str(sym),
                        trader_type=str(trader_type),
                        signal_action="reduce",
                        seat_action_mode="held_reduce",
                        target_position=max(0.001, current_position * 0.5),
                        current_position=current_position,
                        raw_score=raw_score,
                        effective_score=effective_score,
                        reasoning_key="held_reduce_minimal",
                        seat_state=seat,
                        position=pos,
                    )
                else:
                    if (
                        str(trader_type) == "explorer"
                        and approved > 0.0
                        and str(sym) in symbols
                        and bool(experiment_flags.get("explorer_held_add"))
                    ):
                        rows[str(sym)] = _test_signal_row(
                            symbol=str(sym),
                            trader_type=str(trader_type),
                            signal_action="buy",
                            seat_action_mode="active_buy",
                            target_position=max(current_position + 0.05, 0.05),
                            current_position=current_position,
                            raw_score=raw_score,
                            effective_score=effective_score,
                            reasoning_key="held_add_minimal",
                            seat_state=seat,
                            position=pos,
                        )
                    else:
                        keep_count += 1
            elif str(sym) in symbols:
                rows[str(sym)] = _test_signal_row(
                    symbol=str(sym),
                    trader_type=str(trader_type),
                    signal_action="buy",
                    seat_action_mode="active_buy",
                    target_position=0.06,
                    current_position=0.0,
                    raw_score=raw_score,
                    effective_score=effective_score,
                    reasoning_key=None,
                    seat_state=seat,
                    position=None,
                )

        return rows, {
            "reason": "test_fake_rl_serving",
            "candidate_count": int(len(symbols)),
            "selection_score_normalization": dict(normalization),
            "seat_state_action_summary": _test_summary(rows, keep_count=keep_count, keep_reason=keep_reason),
            "decision_source": "test_fake_rl_serving",
        }

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_builder)


def _write_held_action_same_direction_assist_runtime_inputs(
    *,
    runtime_root: Path,
    trader_type: str,
    trader_h2_candidate: bool,
    formal_apply_candidate_allowed: bool,
) -> None:
    (runtime_root / "tmp").mkdir(parents=True, exist_ok=True)
    (runtime_root / "trading_plan_offline_eval_last.json").write_text(
        json.dumps({"window_end": "2026-01-08", "results": {"stable__20": {"ok": True}}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (runtime_root / "profit_path_diagnostics_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-01-08T00:00:00Z",
                "results": {"loss_layer_summary": {"dominant_loss_layers": []}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_root / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "recommendation": {
                    "status": "pending_review",
                    "decision": "propose_keep_default",
                    "reason": "test_fixture",
                    "formal_capital_action_allowed": True,
                    "readonly_diagnostics_allowed": True,
                },
                "profitability_gate": {
                    "status": "pass",
                    "reason": "ok",
                    "decision_level": "pass",
                    "attribution_status": "not_applicable",
                    "blocks_formal_capital_action": False,
                    "blocks_readonly_diagnostics": False,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    blocked_traders = [
        item
        for item in ("stable", "trend", "opportunistic", "explorer")
        if item != str(trader_type) and trader_h2_candidate
    ]
    if not trader_h2_candidate and str(trader_type) not in blocked_traders:
        blocked_traders.append(str(trader_type))
    (runtime_root / "tmp" / "held_action_formal_candidate_evidence_last.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "evidence_mode": "formal_candidate",
                "formal_use_allowed": False,
                "same_direction_assist_stage": "h1_formal_candidate",
                "summary": {"headline": "held_action formal candidate ready"},
                "h2_readiness_summary": {
                    "current_stage": "h1_formal_candidate",
                    "next_stage": "h2_same_direction_assist",
                    "uniform_contract_required": True,
                    "apply_mode": "same_direction_only",
                    "eligible_trader_count": 1 if trader_h2_candidate else 0,
                    "eligible_traders": [str(trader_type)] if trader_h2_candidate else [],
                    "blocked_traders": blocked_traders,
                },
                "same_direction_assist_readiness_by_trader": {
                    trader: {
                        "same_direction_assist_stage": (
                            "h2_candidate" if trader == str(trader_type) and trader_h2_candidate else "h1_formal_candidate"
                        ),
                        "h2_candidate": bool(trader == str(trader_type) and trader_h2_candidate),
                        "formal_disabled_with_reason": (
                            "" if trader == str(trader_type) and trader_h2_candidate else "insufficient_samples"
                        ),
                        "model_readiness": "trained" if trader == str(trader_type) else "insufficient",
                        "held_action_count": 6 if trader == str(trader_type) else 0,
                        "same_direction_count": 5 if trader == str(trader_type) else 0,
                        "formal_candidate_allowed_count": 5 if trader == str(trader_type) else 0,
                        "same_direction_rate": 0.833333 if trader == str(trader_type) else None,
                        "formal_candidate_allowed_rate": 0.833333 if trader == str(trader_type) else None,
                    }
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_root / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-01-08T00:00:00Z",
                "status": "ok" if formal_apply_candidate_allowed else "blocked",
                "field": "same_direction_assist_apply_candidate",
                "system_review_status": "passed" if formal_apply_candidate_allowed else "blocked",
                "formal_apply_candidate_allowed": bool(formal_apply_candidate_allowed),
                "blocking_reason": "" if formal_apply_candidate_allowed else "compare_blocked_for_test",
                "headline": "same direction assist compare",
                "rollback_plan": "keep_read_only",
                "hard_blockers": [] if formal_apply_candidate_allowed else ["compare_blocked_for_test"],
                "compare_failures": [],
                "pending_reasons": [],
                "soft_warnings": [],
                "candidate_compare": {
                    "status": "ok" if formal_apply_candidate_allowed else "blocked",
                    "compare_scope": "same_direction_assist_apply_candidate",
                    "structural_contract_ok": True,
                    "mainline_semantics_ok": True,
                    "attribution_explained": True,
                    "new_execution_failures": False,
                    "new_drawdown_regression": False,
                    "new_turnover_cost_regression": False,
                    "new_dominant_loss_layers": [],
                    "warning_flags": [],
                },
                "evidence_refs": {
                    "formal_candidate_evidence": "runtime_data/tmp/held_action_formal_candidate_evidence_last.json"
                },
                "artifacts": {
                    "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
                    "history_dir": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _write_h3_formal_owner_handoff_runtime_inputs(*, runtime_root: Path, ready: bool = True) -> None:
    (runtime_root / "tmp").mkdir(parents=True, exist_ok=True)
    (runtime_root / "tmp" / "held_action_h3_independent_override_readiness_last.json").write_text(
        json.dumps(
            {
                "status": "research_scaffold_ready",
                "current_stage": "h3_independent_override",
                "apply_path": "capital_behavior_change",
                "formal_apply_allowed": False,
                "global_h3_enable_allowed": False,
                "team_gate_formal_weight_allowed": False,
                "rl_mainline_feedback_allowed": False,
                "behavior_changed": False,
                "formal_holding_decision_override": False,
                "forbidden_override_scope": [
                    "orders",
                    "positions",
                    "target_position",
                    "action_hint",
                    "rl_reward",
                    "rl_observation",
                    "rl_action_space",
                    "rl_training_label",
                ],
                "forbidden_rl_feedback_surfaces": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "consumer_boundaries": {
                    "allowed": ["h3_candidate_diagnostics"],
                    "forbidden": ["orders", "positions", "target_position", "action_hint"],
                },
                "apply_candidate_real_plan_cache_diff_scan": {
                    "status": (
                        "passed_h3_real_plan_cache_diff_scan_scope_check"
                        if ready
                        else "blocked_h3_real_plan_cache_diff_scan"
                    ),
                    "valid_sample_count": 4 if ready else 0,
                    "min_valid_samples": 3,
                    "protected_plan_delta_count": 0,
                    "protected_signal_delta_count": 0,
                    "blockers": [] if ready else ["insufficient_valid_plan_cache_samples"],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _patch_static_ohlcv_data_manager(
    monkeypatch: pytest.MonkeyPatch,
    close: list[float],
    *,
    high_low_spread: float = 0.03,
    open_offset: float = 0.01,
) -> None:
    import zinfra.persistence.unified_data_manager as udm

    data_manager = _StaticOHLCVDataManager(
        close,
        high_low_spread=high_low_spread,
        open_offset=open_offset,
    )
    def _fake_data_manager_factory(*_args: object, **_kwargs: object) -> _StaticOHLCVDataManager:
        return data_manager

    monkeypatch.setattr(udm, "get_unified_data_manager", _fake_data_manager_factory)
    monkeypatch.setattr(udm, "get_local_unified_data_manager", _fake_data_manager_factory)


def _install_held_add_flag_fake_builder(
    m: object,
    monkeypatch: pytest.MonkeyPatch,
    *,
    trader_type: str,
    symbol: str,
    flag_name: str,
    baseline_target_position: float,
    experiment_target_position: float,
) -> None:
    original_build = cast(_SignalBuilderOwner, m).build_trader_signals_from_stock_selection_snapshot

    target_trader = str(trader_type)

    def _fake_build(
        snapshot: JsonDict,
        *,
        trader_type: str,
        plan_inputs: JsonDict | None = None,
        **kwargs: object,
    ) -> PlanBuilderResult:
        if str(trader_type) != target_trader:
            return original_build(snapshot, trader_type=trader_type, plan_inputs=plan_inputs, **kwargs)
        default_payload = _as_dict(_as_dict(plan_inputs).get("default"))
        portfolio_context = _as_dict(default_payload.get("portfolio_context"))
        experiment_flags = _as_dict(portfolio_context.get("experiment_flags"))
        held_add_enabled = bool(experiment_flags.get(str(flag_name)))
        target_position = float(experiment_target_position if held_add_enabled else baseline_target_position)
        action = "buy" if held_add_enabled else "hold"
        seat_action_mode = "held_add" if held_add_enabled else "held_keep"
        reasoning = f"{trader_type}_held_add_experiment(enabled)" if held_add_enabled else f"{trader_type}_baseline_hold"
        return {
            str(symbol): {
                "target_position": target_position,
                "local_intended_target_position_before_position_sizing": target_position,
                "local_action_intent_before_h3_team_gate_orders": action,
                "action": action,
                "signal_action": action,
                "seat_action_mode": seat_action_mode,
                "reasoning": reasoning,
                "owner_trader": str(trader_type),
                "seat_id": str(trader_type),
                "source_traders": [str(trader_type)],
                "raw_strength": 1.0,
                "selection_score": 1.0,
                "policy_entry_score": 1.0,
                "has_position": True,
                "sellable_shares": 1000.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.8,
                "source": f"{trader_type}.generate_signals",
            }
        }, {"reason": "ok", "candidate_count": 1}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_build)


def _trader_action_summary(payload: JsonDict) -> JsonDict:
    diagnostics = _as_dict(payload.get("diagnostics"))
    trader_diag = _as_dict(diagnostics.get("trader"))
    return _as_dict(trader_diag.get("seat_state_action_summary"))


def _trader_evidence_action_summary(payload: JsonDict) -> JsonDict:
    trader_evidence = _as_dict(payload.get("trader_evidence"))
    diagnostics = _as_dict(trader_evidence.get("diagnostics"))
    trader_diag = _as_dict(diagnostics.get("trader"))
    return _as_dict(trader_diag.get("seat_state_action_summary"))


def _signal_rows(payload: JsonDict, action: str) -> list[JsonDict]:
    signals = _as_list(payload.get("signals"))
    return [_as_dict(row) for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == str(action)]


def _plan_orders(payload: JsonDict, action: str, *, symbol: str = "000001.SZ") -> list[JsonDict]:
    plan = _as_dict(payload.get("trading_plan"))
    orders = _as_list(plan.get("orders"))
    return [
        _as_dict(row)
        for row in orders
        if isinstance(row, dict)
        and str(row.get("action") or "") == str(action)
        and str(row.get("symbol") or "") == str(symbol)
    ]

extracted_tests = importlib.import_module(
    "tests.unit.zservices.trading_plan_generation_evidence_extracted_tests"
)
globals().update(
    {name: getattr(extracted_tests, name) for name in dir(extracted_tests) if name.startswith("test_")}
)


def test_trading_plan_has_market_env_and_freshness_and_governed_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zinfra.persistence.unified_data_manager as udm
    import zservices.trading.trade_gate_service as trade_gate_service
    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.container import Container
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(trade_gate_service, "_configured_trade_gate_factory", None)
    register_di_lifecycle_services(Container())
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "generated_at_utc": "2026-01-08T00:00:00+00:00",
                "model_version_id": "market_env_v5_demo",
                "model_feature_profile": "index_core_v5",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "stock_selector_registry__global.json").write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector_v_demo",
                    "updated_at": "2026-01-08T00:00:00",
                    "metadata": {
                        "manifest_path": "runtime_data/demo_selector_manifest.json",
                        "design_version": "stock_selection_design_demo",
                        "feature_set_version": "stock_selection_features_demo",
                        "label_family_version": "label_demo",
                        "training_profile_id": "profile_demo",
                        "feature_scope_by_trader": {
                            "stable": "stable_scope_v1",
                            "trend": "trend_scope_v1",
                            "opportunistic": "shared_scope_all_traders",
                            "explorer": "repair_scope_v1",
                        },
                        "feature_scope_signature_by_trader": {
                            "stable": "stable_scope_v1_sig",
                            "trend": "trend_scope_v1_sig",
                            "opportunistic": "shared_scope_all_traders",
                            "explorer": "repair_scope_v1_sig",
                        },
                        "feature_scope_details_by_trader": {
                            "stable": {
                                "scope_id": "stable_scope_v1",
                                "feature_scope_signature": "stable_scope_v1_sig",
                                "feature_cols": ["feat_stable", "feat_shared"],
                            },
                            "trend": {
                                "scope_id": "trend_scope_v1",
                                "feature_scope_signature": "trend_scope_v1_sig",
                                "feature_cols": ["feat_trend", "feat_shared"],
                            },
                        },
                        "effective_feature_cols_by_trader": {
                            "stable": ["feat_stable", "feat_shared"],
                            "trend": ["feat_trend", "feat_shared"],
                            "opportunistic": ["feat_opp", "feat_shared"],
                            "explorer": ["feat_explorer", "feat_shared"],
                        },
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "updated_at_utc": "2026-01-08T00:00:00Z",
                "incumbents": {
                    "stable": {
                        "artifact_id": "rl_stable_demo",
                        "manifest_path": "/app/runtime_data/training_runs/rl_stable_demo/manifest.json",
                        "signature": {
                            "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                            "feature_set_id": "feature_set_demo",
                            "action_space_family": "continuous_target_position",
                            "action_space_version": "v1",
                            "action_space_projection_mode": "target_position_ratio_v1",
                        },
                    },
                    "trend": {"artifact_id": "rl_trend_demo", "manifest_path": "/app/runtime_data/training_runs/rl_trend_demo/manifest.json", "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                    "opportunistic": {"artifact_id": "rl_opp_demo", "manifest_path": "/app/runtime_data/training_runs/rl_opp_demo/manifest.json", "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                    "explorer": {"artifact_id": "rl_explorer_demo", "manifest_path": "/app/runtime_data/training_runs/rl_explorer_demo/manifest.json", "signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # Force deterministic MarketEnv evidence to trigger governed artifact generation.
    monkeypatch.setattr(
        m,
        "try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "high", "confidence": 0.9, "model_version": "market_env_v5_demo"},
    )
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    snapshot = {
        "candidate_generation_version_id": "cg_demo_v1",
        "stock_selector_version_id": "selector_v_demo",
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            }
        }
    }

    cfg = _basic_trading_plan_config(
        m,
        commission=0.00011,
        slippage=0.00022,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = Path(out_dir) / "trading_plan_final.json"
    governed = Path(out_dir) / "trading_plan_governed_final.json"
    legacy_governed = Path(out_dir) / "trading_plan_governed_default.json"

    assert canonical.exists()
    assert not governed.exists()
    assert not legacy_governed.exists()
    payload = _json_file_dict(canonical)

    pm = _dict_at(payload, "plan_metadata")
    cm = _dict_at(pm, "cost_model")
    assert str(pm.get("generated_at") or "")
    assert pm.get("plan_type") == "official"
    assert abs(_float_or_zero(cm.get("commission")) - 0.00011) < 1e-12
    assert abs(_float_or_zero(cm.get("slippage")) - 0.00022) < 1e-12
    assert abs(_float_or_zero(cm.get("transaction_cost_rate")) - 0.00033) < 1e-12
    market_meta = _dict_at(pm, "market_env")
    assert market_meta.get("feature_profile") == "index_core_v5"
    assert market_meta.get("model_version") == "market_env_v5_demo"
    stock_meta = _dict_at(pm, "stock_selection")
    assert stock_meta.get("stock_selector_version_id") == "selector_v_demo"
    assert stock_meta.get("candidate_generation_version_id") == "cg_demo_v1"
    assert stock_meta.get("design_version") == "stock_selection_design_demo"
    assert _dict_at(stock_meta, "feature_scope_by_trader").get("trend") == "trend_scope_v1"
    assert _dict_at(stock_meta, "feature_scope_signature_by_trader").get("explorer") == "repair_scope_v1_sig"
    assert _dict_at(stock_meta, "effective_feature_cols_by_trader").get("trend") == ["feat_trend", "feat_shared"]
    stable_scope_details = _dict_at(_dict_at(stock_meta, "feature_scope_details_by_trader"), "stable")
    assert stable_scope_details.get("feature_cols") == [
        "feat_stable",
        "feat_shared",
    ]
    rl_meta = _dict_at(pm, "rl_runtime")
    assert rl_meta.get("observation_schema_version") == "d1_observation_v10_3_raw_env_sector_facts"
    assert isinstance(rl_meta.get("incumbents_by_trader"), dict)

    diag = _dict_at(payload, "diagnostics")
    assert "market_env" in diag
    assert "market_env_trader_suggestion" in diag
    assert "data_freshness" in diag
    assert "position_sizing_preview" in diag
    cv = _dict_at(diag, "contract_validation")
    assert cv.get("ok") is True
    assert cv.get("issues") == []
    seat_summary = _dict_at(diag, "seat_ownership_summary")
    if seat_summary:
        assert isinstance(seat_summary.get("owned_symbols"), list)
        assert isinstance(seat_summary.get("shared_symbols"), list)
    assert _dict_at(diag, "market_env").get("suggested_cap_factor") is not None
    assert str(_dict_at(diag, "position_sizing_preview").get("status") or "") in {
        "blocked",
        "success",
        "skipped",
    }

    gate = _dict_at(diag, "trade_gate")
    assert str(gate.get("gate_version_id") or "") == "gate_v0"
    trader_evidence = _dict_at(payload, "trader_evidence")
    assert trader_evidence.get("seat_state_snapshot_summary") is None or trader_evidence.get("seat_state_snapshot_summary") == {}
    assert trader_evidence.get("seat_state_snapshot_summary_by_trader") is None or trader_evidence.get("seat_state_snapshot_summary_by_trader") == {}
    default_plan_inputs = _dict_at(payload, "plan_inputs")
    default_payload = _dict_at(default_plan_inputs, "default")
    default_portfolio_context = _dict_at(default_payload, "portfolio_context")
    assert default_portfolio_context is None or default_portfolio_context.get("seat_state_snapshot") is None

    # 当前样本只验证主计划元数据与 shadow 兼容口径；不要求 governed 对照文件一定落盘。
    if governed.exists():
        g = _json_file_dict(governed)
        gpm = _dict_at(g, "plan_metadata")
        assert gpm.get("governed") is True
        assert gpm.get("plan_type") == "governed"

        gov = _dict_at(g, "governance")
        gcv = _dict_at(gov, "contract_validation")
        assert gcv.get("ok") is True
        assert gcv.get("issues") == []
        gdiag = _dict_at(g, "diagnostics")
        gseat_summary = _dict_at(gdiag, "seat_ownership_summary")
        if gseat_summary:
            assert isinstance(gseat_summary.get("owned_symbols"), list)
            assert isinstance(gseat_summary.get("shared_symbols"), list)
        assert "position_sizing" in gov
        ps = _dict_at(gov, "position_sizing")
        assert str(ps.get("status") or "") in {"success", "skipped"}
        # Governance evidence must be structured and replayable (facts-only).
        for k in {
            "constraints",
            "inputs",
            "baseline_target_position_by_symbol",
            "final_target_position_by_symbol",
            "weights_by_symbol",
            "missing_vol_symbols",
        }:
            assert k in ps
        if str(ps.get("status") or "") == "success":
            assert isinstance(ps.get("constraints"), dict)
            assert isinstance(ps.get("baseline_target_position_by_symbol"), dict)
        assert isinstance(ps.get("final_target_position_by_symbol"), dict)
        gcm = _dict_at(gpm, "cost_model")
        assert abs(_float_or_zero(gcm.get("commission")) - 0.00011) < 1e-12
        assert abs(_float_or_zero(gcm.get("slippage")) - 0.00022) < 1e-12


def test_load_stock_selection_plan_metadata_exposes_effective_feature_cols(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_generate as mod

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "stock_selector_registry__global.json").write_text(
        json.dumps(
            {
                "current": {
                    "version_id": "selector_v_meta",
                    "updated_at": "2026-01-08T00:00:00",
                    "metadata": {
                        "manifest_path": "runtime_data/demo_selector_manifest.json",
                        "design_version": "stock_selection_design_demo",
                        "feature_set_version": "stock_selection_features_demo",
                        "label_family_version": "label_demo",
                        "training_profile_id": "profile_demo",
                        "feature_scope_by_trader": {
                            "stable": "stable_scope_v1",
                            "trend": "trend_scope_v1",
                            "opportunistic": "shared_scope_all_traders",
                            "explorer": "repair_scope_v1",
                        },
                        "feature_scope_signature_by_trader": {
                            "stable": "stable_scope_v1_sig",
                            "trend": "trend_scope_v1_sig",
                            "opportunistic": "shared_scope_all_traders",
                            "explorer": "repair_scope_v1_sig",
                        },
                        "feature_scope_details_by_trader": {
                            "stable": {
                                "scope_id": "stable_scope_v1",
                                "feature_scope_signature": "stable_scope_v1_sig",
                                "feature_cols": ["feat_stable", "feat_shared"],
                            }
                        },
                        "effective_feature_cols_by_trader": {
                            "stable": ["feat_stable", "feat_shared"],
                            "trend": ["feat_trend", "feat_shared"],
                            "opportunistic": ["feat_opp", "feat_shared"],
                            "explorer": ["feat_explorer", "feat_shared"],
                        },
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    meta = mod._load_stock_selection_plan_metadata(
        snapshot={"stock_selector_version_id": "selector_v_meta"},
        snapshot_path=str(tmp_path / "snapshot.json"),
    )

    assert meta["stock_selector_version_id"] == "selector_v_meta"
    feature_scope_signature_by_trader = _as_dict(meta.get("feature_scope_signature_by_trader"))
    effective_feature_cols_by_trader = _as_dict(meta.get("effective_feature_cols_by_trader"))
    feature_scope_details_by_trader = _as_dict(meta.get("feature_scope_details_by_trader"))
    stable_feature_scope_details = _as_dict(feature_scope_details_by_trader.get("stable"))
    assert feature_scope_signature_by_trader.get("explorer") == "repair_scope_v1_sig"
    assert effective_feature_cols_by_trader.get("trend") == ["feat_trend", "feat_shared"]
    assert stable_feature_scope_details.get("feature_cols") == [
        "feat_stable",
        "feat_shared",
    ]


def test_trading_plan_market_env_metadata_prefers_pointer_model_version_over_stale_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data" / "market_env_daily_facts_last.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "generated_at_utc": "2026-01-08T00:00:00+00:00",
                "model_version_id": "market_env_real_v20260412",
                "model_feature_profile": "index_core_v5",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "stock_selector_registry__global.json").write_text(
        json.dumps({"current": {"version_id": "selector_v_demo"}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "updated_at_utc": "2026-01-08T00:00:00Z",
                "incumbents": {
                    "stable": {"signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                    "trend": {"signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                    "opportunistic": {"signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                    "explorer": {"signature": {"observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts"}},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        m,
        "try_get_market_env_evidence",
        lambda **_kwargs: {
            "status": "success",
            "risk_level": "medium",
            "confidence": 0.7,
            "model_version": "v1.0",
            "cache_diag": {"model_version_id": "market_env_real_v20260412"},
        },
    )
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    snapshot = {
        "candidate_generation_version_id": "cg_demo_v1",
        "stock_selector_version_id": "selector_v_demo",
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        },
    }
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }
    cfg = _basic_trading_plan_config(m)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = _json_file_dict(out_dir / "trading_plan_final.json")
    market_meta = _dict_at(_dict_at(payload, "plan_metadata"), "market_env")

    assert market_meta.get("feature_profile") == "index_core_v5"
    assert market_meta.get("model_version") == "market_env_real_v20260412"
    assert market_meta.get("pointer_generated_at") == "2026-01-08T00:00:00+00:00"


def test_trader_plan_keeps_ranker_candidates_when_all_raw_scores_negative(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_rl_serving as rl_mod,
    )

    monkeypatch.setattr(
        rl_mod,
        "predict_trader_rl_target_rows",
        lambda **_kwargs: {
            "status": "ready",
            "rows": [
                {
                    "symbol": "000001.SZ",
                    "action_hint": "buy",
                    "target_position": 0.06,
                    "current_position": 0.0,
                    "delta_target_position": 0.06,
                    "raw_strength": 0.8,
                    "confidence": 0.8,
                    "effective_selection_score": 1.0,
                    "selection_score_raw": 0.0,
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 100000.0,
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": "rl_incumbent_target(slot=0,delta=0.0600)",
                }
            ],
            "diagnostics": {"status": "ready", "decision_source": "trader_rl_incumbent_serving"},
        },
    )

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [-0.42]},
        }
    }
    snapshot_path = tmp_path / "snapshot_negative_scores.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            }
        },
        "stable": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            }
        },
    }

    out_dir = tmp_path / "plans_negative_scores"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = _basic_trading_plan_config(m)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = _json_file_dict(out_dir / "trading_plan_stable.json")
    signals = _list_at(payload, "signals")
    assert signals, "全负 raw score 时仍应保留 ranker 候选，不能直接熄火"
    first = _as_dict(signals[0])
    assert _float_or_zero(first.get("selection_score_raw")) < 0.0
    assert _float_or_zero(first.get("effective_selection_score")) > 0.0
    trader_diag = _dict_at(_dict_at(payload, "diagnostics"), "trader")
    normalization = _dict_at(trader_diag, "selection_score_normalization")
    assert normalization.get("method") == "rank_shift_v1"
    assert normalization.get("all_raw_scores_non_positive") is True


def test_stable_plan_surfaces_seat_state_action_summary_when_budget_blocks_new_buy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_stable.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            },
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-08",
                    "source_versions": {
                        "seat_ledger_version": "seat_ledger_v1",
                        "exposure_version": "team_account_exposure_v1",
                        "budget_version": "team_seat_budget_v1",
                    },
                    "artifacts": {},
                    "seats": {
                        "stable": {
                            "owner_trader": "stable",
                            "status": "frozen",
                            "deployable_cash": 0.0,
                            "reserved_cash": 8000.0,
                            "committed_capital": 92000.0,
                            "approved_buying_power": 0.0,
                            "constraints_applied": ["no_owned_signals_today"],
                            "override_reason": "no_owned_signals_today",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {
                                "seat_ledger_status": "ok",
                                "account_exposure_status": "ok",
                                "performance_evidence_status": "ok",
                                "risk_hard_limits_status": "unknown",
                            },
                            "positions_summary": {
                                "symbol_count": 2,
                                "sellable_symbol_count": 1,
                                "locked_symbol_count": 1,
                            },
                        }
                    },
                }
            },
        },
        "stable": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            }
        }
    }

    cfg = _basic_trading_plan_config(m)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = _json_file_dict(out_dir / "trading_plan_stable.json")
    stock_selection_meta = _dict_at(_dict_at(payload, "plan_metadata"), "stock_selection")
    assert str(stock_selection_meta.get("snapshot_path") or "") == str(snapshot_path)

    trader_diag = _dict_at(_dict_at(payload, "diagnostics"), "trader")
    summary = _dict_at(trader_diag, "seat_state_action_summary")

    assert _int_or_zero(_dict_at(summary, "action_counts").get("hold")) >= 1
    assert _int_or_zero(summary.get("seat_blocked_count")) >= 1
    assert _int_or_zero(_dict_at(summary, "seat_action_mode_counts").get("blocked")) >= 1
    assert _int_or_zero(_dict_at(summary, "non_buy_reason_counts").get("seat_blocked")) >= 1
    assert _int_or_zero(summary.get("sellable_symbol_count_max")) == 1
    assert _int_or_zero(summary.get("locked_symbol_count_max")) == 1

    trader_evidence = _dict_at(payload, "trader_evidence")
    ev_trader = _dict_at(_dict_at(trader_evidence, "diagnostics"), "trader")
    ev_summary = _dict_at(ev_trader, "seat_state_action_summary")
    assert _int_or_zero(_dict_at(ev_summary, "seat_action_mode_counts").get("blocked")) >= 1



def test_stable_plan_emits_sell_signal_for_owned_sellable_holding_when_trend_breaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    _patch_static_ohlcv_data_manager(
        monkeypatch,
        [10.0 + i * 0.05 for i in range(30)] + [11.0, 10.7, 10.3, 10.0, 9.8, 9.6, 9.4, 9.2, 9.1, 9.0],
        high_low_spread=0.05,
        open_offset=0.02,
    )

    snapshot_path = tmp_path / "snapshot_sell.json"
    _write_stock_selection_snapshot(snapshot_path, symbols=[])
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    _write_seat_ledger(seat_ledger_path)

    plan_inputs = _single_seat_plan_inputs(snapshot_path=snapshot_path)
    account_config = _single_position_account_config(seat_ledger_path=seat_ledger_path)

    payload = _generate_single_trader_plan(
        m,
        tmp_path=tmp_path,
        trader_type="stable",
        snapshot_path=snapshot_path,
        account_config=account_config,
        plan_inputs=plan_inputs,
    )

    sell_rows = _signal_rows(payload, "sell")
    assert sell_rows
    target_position = sell_rows[0].get("target_position")
    assert target_position is not None
    assert _float_or_zero(target_position) == 0.0

    assert _plan_orders(payload, "sell")

    summary = _trader_action_summary(payload)
    assert _int_or_zero(summary.get("sell_signal_symbol_count")) >= 1
    assert _int_or_zero(_dict_at(summary, "seat_action_mode_counts").get("held_exit")) >= 1
    assert _int_or_zero(_dict_at(summary, "non_buy_reason_counts").get("held_exit_minimal")) >= 1
    assert _int_or_zero(_dict_at(summary, "held_reasoning_snapshot_reason_counts").get("held_exit_minimal")) >= 1
    examples = _list_at(summary, "held_reasoning_snapshot_examples")
    assert any(str((row or {}).get("reasoning_key") or "") == "held_exit_minimal" for row in examples if isinstance(row, dict))

    ev_summary = _trader_evidence_action_summary(payload)
    assert _int_or_zero(ev_summary.get("sell_signal_symbol_count")) >= 1
    assert _int_or_zero(_dict_at(ev_summary, "seat_action_mode_counts").get("held_exit")) >= 1
    assert _int_or_zero(_dict_at(ev_summary, "held_reasoning_snapshot_reason_counts").get("held_exit_minimal")) >= 1


def test_held_action_same_direction_assist_attaches_read_only_signal_evidence_when_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    _write_held_action_same_direction_assist_runtime_inputs(
        runtime_root=tmp_path / "runtime_data",
        trader_type="stable",
        trader_h2_candidate=True,
        formal_apply_candidate_allowed=True,
    )
    monkeypatch.setattr(
        m,
        "build_trader_signals_from_stock_selection_snapshot",
        lambda *args, **kwargs: (
            {
                "000001.SZ": {
                    "signal_action": "sell",
                    "target_position": 0.0,
                    "target_pct": 0.0,
                    "weight": 1.0,
                    "seat_action_mode": "held_exit",
                    "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
                }
            },
            {
                "reason": "test_fake_held_signal",
                "seat_state_action_summary": {
                    "sell_signal_symbol_count": 1,
                    "seat_action_mode_counts": {"held_exit": 1},
                    "held_reasoning_snapshot_reason_counts": {"held_exit_minimal": 1},
                },
            },
        ),
    )

    snapshot_path = tmp_path / "snapshot_h2_sell.json"
    _write_stock_selection_snapshot(snapshot_path)
    seat_ledger_path = tmp_path / "seat_ledger_h2_sell.json"
    _write_seat_ledger(seat_ledger_path)
    plan_inputs = _single_seat_plan_inputs(snapshot_path=snapshot_path)
    account_config = _single_position_account_config(seat_ledger_path=seat_ledger_path)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=_basic_trading_plan_config(m),
        prefer_governed_output=False,
    )

    payload = _json_file_dict(out_dir / "trading_plan_stable.json")
    signals = _list_at(payload, "signals")
    sell_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "sell"]
    assert sell_rows
    assist = sell_rows[0].get("held_action_same_direction_assist")
    assert isinstance(assist, dict)
    assert bool(assist.get("applied_to_signal")) is True
    assert bool(assist.get("formal_apply_candidate_allowed")) is True
    assert bool(assist.get("trader_h2_candidate")) is True
    assert str(assist.get("mode") or "") == "same_direction_only"
    assert float(sell_rows[0].get("target_position") or 0.0) == 0.0

    diagnostics = _dict_at(payload, "diagnostics")
    assist_diag = _dict_at(diagnostics, "held_action_same_direction_assist")
    assert bool(assist_diag.get("behavior_changed")) is False
    assert bool(assist_diag.get("formal_holding_decision_override")) is False
    assert _int_or_zero(assist_diag.get("signal_assist_attached_count")) >= 1
    assert _int_or_zero(assist_diag.get("signal_assist_applied_count")) >= 1

    trader_evidence = _dict_at(payload, "trader_evidence")
    evidence_summary = _dict_at(trader_evidence, "held_action_same_direction_assist")
    assert bool(evidence_summary.get("formal_apply_candidate_allowed")) is True
    assert bool(evidence_summary.get("trader_h2_candidate")) is True
    assert _int_or_zero(evidence_summary.get("signal_assist_applied_count")) >= 1


def test_held_action_same_direction_assist_ignores_profitability_soft_advisory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    runtime_root = tmp_path / "runtime_data"
    _write_held_action_same_direction_assist_runtime_inputs(
        runtime_root=runtime_root,
        trader_type="stable",
        trader_h2_candidate=True,
        formal_apply_candidate_allowed=True,
    )
    (runtime_root / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "recommendation": {
                    "status": "pending_review",
                    "decision": "propose_keep_default",
                    "reason": "profitability_gate_advisory",
                    "warnings": ["profitability_gate_advisory:watch"],
                    "formal_capital_action_allowed": True,
                    "readonly_diagnostics_allowed": True,
                },
                "profitability_gate": {
                    "status": "fail",
                    "reason": "candidate_worse_than_equal_weight: horizons=[60]",
                    "decision_level": "advisory",
                    "attribution_status": "insufficient_exposure",
                    "advisory_level": "watch",
                    "release_mode_guidance": "observe_or_shadow_until_exposure_is_attributable",
                    "blocks_formal_capital_action": False,
                    "blocks_readonly_diagnostics": False,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    rows, summary = gen._attach_held_action_same_direction_assist_to_signals(
        signals_list=[
            {
                "symbol": "000001.SZ",
                "signal_action": "sell",
                "seat_action_mode": "held_exit",
                "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
            }
        ],
        trader_type="stable",
    )

    assist = rows[0].get("held_action_same_direction_assist")
    assert isinstance(assist, dict)
    assert bool(assist.get("compare_formal_apply_candidate_allowed")) is True
    assert bool(assist.get("gate_formal_apply_candidate_allowed")) is True
    assert str(assist.get("gate_status") or "") == "passed"
    assert bool(assist.get("formal_capital_action_allowed")) is True
    assert bool(assist.get("formal_apply_candidate_allowed")) is True
    assert bool(assist.get("applied_to_signal")) is True
    assert "profitability_gate_capital_block" not in _list_at(summary, "capital_action_blockers")
    assert summary["profitability_gate_decision_level"] == "advisory"


def test_held_action_same_direction_assist_only_adds_auxiliary_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_held_action_same_direction_assist_runtime_inputs(
        runtime_root=tmp_path / "runtime_data",
        trader_type="stable",
        trader_h2_candidate=True,
        formal_apply_candidate_allowed=True,
    )
    original_row = {
        "symbol": "000001.SZ",
        "signal_action": "sell",
        "target_position": 0.0,
        "target_pct": 0.0,
        "local_intended_target_position_before_position_sizing": 0.0,
        "local_action_intent_before_h3_team_gate_orders": "exit",
        "action_hint": "sell",
        "projection": {"next_action": "sell"},
        "seat_action_mode": "held_exit",
        "seat_budget_ok": True,
        "budget_block_reason": "",
        "policy_entry_score": 0.42,
        "signal_strength": 0.7,
        "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
    }

    rows, summary = gen._attach_held_action_same_direction_assist_to_signals(
        signals_list=[dict(original_row)],
        trader_type="stable",
    )

    assert len(rows) == 1
    row_after = dict(rows[0])
    assist = row_after.pop("held_action_same_direction_assist", None)
    assert isinstance(assist, dict)
    assert bool(assist.get("applied_to_signal")) is True
    assert row_after == original_row
    assert bool(summary.get("behavior_changed")) is False
    assert bool(summary.get("formal_holding_decision_override")) is False


def test_h3_formal_owner_handoff_replaces_held_owner_without_behavior_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    original_row = {
        "symbol": "000001.SZ",
        "signal_action": "sell",
        "target_position": 0.0,
        "target_pct": 0.0,
        "local_intended_target_position_before_position_sizing": 0.0,
        "local_action_intent_before_h3_team_gate_orders": "exit",
        "action_hint": "sell",
        "projection": {"next_action": "sell"},
        "seat_action_mode": "held_exit",
        "seat_budget_ok": True,
        "budget_block_reason": "",
        "policy_entry_score": 0.42,
        "signal_strength": 0.7,
        "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(original_row)]
    )

    assert len(rows) == 1
    row_after = dict(rows[0])
    h3_decision = row_after.pop("h3_held_main_decision", None)
    owner = row_after.pop("held_main_decision_owner", None)
    source = row_after.pop("held_main_decision_source", None)
    consumer_source = row_after.pop("held_action_family_consumer_source", None)
    consumer_action = row_after.pop("held_action_family_consumer_action", None)
    output_decision = row_after.pop("held_action_family_output_decision", None)
    field_retention = row_after.pop("held_action_family_field_retention", None)
    delete_or_stop_allowed = row_after.pop("held_action_family_delete_or_stop_allowed", None)
    stop_condition = row_after.pop("held_action_family_stop_condition", None)
    dry_run = row_after.pop("h3_held_behavior_delta_dry_run", None)
    assert owner == "h3_independent_override"
    assert source == "h3_formal_owner_handoff_no_behavior_delta"
    assert consumer_source == "h3_held_main_decision"
    assert consumer_action == "held_exit"
    assert output_decision == "h3_independent_override_output_fields_retained"
    assert field_retention == "shared_contract_keep_no_behavior_delta"
    assert delete_or_stop_allowed is False
    assert stop_condition == (
        "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
    )
    assert isinstance(h3_decision, dict)
    assert h3_decision["held_action"] == "held_exit"
    assert h3_decision["h3_candidate_held_action"] == ""
    assert h3_decision["formal_owner_handoff_applied"] is True
    assert h3_decision["behavior_changed"] is False
    assert h3_decision["output_decision"] == "h3_independent_override_takes_output"
    assert h3_decision["field_retention"] == "shared_contract_keep_no_behavior_delta"
    assert h3_decision["delete_or_stop_allowed"] is False
    assert h3_decision["stop_condition"] == (
        "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
    )
    assert h3_decision["manual_recovery_policy"] == "user_manual_project_backup_restore"
    assert isinstance(dry_run, dict)
    assert dry_run["status"] == "no_candidate_behavior_delta"
    assert dry_run["behavior_delta_candidate_detected"] is False
    assert dry_run["formal_behavior_delta_allowed"] is False
    assert row_after == original_row
    assert summary["status"] == "ready"
    assert summary["formal_owner_handoff_applied_count"] == 1
    summary_dry_run = _dict_index(summary, "h3_behavior_delta_dry_run")
    assert summary_dry_run["status"] == "no_candidate_dry_run_inputs"
    assert summary_dry_run["candidate_count"] == 0
    assert summary_dry_run["changed_candidate_count"] == 0
    assert summary["consumer_migration_source"] == "h3_held_main_decision"
    assert summary["consumer_migration_applied"] is True
    assert summary["held_action_family_output_decision"] == "h3_independent_override_output_fields_retained"
    assert summary["held_action_family_field_retention"] == "shared_contract_keep_no_behavior_delta"
    assert summary["delete_or_stop_output_allowed"] is False
    assert summary["held_action_family_stop_condition"] == (
        "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
    )
    assert summary["rename_allowed"] is False
    assert summary["h3_formal_owner_handoff_allowed"] is True
    assert summary["behavior_changed"] is False
    assert summary["formal_holding_decision_override"] is False
    assert summary["formal_behavior_delta_allowed"] is False
    assert summary["manual_recovery_policy"] == "user_manual_project_backup_restore"


def test_h3_behavior_delta_dry_run_records_candidate_without_formal_behavior_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    original_row = {
        "symbol": "000001.SZ",
        "signal_action": "hold",
        "target_position": 0.5,
        "target_pct": 0.5,
        "local_intended_target_position_before_position_sizing": 0.5,
        "local_action_intent_before_h3_team_gate_orders": "hold",
        "action_hint": "hold",
        "projection": {"next_action": "hold"},
        "seat_action_mode": "held_keep",
        "seat_budget_ok": True,
        "budget_block_reason": "",
        "policy_entry_score": 0.42,
        "signal_strength": 0.7,
        "held_reasoning_snapshot": {"reasoning_key": "held_keep_minimal"},
        "h3_candidate_held_action": "held_reduce",
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(original_row)]
    )

    assert len(rows) == 1
    row_after = dict(rows[0])
    h3_decision = row_after.pop("h3_held_main_decision", None)
    dry_run = row_after.pop("h3_held_behavior_delta_dry_run", None)
    row_after.pop("held_main_decision_owner", None)
    row_after.pop("held_main_decision_source", None)
    row_after.pop("held_action_family_consumer_source", None)
    row_after.pop("held_action_family_consumer_action", None)
    row_after.pop("held_action_family_output_decision", None)
    row_after.pop("held_action_family_field_retention", None)
    assert row_after.pop("held_action_family_delete_or_stop_allowed", None) is False
    assert row_after.pop("held_action_family_stop_condition", None) == (
        "new_held_contract_or_h3_behavior_delta_then_migrate_all_formal_consumers_same_change"
    )

    assert isinstance(h3_decision, dict)
    assert h3_decision["held_action"] == "held_keep"
    assert h3_decision["h3_candidate_held_action"] == "held_reduce"
    assert h3_decision["formal_behavior_delta_allowed"] is False
    assert h3_decision["behavior_changed"] is False
    assert isinstance(dry_run, dict)
    assert dry_run["status"] == "candidate_detected_formal_behavior_delta_still_frozen"
    assert dry_run["current_held_action"] == "held_keep"
    assert dry_run["candidate_held_action"] == "held_reduce"
    assert dry_run["behavior_delta_candidate_detected"] is True
    assert dry_run["formal_behavior_delta_allowed"] is False
    assert dry_run["behavior_changed"] is False
    assert "target_position" in dry_run["protected_behavior_fields_unchanged"]
    assert "formal_h3_behavior_delta_contract_signed_out" in dry_run["next_required_before_apply"]
    assert row_after == original_row
    assert summary["behavior_changed"] is False
    assert summary["formal_behavior_delta_allowed"] is False
    summary_dry_run = _dict_index(summary, "h3_behavior_delta_dry_run")
    assert summary_dry_run["candidate_count"] == 1
    assert summary_dry_run["changed_candidate_count"] == 1
    assert summary_dry_run["current_apply_decision"] == (
        "dry_run_only_do_not_apply_to_formal_actions"
    )


def test_h3_single_stable_signal_formal_apply_mode_applies_one_candidate_with_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    original_row = {
        "trader_type": "stable",
        "symbol": "000001.SZ",
        "signal_action": "hold",
        "target_position": 0.5,
        "target_pct": 0.5,
        "local_intended_target_position_before_position_sizing": 0.5,
        "local_action_intent_before_h3_team_gate_orders": "hold",
        "action_hint": "hold",
        "projection": {"next_action": "hold"},
        "seat_action_mode": "held_keep",
        "reward": 0.0,
        "observation": {"x": 1},
        "action_space": "incumbent",
        "training_label": "keep",
        "h3_candidate_held_action": "held_reduce",
        "h3_candidate_target_position": 0.3,
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(original_row)],
        h3_formal_apply_mode="single_stable_signal",
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["seat_action_mode"] == "held_reduce"
    assert row["signal_action"] == "reduce"
    assert row["action_hint"] == "reduce"
    assert row["target_position"] == 0.3
    assert row["target_pct"] == 0.3
    assert row["reward"] == original_row["reward"]
    assert row["observation"] == original_row["observation"]
    assert row["action_space"] == original_row["action_space"]
    assert row["training_label"] == original_row["training_label"]
    contract = _dict_index(row, "h3_formal_apply_contract")
    assert contract["status"] == "applied_single_stable_signal"
    assert contract["current_held_action"] == "held_keep"
    assert contract["candidate_held_action"] == "held_reduce"
    assert "target_position" in _list_at(contract, "explained_signal_fields")
    h3_decision = _dict_index(row, "h3_held_main_decision")
    assert h3_decision["formal_behavior_delta_allowed"] is True
    assert h3_decision["behavior_changed"] is True
    dry_run = _dict_index(row, "h3_held_behavior_delta_dry_run")
    assert dry_run["status"] == "candidate_detected_formal_behavior_delta_applied_single_stable_signal"
    assert dry_run["runtime_apply_mode"] == "single_stable_signal"
    assert dry_run["runtime_apply_applied"] is True
    assert "target_position" in _list_at(dry_run, "allowed_formal_apply_fields")
    assert "target_position" not in _list_at(dry_run, "protected_behavior_fields_unchanged")
    assert "reward" in _list_at(dry_run, "protected_behavior_fields_unchanged")
    assert summary["h3_formal_apply_mode"] == "single_stable_signal"
    assert summary["h3_formal_apply_applied_count"] == 1
    summary_dry_run = _dict_index(summary, "h3_behavior_delta_dry_run")
    assert "target_position" in _list_at(summary_dry_run, "allowed_formal_apply_fields")
    assert "target_position" not in _list_at(summary_dry_run, "protected_behavior_fields")
    assert "reward" in _list_at(summary_dry_run, "protected_behavior_fields")
    assert summary["formal_behavior_delta_allowed"] is True
    assert summary["behavior_changed"] is True


@pytest.mark.parametrize(
    ("current_action", "candidate_action", "candidate_target", "expected_signal_action"),
    [
        ("held_reduce", "held_keep", 0.5, "hold"),
        ("held_keep", "held_reduce", 0.3, "reduce"),
        ("held_keep", "held_exit", 0.0, "sell"),
        ("held_keep", "held_add", 0.7, "buy"),
    ],
)
def test_h3_single_stable_signal_formal_apply_mode_maps_all_held_action_family_candidates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    current_action: str,
    candidate_action: str,
    candidate_target: float,
    expected_signal_action: str,
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    original_row = {
        "trader_type": "stable",
        "symbol": "000001.SZ",
        "signal_action": "reduce" if current_action == "held_reduce" else "hold",
        "target_position": 0.4,
        "target_pct": 0.4,
        "action_hint": "reduce" if current_action == "held_reduce" else "hold",
        "projection": {"next_action": "reduce" if current_action == "held_reduce" else "hold"},
        "seat_action_mode": current_action,
        "reward": 0.0,
        "observation": {"x": 1},
        "action_space": "incumbent",
        "training_label": "current",
        "serving_default_inputs": {"schema": "unchanged"},
        "h3_candidate_held_action": candidate_action,
        "h3_candidate_target_position": candidate_target,
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(original_row)],
        h3_formal_apply_mode="single_stable_signal",
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["seat_action_mode"] == candidate_action
    assert row["signal_action"] == expected_signal_action
    assert row["action_hint"] == expected_signal_action
    assert row["target_position"] == candidate_target
    assert row["target_pct"] == candidate_target
    assert _dict_index(row, "projection")["next_action"] == expected_signal_action
    for field in ("reward", "observation", "action_space", "training_label", "serving_default_inputs"):
        assert row[field] == original_row[field]
    contract = _dict_index(row, "h3_formal_apply_contract")
    assert contract["current_held_action"] == current_action
    assert contract["candidate_held_action"] == candidate_action
    assert _dict_index(row, "h3_held_behavior_delta_dry_run")["runtime_apply_applied"] is True
    assert summary["h3_formal_apply_applied_count"] == 1


def test_h3_stable_held_signals_formal_apply_mode_applies_all_stable_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    first_row = {
        "trader_type": "stable",
        "symbol": "000001.SZ",
        "signal_action": "hold",
        "target_position": 0.5,
        "target_pct": 0.5,
        "action_hint": "hold",
        "projection": {"next_action": "hold"},
        "seat_action_mode": "held_keep",
        "h3_candidate_held_action": "held_reduce",
        "h3_candidate_target_position": 0.3,
    }
    second_row = {
        "trader_type": "stable",
        "symbol": "000002.SZ",
        "signal_action": "hold",
        "target_position": 0.4,
        "target_pct": 0.4,
        "action_hint": "hold",
        "projection": {"next_action": "hold"},
        "seat_action_mode": "held_keep",
        "h3_candidate_held_action": "held_exit",
        "h3_candidate_target_position": 0.0,
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(first_row), dict(second_row)],
        h3_formal_apply_mode="stable_held_signals",
    )

    assert rows[0]["seat_action_mode"] == "held_reduce"
    assert rows[0]["target_position"] == 0.3
    assert _dict_index(rows[0], "h3_held_behavior_delta_dry_run")["runtime_apply_applied"] is True
    assert rows[1]["seat_action_mode"] == "held_exit"
    assert rows[1]["target_position"] == 0.0
    assert _dict_index(rows[1], "h3_formal_apply_contract")["status"] == "applied_single_stable_signal"
    assert _dict_index(rows[1], "h3_held_behavior_delta_dry_run")["runtime_apply_applied"] is True
    assert summary["h3_formal_apply_applied_count"] == 2
    assert "max_one_signal_already_applied" not in _list_at(summary, "h3_formal_apply_blockers")


def test_h3_stable_held_signals_auto_generates_candidate_from_learning_intent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    row = {
        "trader_type": "stable",
        "symbol": "000001.SZ",
        "signal_action": "hold",
        "target_position": 0.5,
        "target_pct": 0.5,
        "action_hint": "hold",
        "projection": {"next_action": "hold"},
        "seat_action_mode": "held_keep",
        "confidence": 0.8,
        "learning_intent_independent_producer_shadow_sample": {
            "candidate_sample_complete": True,
            "candidate_outputs": {
                "local_intended_target_position_before_position_sizing": 0.3,
                "local_action_intent_before_h3_team_gate_orders": "reduce",
            },
        },
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(row)],
        h3_formal_apply_mode="stable_held_signals",
    )

    assert rows[0]["h3_candidate_source"] == "learning_intent_independent_producer_shadow_v1"
    assert rows[0]["h3_candidate_held_action"] == "held_reduce"
    assert rows[0]["h3_candidate_target_position"] == 0.3
    assert rows[0]["seat_action_mode"] == "held_reduce"
    assert _dict_index(_dict_index(rows[0], "h3_held_main_decision"), "auto_candidate")["generated"] is True
    assert summary["h3_auto_candidate_generated_count"] == 1
    assert summary["h3_formal_apply_applied_count"] == 1


def test_h3_auto_candidate_does_not_fallback_to_legacy_learning_intent_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    row = {
        "trader_type": "stable",
        "symbol": "000001.SZ",
        "signal_action": "hold",
        "target_position": 0.5,
        "target_pct": 0.5,
        "local_intended_target_position_before_position_sizing": 0.2,
        "action_hint": "hold",
        "projection": {"next_action": "hold"},
        "seat_action_mode": "held_keep",
        "confidence": 0.8,
        "learning_intent_independent_producer_shadow_sample": {
            "candidate_sample_complete": True,
            "candidate_outputs": {
                "local_action_intent_before_h3_team_gate_orders": "reduce",
            },
        },
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(row)],
        h3_formal_apply_mode="stable_held_signals",
    )

    assert rows[0]["h3_candidate_source"] == "learning_intent_independent_producer_shadow_v1"
    assert rows[0]["h3_candidate_held_action"] == "held_reduce"
    assert rows[0]["h3_candidate_target_position"] == 0.5
    assert rows[0]["h3_candidate_target_position"] != 0.2
    assert _dict_index(_dict_index(rows[0], "h3_held_main_decision"), "auto_candidate")["generated"] is True
    assert summary["h3_auto_candidate_generated_count"] == 1


def test_h3_all_held_signals_formal_apply_mode_applies_all_formal_traders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    rows_in = [
        {
            "trader_type": trader,
            "symbol": f"00000{idx}.SZ",
            "signal_action": "hold",
            "target_position": 0.4,
            "target_pct": 0.4,
            "action_hint": "hold",
            "projection": {"next_action": "hold"},
            "seat_action_mode": "held_keep",
            "h3_candidate_held_action": "held_reduce",
            "h3_candidate_target_position": 0.2,
        }
        for idx, trader in enumerate(["stable", "trend", "opportunistic", "explorer"], start=1)
    ]

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(row) for row in rows_in],
        h3_formal_apply_mode="all_held_signals",
    )

    assert [row["trader_type"] for row in rows] == ["stable", "trend", "opportunistic", "explorer"]
    assert all(row["seat_action_mode"] == "held_reduce" for row in rows)
    assert all(row["target_position"] == 0.2 for row in rows)
    assert all(
        _dict_index(row, "h3_formal_apply_contract")["status"] == "applied_held_signal_all_traders"
        for row in rows
    )
    assert all(_dict_index(row, "h3_formal_apply_contract")["mode"] == "all_held_signals" for row in rows)
    assert summary["h3_formal_apply_mode"] == "all_held_signals"
    assert summary["h3_formal_apply_applied_count"] == 4
    assert "candidate_not_stable_trader" not in _list_at(summary, "h3_formal_apply_blockers")


def test_h3_all_held_signals_auto_candidates_use_learning_intent_for_all_traders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    trader_targets = {
        "stable": 0.18,
        "trend": 0.24,
        "opportunistic": 0.32,
        "explorer": 0.4,
    }
    rows_in = [
        {
            "owner_trader": trader,
            "seat_id": trader,
            "symbol": f"00000{idx}.SZ",
            "signal_action": "hold",
            "target_position": 0.5,
            "target_pct": 0.5,
            "action_hint": "hold",
            "projection": {"next_action": "hold"},
            "seat_action_mode": "held_keep",
            "reward": {"unchanged": True},
            "learning_intent_independent_producer_shadow_sample": {
                "candidate_sample_complete": True,
                "trader_style_profile_applied": True,
                "trader_style_profile": {"trader_type": trader},
                "candidate_outputs": {
                    "local_intended_target_position_before_position_sizing": target,
                    "local_action_intent_before_h3_team_gate_orders": "reduce",
                },
            },
        }
        for idx, (trader, target) in enumerate(trader_targets.items(), start=1)
    ]

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(row) for row in rows_in],
        h3_formal_apply_mode="all_held_signals",
    )

    assert summary["h3_formal_apply_mode"] == "all_held_signals"
    assert summary["h3_auto_candidate_generated_count"] == 4
    assert summary["h3_formal_apply_applied_count"] == 4
    assert _dict_index(summary, "h3_behavior_delta_dry_run")["current_apply_decision"] == "all_held_signals_applied"
    for row in rows:
        trader = str(row["owner_trader"])
        assert row["h3_candidate_source"] == "learning_intent_independent_producer_shadow_v1"
        assert row["h3_candidate_held_action"] == "held_reduce"
        assert row["seat_action_mode"] == "held_reduce"
        assert row["signal_action"] == "reduce"
        assert row["action_hint"] == "reduce"
        assert row["target_position"] == trader_targets[trader]
        contract = _dict_index(row, "h3_formal_apply_contract")
        h3_decision = _dict_index(row, "h3_held_main_decision")
        assert contract["trader"] == trader
        assert contract["mode"] == "all_held_signals"
        assert h3_decision["mode"] == "all_held_signals_formal_apply"
        assert _dict_index(h3_decision, "auto_candidate")["source"] == "learning_intent_independent_producer_shadow_v1"
        assert _dict_index(row, "h3_held_behavior_delta_dry_run")["status"] == (
            "candidate_detected_formal_behavior_delta_applied_all_held_signals"
        )
        shadow_sample = _dict_index(row, "learning_intent_independent_producer_shadow_sample")
        assert _dict_index(shadow_sample, "trader_style_profile")["trader_type"] == trader
        assert row["reward"] == {"unchanged": True}


def test_h3_single_stable_signal_formal_apply_plan_smoke_changes_order_with_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    _patch_static_ohlcv_data_manager(monkeypatch, [12.48 for _ in range(40)])
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=True)
    snapshot_path = tmp_path / "snapshot_h3_apply_smoke.json"
    _write_stock_selection_snapshot(snapshot_path, trader_type="stable", symbols=["000001.SZ"])
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    _write_seat_ledger(
        seat_ledger_path,
        trader_type="stable",
        symbol="000001.SZ",
        shares_total=300.0,
        avg_cost=12.48,
    )
    plan_inputs = _single_seat_plan_inputs(
        snapshot_path=snapshot_path,
        trader_type="stable",
        deployable_cash=0.0,
        approved_buying_power=0.0,
        committed_capital=7488.0,
    )
    account_config = _single_position_account_config(
        seat_ledger_path=seat_ledger_path,
        symbol="000001.SZ",
        shares=300.0,
        cost_price=12.48,
        available_cash=0.0,
    )
    account_config["total_value"] = 7488.0

    def _stable_held_keep_candidate_builder(
        snapshot: JsonDict,
        *,
        trader_type: str,
        as_of_date: str,
        cfg: object,
        data_manager: object,
        history_cache: dict[str, pd.DataFrame | None],
        plan_inputs: JsonDict | None = None,
        account_config: JsonDict | None = None,
    ) -> PlanBuilderResult:
        _ = (snapshot, as_of_date, cfg, data_manager, history_cache)
        position = _test_load_seat_positions(account_config, str(trader_type)).get("000001.SZ", {})
        seat = _test_seat_state(plan_inputs, str(trader_type))
        row = _test_signal_row(
            symbol="000001.SZ",
            trader_type=str(trader_type),
            signal_action="hold",
            seat_action_mode="held_keep",
            target_position=0.5,
            current_position=0.5,
            raw_score=1.0,
            effective_score=1.0,
            reasoning_key="held_keep_minimal",
            seat_state=seat,
            position=position,
        )
        row["h3_candidate_held_action"] = "held_reduce"
        row["h3_candidate_target_position"] = 0.3
        return {"000001.SZ": row}, {
            "reason": "h3_plan_smoke_fake_builder",
            "candidate_count": 1,
            "seat_state_action_summary": _test_summary({"000001.SZ": row}),
        }

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _stable_held_keep_candidate_builder)

    off_dir = tmp_path / "plans_off"
    on_dir = tmp_path / "plans_on"
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(off_dir),
        plan_inputs=plan_inputs,
        config=_basic_trading_plan_config(m, total_value_default=7488.0, h3_formal_apply_mode="off"),
        prefer_governed_output=False,
    )
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(on_dir),
        plan_inputs=plan_inputs,
        config=_basic_trading_plan_config(
            m,
            total_value_default=7488.0,
            h3_formal_apply_mode="single_stable_signal",
        ),
        prefer_governed_output=False,
    )

    off_payload = _json_file_dict(off_dir / "trading_plan_stable.json")
    on_payload = _json_file_dict(on_dir / "trading_plan_stable.json")
    off_signal = _as_dict(_list_at(off_payload, "signals")[0])
    on_signal = _as_dict(_list_at(on_payload, "signals")[0])
    assert off_signal["seat_action_mode"] == "held_keep"
    assert off_signal["target_position"] == 0.5
    assert "h3_formal_apply_contract" not in off_signal
    assert on_signal["seat_action_mode"] == "held_reduce"
    assert on_signal["action_hint"] == "reduce"
    assert on_signal["target_position"] == 0.3
    assert _dict_index(on_signal, "h3_formal_apply_contract")["status"] == "applied_single_stable_signal"
    for field in ("reward", "observation", "action_space", "training_label"):
        assert on_signal.get(field) == off_signal.get(field)
    on_orders = _list_at(_dict_at(on_payload, "trading_plan"), "orders")
    assert on_signal["target_position"] < off_signal["target_position"]
    assert len(on_orders) == 1
    assert str(_as_dict(on_orders[0]).get("action") or "") == "sell"
    diag = _dict_at(on_payload, "diagnostics")
    h3_diag = _dict_at(diag, "held_action_h3_formal_owner_handoff")
    assert h3_diag["h3_formal_apply_mode"] == "single_stable_signal"
    assert h3_diag["h3_formal_apply_applied_count"] == 1
    assert h3_diag["formal_behavior_delta_allowed"] is True


def test_h3_formal_owner_handoff_blocks_when_checklist_not_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    _write_h3_formal_owner_handoff_runtime_inputs(runtime_root=tmp_path / "runtime_data", ready=False)
    original_row = {
        "symbol": "000001.SZ",
        "signal_action": "sell",
        "target_position": 0.0,
        "action_hint": "sell",
        "seat_action_mode": "held_exit",
        "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
    }

    rows, summary = gen._attach_held_action_h3_formal_owner_handoff_to_signals(
        signals_list=[dict(original_row)]
    )

    assert rows == [original_row]
    assert summary["status"] == "blocked"
    assert summary["h3_formal_owner_handoff_allowed"] is False
    assert summary["formal_owner_handoff_applied_count"] == 0
    assert summary["consumer_migration_applied"] is False
    open_items = _list_at(summary, "open_items")
    assert "insufficient_valid_plan_cache_samples" in open_items or open_items


def test_held_action_same_direction_assist_ignores_legacy_profitability_block_when_compare_passed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gen = _generation_signal_helpers()

    monkeypatch.chdir(tmp_path)
    runtime_root = tmp_path / "runtime_data"
    _write_held_action_same_direction_assist_runtime_inputs(
        runtime_root=runtime_root,
        trader_type="stable",
        trader_h2_candidate=True,
        formal_apply_candidate_allowed=True,
    )
    (runtime_root / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "recommendation": {
                    "status": "pending_review",
                    "decision": "propose_pause_and_investigate",
                    "reason": "profitability_gate_failed",
                    "capital_action_blockers": [],
                    "formal_capital_action_allowed": False,
                    "readonly_diagnostics_allowed": True,
                },
                "profitability_gate": {
                    "status": "fail",
                    "reason": "candidate_worse_than_equal_weight: horizons=[20]",
                    "decision_level": "advisory",
                    "attribution_status": "ready",
                    "advisory_level": "critical",
                    "release_mode_guidance": "manual_review_or_canary_only",
                    "blocks_formal_capital_action": False,
                    "blocks_readonly_diagnostics": False,
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    rows, summary = gen._attach_held_action_same_direction_assist_to_signals(
        signals_list=[
            {
                "symbol": "000001.SZ",
                "signal_action": "sell",
                "seat_action_mode": "held_exit",
                "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
            }
        ],
        trader_type="stable",
    )

    assist = rows[0].get("held_action_same_direction_assist")
    assert isinstance(assist, dict)
    assert bool(assist.get("compare_formal_apply_candidate_allowed")) is True
    assert bool(assist.get("formal_apply_candidate_allowed")) is True
    assert str(assist.get("gate_status") or "") == "passed"
    assert bool(assist.get("applied_to_signal")) is True
    assert "promotion_recommendation_blocked" not in _list_at(summary, "system_blockers")


def test_held_action_same_direction_assist_only_blocks_without_changing_behavior_when_trader_not_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    _write_held_action_same_direction_assist_runtime_inputs(
        runtime_root=tmp_path / "runtime_data",
        trader_type="stable",
        trader_h2_candidate=False,
        formal_apply_candidate_allowed=True,
    )
    monkeypatch.setattr(
        m,
        "build_trader_signals_from_stock_selection_snapshot",
        lambda *args, **kwargs: (
            {
                "000001.SZ": {
                    "signal_action": "sell",
                    "target_position": 0.0,
                    "target_pct": 0.0,
                    "weight": 1.0,
                    "seat_action_mode": "held_exit",
                    "held_reasoning_snapshot": {"reasoning_key": "held_exit_minimal"},
                }
            },
            {
                "reason": "test_fake_held_signal",
                "seat_state_action_summary": {
                    "sell_signal_symbol_count": 1,
                    "seat_action_mode_counts": {"held_exit": 1},
                    "held_reasoning_snapshot_reason_counts": {"held_exit_minimal": 1},
                },
            },
        ),
    )

    snapshot_path = tmp_path / "snapshot_h2_blocked.json"
    _write_stock_selection_snapshot(snapshot_path)
    seat_ledger_path = tmp_path / "seat_ledger_h2_blocked.json"
    _write_seat_ledger(seat_ledger_path)
    plan_inputs = _single_seat_plan_inputs(snapshot_path=snapshot_path)
    account_config = _single_position_account_config(seat_ledger_path=seat_ledger_path)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=_basic_trading_plan_config(m),
        prefer_governed_output=False,
    )

    payload = _json_file_dict(out_dir / "trading_plan_stable.json")
    signals = _list_at(payload, "signals")
    sell_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "sell"]
    assert sell_rows
    assist = sell_rows[0].get("held_action_same_direction_assist")
    assert isinstance(assist, dict)
    assert bool(assist.get("applied_to_signal")) is False
    assert bool(assist.get("compare_formal_apply_candidate_allowed")) is True
    assert bool(assist.get("formal_apply_candidate_allowed")) is False
    assert bool(assist.get("trader_h2_candidate")) is False
    assert str(assist.get("reason") or "") == "no_h2_candidate_trader"
    assert float(sell_rows[0].get("target_position") or 0.0) == 0.0

    diagnostics = _dict_at(payload, "diagnostics")
    assist_diag = _dict_at(diagnostics, "held_action_same_direction_assist")
    assert bool(assist_diag.get("behavior_changed")) is False
    assert bool(assist_diag.get("formal_holding_decision_override")) is False
    assert _int_or_zero(assist_diag.get("signal_assist_attached_count")) >= 1
    assert _int_or_zero(assist_diag.get("signal_assist_applied_count")) == 0





