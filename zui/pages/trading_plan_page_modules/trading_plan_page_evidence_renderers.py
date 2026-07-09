"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py
文件名：trading_plan_page_evidence_renderers.py
文件职责：
- TradingPlanPage 的"证据/诊断"渲染（UI-only，facts-only 展示）；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import streamlit as st

from zui.pages.structure_intent_display import render_structure_intent_summary

__all__ = [
    "_build_signal_held_snapshot_brief",
    "_build_single_trader_seat_state_action_readout",
    "_build_team_trader_held_add_summary_line",
    "_build_team_trader_held_reasoning_alert_summary_line",
    "_build_team_trader_held_reasoning_comparison_rows",
    "_build_team_trader_held_reasoning_comparison_summary_line",
    "_build_team_trader_seat_state_action_evidence_rows",
    "_build_team_trader_seat_state_action_rows",
    "render_plan_evidence",
]

_TRADER_LABELS: dict[str, str] = {
    "stable": "稳健席位",
    "trend": "趋势席位",
    "opportunistic": "机会席位",
    "explorer": "探索席位",
}
_TRADER_DISPLAY_ORDER = ("stable", "trend", "opportunistic", "explorer")
_NON_TRADER_DIAGNOSTIC_KEYS = {"data_manager"}
JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_STATUS_LABELS: dict[str, str] = {
    "active": "正常",
    "limited": "受限",
    "frozen": "冻结",
}

_CONSTRAINT_LABELS: dict[str, str] = {
    "same_symbol_multi_seat_crowding": "同一只股票被多个席位同时盯上",
    "shared_symbol_crowding": "多个席位今天盯上了同一只股票",
    "industry_crowding": "行业过于集中",
    "theme_crowding": "题材过于集中",
    "no_owned_signals_today": "今天没有新的自有信号",
    "holdings_without_new_signal": "手里有旧仓位但今天没有新的跟踪信号",
    "trading_policy_target_zeroed": "全局交易策略把目标仓位降到 0",
    "trading_policy_target_reduced": "旧兼容原因码：全局交易策略下调了目标仓位",
    "trading_policy_target_raised": "旧兼容原因码：全局交易策略上调了目标仓位",
    "trading_policy_hold_carry_forward_without_exit_signal": "历史兼容产物：旧计划里曾用它表示缺少退出信号时的续持留痕；当前 canonical 新计划不再生产这类正式语义",
    "trading_policy_stop_loss_enforced": "止损规则触发后，账户层下调了目标仓位",
    "trading_policy_max_position_size_cap": "单票仓位超过上限，账户层按上限裁剪了目标仓位",
    "trading_policy_target_gross_exposure_cap": "账户总仓位超过正式上限后，系统按总暴露硬上限裁剪了目标仓位",
    "trading_policy_turnover_buy_budget_cap": "今日买入预算不够，系统按买入换手上限下调了目标仓位",
    "trading_policy_turnover_sell_budget_cap": "今日卖出预算不够，系统按卖出换手上限放缓了减仓节奏",
    "trading_policy_reason_unclassified_reduced": "全局交易策略下调了目标仓位，但当前未命中既定正式原因码，需审计",
    "trading_policy_reason_unclassified_raised": "全局交易策略上调了目标仓位，但当前未命中既定正式原因码，需审计",
}

_EVIDENCE_STATUS_LABELS: dict[str, str] = {
    "ok": "已加载",
    "success": "已加载",
    "missing": "缺失",
    "unknown": "未知",
    "skipped": "跳过",
}

_MARKET_REGIME_POSITION_BUCKET_LABELS: dict[str, str] = {
    "strong": "强势：多指数价格事实偏强，但单票上限仍按 30% 口径，不自动加仓",
    "normal": "正常：未触发市场仓位收紧，单票上限按 30% 口径",
    "short_risk": "短期风险：指数短期转弱，单票上限收紧到 20%",
    "extreme_risk": "极端风险：指数中期明显走弱，单票上限收紧到 15%",
    "unknown": "未知：指数数据不足或缺失，保持默认上限并留痕",
}

_STEP_C_SHADOW_ATTRIBUTION_HINT_LABELS: dict[str, str] = {
    "selection_scores_raw_only_affects_diagnostics": "原始分数只影响说明字段，没有带坏正式骨架",
    "selection_scores_raw_shadow_difference_requires_rootcause": "原始分数被拿掉后出现非预期差异，需要继续查根因",
    "effective_scores_affects_post_processing_only": "有效分数只影响强弱说明，没有带坏正式骨架",
    "effective_scores_shadow_difference_requires_rootcause": "有效分数被拿掉后出现非预期差异，需要继续查根因",
    "ranked_symbols_replaced_by_deterministic_shadow_order": "候选顺序已换成确定性替代顺序，主链仍稳定",
    "ranked_symbols_shadow_difference_requires_projection_review": "候选顺序替代后投影异常，需要继续复核",
}

_STEP_C_FALLBACK_PATH_GUARDRAILS: dict[str, JsonDict] = {
    "selection_scores_raw": {
        "path_human_read": "selection_scores_raw 只允许零行为 runtime 入参瘦身，正式 signal 留痕保留",
        "must_not_read_as": [
            "rl_mainline_released",
            "formal_behavior_change_allowed",
            "all_rl_burden_reduction_completed",
        ],
    },
    "effective_scores": {
        "path_human_read": "effective_scores 只允许人工评审强弱解释供货方，不允许删除正式 RL serving 输入",
        "must_not_read_as": [
            "formal_deletion_allowed",
            "orders_or_positions_change_allowed",
            "rl_mainline_released",
        ],
    },
    "ranked_symbols": {
        "path_human_read": "ranked_symbols 仍是只读 shadow 阻断，不允许删除、不允许迁移、不允许改正式行为",
        "must_not_read_as": [
            "candidate_order_can_be_removed",
            "bounded_transfer_review_allowed",
            "formal_behavior_change_allowed",
        ],
    },
}

_LEARNING_INTENT_SOURCE_LABELS: dict[str, str] = {
    "learning_intent_successor_v1": "候选学习意图v1（仅隔离对照）",
    "learning_intent_successor_candidate_outputs": "候选学习意图输出（只读）",
    "learning_intent_independent_producer_shadow_v1": "独立学习意图影子源v1（当前正式读口）",
    "learning_intent_successor_v1_fallback": "历史候选学习意图v1来源（历史旧名兼容，仅隔离对照，不代表当前回退）",
    "local_intended_target_position_before_position_sizing": "学习意图主读口",
    "upstream_final_target_position": "上游最终目标仓位",
    "upstream_final_target_position_fallback": "上游最终目标仓位（历史旧名兼容，不代表当前回退）",
    "static_urgency_v1": "正式静态推进v1",
    "static_urgency_v1_baseline": "正式静态推进v1基线",
    "static_urgency_v1_fallback": "正式静态推进v1基线（历史旧名兼容，不代表当前回退）",
    "explicit_sell_bypass": "显式卖出直通",
}


def _call_seat_state_readout(name: str, /, *args: object, **kwargs: object) -> object:
    from zui.pages import trading_plan_page as canonical

    return getattr(canonical, name)(*args, **kwargs)


def _build_signal_held_snapshot_brief(row: Mapping[str, object] | None) -> str:
    result = _call_seat_state_readout("_build_signal_held_snapshot_brief", row)
    return result if isinstance(result, str) else str(result or "")


def _build_single_trader_seat_state_action_readout(
    trader_name: str,
    summary: Mapping[str, object] | None,
) -> JsonDict | None:
    result = _call_seat_state_readout("_build_single_trader_seat_state_action_readout", trader_name, summary)
    return dict(result) if isinstance(result, dict) else None


def _build_team_trader_seat_state_action_rows(
    window_by_trader: Mapping[str, object] | None,
) -> JsonRows:
    result = _call_seat_state_readout("_build_team_trader_seat_state_action_rows", window_by_trader)
    return [dict(row) for row in _as_list(result) if isinstance(row, dict)]


def _build_team_trader_seat_state_action_evidence_rows(
    action_rows: Sequence[Mapping[str, object]] | None,
) -> list[dict[str, str]]:
    result = _call_seat_state_readout("_build_team_trader_seat_state_action_evidence_rows", action_rows)
    return [{str(k): str(v) for k, v in row.items()} for row in _as_list(result) if isinstance(row, dict)]


def _build_team_trader_held_reasoning_comparison_rows(
    action_rows: Sequence[Mapping[str, object]] | None,
) -> list[dict[str, str]]:
    result = _call_seat_state_readout("_build_team_trader_held_reasoning_comparison_rows", action_rows)
    return [{str(k): str(v) for k, v in row.items()} for row in _as_list(result) if isinstance(row, dict)]


def _build_team_trader_held_reasoning_comparison_summary_line(
    rows: Sequence[Mapping[str, object]] | None,
) -> str:
    result = _call_seat_state_readout("_build_team_trader_held_reasoning_comparison_summary_line", rows)
    return result if isinstance(result, str) else str(result or "")


def _build_team_trader_held_reasoning_alert_summary_line(
    rows: Sequence[Mapping[str, object]] | None,
) -> str:
    result = _call_seat_state_readout("_build_team_trader_held_reasoning_alert_summary_line", rows)
    return result if isinstance(result, str) else str(result or "")


def _build_team_trader_held_add_summary_line(action_rows: Sequence[Mapping[str, object]] | None) -> str:
    result = _call_seat_state_readout("_build_team_trader_held_add_summary_line", action_rows)
    return result if isinstance(result, str) else str(result or "")


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _json_rows(value: object) -> JsonRows:
    return [dict(row) for row in _as_list(value) if isinstance(row, dict)]


def _dict_child_value(payload: object, key: str) -> JsonDict:
    return _as_dict(_as_dict(payload).get(key))


def _list_child_value(payload: object, key: str) -> list[object]:
    return _as_list(_as_dict(payload).get(key))


def _float_or_default(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _float_or_none(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (str, int, float)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_default(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, int, float)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _dict_child(payload: Mapping[str, object] | None, key: str) -> JsonDict:
    raw = payload.get(key) if isinstance(payload, dict) else None
    return dict(raw) if isinstance(raw, dict) else {}


def _nonempty_str_list(values: object) -> list[str]:
    return [str(item).strip() for item in _as_list(values) if str(item).strip()]


def _ordered_trader_keys(per_trader: Mapping[str, object]) -> list[str]:
    return [
        key for key in _TRADER_DISPLAY_ORDER if key in per_trader
    ] + [
        key
        for key in per_trader.keys()
        if key not in set(_TRADER_DISPLAY_ORDER) | _NON_TRADER_DIAGNOSTIC_KEYS
    ]


def _yes_no(value: object) -> str:
    return "是" if bool(value) else "否"


def _text_or_dash(value: object) -> str:
    text = str(value or "").strip()
    return text if text else "-"


def _label_trader(trader: object) -> str:
    key = str(trader or "").strip()
    return _TRADER_LABELS.get(key, key or "未知席位")


def _label_status(status: object) -> str:
    key = str(status or "").strip().lower()
    return _STATUS_LABELS.get(key, key or "未知")


def _label_constraint(reason: object) -> str:
    key = str(reason or "").strip()
    return _CONSTRAINT_LABELS.get(key, key or "未知原因")


def _humanize_market_regime_position_bucket(bucket: object) -> str:
    key = str(bucket or "").strip().lower()
    return _MARKET_REGIME_POSITION_BUCKET_LABELS.get(key, key or "未知")


def _build_market_regime_position_overlay_rows(ps: Mapping[str, object] | None) -> list[dict[str, str]]:
    payload = ps if isinstance(ps, dict) else {}
    overlay = payload.get("market_regime_position_overlay_v1")
    if not isinstance(overlay, dict) or not overlay:
        return []
    returns = _dict_child_value(overlay, "returns")
    cap_4_read = _dict_child_value(payload, "position_cap_4_state_read")
    if not cap_4_read:
        cap_4_read = _dict_child_value(overlay, "position_cap_4_state_read")
    multi_index_state = _dict_child_value(overlay, "multi_index_readonly_state")
    bucket_4_state = str(cap_4_read.get("bucket_4_state") or multi_index_state.get("bucket_4_state") or "").strip()
    cap_if_promoted = cap_4_read.get("cap_if_promoted", multi_index_state.get("cap_if_promoted"))
    return [
        {
            "字段": "市场四档状态",
            "值": _humanize_market_regime_position_bucket(bucket_4_state or overlay.get("bucket")),
        },
        {"字段": "指数来源", "值": f"{overlay.get('index_symbol') or '未知'}｜{overlay.get('source_path') or '未知'}"},
        {"字段": "四档正式上限", "值": _fmt_pct_text(cap_if_promoted) if cap_if_promoted is not None else "未计算"},
        {
            "字段": "指数收益证据",
            "值": (
                f"3日={_fmt_pct_text(returns.get('ret_3d'))}；"
                f"10日={_fmt_pct_text(returns.get('ret_10d'))}；"
                f"30日={_fmt_pct_text(returns.get('ret_30d'))}；"
                f"60日={_fmt_pct_text(returns.get('ret_60d'))}"
            ),
        },
        {"字段": "边界说明", "值": "正式四档价格事实；strong 不加仓；不读取低置信 MarketEnv，不改变 RL observation/reward/action。"},
    ]


def _humanize_override_reason_counts(reason_counts: Mapping[str, object] | None) -> tuple[dict[str, int], str]:
    raw = reason_counts if isinstance(reason_counts, dict) else {}
    human_counts: dict[str, int] = {}
    for key, value in raw.items():
        label = _label_constraint(key) if str(key or "").strip() else "未知覆盖原因"
        count = _int_or_default(value)
        if count <= 0:
            continue
        human_counts[label] = int(human_counts.get(label, 0) or 0) + count
    if not human_counts:
        return {}, ""
    ordered = sorted(human_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
    return dict(human_counts), "；".join([f"{str(k)}={int(v or 0)}" for k, v in ordered[:3]])


def _label_evidence_status(status: object) -> str:
    key = str(status or "").strip().lower()
    return _EVIDENCE_STATUS_LABELS.get(key, key or "未知")


def _build_bucket_contract_brief(training_evidence: Mapping[str, object] | None) -> str:
    payload = training_evidence if isinstance(training_evidence, dict) else {}
    bucket_count = _int_or_default(payload.get("seat_target_bucket_count_effective"))
    label = str(payload.get("bucket_experiment_label") or "").strip()
    if bucket_count <= 0:
        return ""
    if label:
        return f"动作档位={bucket_count}档（{label}）"
    return f"动作档位={bucket_count}档"


def _build_d1_observation_contract_brief(diagnostics: Mapping[str, object] | None) -> JsonDict | None:
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    summary = _dict_child_value(diag, "learned_fields_team_summary")
    if not summary:
        return None
    dominant_schema = str(summary.get("dominant_observation_schema_version") or "").strip()
    dominant_feature_set = str(summary.get("dominant_feature_set_id") or "").strip()
    dominant_builder = str(summary.get("dominant_shadow_observation_builder_id") or "").strip()
    dominant_bucket_count = str(summary.get("dominant_seat_target_bucket_count") or "").strip()
    dominant_bucket_label = str(summary.get("dominant_bucket_experiment_label") or "").strip()
    traders_with_contract = _int_or_default(summary.get("traders_with_observation_contract"))
    traders_total = _int_or_default(summary.get("traders_total"))
    ready_count = _int_or_default(summary.get("d1_observation_context_ready_count_total"))
    if not dominant_schema and not dominant_feature_set and ready_count <= 0:
        return None

    schema_counts = _dict_child_value(summary, "observation_schema_version_counts_total")
    feature_set_counts = _dict_child_value(summary, "feature_set_id_counts_total")
    bucket_count_counts = _dict_child_value(summary, "seat_target_bucket_count_counts_total")
    bucket_label_counts = _dict_child_value(summary, "bucket_experiment_label_counts_total")
    schema_variant_count = int(len([k for k in schema_counts.keys() if str(k).strip()]))
    feature_set_variant_count = int(len([k for k in feature_set_counts.keys() if str(k).strip()]))
    bucket_variant_count = int(len([k for k in bucket_count_counts.keys() if str(k).strip()]))
    bucket_label_variant_count = int(len([k for k in bucket_label_counts.keys() if str(k).strip()]))

    headline = (
        f"D1 输入配方已进入 {ready_count} 只候选的正式 observation"
        if ready_count > 0
        else "D1 输入配方已留痕，但今天还没有进入完整 ready observation"
    )
    summary_bits = []
    if dominant_schema:
        summary_bits.append(f"schema={dominant_schema}")
    if dominant_feature_set:
        summary_bits.append(f"feature_set={dominant_feature_set}")
    if dominant_bucket_count:
        summary_bits.append(f"动作桶={dominant_bucket_count}档")
    if dominant_bucket_label:
        summary_bits.append(f"实验={dominant_bucket_label}")
    if traders_total > 0:
        summary_bits.append(f"trader覆盖={traders_with_contract}/{traders_total}")
    if dominant_builder:
        summary_bits.append(f"builder={dominant_builder}")
    note_bits = []
    if schema_variant_count > 1:
        note_bits.append(f"schema 出现 {schema_variant_count} 套，需防输入漂移")
    if feature_set_variant_count > 1:
        note_bits.append(f"feature_set 出现 {feature_set_variant_count} 套，需确认是否混入不同训练配方")
    if bucket_variant_count > 1:
        note_bits.append(f"动作桶出现 {bucket_variant_count} 套，需防把不同 D1-V2 桶位实验混读")
    if bucket_label_variant_count > 1:
        note_bits.append(f"实验标签出现 {bucket_label_variant_count} 套，需确认是否混跑不同 profile")
    if ready_count <= 0:
        note_bits.append("今天虽然留了 observation 身份证，但还没形成完整 ready observation 证据")
    rows: JsonRows = []
    by_trader = _dict_child_value(summary, "by_trader")
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in by_trader] + [x for x in by_trader.keys() if x not in {"stable", "trend", "opportunistic", "explorer"}]
    for trader_name in ordered:
        row = _dict_child_value(by_trader, trader_name)
        if not row:
            continue
        row_schema = str(row.get("dominant_observation_schema_version") or "").strip()
        row_feature_set = str(row.get("dominant_feature_set_id") or "").strip()
        row_bucket_count = str(row.get("dominant_seat_target_bucket_count") or "").strip()
        row_bucket_label = str(row.get("dominant_bucket_experiment_label") or "").strip()
        row_ready = _int_or_default(row.get("d1_observation_context_ready_count"))
        if not row_schema and not row_feature_set and row_ready <= 0:
            continue
        row_bits = []
        if row_schema:
            row_bits.append(f"schema={row_schema}")
        if row_feature_set:
            row_bits.append(f"feature_set={row_feature_set}")
        if row_bucket_count:
            row_bits.append(f"动作桶={row_bucket_count}档")
        if row_bucket_label:
            row_bits.append(f"实验={row_bucket_label}")
        row_bits.append(f"ready={row_ready}")
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "headline": "；".join(row_bits),
            }
        )
    return {
        "headline": headline,
        "summary_line": "；".join(summary_bits),
        "note": "；".join(note_bits),
        "rows": rows,
    }


def _build_budget_evidence_status_line(budget: Mapping[str, object] | None) -> str:
    payload = budget if isinstance(budget, dict) else {}
    evidence = _dict_child_value(payload, "evidence_source_summary")
    if not evidence:
        return ""

    rows: list[str] = []
    mapping = (
        ("seat_ledger_status", "席位账本"),
        ("account_exposure_status", "总账户拥挤证据"),
        ("performance_evidence_status", "历史表现证据"),
        ("risk_hard_limits_status", "硬风控状态"),
    )
    for field, label in mapping:
        raw = str(evidence.get(field) or "").strip()
        if not raw:
            continue
        rows.append(f"{label}={_label_evidence_status(raw)}")
    return "；".join(rows)


def _build_trader_team_seat_feedback_rows(diagnostics: Mapping[str, object] | None) -> JsonRows:
    payload = diagnostics if isinstance(diagnostics, dict) else {}
    team_budget = _dict_child_value(payload, "team_seat_budget")
    if not team_budget:
        team_budget = _dict_child_value(payload, "team_seat_budget_summary")
    seats = _dict_child_value(team_budget, "seats")
    evidence = _dict_child_value(team_budget, "evidence_source_summary")
    merged_keys = list(dict.fromkeys(
        ["stable", "trend", "opportunistic", "explorer"]
        + [str(x) for x in seats.keys() if str(x)]
    ))
    rows: JsonRows = []
    for trader_key in merged_keys:
        trader_name = str(trader_key or "").strip()
        if not trader_name or trader_name == "data_manager":
            continue
        seat_row = _dict_child_value(seats, trader_name)
        if not seat_row:
            continue
        perf = _dict_child_value(seat_row, "performance_evidence")
        constraints = [
            _label_constraint(x)
            for x in _as_list(seat_row.get("constraints_applied"))
            if str(x)
        ]
        horizons = [str(_int_or_default(x)) for x in _as_list(perf.get("available_horizons")) if str(x)]
        performance_text = _label_evidence_status(perf.get("status"))
        if horizons:
            performance_text = performance_text + "（" + "/".join(horizons) + "日）"
        evidence_status_line = _build_budget_evidence_status_line(
            {
                "evidence_source_summary": {
                    "seat_ledger_status": _dict_child_value(evidence, "seat_ledger").get("status"),
                    "account_exposure_status": _dict_child_value(evidence, "account_exposure").get("status"),
                    "performance_evidence_status": _dict_child_value(evidence, "performance_evidence").get("status"),
                    "risk_hard_limits_status": _dict_child_value(evidence, "risk_hard_limits").get("status"),
                },
            }
        )
        try:
            deployable_cash_value = seat_row.get("deployable_cash")
            deployable_cash_text = f"{_float_or_default(deployable_cash_value):,.2f}" if deployable_cash_value is not None else "未知"
        except (TypeError, ValueError, OverflowError):
            deployable_cash_text = str(seat_row.get("deployable_cash") or "未知")
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "seat_id": trader_name,
                "status": _label_status(seat_row.get("status")),
                "assigned_signals": _int_or_default(seat_row.get("owned_signal_count")),
                "current_position_count": _int_or_default(seat_row.get("current_position_count")),
                "constraints": "；".join(constraints) if constraints else "无明显限制",
                "deployable_cash": deployable_cash_text,
                "positions": _int_or_default(seat_row.get("current_position_count")),
                "performance": performance_text,
                "evidence": evidence_status_line or "暂无证据来源摘要",
            }
        )
    return rows


def _fmt_money_readout(value: object) -> str:
    if value is None or value == "":
        return "未知"
    number = _float_or_none(value)
    return f"{number:,.2f}" if number is not None else str(value or "未知")


def _try_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_structure_intent_research_summary_for_display() -> JsonDict:
    path = Path("runtime_data") / "trading_plan_brief_last.json"
    payload = _try_read_json_dict(path)
    if not isinstance(payload, dict):
        return {}
    summary = payload.get("structure_intent_research_summary")
    if not isinstance(summary, dict):
        return {}
    out = dict(summary)
    out.setdefault("source_path", path.as_posix())
    out.setdefault("as_of_date", str(payload.get("as_of_date") or ""))
    out.setdefault("generated_at", str(payload.get("generated_at") or ""))
    return out


def _fmt_pct_text(value: object) -> str:
    if value is None or value == "":
        return "未知"
    number = _float_or_none(value)
    return f"{number * 100.0:.2f}%" if number is not None else str(value or "未知")


def _fmt_pct_metric(value: object) -> str:
    number = _float_or_none(value)
    return f"{number * 100.0:.1f}%" if number is not None else "未知"


def _format_symbol_with_name(symbol: object) -> str:
    text = str(symbol or "").strip()
    if not text:
        return ""
    try:
        from zui.pages.trading_plan_page_modules.trading_plan_page_workflow_readouts import (
            _load_stock_name_map_for_ui,
            _lookup_stock_name_for_ui,
        )

        name = _lookup_stock_name_for_ui(text, _load_stock_name_map_for_ui())
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
        name = ""
    return f"{name} {text}" if str(name or "").strip() else text


def _humanize_position_sizing_reason(reason: object) -> str:
    key = str(reason or "").strip()
    mapping = {
        "ok": "证据齐全，按当前模式正常生效",
        "ok_no_cap_triggered": "证据齐全，但今天没有触发额外缩放/压仓",
        "auto_policy_missing_default_kelly_cap_only": "自动模式没读到正式 policy，回退到基线 `kelly_cap_only`",
        "auto_policy_not_ready_default_kelly_cap_only": "自动模式读到了 policy，但证据还不够正式可用，所以继续基线模式",
        "auto_policy_invalid_default_kelly_cap_only": "自动模式读到的 policy 结论无效，回退到基线模式",
        "missing_score_return_calibration": "缺少 score->return 校准证据，Bayes 不能正式上",
        "missing_position_sizing_posterior": "缺少 Bayes 后验证据，Bayes 不能正式上",
        "candidate_mode_blocked_formal_mainline_default_kelly_cap_only": "历史原因码：Bayes 候选未放行，旧口径回到 `kelly_cap_only`",
        "candidate_mode_blocked_formal_mainline_no_synthetic_result": (
            "当前是正式主链默认口径，候选模式未获 research/compare 显式放行，已 blocked 并返回原信号，不生成替代业务结果"
        ),
        "shrink_by_low_posterior": "Bayes 后验偏弱，所以整体缩仓",
        "shrink_by_low_bucket_p10": "该分数桶保守收益偏弱，所以额外缩仓",
        "boost_by_high_posterior": "Bayes 后验偏强，所以允许适度放大",
        "cap_by_volatility": "波动率过高，单票仓位被上限压回",
        "learning_intent_governed_apply_guard_blocked": "原始学习意图没有直接放行，必须先经过正式控仓/预算/执行约束后才能落到最终仓位",
    }
    return mapping.get(key, key or "未知")


def _humanize_trade_permission_mode(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "sell_only": "只允许卖出/减仓",
        "capped_reentry": "受限再入场",
        "normal": "正常",
    }
    return mapping.get(key, key or "未知")


def _humanize_auto_review_status(value: object) -> str:
    key = str(value or "").strip().lower()
    mapping = {
        "ok": "正常",
        "success": "正常",
        "unchanged": "未切换",
        "partial_error": "证据不足，沿用基线",
        "failed": "失败",
        "error": "异常",
        "missing": "未生成",
        "unknown": "未知",
    }
    return mapping.get(key, key or "未知")


def _humanize_risk_hard_limit_reason(value: object) -> str:
    text = str(value or "").strip()
    if text.startswith("peak_drawdown_breached:"):
        return "峰值回撤超过阈值"
    if text == "reentry_governance:wait":
        return "再入场治理仍在等待"
    if text == "recovery_evidence_not_ready":
        return "恢复证据未就绪"
    return text


def _build_final_action_summary_line(
    *,
    signals: Sequence[Mapping[str, object]] | None,
    diagnostics: Mapping[str, object] | None,
    orders: Sequence[Mapping[str, object]] | None,
) -> str:
    order_rows = [row for row in (orders or []) if isinstance(row, dict)]
    signal_rows = [row for row in (signals or []) if isinstance(row, dict)]
    if not order_rows and not signal_rows:
        return ""

    buy_actions = {"buy", "new", "add"}
    sell_actions = {"sell", "clear", "reduce"}
    buy_order_count = sum(
        1
        for row in order_rows
        if str(row.get("action") or row.get("action_type") or "").strip().lower() in buy_actions
    )
    sell_order_count = sum(
        1
        for row in order_rows
        if str(row.get("action") or row.get("action_type") or "").strip().lower() in sell_actions
    )
    buy_signal_count = sum(
        1
        for row in signal_rows
        if str(row.get("signal_action") or "").strip().lower() in buy_actions
    )

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    exec_diag = _dict_child_value(diag, "executable_orders")
    exec_summary = _dict_child_value(exec_diag, "summary")
    reason_code = str(exec_summary.get("reason_code") or "").strip()
    reason_text = _humanize_executable_orders_reason(reason_code)
    permissions = _dict_child_value(diag, "risk_trade_permissions")
    hard_limits = _dict_child_value(diag, "risk_hard_limits")
    reentry = _dict_child_value(_dict_child_value(hard_limits, "evidence"), "reentry_governance")

    bits: list[str] = []
    if buy_order_count <= 0:
        bits.append("没有买入订单")
    else:
        bits.append(f"买入订单 {buy_order_count} 条")
    if sell_order_count > 0:
        bits.append(f"卖出/减仓订单 {sell_order_count} 条")
    if reason_text:
        bits.append(reason_text)

    detail_bits: list[str] = []
    permission_mode = str(permissions.get("permission_mode") or "").strip()
    if permission_mode:
        detail_bits.append(f"交易权限={_humanize_trade_permission_mode(permission_mode)}")
    if permissions.get("allow_new_buy") is False:
        detail_bits.append("新买入权限=否")
    hard_reasons = [
        _humanize_risk_hard_limit_reason(item)
        for item in _as_list(hard_limits.get("reasons"))
        if str(item or "").strip()
    ]
    if hard_reasons:
        detail_bits.append("风控原因=" + "、".join(hard_reasons[:2]))
    reentry_reason = str(reentry.get("reason") or "").strip()
    if reentry_reason:
        detail_bits.append(_humanize_risk_hard_limit_reason(reentry_reason))
    if buy_order_count <= 0 and buy_signal_count <= 0:
        detail_bits.append("上游正式信号没有买入/加仓")

    line = "；".join(bits)
    if detail_bits:
        line += "。关键原因：" + "；".join(detail_bits)
    return line


def _humanize_position_sizing_target_owner(value: object) -> str:
    key = str(value or "").strip()
    mapping = {
        "upstream_target_position": "上游安全目标仓位（不是 PositionSizing 自己改出来的目标）",
    }
    return mapping.get(key, key or "未知")


def _humanize_position_sizing_mode(value: object, *, formal_boundary: Mapping[str, object] | None = None) -> str:
    key = str(value or "").strip()
    boundary = formal_boundary if isinstance(formal_boundary, dict) else {}
    if key == "learning_intent_successor_v1" and boundary.get("target_owner_effective") == "upstream_target_position":
        return "候选学习意图v1（仅隔离对照，不接管正式仓位）"
    mapping = {
        "off": "关闭",
        "kelly_cap_only": "基础仓位上限",
        "bayes_kelly": "Bayes/Kelly 候选缩仓模式",
        "bayes_kelly_sizing_overlay_v0": "Bayes/Kelly overlay 候选模式（仅研究对照）",
        "market_regime_position_overlay_v1": "市场四态仓位上限v1（正式默认）",
        "market_regime_position_overlay_4state_candidate_v1": "四态仓位候选v1（仅隔离对照）",
    }
    return mapping.get(key, key or "未知")


def _humanize_position_sizing_behavior_scope(value: object) -> str:
    key = str(value or "").strip()
    mapping = {
        "cap_shrink_fail_closed_only": "只允许压上限、缩仓、证据不足时阻断或保守约束",
    }
    return mapping.get(key, key or "未知")


def _humanize_position_sizing_candidate_scope(value: object) -> str:
    key = str(value or "").strip()
    mapping = {
        "research_compare_only": "只允许在隔离 compare / diagnostics 中改候选仓位",
        "formal_mainline_blocked": "正式主链默认拦住，不允许候选模式直接改最终仓位",
    }
    return mapping.get(key, key or "未知")


def _humanize_budget_block_reason(reason: object) -> str:
    raw = str(reason or "").strip()
    if not raw:
        return "未记录"
    mapping = {
        "approved_buying_power_exhausted": "席位可买资金已耗尽",
        "deployable_cash_exhausted": "可动用现金已耗尽",
    }
    parts = [mapping.get(part, part) for part in raw.split("+") if str(part).strip()]
    return "；".join(parts) if parts else raw


def _is_rl_mainline_signal_row(row: Mapping[str, object] | None) -> bool:
    payload = row if isinstance(row, dict) else {}
    if str(payload.get("decision_source") or "").strip() == "trader_rl_incumbent_serving":
        return True
    if str(payload.get("rl_manifest_path") or "").strip():
        return True
    if str(payload.get("rl_artifact_id") or "").strip():
        return True
    return isinstance(payload.get("rl_signature_summary"), dict)


def _learning_intent_source_label(row: Mapping[str, object] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    source = (
        payload.get("learning_intent_behavior_source")
        or payload.get("local_intended_target_position_source")
        or payload.get("local_urgency_source")
    )
    key = str(source or "").strip()
    if not key:
        return "未知"
    return _LEARNING_INTENT_SOURCE_LABELS.get(key, key)


def _build_rl_position_reason_rows(full_plan: Mapping[str, object] | None) -> tuple[JsonRows, str]:
    payload = full_plan if isinstance(full_plan, dict) else {}
    signal_rows = _list_child_value(payload, "signals")
    rows: JsonRows = []
    blocked_count = 0
    for row in signal_rows[:30]:
        if not isinstance(row, dict) or not _is_rl_mainline_signal_row(row):
            continue
        seat_budget_ok = row.get("seat_budget_ok")
        if seat_budget_ok is False:
            blocked_count += 1
        target_value = (
            row.get("local_intended_target_position_before_position_sizing")
            if row.get("local_intended_target_position_before_position_sizing") is not None
            else None
        )
        urgency_value = row.get("local_urgency_before_rebalance_scheduler")
        urgency_source = _learning_intent_source_label(
            {
                "local_urgency_source": row.get("local_urgency_source"),
                "learning_intent_behavior_source": row.get("learning_intent_behavior_source"),
            }
        )
        rl_manifest_path = str(row.get("rl_manifest_path") or "").strip()
        rows.append(
            {
                "标的": _format_symbol_with_name(row.get("symbol")),
                "席位": _label_trader(row.get("owner_trader") or row.get("seat_id")),
                "当前仓位": _fmt_pct_text(row.get("current_position")),
                "学习意图仓位": _fmt_pct_text(target_value),
                "意图来源": _learning_intent_source_label(row),
                "意图缺口": _fmt_pct_text(row.get("delta_target_position")),
                "推进速度": f"{_fmt_pct_text(urgency_value)}｜{urgency_source or '未知'}",
                "预算状态": (
                    "通过"
                    if seat_budget_ok is True
                    else f"受阻｜{_humanize_budget_block_reason(row.get('budget_block_reason'))}"
                    if seat_budget_ok is False
                    else "未知"
                ),
                "动作模式": str(row.get("seat_action_mode") or "未知"),
                "模型工件": str(row.get("rl_artifact_id") or "未知"),
                "模型路径": rl_manifest_path or "未知",
                "分数来源": str(row.get("policy_entry_score_source") or "未知"),
            }
        )

    rows.sort(key=lambda item: (0 if str(item.get("预算状态") or "").startswith("受阻") else 1, str(item.get("标的") or "")))
    summary = ""
    if rows:
        summary = f"学习意图信号={len(rows)} 条"
        if blocked_count > 0:
            summary += f"｜预算受阻={blocked_count} 条"
    return rows, summary


def _build_portfolio_context_guard_readout(full_plan: Mapping[str, object] | None) -> JsonDict | None:
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = _dict_child(payload, "diagnostics")
    per_trader = _dict_child(diagnostics, "per_trader")
    if not per_trader:
        return None

    rows: JsonRows = []
    dropped_terminal_total = 0

    for trader_name in _ordered_trader_keys(per_trader):
        diag = _dict_child(per_trader, trader_name)
        rl_summary = _dict_child(diag, "rl_serving_summary")
        decision_source = str(
            rl_summary.get("decision_source")
            or diag.get("decision_source")
            or ""
        ).strip()
        if decision_source != "trader_rl_incumbent_serving":
            continue
        guard = _dict_child(rl_summary, "portfolio_context_guard")
        if not guard:
            continue

        input_keys = _nonempty_str_list(guard.get("input_keys"))
        kept_keys = _nonempty_str_list(guard.get("kept_keys"))
        dropped_terminal_keys = _nonempty_str_list(guard.get("dropped_terminal_like_keys"))
        dropped_terminal_total += len(dropped_terminal_keys)
        rows.append(
            {
                "席位": _label_trader(trader_name),
                "护栏策略": str(guard.get("policy") or "未知"),
                "原始输入": "、".join(input_keys) if input_keys else "未记录",
                "保留输入": "、".join(kept_keys) if kept_keys else "无",
                "挡掉终局类字段": "、".join(dropped_terminal_keys) if dropped_terminal_keys else "无",
            }
        )

    if not rows:
        return None

    summary_bits = [f"已核对 {len(rows)} 个 RL 席位输入护栏"]
    if rows:
        kept_union = sorted(
            {
                str(key).strip()
                for row in rows
                for key in str(row.get("保留输入") or "").split("、")
                if str(key).strip() and str(key).strip() != "无"
            }
        )
        if kept_union:
            summary_bits.append("统一保留=" + "、".join(kept_union))
    if dropped_terminal_total > 0:
        summary_bits.append(f"本次共挡掉 {dropped_terminal_total} 个终局类字段")

    return {
        "summary_line": "｜".join(summary_bits),
        "note": "人话：RL 正式入口现在只该看席位快照这类当前位置事实，Team Gate / promotion 这类最终裁决字段若出现在输入里，会被这道护栏挡掉。",
        "rows": rows,
    }


def _humanize_step_c_shadow_attribution_hint(value: object) -> str:
    key = str(value or "").strip()
    return _STEP_C_SHADOW_ATTRIBUTION_HINT_LABELS.get(key, key or "未记录")


def _fallback_step_c_path_guardrail(field_name: str) -> JsonDict:
    return dict(_STEP_C_FALLBACK_PATH_GUARDRAILS.get(field_name, {}))


def _build_step_c_path_guardrail(
    *,
    payload: Mapping[str, object],
    field_name: str,
) -> JsonDict:
    next_candidate = _dict_child(payload, "rl_step_c_next_apply_candidate")
    if str(next_candidate.get("field") or "").strip() == field_name:
        return {
            "path_human_read": str(next_candidate.get("path_human_read") or "").strip(),
            "must_not_read_as": _nonempty_str_list(next_candidate.get("must_not_read_as")),
        }

    overview = _dict_child(payload, "responsibility_layers_completion_overview")
    step_c_matrix = _dict_child(overview, "step_c_field_matrix")
    final_status_summary = _dict_child(step_c_matrix, "final_status_summary")
    field_summary = _dict_child(final_status_summary, field_name)
    if field_summary:
        return {
            "path_human_read": str(field_summary.get("human_read") or "").strip(),
            "must_not_read_as": _nonempty_str_list(field_summary.get("must_not_read_as")),
        }
    return _fallback_step_c_path_guardrail(field_name)


def _build_step_c_shadow_readout(full_plan: Mapping[str, object] | None) -> JsonDict | None:
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = _dict_child(payload, "diagnostics")
    per_trader = _dict_child(diagnostics, "per_trader")
    if not per_trader:
        return None

    rows: JsonRows = []
    field_names: set[str] = set()
    passed_count = 0

    for trader_name in _ordered_trader_keys(per_trader):
        diag = _dict_child(per_trader, trader_name)
        rl_summary = _dict_child(diag, "rl_serving_summary")
        shadow = _dict_child(rl_summary, "step_c_shadow_summary")
        if not shadow:
            shadow = _dict_child(diag, "rl_step_c_shadow_summary")
        if not shadow:
            continue
        field_name = str(shadow.get("field_under_test") or "").strip()
        if field_name:
            field_names.add(field_name)
        local_shadow_passed = bool(shadow.get("local_shadow_passed"))
        if local_shadow_passed:
            passed_count += 1
        difference_symbol_count = _int_or_default(shadow.get("difference_symbol_count"))
        allowed_difference_symbol_count = _int_or_default(shadow.get("allowed_difference_symbol_count"))
        unexpected_difference_symbol_count = _int_or_default(shadow.get("unexpected_difference_symbol_count"))
        diff_summary_parts: list[str] = [f"差异标的={difference_symbol_count}"]
        if allowed_difference_symbol_count > 0:
            diff_summary_parts.append(f"允许差异={allowed_difference_symbol_count}")
        if unexpected_difference_symbol_count > 0:
            diff_summary_parts.append(f"异常差异={unexpected_difference_symbol_count}")
        if str(field_name) == "ranked_symbols":
            source = str(shadow.get("shadow_ranked_symbols_source") or "").strip()
            if source:
                diff_summary_parts.append(f"替代顺序={source}")
        path_guardrail = _build_step_c_path_guardrail(payload=payload, field_name=field_name)
        must_not_read_as = _nonempty_str_list(path_guardrail.get("must_not_read_as"))
        skeleton_stable = (
            bool(shadow.get("row_contract_stable"))
            and bool(shadow.get("action_counts_stable"))
            and bool(shadow.get("seat_action_mode_counts_stable"))
        )

        rows.append(
            {
                "席位": _label_trader(trader_name),
                "测试字段": field_name or "未知",
                "结果": "通过" if local_shadow_passed else "关注",
                "骨架稳定": _yes_no(skeleton_stable),
                "投影稳定": _yes_no(shadow.get("projection_stable")),
                "差异摘要": "｜".join(diff_summary_parts),
                "归因提示": _humanize_step_c_shadow_attribution_hint(shadow.get("attribution_hint")),
                "路径读法": str(path_guardrail.get("path_human_read") or "按当前 Step C 只读证据继续复核"),
                "禁止误读": " / ".join(must_not_read_as) if must_not_read_as else "不得解读成 RL 主线放权",
            }
        )

    if not rows:
        return None

    summary_bits = [f"已核对 {len(rows)} 个 RL 席位的 Step C 局部 shadow", f"通过={passed_count}"]
    if field_names:
        summary_bits.append("字段=" + "、".join(sorted(field_names)))

    return {
        "summary_line": "｜".join(summary_bits),
        "note": "人话：这块不是比谁更赚钱，而是看把某项输入缩掉后，RL 主链有没有被带坏，差异能不能清楚归因；页面只展示只读边界，不代表允许删除 RL 输入或改变订单仓位。",
        "rows": rows,
    }


def _build_position_sizing_reason_sheet(full_plan: Mapping[str, object] | None) -> JsonDict:
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = _dict_child_value(payload, "diagnostics")
    signals = [row for row in _as_list(payload.get("signals")) if isinstance(row, dict)]
    trading_plan = _dict_child_value(payload, "trading_plan")
    orders = [row for row in _as_list(trading_plan.get("orders")) if isinstance(row, dict)]
    ps = _dict_child_value(diagnostics, "position_sizing")
    rs = _dict_child_value(diagnostics, "rebalance_scheduler")
    generation_limits = _dict_child_value(diagnostics, "generation_limits")
    position_budget = _dict_child_value(diagnostics, "position_budget")
    trading_policy = _dict_child_value(payload, "trading_policy")

    weekly_review = _try_read_json_dict(Path("runtime_data") / "weekly_governance_review_last.json") or {}
    weekly_results = _dict_child_value(weekly_review, "results")
    auto_review = _dict_child_value(weekly_results, "position_sizing_auto_review")
    compare_refresh = _dict_child_value(auto_review, "compare_refresh")
    compare_batch_summary = _dict_child_value(compare_refresh, "batch_summary")
    auto_policy = _dict_child_value(auto_review, "policy")
    promotion = _dict_child_value(auto_review, "promotion")

    decision_rows = []
    if ps:
        formal_boundary = _dict_child_value(ps, "formal_boundary")
        decision_rows = [
            {
                "字段": "请求模式",
                "值": _humanize_position_sizing_mode(ps.get("mode_requested"), formal_boundary=formal_boundary),
            },
            {
                "字段": "实际模式",
                "值": _humanize_position_sizing_mode(ps.get("mode_effective"), formal_boundary=formal_boundary),
            },
            {"字段": "请求应用方式", "值": str(ps.get("apply_mode_requested") or "未知")},
            {"字段": "实际应用方式", "值": str(ps.get("apply_mode_effective") or "未知")},
            {"字段": "状态", "值": str(ps.get("status") or "未知")},
            {"字段": "今日原因", "值": _humanize_position_sizing_reason(ps.get("reason"))},
        ]
        if formal_boundary:
            decision_rows.extend(
                [
                    {
                        "字段": "正式目标拥有者",
                        "值": _humanize_position_sizing_target_owner(
                            formal_boundary.get("target_owner_effective")
                        ),
                    },
                    {
                        "字段": "正式允许动作",
                        "值": _humanize_position_sizing_behavior_scope(
                            formal_boundary.get("behavior_scope_effective")
                        ),
                    },
                    {
                        "字段": "候选目标是否接管正式仓位",
                        "值": _yes_no(formal_boundary.get("successor_target_candidate_used_for_behavior")),
                    },
                    {
                        "字段": "Bayes候选是否允许改仓位",
                        "值": _yes_no(formal_boundary.get("candidate_behavior_allowed")),
                    },
                    {
                        "字段": "Bayes候选当前边界",
                        "值": _humanize_position_sizing_candidate_scope(
                            formal_boundary.get("candidate_behavior_scope")
                        ),
                    },
                    {
                        "字段": "Bayes候选是否被主链拦住",
                        "值": _yes_no(formal_boundary.get("candidate_mode_blocked")),
                    },
                    {
                        "字段": "Bayes候选阻断输出",
                        "值": str(
                            formal_boundary.get("candidate_mode_blocked_output_policy")
                            or formal_boundary.get("candidate_mode_safe_fallback")
                            or "未记录"
                        ),
                    },
                ]
            )
            blocked_reason = formal_boundary.get("candidate_mode_blocked_reason")
            if blocked_reason:
                decision_rows.append(
                    {
                        "字段": "Bayes候选阻断原因",
                        "值": _humanize_position_sizing_reason(blocked_reason),
                    }
                )

    auto_rows = []
    auto_mode_resolution = _dict_child_value(ps, "auto_mode_resolution")
    auto_status = str(auto_mode_resolution.get("status") or "").strip().lower()
    if auto_mode_resolution and auto_status not in {"", "not_applicable"}:
        auto_rows = [
            {"字段": "auto 解析状态", "值": str(auto_mode_resolution.get("status") or "未知")},
            {"字段": "策略选中的模式", "值": str(auto_mode_resolution.get("selected_mode_by_policy") or "未知")},
            {"字段": "最终应用模式", "值": str(auto_mode_resolution.get("selected_mode_applied") or "未知")},
            {"字段": "策略是否允许正式生效", "值": _yes_no(auto_mode_resolution.get("policy_ready_for_governed_enforce"))},
            {"字段": "策略最新窗口", "值": str(auto_mode_resolution.get("policy_window_end_max") or "未知")},
            {"字段": "策略距今天数", "值": str(auto_mode_resolution.get("policy_age_days_vs_as_of") or "未知")},
            {"字段": "auto 说明", "值": _humanize_position_sizing_reason(auto_mode_resolution.get("reason"))},
        ]

    market_regime_rows = _build_market_regime_position_overlay_rows(ps)

    bayes_rows = []
    bayes_gate = _dict_child_value(ps, "bayes_gate")
    bayes_status = str(bayes_gate.get("status") or "").strip().lower()
    if bayes_gate and bayes_status not in {"", "not_applicable"}:
        cal = _dict_child_value(bayes_gate, "calibration")
        post = _dict_child_value(bayes_gate, "posterior")
        bayes_rows = [
            {"字段": "Bayes 门禁状态", "值": str(bayes_gate.get("status") or "未知")},
            {"字段": "Bayes 被请求模式", "值": str(bayes_gate.get("selected_mode") or "未知")},
            {"字段": "Bayes 未通过原因", "值": _humanize_position_sizing_reason(bayes_gate.get("reason"))},
            {"字段": "校准是否允许正式生效", "值": _yes_no(cal.get("ready_for_governed_enforce"))},
            {"字段": "校准样本总量", "值": str(cal.get("n_samples_total") or "未知")},
            {"字段": "后验是否允许正式生效", "值": _yes_no(post.get("ready_for_governed_enforce"))},
            {"字段": "后验证据最新窗口", "值": str(post.get("window_end_latest") or "未知")},
        ]

    governance_rows = []
    if auto_review:
        reason_metrics = _dict_child_value(compare_batch_summary, "reason_metrics")
        governance_rows = [
            {"字段": "本周自动复评状态", "值": _humanize_auto_review_status(auto_review.get("status"))},
            {"字段": "对比结果刷新状态", "值": _humanize_auto_review_status(compare_refresh.get("status"))},
            {"字段": "对比结果最新窗口", "值": str(reason_metrics.get("window_end_max") or "未知")},
            {"字段": "本周策略结论", "值": str(auto_policy.get("mode_selected") or "未知")},
            {"字段": "本周策略原因", "值": str(auto_policy.get("reason") or "未知")},
            {"字段": "是否发生切换", "值": _yes_no(promotion.get("changed"))},
            {"字段": "从", "值": str(promotion.get("from_mode") or "无历史")},
            {"字段": "到", "值": str(promotion.get("to_mode") or "未知")},
        ]

    downstream_rows = []
    if trading_policy or generation_limits or position_budget or rs:
        generation_limits_derived = _dict_child_value(generation_limits, "derived")
        market_regime_position = _dict_child_value(trading_policy, "market_regime_position")
        downstream_rows = [
            {
                "层": "交易政策",
                "说明": (
                    f"市场四态={market_regime_position.get('bucket_4_state') or '未知'}；"
                    f"目标现金比例={_fmt_pct_text(trading_policy.get('target_cash_ratio'))}"
                    + (
                        f"；{str(trading_policy.get('continuation_summary_line') or '').strip()}"
                        if str(trading_policy.get("continuation_summary_line") or "").strip()
                        else ""
                    )
                ),
            },
            {
                "层": "生成上限",
                "说明": (
                    "目标总仓位上限="
                    f"{_fmt_pct_text(generation_limits_derived.get('target_gross_exposure_effective'))}"
                ),
            },
            {
                "层": "仓位预算",
                "说明": (
                    f"预算后总仓位={_fmt_pct_text(position_budget.get('total_exposure_after'))}；"
                    f"剩余未分配={_fmt_pct_text(position_budget.get('remaining_unallocated'))}"
                ),
            },
            {
                "层": "分批执行",
                "说明": (
                    f"模式={rs.get('mode_effective') or '未知'}；"
                    f"状态={rs.get('status') or '未知'}；原因={rs.get('reason') or '未知'}"
                ),
            },
        ]

    per_symbol_rows: JsonRows = []
    per_symbol = _dict_child_value(ps, "per_symbol")
    for sym, row in per_symbol.items():
        if not isinstance(row, dict):
            continue
        per_symbol_rows.append(
            {
                "标的": _format_symbol_with_name(sym),
                "原始目标仓位": _fmt_pct_text(row.get("base_target_position")),
                "Kelly 上限": _fmt_pct_text(row.get("kelly_cap")),
                "后验放大系数": (f"{_float_or_default(row.get('posterior_scale')):.3f}" if row.get("posterior_scale") is not None else "未知"),
                "后验收缩系数": (f"{_float_or_default(row.get('posterior_shrink')):.3f}" if row.get("posterior_shrink") is not None else "未知"),
                "分桶收缩系数": (f"{_float_or_default(row.get('bucket_shrink')):.3f}" if row.get("bucket_shrink") is not None else "未知"),
                "最终目标仓位": _fmt_pct_text(row.get("final_target_position")),
                "原因": "；".join([_humanize_position_sizing_reason(x) for x in _as_list(row.get("reasons")) if str(x)]) or "无",
            }
        )
    per_symbol_rows.sort(key=lambda r: (0 if r.get("原始目标仓位") != r.get("最终目标仓位") else 1, str(r.get("标的") or "")))
    rl_signal_rows, rl_signal_summary_line = _build_rl_position_reason_rows(payload)
    portfolio_context_guard = _build_portfolio_context_guard_readout(payload)
    step_c_shadow_readout = _build_step_c_shadow_readout(payload)

    formal_boundary = _dict_child_value(ps, "formal_boundary")
    mode_effective = _humanize_position_sizing_mode(ps.get("mode_effective"), formal_boundary=formal_boundary)
    headline = f"今天最终仓位模式：{mode_effective}"
    if auto_review:
        headline += f"｜本周自动复评：{_humanize_auto_review_status(auto_review.get('status'))}"

    return {
        "headline": headline,
        "final_action_summary_line": _build_final_action_summary_line(
            signals=signals,
            diagnostics=diagnostics,
            orders=orders,
        ),
        "decision_rows": decision_rows,
        "auto_rows": auto_rows,
        "market_regime_rows": market_regime_rows,
        "bayes_rows": bayes_rows,
        "governance_rows": governance_rows,
        "downstream_rows": downstream_rows,
        "per_symbol_rows": per_symbol_rows[:12],
        "rl_signal_rows": rl_signal_rows[:20],
        "rl_signal_summary_line": rl_signal_summary_line,
        "portfolio_context_guard": portfolio_context_guard,
        "step_c_shadow_readout": step_c_shadow_readout,
        "facts_only": True,
    }


def render_position_sizing_reason_sheet(*, full_plan: Mapping[str, object]) -> None:
    def _rows_to_map(rows: object) -> dict[str, str]:
        out: dict[str, str] = {}
        if not isinstance(rows, list):
            return out
        for row in rows:
            if not isinstance(row, dict):
                continue
            key = str(row.get("字段") or "").strip()
            if not key:
                continue
            out[key] = str(row.get("值") or "未知")
        return out

    sheet = _build_position_sizing_reason_sheet(full_plan)
    st.markdown("###  仓位原因解释")
    st.caption("这块只解释今天最终仓位为什么是这样，不解释为什么选中这只股票。先看结论，再按需展开细节。")
    st.write(str(sheet.get("headline") or "今天没有可解释的仓位证据"))

    decision_map = _rows_to_map(sheet.get("decision_rows"))
    bayes_map = _rows_to_map(sheet.get("bayes_rows"))
    governance_map = _rows_to_map(sheet.get("governance_rows"))
    downstream_rows = _list_child_value(sheet, "downstream_rows")
    downstream_layers = "、".join(
        [str(row.get("层") or "").strip() for row in downstream_rows if isinstance(row, dict) and str(row.get("层") or "").strip()]
    )

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("最终模式", decision_map.get("实际模式", "未知"))
    with c2:
        if bayes_map:
            st.metric("Bayes 门禁", bayes_map.get("Bayes 门禁状态", "未知"))
        else:
            st.metric("本周复评", governance_map.get("本周自动复评状态", "无"))
    with c3:
        st.metric("后续压仓层", str(len(downstream_rows)))

    reason_line = decision_map.get("今日原因", "未知")
    auto_status = governance_map.get("本周自动复评状态", "无")
    downstream_line = downstream_layers or "无"
    st.write(f"今天仓位为什么这样定：{reason_line}")
    final_action_summary_line = str(sheet.get("final_action_summary_line") or "").strip()
    if final_action_summary_line:
        st.write(f"今天最终操作怎么读：{final_action_summary_line}")
    st.write(f"本周自动复评：{auto_status}；后续仍可能继续压仓的层：{downstream_line}")

    if sheet.get("decision_rows") or sheet.get("auto_rows") or sheet.get("market_regime_rows") or sheet.get("bayes_rows") or sheet.get("governance_rows") or downstream_rows:
        with st.expander("查看规则判断与门禁细节", expanded=False):
            if sheet.get("decision_rows"):
                st.markdown("**今日最终结论**")
                st.table(sheet.get("decision_rows"))
            if sheet.get("auto_rows"):
                st.markdown("**auto 模式怎么判的**")
                st.table(sheet.get("auto_rows"))
            if sheet.get("market_regime_rows"):
                st.markdown("**市场仓位状态（facts-only）**")
                st.caption("这里只解释 PositionSizing 今天为什么给这个单票上限，不代表新增选股条件。")
                st.table(sheet.get("market_regime_rows"))
            if sheet.get("bayes_rows"):
                st.markdown("**Bayes 门禁**")
                st.table(sheet.get("bayes_rows"))
            if sheet.get("governance_rows"):
                st.markdown("**本周自动复评结果**")
                st.table(sheet.get("governance_rows"))
            if downstream_rows:
                st.markdown("**后面还有哪些层继续压仓**")
                st.table(downstream_rows)

    if sheet.get("rl_signal_rows"):
        with st.expander("查看单票缩放与 RL 细节", expanded=False):
            st.markdown("**今天每条 RL 信号为什么是这个仓位**")
            if sheet.get("rl_signal_summary_line"):
                st.caption(str(sheet.get("rl_signal_summary_line") or ""))
            st.table(sheet.get("rl_signal_rows"))
    portfolio_context_guard = sheet.get("portfolio_context_guard") if isinstance(sheet.get("portfolio_context_guard"), dict) else {}
    step_c_shadow_readout = sheet.get("step_c_shadow_readout") if isinstance(sheet.get("step_c_shadow_readout"), dict) else {}
    if portfolio_context_guard or step_c_shadow_readout:
        st.caption("RL 输入边界 / Step C 局部 shadow 已迁往 `RL研究专项`，不再混在仓位原因解释里。")
    if sheet.get("per_symbol_rows"):
        with st.expander("查看单票缩放过程（最多 12 只）", expanded=False):
            st.table(sheet.get("per_symbol_rows"))






def _build_seat_state_snapshot_readout(trader_evidence: Mapping[str, object] | None) -> JsonDict | None:
    payload = trader_evidence if isinstance(trader_evidence, dict) else {}
    summary = _dict_child_value(payload, "seat_state_snapshot_summary")
    by_trader = _dict_child_value(payload, "seat_state_snapshot_summary_by_trader")
    if not summary and not by_trader:
        return None

    merged_keys = list(dict.fromkeys(
        ["stable", "trend", "opportunistic", "explorer"]
        + [str(x) for x in by_trader.keys() if str(x)]
    ))
    rows: JsonRows = []
    for trader_key in merged_keys:
        trader_name = str(trader_key or "").strip()
        if not trader_name:
            continue
        node = _dict_child_value(by_trader, trader_name)
        if not node:
            continue
        constraints = [
            _label_constraint(x)
            for x in _as_list(node.get("constraints_applied"))
            if str(x)
        ]
        positions_summary = _dict_child_value(node, "positions_summary")
        evidence_status_line = _build_budget_evidence_status_line(
            {"evidence_source_summary": _dict_child_value(node, "evidence_source_summary")}
        )
        performance_text = _label_evidence_status(node.get("performance_evidence_status"))
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "seat_id": trader_name,
                "status": _label_status(node.get("status")),
                "assigned_signals": _int_or_default(node.get("assigned_signal_count")),
                "approved_buying_power": _fmt_money_readout(node.get("approved_buying_power")),
                "deployable_cash": _fmt_money_readout(node.get("deployable_cash")),
                "committed_capital": _fmt_money_readout(node.get("committed_capital")),
                "current_position_count": _int_or_default(positions_summary.get("symbol_count")),
                "positions": (
                    f"总{_int_or_default(positions_summary.get('symbol_count'))} / "
                    f"可卖{_int_or_default(positions_summary.get('sellable_symbol_count'))} / "
                    f"锁定{_int_or_default(positions_summary.get('locked_symbol_count'))}"
                ),
                "constraints": "；".join(constraints) if constraints else "无明显限制",
                "performance": performance_text,
                "evidence": evidence_status_line or "暂无证据来源摘要",
            }
        )

    source_versions = _dict_child_value(summary, "source_versions")
    summary_line_bits: list[str] = []
    if summary.get("as_of_date"):
        summary_line_bits.append(f"计划日={summary.get('as_of_date')}")
    if summary.get("seat_count") is not None:
        summary_line_bits.append(f"席位数={_int_or_default(summary.get('seat_count'))}")
    budget_version = str(source_versions.get("budget_version") or "").strip()
    if budget_version:
        summary_line_bits.append(f"预算版本={budget_version}")
    exposure_version = str(source_versions.get("exposure_version") or "").strip()
    if exposure_version:
        summary_line_bits.append(f"暴露版本={exposure_version}")

    return {
        "summary": dict(summary),
        "summary_line": "；".join(summary_line_bits),
        "rows": rows,
    }



def _sell_readout_scope_caption() -> str:
    return "这里只看当天交易计划与订单转换事实；窗口回测执行/拒单归因请看系统总览或晋升审核里的 execution_sanity。"



def _humanize_executable_orders_reason(reason_code: str | None) -> str | None:
    code = str(reason_code or "").strip().lower()
    if code == "sell_only":
        return "当天只生成了卖单"
    if code == "buy_and_sell":
        return "当天同时生成了买卖单"
    if code == "buy_only":
        return "当天只生成了买单"

    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成订单"
    if code == "no_orders_no_cash":
        return "没有可用现金且也没有可卖持仓，今天未形成订单"
    if code == "no_orders":
        return "今天未形成可执行订单"
    if code == "orders_unknown_mix":
        return "今天形成了订单，但订单类型摘要未识别"
    return f"执行摘要={code}" if code else None


def _humanize_explicit_sell_execution_reason(*, reason_code: str | None, missing_sell_order_count: int, explicit_sell_bypass_count: int) -> str | None:
    code = str(reason_code or "").strip().lower()
    missing = int(max(0, int(missing_sell_order_count or 0)))
    bypass = int(max(0, int(explicit_sell_bypass_count or 0)))
    if missing <= 0:
        if code == "sell_only":
            return "显式卖出已真正落成卖单"
        if code == "buy_and_sell":
            return "当天同时生成了买卖单，显式卖出已进入执行"
        return None

    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "no_orders" and bypass <= 0:
        return "当前仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    if code == "no_orders":
        return "执行层今天没有形成卖单，请继续检查订单转换摘要"
    if code == "sell_only":
        return "存在显式卖出信号，但今天只有部分真正落成卖单"
    if code == "buy_and_sell":
        return "当天同时生成了买卖单，但显式卖出今天只有部分真正落成卖单"
    if code == "buy_only":
        return "当天只生成了买单，显式卖出尚未真正落地"
    return f"执行摘要={code}" if code else None



def _humanize_explicit_sell_row_missing_reason(
    *,
    reason_code: str | None,
    sched_row: Mapping[str, object] | None,
    signal_row: Mapping[str, object] | None,
) -> str | None:
    code = str(reason_code or "").strip().lower()
    sched = sched_row if isinstance(sched_row, dict) else {}
    signal = signal_row if isinstance(signal_row, dict) else {}
    urgency_source = str(sched.get("local_urgency_source") or "").strip().lower()

    current_position = _float_or_none(sched.get("current_position"))
    final_target = _float_or_none(sched.get("final_target_position"))
    scheduled_target = _float_or_none(sched.get("scheduled_target_today"))
    sellable_shares = _float_or_none(signal.get("sellable_shares"))
    locked_shares_today = _float_or_none(signal.get("locked_shares_today"))

    if sellable_shares is not None and sellable_shares <= 0.0 and locked_shares_today is not None and locked_shares_today > 0.0:
        return "今天不可卖，新增仓位仍在锁定中（T+1）"
    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "buy_only":
        return "当天只生成了买单，卖出尚未真正落地"
    if urgency_source == "explicit_sell_bypass":
        return "显式清仓已直通执行层，但今天仍未形成卖单，请检查订单转换摘要"
    if code == "no_orders" and urgency_source:
        if current_position is not None and final_target is not None and scheduled_target is not None:
            if current_position > scheduled_target and scheduled_target > final_target:
                return "今天仍按日内分批推进，卖出只先推进一部分，A 股一手凑整下可能未落单"
        return "今天仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    return _humanize_executable_orders_reason(code)



def _summarize_sell_reason(row: Mapping[str, object] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    reasoning = str(payload.get("reasoning") or "").strip()
    rank_reason = str(payload.get("rank_reason") or "").strip()
    if "held_exit_minimal" in reasoning:
        return "持仓趋势/波动转弱，触发最小清仓"
    if "team_force_sell" in rank_reason:
        return "团队层保留了席位显式清仓意图"
    if reasoning:
        return reasoning
    if rank_reason:
        return rank_reason
    return "显式卖出"



def _humanize_reduce_execution_reason(*, reason_code: str | None, missing_reduce_order_count: int) -> str | None:
    code = str(reason_code or "").strip().lower()
    missing = int(max(0, int(missing_reduce_order_count or 0)))
    if missing <= 0:
        if code == "sell_only":
            return "减仓信号已真正落成卖单"
        if code == "buy_and_sell":
            return "当天同时生成了买卖单，减仓已进入执行"
        return None

    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成减仓卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "no_orders":
        return "当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"
    if code == "sell_only":
        return "存在显式卖出信号，但今天只有部分真正落成卖单"
    if code == "buy_and_sell":
        return "当天同时生成了买卖单，但减仓今天只有部分真正落成卖单"
    if code == "buy_only":
        return "当天只生成了买单，减仓尚未真正落地"
    return f"执行摘要={code}" if code else None



def _humanize_reduce_row_missing_reason(
    *,
    reason_code: str | None,
    sched_row: Mapping[str, object] | None,
    signal_row: Mapping[str, object] | None,
) -> str | None:
    code = str(reason_code or "").strip().lower()
    sched = sched_row if isinstance(sched_row, dict) else {}
    signal = signal_row if isinstance(signal_row, dict) else {}

    current_position = _float_or_none(sched.get("current_position"))
    final_target = _float_or_none(sched.get("final_target_position"))
    scheduled_target = _float_or_none(sched.get("scheduled_target_today"))
    sellable_shares = _float_or_none(signal.get("sellable_shares"))
    locked_shares_today = _float_or_none(signal.get("locked_shares_today"))

    if sellable_shares is not None and sellable_shares <= 0.0 and locked_shares_today is not None and locked_shares_today > 0.0:
        return "今天不可卖，新增仓位仍在锁定中（T+1）"
    if code == "no_orders_missing_price":
        return "缺少价格，今天无法生成减仓卖单"
    if code == "no_orders_no_cash":
        return "执行快照未形成可卖单，请优先检查持仓/价格口径"
    if code == "buy_only":
        return "当天只生成了买单，减仓尚未真正落地"
    if code == "no_orders":
        if current_position is not None and final_target is not None and scheduled_target is not None:
            if current_position > scheduled_target and scheduled_target >= final_target and final_target > 0.0:
                return "今天仍按日内分批推进，减仓只先推进一部分，A 股一手凑整下可能未落单"
        return "今天仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    return _humanize_executable_orders_reason(code)



def _humanize_signal_reasoning(row: Mapping[str, object] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    reasoning = str(payload.get("reasoning") or "").strip()
    if reasoning.startswith("held_add_minimal("):
        return "已有持仓且趋势继续稳健，先保守加仓"
    if reasoning.startswith("held_reduce_minimal("):
        return "已有持仓转弱，先减仓保护"
    if reasoning.startswith("held_exit_minimal("):
        return "已有持仓明显转弱，执行清仓"
    if reasoning.startswith("trend_up_low_vol("):
        return "趋势向上且波动较低，正常新买入"
    return reasoning


def _humanize_feature_set_id(feature_set_id: object) -> str:
    raw = str(feature_set_id or "").strip()
    if not raw:
        return ""
    bits = raw.split("__")
    if not bits:
        return raw
    label_parts: list[str] = [bits[0]]
    named_counts: dict[str, str] = {}
    for bit in bits[1:]:
        s = str(bit or "").strip()
        if not s:
            continue
        for prefix in ("tech", "fund", "sector", "cyq", "portfolio"):
            if s.startswith(prefix):
                named_counts[prefix] = s[len(prefix):]
                break
    if named_counts.get("sector") is not None:
        label_parts.append(f"板块{named_counts.get('sector')}")
    if named_counts.get("cyq") is not None:
        label_parts.append(f"筹码{named_counts.get('cyq')}")
    if named_counts.get("portfolio") is not None:
        label_parts.append(f"仓位{named_counts.get('portfolio')}")
    return " / ".join([str(x) for x in label_parts if str(x)])


def _build_observation_resolution_note(training_evidence: Mapping[str, object] | None) -> str:
    payload = training_evidence if isinstance(training_evidence, dict) else {}
    latest_complete_trade_date = str(payload.get("latest_complete_trade_date") or "").strip()
    latest_date_based_trade_date = str(payload.get("latest_date_based_complete_trade_date") or "").strip()
    resolution_status = str(payload.get("observation_latest_complete_trade_date_resolution_status") or "").strip().lower()
    suspend_exempt_count = _int_or_default(payload.get("observation_cyq_suspend_exempt_symbol_count"))
    suspend_exempt_sample = [
        str(x).strip()
        for x in _as_list(payload.get("observation_cyq_suspend_exempt_symbols_sample"))
        if str(x).strip()
    ]

    bits: list[str] = []
    if (
        latest_complete_trade_date
        and latest_date_based_trade_date
        and latest_complete_trade_date != latest_date_based_trade_date
    ):
        bits.append(f"日期快照齐日={latest_date_based_trade_date}")
        bits.append(f"筹码对齐后回退到={latest_complete_trade_date}")
    if suspend_exempt_count > 0 and resolution_status in {"", "exact_date_based_with_suspend_exemption", "exact_date_based"}:
        note = f"停牌豁免={suspend_exempt_count}只"
        if suspend_exempt_sample:
            note += f"（样本={','.join(suspend_exempt_sample[:3])}）"
        bits.append(note)
    return "；".join(bits)


def _build_signal_observation_brief(row: Mapping[str, object] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    training_evidence = _dict_child_value(payload, "training_evidence")
    schema = str(training_evidence.get("observation_schema_version") or "").strip()
    feature_set_id = str(training_evidence.get("feature_set_id") or "").strip()
    latest_complete_trade_date = str(training_evidence.get("latest_complete_trade_date") or "").strip()
    if not schema and not feature_set_id:
        return ""
    feature_label = _humanize_feature_set_id(feature_set_id) if feature_set_id else ""
    if schema and feature_label:
        base = f"输入配方={schema}（{feature_label}）"
    elif schema:
        base = f"输入配方={schema}"
    else:
        base = f"输入配方={feature_label}"
    if latest_complete_trade_date:
        base += f"｜齐日={latest_complete_trade_date}"
    resolution_note = _build_observation_resolution_note(training_evidence)
    if resolution_note:
        base += f"｜{resolution_note}"
    bucket_brief = _build_bucket_contract_brief(training_evidence)
    if bucket_brief:
        base += f"｜{bucket_brief}"
    return base


def _build_execution_observation_summary(signal_rows: Sequence[Mapping[str, object]] | None) -> str:
    rows = signal_rows if isinstance(signal_rows, list) else []
    values: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        brief = _build_signal_observation_brief(row)
        if brief:
            values.append(brief)
    if not values:
        return ""
    unique_values = sorted(set(values))
    if len(unique_values) == 1:
        return unique_values[0]
    return "输入配方=多套，请防止把不同 observation 结果混读"


def _build_signal_top_line(row: Mapping[str, object] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    symbol = str(payload.get("symbol") or "").strip()
    trader = _label_trader(payload.get("owner_trader") or payload.get("seat_id"))
    reasoning = str(payload.get("reasoning") or "").strip()
    signal_action = str(payload.get("signal_action") or "").strip().lower()
    seat_action_mode = str(payload.get("seat_action_mode") or "").strip().lower()
    has_position = bool(payload.get("has_position"))
    learning_intent_present = payload.get("local_intended_target_position_before_position_sizing") is not None
    target_position = _float_or_default(
        payload.get("local_intended_target_position_before_position_sizing")
        if learning_intent_present
        else payload.get("target_position") or 0.0
    )

    if reasoning.startswith("held_add_minimal(") or (has_position and seat_action_mode in {"active_buy", "limited_buy"} and signal_action not in {"reduce", "sell"}):
        action_label = "已持仓后保守加仓"
    elif signal_action == "reduce" or reasoning.startswith("held_reduce_minimal("):
        action_label = "减仓到计划目标"
    elif signal_action == "sell" or reasoning.startswith("held_exit_minimal("):
        action_label = "清仓卖出"
    else:
        action_label = "正常新买入" if target_position > 0.0 else "继续观察"

    bits = []
    if trader:
        bits.append(str(trader))
    bits.append(str(action_label))
    target_label = "学习意图仓位" if learning_intent_present else "计划目标仓位"
    bits.append(f"{target_label}={target_position * 100.0:.1f}%")
    source_label = _learning_intent_source_label(payload)
    if source_label != "未知":
        bits.append(f"来源={source_label}")
    reason_human = _humanize_signal_reasoning(payload)
    if reason_human:
        bits.append(f"原因={reason_human}")
    held_snapshot_brief = _build_signal_held_snapshot_brief(payload)
    if held_snapshot_brief:
        bits.append(held_snapshot_brief)
    observation_brief = _build_signal_observation_brief(payload)
    if observation_brief:
        bits.append(observation_brief)
    prefix = _format_symbol_with_name(symbol) or "未知标的"
    return f"{prefix}：" + "｜".join(bits)


def _summarize_reduce_reason(row: Mapping[str, object] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    reasoning = str(payload.get("reasoning") or "").strip()
    rank_reason = str(payload.get("rank_reason") or "").strip()
    if "held_reduce_minimal" in reasoning:
        return "持仓轻度走弱，先减仓保护利润"
    if "team_reduce" in rank_reason:
        return "团队层保留了席位减仓意图"
    if reasoning:
        return reasoning
    if rank_reason:
        return rank_reason
    return "减仓到计划目标"



def _build_explicit_sell_readout(
    *,
    signals: Sequence[Mapping[str, object]] | None,
    diagnostics: Mapping[str, object] | None,
    orders: Sequence[Mapping[str, object]] | None,
) -> JsonDict | None:
    signal_rows = [row for row in (signals or []) if isinstance(row, dict) and str(row.get("signal_action") or "").strip().lower() == "sell"]
    if not signal_rows:
        return None

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    exec_diag = _dict_child_value(diag, "executable_orders")
    sched = _dict_child_value(exec_diag, "rebalance_scheduler")
    sched_per_symbol = _dict_child_value(sched, "per_symbol")
    exec_summary = _dict_child_value(exec_diag, "summary")

    sell_order_symbols = {
        str(row.get("symbol") or "").strip()
        for row in (orders or [])
        if isinstance(row, dict) and str(row.get("action") or "").strip().lower() == "sell" and str(row.get("symbol") or "").strip()
    }

    rows: JsonRows = []
    with_order_count = 0
    bypass_count = 0
    for row in signal_rows:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        sched_row = _dict_child_value(sched_per_symbol, symbol)
        urgency_source = str(sched_row.get("local_urgency_source") or "").strip()
        executed = symbol in sell_order_symbols
        if executed:
            with_order_count += 1
        if urgency_source == "explicit_sell_bypass":
            bypass_count += 1
            scheduler_text = "显式清仓直通，不做日内分批"
        elif urgency_source:
            scheduler_text = f"按调度推进（{urgency_source}）"
        else:
            scheduler_text = "未记录调度摘要"
        row_readout: JsonDict = {
            "symbol": _format_symbol_with_name(symbol),
            "trader": _label_trader(row.get("owner_trader") or row.get("seat_id")),
            "plan_action": "清仓卖出",
            "reason": _summarize_sell_reason(row),
            "execution": "已生成卖单" if executed else "今天未生成卖单",
            "scheduler": scheduler_text,
        }
        if not executed:
            missing_reason = _humanize_explicit_sell_row_missing_reason(
                reason_code=str(exec_summary.get("reason_code") or "") or None,
                sched_row=sched_row,
                signal_row=row,
            )
            if missing_reason:
                row_readout["未落原因"] = missing_reason
        observation_brief = _build_signal_observation_brief(row)
        if observation_brief:
            row_readout["输入配方"] = observation_brief
        rows.append(row_readout)

    summary_bits = [f"显式卖出 {len(rows)} 条", f"已落卖单 {with_order_count} 条"]
    no_order_count = int(len(rows) - with_order_count)
    if no_order_count > 0:
        summary_bits.append(f"未落卖单 {no_order_count} 条")
    if bypass_count > 0:
        summary_bits.append(f"直通清仓 {bypass_count} 条")

    summary_reason = str(exec_summary.get("reason_code") or "").strip()
    summary_reason_human = _humanize_explicit_sell_execution_reason(
        reason_code=summary_reason,
        missing_sell_order_count=no_order_count,
        explicit_sell_bypass_count=bypass_count,
    )
    if summary_reason_human:
        summary_bits.append(f"原因={summary_reason_human}")
    observation_summary = _build_execution_observation_summary(signal_rows)
    if observation_summary:
        summary_bits.append(observation_summary)

    return {
        "summary_line": "；".join(summary_bits),
        "rows": rows,
        "with_order_count": int(with_order_count),
        "no_order_count": int(no_order_count),
        "bypass_count": int(bypass_count),
    }





def _build_reduce_readout(
    *,
    signals: Sequence[Mapping[str, object]] | None,
    diagnostics: Mapping[str, object] | None,
    orders: Sequence[Mapping[str, object]] | None,
) -> JsonDict | None:
    signal_rows = [row for row in (signals or []) if isinstance(row, dict) and str(row.get("signal_action") or "").strip().lower() == "reduce"]
    if not signal_rows:
        return None

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    exec_diag = _dict_child_value(diag, "executable_orders")
    sched = _dict_child_value(exec_diag, "rebalance_scheduler")
    sched_per_symbol = _dict_child_value(sched, "per_symbol")
    exec_summary = _dict_child_value(exec_diag, "summary")

    sell_order_symbols = {
        str(row.get("symbol") or "").strip()
        for row in (orders or [])
        if isinstance(row, dict) and str(row.get("action") or "").strip().lower() == "sell" and str(row.get("symbol") or "").strip()
    }

    rows: JsonRows = []
    with_order_count = 0
    for row in signal_rows:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        sched_row = _dict_child_value(sched_per_symbol, symbol)
        urgency_source = str(sched_row.get("local_urgency_source") or "").strip()
        executed = symbol in sell_order_symbols
        if executed:
            with_order_count += 1
        scheduler_text = f"按调度推进（{urgency_source}）" if urgency_source else "未记录调度摘要"
        row_readout: JsonDict = {
            "symbol": _format_symbol_with_name(symbol),
            "trader": _label_trader(row.get("owner_trader") or row.get("seat_id")),
            "plan_action": "减仓到计划目标",
            "reason": _summarize_reduce_reason(row),
            "execution": "已生成卖单" if executed else "今天未生成卖单",
            "scheduler": scheduler_text,
        }
        target_position = _float_or_none(row.get("local_intended_target_position_before_position_sizing"))
        if target_position is not None:
            row_readout["学习意图仓位"] = f"{target_position * 100:.1f}%"
            target_source = _learning_intent_source_label(row)
            if target_source != "未知":
                row_readout["目标来源"] = target_source
        if not executed:
            missing_reason = _humanize_reduce_row_missing_reason(
                reason_code=str(exec_summary.get("reason_code") or "") or None,
                sched_row=sched_row,
                signal_row=row,
            )
            if missing_reason:
                row_readout["未落原因"] = missing_reason
        observation_brief = _build_signal_observation_brief(row)
        if observation_brief:
            row_readout["输入配方"] = observation_brief
        rows.append(row_readout)

    summary_bits = [f"减仓信号 {len(rows)} 条", f"已落减仓卖单 {with_order_count} 条"]
    no_order_count = int(len(rows) - with_order_count)
    if no_order_count > 0:
        summary_bits.append(f"未落减仓卖单 {no_order_count} 条")

    preview_bits = []
    for row in rows[:2]:
        symbol = str(row.get("symbol") or "").strip()
        target_text = str(row.get("学习意图仓位") or "").strip()
        if symbol and target_text:
            preview_bits.append(f"{_format_symbol_with_name(symbol)}->{target_text}")
    if preview_bits:
        summary_bits.append("学习意图=" + ", ".join(preview_bits))

    summary_reason = str(exec_summary.get("reason_code") or "").strip()
    summary_reason_human = _humanize_reduce_execution_reason(
        reason_code=summary_reason,
        missing_reduce_order_count=no_order_count,
    )
    if summary_reason_human:
        summary_bits.append(f"原因={summary_reason_human}")
    observation_summary = _build_execution_observation_summary(signal_rows)
    if observation_summary:
        summary_bits.append(observation_summary)

    return {
        "summary_line": "；".join(summary_bits),
        "rows": rows,
        "with_order_count": int(with_order_count),
        "no_order_count": int(no_order_count),
    }




def _build_order_policy_scope_readout(orders: Sequence[Mapping[str, object]] | None) -> JsonDict | None:
    rows = [dict(x) for x in (orders or []) if isinstance(x, dict)]
    if not rows:
        return None
    seat_count = 0
    global_count = 0
    missing_count = 0
    reason_counts: dict[str, int] = {}
    for row in rows:
        scope = str(row.get("policy_scope") or "").strip().lower()
        if scope == "seat":
            seat_count += 1
        elif scope == "global":
            global_count += 1
            reason = str(row.get("override_reason") or "").strip()
            if reason:
                reason_counts[reason] = int(reason_counts.get(reason, 0) or 0) + 1
        else:
            missing_count += 1
    if global_count > 0:
        headline = f"今天有 {global_count} 条全局覆盖订单，不能全部算席位自主动作"
    elif seat_count > 0:
        headline = f"今天订单以席位自主动作为主（seat={seat_count}）"
    else:
        headline = "今天订单缺少清晰动作归因"
    bits = [f"seat={seat_count}", f"global={global_count}"]
    if missing_count > 0:
        bits.append(f"未标作用域={missing_count}")
    human_reason_counts, human_reason_summary_line = _humanize_override_reason_counts(reason_counts)
    note = human_reason_summary_line
    return {
        "headline": headline,
        "summary_line": "；".join(bits),
        "note": note,
        "seat_count": int(seat_count),
        "global_count": int(global_count),
        "missing_count": int(missing_count),
        "override_reason_counts": dict(reason_counts),
        "override_reason_counts_human": dict(human_reason_counts),
        "override_reason_summary_line": human_reason_summary_line,
    }

def _build_learned_fields_verify_readout(diagnostics: Mapping[str, object] | None) -> JsonDict | None:
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    summary = _dict_child_value(diag, "learned_fields_verify_summary")
    if not summary:
        return None
    readout = _dict_child_value(summary, "business_readout")
    by_trader = _dict_child_value(summary, "by_trader")
    summary_bits = [
        f"trader={_int_or_default(summary.get('traders_total'))}",
        f"ready={_int_or_default(summary.get('traders_ready_for_min_shadow_verify'))}",
        f"sell_path={_int_or_default(summary.get('traders_with_shadow_sell_path_observed'))}",
    ]
    missing = _list_child_value(summary, "traders_missing_sell_side_evidence")
    if missing:
        summary_bits.append("缺卖出证据=" + ",".join(str(x) for x in missing if str(x)))
    snapshot_missing = _int_or_default(summary.get("traders_with_eval_sell_but_shadow_snapshot_missing_count"))
    if snapshot_missing > 0:
        summary_bits.append(f"snapshot偏保守={snapshot_missing}")
    risk_response_count = _int_or_default(summary.get("traders_with_risk_response_observed_count"))
    if risk_response_count > 0:
        summary_bits.append(f"风险响应={risk_response_count}")
    buy_reallocation_count = _int_or_default(summary.get("traders_with_buy_reallocation_observed_count"))
    if buy_reallocation_count > 0:
        summary_bits.append(f"买入回填={buy_reallocation_count}")
    cash_reserve_count = _int_or_default(summary.get("traders_with_cash_reserve_observed_count"))
    if cash_reserve_count > 0:
        summary_bits.append(f"现金留存={cash_reserve_count}")
    stop_loss_adding_risk_count = _int_or_default(summary.get("traders_with_stop_loss_adding_risk_count"))
    if stop_loss_adding_risk_count > 0:
        summary_bits.append(f"止损逆加仓={stop_loss_adding_risk_count}")
    bucket_saturation_count = _int_or_default(summary.get("traders_with_bucket_saturation_suspected_count"))
    if bucket_saturation_count > 0:
        summary_bits.append(f"桶位贴边={bucket_saturation_count}")
    d1_observation_contract = _build_d1_observation_contract_brief(diag)
    if isinstance(d1_observation_contract, dict):
        contract_summary = str(d1_observation_contract.get("summary_line") or "").strip()
        if contract_summary:
            summary_bits.append(contract_summary)

    rows: JsonRows = []
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in by_trader] + [x for x in by_trader.keys() if x not in {"stable", "trend", "opportunistic", "explorer"}]
    for trader_name in ordered:
        item = _dict_child_value(by_trader, trader_name)
        if not item:
            continue
        item_readout = _dict_child_value(item, "business_readout")
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "stage": str(item.get("stage") or ""),
                "headline": str(item_readout.get("headline") or ""),
                "note": str(item_readout.get("note") or ""),
            }
        )

    if isinstance(d1_observation_contract, dict):
        for row in _list_child_value(d1_observation_contract, "rows"):
            if not isinstance(row, dict):
                continue
            rows.append(
                {
                    "trader": str(row.get("trader") or ""),
                    "stage": "d1_observation_contract",
                    "headline": str(row.get("headline") or ""),
                    "note": "",
                }
            )

    return {
        "headline": str(readout.get("headline") or ""),
        "claim_boundary": str(readout.get("claim_boundary") or ""),
        "next_focus": str(readout.get("next_focus") or ""),
        "note": "；".join(
            [
                str(x).strip()
                for x in [
                    str(readout.get("note") or ""),
                    str(_as_dict(d1_observation_contract).get("note") or ""),
                ]
                if str(x).strip()
            ]
        ),
        "summary_line": "；".join(summary_bits),
        "rows": rows,
    }



def _build_phase25_leading_metrics_summary(offline: Mapping[str, object] | None) -> str:
    offline_payload = offline if isinstance(offline, dict) else {}
    by_trader = _dict_child_value(offline_payload, "by_trader")
    best_key: tuple[float, float, str] | None = None
    best_label = ""
    best_snapshot: JsonDict | None = None
    for trader_name, item in by_trader.items():
        if not isinstance(item, dict):
            continue
        if str(item.get("decision") or "").strip().lower() != "pass":
            continue
        snapshot = _dict_child_value(item, "evidence_snapshot")
        delta = _float_or_default(snapshot.get("delta_vs_equal_weight"), float("-inf"))
        sharpe = _float_or_default(snapshot.get("sharpe_ratio"), float("-inf"))
        rank_key = (float(delta), float(sharpe), str(trader_name))
        if best_key is None or rank_key > best_key:
            best_key = rank_key
            best_label = _label_trader(trader_name)
            best_snapshot = snapshot

    if not best_label or not isinstance(best_snapshot, dict):
        return ""

    metric_bits: list[str] = []
    sharpe_value = _float_or_none(best_snapshot.get("sharpe_ratio"))
    if sharpe_value is not None:
        metric_bits.append(f"sharpe={sharpe_value:.2f}")
    win_rate_value = _float_or_none(best_snapshot.get("win_rate"))
    if win_rate_value is not None:
        metric_bits.append(f"win_rate={win_rate_value * 100.0:.1f}%")
    profit_factor_value = _float_or_none(best_snapshot.get("profit_factor"))
    if profit_factor_value is not None:
        metric_bits.append(f"profit_factor={profit_factor_value:.2f}")
    if not metric_bits:
        return ""
    return f"领先指标={best_label} " + " ".join(metric_bits)


def _build_phase25_verify_readout(diagnostics: Mapping[str, object] | None) -> JsonDict | None:
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    summary = _dict_child_value(diag, "phase25_verify_summary")
    if not summary:
        return None

    readout = _dict_child_value(summary, "business_readout")
    offline = _dict_child_value(summary, "offline_eval_verify_summary")
    training = _dict_child_value(summary, "training_sufficiency_summary")
    promotion = _dict_child_value(summary, "promotion_verify_summary")

    summary_bits: list[str] = []
    training_status = str(training.get("status") or "").strip()
    offline_status = str(offline.get("status") or "").strip()
    promotion_decision = str(promotion.get("decision") or "").strip()
    top_headline = str(readout.get("headline") or "").strip()
    top_claim_boundary = str(readout.get("claim_boundary") or "").strip()
    top_next_focus = str(readout.get("next_focus") or "").strip()
    if training_status:
        summary_bits.append(f"训练={training_status}")
    if offline_status:
        summary_bits.append(f"赚钱回放={offline_status}")
    beat_eq = _int_or_default(offline.get("traders_beating_equal_weight"))
    traders_total = _int_or_default(offline.get("traders_total"))
    if traders_total > 0:
        summary_bits.append(f"跑赢基准={beat_eq}/{traders_total}")
    leading_metrics = _build_phase25_leading_metrics_summary(offline)
    if leading_metrics:
        summary_bits.append(leading_metrics)
    if promotion_decision:
        summary_bits.append(f"治理={promotion_decision}")
    missing_top_fields = [
        name
        for name, value in (("headline", top_headline), ("claim_boundary", top_claim_boundary), ("next_focus", top_next_focus))
        if not str(value or "").strip()
    ]
    if missing_top_fields:
        summary_bits.append("结论字段缺失=" + "/".join(missing_top_fields))
        if not top_headline:
            top_headline = "P2.5 证据不足，当前仅供人工复核"
        if not top_claim_boundary:
            top_claim_boundary = "当前缺少完整业务结论字段，不能宣称已证明更赚钱"
        if not top_next_focus:
            top_next_focus = "先补齐 headline / claim_boundary / next_focus 后，再继续业务验收"
    top_note = str(readout.get("note") or "").strip()
    if top_note:
        summary_bits.append(top_note)

    rows: JsonRows = []
    by_trader = _dict_child_value(offline, "by_trader")
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in by_trader] + [x for x in by_trader.keys() if x not in {"stable", "trend", "opportunistic", "explorer"}]
    for trader_name in ordered:
        item = _dict_child_value(by_trader, trader_name)
        if not item:
            continue
        item_readout = _dict_child_value(item, "business_readout")
        item_snapshot = _dict_child_value(item, "evidence_snapshot")
        item_headline = str(item_readout.get("headline") or "").strip()
        item_note = str(item_readout.get("note") or "").strip()
        if not item_headline:
            item_headline = f"{_label_trader(trader_name)} 指标摘要缺失，当前仅供人工复核"
        if not item_note and not item_snapshot:
            item_note = "指标摘要缺失，仅供人工复核"
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "headline": item_headline,
                "note": item_note,
            }
        )

    return {
        "headline": top_headline,
        "claim_boundary": top_claim_boundary,
        "next_focus": top_next_focus,
        "summary_line": "；".join(summary_bits),
        "note": top_note,
        "rows": rows,
    }

def _build_team_seat_risk_readout(diagnostics: Mapping[str, object] | None) -> JsonDict | None:
    d = diagnostics if isinstance(diagnostics, dict) else {}
    exposure = _dict_child_value(d, "team_account_exposure")
    budget = _dict_child_value(d, "team_seat_budget")
    budget_summary = _dict_child_value(d, "team_seat_budget_summary")
    if not exposure:
        exposure = _dict_child_value(d, "team_account_exposure_summary")
    if not budget and budget_summary:
        budget = dict(budget_summary)
    if not exposure and not budget:
        return None

    same_symbol = _dict_child_value(exposure, "same_symbol")
    industry = _dict_child_value(exposure, "industry_exposure")
    theme = _dict_child_value(exposure, "theme_exposure")
    exposure_summary = _dict_child_value(exposure, "summary")

    seats = _dict_child_value(budget, "seats")
    global_budget = _dict_child_value(budget, "global_budget")
    evidence_status_line = _build_budget_evidence_status_line(budget)
    if not evidence_status_line and _dict_child_value(budget_summary, "evidence_source_summary"):
        evidence_status_line = _build_budget_evidence_status_line(
            {"evidence_source_summary": _dict_child_value(budget_summary, "evidence_source_summary")}
        )

    same_symbol_count = _int_or_default(
        exposure_summary.get("same_symbol_multi_seat_count")
        or same_symbol.get("multi_seat_symbol_count")
        or exposure.get("same_symbol_multi_seat_count")
    )
    crowded_industry_count = _int_or_default(
        exposure_summary.get("crowded_industry_count")
        or len(_as_list(industry.get("crowded")))
        or exposure.get("crowded_industry_count")
    )
    crowded_theme_count = _int_or_default(
        exposure_summary.get("crowded_theme_count")
        or len(_as_list(theme.get("crowded")))
        or exposure.get("crowded_theme_count")
    )

    same_symbol_preview_source = _as_list(same_symbol.get("multi_seat_symbols")) or _as_list(exposure.get("same_symbol_multi_seat_preview"))
    crowded_industry_preview_source = _as_list(industry.get("crowded")) or _as_list(exposure.get("crowded_industry_preview"))
    crowded_theme_preview_source = _as_list(theme.get("crowded")) or _as_list(exposure.get("crowded_theme_preview"))
    same_symbol_preview = [str(x) for x in same_symbol_preview_source[:5] if str(x)]
    crowded_industry_preview = [str(x) for x in crowded_industry_preview_source[:5] if str(x)]
    crowded_theme_preview = [str(x) for x in crowded_theme_preview_source[:5] if str(x)]

    active_seats: list[str] = []
    limited_seats: list[str] = []
    frozen_seats: list[str] = []
    top_constraints: JsonRows = []

    if seats:
        constraint_counts: dict[str, int] = {}
        for seat_id, row in seats.items():
            if not isinstance(row, dict):
                continue
            seat_name = _label_trader(seat_id)
            status = str(row.get("status") or "").strip().lower()
            labeled = f"{seat_name}（{_label_status(status)}）"
            if status == "active":
                active_seats.append(labeled)
            elif status == "frozen":
                frozen_seats.append(labeled)
            else:
                limited_seats.append(labeled)
            for reason in _as_list(row.get("constraints_applied")):
                reason_key = str(reason or "").strip()
                if not reason_key:
                    continue
                constraint_counts[reason_key] = int(constraint_counts.get(reason_key, 0) or 0) + 1
        top_constraints = sorted(
            [
                {"reason": _label_constraint(k), "seat_count": int(v)}
                for k, v in constraint_counts.items()
            ],
            key=lambda item: (-_int_or_default(item.get("seat_count")), str(item.get("reason") or "")),
        )[:5]
    else:
        active_seats_source = _as_list(budget.get("active_seats_preview")) or _as_list(budget_summary.get("active_seats_preview"))
        limited_seats_source = _as_list(budget.get("limited_seats_preview")) or _as_list(budget_summary.get("limited_seats_preview"))
        frozen_seats_source = _as_list(budget.get("frozen_seats_preview")) or _as_list(budget_summary.get("frozen_seats_preview"))
        top_constraints_source = _as_list(budget.get("top_constraints")) or _as_list(budget_summary.get("top_constraints"))
        active_seats = [f"{_label_trader(x)}（正常）" for x in active_seats_source[:5] if str(x)]
        limited_seats = [f"{_label_trader(x)}（受限）" for x in limited_seats_source[:5] if str(x)]
        frozen_seats = [f"{_label_trader(x)}（冻结）" for x in frozen_seats_source[:5] if str(x)]
        for row in top_constraints_source[:5]:
            if not isinstance(row, dict):
                continue
            top_constraints.append(
                {
                    "reason": _label_constraint(row.get("reason")),
                    "seat_count": _int_or_default(row.get("seat_count")),
                }
            )

    limited_count = _int_or_default(budget.get("limited_seat_count") or budget_summary.get("limited_seat_count") or len(limited_seats))
    frozen_count = _int_or_default(budget.get("frozen_seat_count") or budget_summary.get("frozen_seat_count") or len(frozen_seats))
    active_count = _int_or_default(budget.get("active_seat_count") or budget_summary.get("active_seat_count") or len(active_seats))
    seat_count = _int_or_default(budget.get("seat_count") or budget_summary.get("seat_count") or len(seats) or (active_count + limited_count + frozen_count))
    active_preview = _list_child_value(budget_summary, "active_seats_preview")
    limited_preview = _list_child_value(budget_summary, "limited_seats_preview")
    frozen_preview = _list_child_value(budget_summary, "frozen_seats_preview")
    if not active_seats and active_preview:
        active_seats = [f"{_label_trader(x)}（正常）" for x in active_preview[:5] if str(x)]
    if len(limited_seats) < limited_count and limited_preview:
        limited_seats = [f"{_label_trader(x)}（受限）" for x in limited_preview[:5] if str(x)]
    if len(frozen_seats) < frozen_count and frozen_preview:
        frozen_seats = [f"{_label_trader(x)}（冻结）" for x in frozen_preview[:5] if str(x)]
    if (not top_constraints or len(seats) < seat_count) and _list_child_value(budget_summary, "top_constraints"):
        top_constraints = [
            {
                "reason": _label_constraint(row.get("reason")),
                "seat_count": _int_or_default(row.get("seat_count")),
            }
            for row in _list_child_value(budget_summary, "top_constraints")[:5]
            if isinstance(row, dict)
        ]

    return {
        "same_symbol_count": same_symbol_count,
        "crowded_industry_count": crowded_industry_count,
        "crowded_theme_count": crowded_theme_count,
        "same_symbol_preview": same_symbol_preview,
        "crowded_industry_preview": crowded_industry_preview,
        "crowded_theme_preview": crowded_theme_preview,
        "seat_count": seat_count,
        "active_count": active_count,
        "limited_count": limited_count,
        "frozen_count": frozen_count,
        "active_preview": active_seats[:5],
        "limited_preview": limited_seats[:5],
        "frozen_preview": frozen_seats[:5],
        "top_constraints": top_constraints,
        "shared_symbol_count": _int_or_default(
            global_budget.get("shared_symbol_count")
            or budget.get("shared_symbol_count")
            or budget_summary.get("shared_symbol_count")
        ),
        "legacy_unassigned_symbol_count": _int_or_default(
            global_budget.get("legacy_unassigned_symbol_count")
            or budget.get("legacy_unassigned_symbol_count")
            or budget_summary.get("legacy_unassigned_symbol_count")
        ),
        "evidence_status_line": evidence_status_line,
        "exposure_status": str(exposure.get("status") or ""),
        "budget_status": str(budget.get("status") or budget_summary.get("status") or ""),
        "raw_exposure": exposure,
        "raw_budget": budget,
    }


def _build_h2_soft_gate_ui_readout(full_plan: Mapping[str, object] | None) -> JsonDict | None:
    payload = full_plan if isinstance(full_plan, dict) else {}
    gate = _dict_child_value(payload, "held_action_same_direction_assist_gate")
    compare = _dict_child_value(payload, "held_action_same_direction_assist_apply_candidate_compare")
    gate_soft = _dict_child_value(gate, "soft_gate_readout")
    compare_soft = _dict_child_value(compare, "soft_gate_readout")
    if not gate_soft and not compare_soft:
        return None

    gate_blocks_readonly = bool(gate_soft.get("blocks_h2_readonly_assist_evidence"))
    gate_blocks_completion = bool(gate_soft.get("blocks_layer_2_current_phase_readonly_completion"))
    compare_blocks_apply = bool(compare_soft.get("blocks_h2_apply_candidate_by_itself"))
    compare_blocks_completion = bool(compare_soft.get("blocks_layer_2_current_phase_readonly_completion"))
    advisory_level = str(
        gate_soft.get("profitability_gate_advisory_level")
        or compare_soft.get("profitability_gate_advisory_level")
        or ""
    )
    decision_level = str(
        gate_soft.get("profitability_gate_decision_level")
        or compare_soft.get("profitability_gate_decision_level")
        or ""
    )
    release_mode = str(
        gate_soft.get("release_mode_guidance")
        or compare_soft.get("profitability_gate_release_mode_guidance")
        or ""
    )
    return {
        "headline": (
            "H2 赚钱门禁当前按软提醒展示：提醒谨慎观察，不等于 H2 只读辅助失败。"
            if not gate_blocks_readonly and not gate_blocks_completion and not compare_blocks_apply and not compare_blocks_completion
            else "H2 赚钱门禁存在需要人工复核的限制，请先看 gate 明细。"
        ),
        "rows": [
            {
                "位置": "H2 总 gate",
                "软门禁等级": advisory_level or "未声明",
                "decision_level": decision_level or "未声明",
                "发布建议": release_mode or "未声明",
                "阻断只读证据": "否" if not gate_blocks_readonly else "是",
                "阻断当前阶段完成": "否" if not gate_blocks_completion else "是",
            },
            {
                "位置": "H2 compare",
                "软门禁等级": str(compare_soft.get("profitability_gate_advisory_level") or advisory_level or "未声明"),
                "decision_level": str(compare_soft.get("profitability_gate_decision_level") or decision_level or "未声明"),
                "发布建议": str(compare_soft.get("profitability_gate_release_mode_guidance") or release_mode or "未声明"),
                "阻断自动接线": "否" if not compare_blocks_apply else "是",
                "阻断当前阶段完成": "否" if not compare_blocks_completion else "是",
            },
        ],
        "must_not_read_as": sorted(
            set(
                [str(item or "") for item in _as_list(gate_soft.get("must_not_read_as")) if str(item or "")]
                + [str(item or "") for item in _as_list(compare_soft.get("must_not_read_as")) if str(item or "")]
            )
        ),
    }


def _render_exposure_cash_utilization_summary(diagnostics: Mapping[str, object]) -> None:
    gl = diagnostics.get("generation_limits")
    if isinstance(gl, dict) and gl:
        st.markdown("**资金利用率与仓位上限（只读事实）**")
        st.caption('解释：这里展示的是"本次计划生成使用的有效上限/参数"，不直接等同于最终会下单多少。')

        gl_status = str(gl.get("status") or "").strip().lower()
        gl_reason = str(gl.get("reason") or "").strip()
        derived = _dict_child_value(gl, "derived")

        if gl_status != "success":
            msg = f"生成上限状态：{gl_status or '未知'}"
            if gl_reason:
                msg += f"（原因：{gl_reason}）"
            st.info(msg)
        else:
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("有效目标总仓位上限", _fmt_pct_metric(derived.get("target_gross_exposure_effective")))
            with c2:
                st.metric("目标现金比例", _fmt_pct_metric(derived.get("target_cash_ratio")))
            with c3:
                st.metric(
                    "单 Trader 最大订单数（有效）",
                    _int_or_default(derived.get("max_orders_per_trader_effective")),
                )

            pv = str(derived.get("policy_version") or "").strip()
            risk = str(derived.get("risk_level") or "").strip()
            market_regime = _dict_child_value(derived, "market_regime_position")
            bucket_4_state = str(market_regime.get("bucket_4_state") or "").strip() or "unknown"
            if pv or risk:
                st.write(
                    f"- 策略版本：`{pv or 'unknown'}`；"
                    f"市场四态：`{bucket_4_state}`；"
                    f"旧风险分层：`{risk or 'unknown'}`"
                )

    pb = diagnostics.get("position_budget")
    if isinstance(pb, dict) and pb:
        # "position_budget" is generated by the position redistributor in plan generation.
        status = str(pb.get("status") or "").strip().lower()
        if status == "success":
            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("目标总仓位(预算)", _fmt_pct_metric(pb.get("target_exposure")))
            with c2:
                st.metric("预算分配后总仓位", _fmt_pct_metric(pb.get("total_exposure_after")))
            with c3:
                st.metric("未分配预算", _fmt_pct_metric(pb.get("remaining_unallocated")))


def render_plan_evidence(*, full_plan: Mapping[str, object], expected_trader_types: tuple[str, ...]) -> None:
    """渲染证据字段(只读展示, 不参与交易语义生成)。

    目标：默认展示"人类可读摘要"，原始 JSON 仅在需要时展开查看，避免用户感知为"代码"。
    """
    _EXPECTED_TRADER_TYPES = expected_trader_types

    src = _as_dict(full_plan.get("_source"))
    diagnostics = _as_dict(full_plan.get("diagnostics"))
    signals = _json_rows(full_plan.get("signals"))
    orders = _json_rows(_dict_child_value(full_plan, "trading_plan").get("orders"))
    trader_evidence = _as_dict(full_plan.get("trader_evidence"))

    has_any = bool(src) or bool(diagnostics) or bool(signals)
    if not has_any:
        return

    with st.expander("🔎 证据与诊断（只读事实，可回放）", expanded=False):
        h2_soft_gate = _build_h2_soft_gate_ui_readout(full_plan)
        if isinstance(h2_soft_gate, dict):
            st.markdown("**H2 同方向辅助｜赚钱软门禁读板**")
            st.caption("人话：这里是赚钱健康提醒，不是 H2 只读辅助失败；不会改订单、仓位或 held 主裁决。")
            st.write(str(h2_soft_gate.get("headline") or ""))
            h2_rows = _list_child_value(h2_soft_gate, "rows")
            if h2_rows:
                st.table(h2_rows)
            must_not = [str(item or "") for item in _list_child_value(h2_soft_gate, "must_not_read_as") if str(item or "")]
            if must_not:
                st.caption("不得误读为：" + " / ".join(must_not[:6]))

        # --- Contract validation summary (facts-only)
        cv = diagnostics.get("contract_validation")
        if not isinstance(cv, dict):
            cv = {}
        ok = bool(cv.get("ok")) if cv else None
        issues = _list_child_value(cv, "issues")
        issue_count = int(len(issues))

        c1, c2, c3 = st.columns(3)
        with c1:
            if ok is True:
                st.success("契约校验：OK")
            elif ok is False:
                st.error("契约校验：FAIL")
            else:
                st.info("契约校验：未知")
        with c2:
            st.metric("契约问题数", issue_count)
        with c3:
            st.metric("信号条数", len(signals))

        if issues:
            st.write("契约问题（最多展示前 5 条）：")
            for it in issues[:5]:
                st.write(f"- {it}")

        # --- Source summary
        plan_path = str(src.get("plan_path") or "").strip()
        pm = _dict_child_value(src, "plan_metadata")
        generator_id = str(pm.get("generator_id") or "").strip()
        gate_version_id = str(pm.get("gate_version_id") or "").strip()
        workflow_id = str(pm.get("workflow_id") or "").strip()

        st.markdown("**计划来源摘要（只读事实）**")
        if plan_path:
            st.code(plan_path)
        meta_rows: list[tuple[str, str]] = []
        if generator_id:
            meta_rows.append(("生成器", generator_id))
        if workflow_id:
            meta_rows.append(("工作流 ID", workflow_id))
        if gate_version_id:
            meta_rows.append(("门禁版本", gate_version_id))
        if meta_rows:
            st.table([{"字段": k, "值": v} for k, v in meta_rows])

        # --- Signals summary (facts-only)
        if signals:
            pos = 0
            gross = 0.0
            top: list[tuple[JsonDict, float]] = []
            for s in signals:
                if not isinstance(s, dict):
                    continue
                row = dict(s)
                sym = str(row.get("symbol") or "").strip()
                tp = _float_or_default(row.get("target_position"))
                if tp > 0.0:
                    pos += 1
                    gross += float(tp)
                if sym:
                    top.append((dict(row), float(tp)))
            top.sort(key=lambda x: x[1], reverse=True)

            st.markdown("**信号摘要（回放输入，只读）**")
            st.write(f"正仓位条数：{pos}｜目标总敞口（粗略）：{gross:.3f}")
            if top:
                st.write("Top 5（按计划目标仓位排序）：")
                for row, _tp in top[:5]:
                    st.write("- " + _build_signal_top_line(row))

            sell_readout = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=orders)
            if isinstance(sell_readout, dict):
                st.markdown("**今日卖出读板（人话）**")
                st.caption(_sell_readout_scope_caption())
                summary_line = str(sell_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.write(summary_line)
                sell_rows = _list_child_value(sell_readout, "rows")
                if sell_rows:
                    st.table(sell_rows)

            reduce_readout = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=orders)
            if isinstance(reduce_readout, dict):
                st.markdown("**今日减仓读板（人话）**")
                st.caption(_sell_readout_scope_caption())
                summary_line = str(reduce_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.write(summary_line)
                reduce_rows = _list_child_value(reduce_readout, "rows")
                if reduce_rows:
                    st.table(reduce_rows)

            order_scope_readout = _build_order_policy_scope_readout(orders if isinstance(orders, list) else [])
            if isinstance(order_scope_readout, dict):
                st.markdown("**订单动作归因（自主 / 全局）**")
                st.write(str(order_scope_readout.get("headline") or ""))
                summary_line = str(order_scope_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.caption("动作归因摘要：" + summary_line)
                note = str(order_scope_readout.get("note") or "").strip()
                if note:
                    st.caption("全局覆盖主因：" + note)

        structure_intent = _load_structure_intent_research_summary_for_display()
        if isinstance(structure_intent, dict) and structure_intent:
            st.markdown("**结构意图（Structure Intent，研究态）**")
            render_structure_intent_summary(
                structure_intent,
                source_label="structure_intent_summary",
                source_path_key="source_path",
            )
            st.caption(
                f"仅研究态(research_only)={_yes_no(structure_intent.get('research_only', True))}；"
                f"允许正式使用(formal_use_allowed)={_yes_no(structure_intent.get('formal_use_allowed', False))}；"
                f"事实来源文件={str(structure_intent.get('source_path') or 'runtime_data/trading_plan_brief_last.json')}"
            )

        _render_exposure_cash_utilization_summary(diagnostics)

        # --- Phase 0: PositionSizer / RebalanceScheduler (facts-only, human readable)
        de = diagnostics.get("degradation_events")
        if isinstance(de, list) and de:
            st.markdown("**降级事件（重要提示）**")
            st.caption('人话：系统本来"请求启用"的能力如果没生效，必须在这里留痕，避免你不知情。')
            for it in de[:10]:
                st.write(f"- {it}")

        ps = diagnostics.get("position_sizing")
        if isinstance(ps, dict) and ps:
            ps_boundary = _dict_child_value(ps, "formal_boundary")
            st.markdown("**仓位上限（PositionSizer）**")
            st.caption('人话：计划目标会先过"上限/风险 cap"形成 sizing 后目标；shadow 模式仅展示不影响订单。')
            st.write(
                f"- 实际模式：`{_humanize_position_sizing_mode(ps.get('mode_effective'), formal_boundary=ps_boundary)}`"
                f"（请求=`{_humanize_position_sizing_mode(ps.get('mode_requested'), formal_boundary=ps_boundary)}`）"
                f"｜实际应用方式：`{ps.get('apply_mode_effective')}`（请求=`{ps.get('apply_mode_requested')}`）"
                f"｜状态：`{ps.get('status')}`｜原因：`{ps.get('reason')}`"
            )
            market_regime_rows = _build_market_regime_position_overlay_rows(ps)
            if market_regime_rows:
                st.markdown("**市场仓位状态（只读事实）**")
                st.caption("人话：当前只使用指数价格事实解释单票上限；不读取低置信 MarketEnv，不新增选股条件。")
                st.table(market_regime_rows)
            per = _dict_child_value(ps, "per_symbol")
            if per:
                ps_rows: JsonRows = []
                for sym, ps_payload in per.items():
                    if not isinstance(ps_payload, dict):
                        continue
                    ps_row = dict(ps_payload)
                    ps_rows.append(
                        {
                            "标的": _format_symbol_with_name(sym),
                            "原始目标仓位": ps_row.get("base_target_position"),
                            "仓位上限": ps_row.get("kelly_cap"),
                            "调整后目标仓位": ps_row.get("final_target_position"),
                            "波动率": ps_row.get("volatility_annualized"),
                            "原因": ",".join([str(x) for x in _as_list(ps_row.get("reasons")) if str(x)])[:60],
                        }
                    )
                # Top display: capped ones first, then by base weight desc.
                ps_rows.sort(
                    key=lambda r: (
                        0 if (r.get("原始目标仓位") != r.get("调整后目标仓位")) else 1,
                        -_float_or_default(r.get("原始目标仓位")),
                    )
                )
                st.table(ps_rows[:10])

        rs = diagnostics.get("rebalance_scheduler")
        if isinstance(rs, dict) and rs:
            st.markdown("**分批执行（RebalanceScheduler）**")
            st.caption("人话：scheduler 只把上游有效目标拆成今日阶段目标，减少换手和手续费冲击；shadow 模式仅展示不影响订单。")
            st.write(
                f"- 实际模式：`{rs.get('mode_effective')}`（请求=`{rs.get('mode_requested')}`）"
                f"｜实际应用方式：`{rs.get('apply_mode_effective')}`（请求=`{rs.get('apply_mode_requested')}`）"
                f"｜状态：`{rs.get('status')}`｜原因：`{rs.get('reason')}`"
            )
            constraints = _dict_child_value(rs, "constraints")
            if constraints:
                try:
                    st.write(f"- 每日最大成交占比：`{constraints.get('max_trade_fraction_per_day')}`")
                except (TypeError, ValueError, OverflowError):
                    pass
            per = _dict_child_value(rs, "per_symbol")
            if per:
                rs_rows: JsonRows = []
                for sym, rs_payload in per.items():
                    if not isinstance(rs_payload, dict):
                        continue
                    rs_row = dict(rs_payload)
                    rs_rows.append(
                        {
                            "标的": _format_symbol_with_name(sym),
                            "当前仓位": rs_row.get("current_position"),
                            "上游有效目标": rs_row.get("final_target_position"),
                            "推进速度": rs_row.get("local_urgency_before_rebalance_scheduler"),
                            "今日阶段目标": rs_row.get("scheduled_target_today"),
                            "今日推进量": rs_row.get("scheduled_delta_today"),
                            "阻断原因": ",".join([str(x) for x in _as_list(rs_row.get("blocked_reasons")) if str(x)])[:60],
                        }
                    )
                rs_rows.sort(key=lambda r: abs(_float_or_default(r.get("今日推进量"))), reverse=True)
                st.table(rs_rows[:10])

        ep = diagnostics.get("exit_policy")
        if isinstance(ep, dict) and ep:
            st.markdown("**卖出/减仓证据（ExitPolicy，Phase 1 - 诊断版）**")
            st.caption(
                '人话：先把"建议卖不卖"的数字化证据落盘（shadow=只观察不影响订单；enforce=会影响计划目标仓位）。'
                "证据不足时必须 fail-closed（不瞎卖），并在这里写明原因。"
            )
            st.caption(
                "规则（当前高性价比版本，便于解释）："
                "样本足够时，若 p10<=-3% 则建议卖出；否则若均值<=0 则建议减仓（减半）；否则继续持有。"
                "若该分桶样本太少，则默认继续持有（避免被噪声骗去频繁卖）。"
            )
            st.write(
                f"- 实际应用方式：`{ep.get('apply_mode_effective')}`（请求=`{ep.get('apply_mode_requested')}`）"
                f"｜状态：`{ep.get('status')}`｜原因：`{ep.get('reason')}`"
            )
            st.write(
                f"- 观察窗口天数：`{ep.get('horizon_days')}`"
                f"｜校准窗口：`{ep.get('calibration_window_start')}` -> `{ep.get('calibration_window_end')}`"
                f"｜校准可正式生效：`{ep.get('ready_for_governed_enforce')}`"
                f"｜窗口数：`{ep.get('calibration_n_windows')}`"
                f"｜总样本数：`{ep.get('calibration_n_samples_total')}`"
            )
            rd = _dict_child_value(ep, "reason_details")
            if rd:
                # Keep it readable: show a compact numeric summary, raw JSON remains in the plan file.
                st.write(
                    "- 数字化原因摘要："
                    + ", ".join(
                        [
                            f"校准可正式生效={rd.get('calibration_ready_for_governed_enforce')}",
                            f"距今交易日={rd.get('calibration_age_days')}",
                            f"窗口数={rd.get('calibration_n_windows')}",
                            f"总样本数={rd.get('calibration_n_samples_total')}",
                            f"当前周期样本数={rd.get('horizon_overall_n_samples')}",
                            f"最小桶样本数={rd.get('min_samples_per_bucket')}",
                        ]
                    )
                )
            if ep.get("ack_required") or ep.get("ack_item_id"):
                st.write(
                    f"- 需要确认：`{ep.get('ack_required')}`"
                    f"｜待确认：`{ep.get('pending_ack')}`"
                    f"｜确认项编号：`{ep.get('ack_item_id')}`"
                )
            sbh = ep.get("calibration_samples_by_horizon")
            if isinstance(sbh, dict) and sbh:
                try:
                    items = sorted([(int(k), int(v or 0)) for k, v in sbh.items()], key=lambda x: x[0])
                    st.write("- 各周期样本数：" + ", ".join([f"{k}天={v}" for k, v in items]))
                except (TypeError, ValueError, OverflowError):
                    pass

            summ = _dict_child_value(ep, "summary")
            if summ:
                ac = _dict_child_value(summ, "action_counts")
                ex = _dict_child_value(summ, "examples")
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("保持/减仓/卖出", f"{_int_or_default(ac.get('keep'))}/{_int_or_default(ac.get('reduce'))}/{_int_or_default(ac.get('exit'))}")
                with c2:
                    st.metric("跳过(无分数/无桶)", _int_or_default(ac.get("skipped")))
                with c3:
                    st.metric("本次真实变更票数", _int_or_default(summ.get("changed_symbols_count")))
                if ex:
                    # Keep it readable; avoid huge symbol dumps.
                    st.write(
                        "- 示例(最多各 5 只)："
                        + "｜".join(
                            [
                                f"卖出={','.join([str(x) for x in _as_list(ex.get('exit')) if str(x)])}",
                                f"减仓={','.join([str(x) for x in _as_list(ex.get('reduce')) if str(x)])}",
                                f"保持={','.join([str(x) for x in _as_list(ex.get('keep')) if str(x)])}",
                            ]
                        )
                    )

            per = _dict_child_value(ep, "per_symbol")
            if per:
                ep_rows: JsonRows = []
                for sym, ep_payload in per.items():
                    if not isinstance(ep_payload, dict):
                        continue
                    ep_row = dict(ep_payload)
                    ep_rows.append(
                        {
                            "标的": str(sym),
                            "分数": ep_row.get("score"),
                            "分桶": ep_row.get("bucket_id"),
                            "样本数": ep_row.get("n_samples_bucket"),
                            "平均收益": ep_row.get("expected_net_return_mean"),
                            "p10": ep_row.get("expected_net_return_p10"),
                            "p90": ep_row.get("expected_net_return_p90"),
                            "建议动作": ep_row.get("action_recommendation"),
                            "调整前仓位": ep_row.get("target_position_before"),
                            "调整后仓位": ep_row.get("target_position_after"),
                            "状态": ep_row.get("status"),
                        }
                    )
                # Show most "risky-looking" first: lowest mean, then by sample count.
                def _key(r: Mapping[str, object]) -> tuple[int, float, int]:
                    m = _float_or_default(r.get("平均收益"), 9.0) if r.get("平均收益") is not None else 9.0
                    n = _int_or_default(r.get("样本数"))
                    act = str(r.get("建议动作") or "")
                    # Prefer to surface exit/reduce first (most impactful), then by low mean.
                    act_rank = 0 if act == "exit" else 1 if act == "reduce" else 2 if act == "keep" else 3
                    return (act_rank, m, -n)

                ep_rows.sort(key=_key)
                st.table(ep_rows[:10])

        # --- Team seat / exposure overview (facts-only, human readable)
        team_readout = _build_team_seat_risk_readout(diagnostics)
        if isinstance(team_readout, dict) and team_readout:
            st.markdown("**团队协作与仓位风险（人话）**")
            st.caption("这块回答三个问题：今天是不是太拥挤、哪些席位受限制、主要限制来自哪里。")

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("同票拥挤", _int_or_default(team_readout.get("same_symbol_count")))
            with c2:
                st.metric("拥挤行业", _int_or_default(team_readout.get("crowded_industry_count")))
            with c3:
                st.metric("拥挤主题", _int_or_default(team_readout.get("crowded_theme_count")))
            with c4:
                st.metric(
                    "受限/冻结席位",
                    _int_or_default(team_readout.get("limited_count")) + _int_or_default(team_readout.get("frozen_count")),
                )

            if _int_or_default(team_readout.get("same_symbol_count")) > 0 or _int_or_default(team_readout.get("limited_count")) > 0 or _int_or_default(team_readout.get("frozen_count")) > 0:
                st.warning("今天团队层已经看到一定拥挤或席位限制；这不代表不能交易，但说明总账户要更注意分散和节奏。")
            else:
                st.success("今天团队层没有看到明显的总账户拥挤或席位冻结信号。")

            same_symbol_preview = _list_child_value(team_readout, "same_symbol_preview")
            crowded_industry_preview = _list_child_value(team_readout, "crowded_industry_preview")
            crowded_theme_preview = _list_child_value(team_readout, "crowded_theme_preview")
            if same_symbol_preview:
                st.write("- 同票拥挤预览：" + "、".join([str(x) for x in same_symbol_preview]))
            if crowded_industry_preview:
                st.write("- 拥挤行业预览：" + "、".join([str(x) for x in crowded_industry_preview]))
            if crowded_theme_preview:
                st.write("- 拥挤主题预览：" + "、".join([str(x) for x in crowded_theme_preview]))
            limited_preview = [str(x) for x in _list_child_value(team_readout, "limited_preview")[:3]]
            frozen_preview = [str(x) for x in _list_child_value(team_readout, "frozen_preview")[:3]]
            if limited_preview or frozen_preview:
                st.write("- 受影响席位：" + "、".join(limited_preview + frozen_preview))
            top_constraints = _list_child_value(team_readout, "top_constraints")
            if top_constraints:
                st.write(
                    "- 主要限制原因：" + "；".join([
                        f"{str(x.get('reason') or '未知')}（{_int_or_default(x.get('seat_count'))}席位）"
                        for x in top_constraints[:3]
                        if isinstance(x, dict)
                    ])
                )
            evidence_status_line = str(team_readout.get("evidence_status_line") or "").strip()
            if evidence_status_line:
                st.caption("证据来源：" + evidence_status_line)
            if _int_or_default(team_readout.get("legacy_unassigned_symbol_count")) > 0:
                st.info(
                    f"仍有 {_int_or_default(team_readout.get('legacy_unassigned_symbol_count'))} 只历史持仓还没有稳定归属到具体席位；"
                    "这会影响团队归因判断，当前应把它看成过渡期事实。"
                )

            with st.expander("查看团队席位管理原始证据（只读）", expanded=False):
                if isinstance(team_readout.get("raw_exposure"), dict) and team_readout.get("raw_exposure"):
                    st.markdown("**团队账户暴露原始快照(team_account_exposure)**")
                    st.json(team_readout.get("raw_exposure"))
                if isinstance(team_readout.get("raw_budget"), dict) and team_readout.get("raw_budget"):
                    st.markdown("**团队席位预算原始快照(team_seat_budget)**")
                    st.json(team_readout.get("raw_budget"))

        # --- Team arbitration / contributions (facts-only, human readable)
        aw = diagnostics.get("arbitration_weights")
        if isinstance(aw, dict) and aw:
            st.markdown("**团队观点采用权重（只解释信号来源，不等于最终仓位）**")
            mode = str(aw.get("mode") or "").strip()
            reason = str(aw.get("reason") or "").strip()
            report_path = str(aw.get("report_path") or "").strip()
            window_end = str(aw.get("window_end") or "").strip()
            gap = aw.get("staleness_trading_days")
            artifacts = _dict_child_value(aw, "artifacts")
            carry = _dict_child_value(aw, "carry_forward")

            # Prefer explicit timestamps from artifacts/carry-forward payload (facts-only).
            generated_at = str(artifacts.get("generated_at") or "").strip()
            if not generated_at:
                generated_at = str(carry.get("last_generated_at") or "").strip()

            summary_rows: JsonRows = []
            if mode:
                summary_rows.append({"字段": "采用模式", "值": mode})
            if reason:
                summary_rows.append({"字段": "原因", "值": reason})
            if window_end:
                summary_rows.append({"字段": "窗口终点", "值": window_end})
            if generated_at:
                summary_rows.append({"字段": "生成时间", "值": generated_at})
            if gap is not None:
                summary_rows.append({"字段": "距今交易日", "值": str(gap)})
            if report_path:
                summary_rows.append({"字段": "报告文件", "值": report_path})
            if summary_rows:
                st.table(summary_rows)

            weights = _dict_child_value(aw, "weights")
            if weights:
                # Keep stable order for the known trader types; append unknowns if any.
                ordered = [t for t in _EXPECTED_TRADER_TYPES if t in weights]
                for k in sorted(weights.keys()):
                    if k not in ordered:
                        ordered.append(k)
                st.table(
                    [
                        {"Trader": t, "采用权重": _float_or_default(weights.get(t))}
                        for t in ordered
                    ]
                )

        tc = diagnostics.get("team_contributions")
        if isinstance(tc, dict) and tc:
            st.markdown("**各 Trader 观点贡献（只解释来源，不等于最终预算）**")
            contribution_rows = _list_child_value(tc, "by_trader")
            if contribution_rows:
                st.table(
                    [
                        {
                            "Trader": str(r.get("trader") or ""),
                            "采用权重": _float_or_default(r.get("weight_used")),
                            "贡献占比": _fmt_pct_metric(r.get("contribution_pct")),
                            "入选标的数": _int_or_default(r.get("symbol_count")),
                        }
                        for r in contribution_rows
                        if isinstance(r, dict)
                    ]
                )

        trader_feedback_rows = _build_trader_team_seat_feedback_rows(diagnostics)
        if trader_feedback_rows:
            st.markdown("**各 Trader 今日席位反馈（只读，不等于最终自动调仓）**")
            st.table(
                    [
                        {
                            "Trader": str(r.get("trader") or ""),
                            "今日状态": str(r.get("status") or ""),
                            "限制原因": str(r.get("constraints") or ""),
                            "可动现金": str(r.get("deployable_cash") or ""),
                        "持仓数": _int_or_default(r.get("positions")),
                        "表现证据": str(r.get("performance") or ""),
                    }
                    for r in trader_feedback_rows
                    if isinstance(r, dict)
                ]
            )
            trader_evidence_briefs = [
                f"{str(r.get('trader') or '')}：{str(r.get('evidence') or '')}"
                for r in trader_feedback_rows[:4]
                if isinstance(r, dict)
            ]
            st.caption("证据来源以团队席位预算快照为准：" + " | ".join(trader_evidence_briefs))

        current_trader_type = str(
            _dict_child_value(full_plan, "plan_metadata").get("trader_type")
            or _dict_child_value(src, "plan_metadata").get("trader_type")
            or ""
        ).strip()
        trader_diag = _dict_child_value(diagnostics, "trader")
        seat_state_action_readout = _build_single_trader_seat_state_action_readout(
            current_trader_type,
            _dict_child_value(trader_diag, "seat_state_action_summary") or None,
        )
        if isinstance(seat_state_action_readout, dict) and seat_state_action_readout:
            st.markdown("**当前 Trader 席位动作摘要（只读，不等于完整交易能力）**")
            st.write(str(seat_state_action_readout.get("headline") or ""))
            summary_line = str(seat_state_action_readout.get("summary_line") or "").strip()
            if summary_line:
                st.caption("动作摘要：" + summary_line)
            note = str(seat_state_action_readout.get("note") or "").strip()
            if note:
                st.caption("非买入主因：" + note)
            held_reasoning_rows = _list_child_value(seat_state_action_readout, "held_reasoning_rows")
            if held_reasoning_rows:
                st.caption("结构化 held 证据（人话表格）：")
                st.table(held_reasoning_rows)

        seat_state_readout = _build_seat_state_snapshot_readout(trader_evidence)
        if isinstance(seat_state_readout, dict) and (seat_state_readout.get("rows") or []):
            st.markdown("**团队批准后席位状态摘要（只读，不等于各 Trader 已真正消费）**")
            st.table(
                [
                    {
                        "Trader": str(r.get("trader") or ""),
                        "今日状态": str(r.get("status") or ""),
                        "今日可批新增": str(r.get("approved_buying_power") or ""),
                        "可动现金": str(r.get("deployable_cash") or ""),
                        "已占用资本": str(r.get("committed_capital") or ""),
                        "持仓摘要": str(r.get("positions") or ""),
                        "限制原因": str(r.get("constraints") or ""),
                    }
                    for r in _list_child_value(seat_state_readout, "rows")
                    if isinstance(r, dict)
                ]
            )
            summary_line = str(seat_state_readout.get("summary_line") or "").strip()
            if summary_line:
                st.caption("快照口径：" + summary_line)
        sh = diagnostics.get("signal_homogeneity")
        if isinstance(sh, dict) and sh:
            st.markdown('**同质化指标（越高越像"大家都在做同一件事"）**')
            avg_j = sh.get("avg_pairwise_jaccard")
            max_pair = _dict_child_value(sh, "max_pairwise_jaccard")
            cs = _dict_child_value(sh, "consensus_count_stats")

            c1, c2, c3 = st.columns(3)
            with c1:
                avg_j_value = _float_or_none(avg_j)
                st.metric("平均重合度(Jaccard)", f"{avg_j_value:.3f}" if avg_j_value is not None else "未知")
            with c2:
                if max_pair and max_pair.get("jaccard") is not None:
                    st.metric("最大重合度", f"{_float_or_default(max_pair.get('jaccard')):.3f}")
                else:
                    st.metric("最大重合度", "未知")
            with c3:
                st.metric(
                    "平均共识（参与 Trader 数）",
                    f"{_float_or_default(cs.get('avg')):.2f}" if cs.get("avg") is not None else "未知",
                )
            if max_pair and max_pair.get("a") and max_pair.get("b"):
                st.write(f"最大重合对：{max_pair.get('a')} vs {max_pair.get('b')}")

            pairs = _list_child_value(sh, "pairwise_jaccard")
            if pairs:
                st.table(
                    [
                        {
                            "Trader A": str(p.get("a") or ""),
                            "Trader B": str(p.get("b") or ""),
                            "重合数": _int_or_default(p.get("intersection")),
                            "并集数": _int_or_default(p.get("union")),
                            "重合度(Jaccard)": f"{_float_or_default(p.get('jaccard')):.3f}" if p.get("jaccard") is not None else "未知",
                        }
                        for p in pairs
                        if isinstance(p, dict)
                    ]
                )

        # --- Diagnostics highlights (facts-only)
        st.markdown("**诊断摘要（只读事实，不改变交易行为）**")
        highlights: list[tuple[str, object]] = []
        for key in (
            "universe_exclusions",
            "candidate_pool_exclusions",
            "generation_limits",
            "missing_inputs",
            "arbitration_weights",
            "executable_orders",
            "team_contributions",
            "signal_homogeneity",
            "position_budget",
            "position_sizing_preview",
            "data_freshness",
            "market_env",
            "market_env_trader_suggestion",
            "fallback_mode",
            "evolution_monitor",
        ):
            val = diagnostics.get(key)
            if val is not None:
                highlights.append((key, val))
        if highlights:
            cn = {
                "universe_exclusions": "选股快照剔除（停牌/不可交易/陈旧）",
                "candidate_pool_exclusions": "候选池剔除（短历史等）",
                "generation_limits": "生成上限（计划目标仓位/订单数/现金比例）",
                "missing_inputs": "缺失输入",
                "arbitration_weights": "仲裁权重（离线评估证据）",
                "executable_orders": "可执行订单转换（缺价/成本/资金利用率）",
                "team_contributions": "贡献占比（按今日入选标的）",
                "signal_homogeneity": "同质化（重合度/共识）",
                "position_budget": "仓位预算分配（是否有大量闲置）",
                "position_sizing_preview": "仓位/波动率证据预览",
                "data_freshness": "本地数据新鲜度/覆盖证据",
                "market_env": "市场环境证据",
                "market_env_trader_suggestion": "市场环境对 Trader 建议",
                "fallback_mode": "回退模式",
                "evolution_monitor": "进化监控（monitoring-only）",
            }
            highlight_rows: JsonRows = []
            for k, v in highlights:
                label = cn.get(k, k)
                if isinstance(v, dict):
                    status = str(v.get("status") or "")
                    reason = str(v.get("reason") or "")
                    # common count fields (best-effort)
                    count = None
                    for ck in (
                        "count",
                        "excluded_total",
                        "excluded_symbols_count",
                        "issue_count",
                        "symbol_count",
                        "order_count",
                    ):
                        if ck in v:
                            count = v.get(ck)
                            break

                    # Special-case: executable order conversion summary
                    extra_bits: list[str] = []
                    if str(k) == "executable_orders":
                        summ = _dict_child_value(v, "summary")
                        rc = str(summ.get("reason_code") or "")
                        rc_human = _humanize_executable_orders_reason(rc)
                        if rc_human:
                            extra_bits.append(f"执行口径={rc_human}")
                        br = _float_or_none(summ.get("buy_value_ratio_of_decision_value"))
                        tr = _float_or_none(summ.get("gross_turnover_ratio_of_decision_value"))
                        if br is not None:
                            extra_bits.append(f"买入金额占比={br:.2%}")
                        if tr is not None:
                            extra_bits.append(f"换手占比={tr:.2%}")

                    brief = ", ".join([x for x in [status, reason] if x] + extra_bits) or "（无摘要字段）"
                    highlight_rows.append({"模块": label, "摘要": brief, "数量": count})
                else:
                    highlight_rows.append({"模块": label, "摘要": str(v), "数量": None})
            st.table(highlight_rows)
        else:
            st.write("（无额外诊断字段）")

        # Optional: show structured details with larger fonts (avoid tiny caption noise).
        if diagnostics:
            with st.expander("查看诊断详情（按模块）", expanded=False):
                for k, v in highlights:
                    label = str(k)
                    if isinstance(v, dict):
                        st.markdown(f"**{label}**")
                        st.json(v)

        # Raw JSON (opt-in)
        raw_key = f"tp_show_raw_json::{full_plan.get('date','')}::{plan_path}"
        if st.checkbox("显示原始 JSON（不建议日常查看）", value=False, key=raw_key):
            if src:
                with st.expander("原始：计划来源", expanded=False):
                    st.json(src)
            if signals:
                with st.expander("原始：信号", expanded=False):
                    st.json(signals)
            if diagnostics:
                with st.expander("原始：诊断", expanded=False):
                    st.json(diagnostics)

