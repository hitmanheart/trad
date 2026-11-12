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
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from zservices.preflight.distribution_phase5_gate_review_service import (
    build_distribution_phase5_gate_review_summary,
)
from zservices.preflight.distribution_t_track_formal_pre_review_service import (
    build_distribution_t_track_formal_pre_review_summary,
)
from zservices.preflight.formal_evidence_summary_service import (
    build_team_gate_context_summary,
)
from zservices.preflight.formal_team_snapshot_guard import filter_formal_team_snapshot_payload
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.held_quality_for_team_gate_shadow_service import (
    build_held_quality_for_team_gate_shadow_summary,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH
from zservices.trading.trading_plan_generation_shared import (
    describe_workflow_plan_file,
    resolve_current_formal_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
)

SCHEMA_VERSION = "review_case_pack_v1"
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_RUNTIME_TMP_DIR = "tmp"
JsonDict = dict[str, object]

_RESPONSIBILITY_SPLIT_SUMMARY: tuple[JsonDict, ...] = (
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
        "summary": "再看正式计划内嵌仓位与退出策略诊断，确认下游是否压缩或改变了原始意图。",
        "primary_sources": [
            "formal_team_plan.diagnostics.position_sizing",
            "formal_team_plan.diagnostics.exit_policy",
        ],
    },
    {
        "responsibility_layer": "team_gate",
        "summary": "再看团队调权和治理证据，确认是不是该信谁的判断出了偏差。",
        "primary_sources": ["trading_plan_arbitration_weights", "weekly_governance_review"],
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
    "similar_history_probability_market_high_confidence": {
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
        "relative_path": STYLE_FIT_OUT_LAST_RELATIVE_PATH.as_posix(),
        "category": "training_explainer",
        "summary": "候选风格适配影子读板；用于判断股票是否开始按 trader 风格分人。",
        "usage_boundary": "只读研究解释，不得直接替代正式赚钱结论、selector 正式排序或 RL 训练标签。",
        "owner_layer": "upstream_selection",
        "owner_module": "zservices/preflight/style_fit_shadow_report_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "held_action_score_report",
        "relative_path": HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH.as_posix(),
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
        "key": "held_quality_for_team_gate_shadow",
        "relative_path": "tmp/held_quality_for_team_gate_shadow_last.json",
        "category": "training_explainer",
        "summary": "Team Gate held 聚合 shadow；只汇总 trader 级 held 稳定度、冲突率、同向率和样本覆盖度。",
        "usage_boundary": "只读研究证据，不得直接替代 Team Gate 正式权重、正式持仓裁决、下单指令或 RL 训练标签。",
        "owner_layer": "team_gate",
        "owner_module": "zservices/preflight/held_quality_for_team_gate_shadow_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "distribution_phase5_gate_review",
        "relative_path": "research/distribution_phase5/distribution_phase5_gate_review_last.json",
        "category": "training_explainer",
        "summary": "Phase 5 分轨门槛读板；用于回答 T/S/R/D 当前哪些轨仍在 research-only、哪些轨具备下一步人工研究复核条件。",
        "usage_boundary": "只读 gate-review，不得直接替代正式晋级、正式放行或自动接线决定。",
        "owner_layer": "formal_evaluation",
        "owner_module": "zservices/preflight/distribution_phase5_gate_review_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
    {
        "key": "distribution_t_track_formal_pre_review",
        "relative_path": "research/distribution_t_track/distribution_t_track_formal_pre_review_last.json",
        "category": "training_explainer",
        "summary": "T轨正式化前复核卡；用于判断当前是否具备进入 formal_candidate 的人工复核条件。",
        "usage_boundary": "只读 pre-review，不得直接替代正式人工签出、default 切换或 formal_active 放行结论。",
        "owner_layer": "formal_evaluation",
        "owner_module": "zservices/preflight/distribution_t_track_formal_pre_review_service.py",
        "rl_feedback_policy": "forbid_direct_feedback",
    },
)
_RESEARCH_ONLY_LANES = {"backfill", "replay"}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _default_output_root() -> Path:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return _RUNTIME_ROOT / _RUNTIME_TEST_DIR
    return _RUNTIME_ROOT


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return {str(key): value for key, value in obj.items()} if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _as_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _as_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, int | float | str):
        return default
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _json_int_or_raise(value: object, default: int = 0) -> int:
    candidate = value or default
    if not isinstance(candidate, (str, bytes, bytearray, int, float)):
        raise TypeError(f"expected JSON scalar for int conversion, got {type(candidate).__name__}")
    return int(candidate)


def _json_float_or_raise(value: object, default: float = 0.0) -> float:
    candidate = value or default
    if not isinstance(candidate, (str, bytes, bytearray, int, float)):
        raise TypeError(f"expected JSON scalar for float conversion, got {type(candidate).__name__}")
    return float(candidate)


def _build_focus_targets_from_formal_plan(
    *,
    plan_payload: Mapping[str, object] | None,
    limit: int = 3,
) -> list[JsonDict]:
    if not isinstance(plan_payload, dict):
        return []
    signals = _as_list(plan_payload.get("signals"))
    trading_plan = _as_dict(plan_payload.get("trading_plan"))
    orders = _as_list(trading_plan.get("orders"))

    order_by_symbol: dict[str, Mapping[str, object]] = {}
    for row in orders:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            order_by_symbol[symbol] = row

    candidates: list[JsonDict] = []
    for row in signals:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        target_position = _as_float(row.get("target_position"))
        if target_position <= 0.0:
            continue
        action_text = str(row.get("signal_action") or "").strip().lower()
        if action_text == "sell":
            continue
        team_score = _as_float(row.get("team_score"))
        confidence = _as_float(row.get("confidence"))
        order_row = _as_dict(order_by_symbol.get(symbol))
        candidates.append(
            {
                "symbol": symbol,
                "owner_trader": str(row.get("owner_trader") or order_row.get("owner_trader") or ""),
                "source_traders": _as_list(row.get("source_traders")),
                "consensus_count": int(len(_as_list(row.get("source_traders")))),
                "target_position": float(target_position),
                "team_score": float(team_score),
                "confidence": float(confidence),
                "order_action": str(order_row.get("action") or order_row.get("action_type") or ""),
                "signal_action": str(row.get("signal_action") or ""),
            }
        )
    ranked = sorted(
        candidates,
        key=lambda item: (
            -_json_float_or_raise(item.get("target_position")),
            -_json_int_or_raise(item.get("consensus_count")),
            -_json_float_or_raise(item.get("team_score")),
            -_json_float_or_raise(item.get("confidence")),
            str(item.get("symbol") or ""),
        ),
    )
    return ranked[: max(0, int(limit))]


def _try_read_runtime_json_with_path(
    *, relative_path: Path, preferred_root: Path
) -> tuple[JsonDict | None, Path | None]:
    candidates = [preferred_root / relative_path]
    runtime_root = _RUNTIME_ROOT
    fallback = runtime_root / relative_path
    if fallback not in candidates:
        candidates.append(fallback)
    for path in candidates:
        payload = _try_read_json(path)
        if isinstance(payload, dict):
            return payload, path
    return None, None


def _try_read_runtime_json(*, relative_path: Path, preferred_root: Path) -> JsonDict | None:
    """Read a runtime asset while preserving the legacy payload-only helper contract."""
    payload, _ = _try_read_runtime_json_with_path(
        relative_path=relative_path,
        preferred_root=preferred_root,
    )
    return payload


def _extract_reference_as_of_date(payload: Mapping[str, object] | None) -> str:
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


def _build_analysis_appendix_references(*, preferred_root: Path) -> tuple[list[JsonDict], list[str]]:
    references: list[JsonDict] = []
    missing: list[str] = []
    for spec in _ANALYSIS_APPENDIX_SPECS:
        relative_path = Path(str(spec["relative_path"]))
        payload, loaded_path = _try_read_runtime_json_with_path(
            relative_path=relative_path,
            preferred_root=preferred_root,
        )
        if not isinstance(payload, dict):
            missing.append(str(spec["key"]))
            continue
        references.append(
            {
                "key": str(spec["key"]),
                "category": str(spec["category"]),
                "snapshot_path": loaded_path.as_posix() if loaded_path is not None else "",
                "as_of_date": _extract_reference_as_of_date(payload),
                "summary": str(spec["summary"]),
                "usage_boundary": str(spec["usage_boundary"]),
                "owner_layer": str(spec.get("owner_layer") or "cognitive_review"),
                "owner_module": str(spec.get("owner_module") or "zservices/preflight/review_case_pack_service.py"),
                "rl_feedback_policy": str(spec.get("rl_feedback_policy") or "forbid_direct_feedback"),
            }
        )
    return references, missing


def build_responsibility_split_summary() -> list[JsonDict]:
    return [
        {
            "responsibility_layer": str(item.get("responsibility_layer") or ""),
            "summary": str(item.get("summary") or ""),
            "primary_sources": [str(source) for source in _as_list(item.get("primary_sources")) if str(source)],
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
    weekly_governance: Mapping[str, object] | None,
    market_env_validation: Mapping[str, object] | None,
) -> JsonDict:
    weekly_payload = _as_dict(weekly_governance)
    market_env_payload = _as_dict(market_env_validation)
    weekly_results = _as_dict(weekly_payload.get("results"))
    weekly_validation = _as_dict(weekly_results.get("market_env_validation"))
    validation_summary = _as_dict(weekly_validation.get("summary"))
    validation_inputs = _as_dict(market_env_payload.get("inputs"))
    market_breadth_crosscheck = _as_dict(weekly_results.get("market_breadth_crosscheck")) or _as_dict(
        market_env_payload.get("market_breadth_confirmation")
    )
    stable_env_shadow_summary = _as_dict(weekly_results.get("stable_env_shadow_summary"))
    feature_contract = _as_dict(validation_inputs.get("feature_contract"))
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
            market_env_payload.get("generated_at_utc")
            or ""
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
        "market_breadth_crosscheck": market_breadth_crosscheck,
        "stable_env_shadow_summary": stable_env_shadow_summary,
    }


def _resolve_as_of_date(plan_root: Path, as_of_date: str | None) -> str:
    if as_of_date:
        return str(as_of_date)
    candidates = (
        sorted(
            [
                p.name
                for p in plan_root.iterdir()
                if p.is_dir() and resolve_workflow_visible_formal_team_plan_path(p) is not None
            ]
        )
        if plan_root.exists()
        else []
    )
    if not candidates:
        raise FileNotFoundError(f"trader_plan_root_empty:{plan_root}")
    return str(candidates[-1])


def _formal_plan_path(plan_root: Path, as_of_date: str) -> Path:
    plan_dir = plan_root / str(as_of_date)
    current = resolve_current_formal_team_plan_path(plan_dir)
    if current is not None:
        return current
    visible = resolve_workflow_visible_formal_team_plan_path(plan_dir)
    return visible if visible is not None else plan_dir / "trading_plan_final.json"


def _pick_preferred_horizon(results: Mapping[str, object]) -> int:
    available: set[int] = set()
    for key in results:
        try:
            available.add(int(str(key).split("__")[-1]))
        except (TypeError, ValueError, OverflowError):
            continue
    for candidate in (60, 20, 5):
        if candidate in available:
            return candidate
    return min(available) if available else 0


def _summarize_offline_eval(offline_eval: Mapping[str, object]) -> JsonDict:
    results = _as_dict(offline_eval.get("results"))
    preferred_horizon = _pick_preferred_horizon(results)
    per_trader: dict[str, JsonDict] = {}
    for key, value in results.items():
        if not isinstance(value, dict) or not str(key).endswith(f"__{preferred_horizon}"):
            continue
        trader = str(value.get("trader_type") or str(key).split("__")[0])
        candidate_governed = _as_dict(value.get("candidate_governed"))
        candidate = _as_dict(value.get("candidate"))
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
    trade_gate: Mapping[str, object],
    diagnostics: Mapping[str, object],
    trader_evidence: Mapping[str, object],
    offline_eval_summary: Mapping[str, object],
    paper_feedback: Mapping[str, object] | None,
    regime_hint: Mapping[str, object] | None,
    held_action_score_report: Mapping[str, object] | None,
) -> list[JsonDict]:
    hypotheses: list[JsonDict] = []
    if not bool(trade_gate.get("trade_enabled", True)):
        hypotheses.append(
            {
                "code": "trade_gate_blocked",
                "confidence": "high",
                "evidence": [str(trade_gate.get("reason") or "trade_gate_disabled")],
            }
        )
    risk_block_evidence: list[str] = []
    risk_hard_limits = _as_dict(diagnostics.get("risk_hard_limits"))
    risk_hard_limits_status = str(risk_hard_limits.get("status") or "").strip().lower()
    if risk_hard_limits_status and risk_hard_limits_status != "ok":
        risk_block_evidence.append(f"diagnostics.risk_hard_limits.status={risk_hard_limits_status}")
    trade_gate_reason = str(trade_gate.get("reason") or "").strip()
    if trade_gate_reason and ("risk_hard_limits" in trade_gate_reason or "risk_block" in trade_gate_reason):
        risk_block_evidence.append(f"trade_gate.reason={trade_gate_reason}")
    seat_state_by_trader = _as_dict(trader_evidence.get("seat_state_snapshot_summary_by_trader"))
    for seat_id, feedback_row in seat_state_by_trader.items():
        if not isinstance(feedback_row, dict):
            continue
        constraints = [str(x) for x in _as_list(feedback_row.get("constraints_applied")) if str(x)]
        evidence_source_summary = _as_dict(feedback_row.get("evidence_source_summary"))
        evidence_status = str(
            evidence_source_summary.get("risk_hard_limits_status") or ""
        ).strip().lower()
        if "global_risk_blocked" in constraints or (evidence_status and evidence_status != "ok"):
            risk_block_evidence.append(
                f"seat_state_snapshot_summary_by_trader.{seat_id}=constraints:{','.join(constraints) or 'none'}|risk_hard_limits_status:{evidence_status or 'missing'}"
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
    per_trader = _as_dict(offline_eval_summary.get("per_trader"))
    negatives = [
        item
        for item in per_trader.values()
        if isinstance(item, dict) and _json_float_or_raise(item.get("candidate_governed_total_return")) < 0.0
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
    similar_days = _as_list(regime_hint.get("similar_days")) if isinstance(regime_hint, dict) else []
    if similar_days:
        first = similar_days[0]
        if isinstance(first, dict) and _as_float(first.get("probability_market_top1_probability")) >= 0.6:
            hypotheses.append(
                {
                    "code": "similar_history_probability_market_high_confidence",
                    "confidence": "low",
                    "evidence": [
                        str(first.get("trade_date") or ""),
                        str(first.get("probability_market_top1") or "probability_distribution_missing"),
                    ],
                }
            )
    held_report = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    held_summary = _as_dict(held_report.get("summary"))
    held_per_trader = _as_dict(held_report.get("per_trader"))
    held_action_count = _json_int_or_raise(held_summary.get("held_action_count"))
    reduce_exit_count = 0
    keep_add_count = 0
    pressured_traders: list[str] = []
    for trader_type, node in held_per_trader.items():
        if not isinstance(node, dict):
            continue
        action_counts = _as_dict(node.get("action_hint_counts"))
        reduce_count = _json_int_or_raise(action_counts.get("reduce"))
        exit_count = _json_int_or_raise(action_counts.get("exit"))
        keep_count = _json_int_or_raise(action_counts.get("keep"))
        add_count = _json_int_or_raise(action_counts.get("add_candidate"))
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
) -> JsonDict:
    plan_root = Path(plan_root)
    out_root = Path(output_root) if output_root is not None else _default_output_root()
    review_root = out_root / "review"
    out_last = review_root / "review_case_pack_last.json"
    out_hist_dir = review_root / "review_case_pack_history"

    resolved_as_of = _resolve_as_of_date(plan_root=plan_root, as_of_date=as_of_date)
    plan_path = _formal_plan_path(plan_root, resolved_as_of)
    plan_payload = _try_read_json(plan_path)
    if not isinstance(plan_payload, dict):
        raise FileNotFoundError(f"formal_team_plan_missing:{plan_path}")
    plan_desc = describe_workflow_plan_file(plan_path.name)

    brief, brief_path = _try_read_runtime_json_with_path(
        relative_path=Path("trading_plan_brief_last.json"),
        preferred_root=out_root,
    )
    regime_hint, regime_hint_path = _try_read_runtime_json_with_path(
        relative_path=Path("market_env_regime_similarity_last.json"),
        preferred_root=out_root,
    )
    market_env_validation = _try_read_json(_RUNTIME_ROOT / "market_env_validation_last.json")
    offline_eval_path = _RUNTIME_ROOT / "current_fair25d_unavailable.json"
    try:
        from zservices.trading.trading_plan_generation_service import (
            resolve_current_research_fair25d_evidence,
        )

        fair25d_source = resolve_current_research_fair25d_evidence(
            as_of_date=resolved_as_of,
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            evaluation_target_source="formal_current",
            horizon=25,
            primary_reason="review_case_pack",
        )
        candidate = Path(str(fair25d_source.get("offline_eval_report_path") or ""))
        if str(fair25d_source.get("status") or "") == "ok" and candidate.is_file():
            offline_eval_path = candidate
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        pass
    offline_eval = (
        _as_dict(fair25d_source.get("offline_eval_payload"))
        if str(fair25d_source.get("status") or "") == "ok"
        else _try_read_json(offline_eval_path)
    )
    promotion_evidence = _try_read_json(_RUNTIME_ROOT / "promotion_evidence_last.json")
    paper_feedback = _try_read_json(_RUNTIME_ROOT / "paper_trading_feedback_last.json")
    weekly_governance = _try_read_json(_RUNTIME_ROOT / "weekly_governance_review_last.json")
    stock_selection_quality, stock_selection_quality_path = _try_read_runtime_json_with_path(
        relative_path=Path("stock_selection_quality_last.json"),
        preferred_root=out_root,
    )
    team_seat_budget, team_seat_budget_path = _try_read_runtime_json_with_path(
        relative_path=Path("team_seat_budget_last.json"),
        preferred_root=out_root,
    )
    filtered_team_seat_budget = filter_formal_team_snapshot_payload(
        key="team_seat_budget",
        payload=team_seat_budget,
        loaded_path=team_seat_budget_path,
    )
    team_seat_budget = dict(filtered_team_seat_budget) if isinstance(filtered_team_seat_budget, dict) else None

    brief_payload = _as_dict(brief)
    promotion_evidence_payload = _as_dict(promotion_evidence)
    paper_feedback_payload = _as_dict(paper_feedback)
    weekly_governance_payload = _as_dict(weekly_governance)
    trading_plan = _as_dict(plan_payload.get("trading_plan"))
    diagnostics = _as_dict(plan_payload.get("diagnostics"))
    formal_position_sizing = _as_dict(diagnostics.get("position_sizing"))
    formal_exit_policy = _as_dict(diagnostics.get("exit_policy"))
    trader_evidence = _as_dict(plan_payload.get("trader_evidence"))
    trade_gate = _as_dict(plan_payload.get("trade_gate"))
    orders = _as_list(trading_plan.get("orders"))
    offline_eval_summary = _summarize_offline_eval(offline_eval) if isinstance(offline_eval, dict) else {"status": "missing"}
    promotion_recommendation = _as_dict(promotion_evidence_payload.get("recommendation"))
    weekly_results = _as_dict(weekly_governance_payload.get("results"))
    analysis_appendix_references, analysis_appendix_missing = _build_analysis_appendix_references(preferred_root=out_root)
    distribution_t_track_formal_pre_review, distribution_t_track_formal_pre_review_path = _try_read_runtime_json_with_path(
        relative_path=Path("research") / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        preferred_root=out_root,
    )
    distribution_phase5_gate_review, distribution_phase5_gate_review_path = _try_read_runtime_json_with_path(
        relative_path=Path("research") / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        preferred_root=out_root,
    )
    held_action_score_report, held_action_score_report_path = _try_read_runtime_json_with_path(
        relative_path=HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        preferred_root=out_root,
    )
    held_action_formal_candidate_evidence, held_action_formal_candidate_evidence_path = _try_read_runtime_json_with_path(
        relative_path=Path("tmp") / "held_action_formal_candidate_evidence_last.json",
        preferred_root=out_root,
    )
    held_quality_for_team_gate_shadow_raw, held_quality_for_team_gate_shadow_path = _try_read_runtime_json_with_path(
        relative_path=Path("tmp") / "held_quality_for_team_gate_shadow_last.json",
        preferred_root=out_root,
    )
    held_quality_for_team_gate_shadow = build_held_quality_for_team_gate_shadow_summary(
        held_quality_for_team_gate_shadow_raw
    )
    team_gate_context = build_team_gate_context_summary(
        None,
        team_seat_budget,
    )

    out: JsonDict = {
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
            "formal_team_plan": plan_path.as_posix(),
            "formal_team_plan_role": str(plan_desc.get("role") or ""),
            "formal_team_plan_label": str(plan_desc.get("display_label") or ""),
            "trading_plan_brief_last": brief_path.as_posix() if brief_path is not None else None,
            "market_env_regime_similarity_last": regime_hint_path.as_posix() if regime_hint_path is not None else None,
            "current_fair25d_offline_eval": offline_eval_path.as_posix() if isinstance(offline_eval, dict) else None,
            "promotion_evidence_last": (_RUNTIME_ROOT / "promotion_evidence_last.json").as_posix() if isinstance(promotion_evidence, dict) else None,
            "paper_trading_feedback_last": (_RUNTIME_ROOT / "paper_trading_feedback_last.json").as_posix() if isinstance(paper_feedback, dict) else None,
            "weekly_governance_review_last": (_RUNTIME_ROOT / "weekly_governance_review_last.json").as_posix() if isinstance(weekly_governance, dict) else None,
            "formal_position_sizing_diagnostics": (
                f"{plan_path.as_posix()}#diagnostics.position_sizing"
                if formal_position_sizing
                else None
            ),
            "formal_exit_policy_diagnostics": (
                f"{plan_path.as_posix()}#diagnostics.exit_policy"
                if formal_exit_policy
                else None
            ),
            "stock_selection_quality_last": (
                stock_selection_quality_path.as_posix()
                if stock_selection_quality_path is not None and isinstance(stock_selection_quality, dict)
                else None
            ),
            "team_seat_budget_last": (
                team_seat_budget_path.as_posix()
                if team_seat_budget_path is not None and isinstance(team_seat_budget, dict)
                else None
            ),
            "distribution_t_track_formal_pre_review_last": (
                distribution_t_track_formal_pre_review_path.as_posix()
                if distribution_t_track_formal_pre_review_path is not None
                and isinstance(distribution_t_track_formal_pre_review, dict)
                else None
            ),
            "distribution_phase5_gate_review_last": (
                distribution_phase5_gate_review_path.as_posix()
                if distribution_phase5_gate_review_path is not None
                and isinstance(distribution_phase5_gate_review, dict)
                else None
            ),
            "held_action_formal_candidate_evidence_last": (
                held_action_formal_candidate_evidence_path.as_posix()
                if held_action_formal_candidate_evidence_path is not None
                and isinstance(held_action_formal_candidate_evidence, dict)
                else None
            ),
            "held_quality_for_team_gate_shadow_last": (
                held_quality_for_team_gate_shadow_path.as_posix()
                if held_quality_for_team_gate_shadow_path is not None
                and isinstance(held_quality_for_team_gate_shadow_raw, dict)
                else None
            ),
        },
        "market_plan_summary": {
            "market_env": diagnostics.get("market_env") if isinstance(diagnostics.get("market_env"), dict) else {},
            "trade_gate": trade_gate,
            "team_weights": _as_dict(brief_payload.get("team_weights")),
        },
        "selected_targets_summary": {
            "orders_count": int(len(orders)),
            "orders_summary": _as_dict(brief_payload.get("orders_summary")),
            "focus_targets": _build_focus_targets_from_formal_plan(
                plan_payload=plan_payload,
                limit=3,
            ),
        },
        "realized_outcome_summary": {
            "offline_eval": offline_eval_summary,
            "paper_feedback": _as_dict(paper_feedback_payload.get("summary")) or {"status": "missing"},
        },
        "execution_and_constraint_summary": {
            "executable_orders": _as_dict(diagnostics.get("executable_orders")),
            "team_account_exposure": _as_dict(diagnostics.get("team_account_exposure")),
            "contract_validation": _as_dict(diagnostics.get("contract_validation")),
        },
        "governance_summary": {
            "promotion_recommendation": promotion_recommendation,
            "current_market_env_governance_summary": _build_governance_market_env_summary(
                weekly_governance=weekly_governance,
                market_env_validation=market_env_validation,
            ),
            "responsibility_split_summary": build_responsibility_split_summary(),
            "weekly_action_items": _as_list(weekly_results.get("action_items")),
            "trader_style_snapshot": _as_dict(weekly_results.get("trader_style_snapshot")),
            "distribution_phase5_gate_review": build_distribution_phase5_gate_review_summary(
                distribution_phase5_gate_review
            ),
            "distribution_t_track_formal_pre_review": build_distribution_t_track_formal_pre_review_summary(
                distribution_t_track_formal_pre_review
            ),
            "held_quality_for_team_gate_shadow": held_quality_for_team_gate_shadow,
            "team_gate_context": team_gate_context if isinstance(team_gate_context, dict) else {"status": "missing"},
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
    "build_responsibility_split_summary",
    "generate_review_case_pack_report",
    "resolve_cognitive_evidence_mode",
    "resolve_cognitive_issue_contract",
]
