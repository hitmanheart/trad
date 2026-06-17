"""
文件路径：zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py
文件名：trading_plan_generation_service_trader_signals_snapshot.py
文件职责：
- 从 trading_plan_generation_service.py 拆分：基于 stock_selection_snapshot + 本地 OHLCV 生成 per-trader signals 的实现；
- 主文件保留稳定入口（thin wrapper），本模块仅被主文件调用/导入。

设计说明（Phase 2.5 Source/Data）：
- 允许从 trader prediction 可选透传学习字段（`local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / training_run_id / training_manifest_path`）；
- 默认只做 facts-only 透传与训练证据摘要；
- 若 learning-fields 已 ready 且 symbol 当前已有持仓，
  允许优先用 `local_intended_target_position_before_position_sizing` 决定 held 目标仓位；
- 训练证据只读本地 manifest，缺失时必须显式写明 blocked_reasons，避免“看起来像学习字段其实没有证据”。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from strategies.ai_traders.trader_runtime_support import (
    compute_named_seat_current_position_ratio,
    extract_named_seat_state,
)

MIN_TRAINING_EVAL_EPISODES = 15
MIN_TRAINING_EPISODE_METRICS = 1
_OPTIMIZATION_LANE_LABELS = {
    "baseline": "基线续训",
    "algo_tune": "算法调优",
    "reward_candidate": "奖励候选",
}


def _build_effective_selection_scores(
    *,
    symbols: list[str],
    scores_by_symbol: dict[str, float],
) -> tuple[dict[str, float], dict[str, Any]]:
    """Normalize ranker raw scores into positive execution weights.

    人话：
    - 原始 ranker 分数常常全是负数，但相对排序仍然有信息；
    - 计划生成需要的是“正向可比较强度”，不是“raw score 必须 > 0”。
    """
    ordered_rows: list[tuple[str, float]] = []
    for sym in symbols:
        sym_s = str(sym or "").strip()
        if not sym_s:
            continue
        try:
            raw = float(scores_by_symbol.get(sym_s, 0.0) or 0.0)
        except (TypeError, ValueError, OverflowError):
            raw = 0.0
        ordered_rows.append((sym_s, float(raw)))
    if not ordered_rows:
        return {}, {"status": "missing_candidates", "method": "rank_shift_v1"}

    ordered_rows.sort(key=lambda item: (float(item[1]), str(item[0])), reverse=True)
    raw_values = [float(v) for _sym, v in ordered_rows]
    raw_min = float(min(raw_values))
    raw_max = float(max(raw_values))
    denom = float(raw_max - raw_min)
    total = int(len(ordered_rows))
    out: dict[str, float] = {}
    for idx, (sym_s, raw) in enumerate(ordered_rows):
        rank_component = float(total - idx) / float(total) if total > 0 else 0.0
        if denom > 1e-12:
            shifted_component = float(raw - raw_min) / float(denom)
        else:
            shifted_component = 1.0
        effective = float(max(1e-6, 0.7 * rank_component + 0.3 * shifted_component))
        out[sym_s] = effective
    return out, {
        "status": "ready",
        "method": "rank_shift_v1",
        "candidate_count": int(total),
        "raw_score_min": float(raw_min),
        "raw_score_max": float(raw_max),
        "all_raw_scores_non_positive": bool(raw_max <= 0.0),
    }


def _increment_counter(bucket: dict[str, int], key: object) -> None:
    try:
        k = str(key or "").strip()
    except (TypeError, ValueError):
        k = ""
    if not k:
        return
    bucket[k] = int(bucket.get(k, 0) or 0) + 1


def _held_learning_fields_current_position_ratio(
    *,
    trader_type: str,
    portfolio_context: dict[str, Any] | None,
    symbol_position: dict[str, Any] | None,
    held_reasoning_snapshot: dict[str, Any] | None,
    last_price: float,
) -> float:
    snapshot = held_reasoning_snapshot if isinstance(held_reasoning_snapshot, dict) else {}
    try:
        current_ratio = snapshot.get("current_position_ratio")
        if current_ratio is not None:
            return float(min(1.0, max(0.0, float(current_ratio))))
    except (TypeError, ValueError, OverflowError):
        pass
    seat_state = extract_named_seat_state(portfolio_context, str(trader_type))
    return float(
        min(
            1.0,
            max(
                0.0,
                compute_named_seat_current_position_ratio(
                    current_symbol_position=(dict(symbol_position) if isinstance(symbol_position, dict) else {}),
                    seat_state=(dict(seat_state) if isinstance(seat_state, dict) else {}),
                    last_price=float(max(0.0, float(last_price or 0.0))),
                ),
            ),
        )
    )


def _build_held_learning_fields_override(
    *,
    trader_type: str,
    portfolio_context: dict[str, Any] | None,
    symbol_position: dict[str, Any] | None,
    held_reasoning_snapshot: dict[str, Any] | None,
    last_price: float,
    intended_target_position: float | None,
    confidence: float,
    urgency: float | None,
    training_evidence: dict[str, Any] | None,
    raw_payload: dict[str, Any] | None,
    base_reasoning: str,
) -> dict[str, Any] | None:
    if not isinstance(symbol_position, dict) or not bool(symbol_position.get("has_position")):
        return None
    if not isinstance(training_evidence, dict) or not bool(training_evidence.get("ready_for_learned_fields")):
        return None
    try:
        intended = float(intended_target_position)
    except (TypeError, ValueError, OverflowError):
        return None
    intended = float(min(1.0, max(0.0, intended)))
    current_ratio = _held_learning_fields_current_position_ratio(
        trader_type=str(trader_type),
        portfolio_context=portfolio_context,
        symbol_position=symbol_position,
        held_reasoning_snapshot=held_reasoning_snapshot,
        last_price=float(last_price),
    )
    delta = float(intended - current_ratio)
    if abs(delta) < 0.0025:
        return {
            "route": "keep",
            "target_position": float(intended),
            "reasoning": str(base_reasoning or "")
            or (
                "learning_fields_ready_hold("
                f"current_position_ratio={current_ratio:.4f},"
                f"intended_target_position={intended:.4f})"
            ),
        }

    seat_state = extract_named_seat_state(portfolio_context, str(trader_type))
    approved_buying_power = float((seat_state or {}).get("approved_buying_power") or 0.0)
    deployable_cash = float((seat_state or {}).get("deployable_cash") or 0.0)
    confidence_effective = float(min(1.0, max(0.0, max(float(confidence or 0.0), float(urgency or 0.0)))))
    reasoning = (
        "learning_fields_ready_override("
        f"current_position_ratio={current_ratio:.4f},"
        f"intended_target_position={intended:.4f},"
        f"urgency={float(urgency or 0.0):.4f})"
    )
    if base_reasoning:
        reasoning = f"{reasoning}|fallback={str(base_reasoning)}"
    override_snapshot = {
        "reasoning_key": "learning_fields_ready_override",
        "style_metrics": {
            "current_position_ratio": float(current_ratio),
            "intended_target_position": float(intended),
            "local_urgency_before_rebalance_scheduler": (float(urgency) if urgency is not None else None),
        },
        "metric_sequence": [
            ("current_position_ratio", float(current_ratio), ".4f"),
            ("intended_target_position", float(intended), ".4f"),
            ("local_urgency_before_rebalance_scheduler", float(urgency or 0.0), ".4f"),
        ],
        "sellable_shares": float(symbol_position.get("sellable_shares") or 0.0),
        "locked_shares_today": float(symbol_position.get("locked_shares_today") or 0.0),
        "current_position_ratio": float(current_ratio),
        "avg_cost": float(symbol_position.get("avg_cost") or 0.0),
        "target_position_label": "intended_target_position",
        "target_position": float(intended),
        "approved_buying_power": float(max(0.0, approved_buying_power)),
        "deployable_cash": float(max(0.0, deployable_cash)),
        "fallback_reasoning_key": (
            str((held_reasoning_snapshot or {}).get("reasoning_key") or "").strip()
            if isinstance(held_reasoning_snapshot, dict)
            else None
        ),
    }
    if delta < 0.0:
        return {
            "route": "sell",
            "signal_action": ("sell" if intended <= 1e-9 else "reduce"),
            "target_position": float(intended),
            "confidence": float(confidence_effective),
            "reasoning": reasoning,
            "held_reasoning_snapshot": override_snapshot,
            "seat_action_mode": ("held_exit" if intended <= 1e-9 else "held_reduce"),
            "seat_state_applied": bool((raw_payload or {}).get("seat_state_applied")),
        }
    if approved_buying_power <= 0.0 or deployable_cash <= 0.0:
        return None
    return {
        "route": "buy",
        "signal_action": "buy",
        "target_position": float(intended),
        "confidence": float(confidence_effective),
        "reasoning": reasoning,
        "held_reasoning_snapshot": override_snapshot,
        "seat_action_mode": "active_buy",
        "seat_state_applied": True,
    }


def _select_dominant_counter_key(bucket: dict[str, int] | None) -> str | None:
    raw = bucket if isinstance(bucket, dict) else {}
    if not raw:
        return None
    ordered = sorted(
        [(str(k), int(v or 0)) for k, v in raw.items() if str(k).strip() and int(v or 0) > 0],
        key=lambda kv: (-int(kv[1]), str(kv[0])),
    )
    return ordered[0][0] if ordered else None


def _try_float_or_none(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _clamp01_or_none(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(max(0.0, min(1.0, float(v))))
    except (TypeError, ValueError, OverflowError):
        return None


def _try_str_or_none(v: object) -> str | None:
    try:
        s = str(v or "").strip()
    except (TypeError, ValueError):
        return None
    return s if s else None


def _normalize_optimization_lane(raw: object) -> str:
    lane = str(raw or "").strip().lower()
    if lane in _OPTIMIZATION_LANE_LABELS:
        return lane
    return "baseline"


def _build_optimization_summary_line(
    *,
    lane: object,
    pack_id: object,
    compare_baseline_run_id: object,
    compare_baseline_artifact_id: object,
) -> str | None:
    lane0 = _normalize_optimization_lane(lane)
    pack0 = _try_str_or_none(pack_id)
    baseline_run_id0 = _try_str_or_none(compare_baseline_run_id)
    baseline_artifact_id0 = _try_str_or_none(compare_baseline_artifact_id)
    if not pack0 and not baseline_run_id0 and not baseline_artifact_id0 and lane0 == "baseline":
        return None
    parts = [f"优化类型={_OPTIMIZATION_LANE_LABELS.get(lane0, '基线续训')}"]
    if pack0:
        parts.append(f"优化包={pack0}")
    if baseline_run_id0:
        parts.append(f"对照基线={baseline_run_id0}")
    elif baseline_artifact_id0:
        parts.append(f"对照基线工件={baseline_artifact_id0}")
    else:
        parts.append("对照基线=无 incumbent（首轮冷启动）")
    return "｜".join(parts)


def _summarize_bucket_action_usage(bucket_usage: dict[str, Any] | None) -> dict[str, Any]:
    raw = bucket_usage if isinstance(bucket_usage, dict) else {}
    configured_bucket_count = int(raw.get("configured_bucket_count") or 0)
    distinct_bucket_count = int(raw.get("distinct_bucket_count") or 0)
    edge_bucket_rate = _clamp01_or_none(raw.get("edge_bucket_rate"))
    non_edge_bucket_rate = _clamp01_or_none(raw.get("non_edge_bucket_rate"))
    avg_target_bucket_id = _try_float_or_none(raw.get("avg_target_bucket_id"))
    avg_target_position_ratio = _clamp01_or_none(raw.get("avg_target_position_ratio"))
    bucket_saturation_suspected = bool(raw.get("bucket_saturation_suspected"))
    counts = raw.get("bucket_action_counts") if isinstance(raw.get("bucket_action_counts"), dict) else {}
    dominant_bucket = _select_dominant_counter_key(counts if isinstance(counts, dict) else {})
    summary_line = None
    if configured_bucket_count > 0 and distinct_bucket_count > 0:
        edge_pct = f"{float(edge_bucket_rate or 0.0) * 100.0:.1f}%"
        avg_ratio_pct = f"{float(avg_target_position_ratio or 0.0) * 100.0:.1f}%"
        status_text = "疑似已贴边" if bucket_saturation_suspected else "暂未见明显贴边"
        dominant_text = f"主用={dominant_bucket}" if dominant_bucket else "主用桶未识别"
        summary_line = (
            f"bucket={configured_bucket_count}档｜边缘桶占比={edge_pct}｜使用档位={distinct_bucket_count}｜"
            f"平均目标仓位={avg_ratio_pct}｜{dominant_text}｜{status_text}"
        )
    return {
        "bucket_action_usage_found": bool(configured_bucket_count > 0),
        "bucket_configured_count": int(configured_bucket_count),
        "bucket_distinct_bucket_count": int(distinct_bucket_count),
        "bucket_edge_rate": edge_bucket_rate,
        "bucket_non_edge_rate": non_edge_bucket_rate,
        "bucket_avg_target_bucket_id": avg_target_bucket_id,
        "bucket_avg_target_position_ratio": avg_target_position_ratio,
        "bucket_dominant_bucket": dominant_bucket,
        "bucket_saturation_suspected": bool(bucket_saturation_suspected),
        "bucket_action_usage_summary_line": summary_line,
    }


def _normalize_bucket_values(raw: object) -> list[float]:
    values = raw if isinstance(raw, (list, tuple)) else []
    out: list[float] = []
    for item in values:
        try:
            out.append(float(item))
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _summarize_bucket_contract(
    *,
    meta: dict[str, Any],
    bucket_usage: dict[str, Any] | None,
) -> dict[str, Any]:
    raw = meta if isinstance(meta, dict) else {}
    usage = bucket_usage if isinstance(bucket_usage, dict) else {}
    bucket_values = _normalize_bucket_values(raw.get("seat_target_position_buckets_effective"))
    if not bucket_values:
        bucket_values = _normalize_bucket_values(usage.get("configured_target_position_buckets"))
    bucket_count = int(raw.get("seat_target_bucket_count_effective") or 0)
    if bucket_count <= 0:
        bucket_count = int(len(bucket_values) or int(usage.get("configured_bucket_count") or 0))
    bucket_label = _try_str_or_none(raw.get("bucket_experiment_label"))

    summary_line = None
    if bucket_count > 0:
        summary_line = f"动作档位={bucket_count}档"
        if bucket_label:
            summary_line += f"｜实验={bucket_label}"

    return {
        "bucket_experiment_label": bucket_label,
        "seat_target_bucket_count_effective": int(max(0, bucket_count)),
        "seat_target_position_buckets_effective": list(bucket_values),
        "bucket_contract_summary_line": summary_line,
    }


def _summarize_action_space_identity(
    *,
    meta: dict[str, Any],
    action_diagnostics: dict[str, Any] | None,
) -> dict[str, Any]:
    raw_meta = meta if isinstance(meta, dict) else {}
    raw_diag = action_diagnostics if isinstance(action_diagnostics, dict) else {}
    summary = raw_diag.get("action_space_summary") if isinstance(raw_diag.get("action_space_summary"), dict) else {}

    family = _try_str_or_none(raw_meta.get("action_space_family")) or _try_str_or_none(summary.get("family"))
    version = _try_str_or_none(raw_meta.get("action_space_version")) or _try_str_or_none(summary.get("version"))
    projection_mode = _try_str_or_none(raw_meta.get("action_space_projection_mode")) or _try_str_or_none(
        summary.get("projection_mode")
    )
    summary_line = _try_str_or_none(summary.get("summary_line"))
    if not summary_line and family and version and projection_mode:
        summary_line = f"动作空间={family}({version})｜投影={projection_mode}"
    return {
        "action_space_family": family,
        "action_space_version": version,
        "action_space_projection_mode": projection_mode,
        "action_space_summary_found": bool(summary_line),
        "action_space_summary_line": summary_line,
    }


def _summarize_registry_write_gate(
    *,
    meta: dict[str, Any],
    metrics: dict[str, Any],
) -> dict[str, Any]:
    raw_meta = meta if isinstance(meta, dict) else {}
    raw_metrics = metrics if isinstance(metrics, dict) else {}
    gate = raw_meta.get("registry_write_gate") if isinstance(raw_meta.get("registry_write_gate"), dict) else {}
    compare = raw_metrics.get("compare") if isinstance(raw_metrics.get("compare"), dict) else {}
    promotion_decision = (
        compare.get("promotion_decision") if isinstance(compare.get("promotion_decision"), dict) else {}
    )
    compare_summary = raw_meta.get("compare_summary") if isinstance(raw_meta.get("compare_summary"), dict) else {}
    gate_found = bool(gate)
    allowed = gate.get("allowed") if gate_found else None
    status = _try_str_or_none(gate.get("status")) if gate_found else None
    reason = _try_str_or_none(gate.get("reason")) or _try_str_or_none(promotion_decision.get("reason"))
    compare_status = (
        _try_str_or_none(gate.get("compare_summary_status"))
        or _try_str_or_none(compare_summary.get("status"))
    )
    summary_line = None
    if gate_found:
        if bool(allowed):
            summary_line = f"正式上岗门禁=放行｜compare_summary={compare_status or 'ready'}"
        elif str(reason or "") == "compare_summary_not_ready":
            summary_line = f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
        elif str(reason or "") == "compare_baseline_as_of_date_missing":
            current_as_of_date = _try_str_or_none(gate.get("current_as_of_date"))
            summary_line = (
                "正式上岗门禁=阻断｜原因=冠军对照窗口日期缺失"
                f"｜current={current_as_of_date or 'unknown'}"
            )
        elif str(reason or "") == "compare_baseline_as_of_date_mismatch":
            baseline_as_of_date = _try_str_or_none(gate.get("compare_baseline_as_of_date"))
            current_as_of_date = _try_str_or_none(gate.get("current_as_of_date"))
            summary_line = (
                "正式上岗门禁=阻断｜原因=冠军对照窗口不是当前交易日"
                f"｜baseline={baseline_as_of_date or 'unknown'}｜current={current_as_of_date or 'unknown'}"
            )
        else:
            summary_line = f"正式上岗门禁=阻断｜原因={reason or '未满足晋升条件'}"
    elif str(reason or "") == "challenger_compare_summary_not_ready":
        summary_line = f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
    return {
        "registry_write_gate_found": bool(gate_found),
        "registry_write_gate_allowed": allowed if isinstance(allowed, bool) else None,
        "registry_write_gate_status": status,
        "registry_write_gate_reason": reason,
        "registry_write_gate_compare_summary_status": compare_status,
        "registry_write_gate_summary_line": summary_line,
    }


def _summarize_risk_response_diagnostics(risk_response: dict[str, Any] | None) -> dict[str, Any]:
    raw = risk_response if isinstance(risk_response, dict) else {}
    by_signal = raw.get("by_signal") if isinstance(raw.get("by_signal"), dict) else {}

    def _node(signal: str) -> dict[str, Any]:
        item = by_signal.get(signal) if isinstance(by_signal.get(signal), dict) else {}
        return {
            "seen_count": int(item.get("seen_count_total") or 0),
            "de_risk_rate": _clamp01_or_none(item.get("de_risk_rate")),
            "adding_risk_rate": _clamp01_or_none(item.get("adding_risk_rate")),
            "avg_de_risk_ratio": _clamp01_or_none(item.get("avg_de_risk_ratio")),
        }

    stop_loss = _node("stop_loss")
    take_profit = _node("take_profit")
    rows: list[str] = []
    for label, item in (("止损", stop_loss), ("止盈", take_profit)):
        seen = int(item.get("seen_count") or 0)
        if seen <= 0:
            continue
        bits = [f"{label}响应={seen}次"]
        de_risk_rate = item.get("de_risk_rate")
        adding_risk_rate = item.get("adding_risk_rate")
        avg_de_risk_ratio = item.get("avg_de_risk_ratio")
        if de_risk_rate is not None:
            bits.append(f"主动降仓={float(de_risk_rate) * 100.0:.1f}%")
        if adding_risk_rate is not None:
            bits.append(f"逆势加仓={float(adding_risk_rate) * 100.0:.1f}%")
        if avg_de_risk_ratio is not None:
            bits.append(f"平均降仓={float(avg_de_risk_ratio) * 100.0:.1f}%")
        rows.append("｜".join(bits))

    return {
        "risk_response_observed": bool(rows),
        "risk_response_summary_line": "；".join(rows) if rows else None,
        "risk_stop_loss_seen_count": int(stop_loss.get("seen_count") or 0),
        "risk_stop_loss_de_risk_rate": stop_loss.get("de_risk_rate"),
        "risk_stop_loss_adding_risk_rate": stop_loss.get("adding_risk_rate"),
        "risk_stop_loss_avg_de_risk_ratio": stop_loss.get("avg_de_risk_ratio"),
        "risk_take_profit_seen_count": int(take_profit.get("seen_count") or 0),
        "risk_take_profit_de_risk_rate": take_profit.get("de_risk_rate"),
        "risk_take_profit_adding_risk_rate": take_profit.get("adding_risk_rate"),
        "risk_take_profit_avg_de_risk_ratio": take_profit.get("avg_de_risk_ratio"),
    }


def _summarize_buy_execution_diagnostics(buy_execution: dict[str, Any] | None) -> dict[str, Any]:
    raw = buy_execution if isinstance(buy_execution, dict) else {}
    request_count_mean = _try_float_or_none(raw.get("buy_request_count_mean"))
    trade_count_mean = _try_float_or_none(raw.get("buy_trade_count_mean"))
    partial_fill_count_mean = _try_float_or_none(raw.get("buy_partial_fill_count_mean"))
    fill_ratio_total_mean = _clamp01_or_none(raw.get("buy_fill_ratio_total_mean"))
    reallocation_fill_count_mean = _try_float_or_none(raw.get("buy_reallocation_fill_count_mean"))
    reallocated_value_total_mean = _try_float_or_none(raw.get("buy_reallocated_value_total_mean"))
    buy_execution_observed = bool((request_count_mean or 0.0) > 0.0)
    buy_reallocation_observed = bool((reallocation_fill_count_mean or 0.0) > 0.0 and (reallocated_value_total_mean or 0.0) > 0.0)

    summary_line = None
    if buy_execution_observed:
        bits: list[str] = []
        if fill_ratio_total_mean is not None:
            bits.append(f"买入满足率={float(fill_ratio_total_mean) * 100.0:.1f}%")
        if trade_count_mean is not None and request_count_mean is not None and request_count_mean > 0.0:
            bits.append(f"成交请求={float(trade_count_mean):.1f}/{float(request_count_mean):.1f}")
        if partial_fill_count_mean is not None and partial_fill_count_mean > 0.0:
            bits.append(f"部分成交均值={float(partial_fill_count_mean):.1f}")
        if buy_reallocation_observed:
            bits.append(f"二次回填={float(reallocation_fill_count_mean or 0.0):.1f}次")
            bits.append(f"回填金额={float(reallocated_value_total_mean or 0.0):.1f}")
        summary_line = "｜".join(bits) if bits else None

    return {
        "buy_execution_observed": bool(buy_execution_observed),
        "buy_reallocation_observed": bool(buy_reallocation_observed),
        "buy_request_count_mean": request_count_mean,
        "buy_trade_count_mean": trade_count_mean,
        "buy_partial_fill_count_mean": partial_fill_count_mean,
        "buy_fill_ratio_total_mean": fill_ratio_total_mean,
        "buy_reallocation_fill_count_mean": reallocation_fill_count_mean,
        "buy_reallocated_value_total_mean": reallocated_value_total_mean,
        "buy_execution_summary_line": summary_line,
    }


def _summarize_cash_reserve_diagnostics(cash_reserve: dict[str, Any] | None) -> dict[str, Any]:
    raw = cash_reserve if isinstance(cash_reserve, dict) else {}
    cash_reserve_step_count_mean = _try_float_or_none(raw.get("cash_reserve_step_count_mean"))
    cash_reserve_pressured_step_count_mean = _try_float_or_none(raw.get("cash_reserve_pressured_step_count_mean"))
    cash_reserve_ratio_mean = _clamp01_or_none(raw.get("cash_reserve_ratio_mean"))
    reserved_cash_target_mean = _try_float_or_none(raw.get("reserved_cash_target_mean"))
    deployable_cash_target_hint_mean = _try_float_or_none(raw.get("deployable_cash_target_hint_mean"))
    cash_reserve_observed = bool(
        (cash_reserve_ratio_mean or 0.0) > 0.0
        or (reserved_cash_target_mean or 0.0) > 0.0
        or (cash_reserve_pressured_step_count_mean or 0.0) > 0.0
    )

    summary_line = None
    if cash_reserve_observed:
        bits: list[str] = []
        if cash_reserve_ratio_mean is not None:
            bits.append(f"现金保留提示={float(cash_reserve_ratio_mean) * 100.0:.1f}%")
        if reserved_cash_target_mean is not None:
            bits.append(f"目标留现={float(reserved_cash_target_mean):.1f}")
        if deployable_cash_target_hint_mean is not None:
            bits.append(f"可动用提示={float(deployable_cash_target_hint_mean):.1f}")
        if cash_reserve_pressured_step_count_mean is not None and cash_reserve_pressured_step_count_mean > 0.0:
            bits.append(f"留现压力步数={float(cash_reserve_pressured_step_count_mean):.1f}")
        summary_line = "｜".join(bits) if bits else None

    return {
        "cash_reserve_observed": bool(cash_reserve_observed),
        "cash_reserve_step_count_mean": cash_reserve_step_count_mean,
        "cash_reserve_pressured_step_count_mean": cash_reserve_pressured_step_count_mean,
        "cash_reserve_ratio_mean": cash_reserve_ratio_mean,
        "reserved_cash_target_mean": reserved_cash_target_mean,
        "deployable_cash_target_hint_mean": deployable_cash_target_hint_mean,
        "cash_reserve_summary_line": summary_line,
    }


def _summarize_sell_execution_diagnostics(sell_execution: dict[str, Any] | None) -> dict[str, Any]:
    raw = sell_execution if isinstance(sell_execution, dict) else {}
    sell_trade_count_mean = _try_float_or_none(raw.get("sell_trade_count_mean"))
    sell_stop_loss_count_mean = _try_float_or_none(raw.get("sell_stop_loss_count_mean"))
    sell_take_profit_count_mean = _try_float_or_none(raw.get("sell_take_profit_count_mean"))
    sell_rebalance_count_mean = _try_float_or_none(raw.get("sell_rebalance_count_mean"))
    sell_realized_pnl_ratio_mean = _try_float_or_none(raw.get("sell_realized_pnl_ratio_mean"))
    sell_stop_loss_realized_pnl_ratio_mean = _try_float_or_none(raw.get("sell_stop_loss_realized_pnl_ratio_mean"))
    sell_take_profit_realized_pnl_ratio_mean = _try_float_or_none(raw.get("sell_take_profit_realized_pnl_ratio_mean"))
    sell_rebalance_realized_pnl_ratio_mean = _try_float_or_none(raw.get("sell_rebalance_realized_pnl_ratio_mean"))
    sell_execution_observed = bool((sell_trade_count_mean or 0.0) > 0.0)

    summary_line = None
    if sell_execution_observed:
        bits: list[str] = [f"卖出执行={float(sell_trade_count_mean or 0.0):.1f}笔"]
        signal_bits: list[str] = []
        if (sell_stop_loss_count_mean or 0.0) > 0.0:
            signal_bits.append(f"止损={float(sell_stop_loss_count_mean or 0.0):.1f}")
        if (sell_take_profit_count_mean or 0.0) > 0.0:
            signal_bits.append(f"止盈={float(sell_take_profit_count_mean or 0.0):.1f}")
        if (sell_rebalance_count_mean or 0.0) > 0.0:
            signal_bits.append(f"调仓={float(sell_rebalance_count_mean or 0.0):.1f}")
        if signal_bits:
            bits.append("信号=" + "/".join(signal_bits))
        if sell_realized_pnl_ratio_mean is not None:
            bits.append(f"平均已实现盈亏={float(sell_realized_pnl_ratio_mean) * 100.0:.1f}%")
        summary_line = "｜".join(bits)

    return {
        "sell_execution_observed": bool(sell_execution_observed),
        "sell_trade_count_mean": sell_trade_count_mean,
        "sell_stop_loss_count_mean": sell_stop_loss_count_mean,
        "sell_take_profit_count_mean": sell_take_profit_count_mean,
        "sell_rebalance_count_mean": sell_rebalance_count_mean,
        "sell_realized_pnl_ratio_mean": sell_realized_pnl_ratio_mean,
        "sell_stop_loss_realized_pnl_ratio_mean": sell_stop_loss_realized_pnl_ratio_mean,
        "sell_take_profit_realized_pnl_ratio_mean": sell_take_profit_realized_pnl_ratio_mean,
        "sell_rebalance_realized_pnl_ratio_mean": sell_rebalance_realized_pnl_ratio_mean,
        "sell_execution_summary_line": summary_line,
    }


def _load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _resolve_training_manifest_path(*, training_run_id: str | None, training_manifest_path: str | None) -> Path | None:
    mp = _try_str_or_none(training_manifest_path)
    if mp:
        p = Path(mp)
        if not p.is_absolute():
            p = Path.cwd() / p
        return p
    rid = _try_str_or_none(training_run_id)
    if rid:
        return Path.cwd() / "runtime_data" / "training_runs" / str(rid) / "manifest.json"
    return None


def _resolve_learning_fields_shadow_path(*, manifest: dict[str, Any], manifest_path: Path) -> Path:
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    hinted = str(meta.get("learned_fields_artifact_path") or "").strip() if isinstance(meta, dict) else ""
    p = Path(hinted) if hinted else (manifest_path.parent / "learning_fields_shadow.json")
    if not p.is_absolute():
        p = Path.cwd() / p
    return p


def _summarize_required_open_day_repair_alignment(
    *,
    observation_preflight: dict[str, Any],
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "status": "not_needed",
        "last_found": False,
        "last_path": str((Path.cwd() / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").as_posix()),
        "target_trade_date": None,
        "relevant_dataset_keys": [],
        "relevant_source_names": [],
        "last_end_day": None,
        "last_status": None,
        "last_missing_end_day_keys": [],
        "relevant_attempted_dataset_keys": [],
        "relevant_pending_dataset_keys": [],
    }
    auto = observation_preflight.get("auto_repair_hints") if isinstance(observation_preflight, dict) else {}
    req = auto.get("required_open_day_repair") if isinstance(auto, dict) else {}
    if not isinstance(req, dict) or not bool(req.get("eligible")):
        return out

    target_trade_date = _try_str_or_none(req.get("target_trade_date"))
    dataset_keys = [str(x).strip() for x in (req.get("dataset_keys") or []) if str(x).strip()]
    source_names = [str(x).strip() for x in (req.get("source_names") or []) if str(x).strip()]
    out["target_trade_date"] = target_trade_date
    out["relevant_dataset_keys"] = list(dataset_keys)
    out["relevant_source_names"] = list(source_names)

    repair_last = _load_json_dict(Path(out["last_path"]))
    if not isinstance(repair_last, dict):
        out["status"] = "repair_evidence_missing"
        return out

    out["last_found"] = True
    out["last_status"] = _try_str_or_none(repair_last.get("status"))
    out["last_end_day"] = _try_str_or_none(repair_last.get("end_day")) or _try_str_or_none(repair_last.get("end_date"))
    missing_end_day_keys = [
        str(x).strip() for x in (repair_last.get("missing_required_end_day_keys") or []) if str(x).strip()
    ]
    out["last_missing_end_day_keys"] = list(missing_end_day_keys)

    attempted = repair_last.get("attempted_repairs")
    attempted_dataset_keys: list[str] = []
    if isinstance(attempted, list):
        for item in attempted:
            if not isinstance(item, dict):
                continue
            dataset_key = str(item.get("dataset_key") or "").strip()
            day = str(item.get("day") or "").strip()
            if dataset_key and dataset_key in set(dataset_keys) and (not target_trade_date or day == target_trade_date):
                attempted_dataset_keys.append(dataset_key)
    out["relevant_attempted_dataset_keys"] = sorted(set(attempted_dataset_keys))

    pending = [key for key in dataset_keys if key in set(missing_end_day_keys)]
    out["relevant_pending_dataset_keys"] = list(pending)

    if target_trade_date and out["last_end_day"] and str(out["last_end_day"]) != str(target_trade_date):
        out["status"] = "repair_not_for_target_day"
        return out
    if pending:
        out["status"] = "still_missing_after_repair"
        return out
    out["status"] = "covered"
    return out


def _summarize_training_evidence(
    *,
    symbol: str | None,
    training_run_id: str | None,
    training_manifest_path: str | None,
    cache: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    rid = _try_str_or_none(training_run_id)
    mp = _resolve_training_manifest_path(training_run_id=rid, training_manifest_path=training_manifest_path)
    if rid is None and mp is None:
        return None

    key = f"{rid or ''}|{str(mp) if mp is not None else ''}"
    if key in cache:
        return dict(cache[key])

    out: dict[str, Any] = {
        "facts_only": True,
        "training_run_id": str(rid) if rid else None,
        "training_manifest_path": str(mp.as_posix()) if mp is not None else None,
        "manifest_found": False,
        "manifest_status": None,
        "quality_gate_passed": None,
        "quality_gate_reasons": [],
        "evidence_gate_passed": None,
        "eval_episodes": None,
        "episode_metrics_count": None,
        "stage1_timesteps": None,
        "stage2_timesteps": None,
        "ready_for_learned_fields": False,
        "shadow_artifact_found": False,
        "shadow_symbol_found": False,
        "shadow_action_name": None,
        "shadow_observation_builder_id": None,
        "observation_schema_version": None,
        "feature_set_id": None,
        "bucket_experiment_label": None,
        "seat_target_bucket_count_effective": 0,
        "seat_target_position_buckets_effective": [],
        "bucket_contract_summary_line": None,
        "action_space_family": None,
        "action_space_version": None,
        "action_space_projection_mode": None,
        "action_space_summary_found": False,
        "action_space_summary_line": None,
        "optimization_context_found": False,
        "optimization_lane": None,
        "optimization_pack_id": None,
        "compare_baseline_run_id": None,
        "compare_baseline_artifact_id": None,
        "compare_baseline_source": None,
        "optimization_summary_line": None,
        "registry_write_gate_found": False,
        "registry_write_gate_allowed": None,
        "registry_write_gate_status": None,
        "registry_write_gate_reason": None,
        "registry_write_gate_compare_summary_status": None,
        "registry_write_gate_summary_line": None,
        "observation_preflight_status": None,
        "observation_preflight_reason": None,
        "latest_complete_trade_date": None,
        "latest_date_based_complete_trade_date": None,
        "observation_latest_complete_trade_date_resolution_status": None,
        "observation_required_sources": [],
        "observation_source_latest_dates": {},
        "observation_cyq_missing_symbols_count": 0,
        "observation_cyq_missing_symbols_sample": [],
        "observation_cyq_missing_columns_by_symbol": {},
        "observation_cyq_suspend_exempt_symbol_count": 0,
        "observation_cyq_suspend_exempt_symbols_sample": [],
        "observation_cyq_tradability_context_missing_symbols_sample": [],
        "observation_sector_mapping_status": None,
        "observation_sector_mapping_missing_sector_codes_sample": [],
        "observation_auto_repair_required_open_day_eligible": False,
        "observation_auto_repair_required_open_day_dataset_keys": [],
        "observation_auto_repair_required_open_day_source_names": [],
        "observation_auto_repair_cyq_history_bootstrap_eligible": False,
        "observation_auto_repair_cyq_history_bootstrap_symbols_count": 0,
        "observation_auto_repair_cyq_history_bootstrap_symbols_sample": [],
        "observation_auto_repair_manual_investigation_required": False,
        "observation_auto_repair_manual_investigation_reasons": [],
        "observation_required_open_day_repair_alignment_status": None,
        "observation_required_open_day_repair_last_found": False,
        "observation_required_open_day_repair_last_status": None,
        "observation_required_open_day_repair_last_end_day": None,
        "observation_required_open_day_repair_relevant_dataset_keys": [],
        "observation_required_open_day_repair_relevant_source_names": [],
        "observation_required_open_day_repair_relevant_attempted_dataset_keys": [],
        "observation_required_open_day_repair_relevant_pending_dataset_keys": [],
        "enable_sector_features_effective": None,
        "enable_cyq_features_effective": None,
        "bucket_action_usage_found": False,
        "bucket_configured_count": 0,
        "bucket_distinct_bucket_count": 0,
        "bucket_edge_rate": None,
        "bucket_non_edge_rate": None,
        "bucket_avg_target_bucket_id": None,
        "bucket_avg_target_position_ratio": None,
        "bucket_dominant_bucket": None,
        "bucket_saturation_suspected": False,
        "bucket_action_usage_summary_line": None,
        "buy_execution_observed": False,
        "buy_reallocation_observed": False,
        "buy_request_count_mean": None,
        "buy_trade_count_mean": None,
        "buy_partial_fill_count_mean": None,
        "buy_fill_ratio_total_mean": None,
        "buy_reallocation_fill_count_mean": None,
        "buy_reallocated_value_total_mean": None,
        "buy_execution_summary_line": None,
        "cash_reserve_observed": False,
        "cash_reserve_step_count_mean": None,
        "cash_reserve_pressured_step_count_mean": None,
        "cash_reserve_ratio_mean": None,
        "reserved_cash_target_mean": None,
        "deployable_cash_target_hint_mean": None,
        "cash_reserve_summary_line": None,
        "sell_execution_observed": False,
        "sell_trade_count_mean": None,
        "sell_stop_loss_count_mean": None,
        "sell_take_profit_count_mean": None,
        "sell_rebalance_count_mean": None,
        "sell_realized_pnl_ratio_mean": None,
        "sell_stop_loss_realized_pnl_ratio_mean": None,
        "sell_take_profit_realized_pnl_ratio_mean": None,
        "sell_rebalance_realized_pnl_ratio_mean": None,
        "sell_execution_summary_line": None,
        "blocked_reasons": [],
    }

    if mp is None:
        out["blocked_reasons"].append("missing_training_manifest_reference")
        cache[key] = dict(out)
        return dict(out)

    manifest = _load_json_dict(mp)
    if not isinstance(manifest, dict):
        out["blocked_reasons"].append("training_manifest_not_found")
        cache[key] = dict(out)
        return dict(out)

    out["manifest_found"] = True
    out["manifest_status"] = str(manifest.get("status") or "") or None
    if rid and str(manifest.get("run_id") or "") and str(manifest.get("run_id")) != str(rid):
        out["blocked_reasons"].append("training_run_id_mismatch")

    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    eval_metrics = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
    quality_gate = metrics.get("quality_gate") if isinstance(metrics.get("quality_gate"), dict) else {}
    evidence_gate = metrics.get("evidence_gate") if isinstance(metrics.get("evidence_gate"), dict) else {}
    stages = manifest.get("stages") if isinstance(manifest.get("stages"), dict) else {}
    stage1 = stages.get("stage1") if isinstance(stages.get("stage1"), dict) else {}
    stage2 = stages.get("stage2") if isinstance(stages.get("stage2"), dict) else {}
    meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    observation_preflight = meta.get("observation_preflight") if isinstance(meta.get("observation_preflight"), dict) else {}
    sector_meta = meta.get("sector_features") if isinstance(meta.get("sector_features"), dict) else {}
    cyq_meta = meta.get("cyq_features") if isinstance(meta.get("cyq_features"), dict) else {}
    optimization_context = meta.get("optimization_context") if isinstance(meta.get("optimization_context"), dict) else {}

    out["quality_gate_passed"] = bool(quality_gate.get("passed")) if quality_gate else False
    quality_reasons = quality_gate.get("reasons") if isinstance(quality_gate, dict) else None
    if isinstance(quality_reasons, list):
        out["quality_gate_reasons"] = [str(x).strip() for x in quality_reasons if str(x).strip()]
    out["evidence_gate_passed"] = bool(evidence_gate.get("passed")) if evidence_gate else False
    out["eval_episodes"] = int(eval_metrics.get("episodes") or 0) if isinstance(eval_metrics, dict) else 0
    epm = eval_metrics.get("episode_metrics") if isinstance(eval_metrics, dict) else None
    out["episode_metrics_count"] = int(len(epm)) if isinstance(epm, list) else 0
    out["stage1_timesteps"] = int(stage1.get("timesteps") or 0) if isinstance(stage1, dict) else 0
    out["stage2_timesteps"] = int(stage2.get("timesteps") or 0) if isinstance(stage2, dict) else 0
    action_diagnostics = eval_metrics.get("action_diagnostics") if isinstance(eval_metrics, dict) else {}
    bucket_usage = (
        action_diagnostics.get("bucket_action_usage")
        if isinstance(action_diagnostics, dict) and isinstance(action_diagnostics.get("bucket_action_usage"), dict)
        else {}
    )
    risk_response_diagnostics = (
        eval_metrics.get("risk_response_diagnostics")
        if isinstance(eval_metrics.get("risk_response_diagnostics"), dict)
        else {}
    )
    buy_execution_diagnostics = (
        eval_metrics.get("buy_execution_diagnostics")
        if isinstance(eval_metrics.get("buy_execution_diagnostics"), dict)
        else {}
    )
    cash_reserve_diagnostics = (
        eval_metrics.get("cash_reserve_diagnostics")
        if isinstance(eval_metrics.get("cash_reserve_diagnostics"), dict)
        else {}
    )
    sell_execution_diagnostics = (
        eval_metrics.get("sell_execution_diagnostics")
        if isinstance(eval_metrics.get("sell_execution_diagnostics"), dict)
        else {}
    )
    out.update(_summarize_bucket_action_usage(bucket_usage if isinstance(bucket_usage, dict) else {}))
    out.update(_summarize_bucket_contract(meta=meta, bucket_usage=bucket_usage if isinstance(bucket_usage, dict) else {}))
    out.update(_summarize_action_space_identity(meta=meta, action_diagnostics=action_diagnostics if isinstance(action_diagnostics, dict) else {}))
    out.update(_summarize_registry_write_gate(meta=meta, metrics=metrics if isinstance(metrics, dict) else {}))
    out.update(_summarize_risk_response_diagnostics(risk_response_diagnostics if isinstance(risk_response_diagnostics, dict) else {}))
    out.update(_summarize_buy_execution_diagnostics(buy_execution_diagnostics if isinstance(buy_execution_diagnostics, dict) else {}))
    out.update(_summarize_cash_reserve_diagnostics(cash_reserve_diagnostics if isinstance(cash_reserve_diagnostics, dict) else {}))
    out.update(_summarize_sell_execution_diagnostics(sell_execution_diagnostics if isinstance(sell_execution_diagnostics, dict) else {}))
    out["observation_preflight_status"] = _try_str_or_none(observation_preflight.get("status"))
    out["observation_preflight_reason"] = _try_str_or_none(observation_preflight.get("reason"))
    out["latest_complete_trade_date"] = _try_str_or_none(meta.get("latest_complete_trade_date"))
    out["latest_date_based_complete_trade_date"] = _try_str_or_none(
        observation_preflight.get("latest_date_based_complete_trade_date")
    )
    resolution_status = _try_str_or_none(observation_preflight.get("latest_complete_trade_date_resolution_status"))
    if not resolution_status:
        latest_complete = _try_str_or_none(meta.get("latest_complete_trade_date"))
        latest_date_based = _try_str_or_none(observation_preflight.get("latest_date_based_complete_trade_date"))
        suspend_exempt_count = int(observation_preflight.get("cyq_suspend_exempt_symbol_count") or 0)
        if latest_complete and latest_date_based and latest_complete != latest_date_based:
            resolution_status = "rolled_back_for_cyq_gap"
        elif suspend_exempt_count > 0 and latest_complete and latest_complete == latest_date_based:
            resolution_status = "exact_date_based_with_suspend_exemption"
        elif latest_complete and latest_complete == latest_date_based:
            resolution_status = "exact_date_based"
    out["observation_latest_complete_trade_date_resolution_status"] = resolution_status
    req_sources = observation_preflight.get("required_sources")
    if isinstance(req_sources, list):
        out["observation_required_sources"] = [str(x).strip() for x in req_sources if str(x).strip()]
    src_latest = observation_preflight.get("source_latest_dates")
    if isinstance(src_latest, dict):
        out["observation_source_latest_dates"] = {
            str(k).strip(): (_try_str_or_none(v) or None)
            for k, v in src_latest.items()
            if str(k).strip()
        }
    out["observation_cyq_missing_symbols_count"] = int(
        observation_preflight.get("cyq_missing_symbols_count") or 0
    )
    cyq_missing_sample = observation_preflight.get("cyq_missing_symbols_sample")
    if isinstance(cyq_missing_sample, list):
        out["observation_cyq_missing_symbols_sample"] = [
            str(x).strip() for x in cyq_missing_sample if str(x).strip()
        ]
    cyq_missing_cols = observation_preflight.get("cyq_missing_columns_by_symbol")
    if isinstance(cyq_missing_cols, dict):
        out["observation_cyq_missing_columns_by_symbol"] = {
            str(k).strip(): [str(col).strip() for col in (v or []) if str(col).strip()]
            for k, v in cyq_missing_cols.items()
            if str(k).strip()
        }
    out["observation_cyq_suspend_exempt_symbol_count"] = int(
        observation_preflight.get("cyq_suspend_exempt_symbol_count") or 0
    )
    cyq_suspend_exempt_sample = observation_preflight.get("cyq_suspend_exempt_symbols_sample")
    if isinstance(cyq_suspend_exempt_sample, list):
        out["observation_cyq_suspend_exempt_symbols_sample"] = [
            str(x).strip() for x in cyq_suspend_exempt_sample if str(x).strip()
        ]
    tradability_context_missing = observation_preflight.get("cyq_tradability_context_missing_symbols_sample")
    if isinstance(tradability_context_missing, list):
        out["observation_cyq_tradability_context_missing_symbols_sample"] = [
            str(x).strip() for x in tradability_context_missing if str(x).strip()
        ]
    sector_mapping = observation_preflight.get("sector_mapping")
    if isinstance(sector_mapping, dict):
        out["observation_sector_mapping_status"] = _try_str_or_none(sector_mapping.get("status"))
        miss_codes = sector_mapping.get("missing_sector_codes_sample")
        if isinstance(miss_codes, list):
            out["observation_sector_mapping_missing_sector_codes_sample"] = [
                str(x).strip() for x in miss_codes if str(x).strip()
            ]
    auto_repair_hints = observation_preflight.get("auto_repair_hints")
    if isinstance(auto_repair_hints, dict):
        req_open_day = auto_repair_hints.get("required_open_day_repair")
        if isinstance(req_open_day, dict):
            out["observation_auto_repair_required_open_day_eligible"] = bool(req_open_day.get("eligible"))
            dataset_keys = req_open_day.get("dataset_keys")
            if isinstance(dataset_keys, list):
                out["observation_auto_repair_required_open_day_dataset_keys"] = [
                    str(x).strip() for x in dataset_keys if str(x).strip()
                ]
            source_names = req_open_day.get("source_names")
            if isinstance(source_names, list):
                out["observation_auto_repair_required_open_day_source_names"] = [
                    str(x).strip() for x in source_names if str(x).strip()
                ]
        cyq_bootstrap = auto_repair_hints.get("cyq_history_bootstrap")
        if isinstance(cyq_bootstrap, dict):
            out["observation_auto_repair_cyq_history_bootstrap_eligible"] = bool(cyq_bootstrap.get("eligible"))
            out["observation_auto_repair_cyq_history_bootstrap_symbols_count"] = int(
                cyq_bootstrap.get("symbols_count") or 0
            )
            symbols_sample = cyq_bootstrap.get("symbols_sample")
            if isinstance(symbols_sample, list):
                out["observation_auto_repair_cyq_history_bootstrap_symbols_sample"] = [
                    str(x).strip() for x in symbols_sample if str(x).strip()
                ]
        manual_hint = auto_repair_hints.get("manual_investigation")
        if isinstance(manual_hint, dict):
            out["observation_auto_repair_manual_investigation_required"] = bool(manual_hint.get("required"))
            reasons = manual_hint.get("reasons")
            if isinstance(reasons, list):
                out["observation_auto_repair_manual_investigation_reasons"] = [
                    str(x).strip() for x in reasons if str(x).strip()
                ]
    repair_alignment = _summarize_required_open_day_repair_alignment(
        observation_preflight=observation_preflight if isinstance(observation_preflight, dict) else {}
    )
    out["observation_required_open_day_repair_alignment_status"] = _try_str_or_none(repair_alignment.get("status"))
    out["observation_required_open_day_repair_last_found"] = bool(repair_alignment.get("last_found"))
    out["observation_required_open_day_repair_last_status"] = _try_str_or_none(repair_alignment.get("last_status"))
    out["observation_required_open_day_repair_last_end_day"] = _try_str_or_none(repair_alignment.get("last_end_day"))
    out["observation_required_open_day_repair_relevant_dataset_keys"] = [
        str(x).strip() for x in (repair_alignment.get("relevant_dataset_keys") or []) if str(x).strip()
    ]
    out["observation_required_open_day_repair_relevant_source_names"] = [
        str(x).strip() for x in (repair_alignment.get("relevant_source_names") or []) if str(x).strip()
    ]
    out["observation_required_open_day_repair_relevant_attempted_dataset_keys"] = [
        str(x).strip() for x in (repair_alignment.get("relevant_attempted_dataset_keys") or []) if str(x).strip()
    ]
    out["observation_required_open_day_repair_relevant_pending_dataset_keys"] = [
        str(x).strip() for x in (repair_alignment.get("relevant_pending_dataset_keys") or []) if str(x).strip()
    ]
    out["observation_schema_version"] = _try_str_or_none(meta.get("observation_schema_version"))
    out["feature_set_id"] = _try_str_or_none(meta.get("feature_set_id"))
    out["optimization_lane"] = _try_str_or_none(
        optimization_context.get("optimization_lane") if isinstance(optimization_context, dict) else meta.get("optimization_lane")
    )
    if out.get("optimization_lane"):
        out["optimization_lane"] = _normalize_optimization_lane(out.get("optimization_lane"))
    out["optimization_pack_id"] = _try_str_or_none(
        optimization_context.get("optimization_pack_id") if isinstance(optimization_context, dict) else meta.get("optimization_pack_id")
    )
    out["compare_baseline_run_id"] = _try_str_or_none(
        optimization_context.get("compare_baseline_run_id")
        if isinstance(optimization_context, dict)
        else meta.get("compare_baseline_run_id")
    )
    out["compare_baseline_artifact_id"] = _try_str_or_none(
        optimization_context.get("compare_baseline_artifact_id")
        if isinstance(optimization_context, dict)
        else meta.get("compare_baseline_artifact_id")
    )
    out["compare_baseline_source"] = _try_str_or_none(
        optimization_context.get("compare_baseline_source")
        if isinstance(optimization_context, dict)
        else meta.get("compare_baseline_source")
    )
    out["optimization_summary_line"] = _try_str_or_none(
        optimization_context.get("optimization_summary_line")
        if isinstance(optimization_context, dict)
        else meta.get("optimization_summary_line")
    )
    if not out.get("optimization_summary_line"):
        out["optimization_summary_line"] = _build_optimization_summary_line(
            lane=out.get("optimization_lane"),
            pack_id=out.get("optimization_pack_id"),
            compare_baseline_run_id=out.get("compare_baseline_run_id"),
            compare_baseline_artifact_id=out.get("compare_baseline_artifact_id"),
        )
    out["optimization_context_found"] = bool(
        out.get("optimization_lane")
        or out.get("optimization_pack_id")
        or out.get("compare_baseline_run_id")
        or out.get("compare_baseline_artifact_id")
        or out.get("optimization_summary_line")
    )
    if sector_meta:
        out["enable_sector_features_effective"] = bool(sector_meta.get("enabled_effective"))
    if cyq_meta:
        out["enable_cyq_features_effective"] = bool(cyq_meta.get("enabled_effective"))

    if str(out.get("manifest_status") or "") != "completed":
        out["blocked_reasons"].append("training_manifest_not_completed")
    if not bool(out.get("quality_gate_passed")):
        out["blocked_reasons"].append("training_quality_gate_failed")
    if not bool(out.get("evidence_gate_passed")):
        out["blocked_reasons"].append("training_evidence_gate_failed")
    if int(out.get("eval_episodes") or 0) < int(MIN_TRAINING_EVAL_EPISODES):
        out["blocked_reasons"].append("training_eval_episodes_insufficient")
    if int(out.get("episode_metrics_count") or 0) < int(MIN_TRAINING_EPISODE_METRICS):
        out["blocked_reasons"].append("training_episode_metrics_missing")
    if int(out.get("stage1_timesteps") or 0) <= 0 or int(out.get("stage2_timesteps") or 0) <= 0:
        out["blocked_reasons"].append("training_stage_timesteps_missing")

    shadow_path = _resolve_learning_fields_shadow_path(manifest=manifest, manifest_path=mp)
    shadow_payload = _load_json_dict(shadow_path)
    if isinstance(shadow_payload, dict):
        out["shadow_artifact_found"] = True
        by_symbol = shadow_payload.get("symbols") if isinstance(shadow_payload.get("symbols"), dict) else {}
        sym = _try_str_or_none(symbol)
        row = by_symbol.get(sym) if isinstance(by_symbol, dict) and sym else None
        if isinstance(row, dict):
            out["shadow_symbol_found"] = True
            out["shadow_action_name"] = str(row.get("action_name") or "") or None
            out["shadow_observation_builder_id"] = _try_str_or_none(row.get("observation_builder_id"))
            if not out.get("observation_schema_version"):
                out["observation_schema_version"] = _try_str_or_none(row.get("observation_schema_version"))
            if not out.get("feature_set_id"):
                out["feature_set_id"] = _try_str_or_none(row.get("feature_set_id"))
        else:
            out["blocked_reasons"].append("shadow_symbol_not_found")
    else:
        out["blocked_reasons"].append("shadow_artifact_not_found")

    out["blocked_reasons"] = list(dict.fromkeys([str(x) for x in (out.get("blocked_reasons") or []) if str(x)]))
    out["ready_for_learned_fields"] = not bool(out["blocked_reasons"])
    cache[key] = dict(out)
    return dict(out)


def _build_trader_signals_from_stock_selection_snapshot(
    snapshot: dict[str, Any],
    *,
    trader_type: str,
    as_of_date: str,
    cfg: TradingPlanGenerationConfig,
    data_manager: Any | None,
    history_cache: dict[str, Any],
    plan_inputs: dict[str, Any] | None = None,
    account_config: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Phase B3-2: derive per-trader signals from local OHLCV (with observable fallback)."""
    import zservices.trading.trading_plan_generation_service as svc

    _extract_candidate_symbols_from_stock_selection_snapshot = getattr(
        svc,
        "_extract_candidate_symbols_from_stock_selection_snapshot",
    )
    _extract_scores_from_stock_selection_snapshot = getattr(svc, "_extract_scores_from_stock_selection_snapshot")
    _select_eval_candidates = getattr(svc, "_select_eval_candidates")
    _try_load_local_ohlcv = getattr(svc, "_try_load_local_ohlcv")
    _date_minus_days = getattr(svc, "_date_minus_days")

    def _load_owned_symbol_positions() -> dict[str, dict[str, Any]]:
        if not isinstance(account_config, dict):
            return {}
        seat_ledger_meta = account_config.get("seat_ledger") if isinstance(account_config.get("seat_ledger"), dict) else {}
        seat_ledger_path = str(seat_ledger_meta.get("path") or "").strip()
        if not seat_ledger_path:
            return {}
        payload = _load_json_dict(Path(seat_ledger_path))
        seats = payload.get("seats") if isinstance(payload, dict) and isinstance(payload.get("seats"), dict) else {}
        seat_row = seats.get(str(trader_type)) if isinstance(seats.get(str(trader_type)), dict) else {}
        positions = seat_row.get("positions") if isinstance(seat_row.get("positions"), dict) else {}
        out: dict[str, dict[str, Any]] = {}
        for symbol, row in positions.items():
            if not isinstance(row, dict):
                continue
            out[str(symbol)] = {
                "symbol": str(symbol),
                "owner_trader": str(row.get("owner_trader") or trader_type),
                "seat_id": str(trader_type),
                "shares_total": float(_try_float_or_none(row.get("shares_total")) or 0.0),
                "sellable_shares": float(_try_float_or_none(row.get("sellable_shares")) or 0.0),
                "locked_shares_today": float(_try_float_or_none(row.get("locked_shares_today")) or 0.0),
                "avg_cost": float(_try_float_or_none(row.get("avg_cost")) or 0.0),
                "purchase_lots": (
                    list(row.get("purchase_lots"))
                    if isinstance(row.get("purchase_lots"), list)
                    else []
                ),
                "has_position": bool(float(_try_float_or_none(row.get("shares_total")) or 0.0) > 0.0),
            }
        return out

    def _zero_learned_fields_summary() -> dict[str, Any]:
        return {
            "hook_present": False,
            "learning_fields_emitted_symbol_count": 0,
            "local_intended_target_position_before_position_sizing_count": 0,
            "local_urgency_before_rebalance_scheduler_count": 0,
            "training_reference_count": 0,
            "training_evidence_ready_count": 0,
            "shadow_symbol_count": 0,
            "optimization_lane_counts": {},
            "optimization_pack_id_counts": {},
            "compare_baseline_run_id_counts": {},
            "optimization_summary_line_counts": {},
            "registry_write_gate_reason_counts": {},
            "registry_write_gate_summary_line_counts": {},
            "registry_write_gate_blocked_count": 0,
            "registry_write_gate_allowed_count": 0,
            "dominant_registry_write_gate_reason": None,
            "dominant_registry_write_gate_summary_line": None,
            "dominant_optimization_lane": None,
            "dominant_optimization_pack_id": None,
            "dominant_compare_baseline_run_id": None,
            "dominant_optimization_summary_line": None,
            "technical_feature_snapshot_count": 0,
            "sector_feature_snapshot_count": 0,
            "sector_feature_snapshot_missing_count": 0,
            "d1_sector_moneyflow_snapshot_count": 0,
            "d1_sector_moneyflow_snapshot_missing_count": 0,
            "d1_cyq_feature_snapshot_count": 0,
            "d1_cyq_feature_snapshot_missing_count": 0,
            "d1_observation_context_ready_count": 0,
            "d1_preflight_success_count": 0,
            "d1_preflight_blocked_count": 0,
            "d1_preflight_reason_counts": {},
        }

    shadow_rl_serving_summary: dict[str, Any] | None = None

    def _attach_shadow_rl_serving_summary(diag: dict[str, Any]) -> dict[str, Any]:
        if isinstance(shadow_rl_serving_summary, dict) and shadow_rl_serving_summary:
            out_diag = dict(diag or {})
            out_diag["rl_serving_shadow"] = dict(shadow_rl_serving_summary)
            return out_diag
        return diag

    symbols = _extract_candidate_symbols_from_stock_selection_snapshot(snapshot, trader_type=trader_type)
    scores = _extract_scores_from_stock_selection_snapshot(snapshot, trader_type=trader_type)

    try:
        by_trader = snapshot.get("stock_selection_by_trader") or {}
        payload = by_trader.get(str(trader_type)) if isinstance(by_trader, dict) else None
        if isinstance(payload, dict):
            sc = payload.get("scores")
            if isinstance(sc, list) and sc and isinstance(sc[0], dict) and not scores:
                return {}, {
                    "reason": "snapshot_scores_schema_legacy_unmigrated",
                    "candidate_count": int(len(symbols)),
                    "migration_tool": "tools/migrate_stock_selection_snapshots_to_v2.py",
                    "learned_fields_summary": _zero_learned_fields_summary(),
                }
    except (AttributeError, TypeError, ValueError):
        pass

    default_plan_payload = plan_inputs.get("default") if isinstance(plan_inputs, dict) and isinstance(plan_inputs.get("default"), dict) else {}
    portfolio_context = default_plan_payload.get("portfolio_context") if isinstance(default_plan_payload.get("portfolio_context"), dict) else {}
    research_experiment_flags = (
        default_plan_payload.get("research_experiment_flags")
        if isinstance(default_plan_payload.get("research_experiment_flags"), dict)
        else {}
    )
    owned_symbol_positions = _load_owned_symbol_positions()
    effective_scores, effective_score_diag = _build_effective_selection_scores(
        symbols=list(symbols),
        scores_by_symbol=dict(scores or {}),
    )

    scored_symbols: list[str] = []
    for sym in symbols:
        try:
            if float(effective_scores.get(sym, 0.0) or 0.0) > 0.0:
                scored_symbols.append(str(sym))
        except (TypeError, ValueError, OverflowError):
            continue
    held_eval_syms = [str(sym) for sym, row in owned_symbol_positions.items() if isinstance(row, dict) and bool(row.get("has_position"))]
    if not scored_symbols and not held_eval_syms:
        return {}, {
            "reason": "no_effective_candidate_scores",
            "candidate_count": int(len(symbols)),
            "selection_score_normalization": dict(effective_score_diag),
            "learned_fields_summary": _zero_learned_fields_summary(),
        }

    eval_syms = _select_eval_candidates(scored_symbols, effective_scores, cap=int(cfg.max_candidate_eval_per_trader))
    eval_syms = list(dict.fromkeys(list(eval_syms) + list(held_eval_syms)))
    if not eval_syms:
        return {}, {"reason": "no_eval_candidates", "candidate_count": int(len(symbols)), "learned_fields_summary": _zero_learned_fields_summary()}

    start_date = _date_minus_days(as_of_date, days=int(cfg.candidate_ohlcv_lookback_days))
    if data_manager is None:
        return {}, {
            "reason": "rl_serving_error",
            "fallback_blocked": True,
            "decision_source": "rl_error",
            "error": "data_manager_missing",
            "rl_serving_summary": {"status": "error", "error": "data_manager_missing"},
            "learned_fields_summary": _zero_learned_fields_summary(),
        }

    rl_symbol_to_df: dict[str, Any] = {}
    for sym in eval_syms:
        df = history_cache.get(sym)
        if df is None:
            df = _try_load_local_ohlcv(
                data_manager=data_manager,
                symbol=str(sym),
                start_date=start_date,
                end_date=str(as_of_date),
            )
            history_cache[sym] = df
        if df is None or getattr(df, "empty", True):
            continue
        rl_symbol_to_df[str(sym)] = df

    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving import (
        try_build_trader_signals_from_rl_serving,
    )

    rl_signals, rl_diag = try_build_trader_signals_from_rl_serving(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        cfg=cfg,
        ranked_symbols=list(eval_syms),
        selection_scores_raw=dict(scores or {}),
        effective_scores=dict(effective_scores or {}),
        symbol_to_df=dict(rl_symbol_to_df),
        portfolio_context=(dict(portfolio_context) if isinstance(portfolio_context, dict) else None),
        owned_symbol_positions=dict(owned_symbol_positions or {}),
        research_experiment_flags=(
            dict(research_experiment_flags) if isinstance(research_experiment_flags, dict) else None
        ),
    )
    return rl_signals, rl_diag
