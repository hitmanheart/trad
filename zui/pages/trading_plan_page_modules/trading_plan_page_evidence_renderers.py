"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py
文件名：trading_plan_page_evidence_renderers.py
文件职责：
- TradingPlanPage 的“证据/诊断”渲染（UI-only，facts-only 展示）；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from zui.pages.structure_intent_display import render_structure_intent_summary

_TRADER_LABELS: dict[str, str] = {
    "stable": "稳健席位",
    "trend": "趋势席位",
    "opportunistic": "机会席位",
    "explorer": "探索席位",
}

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
    "trading_policy_target_reduced": "全局交易策略下调了目标仓位",
    "trading_policy_target_raised": "全局交易策略上调了目标仓位",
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


def _label_trader(trader: Any) -> str:
    key = str(trader or "").strip()
    return _TRADER_LABELS.get(key, key or "未知席位")


def _label_status(status: Any) -> str:
    key = str(status or "").strip().lower()
    return _STATUS_LABELS.get(key, key or "未知")


def _label_constraint(reason: Any) -> str:
    key = str(reason or "").strip()
    return _CONSTRAINT_LABELS.get(key, key or "未知原因")


def _humanize_market_regime_position_bucket(bucket: Any) -> str:
    key = str(bucket or "").strip().lower()
    return _MARKET_REGIME_POSITION_BUCKET_LABELS.get(key, key or "未知")


def _build_market_regime_position_overlay_rows(ps: dict[str, Any] | None) -> list[dict[str, str]]:
    payload = ps if isinstance(ps, dict) else {}
    overlay = payload.get("market_regime_position_overlay_v1")
    if not isinstance(overlay, dict) or not overlay:
        return []
    returns = overlay.get("returns") if isinstance(overlay.get("returns"), dict) else {}
    cap_4_read = (
        payload.get("position_cap_4_state_read")
        if isinstance(payload.get("position_cap_4_state_read"), dict)
        else {}
    )
    if not cap_4_read:
        cap_4_read = (
            overlay.get("position_cap_4_state_read")
            if isinstance(overlay.get("position_cap_4_state_read"), dict)
            else {}
        )
    multi_index_state = (
        overlay.get("multi_index_readonly_state") if isinstance(overlay.get("multi_index_readonly_state"), dict) else {}
    )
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


def _humanize_override_reason_counts(reason_counts: dict[str, Any] | None) -> tuple[dict[str, int], str]:
    raw = reason_counts if isinstance(reason_counts, dict) else {}
    human_counts: dict[str, int] = {}
    for key, value in raw.items():
        label = _label_constraint(key) if str(key or "").strip() else "未知覆盖原因"
        count = int(value or 0)
        if count <= 0:
            continue
        human_counts[label] = int(human_counts.get(label, 0) or 0) + count
    if not human_counts:
        return {}, ""
    ordered = sorted(human_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
    return dict(human_counts), "；".join([f"{str(k)}={int(v or 0)}" for k, v in ordered[:3]])


def _label_evidence_status(status: Any) -> str:
    key = str(status or "").strip().lower()
    return _EVIDENCE_STATUS_LABELS.get(key, key or "未知")


def _build_bucket_contract_brief(training_evidence: dict[str, Any] | None) -> str:
    payload = training_evidence if isinstance(training_evidence, dict) else {}
    bucket_count = int(payload.get("seat_target_bucket_count_effective") or 0)
    label = str(payload.get("bucket_experiment_label") or "").strip()
    if bucket_count <= 0:
        return ""
    if label:
        return f"动作档位={bucket_count}档（{label}）"
    return f"动作档位={bucket_count}档"


def _build_d1_observation_contract_brief(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    summary = diag.get("learned_fields_team_summary") if isinstance(diag.get("learned_fields_team_summary"), dict) else {}
    if not summary:
        return None
    dominant_schema = str(summary.get("dominant_observation_schema_version") or "").strip()
    dominant_feature_set = str(summary.get("dominant_feature_set_id") or "").strip()
    dominant_builder = str(summary.get("dominant_shadow_observation_builder_id") or "").strip()
    dominant_bucket_count = str(summary.get("dominant_seat_target_bucket_count") or "").strip()
    dominant_bucket_label = str(summary.get("dominant_bucket_experiment_label") or "").strip()
    traders_with_contract = int(summary.get("traders_with_observation_contract") or 0)
    traders_total = int(summary.get("traders_total") or 0)
    ready_count = int(summary.get("d1_observation_context_ready_count_total") or 0)
    if not dominant_schema and not dominant_feature_set and ready_count <= 0:
        return None

    schema_counts = summary.get("observation_schema_version_counts_total") if isinstance(summary.get("observation_schema_version_counts_total"), dict) else {}
    feature_set_counts = summary.get("feature_set_id_counts_total") if isinstance(summary.get("feature_set_id_counts_total"), dict) else {}
    bucket_count_counts = summary.get("seat_target_bucket_count_counts_total") if isinstance(summary.get("seat_target_bucket_count_counts_total"), dict) else {}
    bucket_label_counts = summary.get("bucket_experiment_label_counts_total") if isinstance(summary.get("bucket_experiment_label_counts_total"), dict) else {}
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
    rows: list[dict[str, Any]] = []
    by_trader = summary.get("by_trader") if isinstance(summary.get("by_trader"), dict) else {}
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in by_trader] + [x for x in by_trader.keys() if x not in {"stable", "trend", "opportunistic", "explorer"}]
    for trader_name in ordered:
        row = by_trader.get(trader_name) if isinstance(by_trader.get(trader_name), dict) else {}
        if not row:
            continue
        row_schema = str(row.get("dominant_observation_schema_version") or "").strip()
        row_feature_set = str(row.get("dominant_feature_set_id") or "").strip()
        row_bucket_count = str(row.get("dominant_seat_target_bucket_count") or "").strip()
        row_bucket_label = str(row.get("dominant_bucket_experiment_label") or "").strip()
        row_ready = int(row.get("d1_observation_context_ready_count") or 0)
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


def _build_budget_evidence_status_line(budget: dict[str, Any] | None) -> str:
    payload = budget if isinstance(budget, dict) else {}
    evidence = payload.get("evidence_source_summary") if isinstance(payload.get("evidence_source_summary"), dict) else {}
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


def _build_trader_team_seat_feedback_rows(diagnostics: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = diagnostics if isinstance(diagnostics, dict) else {}
    per_trader = payload.get("per_trader") if isinstance(payload.get("per_trader"), dict) else {}
    summary_only = payload.get("per_trader_team_seat_feedback_summary") if isinstance(payload.get("per_trader_team_seat_feedback_summary"), dict) else {}
    merged_keys = list(dict.fromkeys(
        ["stable", "trend", "opportunistic", "explorer"]
        + [str(x) for x in per_trader.keys() if str(x)]
        + [str(x) for x in summary_only.keys() if str(x)]
    ))
    rows: list[dict[str, Any]] = []
    for trader_key in merged_keys:
        trader_name = str(trader_key or "").strip()
        if not trader_name or trader_name == "data_manager":
            continue
        node = per_trader.get(trader_name) if isinstance(per_trader.get(trader_name), dict) else {}
        feedback = node.get("team_seat_budget_feedback") if isinstance(node.get("team_seat_budget_feedback"), dict) else {}
        if not feedback and isinstance(summary_only.get(trader_name), dict):
            feedback = dict(summary_only.get(trader_name) or {})
        if not feedback:
            continue
        constraints = [
            _label_constraint(x)
            for x in (feedback.get("constraints_applied") or [])
            if str(x)
        ]
        horizons = [str(int(x)) for x in (feedback.get("performance_available_horizons") or []) if str(x)]
        performance_text = _label_evidence_status(feedback.get("performance_evidence_status"))
        if horizons:
            performance_text = performance_text + "（" + "/".join(horizons) + "日）"
        evidence_status_line = _build_budget_evidence_status_line({"evidence_source_summary": dict(feedback.get("evidence_source_summary") or {})})
        try:
            deployable_cash_value = feedback.get("deployable_cash")
            deployable_cash_text = f"{float(deployable_cash_value):,.2f}" if deployable_cash_value is not None else "未知"
        except Exception:
            deployable_cash_text = str(feedback.get("deployable_cash") or "未知")
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "status": _label_status(feedback.get("status")),
                "constraints": "；".join(constraints) if constraints else "无明显限制",
                "deployable_cash": deployable_cash_text,
                "positions": int(feedback.get("current_position_count") or 0),
                "performance": performance_text,
                "evidence": evidence_status_line or "暂无证据来源摘要",
            }
        )
    return rows


def _fmt_money_readout(value: Any) -> str:
    try:
        if value is None or value == "":
            return "未知"
        return f"{float(value):,.2f}"
    except Exception:
        return str(value or "未知")


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_structure_intent_research_summary_for_display() -> dict[str, Any]:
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


def _fmt_pct_text(value: Any) -> str:
    try:
        if value is None or value == "":
            return "未知"
        return f"{float(value) * 100.0:.2f}%"
    except Exception:
        return str(value or "未知")


def _humanize_position_sizing_reason(reason: Any) -> str:
    key = str(reason or "").strip()
    mapping = {
        "ok": "证据齐全，按当前模式正常生效",
        "ok_no_cap_triggered": "证据齐全，但今天没有触发额外缩放/压仓",
        "auto_policy_missing_default_kelly_cap_only": "自动模式没读到正式 policy，回退到基线 `kelly_cap_only`",
        "auto_policy_not_ready_default_kelly_cap_only": "自动模式读到了 policy，但证据还不够正式可用，所以继续基线模式",
        "auto_policy_invalid_default_kelly_cap_only": "自动模式读到的 policy 结论无效，回退到基线模式",
        "missing_score_return_calibration": "缺少 score→return 校准证据，Bayes 不能正式上",
        "missing_position_sizing_posterior": "缺少 Bayes 后验证据，Bayes 不能正式上",
        "shrink_by_low_posterior": "Bayes 后验偏弱，所以整体缩仓",
        "shrink_by_low_bucket_p10": "该分数桶保守收益偏弱，所以额外缩仓",
        "boost_by_high_posterior": "Bayes 后验偏强，所以允许适度放大",
        "cap_by_volatility": "波动率过高，单票仓位被上限压回",
    }
    return mapping.get(key, key or "未知")


def _humanize_budget_block_reason(reason: Any) -> str:
    raw = str(reason or "").strip()
    if not raw:
        return "未记录"
    mapping = {
        "approved_buying_power_exhausted": "席位可买资金已耗尽",
        "deployable_cash_exhausted": "可动用现金已耗尽",
    }
    parts = [mapping.get(part, part) for part in raw.split("+") if str(part).strip()]
    return "；".join(parts) if parts else raw


def _is_rl_mainline_signal_row(row: dict[str, Any] | None) -> bool:
    payload = row if isinstance(row, dict) else {}
    if str(payload.get("decision_source") or "").strip() == "trader_rl_incumbent_serving":
        return True
    if str(payload.get("rl_manifest_path") or "").strip():
        return True
    if str(payload.get("rl_artifact_id") or "").strip():
        return True
    return isinstance(payload.get("rl_signature_summary"), dict)


def _learning_intent_source_label(row: dict[str, Any] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    source = (
        payload.get("learning_intent_behavior_source")
        or payload.get("local_intended_target_position_source")
        or payload.get("local_urgency_source")
    )
    return str(source or "未知").strip() or "未知"


def _build_rl_position_reason_rows(full_plan: dict[str, Any] | None) -> tuple[list[dict[str, Any]], str]:
    payload = full_plan if isinstance(full_plan, dict) else {}
    signal_rows = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    rows: list[dict[str, Any]] = []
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
        urgency_source = str(row.get("local_urgency_source") or row.get("learning_intent_behavior_source") or "").strip()
        rl_manifest_path = str(row.get("rl_manifest_path") or "").strip()
        rows.append(
            {
                "标的": str(row.get("symbol") or ""),
                "席位": _label_trader(row.get("owner_trader") or row.get("seat_id")),
                "当前仓位": _fmt_pct_text(row.get("current_position")),
                "意图目标仓位": _fmt_pct_text(target_value),
                "意图来源": _learning_intent_source_label(row),
                "目标缺口": _fmt_pct_text(row.get("delta_target_position")),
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


def _build_portfolio_context_guard_readout(full_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    per_trader = diagnostics.get("per_trader") if isinstance(diagnostics.get("per_trader"), dict) else {}
    if not per_trader:
        return None

    ordered_traders = [
        key for key in ["stable", "trend", "opportunistic", "explorer"] if key in per_trader
    ] + [key for key in per_trader.keys() if key not in {"stable", "trend", "opportunistic", "explorer", "data_manager"}]

    rows: list[dict[str, Any]] = []
    dropped_terminal_total = 0

    for trader_name in ordered_traders:
        diag = per_trader.get(trader_name) if isinstance(per_trader.get(trader_name), dict) else {}
        rl_summary = diag.get("rl_serving_summary") if isinstance(diag.get("rl_serving_summary"), dict) else {}
        decision_source = str(
            rl_summary.get("decision_source")
            or diag.get("decision_source")
            or ""
        ).strip()
        if decision_source != "trader_rl_incumbent_serving":
            continue
        guard = rl_summary.get("portfolio_context_guard") if isinstance(rl_summary.get("portfolio_context_guard"), dict) else {}
        if not guard:
            continue

        input_keys = [str(x).strip() for x in (guard.get("input_keys") or []) if str(x).strip()]
        kept_keys = [str(x).strip() for x in (guard.get("kept_keys") or []) if str(x).strip()]
        dropped_terminal_keys = [
            str(x).strip() for x in (guard.get("dropped_terminal_like_keys") or []) if str(x).strip()
        ]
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


def _humanize_step_c_shadow_attribution_hint(value: Any) -> str:
    key = str(value or "").strip()
    mapping = {
        "selection_scores_raw_only_affects_diagnostics": "原始分数只影响说明字段，没有带坏正式骨架",
        "selection_scores_raw_shadow_difference_requires_rootcause": "原始分数被拿掉后出现非预期差异，需要继续查根因",
        "effective_scores_affects_post_processing_only": "有效分数只影响强弱说明，没有带坏正式骨架",
        "effective_scores_shadow_difference_requires_rootcause": "有效分数被拿掉后出现非预期差异，需要继续查根因",
        "ranked_symbols_replaced_by_deterministic_shadow_order": "候选顺序已换成确定性替代顺序，主链仍稳定",
        "ranked_symbols_shadow_difference_requires_projection_review": "候选顺序替代后投影异常，需要继续复核",
    }
    return mapping.get(key, key or "未记录")


def _fallback_step_c_path_guardrail(field_name: str) -> dict[str, Any]:
    mapping: dict[str, dict[str, Any]] = {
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
    return dict(mapping.get(field_name, {}))


def _build_step_c_path_guardrail(
    *,
    payload: dict[str, Any],
    field_name: str,
) -> dict[str, Any]:
    next_candidate = (
        payload.get("rl_step_c_next_apply_candidate")
        if isinstance(payload.get("rl_step_c_next_apply_candidate"), dict)
        else {}
    )
    if str(next_candidate.get("field") or "").strip() == field_name:
        return {
            "path_human_read": str(next_candidate.get("path_human_read") or "").strip(),
            "must_not_read_as": [
                str(item or "").strip()
                for item in (next_candidate.get("must_not_read_as") or [])
                if str(item or "").strip()
            ],
        }

    overview = (
        payload.get("responsibility_layers_completion_overview")
        if isinstance(payload.get("responsibility_layers_completion_overview"), dict)
        else {}
    )
    step_c_matrix = (
        overview.get("step_c_field_matrix") if isinstance(overview.get("step_c_field_matrix"), dict) else {}
    )
    final_status_summary = (
        step_c_matrix.get("final_status_summary")
        if isinstance(step_c_matrix.get("final_status_summary"), dict)
        else {}
    )
    field_summary = (
        final_status_summary.get(field_name)
        if isinstance(final_status_summary.get(field_name), dict)
        else {}
    )
    if field_summary:
        return {
            "path_human_read": str(field_summary.get("human_read") or "").strip(),
            "must_not_read_as": [
                str(item or "").strip()
                for item in (field_summary.get("must_not_read_as") or [])
                if str(item or "").strip()
            ],
        }
    return _fallback_step_c_path_guardrail(field_name)


def _build_step_c_shadow_readout(full_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    per_trader = diagnostics.get("per_trader") if isinstance(diagnostics.get("per_trader"), dict) else {}
    if not per_trader:
        return None

    ordered_traders = [
        key for key in ["stable", "trend", "opportunistic", "explorer"] if key in per_trader
    ] + [key for key in per_trader.keys() if key not in {"stable", "trend", "opportunistic", "explorer", "data_manager"}]

    rows: list[dict[str, Any]] = []
    field_names: set[str] = set()
    passed_count = 0

    for trader_name in ordered_traders:
        diag = per_trader.get(trader_name) if isinstance(per_trader.get(trader_name), dict) else {}
        rl_summary = diag.get("rl_serving_summary") if isinstance(diag.get("rl_serving_summary"), dict) else {}
        shadow = rl_summary.get("step_c_shadow_summary") if isinstance(rl_summary.get("step_c_shadow_summary"), dict) else {}
        if not shadow:
            shadow = diag.get("rl_step_c_shadow_summary") if isinstance(diag.get("rl_step_c_shadow_summary"), dict) else {}
        if not shadow:
            continue
        field_name = str(shadow.get("field_under_test") or "").strip()
        if field_name:
            field_names.add(field_name)
        local_shadow_passed = bool(shadow.get("local_shadow_passed"))
        if local_shadow_passed:
            passed_count += 1
        difference_symbol_count = int(shadow.get("difference_symbol_count") or 0)
        allowed_difference_symbol_count = int(shadow.get("allowed_difference_symbol_count") or 0)
        unexpected_difference_symbol_count = int(shadow.get("unexpected_difference_symbol_count") or 0)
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
        must_not_read_as = [
            str(item or "").strip()
            for item in (path_guardrail.get("must_not_read_as") or [])
            if str(item or "").strip()
        ]

        rows.append(
            {
                "席位": _label_trader(trader_name),
                "测试字段": field_name or "未知",
                "结果": "通过" if local_shadow_passed else "关注",
                "骨架稳定": (
                    "是"
                    if bool(shadow.get("row_contract_stable")) and bool(shadow.get("action_counts_stable")) and bool(shadow.get("seat_action_mode_counts_stable"))
                    else "否"
                ),
                "投影稳定": "是" if bool(shadow.get("projection_stable")) else "否",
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


def _build_position_sizing_reason_sheet(full_plan: dict[str, Any] | None) -> dict[str, Any]:
    payload = full_plan if isinstance(full_plan, dict) else {}
    diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
    ps = diagnostics.get("position_sizing") if isinstance(diagnostics.get("position_sizing"), dict) else {}
    rs = diagnostics.get("rebalance_scheduler") if isinstance(diagnostics.get("rebalance_scheduler"), dict) else {}
    generation_limits = diagnostics.get("generation_limits") if isinstance(diagnostics.get("generation_limits"), dict) else {}
    position_budget = diagnostics.get("position_budget") if isinstance(diagnostics.get("position_budget"), dict) else {}
    trading_policy = payload.get("trading_policy") if isinstance(payload.get("trading_policy"), dict) else {}

    weekly_review = _try_read_json_dict(Path("runtime_data") / "weekly_governance_review_last.json") or {}
    weekly_results = weekly_review.get("results") if isinstance(weekly_review.get("results"), dict) else {}
    auto_review = (
        weekly_results.get("position_sizing_auto_review")
        if isinstance(weekly_results.get("position_sizing_auto_review"), dict)
        else {}
    )
    compare_refresh = auto_review.get("compare_refresh") if isinstance(auto_review.get("compare_refresh"), dict) else {}
    compare_batch_summary = compare_refresh.get("batch_summary") if isinstance(compare_refresh.get("batch_summary"), dict) else {}
    auto_policy = auto_review.get("policy") if isinstance(auto_review.get("policy"), dict) else {}
    promotion = auto_review.get("promotion") if isinstance(auto_review.get("promotion"), dict) else {}

    decision_rows = []
    if ps:
        decision_rows = [
            {"字段": "请求模式", "值": str(ps.get("mode_requested") or "未知")},
            {"字段": "实际模式", "值": str(ps.get("mode_effective") or "未知")},
            {"字段": "请求应用方式", "值": str(ps.get("apply_mode_requested") or "未知")},
            {"字段": "实际应用方式", "值": str(ps.get("apply_mode_effective") or "未知")},
            {"字段": "状态", "值": str(ps.get("status") or "未知")},
            {"字段": "今日原因", "值": _humanize_position_sizing_reason(ps.get("reason"))},
        ]

    auto_rows = []
    auto_mode_resolution = ps.get("auto_mode_resolution") if isinstance(ps.get("auto_mode_resolution"), dict) else {}
    if auto_mode_resolution:
        auto_rows = [
            {"字段": "auto 解析状态", "值": str(auto_mode_resolution.get("status") or "未知")},
            {"字段": "policy 选中的模式", "值": str(auto_mode_resolution.get("selected_mode_by_policy") or "未知")},
            {"字段": "最终应用模式", "值": str(auto_mode_resolution.get("selected_mode_applied") or "未知")},
            {"字段": "policy 是否正式可用", "值": str(auto_mode_resolution.get("policy_ready_for_governed_enforce"))},
            {"字段": "policy 最新窗口", "值": str(auto_mode_resolution.get("policy_window_end_max") or "未知")},
            {"字段": "policy 相对今天天数", "值": str(auto_mode_resolution.get("policy_age_days_vs_as_of") or "未知")},
            {"字段": "auto 说明", "值": _humanize_position_sizing_reason(auto_mode_resolution.get("reason"))},
        ]

    market_regime_rows = _build_market_regime_position_overlay_rows(ps)

    bayes_rows = []
    bayes_gate = ps.get("bayes_gate") if isinstance(ps.get("bayes_gate"), dict) else {}
    if bayes_gate:
        cal = bayes_gate.get("calibration") if isinstance(bayes_gate.get("calibration"), dict) else {}
        post = bayes_gate.get("posterior") if isinstance(bayes_gate.get("posterior"), dict) else {}
        bayes_rows = [
            {"字段": "Bayes 门禁状态", "值": str(bayes_gate.get("status") or "未知")},
            {"字段": "Bayes 被请求模式", "值": str(bayes_gate.get("selected_mode") or "未知")},
            {"字段": "Bayes 未通过原因", "值": _humanize_position_sizing_reason(bayes_gate.get("reason"))},
            {"字段": "校准 ready", "值": str(cal.get("ready_for_governed_enforce"))},
            {"字段": "校准样本总量", "值": str(cal.get("n_samples_total") or "未知")},
            {"字段": "后验 ready", "值": str(post.get("ready_for_governed_enforce"))},
            {"字段": "后验证据最新窗口", "值": str(post.get("window_end_latest") or "未知")},
        ]

    governance_rows = []
    if auto_review:
        reason_metrics = (
            compare_batch_summary.get("reason_metrics")
            if isinstance(compare_batch_summary.get("reason_metrics"), dict)
            else {}
        )
        governance_rows = [
            {"字段": "本周自动复评状态", "值": str(auto_review.get("status") or "未知")},
            {"字段": "compare 刷新状态", "值": str(compare_refresh.get("status") or "未知")},
            {"字段": "compare 最新窗口", "值": str(reason_metrics.get("window_end_max") or "未知")},
            {"字段": "本周 policy 结论", "值": str(auto_policy.get("mode_selected") or "未知")},
            {"字段": "本周 policy 原因", "值": str(auto_policy.get("reason") or "未知")},
            {"字段": "是否发生切换", "值": str(promotion.get("changed"))},
            {"字段": "从", "值": str(promotion.get("from_mode") or "无历史")},
            {"字段": "到", "值": str(promotion.get("to_mode") or "未知")},
        ]

    downstream_rows = []
    if trading_policy or generation_limits or position_budget or rs:
        generation_limits_derived = (
            generation_limits.get("derived") if isinstance(generation_limits.get("derived"), dict) else {}
        )
        downstream_rows = [
            {
                "层": "交易政策",
                "说明": (
                    f"market_regime_4state={((trading_policy.get('market_regime_position') or {}).get('bucket_4_state') or '未知')}；"
                    f"target_cash_ratio={_fmt_pct_text(trading_policy.get('target_cash_ratio'))}"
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
                    "target_gross_exposure="
                    f"{_fmt_pct_text(generation_limits_derived.get('target_gross_exposure_effective'))}"
                ),
            },
            {
                "层": "仓位预算",
                "说明": (
                    f"budget_after={_fmt_pct_text(position_budget.get('total_exposure_after'))}；"
                    f"remaining={_fmt_pct_text(position_budget.get('remaining_unallocated'))}"
                ),
            },
            {
                "层": "分批执行",
                "说明": (
                    f"mode={rs.get('mode_effective') or '未知'}；"
                    f"status={rs.get('status') or '未知'}；reason={rs.get('reason') or '未知'}"
                ),
            },
        ]

    per_symbol_rows: list[dict[str, Any]] = []
    per_symbol = ps.get("per_symbol") if isinstance(ps.get("per_symbol"), dict) else {}
    for sym, row in per_symbol.items():
        if not isinstance(row, dict):
            continue
        per_symbol_rows.append(
            {
                "symbol": str(sym),
                "base": _fmt_pct_text(row.get("base_target_position")),
                "kelly_cap": _fmt_pct_text(row.get("kelly_cap")),
                "posterior_scale": (f"{float(row.get('posterior_scale')):.3f}" if row.get("posterior_scale") is not None else "未知"),
                "posterior_shrink": (f"{float(row.get('posterior_shrink')):.3f}" if row.get("posterior_shrink") is not None else "未知"),
                "bucket_shrink": (f"{float(row.get('bucket_shrink')):.3f}" if row.get("bucket_shrink") is not None else "未知"),
                "final": _fmt_pct_text(row.get("final_target_position")),
                "原因": "；".join([_humanize_position_sizing_reason(x) for x in (row.get("reasons") or []) if str(x)]) or "无",
            }
        )
    per_symbol_rows.sort(key=lambda r: (0 if r.get("base") != r.get("final") else 1, str(r.get("symbol") or "")))
    rl_signal_rows, rl_signal_summary_line = _build_rl_position_reason_rows(payload)
    portfolio_context_guard = _build_portfolio_context_guard_readout(payload)
    step_c_shadow_readout = _build_step_c_shadow_readout(payload)

    mode_effective = str(ps.get("mode_effective") or "未知")
    headline = f"今天最终仓位模式：{mode_effective}"
    if promotion:
        headline += f"｜本周自动复评：{str(promotion.get('status') or '未知')}"

    return {
        "headline": headline,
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


def render_position_sizing_reason_sheet(*, full_plan: dict[str, Any]) -> None:
    sheet = _build_position_sizing_reason_sheet(full_plan)
    st.markdown("### 📏 仓位原因解释")
    st.caption("人话：这块回答今天为什么是这个单票仓位、Bayes/Kelly 为什么上或没上、后面还有哪些层继续把仓位压回去。")
    st.write(str(sheet.get("headline") or "今天没有可解释的仓位证据"))

    if sheet.get("decision_rows"):
        st.markdown("**今日最终结论**")
        st.table(sheet.get("decision_rows"))
    if sheet.get("auto_rows"):
        st.markdown("**auto 模式怎么判的**")
        st.table(sheet.get("auto_rows"))
    if sheet.get("market_regime_rows"):
        st.markdown("**市场仓位状态（facts-only）**")
        st.caption("人话：这里只解释 PositionSizing 今天为什么给这个单票上限；它不是低置信 MarketEnv，也不是新增选股条件。")
        st.table(sheet.get("market_regime_rows"))
    if sheet.get("bayes_rows"):
        st.markdown("**Bayes 门禁**")
        st.table(sheet.get("bayes_rows"))
    if sheet.get("governance_rows"):
        st.markdown("**本周自动复评结果**")
        st.table(sheet.get("governance_rows"))
    if sheet.get("downstream_rows"):
        st.markdown("**后面还有哪些层继续压仓**")
        st.table(sheet.get("downstream_rows"))
    if sheet.get("rl_signal_rows"):
        st.markdown("**今天每条 RL 信号为什么是这个仓位**")
        if sheet.get("rl_signal_summary_line"):
            st.caption(str(sheet.get("rl_signal_summary_line") or ""))
        st.table(sheet.get("rl_signal_rows"))
    portfolio_context_guard = sheet.get("portfolio_context_guard") if isinstance(sheet.get("portfolio_context_guard"), dict) else {}
    if portfolio_context_guard:
        st.markdown("**RL 输入边界护栏**")
        if portfolio_context_guard.get("summary_line"):
            st.caption(str(portfolio_context_guard.get("summary_line") or ""))
        if portfolio_context_guard.get("note"):
            st.caption(str(portfolio_context_guard.get("note") or ""))
        st.table(portfolio_context_guard.get("rows") or [])
    step_c_shadow_readout = sheet.get("step_c_shadow_readout") if isinstance(sheet.get("step_c_shadow_readout"), dict) else {}
    if step_c_shadow_readout:
        st.markdown("**Step C 局部 shadow 验收**")
        if step_c_shadow_readout.get("summary_line"):
            st.caption(str(step_c_shadow_readout.get("summary_line") or ""))
        if step_c_shadow_readout.get("note"):
            st.caption(str(step_c_shadow_readout.get("note") or ""))
        st.table(step_c_shadow_readout.get("rows") or [])
    if sheet.get("per_symbol_rows"):
        st.markdown("**单票缩放过程（最多 12 只）**")
        st.table(sheet.get("per_symbol_rows"))





def _label_non_buy_reason(reason: Any) -> str:
    key = str(reason or "").strip().lower()
    mapping = {
        "seat_blocked": "席位限制阻断新买入",
        "filter_out": "标的未通过当前 trader 过滤",
        "held_keep_minimal": "已有持仓继续观察",
        "held_reduce_minimal": "已有持仓触发最小减仓判断",
        "held_exit_minimal": "已有持仓触发最小卖出判断",
        "non_buy_without_reason": "未记录非买入原因",
    }
    return mapping.get(key, str(reason or "未知原因"))


def _label_held_reasoning_key(reason: Any) -> str:
    key = str(reason or "").strip().lower()
    mapping = {
        "held_add_minimal": "保守加仓",
        "held_reduce_minimal": "减仓保护",
        "held_exit_minimal": "卖出保护",
        "held_keep_minimal": "继续观察",
    }
    return mapping.get(key, str(reason or "未知原因"))


def _fmt_pct_compact(value: Any) -> str:
    try:
        if value is None or value == "":
            return ""
        return f"{float(value) * 100.0:.1f}%"
    except Exception:
        return ""


def _fmt_money_compact(value: Any) -> str:
    try:
        if value is None or value == "":
            return ""
        return f"{float(value):,.2f}"
    except Exception:
        return ""


def _parse_pct_text(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("%"):
        text = text[:-1]
    try:
        return float(text) / 100.0
    except Exception:
        return None


def _parse_money_text(value: Any) -> float | None:
    text = str(value or "").strip().replace(",", "")
    if not text or text == "-":
        return None
    try:
        return float(text)
    except Exception:
        return None


def _build_held_reasoning_summary_line(summary: dict[str, Any] | None) -> str:
    payload = summary if isinstance(summary, dict) else {}
    reason_counts = payload.get("held_reasoning_snapshot_reason_counts") if isinstance(payload.get("held_reasoning_snapshot_reason_counts"), dict) else {}
    if not reason_counts:
        return ""
    ordered = sorted(reason_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
    parts = [
        f"{_label_held_reasoning_key(reason)}{int(count or 0)}次"
        for reason, count in ordered[:2]
        if int(count or 0) > 0
    ]
    if not parts:
        return ""
    return "held原因=" + "、".join(parts)


def _build_held_reasoning_examples_note(summary: dict[str, Any] | None) -> str:
    payload = summary if isinstance(summary, dict) else {}
    examples = payload.get("held_reasoning_snapshot_examples") if isinstance(payload.get("held_reasoning_snapshot_examples"), list) else []
    if not examples:
        return ""
    rendered: list[str] = []
    for row in examples[:2]:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        reason_label = _label_held_reasoning_key(row.get("reasoning_key"))
        current_ratio = _fmt_pct_compact(row.get("current_position_ratio"))
        target_ratio = _fmt_pct_compact(row.get("target_position"))
        approved_buying_power = _fmt_money_compact(row.get("approved_buying_power"))
        deployable_cash = _fmt_money_compact(row.get("deployable_cash"))
        bits: list[str] = []
        if current_ratio or target_ratio:
            current_text = current_ratio or "未知"
            target_text = target_ratio or "未知"
            bits.append(f"当前仓位={current_text}→目标={target_text}")
        if approved_buying_power:
            bits.append(f"可批资金={approved_buying_power}")
        if deployable_cash:
            bits.append(f"可动用={deployable_cash}")
        style_metrics = row.get("style_metrics") if isinstance(row.get("style_metrics"), dict) else {}
        trend_strength = _fmt_pct_compact(style_metrics.get("trend_strength"))
        if trend_strength:
            bits.append(f"趋势强度={trend_strength}")
        prefix = symbol or "未知标的"
        if bits:
            rendered.append(f"{prefix} {reason_label}（{'；'.join(bits)}）")
        else:
            rendered.append(f"{prefix} {reason_label}")
    if not rendered:
        return ""
    return "结构化样例=" + "；".join(rendered)


def _build_single_trader_held_reasoning_rows(summary: dict[str, Any] | None) -> list[dict[str, str]]:
    payload = summary if isinstance(summary, dict) else {}
    examples = payload.get("held_reasoning_snapshot_examples") if isinstance(payload.get("held_reasoning_snapshot_examples"), list) else []
    rows: list[dict[str, str]] = []
    for row in examples[:5]:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip() or "未知标的"
        reason_label = _label_held_reasoning_key(row.get("reasoning_key"))
        current_ratio = _fmt_pct_compact(row.get("current_position_ratio")) or "未知"
        target_ratio = _fmt_pct_compact(row.get("target_position")) or "未知"
        approved_buying_power = _fmt_money_compact(row.get("approved_buying_power")) or "-"
        deployable_cash = _fmt_money_compact(row.get("deployable_cash")) or "-"
        style_metrics = row.get("style_metrics") if isinstance(row.get("style_metrics"), dict) else {}
        trend_strength = _fmt_pct_compact(style_metrics.get("trend_strength")) or "-"
        rows.append(
            {
                "标的": symbol,
                "动作原因": reason_label,
                "当前仓位": current_ratio,
                "目标仓位": target_ratio,
                "可批资金": approved_buying_power,
                "可动用": deployable_cash,
                "趋势强度": trend_strength,
            }
        )
    return rows


def _build_signal_held_snapshot_brief(row: dict[str, Any] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    snapshot = payload.get("held_reasoning_snapshot") if isinstance(payload.get("held_reasoning_snapshot"), dict) else {}
    if not snapshot:
        return ""
    current_ratio = _fmt_pct_compact(snapshot.get("current_position_ratio"))
    target_ratio = _fmt_pct_compact(snapshot.get("target_position"))
    approved_buying_power = _fmt_money_compact(snapshot.get("approved_buying_power"))
    deployable_cash = _fmt_money_compact(snapshot.get("deployable_cash"))
    bits: list[str] = []
    if current_ratio or target_ratio:
        current_text = current_ratio or "未知"
        target_text = target_ratio or "未知"
        bits.append(f"当前仓位={current_text}→目标={target_text}")
    if approved_buying_power:
        bits.append(f"可批资金={approved_buying_power}")
    if deployable_cash:
        bits.append(f"可动用={deployable_cash}")
    style_metrics = snapshot.get("style_metrics") if isinstance(snapshot.get("style_metrics"), dict) else {}
    trend_strength = _fmt_pct_compact(style_metrics.get("trend_strength"))
    if trend_strength:
        bits.append(f"趋势强度={trend_strength}")
    if not bits:
        return ""
    return "结构化证据=" + "；".join(bits)


def _build_single_trader_seat_state_action_readout(trader_name: str, summary: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = summary if isinstance(summary, dict) else {}
    if not payload:
        return None
    action_counts = payload.get("action_counts") if isinstance(payload.get("action_counts"), dict) else {}
    mode_counts = payload.get("seat_action_mode_counts") if isinstance(payload.get("seat_action_mode_counts"), dict) else {}
    non_buy_counts = payload.get("non_buy_reason_counts") if isinstance(payload.get("non_buy_reason_counts"), dict) else {}
    sell_signal_count = int(payload.get("sell_signal_symbol_count") or 0)
    blocked_count = int(payload.get("seat_blocked_count") or 0)
    limited_buy_count = int(mode_counts.get("limited_buy") or 0)
    active_buy_count = int(mode_counts.get("active_buy") or 0)
    held_reduce_count = int(mode_counts.get("held_reduce") or 0)
    held_exit_count = int(mode_counts.get("held_exit") or 0)
    held_keep_count = int(mode_counts.get("held_keep") or 0)
    held_add_count = int(payload.get("held_add_count") or 0)
    hold_count = int(action_counts.get("hold") or 0)
    buy_count = int(action_counts.get("buy") or 0)
    sell_count = int(action_counts.get("sell") or 0)
    sellable_max = int(payload.get("sellable_symbol_count_max") or 0)
    locked_max = int(payload.get("locked_symbol_count_max") or 0)
    reserve_avg = payload.get("cash_reserve_ratio_avg")
    reserve_max = payload.get("cash_reserve_ratio_max")

    if blocked_count > 0:
        headline = f"席位限制阻断新买入 {blocked_count} 次"
    elif limited_buy_count > 0:
        headline = f"席位限制缩买 {limited_buy_count} 次"
    elif held_add_count > 0:
        headline = f"已出现已持仓后保守加仓 {held_add_count} 次"
    elif held_reduce_count > 0:
        headline = f"已出现最小减仓判断 {held_reduce_count} 次"
    elif sell_signal_count > 0:
        headline = f"已出现最小卖出信号 {sell_signal_count} 只"
    elif buy_count > 0 and active_buy_count > 0:
        headline = f"今天以正常新增买入为主（{buy_count} 次）"
    elif held_keep_count > 0:
        headline = f"今天以持仓观察为主（{held_keep_count} 次）"
    else:
        headline = f"今天以持有观察为主（hold={hold_count}）"

    bits = [
        f"buy={buy_count}",
        f"hold={hold_count}",
        f"sell={sell_count}",
    ]
    if limited_buy_count > 0:
        bits.append(f"缩买={limited_buy_count}")
    if blocked_count > 0:
        bits.append(f"冻结阻断={blocked_count}")
    if reserve_avg is not None:
        bits.append(f"保留现金均值={float(reserve_avg) * 100.0:.1f}%")
    if reserve_max is not None:
        bits.append(f"保留现金峰值={float(reserve_max) * 100.0:.1f}%")
    if sellable_max > 0:
        bits.append(f"可卖仓位最多={sellable_max}")
    if locked_max > 0:
        bits.append(f"锁仓最多={locked_max}")
    if sell_signal_count > 0:
        bits.append(f"卖出信号={sell_signal_count}")
    if held_add_count > 0:
        bits.append(f"持仓保守加仓={held_add_count}")
    if held_reduce_count > 0:
        bits.append(f"持仓减仓判断={held_reduce_count}")
    if held_exit_count > 0:
        bits.append(f"持仓卖出判断={held_exit_count}")
    if held_keep_count > 0:
        bits.append(f"持仓继续观察={held_keep_count}")
    held_reasoning_summary_line = _build_held_reasoning_summary_line(payload)
    if held_reasoning_summary_line:
        bits.append(held_reasoning_summary_line)

    top_reason = ""
    if non_buy_counts:
        ordered = sorted(non_buy_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
        top_reason = "；".join([f"{_label_non_buy_reason(k)}={int(v or 0)}" for k, v in ordered[:2]])
    held_reasoning_examples_line = _build_held_reasoning_examples_note(payload)
    if held_reasoning_examples_line:
        top_reason = "；".join([x for x in [top_reason, held_reasoning_examples_line] if str(x).strip()])
    held_reasoning_rows = _build_single_trader_held_reasoning_rows(payload)

    return {
        "trader": _label_trader(trader_name),
        "headline": headline,
        "summary_line": "；".join(bits),
        "note": top_reason,
        "held_add_count": held_add_count,
        "cash_reserve_ratio_avg": reserve_avg,
        "held_reasoning_summary_line": held_reasoning_summary_line,
        "held_reasoning_examples_line": held_reasoning_examples_line,
        "held_reasoning_rows": held_reasoning_rows,
    }


def _build_team_trader_seat_state_action_rows(window_by_trader: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = window_by_trader if isinstance(window_by_trader, dict) else {}
    rows: list[dict[str, Any]] = []
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in payload] + [x for x in payload.keys() if x not in {"stable", "trend", "opportunistic", "explorer", "default"}]
    for trader_name in ordered:
        node = payload.get(trader_name) if isinstance(payload.get(trader_name), dict) else {}
        diagnostics = node.get("diagnostics") if isinstance(node.get("diagnostics"), dict) else {}
        trader_diag = diagnostics.get("trader") if isinstance(diagnostics.get("trader"), dict) else {}
        summary = trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else {}
        row = _build_single_trader_seat_state_action_readout(str(trader_name), summary)
        if isinstance(row, dict) and row:
            rows.append(row)
    return rows


def _build_team_trader_seat_state_action_evidence_rows(action_rows: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    rows = action_rows if isinstance(action_rows, list) else []
    out: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        trader = str(row.get("trader") or "").strip() or "未知席位"
        detail_rows = row.get("held_reasoning_rows") if isinstance(row.get("held_reasoning_rows"), list) else []
        for detail in detail_rows[:3]:
            if not isinstance(detail, dict):
                continue
            out.append(
                {
                    "席位": trader,
                    "标的": str(detail.get("标的") or ""),
                    "动作原因": str(detail.get("动作原因") or ""),
                    "当前仓位": str(detail.get("当前仓位") or ""),
                    "目标仓位": str(detail.get("目标仓位") or ""),
                    "可批资金": str(detail.get("可批资金") or ""),
                    "可动用": str(detail.get("可动用") or ""),
                    "趋势强度": str(detail.get("趋势强度") or ""),
                }
            )
    return out


def _build_team_trader_held_reasoning_comparison_rows(action_rows: list[dict[str, Any]] | None) -> list[dict[str, str]]:
    rows = action_rows if isinstance(action_rows, list) else []
    out: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        trader = str(row.get("trader") or "").strip() or "未知席位"
        detail_rows = row.get("held_reasoning_rows") if isinstance(row.get("held_reasoning_rows"), list) else []
        lead = detail_rows[0] if detail_rows and isinstance(detail_rows[0], dict) else {}
        action_reason = str(lead.get("动作原因") or "").strip()
        if not action_reason:
            headline = str(row.get("headline") or "").strip()
            action_reason = headline or "暂无 held 证据"
        current_ratio_value = _parse_pct_text(lead.get("当前仓位"))
        target_ratio_value = _parse_pct_text(lead.get("目标仓位"))
        trend_strength_value = _parse_pct_text(lead.get("趋势强度"))
        approved_buying_power_value = _parse_money_text(lead.get("可批资金"))
        deployable_cash_value = _parse_money_text(lead.get("可动用"))
        anomaly_bits: list[str] = []
        if action_reason == "保守加仓":
            if (
                current_ratio_value is not None
                and current_ratio_value >= 0.08
                and target_ratio_value is not None
                and target_ratio_value > current_ratio_value
            ):
                anomaly_bits.append("高仓位仍想加仓")
            if (
                trend_strength_value is not None
                and trend_strength_value <= 0.015
                and target_ratio_value is not None
                and target_ratio_value > 0.0
            ):
                anomaly_bits.append("趋势偏弱仍想加仓")
            if target_ratio_value is not None and current_ratio_value is not None and target_ratio_value <= current_ratio_value:
                anomaly_bits.append("想加仓但目标未高于当前仓位")
            if (
                approved_buying_power_value is not None
                and approved_buying_power_value <= 0.0
            ) or (
                deployable_cash_value is not None
                and deployable_cash_value <= 0.0
            ):
                anomaly_bits.append("预算已接近用尽")
        elif action_reason == "继续观察":
            if current_ratio_value is not None and current_ratio_value >= 0.08:
                anomaly_bits.append("高仓位继续观察")
            if trend_strength_value is not None and trend_strength_value <= 0.01:
                anomaly_bits.append("趋势偏弱仍未减仓")
        elif action_reason == "减仓保护":
            if (
                current_ratio_value is not None
                and target_ratio_value is not None
                and target_ratio_value >= current_ratio_value
            ):
                anomaly_bits.append("减仓判断但目标未低于当前仓位")
        anomaly_text = "；".join(anomaly_bits) if anomaly_bits else "-"
        out.append(
            {
                "席位": trader,
                "主动作": action_reason,
                "当前仓位": str(lead.get("当前仓位") or "-"),
                "目标仓位": str(lead.get("目标仓位") or "-"),
                "可批资金": str(lead.get("可批资金") or "-"),
                "可动用": str(lead.get("可动用") or "-"),
                "趋势强度": str(lead.get("趋势强度") or "-"),
                "异常提示": anomaly_text,
                "动作摘要": str(row.get("headline") or ""),
            }
        )
    return out


def _build_team_trader_held_reasoning_comparison_summary_line(rows: list[dict[str, Any]] | None) -> str:
    payload = rows if isinstance(rows, list) else []
    if not payload:
        return ""
    parts: list[str] = []
    for row in payload[:4]:
        if not isinstance(row, dict):
            continue
        trader = str(row.get("席位") or "").strip()
        action = str(row.get("主动作") or "").strip()
        if trader and action:
            parts.append(f"{trader}={action}")
    if not parts:
        return ""
    return "4席位 held 对比：" + "；".join(parts)


def _build_team_trader_held_reasoning_alert_summary_line(rows: list[dict[str, Any]] | None) -> str:
    payload = rows if isinstance(rows, list) else []
    flagged: list[str] = []
    for row in payload[:4]:
        if not isinstance(row, dict):
            continue
        alert = str(row.get("异常提示") or "").strip()
        trader = str(row.get("席位") or "").strip()
        if not trader or not alert or alert == "-":
            continue
        flagged.append(f"{trader}={alert}")
    if not flagged:
        return ""
    return "重点盯盘：" + "；".join(flagged)


def _build_team_trader_held_add_summary_line(action_rows: list[dict[str, Any]] | None) -> str:
    rows = action_rows if isinstance(action_rows, list) else []
    held_add_rows: list[tuple[str, int]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        count = int(row.get("held_add_count") or 0)
        if count <= 0:
            continue
        held_add_rows.append((str(row.get("trader") or "未知席位"), count))
    if not held_add_rows:
        return ""
    parts = [f"{trader} {count} 次" for trader, count in held_add_rows[:3]]
    return "本轮已观察到持仓后保守加仓：" + "；".join(parts)

def _build_seat_state_snapshot_readout(trader_evidence: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = trader_evidence if isinstance(trader_evidence, dict) else {}
    summary = payload.get("seat_state_snapshot_summary") if isinstance(payload.get("seat_state_snapshot_summary"), dict) else {}
    by_trader = payload.get("seat_state_snapshot_summary_by_trader") if isinstance(payload.get("seat_state_snapshot_summary_by_trader"), dict) else {}
    if not summary and not by_trader:
        return None

    merged_keys = list(dict.fromkeys(
        ["stable", "trend", "opportunistic", "explorer"]
        + [str(x) for x in by_trader.keys() if str(x)]
    ))
    rows: list[dict[str, Any]] = []
    for trader_key in merged_keys:
        trader_name = str(trader_key or "").strip()
        if not trader_name:
            continue
        node = by_trader.get(trader_name) if isinstance(by_trader.get(trader_name), dict) else {}
        if not node:
            continue
        constraints = [
            _label_constraint(x)
            for x in (node.get("constraints_applied") or [])
            if str(x)
        ]
        positions_summary = node.get("positions_summary") if isinstance(node.get("positions_summary"), dict) else {}
        evidence_status_line = _build_budget_evidence_status_line({"evidence_source_summary": dict(node.get("evidence_source_summary") or {})})
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "status": _label_status(node.get("status")),
                "approved_buying_power": _fmt_money_readout(node.get("approved_buying_power")),
                "deployable_cash": _fmt_money_readout(node.get("deployable_cash")),
                "committed_capital": _fmt_money_readout(node.get("committed_capital")),
                "positions": (
                    f"总{int(positions_summary.get('symbol_count') or 0)} / "
                    f"可卖{int(positions_summary.get('sellable_symbol_count') or 0)} / "
                    f"锁定{int(positions_summary.get('locked_symbol_count') or 0)}"
                ),
                "constraints": "；".join(constraints) if constraints else "无明显限制",
                "evidence": evidence_status_line or "暂无证据来源摘要",
            }
        )

    source_versions = summary.get("source_versions") if isinstance(summary.get("source_versions"), dict) else {}
    summary_line_bits: list[str] = []
    if summary.get("as_of_date"):
        summary_line_bits.append(f"as_of={summary.get('as_of_date')}")
    if summary.get("seat_count") is not None:
        summary_line_bits.append(f"seat_count={int(summary.get('seat_count') or 0)}")
    budget_version = str(source_versions.get("budget_version") or "").strip()
    if budget_version:
        summary_line_bits.append(f"budget={budget_version}")
    exposure_version = str(source_versions.get("exposure_version") or "").strip()
    if exposure_version:
        summary_line_bits.append(f"exposure={exposure_version}")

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



def _humanize_explicit_sell_row_missing_reason(*, reason_code: str | None, sched_row: dict[str, Any] | None, signal_row: dict[str, Any] | None) -> str | None:
    code = str(reason_code or "").strip().lower()
    sched = sched_row if isinstance(sched_row, dict) else {}
    signal = signal_row if isinstance(signal_row, dict) else {}
    urgency_source = str(sched.get("local_urgency_source") or "").strip().lower()

    def _as_float(value: Any) -> float | None:
        try:
            if value is None:
                return None
            return float(value)
        except Exception:
            return None

    current_position = _as_float(sched.get("current_position"))
    final_target = _as_float(sched.get("final_target_position"))
    scheduled_target = _as_float(sched.get("scheduled_target_today"))
    sellable_shares = _as_float(signal.get("sellable_shares"))
    locked_shares_today = _as_float(signal.get("locked_shares_today"))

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



def _summarize_sell_reason(row: dict[str, Any] | None) -> str:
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



def _humanize_reduce_row_missing_reason(*, reason_code: str | None, sched_row: dict[str, Any] | None, signal_row: dict[str, Any] | None) -> str | None:
    code = str(reason_code or "").strip().lower()
    sched = sched_row if isinstance(sched_row, dict) else {}
    signal = signal_row if isinstance(signal_row, dict) else {}

    def _as_float(value: Any) -> float | None:
        try:
            if value is None:
                return None
            return float(value)
        except Exception:
            return None

    current_position = _as_float(sched.get("current_position"))
    final_target = _as_float(sched.get("final_target_position"))
    scheduled_target = _as_float(sched.get("scheduled_target_today"))
    sellable_shares = _as_float(signal.get("sellable_shares"))
    locked_shares_today = _as_float(signal.get("locked_shares_today"))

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



def _humanize_signal_reasoning(row: dict[str, Any] | None) -> str:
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


def _humanize_feature_set_id(feature_set_id: Any) -> str:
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


def _build_observation_resolution_note(training_evidence: dict[str, Any] | None) -> str:
    payload = training_evidence if isinstance(training_evidence, dict) else {}
    latest_complete_trade_date = str(payload.get("latest_complete_trade_date") or "").strip()
    latest_date_based_trade_date = str(payload.get("latest_date_based_complete_trade_date") or "").strip()
    resolution_status = str(payload.get("observation_latest_complete_trade_date_resolution_status") or "").strip().lower()
    suspend_exempt_count = int(payload.get("observation_cyq_suspend_exempt_symbol_count") or 0)
    suspend_exempt_sample = [
        str(x).strip()
        for x in (payload.get("observation_cyq_suspend_exempt_symbols_sample") or [])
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


def _build_signal_observation_brief(row: dict[str, Any] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    training_evidence = payload.get("training_evidence") if isinstance(payload.get("training_evidence"), dict) else {}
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


def _build_execution_observation_summary(signal_rows: list[dict[str, Any]] | None) -> str:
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


def _build_signal_top_line(row: dict[str, Any] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    symbol = str(payload.get("symbol") or "").strip()
    trader = _label_trader(payload.get("owner_trader") or payload.get("seat_id"))
    reasoning = str(payload.get("reasoning") or "").strip()
    signal_action = str(payload.get("signal_action") or "").strip().lower()
    seat_action_mode = str(payload.get("seat_action_mode") or "").strip().lower()
    has_position = bool(payload.get("has_position"))
    try:
        target_position = float(
            payload.get("local_intended_target_position_before_position_sizing")
            if payload.get("local_intended_target_position_before_position_sizing") is not None
            else payload.get("target_position") or 0.0
        )
    except Exception:
        target_position = 0.0

    if reasoning.startswith("held_add_minimal(") or (has_position and seat_action_mode in {"active_buy", "limited_buy"} and signal_action not in {"reduce", "sell"}):
        action_label = "已持仓后保守加仓"
    elif signal_action == "reduce" or reasoning.startswith("held_reduce_minimal("):
        action_label = "减仓到目标仓位"
    elif signal_action == "sell" or reasoning.startswith("held_exit_minimal("):
        action_label = "清仓卖出"
    else:
        action_label = "正常新买入" if target_position > 0.0 else "继续观察"

    bits = []
    if trader:
        bits.append(str(trader))
    bits.append(str(action_label))
    bits.append(f"目标={target_position * 100.0:.1f}%")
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
    prefix = symbol or "未知标的"
    return f"{prefix}：" + "｜".join(bits)


def _summarize_reduce_reason(row: dict[str, Any] | None) -> str:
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
    return "减仓到目标仓位"



def _build_explicit_sell_readout(
    *,
    signals: list[dict[str, Any]] | None,
    diagnostics: dict[str, Any] | None,
    orders: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    signal_rows = [row for row in (signals or []) if isinstance(row, dict) and str(row.get("signal_action") or "").strip().lower() == "sell"]
    if not signal_rows:
        return None

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    exec_diag = diag.get("executable_orders") if isinstance(diag.get("executable_orders"), dict) else {}
    sched = exec_diag.get("rebalance_scheduler") if isinstance(exec_diag.get("rebalance_scheduler"), dict) else {}
    sched_per_symbol = sched.get("per_symbol") if isinstance(sched.get("per_symbol"), dict) else {}
    exec_summary = exec_diag.get("summary") if isinstance(exec_diag.get("summary"), dict) else {}

    sell_order_symbols = {
        str(row.get("symbol") or "").strip()
        for row in (orders or [])
        if isinstance(row, dict) and str(row.get("action") or "").strip().lower() == "sell" and str(row.get("symbol") or "").strip()
    }

    rows: list[dict[str, Any]] = []
    with_order_count = 0
    bypass_count = 0
    for row in signal_rows:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        sched_row = sched_per_symbol.get(symbol) if isinstance(sched_per_symbol.get(symbol), dict) else {}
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
        row_readout = {
            "symbol": symbol,
            "trader": _label_trader(row.get("owner_trader") or row.get("seat_id")),
            "plan_action": "清仓卖出",
            "reason": _summarize_sell_reason(row),
            "execution": "已生成卖单" if executed else "今天未生成卖单",
            "scheduler": scheduler_text,
        }
        if not executed:
            missing_reason = _humanize_explicit_sell_row_missing_reason(
                reason_code=exec_summary.get("reason_code"),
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
    signals: list[dict[str, Any]] | None,
    diagnostics: dict[str, Any] | None,
    orders: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    signal_rows = [row for row in (signals or []) if isinstance(row, dict) and str(row.get("signal_action") or "").strip().lower() == "reduce"]
    if not signal_rows:
        return None

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    exec_diag = diag.get("executable_orders") if isinstance(diag.get("executable_orders"), dict) else {}
    sched = exec_diag.get("rebalance_scheduler") if isinstance(exec_diag.get("rebalance_scheduler"), dict) else {}
    sched_per_symbol = sched.get("per_symbol") if isinstance(sched.get("per_symbol"), dict) else {}
    exec_summary = exec_diag.get("summary") if isinstance(exec_diag.get("summary"), dict) else {}

    sell_order_symbols = {
        str(row.get("symbol") or "").strip()
        for row in (orders or [])
        if isinstance(row, dict) and str(row.get("action") or "").strip().lower() == "sell" and str(row.get("symbol") or "").strip()
    }

    rows: list[dict[str, Any]] = []
    with_order_count = 0
    for row in signal_rows:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        sched_row = sched_per_symbol.get(symbol) if isinstance(sched_per_symbol.get(symbol), dict) else {}
        urgency_source = str(sched_row.get("local_urgency_source") or "").strip()
        executed = symbol in sell_order_symbols
        if executed:
            with_order_count += 1
        scheduler_text = f"按调度推进（{urgency_source}）" if urgency_source else "未记录调度摘要"
        row_readout = {
            "symbol": symbol,
            "trader": _label_trader(row.get("owner_trader") or row.get("seat_id")),
            "plan_action": "减仓到目标仓位",
            "reason": _summarize_reduce_reason(row),
            "execution": "已生成卖单" if executed else "今天未生成卖单",
            "scheduler": scheduler_text,
        }
        try:
            target_position = (
                float(row.get("local_intended_target_position_before_position_sizing"))
                if row.get("local_intended_target_position_before_position_sizing") is not None
                else None
            )
        except Exception:
            target_position = None
        if target_position is not None:
            row_readout["目标仓位"] = f"{target_position * 100:.1f}%"
            target_source = _learning_intent_source_label(row)
            if target_source != "未知":
                row_readout["目标来源"] = target_source
        if not executed:
            missing_reason = _humanize_reduce_row_missing_reason(
                reason_code=exec_summary.get("reason_code"),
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
        target_text = str(row.get("目标仓位") or "").strip()
        if symbol and target_text:
            preview_bits.append(f"{symbol}→{target_text}")
    if preview_bits:
        summary_bits.append("目标=" + ", ".join(preview_bits))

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




def _build_order_policy_scope_readout(orders: list[dict[str, Any]] | None) -> dict[str, Any] | None:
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
        headline = f"今天有 {global_count} 条全局覆盖订单，不能全部算 trader 自主动作"
    elif seat_count > 0:
        headline = f"今天订单以 trader 自主动作 为主（seat={seat_count}）"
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

def _build_learned_fields_verify_readout(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    summary = diag.get("learned_fields_verify_summary") if isinstance(diag.get("learned_fields_verify_summary"), dict) else {}
    if not summary:
        return None
    readout = summary.get("business_readout") if isinstance(summary.get("business_readout"), dict) else {}
    by_trader = summary.get("by_trader") if isinstance(summary.get("by_trader"), dict) else {}
    summary_bits = [
        f"trader={int(summary.get('traders_total') or 0)}",
        f"ready={int(summary.get('traders_ready_for_min_shadow_verify') or 0)}",
        f"sell_path={int(summary.get('traders_with_shadow_sell_path_observed') or 0)}",
    ]
    missing = summary.get("traders_missing_sell_side_evidence") if isinstance(summary.get("traders_missing_sell_side_evidence"), list) else []
    if missing:
        summary_bits.append("缺卖出证据=" + ",".join(str(x) for x in missing if str(x)))
    snapshot_missing = int(summary.get("traders_with_eval_sell_but_shadow_snapshot_missing_count") or 0)
    if snapshot_missing > 0:
        summary_bits.append(f"snapshot偏保守={snapshot_missing}")
    risk_response_count = int(summary.get("traders_with_risk_response_observed_count") or 0)
    if risk_response_count > 0:
        summary_bits.append(f"风险响应={risk_response_count}")
    buy_reallocation_count = int(summary.get("traders_with_buy_reallocation_observed_count") or 0)
    if buy_reallocation_count > 0:
        summary_bits.append(f"买入回填={buy_reallocation_count}")
    cash_reserve_count = int(summary.get("traders_with_cash_reserve_observed_count") or 0)
    if cash_reserve_count > 0:
        summary_bits.append(f"现金留存={cash_reserve_count}")
    stop_loss_adding_risk_count = int(summary.get("traders_with_stop_loss_adding_risk_count") or 0)
    if stop_loss_adding_risk_count > 0:
        summary_bits.append(f"止损逆加仓={stop_loss_adding_risk_count}")
    bucket_saturation_count = int(summary.get("traders_with_bucket_saturation_suspected_count") or 0)
    if bucket_saturation_count > 0:
        summary_bits.append(f"桶位贴边={bucket_saturation_count}")
    d1_observation_contract = _build_d1_observation_contract_brief(diag)
    if isinstance(d1_observation_contract, dict):
        contract_summary = str(d1_observation_contract.get("summary_line") or "").strip()
        if contract_summary:
            summary_bits.append(contract_summary)

    rows: list[dict[str, Any]] = []
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in by_trader] + [x for x in by_trader.keys() if x not in {"stable", "trend", "opportunistic", "explorer"}]
    for trader_name in ordered:
        item = by_trader.get(trader_name) if isinstance(by_trader.get(trader_name), dict) else {}
        if not item:
            continue
        item_readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
        rows.append(
            {
                "trader": _label_trader(trader_name),
                "stage": str(item.get("stage") or ""),
                "headline": str(item_readout.get("headline") or ""),
                "note": str(item_readout.get("note") or ""),
            }
        )

    if isinstance(d1_observation_contract, dict):
        for row in (d1_observation_contract.get("rows") or []):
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
                    str((d1_observation_contract or {}).get("note") or ""),
                ]
                if str(x).strip()
            ]
        ),
        "summary_line": "；".join(summary_bits),
        "rows": rows,
    }



def _build_phase25_leading_metrics_summary(offline: dict[str, Any] | None) -> str:
    by_trader = offline.get("by_trader") if isinstance((offline or {}).get("by_trader"), dict) else {}
    best_key: tuple[float, float, str] | None = None
    best_label = ""
    best_snapshot: dict[str, Any] | None = None
    for trader_name, item in by_trader.items():
        if not isinstance(item, dict):
            continue
        if str(item.get("decision") or "").strip().lower() != "pass":
            continue
        snapshot = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
        try:
            delta = float(snapshot.get("delta_vs_equal_weight"))
        except Exception:
            delta = float("-inf")
        try:
            sharpe = float(snapshot.get("sharpe_ratio"))
        except Exception:
            sharpe = float("-inf")
        rank_key = (float(delta), float(sharpe), str(trader_name))
        if best_key is None or rank_key > best_key:
            best_key = rank_key
            best_label = _label_trader(trader_name)
            best_snapshot = snapshot

    if not best_label or not isinstance(best_snapshot, dict):
        return ""

    metric_bits: list[str] = []
    try:
        if best_snapshot.get("sharpe_ratio") is not None:
            metric_bits.append(f"sharpe={float(best_snapshot.get('sharpe_ratio')):.2f}")
    except Exception:
        pass
    try:
        if best_snapshot.get("win_rate") is not None:
            metric_bits.append(f"win_rate={float(best_snapshot.get('win_rate')) * 100.0:.1f}%")
    except Exception:
        pass
    try:
        if best_snapshot.get("profit_factor") is not None:
            metric_bits.append(f"profit_factor={float(best_snapshot.get('profit_factor')):.2f}")
    except Exception:
        pass
    if not metric_bits:
        return ""
    return f"领先指标={best_label} " + " ".join(metric_bits)


def _build_phase25_verify_readout(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    summary = diag.get("phase25_verify_summary") if isinstance(diag.get("phase25_verify_summary"), dict) else {}
    if not summary:
        return None

    readout = summary.get("business_readout") if isinstance(summary.get("business_readout"), dict) else {}
    offline = summary.get("offline_eval_verify_summary") if isinstance(summary.get("offline_eval_verify_summary"), dict) else {}
    training = summary.get("training_sufficiency_summary") if isinstance(summary.get("training_sufficiency_summary"), dict) else {}
    promotion = summary.get("promotion_verify_summary") if isinstance(summary.get("promotion_verify_summary"), dict) else {}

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
    beat_eq = int(offline.get("traders_beating_equal_weight") or 0)
    traders_total = int(offline.get("traders_total") or 0)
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

    rows: list[dict[str, Any]] = []
    by_trader = offline.get("by_trader") if isinstance(offline.get("by_trader"), dict) else {}
    ordered = [x for x in ["stable", "trend", "opportunistic", "explorer"] if x in by_trader] + [x for x in by_trader.keys() if x not in {"stable", "trend", "opportunistic", "explorer"}]
    for trader_name in ordered:
        item = by_trader.get(trader_name) if isinstance(by_trader.get(trader_name), dict) else {}
        if not item:
            continue
        item_readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
        item_snapshot = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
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

def _build_team_seat_risk_readout(diagnostics: dict[str, Any] | None) -> dict[str, Any] | None:
    d = diagnostics if isinstance(diagnostics, dict) else {}
    exposure = d.get("team_account_exposure") if isinstance(d.get("team_account_exposure"), dict) else {}
    budget = d.get("team_seat_budget") if isinstance(d.get("team_seat_budget"), dict) else {}
    if not exposure and isinstance(d.get("team_account_exposure_summary"), dict):
        exposure = dict(d.get("team_account_exposure_summary") or {})
    if not budget and isinstance(d.get("team_seat_budget_summary"), dict):
        budget = dict(d.get("team_seat_budget_summary") or {})
    if not exposure and not budget:
        return None

    same_symbol = exposure.get("same_symbol") if isinstance(exposure.get("same_symbol"), dict) else {}
    industry = exposure.get("industry_exposure") if isinstance(exposure.get("industry_exposure"), dict) else {}
    theme = exposure.get("theme_exposure") if isinstance(exposure.get("theme_exposure"), dict) else {}
    exposure_summary = exposure.get("summary") if isinstance(exposure.get("summary"), dict) else {}

    seats = budget.get("seats") if isinstance(budget.get("seats"), dict) else {}
    global_budget = budget.get("global_budget") if isinstance(budget.get("global_budget"), dict) else {}
    evidence_status_line = _build_budget_evidence_status_line(budget)

    same_symbol_count = int(
        exposure_summary.get("same_symbol_multi_seat_count")
        or same_symbol.get("multi_seat_symbol_count")
        or exposure.get("same_symbol_multi_seat_count")
        or 0
    )
    crowded_industry_count = int(
        exposure_summary.get("crowded_industry_count")
        or len(industry.get("crowded") or [])
        or exposure.get("crowded_industry_count")
        or 0
    )
    crowded_theme_count = int(
        exposure_summary.get("crowded_theme_count")
        or len(theme.get("crowded") or [])
        or exposure.get("crowded_theme_count")
        or 0
    )

    same_symbol_preview = [str(x) for x in (same_symbol.get("multi_seat_symbols") or exposure.get("same_symbol_multi_seat_preview") or [])[:5] if str(x)]
    crowded_industry_preview = [str(x) for x in (industry.get("crowded") or exposure.get("crowded_industry_preview") or [])[:5] if str(x)]
    crowded_theme_preview = [str(x) for x in (theme.get("crowded") or exposure.get("crowded_theme_preview") or [])[:5] if str(x)]

    active_seats: list[str] = []
    limited_seats: list[str] = []
    frozen_seats: list[str] = []
    top_constraints: list[dict[str, Any]] = []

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
            for reason in row.get("constraints_applied") or []:
                reason_key = str(reason or "").strip()
                if not reason_key:
                    continue
                constraint_counts[reason_key] = int(constraint_counts.get(reason_key, 0) or 0) + 1
        top_constraints = sorted(
            [
                {"reason": _label_constraint(k), "seat_count": int(v)}
                for k, v in constraint_counts.items()
            ],
            key=lambda item: (-int(item.get("seat_count") or 0), str(item.get("reason") or "")),
        )[:5]
    else:
        active_seats = [f"{_label_trader(x)}（正常）" for x in (budget.get("active_seats_preview") or [])[:5] if str(x)]
        limited_seats = [f"{_label_trader(x)}（受限）" for x in (budget.get("limited_seats_preview") or [])[:5] if str(x)]
        frozen_seats = [f"{_label_trader(x)}（冻结）" for x in (budget.get("frozen_seats_preview") or [])[:5] if str(x)]
        for row in (budget.get("top_constraints") or [])[:5]:
            if not isinstance(row, dict):
                continue
            top_constraints.append(
                {
                    "reason": _label_constraint(row.get("reason")),
                    "seat_count": int(row.get("seat_count") or 0),
                }
            )

    limited_count = int(budget.get("limited_seat_count") or len(limited_seats))
    frozen_count = int(budget.get("frozen_seat_count") or len(frozen_seats))
    active_count = int(budget.get("active_seat_count") or len(active_seats))
    seat_count = int(budget.get("seat_count") or len(seats) or (active_count + limited_count + frozen_count))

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
        "shared_symbol_count": int(global_budget.get("shared_symbol_count") or budget.get("shared_symbol_count") or 0),
        "legacy_unassigned_symbol_count": int(global_budget.get("legacy_unassigned_symbol_count") or budget.get("legacy_unassigned_symbol_count") or 0),
        "evidence_status_line": evidence_status_line,
        "exposure_status": str(exposure.get("status") or ""),
        "budget_status": str(budget.get("status") or ""),
        "raw_exposure": exposure,
        "raw_budget": budget,
    }


def _build_h2_soft_gate_ui_readout(full_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = full_plan if isinstance(full_plan, dict) else {}
    gate = (
        payload.get("held_action_same_direction_assist_gate")
        if isinstance(payload.get("held_action_same_direction_assist_gate"), dict)
        else {}
    )
    compare = (
        payload.get("held_action_same_direction_assist_apply_candidate_compare")
        if isinstance(payload.get("held_action_same_direction_assist_apply_candidate_compare"), dict)
        else {}
    )
    gate_soft = gate.get("soft_gate_readout") if isinstance(gate.get("soft_gate_readout"), dict) else {}
    compare_soft = compare.get("soft_gate_readout") if isinstance(compare.get("soft_gate_readout"), dict) else {}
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
                [str(item or "") for item in (gate_soft.get("must_not_read_as") or []) if str(item or "")]
                + [str(item or "") for item in (compare_soft.get("must_not_read_as") or []) if str(item or "")]
            )
        ),
    }


def render_plan_evidence(*, full_plan: dict[str, Any], expected_trader_types: tuple[str, ...]) -> None:
    """渲染证据字段(只读展示, 不参与交易语义生成)。

    目标：默认展示“人类可读摘要”，原始 JSON 仅在需要时展开查看，避免用户感知为“代码”。
    """
    _EXPECTED_TRADER_TYPES = expected_trader_types

    src = full_plan.get("_source") or {}
    diagnostics = full_plan.get("diagnostics") or {}
    signals = full_plan.get("signals") or []
    orders = ((full_plan.get("trading_plan") or {}).get("orders") if isinstance(full_plan.get("trading_plan"), dict) else []) or []
    trader_evidence = full_plan.get("trader_evidence") if isinstance(full_plan.get("trader_evidence"), dict) else {}

    if not isinstance(src, dict):
        src = {}
    if not isinstance(diagnostics, dict):
        diagnostics = {}
    if not isinstance(signals, list):
        signals = []

    has_any = bool(src) or bool(diagnostics) or bool(signals)
    if not has_any:
        return

    with st.expander("🔎 证据与诊断（只读事实，可回放）", expanded=False):
        def _fmt_pct(v: Any) -> str:
            try:
                x = float(v)
            except Exception:
                return "未知"
            return f"{x*100.0:.1f}%"

        h2_soft_gate = _build_h2_soft_gate_ui_readout(full_plan)
        if isinstance(h2_soft_gate, dict):
            st.markdown("**H2 同方向辅助｜赚钱软门禁读板**")
            st.caption("人话：这里是赚钱健康提醒，不是 H2 只读辅助失败；不会改订单、仓位或 held 主裁决。")
            st.write(str(h2_soft_gate.get("headline") or ""))
            rows = h2_soft_gate.get("rows") if isinstance(h2_soft_gate.get("rows"), list) else []
            if rows:
                st.table(rows)
            must_not = [str(item or "") for item in (h2_soft_gate.get("must_not_read_as") or []) if str(item or "")]
            if must_not:
                st.caption("不得误读为：" + " / ".join(must_not[:6]))

        # --- Contract validation summary (facts-only)
        cv = diagnostics.get("contract_validation")
        if not isinstance(cv, dict):
            cv = {}
        ok = bool(cv.get("ok")) if cv else None
        issues = cv.get("issues") if isinstance(cv.get("issues"), list) else []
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
            st.metric("Signals 条数", int(len(signals)))

        if issues:
            st.write("契约问题（最多展示前 5 条）：")
            for it in issues[:5]:
                st.write(f"- {it}")

        # --- Source summary
        plan_path = str(src.get("plan_path") or "").strip()
        pm = src.get("plan_metadata") if isinstance(src.get("plan_metadata"), dict) else {}
        generator_id = str(pm.get("generator_id") or "").strip()
        gate_version_id = str(pm.get("gate_version_id") or "").strip()
        workflow_id = str(pm.get("workflow_id") or "").strip()

        st.markdown("**计划来源摘要（只读事实）**")
        if plan_path:
            st.code(plan_path)
        meta_rows: list[tuple[str, str]] = []
        if generator_id:
            meta_rows.append(("生成器（generator_id）", generator_id))
        if workflow_id:
            meta_rows.append(("工作流ID（workflow_id）", workflow_id))
        if gate_version_id:
            meta_rows.append(("门禁版本（gate_version_id）", gate_version_id))
        if meta_rows:
            st.table([{"字段": k, "值": v} for k, v in meta_rows])

        # --- Signals summary (facts-only)
        if signals:
            pos = 0
            gross = 0.0
            top: list[tuple[dict[str, Any], float]] = []
            for s in signals:
                if not isinstance(s, dict):
                    continue
                row = dict(s)
                sym = str(row.get("symbol") or "").strip()
                try:
                    tp = float(row.get("target_position") or 0.0)
                except Exception:
                    tp = 0.0
                if tp > 0.0:
                    pos += 1
                    gross += float(tp)
                if sym:
                    top.append((dict(row), float(tp)))
            top.sort(key=lambda x: x[1], reverse=True)

            st.markdown("**Signals 摘要（回放 SSOT 输入）**")
            st.write(f"正仓位条数：{pos}｜目标总敞口（粗略）：{gross:.3f}")
            if top:
                st.write("Top 5（按 target_position 排序）：")
                for row, _tp in top[:5]:
                    st.write("- " + _build_signal_top_line(row))

            sell_readout = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=orders)
            if isinstance(sell_readout, dict):
                st.markdown("**今日卖出读板（人话）**")
                st.caption(_sell_readout_scope_caption())
                summary_line = str(sell_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.write(summary_line)
                sell_rows = sell_readout.get("rows") if isinstance(sell_readout.get("rows"), list) else []
                if sell_rows:
                    st.table(sell_rows)

            reduce_readout = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=orders)
            if isinstance(reduce_readout, dict):
                st.markdown("**今日减仓读板（人话）**")
                st.caption(_sell_readout_scope_caption())
                summary_line = str(reduce_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.write(summary_line)
                reduce_rows = reduce_readout.get("rows") if isinstance(reduce_readout.get("rows"), list) else []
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
            st.markdown("**结构意图 / Structure Intent（research-only）**")
            render_structure_intent_summary(
                structure_intent,
                source_label="structure_intent_summary",
                source_path_key="source_path",
            )
            st.caption(
                f"research_only={bool(structure_intent.get('research_only', True))}；"
                f"formal_use_allowed={bool(structure_intent.get('formal_use_allowed', False))}；"
                f"SSOT={str(structure_intent.get('source_path') or 'runtime_data/trading_plan_brief_last.json')}"
            )

        # --- Exposure / cash utilization summary (facts-only, human readable)
        gl = diagnostics.get("generation_limits")
        if isinstance(gl, dict) and gl:
            st.markdown("**资金利用率与仓位上限（facts-only）**")
            st.caption("解释：这里展示的是“本次计划生成使用的有效上限/参数”，不直接等同于最终会下单多少。")

            gl_status = str(gl.get("status") or "").strip().lower()
            gl_reason = str(gl.get("reason") or "").strip()
            derived = gl.get("derived") if isinstance(gl.get("derived"), dict) else {}

            if gl_status != "success":
                msg = f"generation_limits 状态：{gl_status or 'unknown'}"
                if gl_reason:
                    msg += f"（{gl_reason}）"
                st.info(msg)
            else:
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("有效目标总仓位上限", _fmt_pct(derived.get("target_gross_exposure_effective")))
                with c2:
                    st.metric("目标现金比例", _fmt_pct(derived.get("target_cash_ratio")))
                with c3:
                    st.metric(
                        "单 Trader 最大订单数(有效)",
                        int(derived.get("max_orders_per_trader_effective") or 0),
                    )

                pv = str(derived.get("policy_version") or "").strip()
                risk = str(derived.get("risk_level") or "").strip()
                market_regime = derived.get("market_regime_position") if isinstance(derived.get("market_regime_position"), dict) else {}
                bucket_4_state = str(market_regime.get("bucket_4_state") or "").strip() or "unknown"
                if pv or risk:
                    st.write(
                        f"- policy_version: `{pv or 'unknown'}`；"
                        f"market_regime_4state: `{bucket_4_state}`；"
                        f"legacy_risk_level: `{risk or 'unknown'}`"
                    )

        pb = diagnostics.get("position_budget")
        if isinstance(pb, dict) and pb:
            # "position_budget" is generated by the position redistributor in plan generation.
            status = str(pb.get("status") or "").strip().lower()
            if status == "success":
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("目标总仓位(预算)", _fmt_pct(pb.get("target_exposure")))
                with c2:
                    st.metric("预算分配后总仓位", _fmt_pct(pb.get("total_exposure_after")))
                with c3:
                    st.metric("未分配预算", _fmt_pct(pb.get("remaining_unallocated")))

        # --- Phase 0: PositionSizer / RebalanceScheduler (facts-only, human readable)
        de = diagnostics.get("degradation_events")
        if isinstance(de, list) and de:
            st.markdown("**降级事件（重要提示）**")
            st.caption("人话：系统本来“请求启用”的能力如果没生效，必须在这里留痕，避免你不知情。")
            for it in de[:10]:
                st.write(f"- {it}")

        ps = diagnostics.get("position_sizing")
        if isinstance(ps, dict) and ps:
            st.markdown("**仓位上限（PositionSizer）**")
            st.caption("人话：最终目标仓位会先过“上限/风险 cap”，避免单票过度集中；shadow 模式仅展示不影响订单。")
            st.write(
                f"- mode: `{ps.get('mode_effective')}`（requested={ps.get('mode_requested')}）"
                f"｜apply: `{ps.get('apply_mode_effective')}`（requested={ps.get('apply_mode_requested')}）"
                f"｜status: `{ps.get('status')}`｜reason: `{ps.get('reason')}`"
            )
            market_regime_rows = _build_market_regime_position_overlay_rows(ps)
            if market_regime_rows:
                st.markdown("**市场仓位状态（facts-only）**")
                st.caption("人话：当前只使用指数价格事实解释单票上限；不读取低置信 MarketEnv，不新增选股条件。")
                st.table(market_regime_rows)
            per = ps.get("per_symbol") if isinstance(ps.get("per_symbol"), dict) else {}
            if per:
                rows: list[dict[str, Any]] = []
                for sym, row in per.items():
                    if not isinstance(row, dict):
                        continue
                    rows.append(
                        {
                            "symbol": str(sym),
                            "base": row.get("base_target_position"),
                            "cap": row.get("kelly_cap"),
                            "final": row.get("final_target_position"),
                            "vol": row.get("volatility_annualized"),
                            "reasons": ",".join([str(x) for x in (row.get("reasons") or []) if str(x)])[:60],
                        }
                    )
                # Top display: capped ones first, then by base weight desc.
                rows.sort(
                    key=lambda r: (
                        0 if (r.get("base") != r.get("final")) else 1,
                        -float(r.get("base") or 0.0),
                    )
                )
                st.table(rows[:10])

        rs = diagnostics.get("rebalance_scheduler")
        if isinstance(rs, dict) and rs:
            st.markdown("**分批执行（RebalanceScheduler）**")
            st.caption("人话：今天先推进一部分到目标仓位，减少换手/手续费冲击；shadow 模式仅展示不影响订单。")
            st.write(
                f"- mode: `{rs.get('mode_effective')}`（requested={rs.get('mode_requested')}）"
                f"｜apply: `{rs.get('apply_mode_effective')}`（requested={rs.get('apply_mode_requested')}）"
                f"｜status: `{rs.get('status')}`｜reason: `{rs.get('reason')}`"
            )
            constraints = rs.get("constraints") if isinstance(rs.get("constraints"), dict) else {}
            if constraints:
                try:
                    st.write(f"- max_trade_fraction_per_day: `{constraints.get('max_trade_fraction_per_day')}`")
                except Exception:
                    pass
            per = rs.get("per_symbol") if isinstance(rs.get("per_symbol"), dict) else {}
            if per:
                rows: list[dict[str, Any]] = []
                for sym, row in per.items():
                    if not isinstance(row, dict):
                        continue
                    rows.append(
                        {
                            "symbol": str(sym),
                            "cur": row.get("current_position"),
                            "final": row.get("final_target_position"),
                            "urgency": row.get("urgency"),
                            "sched_today": row.get("scheduled_target_today"),
                            "delta_today": row.get("scheduled_delta_today"),
                            "blocked": ",".join([str(x) for x in (row.get("blocked_reasons") or []) if str(x)])[:60],
                        }
                    )
                rows.sort(key=lambda r: abs(float(r.get("delta_today") or 0.0)), reverse=True)
                st.table(rows[:10])

        ep = diagnostics.get("exit_policy")
        if isinstance(ep, dict) and ep:
            st.markdown("**卖出/减仓证据（ExitPolicy，Phase 1 - 诊断版）**")
            st.caption(
                "人话：先把“建议卖不卖”的数字化证据落盘（shadow=只观察不影响订单；enforce=会影响最终目标仓位）。"
                "证据不足时必须 fail-closed（不瞎卖），并在这里写明原因。"
            )
            st.caption(
                "规则（当前高性价比版本，便于解释）："
                "样本足够时，若 p10<=-3% 则建议 exit；否则若 mean<=0 则建议 reduce(减半)；否则 keep。"
                "若该 bucket 样本太少，则默认 keep（避免被噪声骗去频繁卖）。"
            )
            st.write(
                f"- apply: `{ep.get('apply_mode_effective')}`（requested={ep.get('apply_mode_requested')}）"
                f"｜status: `{ep.get('status')}`｜reason: `{ep.get('reason')}`"
            )
            st.write(
                f"- horizon_days: `{ep.get('horizon_days')}`"
                f"｜cal.window: `{ep.get('calibration_window_start')}` → `{ep.get('calibration_window_end')}`"
                f"｜cal.ready: `{ep.get('ready_for_governed_enforce')}`"
                f"｜cal.n_windows: `{ep.get('calibration_n_windows')}`"
                f"｜cal.n_samples_total: `{ep.get('calibration_n_samples_total')}`"
            )
            rd = ep.get("reason_details") if isinstance(ep.get("reason_details"), dict) else {}
            if rd:
                # Keep it readable: show a compact numeric summary, raw JSON remains in the plan file.
                st.write(
                    "- reason_details(数字化): "
                    + ", ".join(
                        [
                            f"cal_ready={rd.get('calibration_ready_for_governed_enforce')}",
                            f"age_days={rd.get('calibration_age_days')}",
                            f"n_windows={rd.get('calibration_n_windows')}",
                            f"n_samples={rd.get('calibration_n_samples_total')}",
                            f"horizon_overall_n={rd.get('horizon_overall_n_samples')}",
                            f"min_bucket_n={rd.get('min_samples_per_bucket')}",
                        ]
                    )
                )
            if ep.get("ack_required") or ep.get("ack_item_id"):
                st.write(
                    f"- ack_required: `{ep.get('ack_required')}`"
                    f"｜pending_ack: `{ep.get('pending_ack')}`"
                    f"｜ack_item_id: `{ep.get('ack_item_id')}`"
                )
            sbh = ep.get("calibration_samples_by_horizon")
            if isinstance(sbh, dict) and sbh:
                try:
                    items = sorted([(int(k), int(v or 0)) for k, v in sbh.items()], key=lambda x: x[0])
                    st.write("- cal.samples_by_horizon: " + ", ".join([f"{k}d={v}" for k, v in items]))
                except Exception:
                    pass

            summ = ep.get("summary") if isinstance(ep.get("summary"), dict) else {}
            if summ:
                ac = summ.get("action_counts") if isinstance(summ.get("action_counts"), dict) else {}
                ex = summ.get("examples") if isinstance(summ.get("examples"), dict) else {}
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.metric("keep/reduce/exit", f"{int(ac.get('keep', 0) or 0)}/{int(ac.get('reduce', 0) or 0)}/{int(ac.get('exit', 0) or 0)}")
                with c2:
                    st.metric("skipped(无分数/无桶)", int(ac.get("skipped", 0) or 0))
                with c3:
                    st.metric("本次真实变更票数", int(summ.get("changed_symbols_count", 0) or 0))
                if ex:
                    # Keep it readable; avoid huge symbol dumps.
                    st.write(
                        "- 示例(最多各 5 只)："
                        + "｜".join(
                            [
                                f"exit={','.join([str(x) for x in (ex.get('exit') or []) if str(x)])}",
                                f"reduce={','.join([str(x) for x in (ex.get('reduce') or []) if str(x)])}",
                                f"keep={','.join([str(x) for x in (ex.get('keep') or []) if str(x)])}",
                            ]
                        )
                    )

            per = ep.get("per_symbol") if isinstance(ep.get("per_symbol"), dict) else {}
            if per:
                rows: list[dict[str, Any]] = []
                for sym, row in per.items():
                    if not isinstance(row, dict):
                        continue
                    rows.append(
                        {
                            "symbol": str(sym),
                            "score": row.get("score"),
                            "bucket": row.get("bucket_id"),
                            "n": row.get("n_samples_bucket"),
                            "mean": row.get("expected_net_return_mean"),
                            "p10": row.get("expected_net_return_p10"),
                            "p90": row.get("expected_net_return_p90"),
                            "action": row.get("action_recommendation"),
                            "tp_before": row.get("target_position_before"),
                            "tp_after": row.get("target_position_after"),
                            "status": row.get("status"),
                        }
                    )
                # Show most "risky-looking" first: lowest mean, then by sample count.
                def _key(r: dict[str, Any]) -> tuple[float, int]:
                    try:
                        m = float(r.get("mean")) if r.get("mean") is not None else 9.0
                    except Exception:
                        m = 9.0
                    try:
                        n = int(r.get("n") or 0)
                    except Exception:
                        n = 0
                    act = str(r.get("action") or "")
                    # Prefer to surface exit/reduce first (most impactful), then by low mean.
                    act_rank = 0 if act == "exit" else 1 if act == "reduce" else 2 if act == "keep" else 3
                    return (act_rank, m, -n)

                rows.sort(key=_key)
                st.table(rows[:10])

        # --- Team seat / exposure overview (facts-only, human readable)
        team_readout = _build_team_seat_risk_readout(diagnostics)
        if isinstance(team_readout, dict) and team_readout:
            st.markdown("**团队协作与仓位风险（人话）**")
            st.caption("这块回答三个问题：今天是不是太拥挤、哪些席位受限制、主要限制来自哪里。")

            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("同票拥挤", int(team_readout.get("same_symbol_count") or 0))
            with c2:
                st.metric("拥挤行业", int(team_readout.get("crowded_industry_count") or 0))
            with c3:
                st.metric("拥挤主题", int(team_readout.get("crowded_theme_count") or 0))
            with c4:
                st.metric(
                    "受限/冻结席位",
                    int(team_readout.get("limited_count") or 0) + int(team_readout.get("frozen_count") or 0),
                )

            if int(team_readout.get("same_symbol_count") or 0) > 0 or int(team_readout.get("limited_count") or 0) > 0 or int(team_readout.get("frozen_count") or 0) > 0:
                st.warning("今天团队层已经看到一定拥挤或席位限制；这不代表不能交易，但说明总账户要更注意分散和节奏。")
            else:
                st.success("今天团队层没有看到明显的总账户拥挤或席位冻结信号。")

            if team_readout.get("same_symbol_preview"):
                st.write("- 同票拥挤预览：" + "、".join([str(x) for x in team_readout.get("same_symbol_preview") or []]))
            if team_readout.get("crowded_industry_preview"):
                st.write("- 拥挤行业预览：" + "、".join([str(x) for x in team_readout.get("crowded_industry_preview") or []]))
            if team_readout.get("crowded_theme_preview"):
                st.write("- 拥挤主题预览：" + "、".join([str(x) for x in team_readout.get("crowded_theme_preview") or []]))
            limited_preview = [str(x) for x in (team_readout.get("limited_preview") or [])[:3]]
            frozen_preview = [str(x) for x in (team_readout.get("frozen_preview") or [])[:3]]
            if limited_preview or frozen_preview:
                st.write("- 受影响席位：" + "、".join(limited_preview + frozen_preview))
            top_constraints = team_readout.get("top_constraints") if isinstance(team_readout.get("top_constraints"), list) else []
            if top_constraints:
                st.write(
                    "- 主要限制原因：" + "；".join([
                        f"{str(x.get('reason') or '未知')}（{int(x.get('seat_count') or 0)}席位）"
                        for x in top_constraints[:3]
                        if isinstance(x, dict)
                    ])
                )
            evidence_status_line = str(team_readout.get("evidence_status_line") or "").strip()
            if evidence_status_line:
                st.caption("证据来源：" + evidence_status_line)
            if int(team_readout.get("legacy_unassigned_symbol_count") or 0) > 0:
                st.info(
                    f"仍有 {int(team_readout.get('legacy_unassigned_symbol_count') or 0)} 只历史持仓还没有稳定归属到具体席位；"
                    "这会影响团队归因判断，当前应把它看成过渡期事实。"
                )

            with st.expander("查看团队席位管理原始证据（只读）", expanded=False):
                if isinstance(team_readout.get("raw_exposure"), dict) and team_readout.get("raw_exposure"):
                    st.markdown("**team_account_exposure**")
                    st.json(team_readout.get("raw_exposure"))
                if isinstance(team_readout.get("raw_budget"), dict) and team_readout.get("raw_budget"):
                    st.markdown("**team_seat_budget**")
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
            artifacts = aw.get("artifacts") if isinstance(aw.get("artifacts"), dict) else {}
            carry = aw.get("carry_forward") if isinstance(aw.get("carry_forward"), dict) else {}

            # Prefer explicit timestamps from artifacts/carry-forward payload (facts-only).
            generated_at = str(artifacts.get("generated_at") or "").strip()
            if not generated_at:
                generated_at = str(carry.get("last_generated_at") or "").strip()

            summary_rows: list[dict[str, Any]] = []
            if mode:
                summary_rows.append({"字段": "mode", "值": mode})
            if reason:
                summary_rows.append({"字段": "reason", "值": reason})
            if window_end:
                summary_rows.append({"字段": "window_end", "值": window_end})
            if generated_at:
                summary_rows.append({"字段": "generated_at", "值": generated_at})
            if gap is not None:
                summary_rows.append({"字段": "staleness_trading_days", "值": str(gap)})
            if report_path:
                summary_rows.append({"字段": "report_path", "值": report_path})
            if summary_rows:
                st.table(summary_rows)

            weights = aw.get("weights") if isinstance(aw.get("weights"), dict) else {}
            if weights:
                # Keep stable order for the known trader types; append unknowns if any.
                ordered = [t for t in _EXPECTED_TRADER_TYPES if t in weights]
                for k in sorted(weights.keys()):
                    if k not in ordered:
                        ordered.append(k)
                st.table(
                    [
                        {"trader": t, "weight": float(weights.get(t) or 0.0)}
                        for t in ordered
                    ]
                )

        tc = diagnostics.get("team_contributions")
        if isinstance(tc, dict) and tc:
            st.markdown("**Trader 观点贡献（只解释来源，不等于最终预算）**")
            rows = tc.get("by_trader") if isinstance(tc.get("by_trader"), list) else []
            if rows:
                st.table(
                    [
                        {
                            "trader": str(r.get("trader") or ""),
                            "weight_used": float(r.get("weight_used") or 0.0),
                            "contribution_pct": _fmt_pct(r.get("contribution_pct")),
                            "symbol_count": int(r.get("symbol_count") or 0),
                        }
                        for r in rows
                        if isinstance(r, dict)
                    ]
                )

        trader_feedback_rows = _build_trader_team_seat_feedback_rows(diagnostics)
        if trader_feedback_rows:
            st.markdown("**Trader 今日席位反馈（只读，不等于最终自动调仓）**")
            st.table(
                [
                    {
                        "trader": str(r.get("trader") or ""),
                        "今日状态": str(r.get("status") or ""),
                        "限制原因": str(r.get("constraints") or ""),
                        "可动现金": str(r.get("deployable_cash") or ""),
                        "持仓数": int(r.get("positions") or 0),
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
            (full_plan.get("plan_metadata") or {}).get("trader_type")
            or (src.get("plan_metadata") or {}).get("trader_type")
            or ""
        ).strip()
        trader_diag = diagnostics.get("trader") if isinstance(diagnostics.get("trader"), dict) else {}
        seat_state_action_readout = _build_single_trader_seat_state_action_readout(
            current_trader_type,
            trader_diag.get("seat_state_action_summary") if isinstance(trader_diag.get("seat_state_action_summary"), dict) else None,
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
            held_reasoning_rows = seat_state_action_readout.get("held_reasoning_rows") if isinstance(seat_state_action_readout.get("held_reasoning_rows"), list) else []
            if held_reasoning_rows:
                st.caption("结构化 held 证据（人话表格）：")
                st.table(held_reasoning_rows)

        seat_state_readout = _build_seat_state_snapshot_readout(trader_evidence)
        if isinstance(seat_state_readout, dict) and (seat_state_readout.get("rows") or []):
            st.markdown("**团队批准后席位状态摘要（只读，不等于 trader 已真正消费）**")
            st.table(
                [
                    {
                        "trader": str(r.get("trader") or ""),
                        "今日状态": str(r.get("status") or ""),
                        "今日可批新增": str(r.get("approved_buying_power") or ""),
                        "可动现金": str(r.get("deployable_cash") or ""),
                        "已占用资本": str(r.get("committed_capital") or ""),
                        "持仓摘要": str(r.get("positions") or ""),
                        "限制原因": str(r.get("constraints") or ""),
                    }
                    for r in (seat_state_readout.get("rows") or [])
                    if isinstance(r, dict)
                ]
            )
            summary_line = str(seat_state_readout.get("summary_line") or "").strip()
            if summary_line:
                st.caption("快照口径：" + summary_line)


        phase25_readout = _build_phase25_verify_readout(diagnostics)
        if isinstance(phase25_readout, dict) and phase25_readout:
            st.markdown("**学习/赚钱验收摘要（人话）**")
            st.write(str(phase25_readout.get("headline") or ""))
            summary_line = str(phase25_readout.get("summary_line") or "").strip()
            if summary_line:
                st.caption("验收摘要：" + summary_line)
            claim_boundary = str(phase25_readout.get("claim_boundary") or "").strip()
            if claim_boundary:
                st.caption("当前边界：" + claim_boundary)
            rows = phase25_readout.get("rows") if isinstance(phase25_readout.get("rows"), list) else []
            if rows:
                st.table(
                    [
                        {
                            "trader": str(r.get("trader") or ""),
                            "赚钱验证": str(r.get("headline") or ""),
                            "补充说明": str(r.get("note") or ""),
                        }
                        for r in rows
                        if isinstance(r, dict)
                    ]
                )
            next_focus = str(phase25_readout.get("next_focus") or "").strip()
            if next_focus:
                st.caption("下一步：" + next_focus)
        sh = diagnostics.get("signal_homogeneity")
        if isinstance(sh, dict) and sh:
            st.markdown("**同质化指标（越高越像“大家都在做同一件事”）**")
            avg_j = sh.get("avg_pairwise_jaccard")
            max_pair = sh.get("max_pairwise_jaccard") if isinstance(sh.get("max_pairwise_jaccard"), dict) else {}
            cs = sh.get("consensus_count_stats") if isinstance(sh.get("consensus_count_stats"), dict) else {}

            c1, c2, c3 = st.columns(3)
            with c1:
                st.metric("平均重合度(Jaccard)", f"{float(avg_j):.3f}" if avg_j is not None else "未知")
            with c2:
                if max_pair and max_pair.get("jaccard") is not None:
                    st.metric("最大重合度", f"{float(max_pair.get('jaccard') or 0.0):.3f}")
                else:
                    st.metric("最大重合度", "未知")
            with c3:
                st.metric(
                    "平均共识(trader数)",
                    f"{float(cs.get('avg')):.2f}" if cs.get("avg") is not None else "未知",
                )
            if max_pair and max_pair.get("a") and max_pair.get("b"):
                st.write(f"最大重合对：{max_pair.get('a')} vs {max_pair.get('b')}")

            pairs = sh.get("pairwise_jaccard") if isinstance(sh.get("pairwise_jaccard"), list) else []
            if pairs:
                st.table(
                    [
                        {
                            "a": str(p.get("a") or ""),
                            "b": str(p.get("b") or ""),
                            "intersection": int(p.get("intersection") or 0),
                            "union": int(p.get("union") or 0),
                            "jaccard": f"{float(p.get('jaccard')):.3f}" if p.get("jaccard") is not None else "未知",
                        }
                        for p in pairs
                        if isinstance(p, dict)
                    ]
                )

        # --- Diagnostics highlights (facts-only)
        st.markdown("**Diagnostics 摘要（只读事实，不改变交易行为）**")
        highlights: list[tuple[str, Any]] = []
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
                "generation_limits": "生成上限（目标仓位/订单数/现金比例）",
                "missing_inputs": "缺失输入",
                "arbitration_weights": "仲裁权重（离线评估证据）",
                "executable_orders": "可执行订单转换（缺价/成本/资金利用率）",
                "team_contributions": "贡献占比（按今日入选标的）",
                "signal_homogeneity": "同质化（重合度/共识）",
                "position_budget": "仓位预算分配（是否有大量闲置）",
                "position_sizing_preview": "仓位/波动率证据预览",
                "data_freshness": "本地数据新鲜度/覆盖证据",
                "market_env": "市场环境证据",
                "market_env_trader_suggestion": "市场环境对 trader 建议",
                "fallback_mode": "回退模式",
                "evolution_monitor": "进化监控（monitoring-only）",
            }
            rows: list[dict[str, Any]] = []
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
                        summ = v.get("summary") if isinstance(v.get("summary"), dict) else {}
                        if isinstance(summ, dict):
                            rc = str(summ.get("reason_code") or "")
                            rc_human = _humanize_executable_orders_reason(rc)
                            if rc_human:
                                extra_bits.append(f"执行口径={rc_human}")
                            br = summ.get("buy_value_ratio_of_decision_value")
                            tr = summ.get("gross_turnover_ratio_of_decision_value")
                            try:
                                if br is not None:
                                    extra_bits.append(f"buy_ratio={float(br):.2%}")
                            except Exception:
                                pass
                            try:
                                if tr is not None:
                                    extra_bits.append(f"turnover_ratio={float(tr):.2%}")
                            except Exception:
                                pass

                    brief = ", ".join([x for x in [status, reason] if x] + extra_bits) or "（无摘要字段）"
                    rows.append({"模块": label, "摘要": brief, "数量": count})
                else:
                    rows.append({"模块": label, "摘要": str(v), "数量": None})
            st.table(rows)
        else:
            st.write("（无额外诊断字段）")

        # Optional: show structured details with larger fonts (avoid tiny caption noise).
        if diagnostics:
            with st.expander("查看 Diagnostics 详情（按模块）", expanded=False):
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
                with st.expander("原始：Signals", expanded=False):
                    st.json(signals)
            if diagnostics:
                with st.expander("原始：Diagnostics", expanded=False):
                    st.json(diagnostics)

