"""
文件路径：zui/services/rl_research_data_service.py
文件名：rl_research_data_service.py
文件职责：
- 为 `RL研究专项` 页面提供只读研究链视图模型；
- 显式白名单读取 research/shadow/system-review 产物；
- 明确排除 formal-only 来源，避免研究页混入正式生产口径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RUNTIME_ROOT = Path("runtime_data")

_WHITELIST_SOURCES: tuple[dict[str, str], ...] = (
    {
        "key": "review_case_pack",
        "label": "review_case_pack",
        "path": "runtime_data/review/review_case_pack_last.json",
        "history": "runtime_data/review/review_case_pack_history",
        "owner": "zservices/preflight/review_case_pack_service.py",
        "boundary": "research_only",
        "main_metric_allowed": "yes",
        "purpose": "研究链总案卷；提供 S3 影子、Step C 下一步候选、RL 输入边界摘要。",
    },
    {
        "key": "step_c_selection_scores_raw",
        "label": "selection_scores_raw system review",
        "path": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json",
        "history": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_history",
        "owner": "runtime_data/tmp/system_review producer",
        "boundary": "shadow/system_review",
        "main_metric_allowed": "yes",
        "purpose": "Step C 原始分数零行为复核摘要。",
    },
    {
        "key": "step_c_effective_scores",
        "label": "effective_scores system review",
        "path": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
        "history": "runtime_data/tmp/rl_step_c_effective_scores_system_review_history",
        "owner": "runtime_data/tmp/system_review producer",
        "boundary": "shadow/system_review",
        "main_metric_allowed": "yes",
        "purpose": "Step C 有效分数 bounded transfer 复核摘要。",
    },
    {
        "key": "step_c_ranked_symbols",
        "label": "ranked_symbols system review",
        "path": "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json",
        "history": "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_history",
        "owner": "runtime_data/tmp/system_review producer",
        "boundary": "shadow/system_review",
        "main_metric_allowed": "yes",
        "purpose": "Step C 候选顺序只读阻断复核摘要。",
    },
    {
        "key": "held_action_same_direction_assist_apply_candidate_compare",
        "label": "same_direction_assist apply_candidate compare",
        "path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
        "history": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history",
        "owner": "zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py",
        "boundary": "offline_compare",
        "main_metric_allowed": "yes",
        "purpose": "H2 同方向辅助 apply_candidate 只读对照；用于研究页展示对照事实，不代表正式持仓主裁决。",
    },
    {
        "key": "distribution_phase5_gate_review",
        "label": "distribution Phase 5 gate review",
        "path": "runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json",
        "history": "runtime_data/research/distribution_phase5/distribution_phase5_gate_review_history",
        "owner": "zservices/preflight/distribution_phase5_gate_review_service.py",
        "boundary": "research_only",
        "main_metric_allowed": "yes",
        "purpose": "出货风险 T/S/R/D 四轨的最小分轨门槛读板；只回答当前研究信号，不代表正式放行。",
    },
    {
        "key": "distribution_t_track_formal_pre_review",
        "label": "distribution T-track formal pre-review",
        "path": "runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json",
        "history": "runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_history",
        "owner": "zservices/preflight/distribution_t_track_formal_pre_review_service.py",
        "boundary": "research_only/pre_review",
        "main_metric_allowed": "yes",
        "purpose": "T轨手动入口预检卡；09:00 自动正式修订已在生产链固定运行，本卡只回答页面手动补跑入口是否具备进入 formal_candidate 的条件，不等于人工可以绕过护栏直接切正式。",
    },
    {
        "key": "distribution_r_track_isolated_ablation_pre_review",
        "label": "distribution R-track isolated ablation pre-review",
        "path": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_ablation_pre_review_last.json",
        "history": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_ablation_pre_review_history",
        "owner": "zservices/preflight/distribution_r_track_isolated_ablation_pre_review_service.py",
        "boundary": "research_only/pre_review",
        "main_metric_allowed": "yes",
        "purpose": "R轨隔离 ablation 前置复核读板；只回答当前是否已具备进入 isolated/no-write ablation 设计的条件，不代表正式 RL 接线。",
    },
    {
        "key": "distribution_r_track_no_write_ablation_readout",
        "label": "distribution R-track no-write ablation readout",
        "path": "runtime_data/research/distribution_r_track/distribution_r_track_no_write_ablation_readout_last.json",
        "history": "runtime_data/research/distribution_r_track/distribution_r_track_no_write_ablation_readout_history",
        "owner": "zservices/preflight/distribution_r_track_no_write_ablation_readout_service.py",
        "boundary": "research_only/no_write_ablation",
        "main_metric_allowed": "yes",
        "purpose": "R轨推荐特征包的 no-write 代理消融读板；只判断是否值得进入隔离训练实验，不代表正式 ablation 结果。",
    },
    {
        "key": "distribution_r_track_isolated_training_spec_review",
        "label": "distribution R-track isolated training spec review",
        "path": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_spec_review_last.json",
        "history": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_spec_review_history",
        "owner": "zservices/preflight/distribution_r_track_isolated_training_spec_review_service.py",
        "boundary": "research_only/spec_review",
        "main_metric_allowed": "yes",
        "purpose": "R轨隔离训练实验规格读板；只定义候选 observation 草案、隔离路径、验证口径和回退边界，不代表训练已启动。",
    },
    {
        "key": "distribution_r_track_isolated_training_result_readout",
        "label": "distribution R-track isolated training result readout",
        "path": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json",
        "history": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_history",
        "owner": "zservices/preflight/distribution_r_track_isolated_training_result_readout_service.py",
        "boundary": "research_only/isolated_training_result_readout",
        "main_metric_allowed": "yes",
        "purpose": "R轨首轮隔离训练结果读板；只回答结果是否齐、隔离边界是否仍成立、当前是否值得进入人工结果复核或扩圈讨论，不代表正式 RL promote/cutover。",
    },
    {
        "key": "distribution_r_track_baseline_compare_readout",
        "label": "distribution R-track baseline compare readout",
        "path": "runtime_data/research/distribution_r_track/distribution_r_track_baseline_compare_readout_last.json",
        "history": "runtime_data/research/distribution_r_track/distribution_r_track_baseline_compare_readout_history",
        "owner": "zservices/preflight/distribution_r_track_baseline_compare_readout_service.py",
        "boundary": "research_only/baseline_compare",
        "main_metric_allowed": "yes",
        "purpose": "R轨 baseline vs candidate 同窗对比读板；只回答开/不开 R 的同窗差异，不代表正式 promote。",
    },
    {
        "key": "distribution_d_track_formal_pre_review",
        "label": "distribution D-track formal pre-review",
        "path": "runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_last.json",
        "history": "runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_history",
        "owner": "zservices/preflight/distribution_d_track_formal_pre_review_service.py",
        "boundary": "research_only/pre_review",
        "main_metric_allowed": "yes",
        "purpose": "D轨人工解释复核边界读板；只回答当前 D轨 解释层证据是否已具备进入人工正式复核的条件，不代表正式 held/exit 已接线。",
    },
)

_FORMAL_ONLY_EXCLUSIONS: tuple[dict[str, str], ...] = (
    {
        "source": "runtime_data/trading_plan_offline_eval_last.json",
        "reason": "这是正式赚钱证据，不允许在研究页冒充研究主指标。",
    },
    {
        "source": "runtime_data/promotion_evidence_last.json",
        "reason": "这是正式晋级证据，不允许在研究页混成正式结论。",
    },
    {
        "source": "reports/trader_plans/YYYY-MM-DD/trading_plan_default.json",
        "reason": "这是正式计划主产物，不允许作为 RL 研究页主展示来源。",
    },
)


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        payload = json.loads(raw)
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _yes_no(value: object) -> str:
    return "是" if bool(value) else "否"


def _yes_no_unknown(value: object) -> str:
    if value is None:
        return "-"
    return "是" if bool(value) else "否"


def _number_text(value: object) -> str:
    if value is None or value == "":
        return "-"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _status_text(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return "missing"
    return str(payload.get("status") or payload.get("system_review_status") or "ok")


def _build_whitelist_rows(payloads: dict[str, dict[str, Any] | None]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in _WHITELIST_SOURCES:
        source_path = Path(str(item["path"]))
        payload = payloads.get(str(item["key"]))
        rows.append(
            {
                "来源": str(item["label"]),
                "路径": str(item["path"]),
                "History": str(item.get("history") or "-"),
                "Owner": str(item.get("owner") or "-"),
                "状态": _status_text(payload),
                "边界": str(item["boundary"]),
                "主指标区": "是" if str(item.get("main_metric_allowed") or "") == "yes" else "否",
                "存在": _yes_no(source_path.exists()),
                "用途": str(item["purpose"]),
            }
        )
    return rows


def _build_step_c_review_rows(payloads: dict[str, dict[str, Any] | None]) -> list[dict[str, str]]:
    mapping = (
        ("step_c_selection_scores_raw", "selection_scores_raw"),
        ("step_c_effective_scores", "effective_scores"),
        ("step_c_ranked_symbols", "ranked_symbols"),
    )
    rows: list[dict[str, str]] = []
    for key, label in mapping:
        payload = _safe_dict(payloads.get(key))
        local_shadow = _safe_dict(payload.get("local_shadow"))
        rows.append(
            {
                "字段": label,
                "系统状态": str(payload.get("system_review_status") or payload.get("status") or "missing"),
                "apply_path": str(payload.get("apply_path") or "-"),
                "路径状态": str(payload.get("apply_path_status") or "-"),
                "ready_for_formal_deletion": _yes_no(payload.get("ready_for_formal_deletion")),
                "局部shadow摘要": str(local_shadow.get("summary_line") or "-"),
                "边界说明": str(payload.get("path_human_read") or "-"),
            }
        )
    return rows


def _join_text_list(values: object) -> str:
    items = [str(item).strip() for item in _safe_list(values) if str(item).strip()]
    return "、".join(items) if items else "-"


def _build_offline_compare_cards(payloads: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("held_action_same_direction_assist_apply_candidate_compare"))
    if not payload:
        return []

    compare = _safe_dict(payload.get("candidate_compare"))
    boundaries = _safe_dict(payload.get("consumer_boundaries"))
    artifacts = _safe_dict(payload.get("artifacts"))
    gate_snapshot = _safe_dict(payload.get("gate_snapshot"))

    return [
        {
            "label": "same_direction_assist apply_candidate compare",
            "status": str(payload.get("system_review_status") or payload.get("status") or "missing"),
            "headline": str(payload.get("headline") or ""),
            "scope": str(compare.get("compare_scope") or "-"),
            "formal_apply_candidate_allowed": bool(payload.get("formal_apply_candidate_allowed")),
            "structural_contract_ok": bool(compare.get("structural_contract_ok")),
            "mainline_semantics_ok": bool(compare.get("mainline_semantics_ok")),
            "attribution_explained": bool(compare.get("attribution_explained")),
            "new_execution_failures": bool(compare.get("new_execution_failures")),
            "new_drawdown_regression": bool(compare.get("new_drawdown_regression")),
            "new_turnover_cost_regression": bool(compare.get("new_turnover_cost_regression")),
            "warning_flags": _join_text_list(compare.get("warning_flags")),
            "dominant_loss_layers": _join_text_list(compare.get("new_dominant_loss_layers")),
            "allowed_consumers": _join_text_list(boundaries.get("allowed")),
            "forbidden_consumers": _join_text_list(boundaries.get("forbidden")),
            "current_stage": str(gate_snapshot.get("current_stage") or "-"),
            "next_stage": str(gate_snapshot.get("next_stage") or "-"),
            "source_path": str(artifacts.get("last_path") or ""),
        }
    ]


def _build_distribution_phase5_cards(payloads: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_phase5_gate_review"))
    if not payload:
        return []
    reviews = payload.get("track_reviews") if isinstance(payload.get("track_reviews"), dict) else {}
    cards: list[dict[str, Any]] = []
    for track_id in ("t_track", "s_track", "r_track", "d_track"):
        review = reviews.get(track_id) if isinstance(reviews.get(track_id), dict) else {}
        metrics = review.get("key_metrics") if isinstance(review.get("key_metrics"), dict) else {}
        cards.append(
            {
                "track_id": track_id,
                "status": str(review.get("status") or "missing"),
                "promotion_view": str(review.get("promotion_view") or "insufficient_evidence"),
                "summary_line": str(review.get("summary_line") or ""),
                "source_path": str(review.get("source_path") or ""),
                "metrics_text": _join_text_list([f"{k}={v}" for k, v in metrics.items()]),
            }
        )
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "summary_line": str(summary.get("summary_line") or ""),
            "positive_tracks": _join_text_list(summary.get("positive_tracks")),
            "insufficient_tracks": _join_text_list(summary.get("insufficient_tracks")),
            "blocker_tracks": _join_text_list(summary.get("blocker_tracks")),
            "caution_tracks": _join_text_list(summary.get("caution_tracks")),
            "ready_for_manual_review_tracks": _join_text_list(summary.get("ready_for_manual_review_tracks")),
            "formal_promotion_allowed": bool(summary.get("formal_promotion_allowed")),
            "decision_hint": str(summary.get("decision_hint") or "-"),
            "track_cards": cards,
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def _build_distribution_t_track_pre_review_cards(payloads: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_t_track_formal_pre_review"))
    if not payload:
        return []
    review_summary = _safe_dict(payload.get("review_summary"))
    readiness_checks = _safe_dict(payload.get("readiness_checks"))
    candidate_preview = _safe_dict(readiness_checks.get("formal_candidate_preview"))
    active_preview = _safe_dict(readiness_checks.get("formal_active_preview"))
    thresholds = _safe_dict(readiness_checks.get("long_window_thresholds"))
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "review_status": str(review_summary.get("review_status") or "missing"),
            "recommended_usage_boundary": str(review_summary.get("recommended_usage_boundary") or "-"),
            "formal_candidate_ready": bool(review_summary.get("formal_candidate_ready")),
            "formal_active_ready": bool(review_summary.get("formal_active_ready")),
            "manual_signoff_required": bool(review_summary.get("manual_signoff_required")),
            "summary_line": str(review_summary.get("summary_line") or ""),
            "human_read_focus": "09:00 自动正式修订入口已在生产链固定运行；这张卡只说明页面手动补跑入口能不能放开。",
            "human_read_boundary": (
                "它不是给 09:00 自动入口签字；手动入口仍受 pre-review、签出字段和执行端降级护栏约束。"
            ),
            "blocking_reasons": _join_text_list(review_summary.get("blocking_reasons")),
            "candidate_preview_status": str(candidate_preview.get("status") or "-"),
            "candidate_preview_adjustment_status": str(candidate_preview.get("adjustment_status") or "-"),
            "candidate_preview_default_boundary": _yes_no(candidate_preview.get("default_kept_on_baseline")),
            "candidate_preview_fact_path": str(candidate_preview.get("distribution_risk_fact_path") or ""),
            "candidate_preview_fact_snapshot_path": str(candidate_preview.get("distribution_risk_fact_snapshot_path") or ""),
            "active_preview_status": str(active_preview.get("status") or "-"),
            "active_preview_adjustment_status": str(active_preview.get("adjustment_status") or "-"),
            "active_preview_fact_path": str(active_preview.get("distribution_risk_fact_path") or ""),
            "active_preview_fact_snapshot_path": str(active_preview.get("distribution_risk_fact_snapshot_path") or ""),
            "formal_active_scheduler_status": str(
                _safe_dict(readiness_checks.get("formal_active_scheduler_path")).get("status") or "-"
            ),
            "formal_active_scheduler_human_read": str(
                _safe_dict(readiness_checks.get("formal_active_scheduler_path")).get("human_read") or ""
            ),
            "thresholds_text": _join_text_list([f"{k}={v}" for k, v in thresholds.items()]),
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def _build_distribution_r_track_pre_review_cards(payloads: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_r_track_isolated_ablation_pre_review"))
    if not payload:
        return []
    review_summary = _safe_dict(payload.get("review_summary"))
    readiness_checks = _safe_dict(payload.get("readiness_checks"))
    thresholds = _safe_dict(readiness_checks.get("long_window_thresholds"))
    feature_preview = _safe_dict(readiness_checks.get("feature_pack_preview"))
    feature_rows = feature_preview.get("feature_rows") if isinstance(feature_preview.get("feature_rows"), list) else []
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "review_status": str(review_summary.get("review_status") or "missing"),
            "ready_for_isolated_ablation_design": bool(review_summary.get("ready_for_isolated_ablation_design")),
            "summary_line": str(review_summary.get("summary_line") or ""),
            "blocking_reasons": _join_text_list(review_summary.get("blocking_reasons")),
            "recommended_feature_pack": _join_text_list(
                _safe_dict(payload.get("recommended_feature_pack")).get("feature_names")
            ),
            "deferred_features": _join_text_list(
                _safe_dict(payload.get("recommended_feature_pack")).get("deferred_features")
            ),
            "thresholds_text": _join_text_list([f"{k}={v}" for k, v in thresholds.items()]),
            "feature_rows_text": _join_text_list(
                [
                    f"{str(_safe_dict(row).get('feature_name') or '')}:{str(_safe_dict(row).get('status') or '')}"
                    for row in feature_rows
                ]
            ),
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def _build_distribution_r_track_no_write_ablation_cards(
    payloads: dict[str, dict[str, Any] | None],
) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_r_track_no_write_ablation_readout"))
    if not payload:
        return []
    verdict = _safe_dict(payload.get("verdict"))
    metrics = _safe_dict(payload.get("observation_proxy_metrics"))
    candidate_contract = _safe_dict(payload.get("candidate_contract"))
    safety_floor = _safe_dict(payload.get("safety_floor"))
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "verdict_status": str(verdict.get("status") or "missing"),
            "worth_isolated_training_experiment": bool(verdict.get("worth_isolated_training_experiment")),
            "readout_is_formal_ablation_result": bool(verdict.get("readout_is_formal_ablation_result")),
            "summary_line": str(verdict.get("summary_line") or ""),
            "blocking_reasons": _join_text_list(verdict.get("blocking_reasons")),
            "recommended_feature_pack": _join_text_list(candidate_contract.get("recommended_feature_names")),
            "deferred_features": _join_text_list(candidate_contract.get("deferred_feature_names")),
            "metrics_text": _join_text_list([f"{k}={v}" for k, v in metrics.items()]),
            "training_started": bool(safety_floor.get("training_started")),
            "runtime_profile_registered": bool(safety_floor.get("runtime_profile_registered")),
            "formal_observation_changed": bool(safety_floor.get("formal_observation_changed")),
            "must_not_read_as": _join_text_list(payload.get("must_not_read_as")),
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def _build_distribution_r_track_isolated_training_spec_cards(
    payloads: dict[str, dict[str, Any] | None],
) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_r_track_isolated_training_spec_review"))
    if not payload:
        return []
    preflight = _safe_dict(payload.get("shadow_run_preflight_readiness"))
    readiness = _safe_dict(payload.get("readiness"))
    candidate_contract = _safe_dict(payload.get("candidate_contract"))
    spec = _safe_dict(payload.get("isolated_training_spec"))
    compare_scope = _safe_dict(spec.get("compare_scope"))
    budget = _safe_dict(spec.get("training_budget_draft"))
    candidate_impl = _safe_dict(preflight.get("candidate_implementation_readiness"))
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "preflight_status": str(preflight.get("status") or "missing"),
            "ready_for_isolated_training_spec": bool(readiness.get("ready_for_isolated_training_spec")),
            "ready_for_training_run": bool(readiness.get("ready_for_training_run")),
            "candidate_contract_name": str(candidate_contract.get("contract_name") or "-"),
            "candidate_observation_schema_version_draft": str(
                candidate_contract.get("candidate_observation_schema_version_draft") or "-"
            ),
            "added_feature_names": _join_text_list(candidate_contract.get("added_feature_names")),
            "first_pass_traders": _join_text_list(compare_scope.get("first_pass_traders")),
            "expansion_traders": _join_text_list(compare_scope.get("expand_only_if_first_pass_not_clearly_negative")),
            "budget_text": _join_text_list([f"{k}={v}" for k, v in budget.items()]),
            "blocking_reasons": _join_text_list(preflight.get("blocking_reasons")),
            "candidate_implementation_ready": bool(candidate_impl.get("candidate_implementation_ready")),
            "candidate_implementation_blocking_reason": str(candidate_impl.get("blocking_reason") or "-"),
            "recommended_next_step": str(payload.get("recommended_next_step") or ""),
        }
    ]


def _build_distribution_r_track_isolated_training_result_cards(
    payloads: dict[str, dict[str, Any] | None],
) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_r_track_isolated_training_result_readout"))
    if not payload:
        return []
    review_summary = _safe_dict(payload.get("review_summary"))
    first_pass_summary = _safe_dict(payload.get("first_pass_result_summary"))
    by_trader = _safe_dict(payload.get("by_trader"))
    requested_traders = [
        str(item)
        for item in _safe_list(first_pass_summary.get("requested_traders"))
        if str(item).strip()
    ]
    ordered_traders = list(requested_traders)
    for trader in by_trader.keys():
        trader_name = str(trader).strip()
        if trader_name and trader_name not in ordered_traders:
            ordered_traders.append(trader_name)

    trader_rows: list[dict[str, str]] = []
    for trader in ordered_traders:
        card = _safe_dict(by_trader.get(trader))
        metrics = _safe_dict(card.get("metrics"))
        promotion_decision = _safe_dict(card.get("promotion_decision"))
        serving_snapshots = _safe_dict(card.get("serving_model_snapshots"))
        trader_rows.append(
            {
                "trader_type": str(trader),
                "success": _yes_no(bool(card.get("success"))),
                "manifest_status": str(card.get("manifest_status") or "missing"),
                "isolation_boundary_preserved": _yes_no(bool(card.get("isolation_boundary_preserved"))),
                "minimum_pass_conditions_met": _yes_no(bool(card.get("minimum_pass_conditions_met"))),
                "quality_gate_passed": _yes_no_unknown(card.get("quality_gate_passed")),
                "compare_quality_gate_passed": _yes_no_unknown(card.get("compare_quality_gate_passed")),
                "promotion_decision": str(promotion_decision.get("decision") or "-"),
                "registry_write_skip_reason": str(card.get("registry_write_skip_reason") or "-"),
                "serving_snapshot_status": str(serving_snapshots.get("status") or "-"),
                "profitability_after_fee": _number_text(metrics.get("profitability_after_fee")),
                "risk_adjusted_return_mean": _number_text(metrics.get("risk_adjusted_return_mean")),
                "max_drawdown_mean": _number_text(metrics.get("max_drawdown_mean")),
                "turnover_cost_ratio": _number_text(metrics.get("turnover_cost_ratio")),
            }
        )

    return [
        {
            "status": str(payload.get("status") or "missing"),
            "review_status": str(review_summary.get("review_status") or "missing"),
            "ready_for_manual_result_review": bool(review_summary.get("ready_for_manual_result_review")),
            "ready_for_expansion_discussion": bool(review_summary.get("ready_for_expansion_discussion")),
            "ready_for_formal_promotion": bool(review_summary.get("ready_for_formal_promotion")),
            "formal_use_allowed": bool(payload.get("formal_use_allowed")),
            "usage_boundary": str(payload.get("usage_boundary") or "-"),
            "claim_boundary": str(payload.get("claim_boundary") or "-"),
            "summary_line": str(review_summary.get("summary_line") or ""),
            "blocking_reasons": _join_text_list(review_summary.get("blocking_reasons")),
            "requested_traders": _join_text_list(first_pass_summary.get("requested_traders")),
            "completed_traders": _join_text_list(first_pass_summary.get("completed_traders")),
            "failed_traders": _join_text_list(first_pass_summary.get("failed_traders")),
            "minimum_pass_traders": _join_text_list(first_pass_summary.get("minimum_pass_traders")),
            "isolation_breach_traders": _join_text_list(first_pass_summary.get("isolation_breach_traders")),
            "completed_trader_count": str(first_pass_summary.get("completed_trader_count") or 0),
            "failed_trader_count": str(first_pass_summary.get("failed_trader_count") or 0),
            "minimum_pass_trader_count": str(first_pass_summary.get("minimum_pass_trader_count") or 0),
            "must_not_read_as": _join_text_list(payload.get("must_not_read_as")),
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
            "trader_rows": trader_rows,
        }
    ]


def _build_distribution_r_track_baseline_compare_cards(
    payloads: dict[str, dict[str, Any] | None],
) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_r_track_baseline_compare_readout"))
    if not payload:
        return []
    review_summary = _safe_dict(payload.get("review_summary"))
    compare_scope = _safe_dict(payload.get("compare_scope"))
    summary = _safe_dict(payload.get("summary"))
    compare_rows = payload.get("compare_rows") if isinstance(payload.get("compare_rows"), list) else []
    formatted_rows: list[dict[str, Any]] = []
    for row in compare_rows:
        row_dict = _safe_dict(row)
        candidate_metrics = _safe_dict(row_dict.get("candidate_metrics"))
        baseline_metrics = _safe_dict(row_dict.get("baseline_metrics"))
        delta_metrics = _safe_dict(row_dict.get("delta_metrics"))
        formatted_rows.append(
            {
                "trader_type": str(row_dict.get("trader_type") or "-"),
                "baseline_available": _yes_no_unknown(row_dict.get("baseline_available")),
                "baseline_source": str(row_dict.get("baseline_source") or "-"),
                "verdict": str(row_dict.get("verdict") or "-"),
                "summary_line": str(row_dict.get("summary_line") or ""),
                "candidate_profitability_after_fee": _number_text(candidate_metrics.get("profitability_after_fee")),
                "baseline_profitability_after_fee": _number_text(baseline_metrics.get("profitability_after_fee")),
                "delta_profitability_after_fee": _number_text(delta_metrics.get("profitability_after_fee")),
                "candidate_risk_adjusted_return_mean": _number_text(candidate_metrics.get("risk_adjusted_return_mean")),
                "baseline_risk_adjusted_return_mean": _number_text(baseline_metrics.get("risk_adjusted_return_mean")),
                "delta_risk_adjusted_return_mean": _number_text(delta_metrics.get("risk_adjusted_return_mean")),
                "candidate_max_drawdown_mean": _number_text(candidate_metrics.get("max_drawdown_mean")),
                "baseline_max_drawdown_mean": _number_text(baseline_metrics.get("max_drawdown_mean")),
                "delta_max_drawdown_mean": _number_text(delta_metrics.get("max_drawdown_mean")),
                "candidate_win_rate_mean": _number_text(candidate_metrics.get("win_rate_mean")),
                "baseline_win_rate_mean": _number_text(baseline_metrics.get("win_rate_mean")),
                "delta_win_rate_mean": _number_text(delta_metrics.get("win_rate_mean")),
                "candidate_turnover_cost_ratio": _number_text(candidate_metrics.get("turnover_cost_ratio")),
                "baseline_turnover_cost_ratio": _number_text(baseline_metrics.get("turnover_cost_ratio")),
                "delta_turnover_cost_ratio": _number_text(delta_metrics.get("turnover_cost_ratio")),
            }
        )
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "review_status": str(review_summary.get("review_status") or "missing"),
            "ready_for_manual_review": bool(review_summary.get("ready_for_manual_review")),
            "summary_line": str(review_summary.get("summary_line") or ""),
            "blocking_reasons": _join_text_list(review_summary.get("blocking_reasons")),
            "candidate_readout_path": str(compare_scope.get("candidate_readout_path") or ""),
            "baseline_registry_path": str(compare_scope.get("baseline_registry_path") or ""),
            "bootstrap_registry_path": str(compare_scope.get("bootstrap_registry_path") or ""),
            "traders_compared": _join_text_list(compare_scope.get("traders_compared")),
            "candidate_trader_count": str(summary.get("candidate_trader_count") or 0),
            "baseline_available_trader_count": str(summary.get("baseline_available_trader_count") or 0),
            "baseline_missing_trader_count": str(summary.get("baseline_missing_trader_count") or 0),
            "candidate_better_count": str(summary.get("candidate_better_count") or 0),
            "candidate_worse_count": str(summary.get("candidate_worse_count") or 0),
            "candidate_mixed_count": str(summary.get("candidate_mixed_count") or 0),
            "all_baseline_available": _yes_no_unknown(summary.get("all_baseline_available")),
            "compare_rows": formatted_rows,
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def _build_distribution_d_track_formal_pre_review_cards(
    payloads: dict[str, dict[str, Any] | None],
) -> list[dict[str, Any]]:
    payload = _safe_dict(payloads.get("distribution_d_track_formal_pre_review"))
    if not payload:
        return []
    review_summary = _safe_dict(payload.get("review_summary"))
    readiness_checks = _safe_dict(payload.get("readiness_checks"))
    thresholds = _safe_dict(readiness_checks.get("long_window_thresholds"))
    latest_compare = _safe_dict(readiness_checks.get("latest_compare_preview"))
    medium_hint = _safe_dict(readiness_checks.get("medium_hint_read"))
    return [
        {
            "status": str(payload.get("status") or "missing"),
            "review_status": str(review_summary.get("review_status") or "missing"),
            "ready_for_manual_formal_review": bool(review_summary.get("ready_for_manual_formal_review")),
            "manual_signoff_required": bool(review_summary.get("manual_signoff_required")),
            "recommended_usage_boundary": str(review_summary.get("recommended_usage_boundary") or "-"),
            "summary_line": str(review_summary.get("summary_line") or ""),
            "blocking_reasons": _join_text_list(review_summary.get("blocking_reasons")),
            "thresholds_text": _join_text_list([f"{k}={v}" for k, v in thresholds.items()]),
            "latest_compare_text": _join_text_list([f"{k}={v}" for k, v in latest_compare.items()]),
            "medium_hint_text": _join_text_list([f"{k}={v}" for k, v in medium_hint.items()]),
            "next_actions": [str(item) for item in _safe_list(payload.get("next_actions")) if str(item).strip()],
        }
    ]


def build_rl_research_view_model() -> dict[str, Any]:
    payloads: dict[str, dict[str, Any] | None] = {}
    for item in _WHITELIST_SOURCES:
        key = str(item["key"])
        payloads[key] = _read_json_dict(Path(str(item["path"])))

    review_case_pack = _safe_dict(payloads.get("review_case_pack"))
    governance = _safe_dict(review_case_pack.get("governance_summary"))
    market_env = _safe_dict(governance.get("current_market_env_governance_summary"))
    stable_shadow = _safe_dict(market_env.get("stable_env_shadow_summary"))
    step_c_next = _safe_dict(governance.get("rl_step_c_next_apply_candidate"))
    held_h3 = _safe_dict(governance.get("held_action_h3_independent_override_readiness"))
    handoff_contract = _safe_dict(held_h3.get("minimal_responsibility_handoff_static_contract"))
    rl_io_boundary = _safe_dict(handoff_contract.get("rl_inputs_removed_or_retained"))
    case_meta = _safe_dict(review_case_pack.get("case_meta"))

    return {
        "status": "ok" if review_case_pack else "missing_review_case_pack",
        "generated_at": str(review_case_pack.get("generated_at") or ""),
        "case_meta": {
            "case_id": str(case_meta.get("case_id") or ""),
            "as_of_date": str(case_meta.get("as_of_date") or ""),
            "source_lane": str(case_meta.get("source_lane") or ""),
            "facts_only": bool(case_meta.get("facts_only")),
        },
        "whitelist_rows": _build_whitelist_rows(payloads),
        "formal_only_rows": [dict(item) for item in _FORMAL_ONLY_EXCLUSIONS],
        "offline_compare_cards": _build_offline_compare_cards(payloads),
        "distribution_phase5_cards": _build_distribution_phase5_cards(payloads),
        "distribution_t_track_pre_review_cards": _build_distribution_t_track_pre_review_cards(payloads),
        "distribution_r_track_pre_review_cards": _build_distribution_r_track_pre_review_cards(payloads),
        "distribution_r_track_no_write_ablation_cards": _build_distribution_r_track_no_write_ablation_cards(payloads),
        "distribution_r_track_isolated_training_spec_cards": _build_distribution_r_track_isolated_training_spec_cards(
            payloads
        ),
        "distribution_r_track_isolated_training_result_cards": _build_distribution_r_track_isolated_training_result_cards(
            payloads
        ),
        "distribution_r_track_baseline_compare_cards": _build_distribution_r_track_baseline_compare_cards(payloads),
        "distribution_d_track_formal_pre_review_cards": _build_distribution_d_track_formal_pre_review_cards(payloads),
        "stable_env_shadow": {
            "status": str(stable_shadow.get("status") or "missing"),
            "hint": str(stable_shadow.get("stable_env_shadow_hint") or ""),
            "facts_only": bool(stable_shadow.get("facts_only")),
            "no_behavior_change": bool(stable_shadow.get("no_behavior_change")),
            "formal_consumers_changed": bool(stable_shadow.get("formal_consumers_changed")),
            "usage_boundary": str(stable_shadow.get("usage_boundary") or ""),
            "source_path": str(stable_shadow.get("source_path") or review_case_pack.get("_snapshot_path") or ""),
        },
        "step_c_next_apply_candidate": {
            "field": str(step_c_next.get("field") or ""),
            "status": str(step_c_next.get("status") or ""),
            "apply_path": str(step_c_next.get("apply_path") or ""),
            "apply_path_status": str(step_c_next.get("apply_path_status") or ""),
            "path_human_read": str(step_c_next.get("path_human_read") or ""),
            "headline": str(step_c_next.get("headline") or ""),
            "source_of_truth": str(step_c_next.get("source_of_truth") or ""),
        },
        "step_c_review_rows": _build_step_c_review_rows(payloads),
        "rl_input_boundary": {
            "removed_now": [str(item) for item in _safe_list(rl_io_boundary.get("removed_now")) if str(item).strip()],
            "retained_now": [str(item) for item in _safe_list(rl_io_boundary.get("retained_now")) if str(item).strip()],
        },
    }


__all__ = ["build_rl_research_view_model"]
