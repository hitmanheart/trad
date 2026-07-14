"""
文件路径：zservices/market_env/validation_report_probability_confidence_review_helpers.py
文件名：validation_report_probability_confidence_review_helpers.py
文件职责：承接 validation_report_probability_confidence 中低置信明细与置信稳定轴后段只读函数簇，保持 legacy 命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from zservices.market_env.validation_report_utils import _mean_if_present, _safe_float

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def build_low_confidence_high_position_detail(
    *,
    group: pd.DataFrame,
    low_confidence_high_position: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
    rsi_move: pd.Series,
) -> JsonDict:
    sample_count = int(len(group))
    low_confidence_high_position_count = int(low_confidence_high_position.sum())
    if low_confidence_high_position_count <= 0:
        return {
            "status": "not_enough_low_confidence_high_position_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "low_confidence_high_position_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_low_confidence_high_position": {},
            "candidate_read_counts": {},
            "dominant_low_confidence_high_position_read": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    transition_risk = low_confidence_high_position & (turn_context | rsi_move)
    consolidation_like = (
        low_confidence_high_position
        & ~turn_context
        & ~short_run_context
        & ~rsi_move
    )
    breakdown_counts = {
        "low_confidence_high_position_with_turn_context": int(
            (low_confidence_high_position & turn_context).sum()
        ),
        "low_confidence_high_position_with_rsi_move": int(
            (low_confidence_high_position & rsi_move).sum()
        ),
        "low_confidence_high_position_with_turn_context_and_rsi_move": int(
            (low_confidence_high_position & turn_context & rsi_move).sum()
        ),
        "low_confidence_high_position_with_short_run_context": int(
            (low_confidence_high_position & short_run_context).sum()
        ),
        "low_confidence_high_position_transition_risk_like": int(transition_risk.sum()),
        "low_confidence_high_position_consolidation_like": int(consolidation_like.sum()),
    }
    candidate_read_counts = {
        "low_confidence_high_position_transition_risk_neutral": int(transition_risk.sum()),
        "low_confidence_high_position_turn_risk_neutral": int(
            (low_confidence_high_position & turn_context).sum()
        ),
        "low_confidence_high_position_momentum_shift_neutral": int(
            (low_confidence_high_position & rsi_move).sum()
        ),
        "low_confidence_high_position_consolidation_neutral": int(consolidation_like.sum()),
    }
    dominant_read = max(
        candidate_read_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    detail_group = group.loc[low_confidence_high_position]
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "low_confidence_high_position_count": low_confidence_high_position_count,
        "market_env_confidence_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "market_env_confidence",
        ),
        "rsi_5d_change_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "rsi_5d_change",
        ),
        "drawdown_from_60d_high_mean_within_low_confidence_high_position": _mean_if_present(
            detail_group,
            "drawdown_from_60d_high",
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_low_confidence_high_position": {
            key: float(value / low_confidence_high_position_count)
            for key, value in breakdown_counts.items()
        },
        "candidate_read_counts": candidate_read_counts,
        "candidate_read_rates_within_low_confidence_high_position": {
            key: float(value / low_confidence_high_position_count)
            for key, value in candidate_read_counts.items()
        },
        "dominant_low_confidence_high_position_read": dominant_read,
        "business_question": "低置信高位 medium neutral 更像高位盘整，还是变盘前震荡。",
        "human_read": (
            "低置信高位子画像：若 transition_risk_like 高，更像变盘前震荡；"
            "若 consolidation_like 高，才更像高位盘整。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def build_low_confidence_neutral_boundary_detail(
    *,
    group: pd.DataFrame,
    volatility_state: pd.Series,
    low_confidence: pd.Series,
    turn_context: pd.Series,
    short_run_context: pd.Series,
) -> JsonDict:
    sample_count = int(len(group))
    low_confidence_count = int(low_confidence.sum())
    if low_confidence_count <= 0:
        return {
            "status": "not_enough_low_confidence_samples",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "sample_count": sample_count,
            "low_confidence_count": 0,
            "breakdown_counts": {},
            "breakdown_rates_within_low_confidence": {},
            "dominant_low_confidence_subreason": None,
            "must_not_read_as": [
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    medium_volatility = volatility_state.eq("medium")
    low_volatility = volatility_state.eq("low")
    isolated_low_confidence = low_confidence & ~medium_volatility & ~turn_context & ~short_run_context
    breakdown_counts = {
        "low_confidence_with_medium_volatility": int((low_confidence & medium_volatility).sum()),
        "low_confidence_with_low_volatility_state": int((low_confidence & low_volatility).sum()),
        "low_confidence_with_turn_context": int((low_confidence & turn_context).sum()),
        "low_confidence_with_short_run_context": int((low_confidence & short_run_context).sum()),
        "low_confidence_with_medium_volatility_and_turn_context": int(
            (low_confidence & medium_volatility & turn_context).sum()
        ),
        "isolated_low_confidence_without_medium_turn_or_short_run": int(isolated_low_confidence.sum()),
    }
    dominant_low_confidence_subreason = max(
        breakdown_counts.items(),
        key=lambda item: (int(item[1]), str(item[0])),
    )[0]
    confidence = (
        pd.to_numeric(group.loc[low_confidence, "market_env_confidence"], errors="coerce").dropna()
        if "market_env_confidence" in group.columns
        else pd.Series(dtype=float)
    )
    return {
        "status": "candidate_observing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "sample_count": sample_count,
        "low_confidence_count": low_confidence_count,
        "market_env_confidence_mean_within_low_confidence": (
            float(confidence.mean()) if not confidence.empty else None
        ),
        "market_env_confidence_median_within_low_confidence": (
            float(confidence.median()) if not confidence.empty else None
        ),
        "breakdown_counts": breakdown_counts,
        "breakdown_rates_within_low_confidence": {
            key: float(value / low_confidence_count) for key, value in breakdown_counts.items()
        },
        "dominant_low_confidence_subreason": dominant_low_confidence_subreason,
        "human_read": "低置信样本内部拆解：看它是不是主要叠加 medium 波动、转折上下文或短状态段。",
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _driver_level(rate: float | None) -> str:
    if rate is None:
        return "evidence_gap"
    if rate >= 0.70:
        return "P0"
    if rate >= 0.45:
        return "P1"
    if rate >= 0.20:
        return "P2"
    return "observe"


def _consensus_pair_rows(rows: list[object], *, pair_key: str = "pair") -> JsonRows:
    out: JsonRows = []
    total = 0
    for row in rows:
        source_row = _as_dict(row)
        if not source_row:
            continue
        count_value = _safe_float(source_row.get("sample_count"))
        count = int(count_value or 0)
        if count <= 0:
            continue
        total += count
    for row in rows:
        source_row = _as_dict(row)
        if not source_row:
            continue
        count_value = _safe_float(source_row.get("sample_count"))
        count = int(count_value or 0)
        if count <= 0:
            continue
        out.append(
            {
                pair_key: str(source_row.get(pair_key) or source_row.get("pair") or ""),
                "sample_count": count,
                "sample_share_within_listed_flat_pairs": float(count / total)
                if total > 0
                else None,
            }
        )
    return out


def _build_confidence_stability_axis_funnel_review(report: Mapping[str, object]) -> JsonDict:
    summary = _as_dict(report.get("summary"))
    confidence = _as_dict(report.get("confidence_system_review"))
    axis_priority = _as_dict(report.get("market_env_axis_accuracy_priority_review"))
    by_index = _as_list(confidence.get("by_index"))
    probability_driver_counts = _as_dict(confidence.get("probability_compression_driver_counts"))
    raw_index_count = confidence.get("index_count")
    parsed_index_count = _safe_float(raw_index_count)
    index_count = int(parsed_index_count) if raw_index_count and parsed_index_count is not None else len(by_index)
    trace_gap_count = int(_safe_float(probability_driver_counts.get("probability_trace_incomplete")) or 0)
    trace_gap_rate = float(trace_gap_count / index_count) if index_count > 0 else None
    p90_mean = _safe_float(confidence.get("p90_mean"))
    compressed_rate = 1.0 if p90_mean is not None and p90_mean < 0.40 else 0.0 if p90_mean is not None else None
    raw_low_rate = _safe_float(confidence.get("lt_validation_threshold_rate_mean"))
    calibrated_low_rate = _safe_float(confidence.get("calibrated_low_confidence_rate_mean"))
    short_run_rate = _safe_float(summary.get("label_quality_short_run_le_2d_rate_mean"))

    def _mean_row_metric(key: str) -> float | None:
        values: list[float] = []
        for row in by_index:
            if not isinstance(row, dict):
                continue
            parsed = _safe_float(row.get(key))
            if parsed is not None:
                values.append(float(parsed))
        return float(np.mean(values)) if values else None

    semantic_mismatch_rate = _mean_row_metric("low_confidence_semantic_mismatch_rate")
    medium_volatility_rate = _mean_row_metric("low_confidence_medium_volatility_rate")
    turn_overlap_rate = _mean_row_metric("low_confidence_turn_overlap_rate")
    short_run_context_rate = _mean_row_metric("low_confidence_short_run_context_rate")
    isolated_low_confidence_rate = _mean_row_metric("isolated_low_confidence_rate")
    probability_flat_rate = _safe_float(confidence.get("probability_flat_distribution_rate_mean"))

    driver_specs = [
        (
            "source_traceability_gap",
            trace_gap_rate,
            "daily facts 缺少逐行 prediction_source 或 probability_distribution，无法区分模型概率低还是 fallback 低。",
            "先补或等待 facts-only trace 字段刷新，再判断概率来源。",
        ),
        (
            "compressed_confidence_distribution",
            compressed_rate,
            "置信度分布整体压在低位，p90 仍低于实践阈值附近。",
            "复核模型概率形态和置信度校准，不直接改交易阈值。",
        ),
        (
            "low_confidence_semantic_mismatch",
            semantic_mismatch_rate,
            "低置信样本同时出现 MarketEnv 标签与 K 线语义代理错配。",
            "优先回到标签语义边界和趋势/波动轴错配分析。",
        ),
        (
            "low_confidence_medium_volatility_boundary",
            medium_volatility_rate,
            "低置信样本大量叠加 medium 波动，说明低波/中波边界可能不清。",
            "回到波动轴和 low_volatility 边界，只做 research-only。",
        ),
        (
            "low_confidence_turn_context",
            turn_overlap_rate,
            "低置信样本叠加真实转折附近上下文。",
            "与 transition_axis 误报漏报一起复核，不能当买卖信号。",
        ),
        (
            "short_state_run_instability",
            short_run_rate,
            "MarketEnv 状态短段比例偏高，环境标签频繁跳变。",
            "复核平滑候选的收益和漏拐点代价，不直接替换正式标签。",
        ),
        (
            "low_confidence_short_run_overlap",
            short_run_context_rate,
            "低置信样本同时位于短状态段，说明不稳定和低置信重叠。",
            "优先解释状态跳变来源，再讨论是否进入候选输入观察。",
        ),
        (
            "isolated_low_confidence",
            isolated_low_confidence_rate,
            "低置信不叠加错配、转折、medium 波动或短状态段，可能偏置信度校准自身问题。",
            "若占比高，再做单独校准审计；占比低则先修叠加主因。",
        ),
        (
            "flat_probability_shape",
            probability_flat_rate,
            "模型概率向量 top2 margin 偏小或接近均匀。",
            "仅在 probability trace 完整时复核概率过平标签组合。",
        ),
    ]
    driver_rows = [
        {
            "driver_id": driver_id,
            "driver_rate": rate,
            "priority_level": _driver_level(rate),
            "human_read": human_read,
            "recommended_probe": recommended_probe,
        }
        for driver_id, rate, human_read, recommended_probe in driver_specs
    ]
    driver_tie_breaker = {driver_id: idx for idx, (driver_id, *_rest) in enumerate(driver_specs)}
    sorted_driver_rows = sorted(
        driver_rows,
        key=lambda item: (
            item.get("driver_rate") is None,
            -float(item.get("driver_rate") or 0.0),
            int(driver_tie_breaker.get(str(item.get("driver_id") or ""), 999)),
        ),
    )
    priority_order = [
        str(row.get("driver_id"))
        for row in sorted_driver_rows
    ]
    by_index_rows = [
        {
            "index_symbol": row.get("index_symbol"),
            "lt_validation_threshold_rate": row.get("lt_validation_threshold_rate"),
            "main_driver": row.get("main_driver"),
            "probability_compression_driver": row.get("probability_compression_driver"),
            "low_confidence_semantic_mismatch_rate": row.get("low_confidence_semantic_mismatch_rate"),
            "low_confidence_medium_volatility_rate": row.get("low_confidence_medium_volatility_rate"),
            "low_confidence_turn_overlap_rate": row.get("low_confidence_turn_overlap_rate"),
            "low_confidence_short_run_context_rate": row.get("low_confidence_short_run_context_rate"),
            "isolated_low_confidence_rate": row.get("isolated_low_confidence_rate"),
        }
        for row in by_index
        if isinstance(row, dict)
    ]
    return {
        "review_version": "confidence_stability_axis_funnel_review_v1",
        "status": "candidate_observing" if driver_rows else "no_data",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_axis": "confidence_stability_axis",
        "source_axis_recommended": axis_priority.get("recommended_next_axis") == "confidence_stability_axis",
        "source_metrics": {
            "low_confidence_rate_mean": raw_low_rate,
            "calibrated_low_confidence_rate_mean": calibrated_low_rate,
            "p90_mean": p90_mean,
            "label_quality_short_run_le_2d_rate_mean": short_run_rate,
        },
        "driver_rows": sorted_driver_rows,
        "priority_order": priority_order,
        "recommended_next_probe": priority_order[0] if priority_order else "",
        "by_index": by_index_rows,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该漏斗只用于拆低置信和短状态段主因；"
            "driver_rate 高代表优先调查，不代表交易收益或正式接线资格。"
        ),
        "must_not_read_as": [
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _build_confidence_stability_axis_repair_strategy_review(report: Mapping[str, object]) -> JsonDict:
    funnel = _as_dict(report.get("confidence_stability_axis_funnel_review"))
    confidence = _as_dict(report.get("confidence_system_review"))
    trace = _as_dict(report.get("source_traceability_gap_review"))
    five_axis = _as_dict(report.get("market_env_five_axis_acceptance_review"))
    breadth = _as_dict(report.get("market_breadth_confirmation"))
    market_sector = _as_dict(report.get("market_sector_state_framework_review"))
    driver_rows = _as_list(funnel.get("driver_rows"))
    driver_by_id: dict[str, JsonDict] = {}
    for row in driver_rows:
        source_row = _as_dict(row)
        driver_id = str(source_row.get("driver_id") or "")
        if driver_id:
            driver_by_id[driver_id] = source_row

    def _driver_rate(driver_id: str) -> float | None:
        row = _as_dict(driver_by_id.get(driver_id))
        return _safe_float(row.get("driver_rate")) if row else None

    def _max_driver_rate(driver_ids: list[str]) -> float | None:
        values = [_driver_rate(driver_id) for driver_id in driver_ids]
        parsed = [float(value) for value in values if value is not None]
        return float(max(parsed)) if parsed else None

    trace_status = str(trace.get("status") or "")
    trace_evidence_rate = _safe_float(trace.get("missing_trace_index_count"))
    trace_index_count = int(_safe_float(trace.get("index_count")) or 0)
    if trace_evidence_rate is not None and trace_index_count > 0:
        trace_evidence_rate = float(trace_evidence_rate / trace_index_count)
    breadth_signal = str(breadth.get("crosscheck_signal") or "").upper()
    sector_crosscheck = _as_dict(market_sector.get("sector_breadth_crosscheck"))
    sector_signal = str(sector_crosscheck.get("crosscheck_signal") or "").upper()
    auxiliary_signal_set = {breadth_signal, sector_signal}
    if "RED" in auxiliary_signal_set:
        auxiliary_evidence_rate = 1.0
    elif "YELLOW" in auxiliary_signal_set:
        auxiliary_evidence_rate = 0.5
    elif breadth or market_sector:
        auxiliary_evidence_rate = 0.0
    else:
        auxiliary_evidence_rate = None
    dimension_specs: JsonRows = [
        {
            "dimension_id": "data_traceability",
            "source_driver_ids": ["source_traceability_gap"],
            "evidence_rate": trace_evidence_rate
            if trace_evidence_rate is not None
            else _driver_rate("source_traceability_gap"),
            "repair_method": "先确认 daily facts 是否逐行带 prediction_source 和 probability_distribution；trace 不完整时禁止调模型参数。",
            "what_to_validate_next": "用 source_traceability_gap_review 看缺口指数数、概率向量可用率和刷新状态。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "probability_calibration",
            "source_driver_ids": ["compressed_confidence_distribution", "flat_probability_shape"],
            "evidence_rate": _max_driver_rate(
                ["compressed_confidence_distribution", "flat_probability_shape"]
            ),
            "repair_method": "先做概率校准和概率形态复核，判断是不是概率整体压平；不直接降低交易阈值。",
            "what_to_validate_next": "看 p90、低置信率、校准后低置信率、flat distribution rate 是否跨指数稳定。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "label_semantic_boundary",
            "source_driver_ids": ["low_confidence_semantic_mismatch"],
            "evidence_rate": _driver_rate("low_confidence_semantic_mismatch"),
            "repair_method": "回到趋势轴/波动轴语义边界，拆清标签在表达趋势、波动还是置信不足。",
            "what_to_validate_next": "复核错配窗口和样本，确认不是单一年份或单一指数造成。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "volatility_boundary",
            "source_driver_ids": ["low_confidence_medium_volatility_boundary"],
            "evidence_rate": _driver_rate("low_confidence_medium_volatility_boundary"),
            "repair_method": "只读复核低波/中波/高波边界，避免 low_volatility 继续吸收趋势和低置信样本。",
            "what_to_validate_next": "检查 medium 波动重叠、low_volatility 边界 rows 和历史窗口稳定性。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "transition_context",
            "source_driver_ids": ["low_confidence_turn_context"],
            "evidence_rate": _driver_rate("low_confidence_turn_context"),
            "repair_method": "把临近变盘上下文交给转折轴解释，避免用低置信本身当买卖信号。",
            "what_to_validate_next": "继续看转折轴漏报、误报画像和低置信转折重叠率。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "state_stability",
            "source_driver_ids": ["short_state_run_instability", "low_confidence_short_run_overlap"],
            "evidence_rate": _max_driver_rate(
                ["short_state_run_instability", "low_confidence_short_run_overlap"]
            ),
            "repair_method": "复核短状态段和频繁跳变来源；任何平滑候选都必须同时验证是否漏掉拐点。",
            "what_to_validate_next": "看短状态段比例、flip rate、平滑后语义一致率和转折捕获代价。",
            "uses_auxiliary_data": False,
        },
        {
            "dimension_id": "auxiliary_market_sector_moneyflow_evidence",
            "source_driver_ids": [],
            "evidence_rate": auxiliary_evidence_rate,
            "repair_method": "涨跌家数、市场宽度、SectorEnv、资金数据先做 validation-only 旁证，不直接进模型。",
            "what_to_validate_next": "只验证 MarketEnv 方向是否被市场宽度和 governed-safe 板块状态确认。",
            "uses_auxiliary_data": True,
        },
    ]
    repair_rows: JsonRows = []
    for spec in dimension_specs:
        evidence_rate = _safe_float(spec.get("evidence_rate"))
        repair_rows.append(
            {
                "dimension_id": spec["dimension_id"],
                "priority_level": _driver_level(evidence_rate),
                "evidence_rate": evidence_rate,
                "source_driver_ids": spec["source_driver_ids"],
                "repair_method": spec["repair_method"],
                "what_to_validate_next": spec["what_to_validate_next"],
                "uses_auxiliary_data": spec["uses_auxiliary_data"],
                "model_change_allowed_now": False,
                "formal_ready": False,
            }
        )
    recommended_sequence = sorted(
        repair_rows,
        key=lambda row: (
            row.get("evidence_rate") is None,
            -float(_safe_float(row.get("evidence_rate")) or 0.0),
            str(row.get("dimension_id") or ""),
        ),
    )
    status = (
        "repair_route_observing"
        if repair_rows and trace_status != "no_data"
        else "no_data"
    )
    return {
        "review_version": "confidence_stability_axis_repair_strategy_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "置信稳定轴低置信和短状态段应先从哪条路线修，避免继续钻单一子桶。",
        "source_reviews": {
            "confidence_stability_axis_funnel_review": funnel.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "source_traceability_gap_review": trace.get("review_version"),
            "market_env_five_axis_acceptance_review": five_axis.get("review_version"),
            "market_breadth_confirmation": breadth.get("review_version"),
            "market_sector_state_framework_review": market_sector.get("review_version"),
        },
        "repair_dimension_rows": repair_rows,
        "recommended_repair_sequence": [
            {
                "dimension_id": row.get("dimension_id"),
                "priority_level": row.get("priority_level"),
                "evidence_rate": row.get("evidence_rate"),
                "next_validation": row.get("what_to_validate_next"),
            }
            for row in recommended_sequence
        ],
        "auxiliary_data_policy": {
            "validation_only": True,
            "allowed_auxiliary_sources": [
                "market_breadth",
                "advance_decline",
                "sector_env_governed_safe_evidence",
                "moneyflow_shadow_or_research_evidence",
            ],
            "direct_model_feature_change_now": False,
            "direct_rl_observation_change_now": False,
            "direct_trading_or_position_change_now": False,
            "human_read": "旁证只用来判断 MarketEnv/SectorEnv 表达是否真实，不替代本轴准确性验收。",
        },
        "model_change_policy": {
            "current_model_change_allowed": False,
            "current_parameter_tuning_allowed": False,
            "current_training_target_change_allowed": False,
            "promotion_condition": (
                "只有修复维度被历史窗口、跨指数和旁证稳定支持后，才另起 feature/label/model 契约。"
            ),
            "fallback_read": "degraded read 若出现只能视为业务能力不可靠证据，不得用来包装成可交易能力。",
            "fallback_read_semantics": "readback_only_unreliable_capability_signal",
            "fallback_read_human_read": "这里的 degraded read 只是只读告警，表示能力不可靠，不代表可交易降级方案。",
        },
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该读板是修复路线图，不是模型修复结果；它把低置信拆成可验收的几条主因，"
            "下一步应按 evidence_rate 和业务边界逐项做只读验证。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_confidence_probability_trace_precheck_review(report: Mapping[str, object]) -> JsonDict:
    trace = _as_dict(report.get("source_traceability_gap_review"))
    confidence = _as_dict(report.get("confidence_system_review"))
    repair = _as_dict(report.get("confidence_stability_axis_repair_strategy_review"))
    trace_rows = _as_list(trace.get("by_index"))
    trace_by_symbol: dict[str, JsonDict] = {}
    for row in trace_rows:
        source_row = _as_dict(row)
        symbol = str(source_row.get("index_symbol") or "")
        if symbol:
            trace_by_symbol[symbol] = source_row
    confidence_rows = _as_list(confidence.get("by_index"))
    by_index: JsonRows = []
    non_model_source_count = 0
    non_prediction_source_count = 0
    total_source_count = 0
    total_prediction_source_count = 0
    model_count = 0
    for row in confidence_rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("index_symbol") or "")
        trace_row = _as_dict(trace_by_symbol.get(symbol))
        source_distribution = _as_dict(trace_row.get("prediction_source_distribution"))
        row_total = 0
        row_non_model_source = 0
        row_non_prediction_source = 0
        row_model = 0
        for source, count in source_distribution.items():
            parsed_count = int(_safe_float(count) or 0)
            row_total += parsed_count
            source_text = str(source or "")
            if source_text == "model_predict_proba":
                row_model += parsed_count
            elif source_text.endswith("_no_prediction") or source_text == "insufficient_lookback_no_prediction":
                row_non_prediction_source += parsed_count
            else:
                row_non_model_source += parsed_count
        non_model_source_count += row_non_model_source
        non_prediction_source_count += row_non_prediction_source
        model_count += row_model
        total_source_count += row_total
        row_prediction_total = row_model + row_non_model_source
        total_prediction_source_count += row_prediction_total
        by_index.append(
            {
                "index_symbol": symbol,
                "trace_status": trace_row.get("status"),
                "missing_trace_columns": trace_row.get("missing_trace_columns") or [],
                "probability_distribution_available_rate": trace_row.get(
                    "probability_distribution_available_rate"
                ),
                "prediction_source_distribution": source_distribution,
                "non_model_prediction_source_rate": (
                    float(row_non_model_source / row_prediction_total)
                    if row_prediction_total
                    else None
                ),
                "non_prediction_source_rate": (
                    float(row_non_prediction_source / row_total) if row_total else None
                ),
                "model_predict_proba_sample_rate": float(row_model / row_total) if row_total else None,
                "probability_compression_driver": row.get("probability_compression_driver"),
                "probability_top2_margin_mean": row.get("probability_top2_margin_mean"),
                "probability_normalized_entropy_mean": row.get(
                    "probability_normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": row.get(
                    "probability_flat_distribution_rate"
                ),
                "p90": row.get("p90"),
                "lt_validation_threshold_rate": row.get("lt_validation_threshold_rate"),
                "calibrated_low_confidence_rate": row.get(
                    "calibrated_low_confidence_rate"
                ),
            }
        )

    raw_index_count = trace.get("index_count")
    parsed_index_count = _safe_float(raw_index_count)
    index_count = int(parsed_index_count) if raw_index_count and parsed_index_count is not None else len(by_index)
    missing_trace_count = int(_safe_float(trace.get("missing_trace_index_count")) or 0)
    trace_complete = bool(index_count > 0 and missing_trace_count == 0)
    non_model_source_rate = (
        float(non_model_source_count / total_prediction_source_count)
        if total_prediction_source_count
        else None
    )
    model_rate = float(model_count / total_source_count) if total_source_count else None
    flat_rate = _safe_float(confidence.get("probability_flat_distribution_rate_mean"))
    entropy = _safe_float(confidence.get("probability_normalized_entropy_mean"))
    top2_margin = _safe_float(confidence.get("probability_top2_margin_mean"))
    p90 = _safe_float(confidence.get("p90_mean"))
    driver_counts = _as_dict(confidence.get("probability_compression_driver_counts"))
    model_flat_count = int(_safe_float(driver_counts.get("model_probability_flat_or_ambiguous")) or 0)
    if index_count <= 0:
        status = "no_data"
        recommended_next_step = "先确认 MarketEnv validation 是否成功读到指数 daily facts。"
    elif not trace_complete:
        status = "blocked_by_source_trace_gap"
        recommended_next_step = "先刷新或补齐 daily facts 的 prediction_source 与 probability_distribution，再谈概率校准。"
    elif non_model_source_rate is not None and non_model_source_rate > 0:
        status = "trace_complete_with_non_model_source_warning"
        recommended_next_step = "先把非模型预测来源行当作不可校准状态隔离统计，不能把它读成正常模型低置信。"
    elif model_flat_count > 0 or (flat_rate is not None and flat_rate >= 0.50):
        status = "trace_complete_probability_calibration_observing"
        recommended_next_step = "可以继续做概率过平校准复核，但仍只限 validation-only，不改模型或交易阈值。"
    else:
        status = "trace_complete_probability_shape_observing"
        recommended_next_step = "trace 已完整，概率过平不是当前最强证据；继续按修复路线排序看标签语义或波动边界。"

    return {
        "review_version": "confidence_probability_trace_precheck_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "当前是先补 daily facts 来源/概率向量，还是可以继续做概率过平校准复核。",
        "source_reviews": {
            "source_traceability_gap_review": trace.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "confidence_stability_axis_repair_strategy_review": repair.get("review_version"),
        },
        "trace_gate": {
            "status": trace.get("status"),
            "index_count": index_count,
            "complete_index_count": trace.get("complete_index_count"),
            "missing_trace_index_count": missing_trace_count,
            "probability_distribution_available_rate_mean": trace.get(
                "probability_distribution_available_rate_mean"
            ),
            "trace_complete_enough_for_probability_review": trace_complete,
        },
        "probability_calibration_read": {
            "p90_mean": p90,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_compression_driver_counts": driver_counts,
            "calibration_review_allowed_now": trace_complete
            and not (non_model_source_rate is not None and non_model_source_rate > 0),
            "model_change_allowed_now": False,
            "threshold_change_allowed_now": False,
        },
        "non_model_prediction_source_policy_read": {
            "non_model_prediction_source_count": int(non_model_source_count),
            "non_prediction_source_count": int(non_prediction_source_count),
            "model_predict_proba_sample_count": int(model_count),
            "known_source_sample_count": int(total_source_count),
            "known_prediction_source_sample_count": int(total_prediction_source_count),
            "non_model_prediction_source_rate": non_model_source_rate,
            "non_prediction_source_rate": (
                float(non_prediction_source_count / total_source_count)
                if total_source_count
                else None
            ),
            "model_predict_proba_sample_rate": model_rate,
            "business_position": (
                "非模型预测来源只能视为不可校准或低可靠证据；正式消费者只能降级、阻断或人工复核，"
                "不得把它包装成正常 MarketEnv 信号。"
            ),
            "non_model_source_counts_as_model_confidence": False,
        },
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "该预检只决定下一步调查顺序；trace 不完整时停止概率校准解读，"
            "非模型预测来源出现时按可靠性问题处理。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _build_confidence_probability_flatness_calibration_review(report: Mapping[str, object]) -> JsonDict:
    precheck = _as_dict(report.get("confidence_probability_trace_precheck_review"))
    confidence = _as_dict(report.get("confidence_system_review"))
    acceptance = _as_dict(report.get("market_env_five_axis_acceptance_review"))
    transition = _as_dict(report.get("transition_axis_weak_label_review"))
    trace_gate = _as_dict(precheck.get("trace_gate"))
    non_model_source_read = _as_dict(precheck.get("non_model_prediction_source_policy_read"))
    probability_read = _as_dict(precheck.get("probability_calibration_read"))
    trace_complete = bool(trace_gate.get("trace_complete_enough_for_probability_review"))
    non_model_source_rate = (
        _safe_float(non_model_source_read.get("non_model_prediction_source_rate")) or 0.0
    )
    flat_rate = _safe_float(probability_read.get("probability_flat_distribution_rate_mean"))
    top2_margin = _safe_float(probability_read.get("probability_top2_margin_mean"))
    entropy = _safe_float(probability_read.get("probability_normalized_entropy_mean"))
    p90 = _safe_float(probability_read.get("p90_mean"))
    ece_proxy = _safe_float(confidence.get("confidence_ece_proxy_mean"))
    low_confidence_rate = _safe_float(confidence.get("calibrated_low_confidence_rate_mean"))
    driver_counts = _as_dict(probability_read.get("probability_compression_driver_counts"))
    top_label_rows = _consensus_pair_rows(
        _as_list(confidence.get("flat_probability_top_label_pair_consensus")),
        pair_key="pair",
    )
    semantic_pair_rows = _consensus_pair_rows(
        _as_list(confidence.get("flat_probability_top1_semantic_proxy_pair_consensus")),
        pair_key="pair",
    )
    top_pair_sample_count = sum(
        int(_safe_float(row.get("sample_count")) or 0) for row in top_label_rows[:3]
    )
    semantic_pair_sample_count = sum(
        int(_safe_float(row.get("sample_count")) or 0) for row in semantic_pair_rows[:3]
    )
    model_flat_votes = int(_safe_float(driver_counts.get("model_probability_flat_or_ambiguous")) or 0)
    index_count = int(_safe_float(confidence.get("index_count")) or 0)
    transition_denoise = _as_dict(transition.get("denoise_policy_review"))
    transition_confirmation = _as_dict(transition_denoise.get("transition_confirmation_condition_read"))
    transition_boundary = _as_dict(transition_denoise.get("low_volatility_low_confidence_boundary_review"))
    axis_routing = _as_dict(transition_boundary.get("axis_routing_read"))
    formal_blocker = _as_dict(transition_confirmation.get("formal_blocker_read"))
    owner_axis = str(axis_routing.get("recommended_owner_axis") or "")
    active_blockers = [
        str(item)
        for item in _as_list(formal_blocker.get("active_blockers"))
        if str(item)
    ]
    boundary_share = _safe_float(
        transition_boundary.get("low_volatility_low_confidence_medium_share")
    )
    business_tradeoff_read = _as_dict(transition_confirmation.get("business_tradeoff_read"))
    transition_fp_rate = _safe_float(
        business_tradeoff_read.get("false_positive_rate_delta_vs_raw")
    )
    probability_boundary_support = bool(
        owner_axis == "confidence_stability_axis"
        and "low_volatility_low_confidence_boundary" in active_blockers
        and (
            (flat_rate is not None and flat_rate >= 0.50)
            or (top2_margin is not None and top2_margin < 0.08)
            or (entropy is not None and entropy >= 0.60)
        )
    )
    transition_false_positive_probability_boundary_read = {
        "status": (
            "probability_boundary_likely_rootcause"
            if probability_boundary_support
            else "transition_boundary_not_explained_by_probability_flatness"
            if owner_axis
            else "no_transition_boundary_routing"
        ),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "source_reviews": {
            "transition_axis_weak_label_review": transition.get("axis_version"),
            "transition_confirmation_condition_read": transition_confirmation.get("read_version"),
            "low_volatility_low_confidence_boundary_review": transition_boundary.get("review_version"),
        },
        "transition_boundary_read": {
            "recommended_owner_axis": owner_axis or None,
            "recommended_no_write_action": axis_routing.get("recommended_no_write_action"),
            "active_formal_blockers": active_blockers,
            "low_volatility_low_confidence_medium_share": boundary_share,
            "false_positive_rate_delta_vs_raw": transition_fp_rate,
        },
        "probability_shape_read": {
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "confidence_ece_proxy_mean": ece_proxy,
            "calibrated_low_confidence_rate_mean": low_confidence_rate,
        },
        "rootcause_read": (
            "低波低置信转折误报更像概率边界/置信稳定问题，下一步应先修概率过平和 top2 margin。"
            if probability_boundary_support
            else "当前证据不足以把转折误报归因到概率过平；继续保留转折确认条件只读复核。"
        ),
        "recommended_no_write_action": (
            "repair_probability_flatness_and_top2_margin_before_transition_formalization"
            if probability_boundary_support
            else "keep_transition_confirmation_condition_review"
        ),
        "formal_consumers": [],
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }

    if index_count <= 0:
        status = "no_data"
        recommended_next_step = "先确认 MarketEnv validation 是否读到指数 facts。"
    elif not trace_complete:
        status = "blocked_by_trace_gap"
        recommended_next_step = "先补齐 daily facts 来源和概率向量；trace 不完整时不解释概率校准。"
    elif non_model_source_rate > 0:
        status = "blocked_by_non_model_source_reliability"
        recommended_next_step = "先隔离非模型预测来源；它不能作为模型概率校准样本。"
    elif flat_rate is not None and flat_rate >= 0.50:
        status = "flat_probability_boundary_review_needed"
        recommended_next_step = "优先做标签边界和概率校准只读复核；暂不改模型、阈值或交易链路。"
    else:
        status = "probability_shape_not_primary_blocker"
        recommended_next_step = "概率过平不是当前主因；回到五轴优先级看标签语义、位置或转折。"

    total_top_label_sample_count = sum(
        int(_safe_float(row.get("sample_count")) or 0) for row in top_label_rows
    )
    total_semantic_pair_sample_count = sum(
        int(_safe_float(row.get("sample_count")) or 0) for row in semantic_pair_rows
    )
    dominant_flatness_drivers: JsonRows = [
        {
            "driver_id": "trace_gap",
            "evidence_level": 1.0 if not trace_complete else 0.0,
            "current_read": trace_gate.get("status"),
            "human_read": "来源或概率向量缺失时，不能判断模型概率是否真的偏平。",
        },
        {
            "driver_id": "non_model_prediction_source_reliability",
            "evidence_level": float(non_model_source_rate),
            "current_read": non_model_source_read.get("business_position"),
            "human_read": "非模型预测来源出现代表不可校准或低可靠，不是正常低置信。",
        },
        {
            "driver_id": "model_probability_flatness",
            "evidence_level": float(flat_rate or 0.0),
            "current_read": {
                "model_flat_index_votes": model_flat_votes,
                "index_count": index_count,
                "top2_margin_mean": top2_margin,
                "normalized_entropy_mean": entropy,
                "p90_mean": p90,
            },
            "human_read": "模型最高概率和第二概率差距小，说明多个环境状态难以区分。",
        },
        {
            "driver_id": "label_pair_boundary_mixture",
            "evidence_level": float(top_pair_sample_count / max(1, total_top_label_sample_count)),
            "current_read": top_label_rows[:3],
            "human_read": "最常见 top1/top2 标签对集中，说明概率偏平可能来自标签边界混在一起。",
        },
        {
            "driver_id": "semantic_proxy_mismatch",
            "evidence_level": float(semantic_pair_sample_count / max(1, total_semantic_pair_sample_count)),
            "current_read": semantic_pair_rows[:3],
            "human_read": "概率 Top1 和 K 线语义代理经常不一致时，概率偏平可能是单标签读法语义问题。",
        },
        {
            "driver_id": "calibration_error_proxy",
            "evidence_level": float(ece_proxy or 0.0),
            "current_read": {
                "confidence_ece_proxy_mean": ece_proxy,
                "calibrated_low_confidence_rate_mean": low_confidence_rate,
            },
            "human_read": "置信度校准误差只说明概率读法需要复核，不等于可以直接调交易阈值。",
        },
    ]
    by_index: JsonRows = []
    for row in _as_list(confidence.get("by_index")):
        if not isinstance(row, dict):
            continue
        semantic_proxy_pairs = _as_list(row.get("flat_probability_top1_semantic_proxy_pairs"))[:5]
        by_index.append(
            {
                "index_symbol": row.get("index_symbol"),
                "probability_compression_driver": row.get("probability_compression_driver"),
                "probability_top2_margin_mean": row.get("probability_top2_margin_mean"),
                "probability_normalized_entropy_mean": row.get(
                    "probability_normalized_entropy_mean"
                ),
                "probability_flat_distribution_rate": row.get(
                    "probability_flat_distribution_rate"
                ),
                "flat_probability_top_label_pairs": _as_list(
                    row.get("flat_probability_top_label_pairs")
                )[:5],
                "flat_probability_top1_semantic_proxy_pairs": semantic_proxy_pairs,
            }
        )
    return {
        "review_version": "confidence_probability_flatness_calibration_review_v1",
        "status": status,
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "business_question": "概率过平主要来自 trace/非模型预测来源、模型区分度弱、标签边界混淆，还是语义代理错配。",
        "source_reviews": {
            "confidence_probability_trace_precheck_review": precheck.get("review_version"),
            "confidence_system_review": confidence.get("review_version"),
            "market_env_five_axis_acceptance_review": acceptance.get("review_version"),
            "transition_axis_weak_label_review": transition.get("axis_version"),
        },
        "calibration_axis_read": {
            "trace_complete": trace_complete,
            "non_model_prediction_source_rate": non_model_source_rate,
            "probability_flat_distribution_rate_mean": flat_rate,
            "probability_top2_margin_mean": top2_margin,
            "probability_normalized_entropy_mean": entropy,
            "p90_mean": p90,
            "confidence_ece_proxy_mean": ece_proxy,
            "calibrated_low_confidence_rate_mean": low_confidence_rate,
            "model_change_allowed_now": False,
            "threshold_change_allowed_now": False,
            "training_target_change_allowed_now": False,
        },
        "dominant_flatness_drivers": dominant_flatness_drivers,
        "top_flat_label_pair_rows": top_label_rows[:8],
        "top_flat_semantic_pair_rows": semantic_pair_rows[:8],
        "flat_probability_top1_semantic_proxy_pair_consensus": semantic_pair_rows[:8],
        "transition_false_positive_probability_boundary_read": (
            transition_false_positive_probability_boundary_read
        ),
        "by_index": by_index,
        "recommended_next_step": recommended_next_step,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "tools/diagnostics/build_market_env_validation.py --no-write",
            "fix-menv-1.md",
        ],
        "ready_for_formal_promotion": False,
        "ai_read": (
            "这是概率读法复核，不是模型改动许可；只有在 trace 完整且非模型预测来源为 0 后，"
            "才能把概率偏平解释为模型/标签边界问题。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "model_parameter_change",
            "rl_observation_change",
            "rl_observation_space_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_as_list",
    "_build_confidence_stability_axis_funnel_review",
    "_build_confidence_stability_axis_repair_strategy_review",
    "_build_confidence_probability_trace_precheck_review",
    "_build_confidence_probability_flatness_calibration_review",
)
