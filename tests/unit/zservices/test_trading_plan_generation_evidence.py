"""Regression: trading_plan generation must remain local-SSOT, evidence-driven.

Guarantees:
- `diagnostics.market_env` and `diagnostics.data_freshness` exist (evidence only).
- MarketEnv risk budget suggestion generates governed artifacts (does not overwrite canonical).
- `trade_gate.gate_version_id` exists and defaults to `gate_v0` (facts-only; no behavior change).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest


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


def _test_effective_scores(symbols: list[str], scores: dict[str, float]) -> tuple[dict[str, float], dict]:
    rows: list[tuple[str, float]] = []
    for sym in symbols:
        try:
            raw = float(scores.get(str(sym), 0.0) or 0.0)
        except Exception:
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


def _test_load_seat_positions(account_config: dict | None, trader_type: str) -> dict[str, dict]:
    if not isinstance(account_config, dict):
        return {}
    path = str(((account_config.get("seat_ledger") or {}) if isinstance(account_config.get("seat_ledger"), dict) else {}).get("path") or "")
    if not path:
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    seats = payload.get("seats") if isinstance(payload.get("seats"), dict) else {}
    seat = seats.get(str(trader_type)) if isinstance(seats.get(str(trader_type)), dict) else {}
    positions = seat.get("positions") if isinstance(seat.get("positions"), dict) else {}
    out: dict[str, dict] = {}
    for sym, row in positions.items():
        if not isinstance(row, dict):
            continue
        out[str(sym)] = dict(row)
    return out


def _test_seat_state(plan_inputs: dict | None, trader_type: str) -> dict:
    default_payload = plan_inputs.get("default") if isinstance(plan_inputs, dict) and isinstance(plan_inputs.get("default"), dict) else {}
    portfolio = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
    snapshot = portfolio.get("seat_state_snapshot") if isinstance(portfolio.get("seat_state_snapshot"), dict) else {}
    seats = snapshot.get("seats") if isinstance(snapshot.get("seats"), dict) else {}
    return dict(seats.get(str(trader_type)) or {}) if isinstance(seats.get(str(trader_type)), dict) else {}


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
    seat_state: dict | None = None,
    position: dict | None = None,
) -> dict:
    reasoning = str(reasoning_key or seat_action_mode or signal_action)
    if reasoning == "held_add_minimal":
        reasoning = "held_add_minimal(test_fake_rl_serving)"
    held_snapshot = None
    if reasoning_key:
        held_snapshot = {
            "reasoning_key": str(reasoning_key),
            "target_position": float(target_position),
            "current_position_ratio": float(current_position),
            "sellable_shares": float((position or {}).get("sellable_shares") or 0.0),
            "locked_shares_today": float((position or {}).get("locked_shares_today") or 0.0),
            "avg_cost": float((position or {}).get("avg_cost") or 0.0),
        }
    owner = str(trader_type)
    seat_id = str(trader_type)
    if bool(position) and str(signal_action) == "buy":
        owner = ""
        seat_id = ""
    current_symbol_position = None
    if isinstance(position, dict) and position:
        current_symbol_position = {
            "symbol": str(symbol),
            "owner_trader": str(position.get("owner_trader") or trader_type),
            "seat_id": str(trader_type),
            "shares_total": float(position.get("shares_total") or 0.0),
            "sellable_shares": float(position.get("sellable_shares") or 0.0),
            "locked_shares_today": float(position.get("locked_shares_today") or 0.0),
            "avg_cost": float(position.get("avg_cost") or 0.0),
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
        "seat_budget_ok": float((seat_state or {}).get("approved_buying_power") or 0.0) > 0.0 or str(signal_action) in {"sell", "reduce"},
        "approved_buying_power": float((seat_state or {}).get("approved_buying_power") or 0.0),
        "deployable_cash": float((seat_state or {}).get("deployable_cash") or 0.0),
        "cash_reserve_ratio_hint": 0.0,
        "current_position": float(current_position),
        "current_symbol_position": current_symbol_position,
        "delta_target_position": float(target_position) - float(current_position),
        "sellable_shares": float((position or {}).get("sellable_shares") or 0.0),
        "locked_shares_today": float((position or {}).get("locked_shares_today") or 0.0),
        "avg_cost": float((position or {}).get("avg_cost") or 0.0),
        "has_position": bool(position),
        "reasoning": reasoning,
        "decision_source": "test_fake_rl_serving",
        "trader_intended_target_position": float(target_position),
        "urgency": 0.7,
        "training_run_id": "test_fake_rl_serving_run",
        "training_manifest_path": "runtime_data/test_fake_rl_serving_manifest.json",
        "held_reasoning_snapshot": held_snapshot,
    }


def _test_summary(rows: dict[str, dict], *, blocked: bool = False, keep_count: int = 0, keep_reason: str = "") -> dict:
    action_counts: dict[str, int] = {}
    mode_counts: dict[str, int] = {}
    non_buy_counts: dict[str, int] = {}
    held_reason_counts: dict[str, int] = {}
    examples: list[dict] = []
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
        snap = row.get("held_reasoning_snapshot") if isinstance(row.get("held_reasoning_snapshot"), dict) else {}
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
def _patch_trading_plan_signal_builder_for_downstream_tests(monkeypatch):
    """Keep this file focused on downstream plan/evidence behavior.

    Production uses the formal RL incumbent. These unit tests do not ship model
    artifacts, so they inject deterministic RL-like rows instead of silently
    falling back in production code.
    """
    from zservices.trading import trading_plan_generation_service as m

    def _fake_builder(
        snapshot: dict,
        *,
        trader_type: str,
        as_of_date: str,
        cfg,
        data_manager,
        history_cache: dict,
        plan_inputs: dict | None = None,
        account_config: dict | None = None,
    ):
        symbols = m._extract_candidate_symbols_from_stock_selection_snapshot(snapshot, trader_type=trader_type)
        scores = m._extract_scores_from_stock_selection_snapshot(snapshot, trader_type=trader_type)
        effective_scores, normalization = _test_effective_scores(list(symbols), dict(scores or {}))
        default_payload = plan_inputs.get("default") if isinstance(plan_inputs, dict) and isinstance(plan_inputs.get("default"), dict) else {}
        portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
        experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context.get("experiment_flags"), dict) else {}
        seat = _test_seat_state(plan_inputs, str(trader_type))
        positions = _test_load_seat_positions(account_config, str(trader_type))
        constraints = seat.get("constraints_applied") if isinstance(seat.get("constraints_applied"), list) else []
        blocked = str(seat.get("status") or "").lower() == "frozen" or bool(constraints)
        if blocked:
            return {}, {
                "reason": "seat_blocked",
                "candidate_count": int(len(symbols)),
                "selection_score_normalization": dict(normalization),
                "seat_state_action_summary": _test_summary({}, blocked=True),
            }

        rows: dict[str, dict] = {}
        keep_count = 0
        keep_reason = "held_keep_minimal"
        eval_symbols = list(dict.fromkeys(list(symbols) + list(positions.keys())))
        start_date = m._date_minus_days(as_of_date, days=int(getattr(cfg, "candidate_ohlcv_lookback_days", 30)))
        for sym in eval_symbols:
            raw_score = float(scores.get(str(sym), 0.0) or 0.0)
            effective_score = float(effective_scores.get(str(sym), 1.0 if str(sym) in symbols else 0.5) or 0.5)
            df = history_cache.get(str(sym))
            if df is None and data_manager is not None:
                df = m._try_load_local_ohlcv(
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
                current_position = float(float(pos.get("shares_total") or 0.0) * last_close / max(1.0, float(seat.get("committed_capital") or 100000.0)))
                approved = float(seat.get("approved_buying_power") or 0.0)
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

    monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", _fake_builder)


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


def test_trading_plan_has_market_env_and_freshness_and_governed_artifact(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.chdir(tmp_path)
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
                            "observation_schema_version": "d1_observation_v9_sector13",
                            "feature_set_id": "feature_set_demo",
                            "action_space_family": "continuous_target_position",
                            "action_space_version": "v1",
                            "action_space_projection_mode": "target_position_ratio_v1",
                        },
                    },
                    "trend": {"artifact_id": "rl_trend_demo", "manifest_path": "/app/runtime_data/training_runs/rl_trend_demo/manifest.json", "signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
                    "opportunistic": {"artifact_id": "rl_opp_demo", "manifest_path": "/app/runtime_data/training_runs/rl_opp_demo/manifest.json", "signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
                    "explorer": {"artifact_id": "rl_explorer_demo", "manifest_path": "/app/runtime_data/training_runs/rl_explorer_demo/manifest.json", "signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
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
        "_try_get_market_env_evidence",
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

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,  # avoid filesystem dependence
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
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

    canonical = Path(out_dir) / "trading_plan_default.json"
    governed = Path(out_dir) / "trading_plan_governed_default.json"

    assert canonical.exists()
    payload = json.loads(canonical.read_text(encoding="utf-8"))

    pm = payload.get("plan_metadata") or {}
    cm = pm.get("cost_model") or {}
    assert str(pm.get("generated_at") or "")
    assert pm.get("plan_type") == "official"
    assert abs(float(cm.get("commission")) - 0.00011) < 1e-12
    assert abs(float(cm.get("slippage")) - 0.00022) < 1e-12
    assert abs(float(cm.get("transaction_cost_rate")) - 0.00033) < 1e-12
    market_meta = pm.get("market_env") if isinstance(pm.get("market_env"), dict) else {}
    assert market_meta.get("feature_profile") == "index_core_v5"
    assert market_meta.get("model_version") == "market_env_v5_demo"
    stock_meta = pm.get("stock_selection") if isinstance(pm.get("stock_selection"), dict) else {}
    assert stock_meta.get("stock_selector_version_id") == "selector_v_demo"
    assert stock_meta.get("candidate_generation_version_id") == "cg_demo_v1"
    assert stock_meta.get("design_version") == "stock_selection_design_demo"
    assert (stock_meta.get("feature_scope_by_trader") or {}).get("trend") == "trend_scope_v1"
    assert (stock_meta.get("feature_scope_signature_by_trader") or {}).get("explorer") == "repair_scope_v1_sig"
    rl_meta = pm.get("rl_runtime") if isinstance(pm.get("rl_runtime"), dict) else {}
    assert rl_meta.get("observation_schema_version") == "d1_observation_v9_sector13"
    assert isinstance(rl_meta.get("incumbents_by_trader"), dict)

    diag = payload.get("diagnostics") or {}
    assert "market_env" in diag
    assert "market_env_trader_suggestion" in diag
    assert "data_freshness" in diag
    assert "position_sizing_preview" in diag
    cv = diag.get("contract_validation") or {}
    assert cv.get("ok") is True
    assert cv.get("issues") == []
    seat_summary = diag.get("seat_ownership_summary") if isinstance(diag.get("seat_ownership_summary"), dict) else None
    if isinstance(seat_summary, dict):
        assert isinstance(seat_summary.get("owned_symbols"), list)
        assert isinstance(seat_summary.get("shared_symbols"), list)
    assert (diag.get("market_env") or {}).get("suggested_cap_factor") is not None
    assert str((diag.get("position_sizing_preview") or {}).get("status") or "") in {
        "success",
        "skipped",
    }

    gate = payload.get("trade_gate") or {}
    assert isinstance(gate, dict)
    assert str(gate.get("gate_version_id") or "") == "gate_v0"
    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    assert trader_evidence.get("team_seat_budget_feedback") is None or trader_evidence.get("team_seat_budget_feedback") == {}
    assert trader_evidence.get("team_seat_budget_feedback_by_trader") is None or trader_evidence.get("team_seat_budget_feedback_by_trader") == {}
    assert trader_evidence.get("seat_state_snapshot_summary") is None or trader_evidence.get("seat_state_snapshot_summary") == {}
    assert trader_evidence.get("seat_state_snapshot_summary_by_trader") is None or trader_evidence.get("seat_state_snapshot_summary_by_trader") == {}
    default_plan_inputs = payload.get("plan_inputs") if isinstance(payload.get("plan_inputs"), dict) else {}
    default_portfolio_context = ((default_plan_inputs.get("default") or {}).get("portfolio_context") if isinstance(default_plan_inputs.get("default"), dict) else None)
    assert default_portfolio_context is None or default_portfolio_context.get("seat_state_snapshot") is None

    # Since we forced risk_level=high, governed artifact should exist.
    assert governed.exists()
    g = json.loads(governed.read_text(encoding="utf-8"))
    assert (g.get("plan_metadata") or {}).get("governed") is True
    assert (g.get("plan_metadata") or {}).get("plan_type") == "governed"

    gov = g.get("governance") or {}
    assert isinstance(gov, dict)
    gcv = gov.get("contract_validation") or {}
    assert gcv.get("ok") is True
    assert gcv.get("issues") == []
    gdiag = g.get("diagnostics") if isinstance(g.get("diagnostics"), dict) else {}
    gseat_summary = gdiag.get("seat_ownership_summary") if isinstance(gdiag.get("seat_ownership_summary"), dict) else None
    if isinstance(gseat_summary, dict):
        assert isinstance(gseat_summary.get("owned_symbols"), list)
        assert isinstance(gseat_summary.get("shared_symbols"), list)
    assert "position_sizing" in gov
    ps = gov.get("position_sizing") or {}
    assert isinstance(ps, dict)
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
    gcm = (g.get("plan_metadata") or {}).get("cost_model") or {}
    assert abs(float(gcm.get("commission")) - 0.00011) < 1e-12
    assert abs(float(gcm.get("slippage")) - 0.00022) < 1e-12


def test_trading_plan_market_env_metadata_prefers_pointer_model_version_over_stale_evidence(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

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
                    "stable": {"signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
                    "trend": {"signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
                    "opportunistic": {"signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
                    "explorer": {"signature": {"observation_schema_version": "d1_observation_v9_sector13"}},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        m,
        "_try_get_market_env_evidence",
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
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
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

    payload = json.loads((out_dir / "trading_plan_default.json").read_text(encoding="utf-8"))
    market_meta = ((payload.get("plan_metadata") or {}).get("market_env") or {})

    assert market_meta.get("feature_profile") == "index_core_v5"
    assert market_meta.get("model_version") == "market_env_real_v20260412"
    assert market_meta.get("pointer_generated_at") == "2026-01-08T00:00:00+00:00"


def test_trader_plan_keeps_ranker_candidates_when_all_raw_scores_negative(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())
    monkeypatch.setattr(
        m,
        "_predict_trader_decision",
        lambda **_kwargs: {"action": "buy", "position": 0.6, "confidence": 0.8},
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
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals, "全负 raw score 时仍应保留 ranker 候选，不能直接熄火"
    first = signals[0] if isinstance(signals[0], dict) else {}
    assert float(first.get("selection_score_raw") or 0.0) < 0.0
    assert float(first.get("effective_selection_score") or 0.0) > 0.0
    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    normalization = trader_diag.get("selection_score_normalization") if isinstance(trader_diag.get("selection_score_normalization"), dict) else {}
    assert normalization.get("method") == "rank_shift_v1"
    assert normalization.get("all_raw_scores_non_positive") is True


def test_stable_plan_surfaces_seat_state_action_summary_when_budget_blocks_new_buy(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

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

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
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

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}

    assert int((summary.get("action_counts") or {}).get("hold") or 0) >= 1
    assert int(summary.get("seat_blocked_count") or 0) >= 1
    assert int((summary.get("seat_action_mode_counts") or {}).get("blocked") or 0) >= 1
    assert int((summary.get("non_buy_reason_counts") or {}).get("seat_blocked") or 0) >= 1
    assert int(summary.get("sellable_symbol_count_max") or 0) == 1
    assert int(summary.get("locked_symbol_count_max") or 0) == 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("seat_action_mode_counts") or {}).get("blocked") or 0) >= 1



def test_stable_plan_emits_sell_signal_for_owned_sellable_holding_when_trend_breaks(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _DowntrendDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(30)] + [11.0, 10.7, 10.3, 10.0, 9.8, 9.6, 9.4, 9.2, 9.1, 9.0]
            return pd.DataFrame(
                {
                    "open": [x + 0.02 for x in close],
                    "high": [x + 0.05 for x in close],
                    "low": [x - 0.05 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 1_000 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _DowntrendDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _DowntrendDM())

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": [], "scores": []},
        }
    }
    snapshot_path = tmp_path / "snapshot_sell.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger = {
        "schema_version": 1,
        "as_of_date": "2026-01-08",
        "status": "ok",
        "seats": {
            "stable": {
                "positions": {
                    "000001.SZ": {
                        "owner_trader": "stable",
                        "shares_total": 100.0,
                        "sellable_shares": 100.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.2,
                    }
                }
            }
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(json.dumps(seat_ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-08", "source_versions": {}, "artifacts": {}, "seats": {"stable": {"owner_trader": "stable", "status": "active", "deployable_cash": 10000.0, "reserved_cash": 0.0, "committed_capital": 10000.0, "approved_buying_power": 10000.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}}
        },
        "stable": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }
    account_config = {
        "available_cash": 0.0,
        "positions": {"000001.SZ": {"shares": 100.0, "cost_price": 10.2}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    sell_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "sell"]
    assert sell_rows
    target_position = sell_rows[0].get("target_position")
    assert target_position is not None
    assert float(target_position) == 0.0

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [row for row in orders if isinstance(row, dict) and str(row.get("action") or "") == "sell"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0)) >= 1
    assert int(((summary.get("non_buy_reason_counts") or {}).get("held_exit_minimal") or 0)) >= 1
    assert int(((summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_exit_minimal") or 0)) >= 1
    examples = summary.get("held_reasoning_snapshot_examples") if isinstance(summary.get("held_reasoning_snapshot_examples"), list) else []
    assert any(str((row or {}).get("reasoning_key") or "") == "held_exit_minimal" for row in examples if isinstance(row, dict))

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0)) >= 1
    assert int(((ev_summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_exit_minimal") or 0)) >= 1


def test_held_action_same_direction_assist_attaches_read_only_signal_evidence_when_ready(tmp_path, monkeypatch) -> None:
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
        "_build_trader_signals_from_stock_selection_snapshot",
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

    snapshot = {"stock_selection_by_trader": {"stable": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_h2_sell.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    seat_ledger_path = tmp_path / "seat_ledger_h2_sell.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": {
                    "stable": {
                        "positions": {
                            "000001.SZ": {
                                "owner_trader": "stable",
                                "shares_total": 100.0,
                                "sellable_shares": 100.0,
                                "locked_shares_today": 0.0,
                                "avg_cost": 10.2,
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-08",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "stable": {
                            "owner_trader": "stable",
                            "status": "active",
                            "deployable_cash": 10000.0,
                            "reserved_cash": 0.0,
                            "committed_capital": 10000.0,
                            "approved_buying_power": 10000.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0},
                        }
                    },
                }
            },
        },
        "stable": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {
        "available_cash": 0.0,
        "positions": {"000001.SZ": {"shares": 100.0, "cost_price": 10.2}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=m.TradingPlanGenerationConfig(
            max_orders_per_trader=3,
            enable_offline_eval_weights=False,
            candidate_ohlcv_lookback_days=30,
            enable_local_market_data_preflight=False,
        ),
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    sell_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "sell"]
    assert sell_rows
    assist = sell_rows[0].get("held_action_same_direction_assist")
    assert isinstance(assist, dict)
    assert bool(assist.get("applied_to_signal")) is True
    assert bool(assist.get("formal_apply_candidate_allowed")) is True
    assert bool(assist.get("trader_h2_candidate")) is True
    assert str(assist.get("mode") or "") == "same_direction_only"
    assert float(sell_rows[0].get("target_position") or 0.0) == 0.0

    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    assist_diag = diagnostics.get("held_action_same_direction_assist") if isinstance(diagnostics.get("held_action_same_direction_assist"), dict) else {}
    assert bool(assist_diag.get("behavior_changed")) is False
    assert bool(assist_diag.get("formal_holding_decision_override")) is False
    assert int(assist_diag.get("signal_assist_attached_count") or 0) >= 1
    assert int(assist_diag.get("signal_assist_applied_count") or 0) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    evidence_summary = trader_evidence.get("held_action_same_direction_assist") if isinstance(trader_evidence.get("held_action_same_direction_assist"), dict) else {}
    assert bool(evidence_summary.get("formal_apply_candidate_allowed")) is True
    assert bool(evidence_summary.get("trader_h2_candidate")) is True
    assert int(evidence_summary.get("signal_assist_applied_count") or 0) >= 1


def test_held_action_same_direction_assist_ignores_profitability_soft_advisory(tmp_path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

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
    assert "profitability_gate_capital_block" not in summary.get("capital_action_blockers", [])
    assert summary["profitability_gate_decision_level"] == "advisory"


def test_held_action_same_direction_assist_ignores_legacy_profitability_block_when_compare_passed(tmp_path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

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
    assert "promotion_recommendation_blocked" not in summary.get("system_blockers", [])


def test_held_action_same_direction_assist_only_blocks_without_changing_behavior_when_trader_not_ready(tmp_path, monkeypatch) -> None:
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
        "_build_trader_signals_from_stock_selection_snapshot",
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

    snapshot = {"stock_selection_by_trader": {"stable": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_h2_blocked.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    seat_ledger_path = tmp_path / "seat_ledger_h2_blocked.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": {
                    "stable": {
                        "positions": {
                            "000001.SZ": {
                                "owner_trader": "stable",
                                "shares_total": 100.0,
                                "sellable_shares": 100.0,
                                "locked_shares_today": 0.0,
                                "avg_cost": 10.2,
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-08",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "stable": {
                            "owner_trader": "stable",
                            "status": "active",
                            "deployable_cash": 10000.0,
                            "reserved_cash": 0.0,
                            "committed_capital": 10000.0,
                            "approved_buying_power": 10000.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0},
                        }
                    },
                }
            },
        },
        "stable": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {
        "available_cash": 0.0,
        "positions": {"000001.SZ": {"shares": 100.0, "cost_price": 10.2}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=m.TradingPlanGenerationConfig(
            max_orders_per_trader=3,
            enable_offline_eval_weights=False,
            candidate_ohlcv_lookback_days=30,
            enable_local_market_data_preflight=False,
        ),
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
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

    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    assist_diag = diagnostics.get("held_action_same_direction_assist") if isinstance(diagnostics.get("held_action_same_direction_assist"), dict) else {}
    assert bool(assist_diag.get("behavior_changed")) is False
    assert bool(assist_diag.get("formal_holding_decision_override")) is False
    assert int(assist_diag.get("signal_assist_attached_count") or 0) >= 1
    assert int(assist_diag.get("signal_assist_applied_count") or 0) == 0


def test_stable_plan_emits_reduce_order_for_owned_holding_when_trend_softens(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _SoftWeakDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(30)] + [11.50, 11.52, 11.50, 11.45, 11.40, 11.36, 11.33, 11.30, 11.26, 11.22]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + (i % 3) * 1_000 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _SoftWeakDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _SoftWeakDM())

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_reduce.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger = {
        "schema_version": 1,
        "as_of_date": "2026-01-08",
        "status": "ok",
        "seats": {
            "stable": {
                "positions": {
                    "000001.SZ": {
                        "owner_trader": "stable",
                        "shares_total": 200.0,
                        "sellable_shares": 200.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.8,
                    }
                }
            }
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(json.dumps(seat_ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-08",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "stable": {
                            "owner_trader": "stable",
                            "status": "active",
                            "deployable_cash": 0.0,
                            "reserved_cash": 0.0,
                            "committed_capital": 10000.0,
                            "approved_buying_power": 0.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {
                                "symbol_count": 1,
                                "sellable_symbol_count": 1,
                                "locked_symbol_count": 0,
                            },
                        }
                    },
                }
            },
        },
        "stable": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }
    account_config = {
        "available_cash": 0.0,
        "positions": {"000001.SZ": {"shares": 200.0, "cost_price": 10.8}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    reduce_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "reduce"]
    assert reduce_rows
    row = reduce_rows[0]
    assert str(row.get("symbol") or "") == "000001.SZ"
    assert 0.0 < float(row.get("target_position") or 0.0) < float((200.0 * 11.22) / 10000.0)
    assert float(row.get("trader_intended_target_position") or 0.0) == float(row.get("target_position") or 0.0)
    assert "held_reduce_minimal" in str(row.get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1
    assert int(((summary.get("non_buy_reason_counts") or {}).get("held_reduce_minimal") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1


def test_stable_plan_emits_buy_order_for_owned_holding_when_held_add_triggers(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _UptrendDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.06 for i in range(30)] + [11.9, 12.0, 12.05, 12.12, 12.18, 12.24, 12.30, 12.36, 12.42, 12.48]
            return pd.DataFrame(
                {
                    "open": [x - 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + (i % 5) * 2_000 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _UptrendDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _UptrendDM())

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_held_add.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger = {
        "schema_version": 1,
        "as_of_date": "2026-01-08",
        "status": "ok",
        "seats": {
            "stable": {
                "positions": {
                    "000001.SZ": {
                        "owner_trader": "stable",
                        "shares_total": 50.0,
                        "sellable_shares": 50.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.8,
                    }
                }
            }
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(json.dumps(seat_ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-08",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "stable": {
                            "owner_trader": "stable",
                            "status": "active",
                            "deployable_cash": 10000.0,
                            "reserved_cash": 5000.0,
                            "committed_capital": 20000.0,
                            "approved_buying_power": 5000.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {
                                "symbol_count": 1,
                                "sellable_symbol_count": 1,
                                "locked_symbol_count": 0,
                            },
                        }
                    },
                }
            },
        },
        "stable": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }
    account_config = {
        "available_cash": 30000.0,
        "positions": {"000001.SZ": {"shares": 50.0, "cost_price": 10.8}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    buy_rows = [row for row in signals if isinstance(row, dict) and str(row.get("symbol") or "") == "000001.SZ"]
    assert buy_rows
    row = buy_rows[0]
    assert float(row.get("target_position") or 0.0) > 0.0
    assert float(row.get("trader_intended_target_position") or 0.0) > 0.0
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert "held_add_minimal" in str(row.get("reasoning") or "")
    signal_snapshot = row.get("held_reasoning_snapshot") if isinstance(row.get("held_reasoning_snapshot"), dict) else {}
    assert str(signal_snapshot.get("reasoning_key") or "") == "held_add_minimal"
    assert float(signal_snapshot.get("target_position") or 0.0) > 0.0

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    buy_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "buy" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert buy_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("held_add_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("active_buy") or 0)) >= 1
    assert int(((summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_add_minimal") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("held_add_count") or 0)) >= 1
    assert int(((ev_summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_add_minimal") or 0)) >= 1


def test_stable_plan_keeps_holding_when_trend_still_ok_but_position_already_sufficient(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _UptrendDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.06 for i in range(30)] + [11.9, 12.0, 12.05, 12.12, 12.18, 12.24, 12.30, 12.36, 12.42, 12.48]
            return pd.DataFrame(
                {
                    "open": [x - 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + (i % 5) * 2_000 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _UptrendDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _UptrendDM())

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_held_keep.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger = {
        "schema_version": 1,
        "as_of_date": "2026-01-08",
        "status": "ok",
        "seats": {
            "stable": {
                "positions": {
                    "000001.SZ": {
                        "owner_trader": "stable",
                        "shares_total": 300.0,
                        "sellable_shares": 300.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 10.8,
                    }
                }
            }
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(json.dumps(seat_ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-08",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "stable": {
                            "owner_trader": "stable",
                            "status": "active",
                            "deployable_cash": 0.0,
                            "reserved_cash": 0.0,
                            "committed_capital": 3000.0,
                            "approved_buying_power": 0.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {
                                "symbol_count": 1,
                                "sellable_symbol_count": 1,
                                "locked_symbol_count": 0,
                            },
                        }
                    },
                }
            },
        },
        "stable": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }
    account_config = {
        "available_cash": 0.0,
        "positions": {"000001.SZ": {"shares": 300.0, "cost_price": 10.8}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_stable.json").read_text(encoding="utf-8"))
    assert str(((payload.get("trading_plan") or {}).get("status") or "")) == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int(((summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1
    assert int((summary.get("sell_signal_symbol_count") or 0)) == 0
    assert int(((summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_keep_minimal") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int(((ev_summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1
    assert int(((ev_summary.get("held_reasoning_snapshot_reason_counts") or {}).get("held_keep_minimal") or 0)) >= 1


def test_trend_plan_emits_reduce_order_for_owned_holding_when_trend_softens(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _TrendReduceDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.04 for i in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _TrendReduceDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _TrendReduceDM())

    snapshot = {"stock_selection_by_trader": {"trend": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}}
    snapshot_path = tmp_path / "snapshot_trend_reduce.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {
                    "trend": {
                        "positions": {
                            "000001.SZ": {
                                "owner_trader": "trend",
                                "shares_total": 600.0,
                                "sellable_shares": 600.0,
                                "locked_shares_today": 0.0,
                                "avg_cost": 10.2,
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-23",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "trend": {
                            "owner_trader": "trend",
                            "status": "active",
                            "deployable_cash": 0.0,
                            "reserved_cash": 0.0,
                            "committed_capital": 100000.0,
                            "approved_buying_power": 0.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0},
                        }
                    },
                }
            },
        },
        "trend": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {
        "available_cash": 0.0,
        "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}},
        "seat_ledger": {"path": str(seat_ledger_path)},
    }

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["trend"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_trend.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    reduce_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "reduce"]
    assert reduce_rows
    row = reduce_rows[0]
    assert str(row.get("symbol") or "") == "000001.SZ"
    assert 0.0 < float(row.get("target_position") or 0.0) < float((600.0 * 11.00) / 100000.0)
    assert abs(float(row.get("trader_intended_target_position") or 0.0) - float(row.get("target_position") or 0.0)) < 1e-9
    assert "held_reduce_minimal" in str(row.get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1


def test_trend_plan_emits_sell_order_for_owned_holding_when_trend_breaks_hard(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _TrendExitDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.04 for i in range(34)] + [11.10, 10.95, 10.80, 10.60, 10.40, 10.20]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _TrendExitDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _TrendExitDM())

    snapshot = {"stock_selection_by_trader": {"trend": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_trend_exit.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"trend": {"positions": {"000001.SZ": {"owner_trader": "trend", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"trend": {"owner_trader": "trend", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "trend": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["trend"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_trend.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    sell_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "sell"]
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 1.0) == 0.0
    assert float(sell_rows[0].get("trader_intended_target_position") if sell_rows[0].get("trader_intended_target_position") is not None else 1.0) == 0.0
    assert "held_exit_minimal" in str(sell_rows[0].get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0)) >= 1


def test_trend_plan_emits_buy_order_for_owned_holding_when_held_add_triggers(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _TrendAddDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(40)]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _TrendAddDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _TrendAddDM())

    snapshot = {"stock_selection_by_trader": {"trend": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}}
    snapshot_path = tmp_path / "snapshot_trend_held_add.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_trend_add.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {
                    "trend": {
                        "positions": {
                            "000001.SZ": {
                                "owner_trader": "trend",
                                "shares_total": 600.0,
                                "sellable_shares": 600.0,
                                "locked_shares_today": 0.0,
                                "avg_cost": 10.2,
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "as_of_date": "2026-01-23",
                    "source_versions": {},
                    "artifacts": {},
                    "seats": {
                        "trend": {
                            "owner_trader": "trend",
                            "status": "active",
                            "deployable_cash": 20000.0,
                            "reserved_cash": 10000.0,
                            "committed_capital": 70000.0,
                            "approved_buying_power": 10000.0,
                            "constraints_applied": [],
                            "override_reason": "",
                            "performance_evidence_status": "ok",
                            "evidence_source_summary": {},
                            "positions_summary": {
                                "symbol_count": 1,
                                "sellable_symbol_count": 1,
                                "locked_symbol_count": 0,
                            },
                        }
                    },
                }
            },
        },
        "trend": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 30000.0, "positions": {"000001.SZ": {"shares": 50.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["trend"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_trend.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    buy_rows = [row for row in signals if isinstance(row, dict) and str(row.get("symbol") or "") == "000001.SZ"]
    assert buy_rows
    row = buy_rows[0]
    assert float(row.get("target_position") or 0.0) > 0.0
    assert float(row.get("trader_intended_target_position") or 0.0) > 0.0
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert "held_add_minimal" in str(row.get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    buy_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "buy" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert buy_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("held_add_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("active_buy") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("held_add_count") or 0)) >= 1


def test_trend_plan_keeps_holding_when_trend_stays_strong(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _TrendKeepDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(34)] + [11.58, 11.64, 11.70, 11.76, 11.82, 11.88]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _TrendKeepDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _TrendKeepDM())

    snapshot = {"stock_selection_by_trader": {"trend": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}}
    snapshot_path = tmp_path / "snapshot_trend_keep.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"trend": {"positions": {"000001.SZ": {"owner_trader": "trend", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"trend": {"owner_trader": "trend", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "trend": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["trend"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_trend.json").read_text(encoding="utf-8"))
    assert str(((payload.get("trading_plan") or {}).get("status") or "")) == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int(((summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int(((ev_summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1


def test_opportunistic_plan_emits_reduce_order_for_owned_holding_when_short_term_edge_weakens(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _OppReduceDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _OppReduceDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _OppReduceDM())

    snapshot = {"stock_selection_by_trader": {"opportunistic": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_opp_reduce.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"opportunistic": {"positions": {"000001.SZ": {"owner_trader": "opportunistic", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"opportunistic": {"owner_trader": "opportunistic", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "opportunistic": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["opportunistic"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_opportunistic.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    reduce_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "reduce"]
    assert reduce_rows
    row = reduce_rows[0]
    assert str(row.get("symbol") or "") == "000001.SZ"
    assert 0.0 < float(row.get("target_position") or 0.0) < float((600.0 * 11.49) / 100000.0)
    assert abs(float(row.get("trader_intended_target_position") or 0.0) - float(row.get("target_position") or 0.0)) < 1e-9
    assert "held_reduce_minimal" in str(row.get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int((ev_summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1


def test_opportunistic_plan_emits_sell_order_for_owned_holding_when_short_term_breaks_hard(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _OppExitDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(35)] + [11.60, 11.35, 11.05, 10.80, 10.55]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _OppExitDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _OppExitDM())

    snapshot = {"stock_selection_by_trader": {"opportunistic": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_opp_exit.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"opportunistic": {"positions": {"000001.SZ": {"owner_trader": "opportunistic", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"opportunistic": {"owner_trader": "opportunistic", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "opportunistic": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["opportunistic"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_opportunistic.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    sell_rows = [row for row in signals if isinstance(row, dict) and str(row.get("signal_action") or "") == "sell"]
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 1.0) == 0.0
    assert float(sell_rows[0].get("trader_intended_target_position") if sell_rows[0].get("trader_intended_target_position") is not None else 1.0) == 0.0
    assert "held_exit_minimal" in str(sell_rows[0].get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0)) >= 1


def test_opportunistic_plan_keeps_holding_when_short_term_edge_stays_good(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _OppKeepDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(35)] + [11.95, 12.02, 12.10, 12.18, 12.26]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _OppKeepDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _OppKeepDM())

    snapshot = {"stock_selection_by_trader": {"opportunistic": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}}
    snapshot_path = tmp_path / "snapshot_opp_keep.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"opportunistic": {"positions": {"000001.SZ": {"owner_trader": "opportunistic", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"opportunistic": {"owner_trader": "opportunistic", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "opportunistic": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["opportunistic"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_opportunistic.json").read_text(encoding="utf-8"))
    assert str(((payload.get("trading_plan") or {}).get("status") or "")) == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int(((summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int(((ev_summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1


def test_explorer_plan_emits_reduce_order_for_owned_holding_when_anomaly_fades(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _ExplorerReduceDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(34)] + [11.74, 11.72, 11.70, 11.69, 11.68, 11.69]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _ExplorerReduceDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _ExplorerReduceDM())

    snapshot = {"stock_selection_by_trader": {"explorer": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_explorer_reduce.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"explorer": {"positions": {"000001.SZ": {"owner_trader": "explorer", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"explorer": {"owner_trader": "explorer", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "explorer": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["explorer"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_explorer.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    sell_rows = [entry for entry in signals if isinstance(entry, dict) and str(entry.get("signal_action") or "") == "reduce"]
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 0.0) > 0.0
    assert float(sell_rows[0].get("trader_intended_target_position") if sell_rows[0].get("trader_intended_target_position") is not None else 0.0) > 0.0
    assert "held_reduce_minimal" in str(sell_rows[0].get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_reduce") or 0)) >= 1


def test_explorer_plan_emits_exit_order_for_owned_holding_when_anomaly_breaks_down(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _ExplorerExitDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(34)] + [11.62, 11.45, 11.20, 10.95, 10.78, 10.60]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _ExplorerExitDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _ExplorerExitDM())

    snapshot = {"stock_selection_by_trader": {"explorer": {"selected_symbols": [], "scores": []}}}
    snapshot_path = tmp_path / "snapshot_explorer_exit.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"explorer": {"positions": {"000001.SZ": {"owner_trader": "explorer", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"explorer": {"owner_trader": "explorer", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "explorer": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["explorer"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_explorer.json").read_text(encoding="utf-8"))
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    sell_rows = [entry for entry in signals if isinstance(entry, dict) and str(entry.get("signal_action") or "") == "sell"]
    assert sell_rows
    assert float(sell_rows[0].get("target_position") if sell_rows[0].get("target_position") is not None else 1.0) == 0.0
    assert float(sell_rows[0].get("trader_intended_target_position") if sell_rows[0].get("trader_intended_target_position") is not None else 1.0) == 0.0
    assert "held_exit_minimal" in str(sell_rows[0].get("reasoning") or "")

    orders = ((payload.get("trading_plan") or {}).get("orders") if isinstance(payload.get("trading_plan"), dict) else []) or []
    sell_orders = [entry for entry in orders if isinstance(entry, dict) and str(entry.get("action") or "") == "sell" and str(entry.get("symbol") or "") == "000001.SZ"]
    assert sell_orders

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int((summary.get("sell_signal_symbol_count") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_exit") or 0)) >= 1


def test_explorer_plan_keeps_holding_when_anomaly_stays_alive(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    class _ExplorerKeepDM:
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            close = [10.0 + i * 0.05 for i in range(35)] + [11.96, 12.05, 12.14, 12.24, 12.35]
            return pd.DataFrame(
                {
                    "open": [x + 0.01 for x in close],
                    "high": [x + 0.03 for x in close],
                    "low": [x - 0.03 for x in close],
                    "close": close,
                    "volume": [1_000_000 + i * 500 for i in range(len(close))],
                }
            )

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *args, **kwargs: _ExplorerKeepDM())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _ExplorerKeepDM())

    snapshot = {"stock_selection_by_trader": {"explorer": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}}
    snapshot_path = tmp_path / "snapshot_explorer_keep.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    seat_ledger_path = tmp_path / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-23",
                "status": "ok",
                "seats": {"explorer": {"positions": {"000001.SZ": {"owner_trader": "explorer", "shares_total": 600.0, "sellable_shares": 600.0, "locked_shares_today": 0.0, "avg_cost": 10.2}}}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}},
            "portfolio_context": {"seat_state_snapshot": {"facts_only": True, "read_only": True, "as_of_date": "2026-01-23", "source_versions": {}, "artifacts": {}, "seats": {"explorer": {"owner_trader": "explorer", "status": "active", "deployable_cash": 0.0, "reserved_cash": 0.0, "committed_capital": 100000.0, "approved_buying_power": 0.0, "constraints_applied": [], "override_reason": "", "performance_evidence_status": "ok", "evidence_source_summary": {}, "positions_summary": {"symbol_count": 1, "sellable_symbol_count": 1, "locked_symbol_count": 0}}}}},
        },
        "explorer": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}},
    }
    account_config = {"available_cash": 0.0, "positions": {"000001.SZ": {"shares": 600.0, "cost_price": 10.2}}, "seat_ledger": {"path": str(seat_ledger_path)}}

    cfg = m.TradingPlanGenerationConfig(max_orders_per_trader=3, enable_offline_eval_weights=False, candidate_ohlcv_lookback_days=30, enable_local_market_data_preflight=False)
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(as_of_date="2026-01-23", trader_types=["explorer"], account_config=account_config, output_dir=str(out_dir), plan_inputs=plan_inputs, config=cfg, prefer_governed_output=False)

    payload = json.loads((out_dir / "trading_plan_explorer.json").read_text(encoding="utf-8"))
    assert str(((payload.get("trading_plan") or {}).get("status") or "")) == "no_signals"
    signals = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    assert signals == []

    trader_diag = (((payload.get("diagnostics") or {}).get("trader")) if isinstance((payload.get("diagnostics") or {}).get("trader"), dict) else {})
    summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
    assert int(((summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1

    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    ev_trader = (((trader_evidence.get("diagnostics") or {}).get("trader")) if isinstance((trader_evidence.get("diagnostics") or {}).get("trader"), dict) else {})
    ev_summary = ev_trader.get("seat_state_action_summary") if isinstance(ev_trader.get("seat_state_action_summary"), dict) else {}
    assert int(((ev_summary.get("action_counts") or {}).get("hold") or 0)) >= 1
    assert int(((ev_summary.get("seat_action_mode_counts") or {}).get("held_keep") or 0)) >= 1

def test_explorer_plan_writes_held_add_experiment_artifact(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    snapshot = {
        "stock_selection_by_trader": {
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_explorer.json"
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
                    "seats": {
                        "explorer": {
                            "owner_trader": "explorer",
                            "deployable_cash": 50000.0,
                            "approved_buying_power": 50000.0,
                            "committed_capital": 10000.0,
                            "reserved_cash": 0.0,
                        }
                    },
                },
            },
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "seats": {
                    "explorer": {
                        "positions": {
                            "000004.SZ": {
                                "owner_trader": "explorer",
                                "shares_total": 1000,
                                "sellable_shares": 1000,
                                "locked_shares_today": 0,
                                "avg_cost": 9.8,
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    account_config = {
        "seat_ledger": {"path": str(seat_ledger_path)},
        "positions": {
            "000004.SZ": {"shares": 1000, "cost_price": 9.8}
        },
        "total_value": 100000.0,
        "available_cash": 50000.0,
    }

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["explorer"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = json.loads((out_dir / "trading_plan_explorer.json").read_text(encoding="utf-8"))
    experiment_path = out_dir / "trading_plan_held_add_experiment_explorer.json"
    assert experiment_path.exists()
    experiment = json.loads(experiment_path.read_text(encoding="utf-8"))

    exp_meta = experiment.get("plan_metadata") or {}
    assert exp_meta.get("trader_type") == "explorer"
    assert exp_meta.get("held_add_experiment") is True
    exp_diag = experiment.get("diagnostics") or {}
    held_add_diag = exp_diag.get("held_add_experiment") if isinstance(exp_diag.get("held_add_experiment"), dict) else {}
    assert held_add_diag.get("enabled") is True
    assert held_add_diag.get("scope") == "explorer_minimal_held_add"
    assert held_add_diag.get("baseline_plan_path") == str((out_dir / "trading_plan_explorer.json").as_posix())
    assert held_add_diag.get("purpose") == "offline_eval_and_promotion_evidence_only"
    assert held_add_diag.get("production_execution_allowed") is False
    compare_preview = held_add_diag.get("target_position_compare_preview") if isinstance(held_add_diag.get("target_position_compare_preview"), list) else []
    assert compare_preview
    first_compare = compare_preview[0] if isinstance(compare_preview[0], dict) else {}
    assert first_compare.get("symbol") == "000004.SZ"
    assert first_compare.get("baseline_action") == "hold"
    assert first_compare.get("experiment_action") == "buy"
    assert abs(float(first_compare.get("baseline_target_position") or 0.0) - 0.0) < 1e-12
    assert float(first_compare.get("experiment_target_position") or 0.0) > 0.0
    assert float(first_compare.get("delta_target_position") or 0.0) > 0.0

    exp_signals = experiment.get("signals") or []
    assert isinstance(exp_signals, list)
    assert exp_signals
    first_signal = exp_signals[0] if isinstance(exp_signals[0], dict) else {}
    reasoning = str(first_signal.get("reasoning") or "")
    assert "held_add_minimal(" in reasoning
    assert first_signal.get("has_position") is True
    assert float(first_signal.get("sellable_shares") or 0.0) == 1000.0

    canonical_signals = canonical.get("signals") or []
    assert isinstance(canonical_signals, list)
    assert canonical_signals == []




def test_opportunistic_plan_writes_held_add_experiment_artifact_only_when_flag_enabled(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    original_build = m._build_trader_signals_from_stock_selection_snapshot

    def _fake_build(snapshot, *, trader_type, plan_inputs=None, **kwargs):  # noqa: ANN001
        if str(trader_type) != "opportunistic":
            return original_build(snapshot, trader_type=trader_type, plan_inputs=plan_inputs, **kwargs)
        portfolio_context = ((plan_inputs or {}).get("default") or {}).get("portfolio_context") if isinstance((plan_inputs or {}).get("default"), dict) else {}
        experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context, dict) and isinstance(portfolio_context.get("experiment_flags"), dict) else {}
        held_add_enabled = bool(experiment_flags.get("opportunistic_held_add"))
        target_position = 0.12 if held_add_enabled else 0.09
        action = "buy" if held_add_enabled else "hold"
        seat_action_mode = "held_add" if held_add_enabled else "held_keep"
        reasoning = "opportunistic_held_add_experiment(enabled)" if held_add_enabled else "opportunistic_baseline_hold"
        return {
            "000003.SZ": {
                "target_position": target_position,
                "trader_intended_target_position": target_position,
                "action": action,
                "signal_action": action,
                "seat_action_mode": seat_action_mode,
                "reasoning": reasoning,
                "owner_trader": "opportunistic",
                "seat_id": "opportunistic",
                "source_traders": ["opportunistic"],
                "raw_strength": 1.0,
                "selection_score": 1.0,
                "policy_entry_score": 1.0,
                "has_position": True,
                "sellable_shares": 1000.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.8,
                "source": "opportunistic.generate_signals",
            }
        }, {"reason": "ok", "candidate_count": 1}

    monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", _fake_build)

    snapshot = {
        "stock_selection_by_trader": {
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_opportunistic.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    base_plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            },
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "seats": {
                        "opportunistic": {
                            "owner_trader": "opportunistic",
                            "deployable_cash": 50000.0,
                            "approved_buying_power": 50000.0,
                            "committed_capital": 9000.0,
                            "reserved_cash": 0.0,
                        }
                    },
                },
            },
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger_opportunistic.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "seats": {
                    "opportunistic": {
                        "positions": {
                            "000003.SZ": {
                                "owner_trader": "opportunistic",
                                "shares_total": 1000,
                                "sellable_shares": 1000,
                                "locked_shares_today": 0,
                                "avg_cost": 9.8,
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    account_config = {
        "seat_ledger": {"path": str(seat_ledger_path)},
        "positions": {
            "000003.SZ": {"shares": 1000, "cost_price": 9.8}
        },
        "total_value": 100000.0,
        "available_cash": 50000.0,
    }
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )

    out_dir_no_flag = tmp_path / "plans_no_flag_opp"
    out_dir_no_flag.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["opportunistic"],
        account_config=account_config,
        output_dir=str(out_dir_no_flag),
        plan_inputs=base_plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )
    assert not (out_dir_no_flag / "trading_plan_held_add_experiment_opportunistic.json").exists()

    plan_inputs_with_flag = json.loads(json.dumps(base_plan_inputs, ensure_ascii=False))
    plan_inputs_with_flag["default"]["portfolio_context"]["experiment_flags"] = {"opportunistic_held_add": True}

    out_dir = tmp_path / "plans_with_flag_opp"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["opportunistic"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs_with_flag,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = json.loads((out_dir / "trading_plan_opportunistic.json").read_text(encoding="utf-8"))
    canonical_signals = canonical.get("signals") or []
    assert isinstance(canonical_signals, list)
    assert canonical_signals
    assert canonical_signals[0].get("action") == "hold"
    canonical_plan_inputs = canonical.get("plan_inputs") or {}
    canonical_portfolio_context = ((canonical_plan_inputs.get("default") or {}).get("portfolio_context") if isinstance(canonical_plan_inputs.get("default"), dict) else {})
    assert isinstance(canonical_portfolio_context, dict)
    assert "experiment_flags" not in canonical_portfolio_context

    experiment_path = out_dir / "trading_plan_held_add_experiment_opportunistic.json"
    assert experiment_path.exists()
    experiment = json.loads(experiment_path.read_text(encoding="utf-8"))

    exp_meta = experiment.get("plan_metadata") or {}
    assert exp_meta.get("trader_type") == "opportunistic"
    assert exp_meta.get("held_add_experiment") is True
    exp_diag = experiment.get("diagnostics") or {}
    held_add_diag = exp_diag.get("held_add_experiment") if isinstance(exp_diag.get("held_add_experiment"), dict) else {}
    assert held_add_diag.get("enabled") is True
    assert held_add_diag.get("scope") == "opportunistic_minimal_held_add"
    assert held_add_diag.get("baseline_plan_path") == str((out_dir / "trading_plan_opportunistic.json").as_posix())
    assert held_add_diag.get("purpose") == "offline_eval_and_promotion_evidence_only"
    assert held_add_diag.get("production_execution_allowed") is False
    compare_preview = held_add_diag.get("target_position_compare_preview") if isinstance(held_add_diag.get("target_position_compare_preview"), list) else []
    assert compare_preview
    first_compare = compare_preview[0] if isinstance(compare_preview[0], dict) else {}
    assert first_compare.get("symbol") == "000003.SZ"
    assert first_compare.get("baseline_action") == "hold"
    assert first_compare.get("experiment_action") == "buy"
    assert abs(float(first_compare.get("baseline_target_position") or 0.0) - 0.09) < 1e-12
    assert abs(float(first_compare.get("experiment_target_position") or 0.0) - 0.12) < 1e-12
    assert abs(float(first_compare.get("delta_target_position") or 0.0) - 0.03) < 1e-12

    exp_signals = experiment.get("signals") or []
    assert isinstance(exp_signals, list)
    assert exp_signals
    first_signal = exp_signals[0] if isinstance(exp_signals[0], dict) else {}
    assert first_signal.get("action") == "buy"
    assert first_signal.get("seat_action_mode") == "held_add"
    exp_plan_inputs = experiment.get("plan_inputs") or {}
    exp_portfolio_context = ((exp_plan_inputs.get("default") or {}).get("portfolio_context") if isinstance(exp_plan_inputs.get("default"), dict) else {})
    exp_flags = exp_portfolio_context.get("experiment_flags") if isinstance(exp_portfolio_context, dict) else {}
    assert isinstance(exp_flags, dict)
    assert exp_flags.get("opportunistic_held_add") is True

def test_trend_plan_writes_held_add_experiment_artifact_only_when_flag_enabled(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *args, **kwargs: _FakeUnifiedDataManager())

    original_build = m._build_trader_signals_from_stock_selection_snapshot

    def _fake_build(snapshot, *, trader_type, plan_inputs=None, **kwargs):  # noqa: ANN001
        if str(trader_type) != "trend":
            return original_build(snapshot, trader_type=trader_type, plan_inputs=plan_inputs, **kwargs)
        portfolio_context = ((plan_inputs or {}).get("default") or {}).get("portfolio_context") if isinstance((plan_inputs or {}).get("default"), dict) else {}
        experiment_flags = portfolio_context.get("experiment_flags") if isinstance(portfolio_context, dict) and isinstance(portfolio_context.get("experiment_flags"), dict) else {}
        held_add_enabled = bool(experiment_flags.get("trend_held_add"))
        target_position = 0.36 if held_add_enabled else 0.31
        action = "buy" if held_add_enabled else "hold"
        seat_action_mode = "held_add" if held_add_enabled else "held_keep"
        reasoning = "trend_held_add_experiment(enabled)" if held_add_enabled else "trend_baseline_hold"
        return {
            "000002.SZ": {
                "target_position": target_position,
                "trader_intended_target_position": target_position,
                "action": action,
                "signal_action": action,
                "seat_action_mode": seat_action_mode,
                "reasoning": reasoning,
                "owner_trader": "trend",
                "seat_id": "trend",
                "source_traders": ["trend"],
                "raw_strength": 1.0,
                "selection_score": 1.0,
                "policy_entry_score": 1.0,
                "has_position": True,
                "sellable_shares": 1000.0,
                "locked_shares_today": 0.0,
                "avg_cost": 9.8,
                "source": "trend.generate_signals",
            }
        }, {"reason": "ok", "candidate_count": 1}

    monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", _fake_build)

    snapshot = {
        "stock_selection_by_trader": {
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot_trend.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    base_plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            },
            "portfolio_context": {
                "seat_state_snapshot": {
                    "facts_only": True,
                    "read_only": True,
                    "seats": {
                        "trend": {
                            "owner_trader": "trend",
                            "deployable_cash": 50000.0,
                            "approved_buying_power": 50000.0,
                            "committed_capital": 31000.0,
                            "reserved_cash": 0.0,
                        }
                    },
                },
            },
        }
    }
    seat_ledger_path = tmp_path / "seat_ledger_trend.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "seats": {
                    "trend": {
                        "positions": {
                            "000002.SZ": {
                                "owner_trader": "trend",
                                "shares_total": 1000,
                                "sellable_shares": 1000,
                                "locked_shares_today": 0,
                                "avg_cost": 9.8,
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    account_config = {
        "seat_ledger": {"path": str(seat_ledger_path)},
        "positions": {
            "000002.SZ": {"shares": 1000, "cost_price": 9.8}
        },
        "total_value": 100000.0,
        "available_cash": 50000.0,
    }
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )

    out_dir_no_flag = tmp_path / "plans_no_flag"
    out_dir_no_flag.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["trend"],
        account_config=account_config,
        output_dir=str(out_dir_no_flag),
        plan_inputs=base_plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )
    assert not (out_dir_no_flag / "trading_plan_held_add_experiment_trend.json").exists()

    plan_inputs_with_flag = json.loads(json.dumps(base_plan_inputs, ensure_ascii=False))
    plan_inputs_with_flag["default"]["portfolio_context"]["experiment_flags"] = {"trend_held_add": True}

    out_dir = tmp_path / "plans_with_flag"
    out_dir.mkdir(parents=True, exist_ok=True)
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["trend"],
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs_with_flag,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = json.loads((out_dir / "trading_plan_trend.json").read_text(encoding="utf-8"))
    canonical_signals = canonical.get("signals") or []
    assert isinstance(canonical_signals, list)
    assert canonical_signals
    assert canonical_signals[0].get("action") == "hold"
    canonical_plan_inputs = canonical.get("plan_inputs") or {}
    canonical_portfolio_context = ((canonical_plan_inputs.get("default") or {}).get("portfolio_context") if isinstance(canonical_plan_inputs.get("default"), dict) else {})
    assert isinstance(canonical_portfolio_context, dict)
    assert "experiment_flags" not in canonical_portfolio_context

    experiment_path = out_dir / "trading_plan_held_add_experiment_trend.json"
    assert experiment_path.exists()
    experiment = json.loads(experiment_path.read_text(encoding="utf-8"))

    exp_meta = experiment.get("plan_metadata") or {}
    assert exp_meta.get("trader_type") == "trend"
    assert exp_meta.get("held_add_experiment") is True
    exp_diag = experiment.get("diagnostics") or {}
    held_add_diag = exp_diag.get("held_add_experiment") if isinstance(exp_diag.get("held_add_experiment"), dict) else {}
    assert held_add_diag.get("enabled") is True
    assert held_add_diag.get("scope") == "trend_minimal_held_add"
    assert held_add_diag.get("baseline_plan_path") == str((out_dir / "trading_plan_trend.json").as_posix())
    assert held_add_diag.get("purpose") == "offline_eval_and_promotion_evidence_only"
    assert held_add_diag.get("production_execution_allowed") is False
    compare_preview = held_add_diag.get("target_position_compare_preview") if isinstance(held_add_diag.get("target_position_compare_preview"), list) else []
    assert compare_preview
    first_compare = compare_preview[0] if isinstance(compare_preview[0], dict) else {}
    assert first_compare.get("symbol") == "000002.SZ"
    assert first_compare.get("baseline_action") == "hold"
    assert first_compare.get("experiment_action") == "buy"
    assert abs(float(first_compare.get("baseline_target_position") or 0.0) - 0.31) < 1e-12
    assert abs(float(first_compare.get("experiment_target_position") or 0.0) - 0.36) < 1e-12
    assert abs(float(first_compare.get("delta_target_position") or 0.0) - 0.05) < 1e-12

    exp_signals = experiment.get("signals") or []
    assert isinstance(exp_signals, list)
    assert exp_signals
    first_signal = exp_signals[0] if isinstance(exp_signals[0], dict) else {}
    assert first_signal.get("action") == "buy"
    assert first_signal.get("seat_action_mode") == "held_add"
    exp_plan_inputs = experiment.get("plan_inputs") or {}
    exp_portfolio_context = ((exp_plan_inputs.get("default") or {}).get("portfolio_context") if isinstance(exp_plan_inputs.get("default"), dict) else {})
    exp_flags = exp_portfolio_context.get("experiment_flags") if isinstance(exp_portfolio_context, dict) else {}
    assert isinstance(exp_flags, dict)
    assert exp_flags.get("trend_held_add") is True



