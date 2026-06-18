"""
文件路径：tools/rl_learning_fields_shadow_report_business_helpers.py
文件名：rl_learning_fields_shadow_report_business_helpers.py
文件职责：承接 RL learning fields shadow report 的业务验收摘要与只读文案拼装逻辑，降低主工具脚本复杂度。
"""

from __future__ import annotations

JsonDict = dict[str, object]


def _try_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _append_note(base_note: object, extra_note: object) -> str:
    parts = [str(x).strip() for x in [base_note, extra_note] if str(x).strip()]
    return "；".join(parts)


def _build_bucket_action_usage_note(bucket_usage: JsonDict | None) -> str:
    raw = bucket_usage if isinstance(bucket_usage, dict) else {}
    configured_bucket_count = int(raw.get("configured_bucket_count") or 0)
    distinct_bucket_count = int(raw.get("distinct_bucket_count") or 0)
    if configured_bucket_count <= 0 or distinct_bucket_count <= 0:
        return ""
    try:
        edge_bucket_rate = float(raw.get("edge_bucket_rate") or 0.0)
    except (TypeError, ValueError, OverflowError):
        edge_bucket_rate = 0.0
    try:
        avg_target_position_ratio = float(raw.get("avg_target_position_ratio") or 0.0)
    except (TypeError, ValueError, OverflowError):
        avg_target_position_ratio = 0.0
    counts = raw.get("bucket_action_counts") if isinstance(raw.get("bucket_action_counts"), dict) else {}
    dominant_bucket = None
    if isinstance(counts, dict):
        ordered = sorted(
            [(str(k), int(v or 0)) for k, v in counts.items() if str(k).strip() and int(v or 0) > 0],
            key=lambda kv: (-int(kv[1]), str(kv[0])),
        )
        dominant_bucket = ordered[0][0] if ordered else None
    status_text = "疑似桶位已贴边" if bool(raw.get("bucket_saturation_suspected")) else "暂未见明显桶位贴边"
    dominant_text = f"主用={dominant_bucket}" if dominant_bucket else "主用桶未识别"
    return (
        f"动作桶={configured_bucket_count}档｜边缘桶占比={edge_bucket_rate * 100.0:.1f}%｜"
        f"已用档位={distinct_bucket_count}｜平均目标仓位={avg_target_position_ratio * 100.0:.1f}%｜"
        f"{dominant_text}｜{status_text}"
    )


def _build_action_space_note(action_space_summary: JsonDict | None) -> str:
    raw = action_space_summary if isinstance(action_space_summary, dict) else {}
    summary_line = str(raw.get("summary_line") or "").strip()
    if summary_line:
        return summary_line
    family = str(raw.get("family") or "").strip()
    version = str(raw.get("version") or "").strip()
    projection_mode = str(raw.get("projection_mode") or "").strip()
    if family and version and projection_mode:
        return f"动作空间={family}({version})｜投影={projection_mode}"
    return ""


def _build_risk_response_note(risk_response: JsonDict | None) -> str:
    raw = risk_response if isinstance(risk_response, dict) else {}
    by_signal = raw.get("by_signal") if isinstance(raw.get("by_signal"), dict) else {}
    rows: list[str] = []
    for signal, label in (("stop_loss", "止损"), ("take_profit", "止盈")):
        node = by_signal.get(signal) if isinstance(by_signal.get(signal), dict) else {}
        seen = int(node.get("seen_count_total") or 0)
        if seen <= 0:
            continue
        de_risk_rate = _try_float(node.get("de_risk_rate"))
        adding_risk_rate = _try_float(node.get("adding_risk_rate"))
        avg_de_risk_ratio = _try_float(node.get("avg_de_risk_ratio"))
        bits = [f"{label}响应={seen}次"]
        if de_risk_rate is not None:
            bits.append(f"主动降仓={float(de_risk_rate) * 100.0:.1f}%")
        if adding_risk_rate is not None:
            bits.append(f"逆势加仓={float(adding_risk_rate) * 100.0:.1f}%")
        if avg_de_risk_ratio is not None:
            bits.append(f"平均降仓={float(avg_de_risk_ratio) * 100.0:.1f}%")
        rows.append("｜".join(bits))
    return "；".join(rows)


def _build_buy_execution_note(buy_execution: JsonDict | None) -> str:
    raw = buy_execution if isinstance(buy_execution, dict) else {}
    request_count = _try_float(raw.get("buy_request_count_mean"))
    trade_count = _try_float(raw.get("buy_trade_count_mean"))
    partial_fill_count = _try_float(raw.get("buy_partial_fill_count_mean"))
    fill_ratio = _try_float(raw.get("buy_fill_ratio_total_mean"))
    reallocation_fill_count = _try_float(raw.get("buy_reallocation_fill_count_mean"))
    reallocated_value_total = _try_float(raw.get("buy_reallocated_value_total_mean"))
    if (request_count or 0.0) <= 0.0:
        return ""
    bits: list[str] = []
    if fill_ratio is not None:
        bits.append(f"买入满足率={float(fill_ratio) * 100.0:.1f}%")
    if trade_count is not None and request_count is not None and request_count > 0.0:
        bits.append(f"成交请求={float(trade_count):.1f}/{float(request_count):.1f}")
    if partial_fill_count is not None and partial_fill_count > 0.0:
        bits.append(f"部分成交均值={float(partial_fill_count):.1f}")
    if (reallocation_fill_count or 0.0) > 0.0 and (reallocated_value_total or 0.0) > 0.0:
        bits.append(f"二次回填={float(reallocation_fill_count):.1f}次")
        bits.append(f"回填金额={float(reallocated_value_total):.1f}")
    return "｜".join(bits)


def _build_cash_reserve_note(cash_reserve: JsonDict | None) -> str:
    raw = cash_reserve if isinstance(cash_reserve, dict) else {}
    cash_reserve_ratio = _try_float(raw.get("cash_reserve_ratio_mean"))
    reserved_cash_target = _try_float(raw.get("reserved_cash_target_mean"))
    deployable_cash_target_hint = _try_float(raw.get("deployable_cash_target_hint_mean"))
    pressured_step_count = _try_float(raw.get("cash_reserve_pressured_step_count_mean"))
    if (cash_reserve_ratio or 0.0) <= 0.0 and (pressured_step_count or 0.0) <= 0.0:
        return ""
    bits: list[str] = []
    if cash_reserve_ratio is not None:
        bits.append(f"现金保留提示={float(cash_reserve_ratio) * 100.0:.1f}%")
    if reserved_cash_target is not None:
        bits.append(f"目标留现={float(reserved_cash_target):.1f}")
    if deployable_cash_target_hint is not None:
        bits.append(f"可动用提示={float(deployable_cash_target_hint):.1f}")
    if pressured_step_count is not None and pressured_step_count > 0.0:
        bits.append(f"留现压力步数={float(pressured_step_count):.1f}")
    return "｜".join(bits)


def _build_sell_execution_note(sell_execution: JsonDict | None) -> str:
    raw = sell_execution if isinstance(sell_execution, dict) else {}
    trade_count = _try_float(raw.get("sell_trade_count_mean"))
    stop_loss_count = _try_float(raw.get("sell_stop_loss_count_mean"))
    take_profit_count = _try_float(raw.get("sell_take_profit_count_mean"))
    rebalance_count = _try_float(raw.get("sell_rebalance_count_mean"))
    realized_pnl = _try_float(raw.get("sell_realized_pnl_ratio_mean"))
    if (trade_count or 0.0) <= 0.0:
        return ""
    bits: list[str] = [f"卖出执行={float(trade_count):.1f}笔"]
    signal_bits: list[str] = []
    if (stop_loss_count or 0.0) > 0.0:
        signal_bits.append(f"止损={float(stop_loss_count):.1f}")
    if (take_profit_count or 0.0) > 0.0:
        signal_bits.append(f"止盈={float(take_profit_count):.1f}")
    if (rebalance_count or 0.0) > 0.0:
        signal_bits.append(f"调仓={float(rebalance_count):.1f}")
    if signal_bits:
        bits.append("信号=" + "/".join(signal_bits))
    if realized_pnl is not None:
        bits.append(f"平均已实现盈亏={float(realized_pnl) * 100.0:.1f}%")
    return "｜".join(bits)


def _build_overall_observation_note(summary_by_trader: JsonDict) -> str:
    observations: list[str] = []
    for node in (summary_by_trader or {}).values():
        if not isinstance(node, dict):
            continue
        latest = node.get("latest") if isinstance(node.get("latest"), dict) else {}
        summary = str(latest.get("observation_summary") or "").strip()
        if summary:
            observations.append(summary)
    if not observations:
        return ""
    unique_values = sorted(set(observations))
    if len(unique_values) == 1:
        return unique_values[0]
    return f"当前 shadow 验收输入配方出现 {len(unique_values)} 套，请不要把不同 observation 结果混读"


def _cross_seed_check_status(compare: JsonDict) -> str:
    if not isinstance(compare, dict):
        return "insufficient_history"
    if str(compare.get("status") or "") != "ok":
        return "insufficient_history"
    if int(compare.get("action_changed_count") or 0) > 0:
        return "changed_actions"
    return "unchanged_actions"


def _build_trader_business_readout(stage: str, claim_boundary: str) -> JsonDict:
    if stage == "no_ready_shadow_run":
        return {
            "facts_only": True,
            "headline": "尚无可用 shadow 验收",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称 RL 已具备可卖出交易能力",
            "next_focus": "先补 formal ready run 与最小 shadow 证据",
        }
    if stage == "insufficient_training_evidence":
        return {
            "facts_only": True,
            "headline": "训练证据不足，暂不能做最小 shadow 验收",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称 RL 已学会目标仓位或卖出",
            "next_focus": "先补足 episodes、symbol 覆盖与非塌缩动作分布",
        }
    if stage == "shadow_target_position_only":
        return {
            "facts_only": True,
            "headline": "最小目标仓位闭环已跑通，但卖出证据仍不足",
            "claim_boundary": "当前最多只能宣称已读出目标仓位意图，不能宣称已具备成熟卖出或止盈止损能力",
            "next_focus": "继续补 shadow sell 分布与 eval 卖出执行证据",
        }
    if stage == "shadow_sell_path_observed":
        return {
            "facts_only": True,
            "headline": "已观察到卖出路径，但仍未到成熟交易员验收",
            "claim_boundary": "当前最多只能宣称已出现 shadow+eval 卖出路径，不能等价夸大为成熟交易员验收通过",
            "next_focus": "继续做 baseline/offline_eval 验收，确认扣费后净收益与换手解释性",
        }
    return {
        "facts_only": True,
        "headline": str(stage or "unknown"),
        "claim_boundary": str(claim_boundary or "unknown"),
        "next_focus": "继续补充业务证据后再更新验收口径",
    }


def _build_overall_business_readout(*, traders_total: int, ready_count: int, sell_path_count: int) -> JsonDict:
    if traders_total <= 0:
        return {
            "facts_only": True,
            "headline": "报告中暂无 trader 验收数据",
            "claim_boundary": "当前最多只能作为研究观察，不能宣称学习层已接通",
            "next_focus": "先补 shadow 报告输入与 formal ready run",
        }
    if ready_count <= 0:
        return {
            "facts_only": True,
            "headline": "尚无 trader 达到最小 shadow 验收",
            "claim_boundary": "当前团队层最多只能作为研究观察，不能宣称 RL 学习层已具备可交易价值",
            "next_focus": "先补 formal ready run、episodes 与 symbol 覆盖证据",
        }
    if sell_path_count <= 0:
        return {
            "facts_only": True,
            "headline": "已有最小 shadow 闭环，但卖出路径证据整体仍不足",
            "claim_boundary": "当前团队层最多只能宣称目标仓位意图已可验证，不能宣称已具备成熟卖出能力",
            "next_focus": "优先补 shadow sell 分布与 eval 卖出执行证据",
        }
    if sell_path_count < traders_total:
        return {
            "facts_only": True,
            "headline": "部分 trader 已观察到卖出路径，团队验收仍未完成",
            "claim_boundary": "当前只能按 trader 分开宣称能力，不能把少数 trader 的卖出证据外推到全队",
            "next_focus": "先补齐卖出证据缺口的 trader，再做 baseline 业务验收",
        }
    return {
        "facts_only": True,
        "headline": "报告内 trader 均已观察到卖出路径",
        "claim_boundary": "当前也仍只是卖出路径证据，不等于成熟交易员已业务验收通过",
        "next_focus": "继续做 baseline/offline_eval 与成本后收益验收",
    }


def build_business_acceptance_summary_for_trader(node: JsonDict) -> JsonDict:
    latest = node.get("latest") if isinstance(node.get("latest"), dict) else {}
    cross_seed = (
        node.get("stability_vs_previous_distinct_seed")
        if isinstance(node.get("stability_vs_previous_distinct_seed"), dict)
        else {}
    )
    reasons: list[str] = []
    if not latest:
        stage = "no_ready_shadow_run"
        claim_boundary = "research_observation_only"
        return {
            "facts_only": True,
            "stage": str(stage),
            "claim_boundary": str(claim_boundary),
            "training_evidence_sufficient_for_shadow_verify": False,
            "shadow_sell_distribution_observed": False,
            "eval_sell_execution_observed": False,
            "cross_seed_check_status": _cross_seed_check_status(cross_seed),
            "reasons": ["no_ready_shadow_run"],
            "business_readout": _build_trader_business_readout(stage, claim_boundary),
        }

    eval_profile = latest.get("eval_action_profile") if isinstance(latest.get("eval_action_profile"), dict) else {}
    action_mix = latest.get("action_mix") if isinstance(latest.get("action_mix"), dict) else {}
    action_space_summary = (
        eval_profile.get("action_space_summary")
        if isinstance(eval_profile.get("action_space_summary"), dict)
        else {}
    )
    bucket_usage = (
        eval_profile.get("bucket_action_usage") if isinstance(eval_profile.get("bucket_action_usage"), dict) else {}
    )
    risk_response = (
        eval_profile.get("risk_response_diagnostics")
        if isinstance(eval_profile.get("risk_response_diagnostics"), dict)
        else {}
    )
    buy_execution = (
        eval_profile.get("buy_execution_diagnostics")
        if isinstance(eval_profile.get("buy_execution_diagnostics"), dict)
        else {}
    )
    cash_reserve = (
        eval_profile.get("cash_reserve_diagnostics")
        if isinstance(eval_profile.get("cash_reserve_diagnostics"), dict)
        else {}
    )
    sell_execution = (
        eval_profile.get("sell_execution_diagnostics")
        if isinstance(eval_profile.get("sell_execution_diagnostics"), dict)
        else {}
    )
    episodes_total = int(eval_profile.get("episodes_total") or 0)
    symbol_count = int(latest.get("symbol_count") or 0)
    hold_collapse = bool(eval_profile.get("hold_collapse_suspected")) or bool(
        eval_profile.get("action_collapse_suspected")
    )
    shadow_sell_distribution_observed = int(action_mix.get("sell") or 0) > 0
    eval_sell_execution_observed = float(_try_float(eval_profile.get("sell_rate")) or 0.0) > 0.0
    shadow_snapshot_sell_missing_only = bool(eval_sell_execution_observed and not shadow_sell_distribution_observed)
    training_ready = episodes_total >= 6 and symbol_count > 0 and not hold_collapse

    if episodes_total < 6:
        reasons.append("eval_episodes_insufficient")
    if symbol_count <= 0:
        reasons.append("shadow_symbol_count_zero")
    if hold_collapse:
        reasons.append("action_collapse_suspected")
    if not shadow_sell_distribution_observed:
        reasons.append("shadow_sell_distribution_missing")
    if not eval_sell_execution_observed:
        reasons.append("eval_sell_execution_missing")

    if not training_ready:
        stage = "insufficient_training_evidence"
        claim_boundary = "research_observation_only"
    elif shadow_sell_distribution_observed and eval_sell_execution_observed:
        stage = "shadow_sell_path_observed"
        claim_boundary = "shadow_sell_path_observed_not_full_trader_acceptance"
    else:
        stage = "shadow_target_position_only"
        claim_boundary = "minimum_shadow_closed_loop_only"

    business_readout = _build_trader_business_readout(stage, claim_boundary)
    if stage == "shadow_target_position_only" and shadow_snapshot_sell_missing_only:
        business_readout = dict(business_readout)
        business_readout["note"] = (
            "当前 learning_fields_shadow 只记录 latest snapshot，且由 env.reset() 后的空仓视角生成；"
            "shadow 未出现 sell，不等于训练期完全不会卖。"
        )
    observation_summary = str(latest.get("observation_summary") or "").strip()
    if observation_summary:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), observation_summary)
    action_space_note = _build_action_space_note(action_space_summary if isinstance(action_space_summary, dict) else {})
    if action_space_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), action_space_note)
    bucket_note = _build_bucket_action_usage_note(bucket_usage if isinstance(bucket_usage, dict) else {})
    if bucket_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), bucket_note)
    risk_response_note = _build_risk_response_note(risk_response if isinstance(risk_response, dict) else {})
    if risk_response_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), risk_response_note)
    buy_execution_note = _build_buy_execution_note(buy_execution if isinstance(buy_execution, dict) else {})
    if buy_execution_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), buy_execution_note)
    cash_reserve_note = _build_cash_reserve_note(cash_reserve if isinstance(cash_reserve, dict) else {})
    if cash_reserve_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), cash_reserve_note)
    sell_execution_note = _build_sell_execution_note(sell_execution if isinstance(sell_execution, dict) else {})
    if sell_execution_note:
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), sell_execution_note)

    risk_by_signal = risk_response.get("by_signal") if isinstance(risk_response.get("by_signal"), dict) else {}
    stop_loss_response = (
        risk_by_signal.get("stop_loss") if isinstance(risk_by_signal.get("stop_loss"), dict) else {}
    )
    take_profit_response = (
        risk_by_signal.get("take_profit") if isinstance(risk_by_signal.get("take_profit"), dict) else {}
    )

    return {
        "facts_only": True,
        "stage": str(stage),
        "claim_boundary": str(claim_boundary),
        "training_evidence_sufficient_for_shadow_verify": bool(training_ready),
        "shadow_sell_distribution_observed": bool(shadow_sell_distribution_observed),
        "eval_sell_execution_observed": bool(eval_sell_execution_observed),
        "shadow_snapshot_sell_missing_only": bool(shadow_snapshot_sell_missing_only),
        "action_space_found": bool(action_space_note),
        "action_space_summary_line": action_space_note or None,
        "bucket_action_usage_found": (
            bool(int(bucket_usage.get("configured_bucket_count") or 0) > 0) if isinstance(bucket_usage, dict) else False
        ),
        "bucket_saturation_suspected": bool(bucket_usage.get("bucket_saturation_suspected"))
        if isinstance(bucket_usage, dict)
        else False,
        "bucket_configured_count": int(bucket_usage.get("configured_bucket_count") or 0)
        if isinstance(bucket_usage, dict)
        else 0,
        "bucket_distinct_bucket_count": int(bucket_usage.get("distinct_bucket_count") or 0)
        if isinstance(bucket_usage, dict)
        else 0,
        "bucket_edge_rate": _try_float(bucket_usage.get("edge_bucket_rate")) if isinstance(bucket_usage, dict) else None,
        "bucket_action_usage_note": bucket_note or None,
        "risk_response_observed": bool(risk_response_note),
        "risk_response_summary_line": risk_response_note or None,
        "buy_execution_observed": bool(buy_execution_note),
        "buy_execution_summary_line": buy_execution_note or None,
        "buy_reallocation_observed": bool((_try_float(buy_execution.get("buy_reallocation_fill_count_mean")) or 0.0) > 0.0),
        "buy_fill_ratio_total_mean": _try_float(buy_execution.get("buy_fill_ratio_total_mean"))
        if isinstance(buy_execution, dict)
        else None,
        "buy_reallocation_fill_count_mean": _try_float(buy_execution.get("buy_reallocation_fill_count_mean"))
        if isinstance(buy_execution, dict)
        else None,
        "buy_reallocated_value_total_mean": _try_float(buy_execution.get("buy_reallocated_value_total_mean"))
        if isinstance(buy_execution, dict)
        else None,
        "cash_reserve_observed": bool(cash_reserve_note),
        "cash_reserve_summary_line": cash_reserve_note or None,
        "cash_reserve_ratio_mean": _try_float(cash_reserve.get("cash_reserve_ratio_mean"))
        if isinstance(cash_reserve, dict)
        else None,
        "reserved_cash_target_mean": _try_float(cash_reserve.get("reserved_cash_target_mean"))
        if isinstance(cash_reserve, dict)
        else None,
        "deployable_cash_target_hint_mean": _try_float(cash_reserve.get("deployable_cash_target_hint_mean"))
        if isinstance(cash_reserve, dict)
        else None,
        "sell_execution_observed": bool(sell_execution_note),
        "sell_execution_summary_line": sell_execution_note or None,
        "stop_loss_seen_count": int(stop_loss_response.get("seen_count_total") or 0)
        if isinstance(stop_loss_response, dict)
        else 0,
        "stop_loss_de_risk_rate": _try_float(stop_loss_response.get("de_risk_rate"))
        if isinstance(stop_loss_response, dict)
        else None,
        "stop_loss_adding_risk_rate": _try_float(stop_loss_response.get("adding_risk_rate"))
        if isinstance(stop_loss_response, dict)
        else None,
        "take_profit_seen_count": int(take_profit_response.get("seen_count_total") or 0)
        if isinstance(take_profit_response, dict)
        else 0,
        "take_profit_de_risk_rate": _try_float(take_profit_response.get("de_risk_rate"))
        if isinstance(take_profit_response, dict)
        else None,
        "take_profit_adding_risk_rate": _try_float(take_profit_response.get("adding_risk_rate"))
        if isinstance(take_profit_response, dict)
        else None,
        "cross_seed_check_status": _cross_seed_check_status(cross_seed),
        "reasons": list(reasons),
        "business_readout": business_readout,
    }


def build_business_acceptance_summary_report(summary_by_trader: JsonDict) -> JsonDict:
    by_trader: JsonDict = {}
    traders_total = 0
    ready_count = 0
    sell_path_count = 0
    bucket_saturation_count = 0
    risk_response_count = 0
    buy_reallocation_count = 0
    cash_reserve_count = 0
    traders_with_bucket_saturation_suspected: list[str] = []
    traders_with_risk_response_observed: list[str] = []
    traders_with_buy_reallocation_observed: list[str] = []
    traders_with_cash_reserve_observed: list[str] = []
    traders_with_stop_loss_adding_risk: list[str] = []
    traders_missing_sell_side_evidence: list[str] = []
    traders_with_training_evidence_gap: list[str] = []
    traders_with_eval_sell_but_shadow_snapshot_missing: list[str] = []
    for trader_type, node in (summary_by_trader or {}).items():
        tt = str(trader_type)
        item = build_business_acceptance_summary_for_trader(node if isinstance(node, dict) else {})
        by_trader[tt] = item
        traders_total += 1
        if bool(item.get("training_evidence_sufficient_for_shadow_verify")):
            ready_count += 1
        else:
            traders_with_training_evidence_gap.append(tt)
        if str(item.get("stage") or "") == "shadow_sell_path_observed":
            sell_path_count += 1
        else:
            traders_missing_sell_side_evidence.append(tt)
            if bool(item.get("shadow_snapshot_sell_missing_only")):
                traders_with_eval_sell_but_shadow_snapshot_missing.append(tt)
        if bool(item.get("bucket_saturation_suspected")):
            bucket_saturation_count += 1
            traders_with_bucket_saturation_suspected.append(tt)
        if bool(item.get("risk_response_observed")):
            risk_response_count += 1
            traders_with_risk_response_observed.append(tt)
        if bool(item.get("buy_reallocation_observed")):
            buy_reallocation_count += 1
            traders_with_buy_reallocation_observed.append(tt)
        if bool(item.get("cash_reserve_observed")):
            cash_reserve_count += 1
            traders_with_cash_reserve_observed.append(tt)
        if float(_try_float(item.get("stop_loss_adding_risk_rate")) or 0.0) > 0.0:
            traders_with_stop_loss_adding_risk.append(tt)

    out = {
        "facts_only": True,
        "traders_total": int(traders_total),
        "traders_ready_for_min_shadow_verify": int(ready_count),
        "traders_with_shadow_sell_path_observed": int(sell_path_count),
        "traders_with_risk_response_observed": list(traders_with_risk_response_observed),
        "traders_with_risk_response_observed_count": int(risk_response_count),
        "traders_with_buy_reallocation_observed": list(traders_with_buy_reallocation_observed),
        "traders_with_buy_reallocation_observed_count": int(buy_reallocation_count),
        "traders_with_cash_reserve_observed": list(traders_with_cash_reserve_observed),
        "traders_with_cash_reserve_observed_count": int(cash_reserve_count),
        "traders_with_stop_loss_adding_risk": list(traders_with_stop_loss_adding_risk),
        "traders_with_stop_loss_adding_risk_count": int(len(traders_with_stop_loss_adding_risk)),
        "traders_with_bucket_saturation_suspected": list(traders_with_bucket_saturation_suspected),
        "traders_with_bucket_saturation_suspected_count": int(bucket_saturation_count),
        "traders_missing_sell_side_evidence": list(traders_missing_sell_side_evidence),
        "traders_with_eval_sell_but_shadow_snapshot_missing": list(traders_with_eval_sell_but_shadow_snapshot_missing),
        "traders_with_eval_sell_but_shadow_snapshot_missing_count": int(
            len(traders_with_eval_sell_but_shadow_snapshot_missing)
        ),
        "traders_with_training_evidence_gap": list(traders_with_training_evidence_gap),
        "by_trader": by_trader,
        "business_readout": _build_overall_business_readout(
            traders_total=int(traders_total),
            ready_count=int(ready_count),
            sell_path_count=int(sell_path_count),
        ),
    }
    observation_note = _build_overall_observation_note(summary_by_trader)
    if observation_note:
        business_readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        business_readout = dict(business_readout)
        business_readout["note"] = _append_note(business_readout.get("note"), observation_note)
        out["business_readout"] = business_readout
    if traders_with_eval_sell_but_shadow_snapshot_missing:
        readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        if readout:
            readout = dict(readout)
            readout["note"] = _append_note(
                readout.get("note"),
                f"其中 {len(traders_with_eval_sell_but_shadow_snapshot_missing)} 个 trader 已观察到 eval 卖出执行，"
                "但 latest shadow snapshot 仍未出现 sell；这更像 snapshot 口径偏保守，不能直接等价为完全不会卖。",
            )
            out["business_readout"] = readout
    if traders_with_bucket_saturation_suspected:
        readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        if readout:
            readout = dict(readout)
            readout["note"] = _append_note(
                readout.get("note"),
                f"疑似桶位贴边的 trader={','.join(traders_with_bucket_saturation_suspected)}；可优先评估是否进入 D1-V2 更细桶位。",
            )
            out["business_readout"] = readout
    if traders_with_stop_loss_adding_risk:
        readout = out.get("business_readout") if isinstance(out.get("business_readout"), dict) else {}
        if readout:
            readout = dict(readout)
            readout["note"] = _append_note(
                readout.get("note"),
                f"止损压力下仍出现逆势加仓的 trader={','.join(traders_with_stop_loss_adding_risk)}；需优先复核风险响应质量。",
            )
            out["business_readout"] = readout
    return out
