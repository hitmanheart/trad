"""
文件路径：zservices/market_env/validation_archived_low_volatility_reviews.py
文件名：validation_archived_low_volatility_reviews.py
文件职责：归档 MarketEnv 低波 shadow 候选已降级研究读板，避免主 validation report service 继续膨胀。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, SupportsFloat, SupportsIndex

import pandas as pd

RUNTIME_DIR = Path("runtime_data")
LOW_VOL_SHADOW_RESEARCH_LAST_NAME = "market_env_low_volatility_shadow_candidate_research_last.json"
LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME = "market_env_low_volatility_shadow_candidate_research_history"


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(parsed):
        return None
    return parsed


def _safe_int(value: object, default: int = 0) -> int:
    if value is None:
        return int(default)
    if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return int(default)
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return int(default)
    if pd.isna(parsed):
        return int(default)
    return int(parsed)


def _dict_or_empty(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _dict_list(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _series_or_empty(frame: pd.DataFrame, column: str) -> pd.Series:
    if column in frame.columns:
        return frame[column]
    return pd.Series(dtype="object")


def _numeric_series(frame: pd.DataFrame, column: str) -> pd.Series:
    return pd.to_numeric(_series_or_empty(frame, column), errors="coerce")


def _timestamp_date_text(value: object) -> str:
    if value is None:
        return ""
    timestamp_value: str | datetime | float | int
    if isinstance(value, bytes | bytearray):
        try:
            timestamp_value = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return ""
    elif isinstance(value, str | datetime):
        timestamp_value = value
    elif isinstance(value, SupportsFloat | SupportsIndex):
        try:
            timestamp_value = float(value)
        except (TypeError, ValueError):
            return ""
    else:
        return ""
    try:
        if pd.isna(timestamp_value):
            return ""
        return str(pd.Timestamp(timestamp_value).date())
    except (TypeError, ValueError):
        return ""


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _distribution(series: pd.Series) -> dict[str, int]:
    if not isinstance(series, pd.Series) or series.empty:
        return {}
    counts = series.dropna().astype(str).value_counts()
    return {str(index): int(value) for index, value in counts.items()}


def _shadow_candidate_rows_to_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["trade_date"] = pd.to_datetime(_series_or_empty(frame, "trade_date"), errors="coerce")
    for column in (
        "future_5d_return_validation_only",
        "future_20d_return_validation_only",
        "future_20d_max_drawdown_validation_only",
        "market_env_confidence",
    ):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if "turn_overlap" in frame.columns:
        frame["turn_overlap"] = frame["turn_overlap"].fillna(False).astype(bool)
    else:
        frame["turn_overlap"] = False
    return frame.dropna(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)


def _representative_low_volatility_shadow_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get("shadow_candidate_label") or "")
        if not label:
            continue
        grouped.setdefault(label, []).append(row)
    representative: list[dict[str, Any]] = []
    for label, label_rows in sorted(grouped.items()):
        sorted_rows = sorted(
            label_rows,
            key=lambda item: (
                str(item.get("index_symbol") or ""),
                str(item.get("trade_date") or ""),
            ),
        )
        for row in sorted_rows[:5]:
            representative.append(
                {
                    "index_symbol": row.get("index_symbol"),
                    "trade_date": row.get("trade_date"),
                    "shadow_candidate_label": label,
                    "semantic_proxy_environment": row.get("semantic_proxy_environment"),
                    "taxonomy_class": row.get("taxonomy_class"),
                    "market_env_confidence": row.get("market_env_confidence"),
                    "market_volatility_state": row.get("market_volatility_state"),
                    "market_trend_direction": row.get("market_trend_direction"),
                    "turn_overlap": row.get("turn_overlap"),
                    "reason_codes": row.get("reason_codes"),
                    "future_20d_return_validation_only": row.get(
                        "future_20d_return_validation_only"
                    ),
                    "future_20d_max_drawdown_validation_only": row.get(
                        "future_20d_max_drawdown_validation_only"
                    ),
                }
            )
    return representative


def _build_annual_stability_and_representative_case_review(
    *,
    calendar_year_rows: list[dict[str, Any]],
    representative_rows: list[dict[str, Any]],
    validation_verdict: dict[str, Any],
) -> dict[str, Any]:
    annual_failure_scenarios: list[dict[str, Any]] = []
    for year_row in calendar_year_rows:
        if not isinstance(year_row, dict):
            continue
        metrics = _dict_list(year_row.get("candidate_metrics"))
        metric_by_label = {
            str(item.get("shadow_candidate_label") or ""): item
            for item in metrics
        }
        true_metric = metric_by_label.get("true_low_volatility_readonly_candidate", {})
        boundary_metric = metric_by_label.get(
            "low_volatility_boundary_uncertain_readonly_candidate",
            {},
        )
        true_count = int(true_metric.get("sample_count") or 0)
        boundary_count = int(boundary_metric.get("sample_count") or 0)
        true_ret = _safe_float(true_metric.get("future_20d_return_mean"))
        boundary_ret = _safe_float(boundary_metric.get("future_20d_return_mean"))
        true_dd = _safe_float(true_metric.get("future_20d_max_drawdown_mean"))
        boundary_dd = _safe_float(boundary_metric.get("future_20d_max_drawdown_mean"))
        true_vs_boundary_return_delta = (
            float(true_ret - boundary_ret)
            if true_ret is not None and boundary_ret is not None
            else None
        )
        true_vs_boundary_drawdown_delta = (
            float(true_dd - boundary_dd)
            if true_dd is not None and boundary_dd is not None
            else None
        )
        failure_reasons: list[str] = []
        if true_count <= 0:
            failure_reasons.append("true_low_missing_in_year")
        if boundary_count <= 0:
            failure_reasons.append("boundary_uncertain_missing_in_year")
        if true_vs_boundary_return_delta is not None and true_vs_boundary_return_delta < 0:
            failure_reasons.append("true_low_return_worse_than_boundary")
        if true_vs_boundary_drawdown_delta is not None and true_vs_boundary_drawdown_delta < 0:
            failure_reasons.append("true_low_drawdown_deeper_than_boundary")
        if failure_reasons:
            annual_failure_scenarios.append(
                {
                    "period": year_row.get("window_id"),
                    "sample_count": year_row.get("sample_count"),
                    "failure_reasons": failure_reasons,
                    "true_low_sample_count": true_count,
                    "boundary_uncertain_sample_count": boundary_count,
                    "true_vs_boundary_future_20d_return_mean_delta": true_vs_boundary_return_delta,
                    "true_vs_boundary_future_20d_max_drawdown_mean_delta": true_vs_boundary_drawdown_delta,
                    "human_read": "年度内真实低波样本缺失或收益/回撤没有优于边界不确定时，只能视为失效场景候选。",
                }
            )
    representative_case_review: list[dict[str, Any]] = []
    for row in representative_rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get("shadow_candidate_label") or "")
        future_20d_return = _safe_float(row.get("future_20d_return_validation_only"))
        future_20d_drawdown = _safe_float(row.get("future_20d_max_drawdown_validation_only"))
        flags: list[str] = []
        if label == "true_low_volatility_readonly_candidate":
            if future_20d_return is not None and future_20d_return < 0:
                flags.append("true_low_negative_20d_return")
            if future_20d_drawdown is not None and future_20d_drawdown < -0.05:
                flags.append("true_low_deep_20d_drawdown")
        elif label == "low_volatility_boundary_uncertain_readonly_candidate":
            if future_20d_return is not None and future_20d_return > 0:
                flags.append("boundary_uncertain_positive_20d_return")
            if not bool(row.get("turn_overlap")):
                flags.append("boundary_uncertain_without_turn_overlap")
        elif label == "low_volatility_trend_context_readonly_candidate":
            if future_20d_drawdown is not None and future_20d_drawdown < -0.05:
                flags.append("trend_context_deep_20d_drawdown")
        representative_case_review.append(
            {
                "index_symbol": row.get("index_symbol"),
                "trade_date": row.get("trade_date"),
                "shadow_candidate_label": label,
                "reason_codes": row.get("reason_codes"),
                "future_20d_return_validation_only": row.get(
                    "future_20d_return_validation_only"
                ),
                "future_20d_max_drawdown_validation_only": row.get(
                    "future_20d_max_drawdown_validation_only"
                ),
                "case_flags": flags,
                "human_read": (
                    "代表日期只用于人工/AI 抽查规则边界；future 字段是历史验证结果，禁止参与当天分类。"
                ),
            }
        )
    verdict_conditions = _dict_list(validation_verdict.get("support_conditions"))
    failed_conditions = [
        item
        for item in verdict_conditions
        if str(item.get("current_status") or "") == "fail"
    ]
    return {
        "review_version": "low_volatility_shadow_annual_case_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "annual_failure_scenarios": annual_failure_scenarios,
        "representative_case_review": representative_case_review,
        "failed_support_conditions": failed_conditions,
        "recommended_next_step": (
            "deeper_failure_case_review_before_formal_shadow_lifecycle"
            if annual_failure_scenarios or failed_conditions
            else "candidate_ready_for_next_shadow_artifact_design_review"
        ),
        "ai_read": (
            "P15 只寻找年度和代表日期的失效场景；发现失效不代表候选无用，"
            "但代表不能把候选直接接成交易开关。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _reason_code_distribution(frame: pd.DataFrame) -> dict[str, int]:
    counts: dict[str, int] = {}
    if frame.empty or "reason_codes" not in frame.columns:
        return counts
    for value in frame["reason_codes"].tolist():
        if isinstance(value, list):
            codes = [str(item) for item in value]
        else:
            codes = [str(value)] if str(value or "") else []
        for code in codes:
            counts[code] = int(counts.get(code, 0) + 1)
    return dict(sorted(counts.items(), key=lambda item: (-int(item[1]), item[0]))[:8])


def _summarize_failure_year_label_slice(frame: pd.DataFrame) -> dict[str, Any]:
    if frame.empty:
        return {
            "sample_count": 0,
            "future_20d_return_mean": None,
            "future_20d_return_median": None,
            "future_20d_max_drawdown_mean": None,
            "index_symbol_distribution": {},
            "market_trend_direction_distribution": {},
            "market_volatility_state_distribution": {},
            "reason_code_distribution": {},
        }
    ret = _numeric_series(frame, "future_20d_return_validation_only").dropna()
    dd = _numeric_series(frame, "future_20d_max_drawdown_validation_only").dropna()
    return {
        "sample_count": int(len(frame)),
        "future_20d_return_mean": float(ret.mean()) if not ret.empty else None,
        "future_20d_return_median": float(ret.median()) if not ret.empty else None,
        "future_20d_max_drawdown_mean": float(dd.mean()) if not dd.empty else None,
        "turn_overlap_rate": (
            float(frame["turn_overlap"].astype(bool).mean())
            if "turn_overlap" in frame.columns and len(frame)
            else None
        ),
        "low_confidence_rate": (
            float(frame["low_confidence"].astype(bool).mean())
            if "low_confidence" in frame.columns and len(frame)
            else None
        ),
        "index_symbol_distribution": (
            _distribution(frame["index_symbol"]) if "index_symbol" in frame.columns else {}
        ),
        "market_trend_direction_distribution": (
            _distribution(frame["market_trend_direction"])
            if "market_trend_direction" in frame.columns
            else {}
        ),
        "market_volatility_state_distribution": (
            _distribution(frame["market_volatility_state"])
            if "market_volatility_state" in frame.columns
            else {}
        ),
        "reason_code_distribution": _reason_code_distribution(frame),
    }


def _sample_failure_rows(frame: pd.DataFrame, *, ascending_return: bool) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    working = frame.copy()
    working["_sort_return"] = _numeric_series(working, "future_20d_return_validation_only")
    working = working.sort_values("_sort_return", ascending=ascending_return, na_position="last").head(5)
    out: list[dict[str, Any]] = []
    for _, row in working.iterrows():
        out.append(
            {
                "index_symbol": row.get("index_symbol"),
                "trade_date": _timestamp_date_text(row.get("trade_date")),
                "shadow_candidate_label": row.get("shadow_candidate_label"),
                "market_trend_direction": row.get("market_trend_direction"),
                "market_volatility_state": row.get("market_volatility_state"),
                "reason_codes": row.get("reason_codes"),
                "future_20d_return_validation_only": _safe_float(
                    row.get("future_20d_return_validation_only")
                ),
                "future_20d_max_drawdown_validation_only": _safe_float(
                    row.get("future_20d_max_drawdown_validation_only")
                ),
            }
        )
    return out


def _build_annual_failure_rootcause_review(
    *,
    rows: list[dict[str, Any]],
    annual_failure_scenarios: list[dict[str, Any]],
) -> dict[str, Any]:
    frame = _shadow_candidate_rows_to_frame([row for row in rows if isinstance(row, dict)])
    target_periods = [
        str(item.get("period") or "")
        for item in annual_failure_scenarios
        if isinstance(item, dict) and str(item.get("period") or "")
    ]
    rootcause_counts: dict[str, int] = {}
    rootcause_by_period: list[dict[str, Any]] = []
    for period in target_periods:
        year_frame = frame.loc[frame["trade_date"].dt.year.astype(str) == str(period)].copy()
        true_frame = year_frame.loc[
            year_frame["shadow_candidate_label"].astype(str)
            == "true_low_volatility_readonly_candidate"
        ]
        boundary_frame = year_frame.loc[
            year_frame["shadow_candidate_label"].astype(str)
            == "low_volatility_boundary_uncertain_readonly_candidate"
        ]
        true_summary = _summarize_failure_year_label_slice(true_frame)
        boundary_summary = _summarize_failure_year_label_slice(boundary_frame)
        true_ret = _safe_float(true_summary.get("future_20d_return_mean"))
        boundary_ret = _safe_float(boundary_summary.get("future_20d_return_mean"))
        true_dd = _safe_float(true_summary.get("future_20d_max_drawdown_mean"))
        boundary_dd = _safe_float(boundary_summary.get("future_20d_max_drawdown_mean"))
        rootcauses: list[str] = []
        if int(true_summary.get("sample_count") or 0) <= 0:
            rootcauses.append("true_low_sample_missing")
        elif int(true_summary.get("sample_count") or 0) < 10:
            rootcauses.append("true_low_sample_too_sparse")
        if true_ret is not None and boundary_ret is not None and true_ret < boundary_ret:
            rootcauses.append("boundary_uncertain_return_better_than_true_low")
        if true_dd is not None and boundary_dd is not None and true_dd < boundary_dd:
            rootcauses.append("boundary_uncertain_drawdown_shallower_than_true_low")
        boundary_reasons = boundary_summary.get("reason_code_distribution") or {}
        if int(boundary_reasons.get("semantic_mismatch") or 0) > 0:
            rootcauses.append("boundary_uncertain_contains_semantic_mismatch_repair_samples")
        if int(boundary_reasons.get("medium_volatility") or 0) > 0:
            rootcauses.append("boundary_uncertain_contains_medium_volatility_repair_samples")
        for rootcause in rootcauses:
            rootcause_counts[rootcause] = int(rootcause_counts.get(rootcause, 0) + 1)
        rootcause_by_period.append(
            {
                "period": period,
                "sample_count": int(len(year_frame)),
                "rootcauses": rootcauses,
                "true_low_summary": true_summary,
                "boundary_uncertain_summary": boundary_summary,
                "worst_true_low_rows": _sample_failure_rows(true_frame, ascending_return=True),
                "best_boundary_uncertain_rows": _sample_failure_rows(
                    boundary_frame,
                    ascending_return=False,
                ),
                "human_read": (
                    "若边界不确定样本收益/回撤优于真实低波，说明该桶可能混入修复/反弹环境，"
                    "不能简单读成风险更高。"
                ),
            }
        )
    return {
        "review_version": "low_volatility_shadow_annual_failure_rootcause_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "target_periods": target_periods,
        "rootcause_by_period": rootcause_by_period,
        "rootcause_counts": dict(
            sorted(rootcause_counts.items(), key=lambda item: (-int(item[1]), item[0]))
        ),
        "recommended_rule_adjustment_candidates": [
            {
                "candidate_id": "do_not_treat_boundary_uncertain_as_uniform_risk",
                "reason": "boundary_uncertain 在部分年份可能混入修复/反弹样本，不能直接作为减仓或卖出信号。",
            },
            {
                "candidate_id": "split_boundary_uncertain_by_repair_context_readonly",
                "reason": "下一轮可只读拆分 medium_volatility / semantic_mismatch 中的修复上下文，但不得接正式交易。",
            },
            {
                "candidate_id": "require_year_and_index_stability_before_shadow_lifecycle",
                "reason": "真实低波样本稀疏或年度反转未解释前，不进入 shadow artifact 生命周期治理。",
            },
        ],
        "ai_read": (
            "年度反转的核心不是 P12/P13 计算错，而是 boundary_uncertain 不是单一风险桶；"
            "它在 2023/2024 可能混入修复/反弹上下文，真实低波样本也偏少。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def _has_reason_code(value: object, code: str) -> bool:
    if isinstance(value, list):
        return str(code) in {str(item) for item in value}
    return str(value or "") == str(code)


def _build_boundary_uncertain_repair_context_review(rows: list[dict[str, Any]]) -> dict[str, Any]:
    frame = _shadow_candidate_rows_to_frame([row for row in rows if isinstance(row, dict)])
    boundary = (
        frame.loc[
            frame["shadow_candidate_label"].astype(str)
            == "low_volatility_boundary_uncertain_readonly_candidate"
        ].copy()
        if not frame.empty and "shadow_candidate_label" in frame.columns
        else pd.DataFrame()
    )
    if boundary.empty:
        return {
            "review_version": "low_volatility_boundary_uncertain_repair_context_review_v1",
            "apply_path": "readonly_or_zero_behavior",
            "facts_only": True,
            "diagnostic_only": True,
            "status": "no_boundary_uncertain_rows",
            "repair_context_rule": {
                "rule_id": "boundary_uncertain_repair_context_readonly_v1",
                "classification_uses_future_data": False,
            },
            "repair_context_summary": _summarize_failure_year_label_slice(pd.DataFrame()),
            "non_repair_boundary_summary": _summarize_failure_year_label_slice(pd.DataFrame()),
            "by_period": [],
            "validation_read": {
                "status": "no_data",
                "ready_for_formal_promotion": False,
            },
            "must_not_read_as": [
                "market_env_training_target_change",
                "rl_observation_change",
                "reward_or_action_label_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
                "formal_latest_history_manifest_written",
            ],
        }
    reason_series = boundary["reason_codes"] if "reason_codes" in boundary.columns else pd.Series([], dtype=object)
    has_medium = reason_series.map(lambda value: _has_reason_code(value, "medium_volatility"))
    has_semantic = reason_series.map(lambda value: _has_reason_code(value, "semantic_mismatch"))
    has_low_conf = reason_series.map(lambda value: _has_reason_code(value, "low_confidence"))
    trend_direction = (
        boundary["market_trend_direction"].astype(str).str.lower()
        if "market_trend_direction" in boundary.columns
        else pd.Series("unknown", index=boundary.index, dtype=object)
    )
    repair_mask = (has_medium & has_semantic) & (
        has_low_conf | trend_direction.isin({"sideways", "downward"})
    )
    repair = boundary.loc[repair_mask].copy()
    non_repair = boundary.loc[~repair_mask].copy()
    by_period: list[dict[str, Any]] = []
    working = boundary.copy()
    working["_calendar_year"] = working["trade_date"].dt.year.astype("Int64")
    for year, group in working.dropna(subset=["_calendar_year"]).groupby("_calendar_year"):
        group_repair_mask = repair_mask.reindex(group.index).fillna(False)
        repair_group = group.loc[group_repair_mask]
        non_repair_group = group.loc[~group_repair_mask]
        repair_summary = _summarize_failure_year_label_slice(repair_group)
        non_repair_summary = _summarize_failure_year_label_slice(non_repair_group)
        repair_ret = _safe_float(repair_summary.get("future_20d_return_mean"))
        non_repair_ret = _safe_float(non_repair_summary.get("future_20d_return_mean"))
        repair_dd = _safe_float(repair_summary.get("future_20d_max_drawdown_mean"))
        non_repair_dd = _safe_float(non_repair_summary.get("future_20d_max_drawdown_mean"))
        by_period.append(
            {
                "period": str(_safe_int(year)),
                "boundary_uncertain_count": int(len(group)),
                "repair_context_count": int(len(repair_group)),
                "repair_context_share": float(len(repair_group) / len(group)) if len(group) else None,
                "repair_context_summary": repair_summary,
                "non_repair_boundary_summary": non_repair_summary,
                "repair_minus_non_repair_future_20d_return_mean_delta": (
                    float(repair_ret - non_repair_ret)
                    if repair_ret is not None and non_repair_ret is not None
                    else None
                ),
                "repair_minus_non_repair_future_20d_max_drawdown_mean_delta": (
                    float(repair_dd - non_repair_dd)
                    if repair_dd is not None and non_repair_dd is not None
                    else None
                ),
            }
        )
    repair_summary = _summarize_failure_year_label_slice(repair)
    non_repair_summary = _summarize_failure_year_label_slice(non_repair)
    repair_ret = _safe_float(repair_summary.get("future_20d_return_mean"))
    non_repair_ret = _safe_float(non_repair_summary.get("future_20d_return_mean"))
    repair_dd = _safe_float(repair_summary.get("future_20d_max_drawdown_mean"))
    non_repair_dd = _safe_float(non_repair_summary.get("future_20d_max_drawdown_mean"))
    repair_has_better_return = bool(
        repair_ret is not None and non_repair_ret is not None and repair_ret > non_repair_ret
    )
    repair_has_not_deeper_drawdown = bool(
        repair_dd is not None and non_repair_dd is not None and repair_dd >= non_repair_dd
    )
    status = (
        "repair_context_separation_observed_readonly"
        if repair_has_better_return or repair_has_not_deeper_drawdown
        else "repair_context_not_proven"
    )
    return {
        "review_version": "low_volatility_boundary_uncertain_repair_context_review_v1",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "status": status,
        "repair_context_rule": {
            "rule_id": "boundary_uncertain_repair_context_readonly_v1",
            "classification_uses_future_data": False,
            "rule": "boundary_uncertain and medium_volatility and semantic_mismatch and (low_confidence or trend_direction in sideways/downward)",
            "human_read": "只读识别边界不确定中的修复/反弹上下文候选；future 字段只用于验证，不参与分类。",
        },
        "repair_context_summary": repair_summary,
        "non_repair_boundary_summary": non_repair_summary,
        "repair_minus_non_repair_future_20d_return_mean_delta": (
            float(repair_ret - non_repair_ret)
            if repair_ret is not None and non_repair_ret is not None
            else None
        ),
        "repair_minus_non_repair_future_20d_max_drawdown_mean_delta": (
            float(repair_dd - non_repair_dd)
            if repair_dd is not None and non_repair_dd is not None
            else None
        ),
        "by_period": by_period,
        "validation_read": {
            "status": status,
            "ready_for_formal_promotion": False,
            "ready_for_next_review": bool(len(repair) > 0 and len(non_repair) > 0),
            "support_conditions": [
                {
                    "condition_id": "repair_context_has_samples",
                    "current_status": "pass" if len(repair) > 0 else "fail",
                },
                {
                    "condition_id": "non_repair_boundary_has_samples",
                    "current_status": "pass" if len(non_repair) > 0 else "fail",
                },
                {
                    "condition_id": "repair_context_return_or_drawdown_separation",
                    "current_status": "pass"
                    if repair_has_better_return or repair_has_not_deeper_drawdown
                    else "fail",
                },
                {
                    "condition_id": "formal_promotion_forbidden_in_p17",
                    "current_status": "observe_only",
                },
            ],
        },
        "ai_read": (
            "P17 验证 boundary_uncertain 内是否有修复/反弹上下文；即使分层存在，"
            "也只能作为下一轮只读候选，不得直接买入、加仓、减仓或接 Team Gate。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def build_low_volatility_shadow_candidate_research_payload(report: dict[str, Any]) -> dict[str, Any]:
    daily = _dict_or_empty(report.get("low_volatility_shadow_candidate_daily_rows_review"))
    history = _dict_or_empty(report.get("low_volatility_shadow_candidate_history_validation_review"))
    rows = _dict_list(daily.get("rows"))
    validation_verdict = _dict_or_empty(history.get("validation_verdict"))
    representative_rows = _representative_low_volatility_shadow_rows(rows)
    calendar_year_rows = _dict_list(history.get("calendar_year_rows"))
    annual_case_review = _build_annual_stability_and_representative_case_review(
        calendar_year_rows=calendar_year_rows,
        representative_rows=representative_rows,
        validation_verdict=validation_verdict,
    )
    failure_scenarios = _dict_list(annual_case_review.get("annual_failure_scenarios"))
    annual_failure_rootcause = _build_annual_failure_rootcause_review(
        rows=rows,
        annual_failure_scenarios=failure_scenarios,
    )
    repair_context_review = _build_boundary_uncertain_repair_context_review(rows)
    return {
        "research_version": "market_env_low_volatility_shadow_candidate_research_v1",
        "generated_at_utc": _utc_now_iso(),
        "source_report_run_id": report.get("run_id"),
        "source_report_status": report.get("status"),
        "source_candidate_label_version": daily.get("candidate_label_version"),
        "source_confidence_calibration_version": daily.get("confidence_calibration_version"),
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnostic_only": True,
        "formal_latest_written": False,
        "formal_consumers": [],
        "shadow_or_research_consumers": [
            "manual_market_env_review",
            "fix-menv-1.md",
            "future_low_volatility_shadow_validation",
        ],
        "summary": {
            "row_count_total": daily.get("row_count_total"),
            "candidate_label_distribution": daily.get("candidate_label_distribution"),
            "history_validation_status": history.get("status"),
            "ready_for_formal_promotion": validation_verdict.get("ready_for_formal_promotion"),
            "ready_for_next_shadow_artifact_review": validation_verdict.get(
                "ready_for_next_shadow_artifact_review"
            ),
            "classification_uses_future_data": daily.get("classification_uses_future_data"),
            "future_fields_usage": daily.get("future_fields_usage"),
        },
        "candidate_label_delta_summary": history.get("candidate_label_delta_summary"),
        "validation_verdict": validation_verdict,
        "windows": history.get("windows"),
        "calendar_year_rows": calendar_year_rows,
        "turn_window_rows": history.get("turn_window_rows"),
        "representative_rows": representative_rows,
        "annual_stability_and_representative_case_review": annual_case_review,
        "annual_failure_rootcause_review": annual_failure_rootcause,
        "boundary_uncertain_repair_context_review": repair_context_review,
        "artifacts": {
            "last": f"runtime_data/tmp/{LOW_VOL_SHADOW_RESEARCH_LAST_NAME}",
            "history_dir": f"runtime_data/tmp/{LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME}",
        },
        "ai_read": (
            "该研究读板只用于复盘低波影子候选的典型日期、年度稳定性和历史分层；"
            "不得读作正式标签、训练 target、RL 输入或交易信号。"
        ),
        "must_not_read_as": [
            "market_env_training_target_change",
            "rl_observation_change",
            "reward_or_action_label_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
            "formal_latest_history_manifest_written",
        ],
    }


def write_low_volatility_shadow_candidate_research_artifact(
    report: dict[str, Any],
    *,
    output_root: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(output_root) if output_root is not None else RUNTIME_DIR / "tmp"
    payload = build_low_volatility_shadow_candidate_research_payload(report)
    run_id = str(report.get("run_id") or uuid.uuid4().hex[:12])
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    last_path = root / LOW_VOL_SHADOW_RESEARCH_LAST_NAME
    history_dir = root / LOW_VOL_SHADOW_RESEARCH_HISTORY_DIR_NAME
    history_path = history_dir / f"{stamp}_{run_id}_low_vol_shadow_research.json"
    payload["artifacts"] = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "history_dir": str(history_dir).replace("\\", "/"),
    }
    _safe_write_json(last_path, payload)
    _safe_write_json(history_path, payload)
    return payload
