"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py
文件名：trading_plan_generation_service_trader_rl_serving.py
文件职责：
- 把训练侧 RL incumbent serving 结果映射为交易计划正式 per-trader signals；
- 保持 `team fusion -> order builder` 所需字段稳定；
- 不在模块顶层依赖 trading canonical，避免破坏边界守卫。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.training.rl_serving_runtime import (
    TraderRlServingRuntimeError,
    predict_trader_rl_target_rows,
)


def _build_empty_learned_fields_summary() -> dict[str, Any]:
    return {
        "hook_present": False,
        "learning_fields_emitted_symbol_count": 0,
        "trader_intended_target_position_count": 0,
        "urgency_count": 0,
        "training_reference_count": 0,
        "training_evidence_ready_count": 0,
        "shadow_symbol_count": 0,
    }


def build_trader_signals_from_rl_serving(
    *,
    trader_type: str,
    as_of_date: str,
    cfg: Any,
    ranked_symbols: list[str],
    selection_scores_raw: dict[str, float],
    effective_scores: dict[str, float],
    symbol_to_df: dict[str, Any],
    portfolio_context: dict[str, Any] | None,
    owned_symbol_positions: dict[str, dict[str, Any]] | None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    result = predict_trader_rl_target_rows(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        ranked_symbols=list(ranked_symbols or []),
        effective_scores=dict(effective_scores or {}),
        selection_scores_raw=dict(selection_scores_raw or {}),
        symbol_to_df=dict(symbol_to_df or {}),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, dict) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        registry_path=str(getattr(cfg, "trader_rl_serving_registry_path", "runtime_data/trader_rl_incumbent_registry.json")),
    )
    rows = list(result.get("rows") or [])
    diag = dict(result.get("diagnostics") or {})
    training_run_id = str(diag.get("training_run_id") or "").strip()
    training_manifest_path = str(diag.get("manifest_path") or "").strip()
    artifact_id = str(diag.get("artifact_id") or "").strip()
    signature_summary = dict(diag.get("signature_summary") or {}) if isinstance(diag.get("signature_summary"), dict) else {}

    sells: list[dict[str, Any]] = []
    held_buys: list[dict[str, Any]] = []
    new_buys: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        action_hint = str(row.get("action_hint") or "hold").strip().lower()
        has_position = bool(row.get("has_position"))
        if action_hint in {"sell", "reduce"}:
            sells.append(dict(row))
        elif action_hint == "buy" and has_position:
            held_buys.append(dict(row))
        elif action_hint == "buy":
            new_buys.append(dict(row))

    new_buys.sort(
        key=lambda row: (
            -float(row.get("raw_strength") or 0.0),
            -float(row.get("target_position") or 0.0),
            str(row.get("symbol") or ""),
        )
    )
    buy_cap = int(max(0, int(getattr(cfg, "max_orders_per_trader", 0))))
    if buy_cap > 0:
        new_buys = list(new_buys[:buy_cap])
    selected_rows = list(sells) + list(held_buys) + list(new_buys)

    signals: dict[str, dict[str, Any]] = {}
    for row in selected_rows:
        sym = str(row.get("symbol") or "").strip()
        if not sym:
            continue
        action_hint = str(row.get("action_hint") or "hold").strip().lower()
        target_position = float(max(0.0, float(row.get("target_position") or 0.0)))
        signal_action = "buy"
        if action_hint in {"sell", "reduce"}:
            signal_action = "reduce" if target_position > 0.0 else "sell"
        signals[sym] = {
            "target_position": float(target_position),
            "signal_strength": float(max(0.0, float(row.get("raw_strength") or 0.0))),
            "confidence": float(max(0.0, min(1.0, float(row.get("confidence") or 0.0)))),
            "policy_entry_score": float(max(0.0, min(1.0, float(row.get("confidence") or 0.0)))),
            "policy_entry_score_source": "trader_rl_serving_confidence",
            "source_traders": [str(trader_type)],
            "owner_trader": str(trader_type),
            "seat_id": str(trader_type),
            "raw_strength": float(max(0.0, float(row.get("raw_strength") or 0.0))),
            "selection_score": float(row.get("effective_selection_score") or 0.0),
            "selection_score_raw": float(row.get("selection_score_raw") or 0.0),
            "effective_selection_score": float(row.get("effective_selection_score") or 0.0),
            "rank_reason": "rl_incumbent_target_position",
            "signal_action": str(signal_action),
            "sellable_shares": float(row.get("sellable_shares") or 0.0),
            "locked_shares_today": float(row.get("locked_shares_today") or 0.0),
            "avg_cost": float(row.get("avg_cost") or 0.0),
            "has_position": bool(row.get("has_position")),
            "reasoning": str(row.get("reasoning") or "") or None,
            "decision_source": "trader_rl_incumbent_serving",
            "trader_intended_target_position": float(target_position),
            "training_run_id": str(row.get("training_run_id") or training_run_id or ""),
            "training_manifest_path": str(row.get("training_manifest_path") or training_manifest_path or ""),
            "rl_artifact_id": str(artifact_id or ""),
        }
        if row.get("target_position_ratio_raw") is not None:
            signals[sym]["rl_target_position_ratio_raw"] = float(row.get("target_position_ratio_raw") or 0.0)
        if row.get("target_bucket_id") is not None:
            signals[sym]["rl_target_bucket_id"] = int(row.get("target_bucket_id"))
        if signature_summary:
            signals[sym]["rl_signature_summary"] = dict(signature_summary)

    diag.update(
        {
            "selected_signal_count": int(len(signals)),
            "selected_sell_count": int(len(sells)),
            "selected_held_buy_count": int(len(held_buys)),
            "selected_new_buy_count": int(len(new_buys)),
            "buy_cap": int(buy_cap),
            "decision_source": "trader_rl_incumbent_serving",
            "artifact_id": str(artifact_id or ""),
            "training_run_id": str(training_run_id or (Path(training_manifest_path).parent.name if training_manifest_path else "")),
            "manifest_path": str(training_manifest_path or ""),
            "signature_summary": dict(signature_summary),
        }
    )
    return signals, {
        "reason": "ok" if signals else "rl_serving_no_actionable_signals",
        "rl_serving_summary": dict(diag),
        "learned_fields_summary": _build_empty_learned_fields_summary(),
    }


def try_build_trader_signals_from_rl_serving(
    **kwargs: Any,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    try:
        return build_trader_signals_from_rl_serving(**kwargs)
    except TraderRlServingRuntimeError as exc:
        return {}, {
            "reason": "rl_serving_error",
            "fallback_blocked": True,
            "decision_source": "rl_error",
            "error": str(exc),
            "rl_serving_summary": {
                "status": "error",
                "error": str(exc),
            },
            "learned_fields_summary": _build_empty_learned_fields_summary(),
        }
