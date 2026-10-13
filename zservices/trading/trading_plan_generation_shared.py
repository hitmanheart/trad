"""
文件路径：zservices/trading/trading_plan_generation_shared.py
文件名：trading_plan_generation_shared.py
文件职责：承载 TradingPlan 生成主 facade 与实现子模块共享的低层纯 helper，避免子模块回头依赖主 facade。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Protocol, SupportsFloat, SupportsIndex, cast

from config import unified_config_v2 as unified_config
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
)
from zservices.trading.trading_plan_generation_runtime import (
    RuntimeDependencyCallable,
    TeamDecisionCoordinatorFactory,
    TradingPlanGenerationConfigFactory,
)

FORMAL_DEFAULT_PLAN_FILE = "trading_plan_default.json"
JsonDict = dict[str, object]
SignalsBySymbol = dict[str, JsonDict]
AttachContractValidation = Callable[[JsonDict], object]

# 当前正式语义：只保留 baseline -> final 两层。
FORMAL_FINAL_PLAN_FILE = "trading_plan_final.json"
FORMAL_BASELINE_PLAN_FILE = "trading_plan_baseline.json"
FORMAL_TEAM_PLAN_FILE = FORMAL_FINAL_PLAN_FILE
FORMAL_GOVERNED_FINAL_PLAN_FILE = "trading_plan_governed_final.json"
FORMAL_GOVERNED_TEAM_PLAN_FILE = FORMAL_GOVERNED_FINAL_PLAN_FILE


class _CostModelConfigLike(Protocol):
    @property
    def commission(self) -> float | None: ...

    @property
    def slippage(self) -> float | None: ...

    @property
    def cost_model_id(self) -> str | None: ...


class _TradingPlanResultConfigLike(Protocol):
    @property
    def total_value_default(self) -> float: ...


class _GenerationRuntimeLike(Protocol):
    config_cls: TradingPlanGenerationConfigFactory
    coordinator_cls: TeamDecisionCoordinatorFactory
    apply_inverse_vol_governance: RuntimeDependencyCallable
    apply_position_sizing: RuntimeDependencyCallable
    build_executable_orders: RuntimeDependencyCallable
    build_executable_orders_summary: RuntimeDependencyCallable
    build_portfolio_snapshot: RuntimeDependencyCallable
    build_trade_gate_fact: RuntimeDependencyCallable
    build_trader_evidence_snapshot: RuntimeDependencyCallable
    build_trader_signals_from_stock_selection_snapshot: RuntimeDependencyCallable
    compute_auto_exclusions_for_snapshot: RuntimeDependencyCallable
    compute_effective_generation_config_for_day: RuntimeDependencyCallable
    compute_local_ohlcv_freshness: RuntimeDependencyCallable
    compute_local_volatility_evidence: RuntimeDependencyCallable
    derive_market_env_trader_suggestions_from_evidence: RuntimeDependencyCallable
    extract_candidate_symbols_from_stock_selection_snapshot: RuntimeDependencyCallable
    get_unified_data_manager: RuntimeDependencyCallable
    merge_cap_factor: RuntimeDependencyCallable
    suggest_cap_factor_from_market_env_evidence: RuntimeDependencyCallable
    try_build_trading_plan_generation_config_from_ssot: RuntimeDependencyCallable
    try_get_market_env_evidence: RuntimeDependencyCallable
    try_load_local_ohlcv: RuntimeDependencyCallable
    try_load_paper_active_trading_policy_override: RuntimeDependencyCallable


def dict_or_empty(value: object) -> JsonDict:
    return cast(JsonDict, value) if isinstance(value, dict) else {}


def list_or_empty(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def json_dict_or_none(value: object) -> JsonDict | None:
    return dict(value) if isinstance(value, dict) else None


def signals_by_symbol(value: object) -> SignalsBySymbol:
    if not isinstance(value, dict):
        return {}
    return {
        str(symbol): dict(row)
        for symbol, row in value.items()
        if isinstance(row, dict)
    }


def string_list(value: object) -> list[str]:
    return [str(item) for item in list_or_empty(value) if str(item)]


def json_rows(value: object) -> list[JsonDict]:
    return [dict(item) for item in list_or_empty(value) if isinstance(item, dict)]


def orders_result(value: object) -> tuple[list[JsonDict], JsonDict]:
    return cast(tuple[list[JsonDict], JsonDict], value)


def trading_plan_from_result(value: object) -> JsonDict:
    return dict_or_empty(dict_or_empty(value).get("trading_plan"))


def exec_diag_from_result(value: object) -> JsonDict:
    return dict_or_empty(dict_or_empty(value).get("exec_diag"))


def safe_int(value: object, default: int = 0) -> int:
    if value is None or not isinstance(value, (str, int, float)):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def try_float_or_none(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
        return None
    except (TypeError, ValueError, OverflowError):
        return None


def clamp01_or_none(value: object) -> float | None:
    v = try_float_or_none(value)
    if v is None:
        return None
    return float(max(0.0, min(1.0, v)))


def select_dominant_counter_key(bucket: Mapping[str, object] | None) -> str | None:
    raw = bucket if isinstance(bucket, Mapping) else {}
    if not raw:
        return None
    ordered = sorted(
        [(str(k), safe_int(v, 0)) for k, v in raw.items() if str(k).strip() and safe_int(v, 0) > 0],
        key=lambda kv: (-int(kv[1]), str(kv[0])),
    )
    return ordered[0][0] if ordered else None


def summarize_bucket_action_usage(bucket_usage: Mapping[str, object] | None) -> JsonDict:
    """Summarize action bucket usage as facts-only training evidence."""
    raw = bucket_usage if isinstance(bucket_usage, dict) else {}
    configured_bucket_count = int(raw.get("configured_bucket_count") or 0)
    distinct_bucket_count = int(raw.get("distinct_bucket_count") or 0)
    edge_bucket_rate = clamp01_or_none(raw.get("edge_bucket_rate"))
    non_edge_bucket_rate = clamp01_or_none(raw.get("non_edge_bucket_rate"))
    avg_target_bucket_id = try_float_or_none(raw.get("avg_target_bucket_id"))
    avg_target_position_ratio = clamp01_or_none(raw.get("avg_target_position_ratio"))
    bucket_saturation_suspected = bool(raw.get("bucket_saturation_suspected"))
    counts = raw.get("bucket_action_counts") if isinstance(raw.get("bucket_action_counts"), dict) else {}
    dominant_bucket = select_dominant_counter_key(counts if isinstance(counts, dict) else {})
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


def try_str_or_none(value: object) -> str | None:
    try:
        text = str(value or "").strip()
    except (TypeError, ValueError):
        return None
    return text if text else None


def normalize_bucket_values(raw: object) -> list[float]:
    values = raw if isinstance(raw, (list, tuple)) else []
    out: list[float] = []
    for item in values:
        try:
            out.append(float(item))
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def summarize_bucket_contract(
    *,
    meta: Mapping[str, object],
    bucket_usage: Mapping[str, object] | None,
) -> JsonDict:
    raw = meta if isinstance(meta, Mapping) else {}
    usage = bucket_usage if isinstance(bucket_usage, Mapping) else {}
    bucket_values = normalize_bucket_values(raw.get("seat_target_position_buckets_effective"))
    if not bucket_values:
        bucket_values = normalize_bucket_values(usage.get("configured_target_position_buckets"))
    bucket_count = safe_int(raw.get("seat_target_bucket_count_effective"), 0)
    if bucket_count <= 0:
        bucket_count = int(len(bucket_values) or safe_int(usage.get("configured_bucket_count"), 0))
    bucket_label = try_str_or_none(raw.get("bucket_experiment_label"))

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


def summarize_action_space_identity(
    *,
    meta: Mapping[str, object],
    action_diagnostics: Mapping[str, object] | None,
) -> JsonDict:
    raw_meta = meta if isinstance(meta, Mapping) else {}
    raw_diag = action_diagnostics if isinstance(action_diagnostics, Mapping) else {}
    summary = dict_or_empty(raw_diag.get("action_space_summary"))

    family = try_str_or_none(raw_meta.get("action_space_family")) or try_str_or_none(summary.get("family"))
    version = try_str_or_none(raw_meta.get("action_space_version")) or try_str_or_none(summary.get("version"))
    projection_mode = try_str_or_none(raw_meta.get("action_space_projection_mode")) or try_str_or_none(
        summary.get("projection_mode")
    )
    summary_line = try_str_or_none(summary.get("summary_line"))
    if not summary_line and family and version and projection_mode:
        summary_line = f"动作空间={family}({version})｜投影={projection_mode}"
    return {
        "action_space_family": family,
        "action_space_version": version,
        "action_space_projection_mode": projection_mode,
        "action_space_summary_found": bool(summary_line),
        "action_space_summary_line": summary_line,
    }


def summarize_registry_write_gate(
    *,
    meta: Mapping[str, object],
    metrics: Mapping[str, object],
) -> JsonDict:
    raw_meta = meta if isinstance(meta, Mapping) else {}
    raw_metrics = metrics if isinstance(metrics, Mapping) else {}
    gate = dict_or_empty(raw_meta.get("registry_write_gate"))
    compare = dict_or_empty(raw_metrics.get("compare"))
    promotion_decision = dict_or_empty(compare.get("promotion_decision"))
    compare_summary = dict_or_empty(raw_meta.get("compare_summary"))
    gate_found = bool(gate)
    allowed = gate.get("allowed") if gate_found else None
    status = try_str_or_none(gate.get("status")) if gate_found else None
    reason = try_str_or_none(gate.get("reason")) or try_str_or_none(promotion_decision.get("reason"))
    compare_status = (
        try_str_or_none(gate.get("compare_summary_status"))
        or try_str_or_none(compare_summary.get("status"))
    )
    summary_line = None
    if gate_found:
        if bool(allowed):
            summary_line = f"正式上岗门禁=放行｜compare_summary={compare_status or 'ready'}"
        elif str(reason or "") == "compare_summary_not_ready":
            summary_line = f"正式上岗门禁=阻断｜原因=训练对比摘要未就绪｜compare_summary={compare_status or 'unknown'}"
        elif str(reason or "") == "compare_baseline_as_of_date_missing":
            current_as_of_date = try_str_or_none(gate.get("current_as_of_date"))
            summary_line = (
                "正式上岗门禁=阻断｜原因=冠军对照窗口日期缺失"
                f"｜current={current_as_of_date or 'unknown'}"
            )
        elif str(reason or "") == "compare_baseline_as_of_date_mismatch":
            baseline_as_of_date = try_str_or_none(gate.get("compare_baseline_as_of_date"))
            current_as_of_date = try_str_or_none(gate.get("current_as_of_date"))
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


def summarize_risk_response_diagnostics(risk_response: Mapping[str, object] | None) -> JsonDict:
    raw = risk_response if isinstance(risk_response, Mapping) else {}
    by_signal = dict_or_empty(raw.get("by_signal"))

    def _node(signal: str) -> JsonDict:
        item = dict_or_empty(by_signal.get(signal))
        return {
            "seen_count": safe_int(item.get("seen_count_total"), 0),
            "de_risk_rate": clamp01_or_none(item.get("de_risk_rate")),
            "adding_risk_rate": clamp01_or_none(item.get("adding_risk_rate")),
            "avg_de_risk_ratio": clamp01_or_none(item.get("avg_de_risk_ratio")),
        }

    stop_loss = _node("stop_loss")
    take_profit = _node("take_profit")
    rows: list[str] = []
    for label, item in (("止损", stop_loss), ("止盈", take_profit)):
        seen = safe_int(item.get("seen_count"), 0)
        if seen <= 0:
            continue
        bits = [f"{label}响应={seen}次"]
        de_risk_rate = try_float_or_none(item.get("de_risk_rate"))
        adding_risk_rate = try_float_or_none(item.get("adding_risk_rate"))
        avg_de_risk_ratio = try_float_or_none(item.get("avg_de_risk_ratio"))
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
        "risk_stop_loss_seen_count": safe_int(stop_loss.get("seen_count"), 0),
        "risk_stop_loss_de_risk_rate": stop_loss.get("de_risk_rate"),
        "risk_stop_loss_adding_risk_rate": stop_loss.get("adding_risk_rate"),
        "risk_stop_loss_avg_de_risk_ratio": stop_loss.get("avg_de_risk_ratio"),
        "risk_take_profit_seen_count": safe_int(take_profit.get("seen_count"), 0),
        "risk_take_profit_de_risk_rate": take_profit.get("de_risk_rate"),
        "risk_take_profit_adding_risk_rate": take_profit.get("adding_risk_rate"),
        "risk_take_profit_avg_de_risk_ratio": take_profit.get("avg_de_risk_ratio"),
    }


def summarize_buy_execution_diagnostics(buy_execution: Mapping[str, object] | None) -> JsonDict:
    raw = buy_execution if isinstance(buy_execution, Mapping) else {}
    request_count_mean = try_float_or_none(raw.get("buy_request_count_mean"))
    trade_count_mean = try_float_or_none(raw.get("buy_trade_count_mean"))
    partial_fill_count_mean = try_float_or_none(raw.get("buy_partial_fill_count_mean"))
    fill_ratio_total_mean = clamp01_or_none(raw.get("buy_fill_ratio_total_mean"))
    reallocation_fill_count_mean = try_float_or_none(raw.get("buy_reallocation_fill_count_mean"))
    reallocated_value_total_mean = try_float_or_none(raw.get("buy_reallocated_value_total_mean"))
    buy_execution_observed = bool((request_count_mean or 0.0) > 0.0)
    buy_reallocation_observed = bool(
        (reallocation_fill_count_mean or 0.0) > 0.0
        and (reallocated_value_total_mean or 0.0) > 0.0
    )

    summary_line = None
    if buy_execution_observed:
        bits: list[str] = []
        if fill_ratio_total_mean is not None:
            bits.append(f"买入金额满足比例(上限100%)={float(fill_ratio_total_mean) * 100.0:.1f}%")
        if trade_count_mean is not None and request_count_mean is not None and request_count_mean > 0.0:
            bits.append(f"分配内成交请求={float(trade_count_mean):.1f}/{float(request_count_mean):.1f}")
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


def summarize_cash_reserve_diagnostics(cash_reserve: Mapping[str, object] | None) -> JsonDict:
    raw = cash_reserve if isinstance(cash_reserve, Mapping) else {}
    cash_reserve_step_count_mean = try_float_or_none(raw.get("cash_reserve_step_count_mean"))
    cash_reserve_pressured_step_count_mean = try_float_or_none(raw.get("cash_reserve_pressured_step_count_mean"))
    cash_reserve_ratio_mean = clamp01_or_none(raw.get("cash_reserve_ratio_mean"))
    reserved_cash_target_mean = try_float_or_none(raw.get("reserved_cash_target_mean"))
    deployable_cash_target_hint_mean = try_float_or_none(raw.get("deployable_cash_target_hint_mean"))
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


def summarize_sell_execution_diagnostics(sell_execution: Mapping[str, object] | None) -> JsonDict:
    raw = sell_execution if isinstance(sell_execution, Mapping) else {}
    sell_trade_count_mean = try_float_or_none(raw.get("sell_trade_count_mean"))
    sell_stop_loss_count_mean = try_float_or_none(raw.get("sell_stop_loss_count_mean"))
    sell_take_profit_count_mean = try_float_or_none(raw.get("sell_take_profit_count_mean"))
    sell_rebalance_count_mean = try_float_or_none(raw.get("sell_rebalance_count_mean"))
    sell_realized_pnl_ratio_mean = try_float_or_none(raw.get("sell_realized_pnl_ratio_mean"))
    sell_stop_loss_realized_pnl_ratio_mean = try_float_or_none(raw.get("sell_stop_loss_realized_pnl_ratio_mean"))
    sell_take_profit_realized_pnl_ratio_mean = try_float_or_none(raw.get("sell_take_profit_realized_pnl_ratio_mean"))
    sell_rebalance_realized_pnl_ratio_mean = try_float_or_none(raw.get("sell_rebalance_realized_pnl_ratio_mean"))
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


@dataclass(frozen=True)
class GenerationRuntimeHelpers:
    config_cls: TradingPlanGenerationConfigFactory
    coordinator_cls: TeamDecisionCoordinatorFactory
    apply_inverse_vol_governance_to_signals: RuntimeDependencyCallable
    apply_position_sizing_to_signals: RuntimeDependencyCallable
    attach_contract_validation: AttachContractValidation
    attach_snapshot_universe_exclusions_to_plan_diagnostics: RuntimeDependencyCallable
    build_executable_orders_from_signals: RuntimeDependencyCallable
    build_executable_orders_summary: RuntimeDependencyCallable
    build_plan_summary: RuntimeDependencyCallable
    build_portfolio_snapshot: RuntimeDependencyCallable
    build_signals_summary: RuntimeDependencyCallable
    build_trade_gate_fact: RuntimeDependencyCallable
    build_trader_evidence_snapshot: RuntimeDependencyCallable
    build_trader_signals_from_stock_selection_snapshot: RuntimeDependencyCallable
    compute_auto_exclusions_for_snapshot: RuntimeDependencyCallable
    compute_effective_generation_config_for_day: RuntimeDependencyCallable
    compute_local_ohlcv_freshness: RuntimeDependencyCallable
    compute_local_volatility_evidence: RuntimeDependencyCallable
    date_minus_days: RuntimeDependencyCallable
    dedup_keep_order: Callable[[list[str]], list[str]]
    derive_market_env_trader_suggestions_from_evidence: RuntimeDependencyCallable
    ensure_dir: RuntimeDependencyCallable
    extract_candidate_symbols_from_stock_selection_snapshot: RuntimeDependencyCallable
    extract_excluded_symbols_from_plan_inputs_payload: RuntimeDependencyCallable
    extract_stock_selection_snapshot_path: RuntimeDependencyCallable
    filter_stock_selection_snapshot_excluding_symbols: RuntimeDependencyCallable
    get_unified_data_manager: RuntimeDependencyCallable
    governed_plan_path_for: RuntimeDependencyCallable
    held_add_experiment_plan_path_for: RuntimeDependencyCallable
    merge_cap_factor: RuntimeDependencyCallable
    plan_path_for: RuntimeDependencyCallable
    suggest_cap_factor_from_market_env_evidence: RuntimeDependencyCallable
    to_jsonable: Callable[[object], object]
    try_build_trading_plan_generation_config_from_ssot: RuntimeDependencyCallable
    try_get_market_env_evidence: RuntimeDependencyCallable
    try_load_json: RuntimeDependencyCallable
    try_load_local_ohlcv: RuntimeDependencyCallable
    try_load_paper_active_trading_policy_override: RuntimeDependencyCallable


def trading_plan_generation_service_module(name: str) -> ModuleType:
    return import_module(f"zservices.trading.trading_plan_generation_service_modules.{name}")


def plan_inputs_module() -> ModuleType:
    return trading_plan_generation_service_module("trading_plan_generation_service_generate_plan_inputs")


def plan_inputs_helper(name: str) -> RuntimeDependencyCallable:
    helper = getattr(plan_inputs_module(), str(name))
    return cast(RuntimeDependencyCallable, helper)


def effective_limits_module() -> ModuleType:
    return trading_plan_generation_service_module("trading_plan_generation_service_effective_limits")


def market_env_module() -> ModuleType:
    return trading_plan_generation_service_module("trading_plan_generation_service_market_env")


def position_sizing_module() -> ModuleType:
    return trading_plan_generation_service_module("trading_plan_generation_service_position_sizing")


def resolve_cost_model(cfg: _CostModelConfigLike) -> tuple[float, float, str]:
    """
    Resolve (commission, slippage) with SSOT fallback.

    SSOT: config.unified_config_v2.get_backtest_config().{commission, slippage}
    """
    commission_override = cfg.commission
    slippage_override = cfg.slippage
    if commission_override is not None and slippage_override is not None:
        return (
            float(commission_override),
            float(slippage_override),
            "explicit(trading_plan_generation_config)",
        )

    bt = unified_config.get_backtest_config()
    commission = (
        float(bt.commission)
        if commission_override is None
        else float(commission_override)
    )
    slippage = (
        float(bt.slippage)
        if slippage_override is None
        else float(slippage_override)
    )
    return commission, slippage, "ssot(config.backtest)"


def build_cost_model_snapshot(cfg: _CostModelConfigLike) -> JsonDict:
    """Return a JSON-able snapshot for plan_metadata.cost_model."""
    commission, slippage, source = resolve_cost_model(cfg)
    return {
        "model_id": str(getattr(cfg, "cost_model_id", "") or "cn_a_stock_v0"),
        "commission": float(commission),
        "slippage": float(slippage),
        "transaction_cost_rate": float(commission) + float(slippage),
        "source": str(source),
    }


def get_runtime_trading_plan_generation_config(
    key_path: str,
    default: object,
    cfg: object | None = None,
) -> object:
    # Explicit invocation overrides stay verification-friendly and do not persist SSOT.
    kp = str(key_path or "").strip()
    if kp == "position_sizing.mode_requested":
        v = getattr(cfg, "position_sizing_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "position_sizing.apply_mode_requested":
        v = getattr(cfg, "position_sizing_apply_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "position_sizing.calibration_path":
        v = getattr(cfg, "position_sizing_calibration_path_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "position_sizing.posterior_path":
        v = getattr(cfg, "position_sizing_posterior_path_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "rebalance_scheduler.mode_requested":
        v = getattr(cfg, "rebalance_scheduler_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "rebalance_scheduler.apply_mode_requested":
        v = getattr(cfg, "rebalance_scheduler_apply_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "rebalance_scheduler.max_trade_fraction_per_day":
        v = getattr(cfg, "rebalance_scheduler_max_trade_fraction_per_day_override", None)
        if v is not None:
            return float(v)
    if kp == "exit_policy.apply_mode_requested":
        v = getattr(cfg, "exit_policy_apply_mode_requested_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    if kp == "exit_policy.horizon_days":
        v = getattr(cfg, "exit_policy_horizon_days_override", None)
        if v is not None:
            return int(v)
    if kp == "exit_policy.require_ack":
        v = getattr(cfg, "exit_policy_require_ack_override", None)
        if v is not None:
            return bool(v)
    if kp == "exit_policy.calibration_path":
        v = getattr(cfg, "exit_policy_calibration_path_override", None)
        if v is not None and str(v).strip() != "":
            return str(v).strip()

    from config.unified_config_v2 import get_config_value

    v = get_config_value(key_path, None)
    if v is not None:
        return v
    return get_config_value(f"trading_plan_generation.{key_path}", default)


def safe_float(value: object, default: float = 0.0) -> float:
    if value is None or not isinstance(value, (str, int, float)):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def positive_min(*values: object) -> float:
    parsed = [safe_float(v, 0.0) for v in values if safe_float(v, 0.0) > 0.0]
    return float(min(parsed)) if parsed else 0.0


def snapshot_positions_symbol_count(snapshot: Mapping[str, object] | None) -> int | None:
    if not isinstance(snapshot, Mapping):
        return None
    positions = snapshot.get("positions")
    if isinstance(positions, dict):
        count = 0
        for value in positions.values():
            numeric = safe_float(value, float("nan"))
            if numeric == numeric:
                if numeric > 0.0:
                    count += 1
            else:
                count += 1
        return int(count)
    explicit = snapshot.get("positions_symbol_count")
    if explicit is None:
        return None
    if not isinstance(explicit, (str, int, float)):
        return None
    try:
        return int(explicit)
    except (TypeError, ValueError, OverflowError):
        return None


def extract_cost_price_by_symbol_from_account_config(
    account_config: Mapping[str, object] | None,
) -> dict[str, float]:
    out: dict[str, float] = {}
    if not isinstance(account_config, Mapping):
        return out
    positions = account_config.get("positions")
    if not isinstance(positions, dict):
        return out
    for symbol, row in positions.items():
        if not symbol or not isinstance(row, dict) or "cost_price" not in row:
            continue
        try:
            cost_price = float(row.get("cost_price") or 0.0)
        except (TypeError, ValueError, OverflowError):
            cost_price = 0.0
        if cost_price > 0.0:
            out[str(symbol)] = float(cost_price)
    return out


def load_recent_account_recovery_evidence(
    *,
    as_of_date: str,
    account_config: Mapping[str, object] | None,
    base_risk_hard_limits: Mapping[str, object] | None,
    lookback_days: int = 5,
    max_calendar_gap_days: int = 10,
) -> JsonDict:
    configured_history_dir = str(
        dict_or_empty(account_config).get("account_recovery_evidence_history_dir") or ""
    ).strip()
    history_dir = (
        Path(configured_history_dir)
        if configured_history_dir
        else Path("runtime_data") / "accounting" / "account_snapshot_history"
    )
    try:
        cutoff_date = datetime.fromisoformat(str(as_of_date)).date() - timedelta(days=max(1, int(max_calendar_gap_days)))
    except (TypeError, ValueError, OverflowError):
        cutoff_date = None
    rows: list[JsonDict] = []
    if history_dir.exists():
        history_files = sorted(history_dir.glob("*_account_snapshot.json"))
        for path in history_files:
            date_part = path.name.replace("_account_snapshot.json", "")
            if not date_part or date_part > str(as_of_date):
                continue
            if cutoff_date is not None:
                try:
                    if datetime.fromisoformat(str(date_part)).date() < cutoff_date:
                        continue
                except ValueError:
                    continue
            snap = try_read_json_dict(path)
            if not isinstance(snap, dict):
                continue
            current_value = safe_float(snap.get("current_portfolio_value"), 0.0)
            if current_value <= 0.0:
                continue
            rows.append(
                {
                    "as_of_date": str(date_part),
                    "current_portfolio_value": float(current_value),
                    "source": str(path).replace("\\", "/"),
                    "positions_symbol_count": snapshot_positions_symbol_count(snap),
                }
            )
    current_inputs = dict_or_empty(dict_or_empty(account_config).get("risk_inputs"))
    current_value = safe_float(current_inputs.get("current_portfolio_value"), 0.0)
    if current_value > 0.0:
        existing_same_day = next((row for row in rows if str(row.get("as_of_date") or "") == str(as_of_date)), None)
        explicit_positions_symbol_count = current_inputs.get("positions_symbol_count")
        existing_positions_symbol_count = (
            existing_same_day.get("positions_symbol_count") if isinstance(existing_same_day, dict) else None
        )
        explicit_positions_symbol_count_int = (
            safe_int(explicit_positions_symbol_count, -1)
            if explicit_positions_symbol_count is not None
            else None
        )
        current_positions_symbol_count = (
            explicit_positions_symbol_count_int
            if explicit_positions_symbol_count_int is not None and explicit_positions_symbol_count_int >= 0
            else existing_positions_symbol_count
        )
        rows = [row for row in rows if str(row.get("as_of_date") or "") != str(as_of_date)]
        rows.append(
            {
                "as_of_date": str(as_of_date),
                "current_portfolio_value": float(current_value),
                "source": "account_config.risk_inputs",
                "positions_symbol_count": current_positions_symbol_count,
            }
        )
    rows = sorted(rows, key=lambda row: str(row.get("as_of_date") or ""))[-max(1, int(lookback_days)) :]
    if not rows:
        return {
            "status": "missing",
            "tier": "weak",
            "reason": (
                "isolated_account_snapshot_history_missing"
                if configured_history_dir
                else "account_snapshot_history_missing"
            ),
            "rows_used": 0,
            "history_dir": str(history_dir).replace("\\", "/"),
        }

    current_row = rows[-1]
    current_value = safe_float(current_row.get("current_portfolio_value"), 0.0)
    recent_low = min(
        safe_float(row.get("current_portfolio_value"), 0.0)
        for row in rows
        if safe_float(row.get("current_portfolio_value"), 0.0) > 0.0
    )
    prev_row = rows[-2] if len(rows) >= 2 else None
    prev_row_payload = dict_or_empty(prev_row)
    prev_value = safe_float(prev_row_payload.get("current_portfolio_value"), 0.0)
    rebound_from_recent_low = (
        float((current_value - recent_low) / recent_low)
        if recent_low > 0.0 and current_value >= recent_low
        else 0.0
    )
    vs_prev_change = (
        float((current_value - prev_value) / prev_value)
        if prev_value > 0.0
        else None
    )
    evidence = dict_or_empty(dict_or_empty(base_risk_hard_limits).get("evidence"))
    thresholds = dict_or_empty(evidence.get("thresholds"))
    peak_drawdown = safe_float(evidence.get("peak_drawdown"), 0.0)
    peak_drawdown_limit = safe_float(thresholds.get("max_peak_drawdown"), 0.0)
    peak_drawdown_multiple = (
        float(peak_drawdown / peak_drawdown_limit)
        if peak_drawdown_limit > 0.0
        else None
    )
    trailing_rows = list(rows)
    trailing_flat_days = 0
    all_rows_have_position_facts = True
    for row in reversed(trailing_rows):
        count = row.get("positions_symbol_count")
        if count is None:
            all_rows_have_position_facts = False
            break
        if safe_int(count, -1) != 0:
            break
        trailing_flat_days += 1
    empty_account_probe_ready = bool(
        all_rows_have_position_facts and trailing_flat_days >= min(3, len(trailing_rows))
    )

    tier = "weak"
    reason = "rebound_not_confirmed"
    if len(rows) < 2:
        tier = "weak"
        reason = "insufficient_history"
    elif peak_drawdown_limit > 0.0 and peak_drawdown > peak_drawdown_limit * 2.5:
        tier = "weak"
        reason = "peak_drawdown_extremely_deep"
    elif rebound_from_recent_low >= 0.03 and (vs_prev_change is None or vs_prev_change >= -0.002):
        tier = "strong"
        reason = "account_rebounded_from_recent_low"
    elif rebound_from_recent_low >= 0.01 and (vs_prev_change is None or vs_prev_change >= -0.01):
        tier = "healing"
        reason = "account_stopped_making_new_lows"
    elif empty_account_probe_ready and peak_drawdown_limit > 0.0 and peak_drawdown >= peak_drawdown_limit:
        tier = "healing"
        reason = "account_flat_after_derisking_ready_for_probe"
    elif peak_drawdown_limit > 0.0 and peak_drawdown > peak_drawdown_limit * 2.0 and (
        vs_prev_change is None or vs_prev_change >= -0.002
    ):
        tier = "healing"
        reason = "deep_drawdown_but_stabilizing"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "rows_used": int(len(rows)),
        "current_portfolio_value": float(current_value),
        "recent_low_portfolio_value": float(recent_low),
        "rebound_from_recent_low": float(rebound_from_recent_low),
        "vs_prev_change": float(vs_prev_change) if vs_prev_change is not None else None,
        "latest_as_of_date": str(current_row.get("as_of_date") or ""),
        "positions_symbol_count": (
            safe_int(current_row.get("positions_symbol_count"))
            if current_row.get("positions_symbol_count") is not None
            else None
        ),
        "trailing_flat_days": int(trailing_flat_days),
        "empty_account_probe_ready": bool(empty_account_probe_ready),
        "peak_drawdown_multiple": float(peak_drawdown_multiple) if peak_drawdown_multiple is not None else None,
        "max_calendar_gap_days": int(max_calendar_gap_days),
        "sources": [str(row.get("source") or "") for row in rows],
    }


def load_sector_reentry_evidence_from_snapshot(
    *,
    snapshot: Mapping[str, object] | None,
    trader_type: str,
) -> JsonDict:
    if not isinstance(snapshot, Mapping):
        return {
            "status": "missing",
            "tier": "unknown",
            "reason": "stock_selection_snapshot_missing",
        }
    root = dict_or_empty(snapshot.get("stock_selection_by_trader"))
    trader_keys = (
        ["stable", "trend", "opportunistic", "explorer"]
        if str(trader_type or "default") == "default"
        else [str(trader_type or "").strip()]
    )
    ratios: list[dict[str, float]] = []
    for key in trader_keys:
        node = dict_or_empty(root.get(key))
        diag = dict_or_empty(node.get("diagnostics"))
        sector_features = dict_or_empty(diag.get("sector_features"))
        selection_count = safe_int(node.get("selection_count") or diag.get("candidate_count"), 0)
        if selection_count <= 0:
            continue
        ratios.append(
            {
                "coverage_ratio": float(safe_float(sector_features.get("sector_pct_nonnull"), 0.0) / float(selection_count)),
                "turnover_ratio": float(safe_float(sector_features.get("sector_turnover_nonnull"), 0.0) / float(selection_count)),
                "nonzero_ratio": float(safe_float(sector_features.get("sector_count_nonzero"), 0.0) / float(selection_count)),
            }
        )
    if not ratios:
        return {
            "status": "missing",
            "tier": "unknown",
            "reason": "sector_features_missing",
        }
    coverage_ratio = sum(item["coverage_ratio"] for item in ratios) / float(len(ratios))
    turnover_ratio = sum(item["turnover_ratio"] for item in ratios) / float(len(ratios))
    nonzero_ratio = sum(item["nonzero_ratio"] for item in ratios) / float(len(ratios))

    if coverage_ratio >= 0.85 and turnover_ratio >= 0.85 and nonzero_ratio >= 0.60:
        tier = "strong"
        reason = "sector_features_well_covered"
    elif coverage_ratio >= 0.60 and turnover_ratio >= 0.60 and nonzero_ratio >= 0.35:
        tier = "available"
        reason = "sector_features_partially_available"
    else:
        tier = "weak"
        reason = "sector_features_too_sparse"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "coverage_ratio": float(coverage_ratio),
        "turnover_ratio": float(turnover_ratio),
        "nonzero_ratio": float(nonzero_ratio),
        "traders_checked": list(trader_keys),
    }


def evaluate_market_recovery_evidence(
    *,
    market_env_evidence: Mapping[str, object] | None,
) -> JsonDict:
    from zservices.trading.market_env_behavior_gate import evaluate_market_env_behavior_gate

    evidence = dict(market_env_evidence or {}) if isinstance(market_env_evidence, Mapping) else {}
    status = str(evidence.get("status") or "").strip().lower()
    risk_level = str(evidence.get("risk_level") or "").strip().lower()
    environment = str(evidence.get("environment") or "").strip().lower()
    trend_direction = str(evidence.get("trend_direction") or "").strip().lower()
    confidence = safe_float(evidence.get("confidence"), 0.0)
    trend_strength = safe_float(evidence.get("trend_strength"), 0.0)
    behavior_gate = evaluate_market_env_behavior_gate(evidence)
    if status != "success":
        return {
            "status": "missing",
            "tier": "weak",
            "reason": "market_env_missing_or_failed",
            "risk_level": risk_level or None,
            "environment": environment or None,
            "trend_direction": trend_direction or None,
        }
    if behavior_gate.get("allowed") is False:
        return {
            "status": "success",
            "tier": "healing",
            "reason": str(behavior_gate.get("reason") or "market_env_behavior_gate_noop"),
            "risk_level": risk_level or None,
            "environment": environment or None,
            "trend_direction": trend_direction or None,
            "confidence": float(confidence),
            "trend_strength": float(trend_strength),
            "market_env_behavior_gate": dict(behavior_gate),
        }

    hard_env_risk_off = (
        environment in {"trend_down", "panic", "crash"}
        and confidence >= 0.65
        and trend_strength >= 0.03
    )
    hard_trend_risk_off = (
        trend_direction in {"down", "downward"}
        and confidence >= 0.65
        and trend_strength >= 0.10
    )
    severe_down = risk_level == "high" or hard_env_risk_off or hard_trend_risk_off
    if severe_down:
        tier = "weak"
        reason = "market_still_risk_off"
    elif environment in {"trend_down", "panic", "crash"} or trend_direction in {"down", "downward"}:
        tier = "healing"
        reason = "risk_off_signal_low_confidence"
    elif (
        risk_level == "low"
        and environment not in {"trend_down", "panic", "crash"}
        and trend_direction not in {"down", "downward"}
        and confidence >= 0.65
    ):
        tier = "strong"
        reason = "market_recovery_confirmed"
    else:
        tier = "healing"
        reason = "market_not_worsening"

    return {
        "status": "success",
        "tier": str(tier),
        "reason": str(reason),
        "risk_level": risk_level or None,
        "environment": environment or None,
        "trend_direction": trend_direction or None,
        "confidence": float(confidence),
        "trend_strength": float(trend_strength),
        "market_env_behavior_gate": dict(behavior_gate),
        "hard_risk_off_thresholds": {
            "env_confidence_floor": 0.65,
            "env_trend_strength_floor": 0.03,
            "trend_confidence_floor": 0.65,
            "trend_trend_strength_floor": 0.10,
        },
    }


def utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def is_canonical_default_team_plan(trader_type: str | None) -> bool:
    label = str(trader_type or "").strip()
    return trader_type is None or label == "default"


def resolve_governance_cap_factor(governance: Mapping[str, object] | None) -> float:
    if governance is None:
        return 1.0
    raw = governance.get("cap_factor", 1.0)
    if raw is None:
        return 1.0
    raw_effective = 1.0 if raw == 0 or raw == "" or raw is False else raw
    parsed = try_float_or_none(raw_effective)
    if parsed is None:
        return 1.0
    return float(parsed or 1.0)


def should_build_governed_plan_artifact(governance: Mapping[str, object] | None) -> bool:
    cap = resolve_governance_cap_factor(governance)
    return bool(governance is not None and cap > 0.0 and cap < 1.0)


def build_plan_metadata(
    *,
    as_of_date: str,
    trader_type: str,
    generator_id: str,
    cfg: _CostModelConfigLike,
    plan_type: str,
    generated_at: str,
    market_env_metadata: Mapping[str, object],
    stock_selection_metadata: Mapping[str, object],
    rl_runtime_metadata: Mapping[str, object],
    governed: bool = False,
    held_add_experiment: bool = False,
) -> JsonDict:
    out: JsonDict = {
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "generated_at": str(generated_at),
        "plan_type": str(plan_type),
        "generator_id": str(generator_id),
        "cost_model": build_cost_model_snapshot(cfg),
        "market_env": dict(market_env_metadata or {}),
        "stock_selection": dict(stock_selection_metadata or {}),
        "rl_runtime": dict(rl_runtime_metadata or {}),
    }
    if governed:
        out["governed"] = True
    if held_add_experiment:
        out["held_add_experiment"] = True
    return out


def load_plan_artifact_metadata(
    *,
    market_env_evidence: Mapping[str, object] | None,
    snapshot: Mapping[str, object] | None,
    snapshot_path: str,
    trader_type_label: str,
    load_market_env_plan_metadata: Callable[..., Mapping[str, object]],
    load_stock_selection_plan_metadata: Callable[..., Mapping[str, object]],
    load_rl_runtime_plan_metadata: Callable[..., Mapping[str, object]],
) -> dict[str, JsonDict]:
    return {
        "market_env_metadata": dict(
            load_market_env_plan_metadata(
                market_env_evidence=market_env_evidence,
            )
        ),
        "stock_selection_metadata": dict(
            load_stock_selection_plan_metadata(
                snapshot=dict(snapshot) if isinstance(snapshot, Mapping) else None,
                snapshot_path=str(snapshot_path or ""),
            )
        ),
        "rl_runtime_metadata": dict(
            load_rl_runtime_plan_metadata(
                trader_type=str(trader_type_label or "default")
            )
        ),
    }


def build_official_full_plan(
    *,
    as_of_date: str,
    trader_type_label: str,
    cfg: _CostModelConfigLike,
    generated_at: str,
    market_env_metadata: Mapping[str, object],
    stock_selection_metadata: Mapping[str, object],
    rl_runtime_metadata: Mapping[str, object],
    trading_plan: Mapping[str, object],
    signals_list: Sequence[Mapping[str, object]],
    plan_inputs_effective: Mapping[str, object] | None,
    plan_diagnostics: Mapping[str, object] | None,
    trade_gate: Mapping[str, object] | None,
    governance: Mapping[str, object] | None,
    build_trader_evidence_snapshot: RuntimeDependencyCallable,
    to_jsonable_func: Callable[[object], object],
    attach_contract_validation_func: AttachContractValidation,
) -> JsonDict:
    full_plan = {
        "plan_metadata": build_plan_metadata(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            generator_id="zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline",
            cfg=cfg,
            plan_type="official",
            generated_at=str(generated_at),
            market_env_metadata=market_env_metadata,
            stock_selection_metadata=stock_selection_metadata,
            rl_runtime_metadata=rl_runtime_metadata,
        ),
        "trading_plan": dict(trading_plan),
        "signals": [dict(row) for row in signals_list],
        "trader_evidence": build_trader_evidence_snapshot(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            plan_inputs=dict(plan_inputs_effective) if isinstance(plan_inputs_effective, Mapping) else None,
            diagnostics=dict(plan_diagnostics) if isinstance(plan_diagnostics, Mapping) else None,
            signals_list=[dict(row) for row in signals_list],
            trading_plan=dict(trading_plan),
            governance=dict(governance) if isinstance(governance, Mapping) else None,
        ),
        "trade_gate": dict(trade_gate) if isinstance(trade_gate, Mapping) else None,
        "diagnostics": dict(plan_diagnostics) if isinstance(plan_diagnostics, Mapping) else None,
        "plan_inputs": dict(plan_inputs_effective) if isinstance(plan_inputs_effective, Mapping) else None,
    }
    full_plan = dict_or_empty(to_jsonable_func(full_plan))
    attach_contract_validation_func(full_plan)
    return full_plan


def build_governed_full_plan(
    *,
    as_of_date: str,
    trader_type_label: str,
    gov_cfg: _CostModelConfigLike,
    generated_at: str,
    market_env_metadata: Mapping[str, object],
    stock_selection_metadata: Mapping[str, object],
    rl_runtime_metadata: Mapping[str, object],
    gov_plan: Mapping[str, object],
    gov_signals: Mapping[str, Mapping[str, object]],
    gov_signals_list: Sequence[Mapping[str, object]],
    gov_plan_diagnostics: Mapping[str, object],
    plan_inputs_effective: Mapping[str, object] | None,
    governance: Mapping[str, object] | None,
    build_trader_evidence_snapshot: RuntimeDependencyCallable,
    build_trade_gate_fact: RuntimeDependencyCallable,
    build_signals_summary_func: RuntimeDependencyCallable,
    build_plan_summary_func: RuntimeDependencyCallable,
    to_jsonable_func: Callable[[object], object],
    attach_contract_validation_func: AttachContractValidation,
) -> JsonDict:
    governed_full_plan = {
        "plan_metadata": build_plan_metadata(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            generator_id="zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline:tp_v1_governed",
            cfg=gov_cfg,
            plan_type="governed",
            generated_at=str(generated_at),
            market_env_metadata=market_env_metadata,
            stock_selection_metadata=stock_selection_metadata,
            rl_runtime_metadata=rl_runtime_metadata,
            governed=True,
        ),
        "trading_plan": dict(gov_plan),
        "signals": [dict(row) for row in gov_signals_list],
        "trader_evidence": build_trader_evidence_snapshot(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            plan_inputs=dict(plan_inputs_effective) if isinstance(plan_inputs_effective, Mapping) else None,
            diagnostics=dict(gov_plan_diagnostics),
            signals_list=[dict(row) for row in gov_signals_list],
            trading_plan=dict(gov_plan),
            governance=dict(governance) if isinstance(governance, Mapping) else None,
        ),
        "trade_gate": build_trade_gate_fact(
            as_of_date=str(as_of_date),
            trader_type=str(trader_type_label),
            selected_symbols=[str(symbol) for symbol in gov_signals.keys()],
            signals_summary=build_signals_summary_func(gov_signals),
            plan_summary=build_plan_summary_func(gov_plan),
        ),
        "diagnostics": dict(gov_plan_diagnostics),
        "governance": dict(governance) if isinstance(governance, Mapping) else None,
        "plan_inputs": dict(plan_inputs_effective) if isinstance(plan_inputs_effective, Mapping) else None,
    }
    governed_full_plan = dict_or_empty(to_jsonable_func(governed_full_plan))
    attach_contract_validation_func(governed_full_plan)
    return governed_full_plan


def resolve_plan_generation_targets(trader_types: list[str] | None) -> list[str | None]:
    raw_targets: list[str | None] = list(trader_types) if trader_types else [None]
    targets: list[str | None] = []
    seen_target_labels: set[str] = set()
    for raw_target in raw_targets:
        target_text = str(raw_target or "").strip()
        normalized_target: str | None = None if target_text in {"", "default"} else target_text
        target_label = str(normalized_target or "default")
        if target_label in seen_target_labels:
            continue
        seen_target_labels.add(target_label)
        targets.append(normalized_target)
    return targets


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def date_minus_days(date_str: str, *, days: int) -> str:
    try:
        dt = datetime.strptime(str(date_str), "%Y-%m-%d")
        return (dt - timedelta(days=int(days))).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError):
        return str(date_str)


def formal_team_plan_file_candidates(*, governed: bool = False, include_baseline: bool = False) -> list[str]:
    names = [FORMAL_GOVERNED_TEAM_PLAN_FILE] if governed else [FORMAL_TEAM_PLAN_FILE]
    if include_baseline and not governed:
        names.append(FORMAL_BASELINE_PLAN_FILE)
    seen: set[str] = set()
    out: list[str] = []
    for name in names:
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def current_formal_team_plan_file_candidates(*, governed: bool = False) -> list[str]:
    return [FORMAL_GOVERNED_TEAM_PLAN_FILE] if governed else [FORMAL_TEAM_PLAN_FILE]


def formal_team_plan_path(path: str | Path, *, governed: bool = False) -> Path:
    root = Path(str(path))
    name = FORMAL_GOVERNED_TEAM_PLAN_FILE if governed else FORMAL_TEAM_PLAN_FILE
    return root / name


def _resolve_existing_formal_team_plan_path(
    path: str | Path,
    *,
    governed: bool = False,
    include_baseline: bool = False,
) -> Path | None:
    root = Path(str(path))
    for name in formal_team_plan_file_candidates(governed=governed, include_baseline=include_baseline):
        candidate = root / name
        if candidate.exists():
            return candidate
    return None


def resolve_current_formal_team_plan_path(
    path: str | Path,
    *,
    governed: bool = False,
) -> Path | None:
    """Resolve the current formal team-plan artifact only.

    Notes:
    - current formal is final-only.
    - retired `trading_plan_default.json` official samples are no longer a
      runtime readback capability.
    - workflow-visible plans may additionally include `trading_plan_baseline.json`,
      but baseline is not a current formal plan by itself.
    """
    root = Path(str(path))
    for name in current_formal_team_plan_file_candidates(governed=governed):
        candidate = root / name
        if candidate.exists():
            return candidate
    return None


def resolve_workflow_visible_formal_team_plan_path(path: str | Path) -> Path | None:
    """Resolve the workflow-visible formal-team plan artifact.

    Notes:
    - workflow-visible means the history/status view may still surface
      `trading_plan_baseline.json` when final is missing, because the
      workflow has already produced a same-day or T+1 visible plan artifact.
    - this helper must not be used by formal current-plan consumers.
    """
    return _resolve_existing_formal_team_plan_path(
        path,
        governed=False,
        include_baseline=True,
    )


def resolve_replay_team_plan_path(path: str | Path) -> Path | None:
    """Resolve replay/research plan artifacts inside isolated plan roots.

    Notes:
    - replay/research roots may still carry `trading_plan_default.json` as their
      explicit team-plan sample;
    - resolution order stays `final -> baseline -> default`;
    - this helper is for isolated replay/research lanes only, never for current
      formal consumers.
    """
    root = Path(str(path))
    current = resolve_workflow_visible_formal_team_plan_path(root)
    if current is not None:
        return current
    candidate = root / FORMAL_DEFAULT_PLAN_FILE
    if candidate.exists():
        return candidate
    return None



def plan_path_for(output_dir: str, trader_type: str | None) -> str:
    name = f"trading_plan_{trader_type}.json" if trader_type else FORMAL_TEAM_PLAN_FILE
    return os.path.join(output_dir, name)


def governed_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    if trader_type:
        return os.path.join(output_dir, f"trading_plan_governed_{trader_type}.json")
    return os.path.join(output_dir, FORMAL_GOVERNED_TEAM_PLAN_FILE)


def held_add_experiment_plan_path_for(output_dir: str, trader_type: str | None) -> str:
    """Trader held_add experiment artifact path: minimal compare plan (facts-only)."""
    label = trader_type if trader_type else "default"
    return os.path.join(output_dir, f"trading_plan_held_add_experiment_{label}.json")


def resolve_plan_output_paths(output_dir: str, trader_type: str | None) -> dict[str, str]:
    return {
        "canonical_path": plan_path_for(output_dir, trader_type),
        "governed_path": governed_plan_path_for(output_dir, trader_type),
        "formal_baseline_path": str(Path(output_dir) / FORMAL_BASELINE_PLAN_FILE) if not trader_type else "",
    }


def build_plan_artifact_context(
    *,
    output_dir: str,
    trader_type: str | None,
    utc_now_func: Callable[[], str],
) -> JsonDict:
    plan_output_paths = resolve_plan_output_paths(output_dir, trader_type)
    return {
        "generated_at": str(utc_now_func()),
        "trader_type_label": str(trader_type) if trader_type else "default",
        "plan_output_paths": dict(plan_output_paths),
        "canonical_path": str(plan_output_paths["canonical_path"]),
        "governed_path": str(plan_output_paths["governed_path"]),
        "formal_baseline_path": str(plan_output_paths["formal_baseline_path"]),
    }


def build_plan_artifact_runtime_context(
    *,
    output_dir: str,
    trader_type: str | None,
    utc_now_func: Callable[[], str],
    market_env_evidence: Mapping[str, object] | None,
    snapshot: Mapping[str, object] | None,
    snapshot_path: str,
    load_market_env_plan_metadata: Callable[..., Mapping[str, object]],
    load_stock_selection_plan_metadata: Callable[..., Mapping[str, object]],
    load_rl_runtime_plan_metadata: Callable[..., Mapping[str, object]],
) -> JsonDict:
    artifact_context = build_plan_artifact_context(
        output_dir=output_dir,
        trader_type=trader_type,
        utc_now_func=utc_now_func,
    )
    trader_type_label = str(artifact_context["trader_type_label"])
    artifact_metadata = load_plan_artifact_metadata(
        market_env_evidence=market_env_evidence,
        snapshot=snapshot if isinstance(snapshot, Mapping) else None,
        snapshot_path=snapshot_path,
        trader_type_label=trader_type_label,
        load_market_env_plan_metadata=load_market_env_plan_metadata,
        load_stock_selection_plan_metadata=load_stock_selection_plan_metadata,
        load_rl_runtime_plan_metadata=load_rl_runtime_plan_metadata,
    )
    return {
        **dict(artifact_context),
        "market_env_metadata": dict(artifact_metadata.get("market_env_metadata") or {}),
        "stock_selection_metadata": dict(artifact_metadata.get("stock_selection_metadata") or {}),
        "rl_runtime_metadata": dict(artifact_metadata.get("rl_runtime_metadata") or {}),
    }


def unpack_plan_artifact_runtime_context(context: Mapping[str, object]) -> JsonDict:
    return {
        "generated_at": str(context["generated_at"]),
        "trader_type_label": str(context["trader_type_label"]),
        "market_env_metadata": dict_or_empty(context.get("market_env_metadata")),
        "stock_selection_metadata": dict_or_empty(context.get("stock_selection_metadata")),
        "rl_runtime_metadata": dict_or_empty(context.get("rl_runtime_metadata")),
        # Artifact paths are persisted in JSON/readout payloads and must use
        # the project-wide POSIX separator on every host.  ``Path`` string
        # coercion uses ``\\`` on Windows, which would make the same artifact
        # appear to have different identities across host and Docker runs.
        "canonical_path": str(context["canonical_path"]).replace("\\", "/"),
        "governed_path": str(context["governed_path"]).replace("\\", "/"),
        "formal_baseline_path": str(context["formal_baseline_path"]).replace("\\", "/"),
    }


def build_plan_artifact_runtime_fields(
    *,
    output_dir: str,
    trader_type: str | None,
    utc_now_func: Callable[[], str],
    market_env_evidence: Mapping[str, object] | None,
    snapshot: Mapping[str, object] | None,
    snapshot_path: str,
    load_market_env_plan_metadata: Callable[..., Mapping[str, object]],
    load_stock_selection_plan_metadata: Callable[..., Mapping[str, object]],
    load_rl_runtime_plan_metadata: Callable[..., Mapping[str, object]],
) -> JsonDict:
    return unpack_plan_artifact_runtime_context(
        build_plan_artifact_runtime_context(
            output_dir=output_dir,
            trader_type=trader_type,
            utc_now_func=utc_now_func,
            market_env_evidence=market_env_evidence,
            snapshot=snapshot,
            snapshot_path=snapshot_path,
            load_market_env_plan_metadata=load_market_env_plan_metadata,
            load_stock_selection_plan_metadata=load_stock_selection_plan_metadata,
            load_rl_runtime_plan_metadata=load_rl_runtime_plan_metadata,
        )
    )


def write_plan_json(path: str | Path, payload: Mapping[str, object]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def write_official_plan_outputs(
    *,
    full_plan: Mapping[str, object],
    canonical_path: str | Path,
    formal_baseline_path: str | Path | None,
    prefer_governed_output: bool,
    governed_full_plan: Mapping[str, object] | None,
) -> None:
    adopted_plan = governed_full_plan if bool(prefer_governed_output) and governed_full_plan is not None else full_plan
    if formal_baseline_path:
        write_plan_json(formal_baseline_path, full_plan)
    write_plan_json(canonical_path, adopted_plan)


def write_generated_plan_artifacts(
    *,
    full_plan: Mapping[str, object],
    canonical_path: str | Path,
    formal_baseline_path: str | Path | None,
    prefer_governed_output: bool,
    governed_path: str | Path,
    governed_full_plan: Mapping[str, object] | None,
    held_add_experiment_path: str | Path | None,
    held_add_experiment_full_plan: Mapping[str, object] | None,
) -> None:
    if governed_full_plan is not None:
        write_plan_json(governed_path, governed_full_plan)
    write_official_plan_outputs(
        full_plan=full_plan,
        canonical_path=canonical_path,
        formal_baseline_path=formal_baseline_path,
        prefer_governed_output=bool(prefer_governed_output),
        governed_full_plan=governed_full_plan,
    )
    if held_add_experiment_full_plan is not None and held_add_experiment_path:
        write_plan_json(held_add_experiment_path, held_add_experiment_full_plan)


def build_trading_plan_result(
    *,
    cfg_effective: _TradingPlanResultConfigLike,
    status: str,
    reason: str,
    source: str | None = None,
    portfolio_total_value: object | None = None,
) -> JsonDict:
    try:
        total_value = (
            float(cfg_effective.total_value_default)
            if portfolio_total_value is None
            else safe_float(portfolio_total_value, float(cfg_effective.total_value_default))
        )
    except (TypeError, ValueError, OverflowError):
        total_value = float(cfg_effective.total_value_default)
    plan = {
        "orders": [],
        "total_value": float(total_value),
        "status": str(status),
        "reason": str(reason),
    }
    if source:
        plan["source"] = str(source)
    exec_diag = {"status": "skipped", "reason": str(status)}
    return {"trading_plan": plan, "exec_diag": exec_diag}


def build_success_trading_plan_result(
    *,
    orders: Sequence[Mapping[str, object]],
    source: str,
) -> JsonDict:
    return {
        "trading_plan": {
            "orders": list(orders),
            "total_value": float(sum(safe_float(o.get("value"), 0.0) for o in orders)),
            "status": "success",
            "source": str(source),
        }
    }


def describe_workflow_plan_file(file_name: str) -> JsonDict:
    name = Path(str(file_name or "")).name
    if name == FORMAL_FINAL_PLAN_FILE:
        return {
            "file_name": name,
            "role": "final",
            "sort_priority": 0,
            "display_label": f"{name}｜final｜当前正式计划",
            "compat_mode": "formal_current",
        }
    if name == FORMAL_BASELINE_PLAN_FILE:
        return {
            "file_name": name,
            "role": "baseline",
            "sort_priority": 1,
            "display_label": f"{name}｜baseline｜前夜基础计划",
            "compat_mode": "formal_baseline",
        }
    if name == FORMAL_DEFAULT_PLAN_FILE:
        return {
            "file_name": name,
            "role": "retired_default_sample",
            "sort_priority": 2,
            "display_label": f"{name}｜已退役 default 样本｜不可作为运行时入口",
            "compat_mode": "retired_legacy_sample",
        }
    if name == FORMAL_GOVERNED_FINAL_PLAN_FILE:
        return {
            "file_name": name,
            "role": "governed_final_shadow",
            "sort_priority": 3,
            "display_label": f"{name}｜governed final｜只读对照",
            "compat_mode": "readonly_shadow",
        }
    if name.startswith("trading_plan_baseline_") and name.endswith(".json"):
        trader_label = name[len("trading_plan_baseline_") : -len(".json")]
        trader_suffix = trader_label if trader_label else "unknown"
        return {
            "file_name": name,
            "role": "legacy_baseline_backup",
            "sort_priority": 5,
            "display_label": f"{name}｜历史 legacy baseline（已退役兼容）｜{trader_suffix}",
            "compat_mode": "legacy_backup",
        }
    if name.startswith("trading_plan_") and name.endswith(".json"):
        trader_label = name[len("trading_plan_") : -len(".json")]
        trader_suffix = trader_label if trader_label else "unknown"
        return {
            "file_name": name,
            "role": "per_trader_plan",
            "sort_priority": 6,
            "display_label": f"{name}｜per-trader｜{trader_suffix}",
            "compat_mode": "formal_trader_detail",
        }
    return {
        "file_name": name,
        "role": "unknown",
        "sort_priority": 99,
        "display_label": name or "unknown",
        "compat_mode": "unknown",
    }


def try_read_json_dict(path: str | Path) -> JsonDict | None:
    try:
        p = Path(str(path))
        if not p.exists():
            return None
        raw = p.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return cast(JsonDict, obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def norm_path(value: object) -> str | None:
    s = str(value or "").strip()
    return s.replace("\\", "/") if s else None


def find_stock_selector_registry_entry(
    *,
    registry_payload: Mapping[str, object],
    version_id: str | None,
) -> JsonDict | None:
    target = str(version_id or "").strip()
    if not target:
        return None
    current = dict_or_empty(registry_payload.get("current"))
    if isinstance(current, dict) and str(current.get("version_id") or "").strip() == target:
        return dict(current)
    for item in list_or_empty(registry_payload.get("history")):
        if isinstance(item, dict) and str(item.get("version_id") or "").strip() == target:
            return dict(item)
    return None


def load_stock_selection_plan_metadata(
    *,
    snapshot: Mapping[str, object] | None,
    snapshot_path: str | None,
) -> JsonDict:
    registry_path = Path("runtime_data") / "stock_selector_registry__global.json"
    registry_payload = try_read_json_dict(registry_path) or {}
    snapshot_obj = dict(snapshot or {})
    current_entry = dict_or_empty(registry_payload.get("current"))
    current_version_id = str(current_entry.get("version_id") or "").strip()
    snapshot_version_id = str(snapshot_obj.get("stock_selector_version_id") or "").strip()
    resolved_version_id = snapshot_version_id or current_version_id or "unknown"
    matched_entry = find_stock_selector_registry_entry(
        registry_payload=registry_payload,
        version_id=resolved_version_id if resolved_version_id != "unknown" else None,
    ) or {}
    matched_meta = dict_or_empty(matched_entry.get("metadata"))
    feature_scope_raw = dict_or_empty(matched_meta.get("feature_scope_by_trader"))
    feature_scope_signature_raw = dict_or_empty(matched_meta.get("feature_scope_signature_by_trader"))
    feature_scope_details_raw = dict_or_empty(matched_meta.get("feature_scope_details_by_trader"))
    effective_feature_cols_raw = dict_or_empty(matched_meta.get("effective_feature_cols_by_trader"))
    feature_scope_by_trader = {
        str(trader_type): (
            str(feature_scope_raw.get(trader_type) or "").strip()
        )
        or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    feature_scope_signature_by_trader = {
        str(trader_type): (
            str(feature_scope_signature_raw.get(trader_type) or "").strip()
        )
        or str(feature_scope_by_trader.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    feature_scope_details_by_trader = {
        str(trader_type): dict_or_empty(feature_scope_details_raw.get(trader_type))
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    effective_feature_cols_by_trader = {
        str(trader_type): [
            str(col)
            for col in list_or_empty(effective_feature_cols_raw.get(trader_type))
            if str(col)
        ]
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
    }
    status = "ready" if matched_entry else ("snapshot_only" if snapshot_obj else "missing")
    return {
        "status": status,
        "snapshot_path": norm_path(snapshot_path),
        "snapshot_as_of_date": str(snapshot_obj.get("as_of_date") or "").strip() or None,
        "candidate_generation_version_id": str(snapshot_obj.get("candidate_generation_version_id") or "").strip() or None,
        "snapshot_stock_selector_version_id": snapshot_version_id or None,
        "stock_selector_version_id": resolved_version_id,
        "manifest_path": norm_path(matched_meta.get("manifest_path")),
        "design_version": str(matched_meta.get("design_version") or "").strip() or "unknown",
        "feature_set_version": str(matched_meta.get("feature_set_version") or "").strip() or "unknown",
        "label_family_version": str(matched_meta.get("label_family_version") or "").strip() or "unknown",
        "training_profile_id": str(matched_meta.get("training_profile_id") or "").strip() or "unknown",
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "feature_scope_signature_by_trader": dict(feature_scope_signature_by_trader),
        "feature_scope_details_by_trader": dict(feature_scope_details_by_trader),
        "effective_feature_cols_by_trader": dict(effective_feature_cols_by_trader),
        "registry_current_version_id": current_version_id or None,
        "registry_updated_at": str(current_entry.get("updated_at") or "").strip() or None,
        "registry_path": norm_path(registry_path),
    }


def load_rl_runtime_plan_metadata(
    *,
    trader_type: str | None,
    registry_path: str | Path | None = None,
) -> JsonDict:
    resolved_registry_path = Path(
        str(registry_path or Path("runtime_data") / "trader_rl_incumbent_registry.json")
    )
    registry_payload = try_read_json_dict(resolved_registry_path) or {}
    incumbents = dict_or_empty(registry_payload.get("incumbents"))
    wanted_traders = (
        ["stable", "trend", "opportunistic", "explorer"]
        if str(trader_type or "default") == "default"
        else [str(trader_type or "").strip()]
    )
    by_trader: JsonDict = {}
    observation_versions: list[str] = []
    for trader_name in wanted_traders:
        node = dict_or_empty(incumbents.get(trader_name))
        signature = dict_or_empty(node.get("signature"))
        signature_json = json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        signature_digest = hashlib.sha256(signature_json.encode("utf-8")).hexdigest()[:16] if signature else "unknown"
        manifest_path = norm_path(node.get("manifest_path")) or "unknown"
        run_id = str(node.get("run_id") or "").strip() or (
            Path(manifest_path).parent.name if manifest_path != "unknown" else "unknown"
        )
        obs = str(signature.get("observation_schema_version") or "").strip()
        if obs:
            observation_versions.append(obs)
        by_trader[str(trader_name)] = {
            "artifact_id": str(node.get("artifact_id") or "").strip() or "unknown",
            "run_id": run_id,
            "manifest_path": manifest_path,
            "signature": signature,
            "signature_digest": signature_digest,
            "observation_schema_version": obs or "unknown",
            "feature_set_id": str(signature.get("feature_set_id") or "").strip() or "unknown",
            "action_space_family": str(signature.get("action_space_family") or "").strip() or "unknown",
            "action_space_version": str(signature.get("action_space_version") or "").strip() or "unknown",
            "action_space_projection_mode": str(signature.get("action_space_projection_mode") or "").strip() or "unknown",
        }
    unique_obs = sorted({x for x in observation_versions if x})
    return {
        "status": "ready" if registry_payload else "missing",
        "incumbent_identity_contract_version": "rl_incumbent_identity_v1",
        "source": norm_path(resolved_registry_path),
        "registry_path": norm_path(resolved_registry_path),
        "registry_updated_at": str(registry_payload.get("updated_at_utc") or "").strip() or None,
        "observation_schema_version": unique_obs[0] if len(unique_obs) == 1 else ("mixed" if unique_obs else "unknown"),
        "incumbents_by_trader": by_trader,
    }


def dedup_keep_order(symbols: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in symbols:
        ss = str(s)
        if ss and ss not in seen:
            seen.add(ss)
            out.append(ss)
    return out


def to_jsonable(obj: object) -> object:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj

    if isinstance(obj, Enum):
        return to_jsonable(obj.value)

    item = getattr(obj, "item", None)
    if callable(item):
        try:
                return to_jsonable(item())
        except (TypeError, ValueError, OverflowError, AttributeError):
            pass

    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}

    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]

    return str(obj)


def try_load_json(path: str) -> JsonDict | None:
    try:
        if not path:
            return None
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        return cast(JsonDict, obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def build_signals_summary(signals: Mapping[str, Mapping[str, object]] | None) -> JsonDict:
    """Summarize signals for evidence/trade gate (facts-only)."""
    sigs = signals or {}
    count = 0
    gross = 0.0
    neg_count = 0
    max_pos = 0.0
    for _sym, sig in sigs.items():
        tp = safe_float(sig.get("target_position"), 0.0)
        if tp < 0.0:
            neg_count += 1
            continue
        if tp <= 0.0:
            continue
        count += 1
        gross += float(tp)
        if tp > max_pos:
            max_pos = float(tp)
    return {
        "signal_count": int(count),
        "gross_target_exposure": float(gross),
        "max_target_position": float(max_pos),
        "negative_target_position_count": int(neg_count),
    }


def build_plan_summary(plan: Mapping[str, object] | None) -> JsonDict:
    p = plan or {}
    orders = p.get("orders") or []
    try:
        order_count = int(len(orders)) if isinstance(orders, list) else 0
    except TypeError:
        order_count = 0
    status = str(p.get("status") or "")
    return {
        "status": status,
        "order_count": order_count,
    }


def extract_stock_selection_snapshot_path(payload: Mapping[str, object]) -> str:
    candidate_pool = payload.get("candidate_pool") or {}
    if not isinstance(candidate_pool, dict):
        return ""
    sp = candidate_pool.get("stock_selection_snapshot_paths") or {}
    if not isinstance(sp, dict):
        return ""
    return str(sp.get("runtime_history") or sp.get("runtime_latest") or "")


def extract_excluded_symbols_from_plan_inputs_payload(payload: Mapping[str, object]) -> set[str]:
    """Extract symbol exclusions from plan_inputs.candidate_pool (facts-only)."""
    cp = payload.get("candidate_pool") or {}
    if not isinstance(cp, dict):
        return set()
    raw = cp.get("excluded_symbols") or []
    if not isinstance(raw, list) or not raw:
        return set()
    out: set[str] = set()
    for s in raw:
        sym = str(s or "").strip()
        if sym:
            out.add(sym)
    return out


def attach_contract_validation(plan: JsonDict) -> None:
    """Attach minimal contract validation issues into plan.diagnostics (facts-only)."""
    diag = plan.get("diagnostics")
    gov = plan.get("governance")
    diag_container = cast(MutableMapping[str, object], diag) if isinstance(diag, dict) else None
    gov_container = cast(MutableMapping[str, object], gov) if isinstance(gov, dict) else None
    containers: list[MutableMapping[str, object]] = [
        c for c in [diag_container, gov_container] if c is not None
    ]

    try:
        from zservices.trading.contracts import TradingPlanArtifact
    except (ImportError, ModuleNotFoundError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        payload: JsonDict = {"ok": False, "issues": [f"contract_import_error:{exc}"]}
        for c in containers:
            c["contract_validation"] = payload
        return

    try:
        issues = TradingPlanArtifact.from_dict(plan).validate_minimal()
    except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        issues = [f"contract_validation_error:{exc}"]

    payload = {"ok": not issues, "issues": list(issues)}
    for c in containers:
        c["contract_validation"] = payload


def attach_snapshot_universe_exclusions_to_plan_diagnostics(
    *,
    plan_diagnostics: JsonDict,
    snapshot_universe_exclusions: Mapping[str, object] | None,
) -> JsonDict:
    """Attach snapshot-level universe_exclusions into plan diagnostics (facts-only)."""
    if not isinstance(plan_diagnostics, dict) or not plan_diagnostics:
        plan_diagnostics = dict(plan_diagnostics or {})
    if isinstance(snapshot_universe_exclusions, dict) and snapshot_universe_exclusions:
        plan_diagnostics.setdefault("universe_exclusions", dict(snapshot_universe_exclusions))
    return plan_diagnostics


def filter_stock_selection_snapshot_excluding_symbols(
    snapshot: Mapping[str, object],
    *,
    excluded_symbols: set[str],
) -> JsonDict:
    """Return an in-memory filtered snapshot, preserving v2 list alignment."""
    if not excluded_symbols:
        return dict(snapshot)
    by_trader = snapshot.get("stock_selection_by_trader") or {}
    if not isinstance(by_trader, Mapping) or not by_trader:
        return dict(snapshot)

    new_snapshot = dict(snapshot)
    new_by_trader: JsonDict = {}
    for tr, payload in by_trader.items():
        if not isinstance(payload, Mapping):
            continue
        p2 = dict(payload)
        syms = p2.get("selected_symbols")
        scores = p2.get("scores")
        if isinstance(syms, list) and isinstance(scores, list) and len(syms) == len(scores):
            new_syms: list[str] = []
            new_scores: list[float] = []
            for sym, sc in zip(syms, scores, strict=False):
                s = str(sym or "").strip()
                if not s or s in excluded_symbols:
                    continue
                new_syms.append(s)
                try:
                    new_scores.append(float(sc))
                except (TypeError, ValueError, OverflowError):
                    new_scores.append(0.0)
            p2["selected_symbols"] = new_syms
            p2["scores"] = new_scores
        elif isinstance(syms, list):
            p2["selected_symbols"] = [
                str(s).strip()
                for s in syms
                if str(s).strip() and str(s).strip() not in excluded_symbols
            ]
        new_by_trader[str(tr)] = p2

    new_snapshot["stock_selection_by_trader"] = new_by_trader
    top_sel = new_snapshot.get("selected_symbols")
    if isinstance(top_sel, list):
        new_snapshot["selected_symbols"] = [
            str(s).strip()
            for s in top_sel
            if str(s).strip() and str(s).strip() not in excluded_symbols
        ]
    return new_snapshot


def resolve_generation_runtime_helpers(runtime: object) -> GenerationRuntimeHelpers:
    runtime_obj = cast(_GenerationRuntimeLike, runtime)
    return GenerationRuntimeHelpers(
        config_cls=runtime_obj.config_cls,
        coordinator_cls=runtime_obj.coordinator_cls,
        apply_inverse_vol_governance_to_signals=runtime_obj.apply_inverse_vol_governance,
        apply_position_sizing_to_signals=runtime_obj.apply_position_sizing,
        attach_contract_validation=attach_contract_validation,
        attach_snapshot_universe_exclusions_to_plan_diagnostics=(
            attach_snapshot_universe_exclusions_to_plan_diagnostics
        ),
        build_executable_orders_from_signals=runtime_obj.build_executable_orders,
        build_executable_orders_summary=runtime_obj.build_executable_orders_summary,
        build_plan_summary=build_plan_summary,
        build_portfolio_snapshot=runtime_obj.build_portfolio_snapshot,
        build_signals_summary=build_signals_summary,
        build_trade_gate_fact=runtime_obj.build_trade_gate_fact,
        build_trader_evidence_snapshot=runtime_obj.build_trader_evidence_snapshot,
        build_trader_signals_from_stock_selection_snapshot=(
            runtime_obj.build_trader_signals_from_stock_selection_snapshot
        ),
        compute_auto_exclusions_for_snapshot=runtime_obj.compute_auto_exclusions_for_snapshot,
        compute_effective_generation_config_for_day=runtime_obj.compute_effective_generation_config_for_day,
        compute_local_ohlcv_freshness=runtime_obj.compute_local_ohlcv_freshness,
        compute_local_volatility_evidence=runtime_obj.compute_local_volatility_evidence,
        date_minus_days=date_minus_days,
        dedup_keep_order=dedup_keep_order,
        derive_market_env_trader_suggestions_from_evidence=(
            runtime_obj.derive_market_env_trader_suggestions_from_evidence
        ),
        ensure_dir=ensure_dir,
        extract_candidate_symbols_from_stock_selection_snapshot=(
            runtime_obj.extract_candidate_symbols_from_stock_selection_snapshot
        ),
        extract_excluded_symbols_from_plan_inputs_payload=(
            extract_excluded_symbols_from_plan_inputs_payload
        ),
        extract_stock_selection_snapshot_path=extract_stock_selection_snapshot_path,
        filter_stock_selection_snapshot_excluding_symbols=(
            filter_stock_selection_snapshot_excluding_symbols
        ),
        get_unified_data_manager=runtime_obj.get_unified_data_manager,
        governed_plan_path_for=governed_plan_path_for,
        held_add_experiment_plan_path_for=held_add_experiment_plan_path_for,
        merge_cap_factor=runtime_obj.merge_cap_factor,
        plan_path_for=plan_path_for,
        suggest_cap_factor_from_market_env_evidence=(
            runtime_obj.suggest_cap_factor_from_market_env_evidence
        ),
        to_jsonable=to_jsonable,
        try_build_trading_plan_generation_config_from_ssot=(
            runtime_obj.try_build_trading_plan_generation_config_from_ssot
        ),
        try_get_market_env_evidence=runtime_obj.try_get_market_env_evidence,
        try_load_json=try_load_json,
        try_load_local_ohlcv=runtime_obj.try_load_local_ohlcv,
        try_load_paper_active_trading_policy_override=(
            runtime_obj.try_load_paper_active_trading_policy_override
        ),
    )


# 兼容旧调用面；后续消费者迁完再移除。
_GenerationRuntimeHelpers = GenerationRuntimeHelpers
_effective_limits = effective_limits_module
_resolve_cost_model = resolve_cost_model
_build_cost_model_snapshot = build_cost_model_snapshot
_build_governed_full_plan = build_governed_full_plan
_build_official_full_plan = build_official_full_plan
_resolve_governance_cap_factor = resolve_governance_cap_factor
_should_build_governed_plan_artifact = should_build_governed_plan_artifact
_build_plan_artifact_context = build_plan_artifact_context
_build_plan_artifact_runtime_context = build_plan_artifact_runtime_context
_build_plan_artifact_runtime_fields = build_plan_artifact_runtime_fields
_unpack_plan_artifact_runtime_context = unpack_plan_artifact_runtime_context
_build_plan_metadata = build_plan_metadata
_load_plan_artifact_metadata = load_plan_artifact_metadata
_build_trading_plan_result = build_trading_plan_result
_build_success_trading_plan_result = build_success_trading_plan_result
_write_generated_plan_artifacts = write_generated_plan_artifacts
_ensure_dir = ensure_dir
_date_minus_days = date_minus_days
_find_stock_selector_registry_entry = find_stock_selector_registry_entry
_load_rl_runtime_plan_metadata = load_rl_runtime_plan_metadata
_load_stock_selection_plan_metadata = load_stock_selection_plan_metadata
_market_env = market_env_module
_norm_path = norm_path
_plan_inputs = plan_inputs_module
_plan_inputs_helper = plan_inputs_helper
_positive_min = positive_min
_position_sizing = position_sizing_module
_resolve_generation_runtime_helpers = resolve_generation_runtime_helpers
_resolve_plan_output_paths = resolve_plan_output_paths
_resolve_plan_generation_targets = resolve_plan_generation_targets
_safe_float = safe_float
_snapshot_positions_symbol_count = snapshot_positions_symbol_count
_try_read_json_dict = try_read_json_dict
_dedup_keep_order = dedup_keep_order
_to_jsonable = to_jsonable
_try_load_json = try_load_json
_utc_now_iso = utc_now_iso
_build_signals_summary = build_signals_summary
_build_plan_summary = build_plan_summary
_extract_stock_selection_snapshot_path = extract_stock_selection_snapshot_path
_extract_excluded_symbols_from_plan_inputs_payload = extract_excluded_symbols_from_plan_inputs_payload
_extract_cost_price_by_symbol_from_account_config = extract_cost_price_by_symbol_from_account_config
_evaluate_market_recovery_evidence = evaluate_market_recovery_evidence
_attach_contract_validation = attach_contract_validation
_attach_snapshot_universe_exclusions_to_plan_diagnostics = (
    attach_snapshot_universe_exclusions_to_plan_diagnostics
)
_filter_stock_selection_snapshot_excluding_symbols = filter_stock_selection_snapshot_excluding_symbols


__all__ = [
    "attach_contract_validation",
    "attach_snapshot_universe_exclusions_to_plan_diagnostics",
    "build_cost_model_snapshot",
    "build_governed_full_plan",
    "build_official_full_plan",
    "build_plan_artifact_context",
    "build_plan_artifact_runtime_context",
    "build_plan_artifact_runtime_fields",
    "unpack_plan_artifact_runtime_context",
    "build_plan_metadata",
    "build_plan_summary",
    "build_signals_summary",
    "build_success_trading_plan_result",
    "build_trading_plan_result",
    "date_minus_days",
    "dedup_keep_order",
    "effective_limits_module",
    "ensure_dir",
    "evaluate_market_recovery_evidence",
    "extract_excluded_symbols_from_plan_inputs_payload",
    "extract_cost_price_by_symbol_from_account_config",
    "extract_stock_selection_snapshot_path",
    "filter_stock_selection_snapshot_excluding_symbols",
    "find_stock_selector_registry_entry",
    "GenerationRuntimeHelpers",
    "describe_workflow_plan_file",
    "formal_team_plan_file_candidates",
    "formal_team_plan_path",
    "governed_plan_path_for",
    "held_add_experiment_plan_path_for",
    "load_rl_runtime_plan_metadata",
    "load_plan_artifact_metadata",
    "load_stock_selection_plan_metadata",
    "market_env_module",
    "norm_path",
    "plan_inputs_helper",
    "plan_inputs_module",
    "plan_path_for",
    "positive_min",
    "position_sizing_module",
    "resolve_current_formal_team_plan_path",
    "resolve_cost_model",
    "resolve_generation_runtime_helpers",
    "resolve_governance_cap_factor",
    "resolve_plan_output_paths",
    "resolve_plan_generation_targets",
    "resolve_replay_team_plan_path",
    "safe_float",
    "should_build_governed_plan_artifact",
    "snapshot_positions_symbol_count",
    "to_jsonable",
    "trading_plan_generation_service_module",
    "try_load_json",
    "try_read_json_dict",
    "utc_now_iso",
    "write_generated_plan_artifacts",
    "_attach_contract_validation",
    "_attach_snapshot_universe_exclusions_to_plan_diagnostics",
    "_build_cost_model_snapshot",
    "_build_governed_full_plan",
    "_build_official_full_plan",
    "_resolve_governance_cap_factor",
    "_should_build_governed_plan_artifact",
    "_build_plan_artifact_context",
    "_build_plan_artifact_runtime_context",
    "_build_plan_artifact_runtime_fields",
    "_unpack_plan_artifact_runtime_context",
    "_build_plan_metadata",
    "_build_plan_summary",
    "_build_signals_summary",
    "_build_success_trading_plan_result",
    "_build_trading_plan_result",
    "_write_generated_plan_artifacts",
    "_date_minus_days",
    "_dedup_keep_order",
    "_effective_limits",
    "_ensure_dir",
    "_extract_excluded_symbols_from_plan_inputs_payload",
    "_extract_cost_price_by_symbol_from_account_config",
    "_evaluate_market_recovery_evidence",
    "_extract_stock_selection_snapshot_path",
    "_filter_stock_selection_snapshot_excluding_symbols",
    "_find_stock_selector_registry_entry",
    "_GenerationRuntimeHelpers",
    "_load_rl_runtime_plan_metadata",
    "_load_plan_artifact_metadata",
    "_load_stock_selection_plan_metadata",
    "_market_env",
    "_norm_path",
    "_plan_inputs",
    "_plan_inputs_helper",
    "_positive_min",
    "_position_sizing",
    "_resolve_cost_model",
    "_resolve_generation_runtime_helpers",
    "_resolve_plan_output_paths",
    "_resolve_plan_generation_targets",
    "resolve_workflow_visible_formal_team_plan_path",
    "_safe_float",
    "_snapshot_positions_symbol_count",
    "_to_jsonable",
    "_try_load_json",
    "_try_read_json_dict",
    "_utc_now_iso",
]
