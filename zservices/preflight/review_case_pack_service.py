"""
文件路径：zservices/preflight/review_case_pack_service.py
文件名：review_case_pack_service.py
文件职责：
- 只读聚合计划、离线评估、晋升证据、paper 反馈、周治理与简报，产出统一复盘案卷；
- 作为后续长期记忆/策略质量的唯一上游案卷入口；
- 输出 `runtime_data/review/review_case_pack_last.json`（+ history）。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "review_case_pack_v1"
_CLOUD_REVIEW_FOCUS_ORDER: tuple[str, ...] = (
    "formal_evaluation",
    "upstream_selection",
    "posterior_sizing",
    "team_gate",
    "execution_constraints",
    "cognitive_review",
)
_RESPONSIBILITY_SPLIT_SUMMARY: tuple[dict[str, Any], ...] = (
    {
        "responsibility_layer": "formal_evaluation",
        "summary": "先看离线评估与晋升证据，确认这轮到底有没有真实赚钱改善。",
        "primary_sources": ["trading_plan_offline_eval", "promotion_evidence"],
    },
    {
        "responsibility_layer": "upstream_selection",
        "summary": "再看选股质量和候选池，确认是不是股票池本身就不适合当前打法。",
        "primary_sources": ["stock_selection_quality", "trader_universe_policy"],
    },
    {
        "responsibility_layer": "posterior_sizing",
        "summary": "再看后验与仓位缩放，确认是不是本来有机会，但仓位放缩没跟上。",
        "primary_sources": ["score_return_calibration", "position_sizing_posterior"],
    },
    {
        "responsibility_layer": "team_gate",
        "summary": "再看团队调权和治理证据，确认是不是该信谁的判断出了偏差。",
        "primary_sources": ["market_env_trader_weight_policy", "weekly_governance_review"],
    },
    {
        "responsibility_layer": "execution_constraints",
        "summary": "再看门禁、风控和执行约束，确认是不是本来能赚但被执行层卡住。",
        "primary_sources": ["trade_gate", "team_seat_budget", "paper_trading_feedback"],
    },
    {
        "responsibility_layer": "cognitive_review",
        "summary": "最后看认知层解释与长期记忆，防止重复犯同样的错。",
        "primary_sources": ["review_case_pack", "review_memory", "strategy_quality"],
    },
)
_COGNITIVE_ISSUE_META: dict[str, dict[str, str]] = {
    "trade_gate_blocked": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/trading/trading_plan_generation_service.py",
    },
    "risk_hard_limits_blocked_no_order": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/trading/trading_plan_generation_service.py",
    },
    "low_conviction_or_no_valid_order": {
        "responsibility_layer": "upstream_selection",
        "owner_module": "zservices/training/stock_selection_quality_service.py",
    },
    "edge_not_proven_by_offline_eval": {
        "responsibility_layer": "formal_evaluation",
        "owner_module": "zservices/trading/promotion_evidence_service.py",
    },
    "paper_execution_gap": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/preflight/paper_trading_feedback_service.py",
    },
    "similar_history_regime_high_risk": {
        "responsibility_layer": "cognitive_review",
        "owner_module": "zservices/preflight/review_case_pack_service.py",
    },
    "held_positions_reduce_exit_pressure": {
        "responsibility_layer": "execution_constraints",
        "owner_module": "zservices/preflight/held_action_score_report_service.py",
    },
}
_ANALYSIS_APPENDIX_SPECS: tuple[dict[str, str], ...] = (
    {
        "key": "paper_trading_last",
        "relative_path": "paper_trading_last.json",
        "category": "paper_fact",
        "summary": "纸面交易事实明细；用于回看计划到执行是否接近真实链路。",
        "usage_boundary": "只读引用，不得直接替代 paper_feedback 或正式长期记忆结论。",
        "owner_layer": "formal_evaluation",
        "owner_module": "zservices/trading/trading_plan_offline_evaluation_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "rl_training_homogeneity",
        "relative_path": "tmp/rl_training_homogeneity_last.json",
        "category": "training_explainer",
        "summary": "训练同质化摘要；用于判断多个 trader 是否越练越像。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "training_behavior",
        "owner_module": "tools/run_rl_training_from_schedule.py",
        "rl_feedback_policy": "training_diagnostic_only",
    },
    {
        "key": "rl_learning_fields_shadow_report",
        "relative_path": "tmp/rl_learning_fields_shadow_report_last.json",
        "category": "training_explainer",
        "summary": "训练解释报告；用于辅助分析动作、风险响应与学习字段是否真的有用。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "training_behavior",
        "owner_module": "tools/write_rl_learning_fields_shadow_report.py",
        "rl_feedback_policy": "training_diagnostic_only",
    },
    {
        "key": "style_fit_shadow_report",
        "relative_path": "tmp/style_fit_shadow_report_last.json",
        "category": "training_explainer",
        "summary": "候选风格适配影子读板；用于判断股票是否开始按 trader 风格分人。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论、selector 正式排序或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/style_fit_shadow_report_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_action_score_report",
        "relative_path": "tmp/held_action_score_report_last.json",
        "category": "training_explainer",
        "summary": "已持仓动作影子读板；用于解释持仓票更像继续拿、减仓、退出还是候选加仓。",
        "usage_boundary": "只读研究解释，不得直接替代正式持仓裁决、下单指令、Team Gate 权重或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/held_action_score_report_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_action_formal_candidate_evidence",
        "relative_path": "tmp/held_action_formal_candidate_evidence_last.json",
        "category": "training_explainer",
        "summary": "已持仓动作正式候选证据；用于观察监督式 held 与正式计划是否同方向。",
        "usage_boundary": "只读历史证据，不得直接替代正式持仓裁决、下单指令、Team Gate 权重或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/held_action_formal_candidate_evidence_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "score_return_calibration",
        "relative_path": "score_return_calibration_last.json",
        "category": "training_explainer",
        "summary": "分数收益校准证据；用于辅助判断分数与真实收益是否仍对得上。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "posterior_sizing",
        "owner_module": "zservices/trading/score_return_calibration_service.py",
        "rl_feedback_policy": "readonly_reference_only",
    },
    {
        "key": "position_sizing_posterior",
        "relative_path": "position_sizing_posterior_last.json",
        "category": "training_explainer",
        "summary": "仓位后验证据；用于辅助判断仓位缩放证据是否稳定。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论或复盘主因结论。",
        "owner_layer": "posterior_sizing",
        "owner_module": "zservices/trading/position_sizing_posterior_service.py",
        "rl_feedback_policy": "readonly_reference_only",
    },
)
_RESEARCH_ONLY_LANES = {"backfill", "replay"}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return Path("runtime_data") / "test"
    return Path("runtime_data")


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _try_read_runtime_json(*, relative_path: Path, preferred_root: Path) -> dict[str, Any] | None:
    candidates = [preferred_root / relative_path]
    runtime_root = Path("runtime_data")
    fallback = runtime_root / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload
    return None


def _extract_reference_as_of_date(payload: dict[str, Any] | None) -> str:
    if not isinstance(payload, dict):
        return ""
    case_meta = payload.get("case_meta")
    if isinstance(case_meta, dict) and case_meta.get("as_of_date"):
        return str(case_meta.get("as_of_date") or "")
    paper = payload.get("paper")
    if isinstance(paper, dict) and paper.get("window_end"):
        return str(paper.get("window_end") or "")
    return str(
        payload.get("as_of_date")
        or payload.get("window_end")
        or payload.get("batch_as_of_date")
        or ""
    )


def _build_analysis_appendix_references(*, preferred_root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    references: list[dict[str, Any]] = []
    missing: list[str] = []
    for spec in _ANALYSIS_APPENDIX_SPECS:
        relative_path = Path(str(spec["relative_path"]))
        payload = _try_read_runtime_json(relative_path=relative_path, preferred_root=preferred_root)
        if not isinstance(payload, dict):
            missing.append(str(spec["key"]))
            continue
        references.append(
            {
                "key": str(spec["key"]),
                "category": str(spec["category"]),
                "snapshot_path": (Path("runtime_data") / relative_path).as_posix(),
                "as_of_date": _extract_reference_as_of_date(payload),
                "summary": str(spec["summary"]),
                "usage_boundary": str(spec["usage_boundary"]),
                "owner_layer": str(spec.get("owner_layer") or "cognitive_review"),
                "owner_module": str(spec.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
                "rl_feedback_policy": str(spec.get("rl_feedback_policy") or "forbid_direct_feedback"),
            }
        )
    return references, missing


def build_cloud_review_focus_order() -> list[str]:
    return [str(item) for item in _CLOUD_REVIEW_FOCUS_ORDER]


def build_responsibility_split_summary() -> list[dict[str, Any]]:
    return [
        {
            "responsibility_layer": str(item.get("responsibility_layer") or ""),
            "summary": str(item.get("summary") or ""),
            "primary_sources": [str(source) for source in (item.get("primary_sources") or []) if str(source)],
        }
        for item in _RESPONSIBILITY_SPLIT_SUMMARY
    ]


def resolve_cognitive_issue_contract(code: str) -> dict[str, str]:
    normalized = str(code or "").strip()
    meta = _COGNITIVE_ISSUE_META.get(
        normalized,
        {
            "responsibility_layer": "cognitive_review",
            "owner_module": "zservices/preflight/review_case_pack_service.py",
        },
    )
    return {
        "responsibility_layer": str(meta.get("responsibility_layer") or "cognitive_review"),
        "owner_module": str(meta.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
    }


def resolve_cognitive_evidence_mode(*, source_lanes: list[str] | None = None, dominant_source_lane: str | None = None) -> str:
    normalized = [
        str(lane or "").strip()
        for lane in (source_lanes or [])
        if str(lane or "").strip()
    ]
    if not normalized and str(dominant_source_lane or "").strip():
        normalized = [str(dominant_source_lane or "").strip()]
    if not normalized:
        return "diagnostic"
    if any(lane == "real" for lane in normalized):
        return "formal_candidate"
    if any(lane == "paper" for lane in normalized):
        return "shadow"
    if all(lane in _RESEARCH_ONLY_LANES for lane in normalized):
        return "diagnostic"
    return "shadow"


def _build_governance_market_env_summary(
    *,
    weekly_governance: dict[str, Any] | None,
    market_env_validation: dict[str, Any] | None,
) -> dict[str, Any]:
    weekly_results = (
        weekly_governance.get("results")
        if isinstance(weekly_governance, dict) and isinstance(weekly_governance.get("results"), dict)
        else {}
    )
    validation_summary = (
        (weekly_results.get("market_env_validation") or {}).get("summary")
        if isinstance(weekly_results.get("market_env_validation"), dict)
        and isinstance((weekly_results.get("market_env_validation") or {}).get("summary"), dict)
        else {}
    )
    validation_inputs = (
        market_env_validation.get("inputs")
        if isinstance(market_env_validation, dict) and isinstance(market_env_validation.get("inputs"), dict)
        else {}
    )
    feature_contract = (
        validation_inputs.get("feature_contract")
        if isinstance(validation_inputs.get("feature_contract"), dict)
        else {}
    )
    if not validation_summary and not feature_contract:
        return {}
    return {
        "status": "ok",
        "scope": "current_governance_fact",
        "summary_boundary": "只读补充当前治理事实，不改写 market_plan_summary.market_env 的历史计划快照。",
        "as_of_date_max": validation_summary.get("as_of_date_max"),
        "feature_profile": str(feature_contract.get("feature_profile") or ""),
        "model_feature_count": feature_contract.get("model_feature_count"),
        "model_version_id": str(
            feature_contract.get("model_version_id")
            or validation_inputs.get("daily_facts_model_version_id")
            or ""
        ),
        "daily_facts_pointer_path": str(validation_inputs.get("daily_facts_pointer_path") or ""),
        "generated_at_utc": str(
            market_env_validation.get("generated_at_utc")
            if isinstance(market_env_validation, dict)
            else ""
        ),
        "metrics": {
            "semantic_agreement_rate_mean": validation_summary.get("semantic_agreement_rate_mean"),
            "turn_capture_rate_mean": validation_summary.get("turn_capture_rate_mean"),
            "low_confidence_rate_mean": validation_summary.get("low_confidence_rate_mean"),
            "low_confidence_harmful_rate_mean": validation_summary.get("low_confidence_harmful_rate_mean"),
            "calibrated_low_confidence_rate_mean": validation_summary.get("calibrated_low_confidence_rate_mean"),
            "confidence_ece_proxy_mean": validation_summary.get("confidence_ece_proxy_mean"),
            "confidence_overconfidence_rate_mean": validation_summary.get("confidence_overconfidence_rate_mean"),
            "confidence_underconfidence_rate_mean": validation_summary.get("confidence_underconfidence_rate_mean"),
            "multi_index_divergence_rate_mean": validation_summary.get("multi_index_divergence_rate_mean"),
        },
    }


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = sorted([p.name for p in plan_root.iterdir() if p.is_dir()]) if plan_root.exists() else []
    if not candidates:
        raise FileNotFoundError(f"trader_plan_root_empty:{plan_root}")
    return str(candidates[-1])


def _pick_preferred_horizon(results: dict[str, Any]) -> int:
    available: set[int] = set()
    for key in results:
        try:
            available.add(int(str(key).split("__")[-1]))
        except Exception:
            continue
    for candidate in (60, 20, 5):
        if candidate in available:
            return candidate
    return min(available) if available else 0


def _summarize_offline_eval(offline_eval: dict[str, Any]) -> dict[str, Any]:
    results = offline_eval.get("results") if isinstance(offline_eval.get("results"), dict) else {}
    preferred_horizon = _pick_preferred_horizon(results)
    per_trader: dict[str, Any] = {}
    for key, value in results.items():
        if not isinstance(value, dict) or not str(key).endswith(f"__{preferred_horizon}"):
            continue
        trader = str(value.get("trader_type") or str(key).split("__")[0])
        candidate_governed = value.get("candidate_governed") if isinstance(value.get("candidate_governed"), dict) else {}
        candidate = value.get("candidate") if isinstance(value.get("candidate"), dict) else {}
        per_trader[trader] = {
            "plan_coverage_ratio": value.get("plan_coverage_ratio"),
            "candidate_total_return": candidate.get("total_return"),
            "candidate_max_drawdown": candidate.get("max_drawdown"),
            "candidate_governed_total_return": candidate_governed.get("total_return"),
            "candidate_governed_max_drawdown": candidate_governed.get("max_drawdown"),
        }
    return {
        "window_end": offline_eval.get("window_end"),
        "preferred_horizon": preferred_horizon,
        "summary": offline_eval.get("summary"),
        "per_trader": per_trader,
    }


def _build_hypotheses(
    *,
    orders_count: int,
    trade_gate: dict[str, Any],
    diagnostics: dict[str, Any],
    trader_evidence: dict[str, Any],
    offline_eval_summary: dict[str, Any],
    paper_feedback: dict[str, Any] | None,
    regime_hint: dict[str, Any] | None,
    held_action_score_report: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    hypotheses: list[dict[str, Any]] = []
    if not bool(trade_gate.get("trade_enabled", True)):
        hypotheses.append(
            {
                "code": "trade_gate_blocked",
                "confidence": "high",
                "evidence": [str(trade_gate.get("reason") or "trade_gate_disabled")],
            }
        )
    risk_block_evidence: list[str] = []
    risk_hard_limits = diagnostics.get("risk_hard_limits") if isinstance(diagnostics.get("risk_hard_limits"), dict) else {}
    risk_hard_limits_status = str(risk_hard_limits.get("status") or "").strip().lower()
    if risk_hard_limits_status and risk_hard_limits_status != "ok":
        risk_block_evidence.append(f"diagnostics.risk_hard_limits.status={risk_hard_limits_status}")
    trade_gate_reason = str(trade_gate.get("reason") or "").strip()
    if trade_gate_reason and ("risk_hard_limits" in trade_gate_reason or "risk_block" in trade_gate_reason):
        risk_block_evidence.append(f"trade_gate.reason={trade_gate_reason}")
    budget_feedback = (
        trader_evidence.get("team_seat_budget_feedback_by_trader")
        if isinstance(trader_evidence.get("team_seat_budget_feedback_by_trader"), dict)
        else {}
    )
    for seat_id, feedback_row in budget_feedback.items():
        if not isinstance(feedback_row, dict):
            continue
        constraints = [str(x) for x in list(feedback_row.get("constraints_applied") or []) if str(x)]
        evidence_status = str(
            ((feedback_row.get("evidence_source_summary") or {}).get("risk_hard_limits_status") or "")
        ).strip().lower()
        if "global_risk_blocked" in constraints or (evidence_status and evidence_status != "ok"):
            risk_block_evidence.append(
                f"team_seat_budget_feedback_by_trader.{seat_id}=constraints:{','.join(constraints) or 'none'}|risk_hard_limits_status:{evidence_status or 'missing'}"
            )
    if orders_count == 0 and risk_block_evidence:
        hypotheses.append(
            {
                "code": "risk_hard_limits_blocked_no_order",
                "confidence": "high",
                "evidence": list(dict.fromkeys(risk_block_evidence)),
            }
        )
    if orders_count == 0:
        if not risk_block_evidence:
            hypotheses.append(
                {
                    "code": "low_conviction_or_no_valid_order",
                    "confidence": "medium",
                    "evidence": ["trading_plan.orders empty"],
                }
            )
    per_trader = offline_eval_summary.get("per_trader") if isinstance(offline_eval_summary.get("per_trader"), dict) else {}
    negatives = [
        item
        for item in per_trader.values()
        if isinstance(item, dict) and float(item.get("candidate_governed_total_return") or 0.0) < 0.0
    ]
    if negatives and len(negatives) >= max(1, len(per_trader) // 2):
        hypotheses.append(
            {
                "code": "edge_not_proven_by_offline_eval",
                "confidence": "medium",
                "evidence": [f"negative_traders={len(negatives)}/{len(per_trader)}"],
            }
        )
    if isinstance(paper_feedback, dict) and str(paper_feedback.get("status") or "") not in ("ok", "success"):
        hypotheses.append(
            {
                "code": "paper_execution_gap",
                "confidence": "medium",
                "evidence": [str(paper_feedback.get("reason") or paper_feedback.get("status") or "paper_feedback_not_ok")],
            }
        )
    if isinstance(regime_hint, dict) and isinstance(regime_hint.get("similar_days"), list) and regime_hint.get("similar_days"):
        first = regime_hint["similar_days"][0]
        if isinstance(first, dict) and str(first.get("market_risk_level") or "") == "high":
            hypotheses.append(
                {
                    "code": "similar_history_regime_high_risk",
                    "confidence": "low",
                    "evidence": [str(first.get("trade_date") or ""), str(first.get("market_environment") or "")],
                }
            )
    held_report = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    held_summary = held_report.get("summary") if isinstance(held_report.get("summary"), dict) else {}
    held_per_trader = held_report.get("per_trader") if isinstance(held_report.get("per_trader"), dict) else {}
    held_action_count = int(held_summary.get("held_action_count") or 0)
    reduce_exit_count = 0
    keep_add_count = 0
    pressured_traders: list[str] = []
    for trader_type, node in held_per_trader.items():
        if not isinstance(node, dict):
            continue
        action_counts = node.get("action_hint_counts") if isinstance(node.get("action_hint_counts"), dict) else {}
        reduce_count = int(action_counts.get("reduce") or 0)
        exit_count = int(action_counts.get("exit") or 0)
        keep_count = int(action_counts.get("keep") or 0)
        add_count = int(action_counts.get("add_candidate") or 0)
        trader_reduce_exit = reduce_count + exit_count
        reduce_exit_count += trader_reduce_exit
        keep_add_count += keep_count + add_count
        if trader_reduce_exit > 0:
            pressured_traders.append(str(trader_type))
    if held_action_count > 0 and reduce_exit_count > 0 and reduce_exit_count >= keep_add_count:
        hypotheses.append(
            {
                "code": "held_positions_reduce_exit_pressure",
                "confidence": "medium" if reduce_exit_count < max(2, held_action_count) else "high",
                "evidence": [
                    f"held_action_count={held_action_count}",
                    f"reduce_exit_count={reduce_exit_count}",
                    f"keep_add_count={keep_add_count}",
                    f"pressured_traders={','.join(sorted(set(pressured_traders)))}",
                ],
            }
        )
    return hypotheses


def generate_review_case_pack_report(
    *,
    as_of_date: str | None = None,
    write: bool = False,
    source_lane: str = "real",
    plan_root: str | Path = Path("reports") / "trader_plans",
    output_root: str | Path | None = None,
) -> dict[str, Any]:
    plan_root = Path(plan_root)
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    review_root = out_root / "review"
    out_last = review_root / "review_case_pack_last.json"
    out_hist_dir = review_root / "review_case_pack_history"

    resolved_as_of = _resolve_as_of_date(plan_root=plan_root, as_of_date=as_of_date)
    plan_path = plan_root / resolved_as_of / "trading_plan_default.json"
    plan_payload = _try_read_json(plan_path)
    if not isinstance(plan_payload, dict):
        raise FileNotFoundError(f"trading_plan_default_missing:{plan_path}")

    brief = _try_read_runtime_json(
        relative_path=Path("trading_plan_brief_last.json"),
        preferred_root=out_root,
    )
    regime_hint = _try_read_runtime_json(
        relative_path=Path("market_env_regime_similarity_last.json"),
        preferred_root=out_root,
    )
    market_env_validation = _try_read_json(Path("runtime_data") / "market_env_validation_last.json")
    offline_eval = _try_read_json(Path("runtime_data") / "trading_plan_offline_eval_last.json")
    promotion_evidence = _try_read_json(Path("runtime_data") / "promotion_evidence_last.json")
    paper_feedback = _try_read_json(Path("runtime_data") / "paper_trading_feedback_last.json")
    weekly_governance = _try_read_json(Path("runtime_data") / "weekly_governance_review_last.json")

    trading_plan = plan_payload.get("trading_plan") if isinstance(plan_payload.get("trading_plan"), dict) else {}
    diagnostics = plan_payload.get("diagnostics") if isinstance(plan_payload.get("diagnostics"), dict) else {}
    trader_evidence = plan_payload.get("trader_evidence") if isinstance(plan_payload.get("trader_evidence"), dict) else {}
    trade_gate = plan_payload.get("trade_gate") if isinstance(plan_payload.get("trade_gate"), dict) else {}
    orders = trading_plan.get("orders") if isinstance(trading_plan.get("orders"), list) else []
    offline_eval_summary = _summarize_offline_eval(offline_eval) if isinstance(offline_eval, dict) else {"status": "missing"}
    promotion_recommendation = (
        promotion_evidence.get("recommendation")
        if isinstance(promotion_evidence, dict) and isinstance(promotion_evidence.get("recommendation"), dict)
        else {}
    )
    weekly_results = (
        weekly_governance.get("results")
        if isinstance(weekly_governance, dict) and isinstance(weekly_governance.get("results"), dict)
        else {}
    )
    analysis_appendix_references, analysis_appendix_missing = _build_analysis_appendix_references(preferred_root=out_root)
    held_action_score_report = _try_read_runtime_json(
        relative_path=Path("tmp") / "held_action_score_report_last.json",
        preferred_root=out_root,
    )

    out = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok",
        "case_meta": {
            "case_id": f"{resolved_as_of}__{source_lane}",
            "as_of_date": resolved_as_of,
            "source_lane": str(source_lane),
            "facts_only": True,
        },
        "input_sources": {
            "trading_plan_default": plan_path.as_posix(),
            "trading_plan_brief_last": (Path("runtime_data") / "trading_plan_brief_last.json").as_posix() if brief else None,
            "market_env_regime_similarity_last": (Path("runtime_data") / "market_env_regime_similarity_last.json").as_posix() if regime_hint else None,
            "trading_plan_offline_eval_last": (Path("runtime_data") / "trading_plan_offline_eval_last.json").as_posix() if offline_eval else None,
            "promotion_evidence_last": (Path("runtime_data") / "promotion_evidence_last.json").as_posix() if promotion_evidence else None,
            "paper_trading_feedback_last": (Path("runtime_data") / "paper_trading_feedback_last.json").as_posix() if paper_feedback else None,
            "weekly_governance_review_last": (Path("runtime_data") / "weekly_governance_review_last.json").as_posix() if weekly_governance else None,
        },
        "market_plan_summary": {
            "market_env": diagnostics.get("market_env") if isinstance(diagnostics.get("market_env"), dict) else {},
            "trade_gate": trade_gate,
            "team_weights": brief.get("team_weights") if isinstance(brief, dict) and isinstance(brief.get("team_weights"), dict) else {},
        },
        "selected_targets_summary": {
            "orders_count": int(len(orders)),
            "orders_summary": brief.get("orders_summary") if isinstance(brief, dict) and isinstance(brief.get("orders_summary"), dict) else {},
            "top_picks": brief.get("top_picks") if isinstance(brief, dict) and isinstance(brief.get("top_picks"), list) else [],
        },
        "realized_outcome_summary": {
            "offline_eval": offline_eval_summary,
            "paper_feedback": paper_feedback.get("summary") if isinstance(paper_feedback, dict) and isinstance(paper_feedback.get("summary"), dict) else {"status": "missing"},
        },
        "execution_and_constraint_summary": {
            "executable_orders": diagnostics.get("executable_orders") if isinstance(diagnostics.get("executable_orders"), dict) else {},
            "team_account_exposure": diagnostics.get("team_account_exposure") if isinstance(diagnostics.get("team_account_exposure"), dict) else {},
            "contract_validation": diagnostics.get("contract_validation") if isinstance(diagnostics.get("contract_validation"), dict) else {},
        },
        "governance_summary": {
            "promotion_recommendation": promotion_recommendation,
            "current_market_env_governance_summary": _build_governance_market_env_summary(
                weekly_governance=weekly_governance,
                market_env_validation=market_env_validation,
            ),
            "responsibility_split_summary": build_responsibility_split_summary(),
            "cloud_review_focus_order": build_cloud_review_focus_order(),
            "weekly_action_items": weekly_results.get("action_items") if isinstance(weekly_results.get("action_items"), list) else [],
            "trader_style_snapshot": weekly_results.get("trader_style_snapshot") if isinstance(weekly_results.get("trader_style_snapshot"), dict) else {},
            "analysis_appendix_references": analysis_appendix_references,
            "analysis_appendix_missing": analysis_appendix_missing,
        },
        "local_hypothesis_candidates": _build_hypotheses(
            orders_count=len(orders),
            trade_gate=trade_gate,
            diagnostics=diagnostics,
            trader_evidence=trader_evidence,
            offline_eval_summary=offline_eval_summary,
            paper_feedback=paper_feedback,
            regime_hint=regime_hint,
            held_action_score_report=held_action_score_report,
        ),
    }

    if write:
        _safe_write_json(out_last, out)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(out_hist_dir / f"{resolved_as_of}__{source_lane}__{stamp}.json", out)
    return out


__all__ = [
    "build_cloud_review_focus_order",
    "build_responsibility_split_summary",
    "generate_review_case_pack_report",
    "resolve_cognitive_evidence_mode",
    "resolve_cognitive_issue_contract",
]
