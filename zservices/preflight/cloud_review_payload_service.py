"""
文件路径：zservices/preflight/cloud_review_payload_service.py
文件名：cloud_review_payload_service.py
文件职责：
- 只读复用认知层正式产物，构造供云端 AI / 新窗口分析使用的统一输入载荷；
- 当前仅做本地 facts-only 打包，不触网、不调用任何外部 AI 服务；
- 默认输出到 `runtime_data/test/review/cloud_review_payload_last.json`，避免污染正式 latest。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from typing import Mapping

from zservices.preflight.formal_evidence_summary_service import build_formal_evidence_summary
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH

SCHEMA_VERSION = "cloud_review_payload_v1"
_RUNTIME_ROOT = Path("runtime_data")
_RUNTIME_TEST_DIR = "test"
_RUNTIME_TMP_DIR = "tmp"
_RUNTIME_REVIEW_DIR = "review"
DEFAULT_OUTPUT_ROOT = _RUNTIME_ROOT / _RUNTIME_TEST_DIR
DEFAULT_INPUT_ROOT = _RUNTIME_ROOT
DEFAULT_PROMPT_PATH = Path("config") / "prompts" / "cloud_review_reasoning_v1.json"
_SCENE_CATALOG: tuple[dict[str, str], ...] = (
    {
        "scene": "governance_case",
        "label": "治理案卷复盘",
        "description": "看这次正式案卷为什么赚钱/没赚钱、卡在哪。",
        "default_producer_task_type": "review_case_pack",
        "trigger_mode": "auto_and_manual",
    },
    {
        "scene": "live_plan_case",
        "label": "正式计划/执行案卷",
        "description": "看正式计划已经有了以后，是不是执行层把赚钱机会漏掉了。",
        "default_producer_task_type": "live_plan_case",
        "trigger_mode": "manual",
    },
    {
        "scene": "training_post_eval",
        "label": "训练后复盘",
        "description": "看这轮 RL 训练值不值得继续投入。",
        "default_producer_task_type": "training_post_eval",
        "trigger_mode": "auto_and_manual",
    },
    {
        "scene": "paper_trading_window",
        "label": "纸面交易窗口复盘",
        "description": "看最近一段模拟交易是否真的开始稳定有效。",
        "default_producer_task_type": "paper_trading_window",
        "trigger_mode": "auto_and_manual",
    },
    {
        "scene": "live_trading_window",
        "label": "真实交易窗口复盘",
        "description": "看最近一段真钱交易整体为什么赚/亏。",
        "default_producer_task_type": "live_trading_window",
        "trigger_mode": "manual",
    },
)
_SUPPORTED_REVIEW_SCENES = {str(item["scene"]) for item in _SCENE_CATALOG}
_SCENE_DEFAULTS: dict[str, dict[str, str]] = {
    "governance_case": {
        "evidence_level": "mixed",
        "window_type": "single_case",
        "scene_label": "治理案卷复盘",
    },
    "live_plan_case": {
        "evidence_level": "real",
        "window_type": "single_case",
        "scene_label": "正式计划/执行案卷",
    },
    "training_post_eval": {
        "evidence_level": "offline_eval",
        "window_type": "post_training_eval",
        "scene_label": "训练后复盘",
    },
    "paper_trading_window": {
        "evidence_level": "paper",
        "window_type": "rolling_window",
        "scene_label": "纸面交易窗口复盘",
    },
    "live_trading_window": {
        "evidence_level": "real",
        "window_type": "rolling_window",
        "scene_label": "真实交易窗口复盘",
    },
}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _artifact_paths(input_root: Path) -> dict[str, Path]:
    return {
        "review_case_pack": input_root / _RUNTIME_REVIEW_DIR / "review_case_pack_last.json",
        "review_memory": input_root / _RUNTIME_REVIEW_DIR / "review_memory_last.json",
        "strategy_quality": input_root / _RUNTIME_REVIEW_DIR / "strategy_quality_last.json",
        "stock_selection_quality": input_root / "stock_selection_quality_last.json",
        "style_fit_shadow_report": input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        "held_action_score_report": input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        "stock_selection_quality_weekly_rollup": input_root / "stock_selection_quality_weekly_rollup_last.json",
        "stock_selection_quality_regime_slice": input_root / "stock_selection_quality_regime_slice_last.json",
        "stock_selection_factor_governance": input_root / "stock_selection_factor_governance_last.json",
        "trading_plan_brief": input_root / "trading_plan_brief_last.json",
        "market_env_regime_similarity": input_root / "market_env_regime_similarity_last.json",
    }


def _formal_evidence_paths(input_root: Path) -> dict[str, Path]:
    return {
        "trading_plan_offline_eval": input_root / "trading_plan_offline_eval_last.json",
        "promotion_evidence": input_root / "promotion_evidence_last.json",
    }


def _scene_artifact_paths(input_root: Path) -> dict[str, Path]:
    return {
        "rl_high_budget_training_last": input_root / _RUNTIME_TMP_DIR / "rl_high_budget_training_last.json",
        "rl_manual_compat_training_last": input_root / _RUNTIME_TMP_DIR / "rl_manual_compat_training_last.json",
        "rl_training_batch_last": input_root / _RUNTIME_TMP_DIR / "rl_training_batch_last.json",
        "distribution_r_track_isolated_training_result_readout_last": input_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json",
        "paper_trading_last": input_root / "paper_trading_last.json",
        "paper_auto_evolution_last": input_root / "paper_active" / "paper_auto_evolution_last.json",
        "training_history": input_root / "training_history.json",
    }


def _select_training_post_eval_artifact(scene_artifacts: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    for key in (
        "rl_training_batch_last",
        "rl_manual_compat_training_last",
        "rl_high_budget_training_last",
    ):
        payload = scene_artifacts.get(key)
        if isinstance(payload, dict):
            return payload, key
    return {}, ""


def _batch_request_purposes(batch_obj: Mapping[str, Any] | None) -> set[str]:
    results = (
        batch_obj.get("results_by_trader_type")
        if isinstance(batch_obj, Mapping) and isinstance(batch_obj.get("results_by_trader_type"), dict)
        else {}
    )
    purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        purpose = str(meta.get("request_purpose") or "").strip().lower()
        if purpose:
            purposes.add(purpose)
    return purposes


def _formal_batch_priority(batch_obj: Mapping[str, Any] | None) -> int:
    purposes = _batch_request_purposes(batch_obj)
    if "periodic_scratch_challenger" in purposes:
        return 0
    if "same_pool_paired_control" in purposes:
        return 3
    if any(purpose.endswith("_same_day_current_formal_baseline_evidence") for purpose in purposes):
        return 2
    if purposes:
        return 1
    return 1


def _select_preferred_formal_training_batch(input_root: Path, latest_payload: dict[str, Any] | None) -> dict[str, Any] | None:
    batch_dir = input_root / _RUNTIME_TMP_DIR / "rl_training_batch"
    candidates: list[tuple[int, float, Path, dict[str, Any]]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            payload = _try_read_json(path)
            if not isinstance(payload, dict):
                continue
            if str(payload.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_formal_batch_priority(payload), mtime, path, payload))
    if isinstance(latest_payload, dict):
        selected_path = input_root / _RUNTIME_TMP_DIR / "rl_training_batch_last.json"
        selected_payload = dict(latest_payload)
        if candidates:
            candidates.sort(key=lambda item: (item[0], -item[1]))
            best_priority, _, best_path, best_payload = candidates[0]
            latest_priority = _formal_batch_priority(latest_payload)
            if best_priority < latest_priority:
                selected_path = best_path
                selected_payload = dict(best_payload)
        selected_payload["_report_path"] = str(selected_path.as_posix())
        return selected_payload
    if candidates:
        candidates.sort(key=lambda item: (item[0], -item[1]))
        _, _, best_path, best_payload = candidates[0]
        payload = dict(best_payload)
        payload["_report_path"] = str(best_path.as_posix())
        return payload
    return None


def _load_prompt_contract(prompt_path: Path) -> dict[str, Any]:
    payload = _try_read_json(prompt_path)
    if not isinstance(payload, dict):
        raise FileNotFoundError(f"cloud_review_prompt_missing:{prompt_path.as_posix()}")
    return payload


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _extract_metrics_compact(raw: object) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    if not metrics:
        return {}
    success = bool(metrics.get("success"))
    out: dict[str, Any] = {"success": success}
    if not success:
        reason = str(metrics.get("reason") or raw.get("reason") or "").strip()
        if reason:
            out["reason"] = reason
        return out
    for key in (
        "total_return",
        "sharpe_ratio",
        "max_drawdown",
        "win_rate",
        "profit_factor",
        "trade_count",
        "volatility",
    ):
        value = metrics.get(key)
        if _is_number(value):
            out[key] = value
    return out


def _extract_delta_summary(*, left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    left_metrics = left.get("metrics") if isinstance(left.get("metrics"), dict) else {}
    right_metrics = right.get("metrics") if isinstance(right.get("metrics"), dict) else {}
    for key, name in (("total_return", "delta_total_return"), ("sharpe_ratio", "delta_sharpe_ratio")):
        left_value = left_metrics.get(key)
        right_value = right_metrics.get(key)
        if _is_number(left_value) and _is_number(right_value):
            out[name] = float(left_value) - float(right_value)
    return out


def _build_offline_eval_compact(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    results = raw.get("results") if isinstance(raw.get("results"), dict) else {}
    if not results:
        return None
    grouped: dict[str, dict[int, dict[str, Any]]] = {}
    for item in results.values():
        if not isinstance(item, dict):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        horizon_raw = item.get("horizon")
        if not trader_type or not isinstance(horizon_raw, int):
            continue
        grouped.setdefault(trader_type, {})[int(horizon_raw)] = item
    if not grouped:
        return None
    preferred_horizons = (60, 20, 5)
    by_trader: dict[str, Any] = {}
    for trader_type, horizon_map in sorted(grouped.items()):
        selected_horizon = next((item for item in preferred_horizons if item in horizon_map), max(horizon_map))
        row = horizon_map.get(selected_horizon) or {}
        baselines = row.get("baselines") if isinstance(row.get("baselines"), dict) else {}
        candidate = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
        equal_weight = baselines.get("equal_weight") if isinstance(baselines.get("equal_weight"), dict) else {}
        governed = row.get("candidate_governed") if isinstance(row.get("candidate_governed"), dict) else {}
        compact_row: dict[str, Any] = {
            "horizon_used": selected_horizon,
            "window_start": str(row.get("window_start") or ""),
            "window_end": str(row.get("window_end") or raw.get("window_end") or ""),
        }
        if _is_number(row.get("plan_coverage_ratio")):
            compact_row["plan_coverage_ratio"] = row.get("plan_coverage_ratio")
        candidate_compact = _extract_metrics_compact(candidate)
        equal_weight_compact = _extract_metrics_compact(equal_weight)
        governed_compact = _extract_metrics_compact(governed)
        if candidate_compact:
            compact_row["candidate"] = candidate_compact
        if equal_weight_compact:
            compact_row["equal_weight"] = equal_weight_compact
        if governed_compact:
            compact_row["governed"] = governed_compact
        delta_candidate_vs_eq = _extract_delta_summary(left=candidate, right=equal_weight)
        if delta_candidate_vs_eq:
            compact_row["candidate_vs_equal_weight"] = delta_candidate_vs_eq
        delta_governed_vs_candidate = _extract_delta_summary(left=governed, right=candidate)
        if delta_governed_vs_candidate:
            compact_row["governed_vs_candidate"] = delta_governed_vs_candidate
        by_trader[trader_type] = compact_row
    summary_line = raw.get("summary")
    return {
        "window_end": str(raw.get("window_end") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "results_total": len(results),
        "summary_line": str(summary_line or "") if isinstance(summary_line, str) else "",
        "by_trader": by_trader,
    }


def _build_promotion_evidence_compact(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    recommendation = raw.get("recommendation") if isinstance(raw.get("recommendation"), dict) else {}
    profitability_gate = raw.get("profitability_gate") if isinstance(raw.get("profitability_gate"), dict) else {}
    execution_sanity = raw.get("execution_sanity") if isinstance(raw.get("execution_sanity"), dict) else {}
    rows = raw.get("rows") if isinstance(raw.get("rows"), list) else []
    compact_rows: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        compact_row: dict[str, Any] = {
            "trader_type": str(item.get("trader_type") or ""),
            "horizon_used": item.get("horizon_used"),
            "reason": str(item.get("reason") or ""),
        }
        for key in (
            "cand_ret",
            "eq_ret",
            "gov_ret",
            "cand_minus_eq_ret",
            "gov_minus_cand_ret",
            "gov_minus_eq_ret",
            "cand_fitness",
            "eq_fitness",
            "gov_fitness",
        ):
            value = item.get(key)
            if _is_number(value):
                compact_row[key] = value
        compact_rows.append(compact_row)
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    execution_summary = execution_sanity.get("summary") if isinstance(execution_sanity.get("summary"), dict) else {}
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "recommendation": {
            "status": str(recommendation.get("status") or ""),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in (recommendation.get("blockers") or []) if str(item or "").strip()],
        },
        "profitability_gate": {
            "status": str(profitability_gate.get("status") or ""),
            "reason": str(profitability_gate.get("reason") or ""),
        },
        "execution_sanity": {
            "status": str(execution_sanity.get("status") or ""),
            "orders_total": execution_summary.get("orders_total") if _is_number(execution_summary.get("orders_total")) else None,
            "orders_rejected": execution_summary.get("orders_rejected") if _is_number(execution_summary.get("orders_rejected")) else None,
            "cash_constrained_partial_fill": execution_summary.get("cash_constrained_partial_fill") if _is_number(execution_summary.get("cash_constrained_partial_fill")) else None,
            "top_rejection_reason_categories": execution_summary.get("top_rejection_reason_categories") if isinstance(execution_summary.get("top_rejection_reason_categories"), list) else [],
        },
        "summary": {
            "traders_total": summary.get("traders_total") if _is_number(summary.get("traders_total")) else None,
            "traders_with_governed": summary.get("traders_with_governed") if _is_number(summary.get("traders_with_governed")) else None,
            "avg_gov_minus_cand_ret": summary.get("avg_gov_minus_cand_ret") if _is_number(summary.get("avg_gov_minus_cand_ret")) else None,
        },
        "by_trader": compact_rows,
    }


def _build_formal_evidence_summary(*, input_root: Path) -> tuple[dict[str, Any], dict[str, str | None]]:
    return build_formal_evidence_summary(input_root=input_root)


def _build_scene_specific_checks(review_scene: str) -> list[str]:
    common = [
        "先看 formal_evidence_summary，再看 artifacts / scene_artifacts；若两者冲突，正式赚钱证据优先。",
        "若涉及 RL 减负，responsibility_layers_completion_overview / rl_step_c_next_apply_candidate 只作为决策过程和模块分工背景，不作为云端评审门禁。",
        "必须区分 real、paper、backfill、replay 的证据强弱，不能把弱证据包装成正式上线依据。",
        "若 formal_evidence_summary 缺失，也必须明确写出缺口，不能假装正式赚钱裁决已经存在。",
    ]
    normalized = str(review_scene or "").strip()
    if normalized == "training_post_eval":
        return common + [
            "必须先判断更像哪一类：上游选股弱、下游执行弱、风控/仓位治理弱、市场阶段失配；无法判断时才写 mixed_or_unknown。",
            "若 stock_selection_quality 仍有信息含量，但 offline_eval / promotion_evidence 失败，优先怀疑执行、风控或训练落地，不要直接否定上游选股。",
        ]
    if normalized == "paper_trading_window":
        return common + [
            "paper 只说明值得继续观察，不能直接当成 real 赚钱证据。",
            "若 paper 与 formal_evidence_summary 不一致，必须明确写出“目前仍未形成正式赚钱证明”。",
        ]
    if normalized == "governance_case":
        return common + [
            "先解释 recommendation.blockers、profitability_gate、execution_sanity，再回到 review_case_pack 补背景。",
        ]
    return common


def _build_analysis_request(as_of_date: str, review_scene: str) -> dict[str, Any]:
    return _build_analysis_request_with_evidence(
        as_of_date=as_of_date,
        review_scene=review_scene,
        formal_evidence_summary={},
    )


def _build_rootcause_order(formal_evidence_summary: dict[str, Any]) -> list[str]:
    profit_path = (
        formal_evidence_summary.get("profit_path")
        if isinstance(formal_evidence_summary.get("profit_path"), dict)
        else {}
    )
    aggregate = profit_path.get("aggregate") if isinstance(profit_path.get("aggregate"), dict) else {}
    order = ["formal_evaluation"]
    for key in (
        "upstream_selection_loss",
        "posterior_sizing_loss",
        "team_gate_loss",
        "execution_constraint_loss",
    ):
        if isinstance(aggregate.get(key), dict):
            order.append(key)
    order.append("cognitive_review")
    deduped: list[str] = []
    for item in order:
        if item not in deduped:
            deduped.append(item)
    return deduped


def _build_responsibility_split_hint(formal_evidence_summary: dict[str, Any]) -> dict[str, list[str]]:
    hint = {
        "formal_evaluation": ["offline_eval", "promotion_evidence"],
        "upstream_selection": [
            "stock_selection_quality",
            "style_fit_shadow_report",
            "held_action_score_report",
            "held_action_formal_candidate_evidence",
            "held_action_same_direction_assist_apply_candidate_compare",
            "held_action_h3_independent_override_readiness",
            "profit_path.aggregate.upstream_selection_loss",
        ],
        "posterior_sizing": ["position_sizing_posterior", "profit_path.aggregate.posterior_sizing_loss"],
        "team_gate": ["team_gate_context", "held_quality_for_team_gate_shadow", "profit_path.aggregate.team_gate_loss"],
        "execution_constraints": ["promotion_evidence.execution_sanity", "profit_path.aggregate.execution_constraint_loss"],
        "cognitive_review": ["review_case_pack", "review_memory", "strategy_quality"],
    }
    return {
        key: value
        for key, value in hint.items()
        if any(
            (
                name in {"offline_eval", "promotion_evidence"}
                and isinstance(formal_evidence_summary.get(name), dict)
            )
            or (
                name == "stock_selection_quality"
                and isinstance(formal_evidence_summary.get("stock_selection_quality"), dict)
            )
            or (
                name == "style_fit_shadow_report"
                and isinstance(formal_evidence_summary.get("style_fit_shadow_report"), dict)
            )
            or (
                name == "held_action_score_report"
                and isinstance(formal_evidence_summary.get("held_action_score_report"), dict)
            )
            or (
                name == "held_action_formal_candidate_evidence"
                and isinstance(formal_evidence_summary.get("held_action_formal_candidate_evidence"), dict)
            )
            or (
                name == "held_action_same_direction_assist_apply_candidate_compare"
                and isinstance(
                    formal_evidence_summary.get("held_action_same_direction_assist_apply_candidate_compare"),
                    dict,
                )
            )
            or (
                name == "held_action_h3_independent_override_readiness"
                and isinstance(
                    formal_evidence_summary.get("held_action_h3_independent_override_readiness"),
                    dict,
                )
            )
            or (
                name == "held_quality_for_team_gate_shadow"
                and isinstance(formal_evidence_summary.get("held_quality_for_team_gate_shadow"), dict)
            )
            or (
                name == "position_sizing_posterior"
                and isinstance(formal_evidence_summary.get("position_sizing_posterior"), dict)
            )
            or (
                name == "team_gate_context"
                and isinstance(formal_evidence_summary.get("team_gate_context"), dict)
            )
            or (
                name.startswith("profit_path")
                and isinstance(formal_evidence_summary.get("profit_path"), dict)
            )
            or name in {"review_case_pack", "review_memory", "strategy_quality"}
            for name in value
        )
    }


def _build_analysis_request_with_evidence(
    *,
    as_of_date: str,
    review_scene: str,
    formal_evidence_summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "goal": "基于正式只读事实，帮助分析本轮为什么赚钱/不赚钱，以及下一步最值得优先修什么。",
        "why_it_matters": "这样能减少重复犯错，把开发和调参时间优先花在更可能提升收益/降低回撤的地方。",
        "acceptance": [
            "结论必须引用本地事实来源，不能凭空猜故事。",
            "必须区分 real / paper / backfill / replay 的证据强弱。",
            "必须给出下一步最小可执行改进项，并说明看哪些指标验证是否有效。",
        ],
        "focus_questions": [
            "这次结果最主要的 1-3 个原因是什么？",
            "若涉及 RL 减负，当前决策过程由哪些模块或方法承接，是否只是只读边界、零行为字段瘦身，还是已经具备有界职责迁移证据？",
            "上游候选排序本身是否还有真实信息含量，还是问题主要发生在下游执行/训练层？",
            "最近真实周度与回放周度是否同向，还是出现了明显背离？",
            "哪些 lesson 在重复出现，是否已经形成长期模式？",
            "最近窗口最该优先修的错误类型是什么？",
            "如果要继续优化，最省心的下一步是什么？",
            "哪些结论还只是 backfill/replay 候选，不能直接上线？",
        ],
        "guardrails": [
            "只读分析，不得自动改正式交易计划、晋级结果或训练参数。",
            "不得把五层矩阵当前阶段收口误报成 RL 主线放权；云端反馈只帮助改进分析，不决定 RL 职责迁移是否推进。",
            "若证据只来自 backfill/replay，只能建议进入 paper 或真实验证。",
            "不得新造第二套评估指标，统一复用现有 SSOT。",
        ],
        "scene_specific_checks": _build_scene_specific_checks(review_scene),
        "evidence_priority": ["real", "paper", "backfill", "replay"],
        "rootcause_order": _build_rootcause_order(formal_evidence_summary),
        "responsibility_split_hint": _build_responsibility_split_hint(formal_evidence_summary),
        "as_of_date": str(as_of_date or ""),
    }


def _normalize_review_scene(raw: object) -> str:
    text = str(raw or "").strip()
    if text in _SUPPORTED_REVIEW_SCENES:
        return text
    return ""


def get_cloud_review_scene_catalog() -> list[dict[str, str]]:
    return [dict(item) for item in _SCENE_CATALOG]


def humanize_cloud_review_scene(scene: str) -> str:
    normalized = str(scene or "").strip()
    for item in _SCENE_CATALOG:
        if str(item.get("scene") or "") == normalized:
            return str(item.get("label") or normalized)
    return normalized or "unknown"


def describe_cloud_review_scene(scene: str) -> str:
    normalized = str(scene or "").strip()
    for item in _SCENE_CATALOG:
        if str(item.get("scene") or "") == normalized:
            return str(item.get("description") or "")
    return ""


def resolve_cloud_review_producer_task_type(scene: str) -> str:
    normalized = str(scene or "").strip()
    for item in _SCENE_CATALOG:
        if str(item.get("scene") or "") == normalized:
            return str(item.get("default_producer_task_type") or normalized)
    return normalized


def _load_training_history_compact(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return None
        latest_by_trader: dict[str, dict[str, Any]] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            if str(item.get("trainer") or "") != "trader_rl_runtime":
                continue
            trader = str(item.get("trader_type") or "").strip()
            if not trader:
                continue
            prev = latest_by_trader.get(trader)
            if prev is None or str(item.get("timestamp") or "") >= str(prev.get("timestamp") or ""):
                latest_by_trader[trader] = item
        if not latest_by_trader:
            return None
        compact_rows = []
        for trader, item in sorted(latest_by_trader.items()):
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            compact_rows.append(
                {
                    "trader_type": trader,
                    "timestamp": str(item.get("timestamp") or ""),
                    "status": str(item.get("status") or ""),
                    "run_id": str(item.get("run_id") or ""),
                    "manifest_path": str(item.get("manifest_path") or ""),
                    "design_version": str(metadata.get("design_version") or ""),
                    "reward_mode": str(metadata.get("reward_mode") or ""),
                    "observation_schema_version": str(metadata.get("observation_schema_version") or ""),
                }
            )
        return {
            "status": "ok",
            "trader_count": len(compact_rows),
            "latest_by_trader": compact_rows,
        }
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_training_batch_compact(path: Path) -> dict[str, Any] | None:
    payload = _select_preferred_formal_training_batch(path.parents[1], _try_read_json(path))
    if not isinstance(payload, dict):
        return None
    results_by_trader = (
        payload.get("results_by_trader_type")
        if isinstance(payload.get("results_by_trader_type"), dict)
        else {}
    )
    trader_types = [str(item) for item in list(payload.get("trader_types") or []) if str(item).strip()]
    completed_traders = [
        str(trader)
        for trader, node in results_by_trader.items()
        if isinstance(node, dict) and str(node.get("status") or "").strip().lower() == "done"
    ]
    cloud_review = (
        payload.get("cloud_review_training_post_eval")
        if isinstance(payload.get("cloud_review_training_post_eval"), dict)
        else {}
    )
    return {
        "status": str(payload.get("status") or ""),
        "batch_id": str(payload.get("batch_id") or ""),
        "mode": str(payload.get("mode") or ""),
        "started_at_utc": str(payload.get("started_at_utc") or ""),
        "finished_at_utc": str(payload.get("finished_at_utc") or ""),
        "trader_types": trader_types,
        "completed_traders": completed_traders,
        "cloud_review_training_post_eval": dict(cloud_review),
        "_report_path": str(payload.get("_report_path") or path.as_posix()),
    }


def _load_distribution_r_track_training_readout_compact(path: Path) -> dict[str, Any] | None:
    payload = _try_read_json(path)
    if not isinstance(payload, dict):
        return None
    first_pass = payload.get("first_pass_result_summary") if isinstance(payload.get("first_pass_result_summary"), dict) else {}
    return {
        "status": str(payload.get("status") or ""),
        "generated_at": str(payload.get("generated_at") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        "usage_boundary": str(payload.get("usage_boundary") or ""),
        "requested_traders": [
            str(item) for item in list(first_pass.get("requested_traders") or []) if str(item).strip()
        ],
        "completed_traders": [
            str(item) for item in list(first_pass.get("completed_traders") or []) if str(item).strip()
        ],
        "completed_trader_count": int(first_pass.get("completed_trader_count") or 0),
        "failed_trader_count": int(first_pass.get("failed_trader_count") or 0),
    }


def _is_later_iso(left: str, right: str) -> bool:
    left_text = str(left or "").strip()
    right_text = str(right or "").strip()
    if not left_text or not right_text:
        return False
    try:
        left_dt = datetime.fromisoformat(left_text.replace("Z", "+00:00"))
        right_dt = datetime.fromisoformat(right_text.replace("Z", "+00:00"))
        if left_dt.tzinfo is None:
            left_dt = left_dt.replace(tzinfo=timezone.utc)
        if right_dt.tzinfo is None:
            right_dt = right_dt.replace(tzinfo=timezone.utc)
        return left_dt > right_dt
    except ValueError:
        return left_text > right_text


def _infer_review_scene(
    *,
    requested_scene: str,
    producer_task_type: str,
    review_case_pack: dict[str, Any],
    scene_artifacts: dict[str, Any],
) -> str:
    if requested_scene:
        return requested_scene
    if producer_task_type == "paper_trading_window":
        return "paper_trading_window"
    if producer_task_type in {"rl_high_budget_training", "rl_manual_compat_training", "training_post_eval"}:
        return "training_post_eval"
    case_meta = review_case_pack.get("case_meta") if isinstance(review_case_pack.get("case_meta"), dict) else {}
    source_lane = str(case_meta.get("source_lane") or "").strip().lower()
    if source_lane == "paper" and isinstance(scene_artifacts.get("paper_trading_last"), dict):
        return "paper_trading_window"
    if source_lane == "real":
        return "governance_case"
    return "governance_case"


def _build_scene_metadata(
    *,
    review_scene: str,
    producer_task_type: str,
    as_of_date: str,
    review_case_pack: dict[str, Any],
    scene_artifacts: dict[str, Any],
) -> dict[str, Any]:
    defaults = _SCENE_DEFAULTS.get(review_scene) or _SCENE_DEFAULTS["governance_case"]
    case_meta = review_case_pack.get("case_meta") if isinstance(review_case_pack.get("case_meta"), dict) else {}
    source_lane = str(case_meta.get("source_lane") or "").strip().lower()
    evidence_level = str(defaults.get("evidence_level") or "mixed")
    if review_scene in {"governance_case", "live_plan_case", "live_trading_window"} and source_lane in {"real", "paper", "backfill", "replay"}:
        evidence_level = source_lane
    window_start = ""
    window_end = str(as_of_date or "")
    scene_context: dict[str, Any] = {
        "case_id": str(case_meta.get("case_id") or ""),
        "source_lane": source_lane,
    }
    model_context: dict[str, Any] = {}

    if review_scene == "training_post_eval":
        training_last, training_source_key = _select_training_post_eval_artifact(scene_artifacts)
        research_training = (
            scene_artifacts.get("distribution_r_track_isolated_training_result_readout_last")
            if isinstance(scene_artifacts.get("distribution_r_track_isolated_training_result_readout_last"), dict)
            else {}
        )
        training_history = scene_artifacts.get("training_history_latest") if isinstance(scene_artifacts.get("training_history_latest"), dict) else {}
        window_start = str(training_last.get("started_at_utc") or "")
        window_end = str(training_last.get("finished_at_utc") or as_of_date or "")
        training_source_path = str(
            training_last.get("_report_path")
            or (scene_artifacts.get("_paths") or {}).get(training_source_key)
            or ""
        )
        research_generated_at = str(research_training.get("generated_at") or "")
        research_is_newer = bool(research_training) and _is_later_iso(research_generated_at, window_end)
        scene_context.update(
            {
                "training_status": str(training_last.get("status") or ""),
                "training_tool": str(training_last.get("tool") or "run_rl_training_from_schedule"),
                "trader_types": list(training_last.get("trader_types") or []) if isinstance(training_last.get("trader_types"), list) else [],
                "completed_traders": list(training_last.get("completed_traders") or []),
                "training_report_path": training_source_path,
                "training_review_target": {
                    "source_key": training_source_key,
                    "source_path": training_source_path,
                    "source_boundary": "formal_training_batch_latest",
                    "summary_line": "training_post_eval 当前复盘对象是正式 RL batch latest；research-only 训练只作为旁路提示，不自动并入本场景结论。",
                },
            }
        )
        if research_training:
            scene_context["latest_research_training_hint"] = {
                "source_key": "distribution_r_track_isolated_training_result_readout_last",
                "source_path": str(
                    (scene_artifacts.get("_paths") or {}).get(
                        "distribution_r_track_isolated_training_result_readout_last"
                    )
                    or ""
                ),
                "generated_at": research_generated_at,
                "as_of_date": str(research_training.get("as_of_date") or ""),
                "status": str(research_training.get("status") or ""),
                "research_only": bool(research_training.get("research_only", True)),
                "formal_use_allowed": bool(research_training.get("formal_use_allowed", False)),
                "requested_traders": list(research_training.get("requested_traders") or []),
                "completed_traders": list(research_training.get("completed_traders") or []),
                "is_newer_than_reviewed_training": research_is_newer,
                "summary_line": "发现更新的 R轨 research-only 隔离训练结果；它不是本次 training_post_eval 的正式复盘对象。",
            }
        model_context["latest_training_by_trader"] = training_history.get("latest_by_trader") if isinstance(training_history.get("latest_by_trader"), list) else []
    elif review_scene == "paper_trading_window":
        paper_last = scene_artifacts.get("paper_trading_last") if isinstance(scene_artifacts.get("paper_trading_last"), dict) else {}
        pae_last = scene_artifacts.get("paper_auto_evolution_last") if isinstance(scene_artifacts.get("paper_auto_evolution_last"), dict) else {}
        window_start = str(paper_last.get("window_start") or "")
        window_end = str(paper_last.get("window_end") or as_of_date or "")
        scene_context.update(
            {
                "paper_status": str(paper_last.get("status") or ""),
                "paper_auto_evolution_status": str(pae_last.get("status") or ""),
                "paper_trading_path": str((scene_artifacts.get("_paths") or {}).get("paper_trading_last") or ""),
                "paper_auto_evolution_path": str((scene_artifacts.get("_paths") or {}).get("paper_auto_evolution_last") or ""),
            }
        )
    else:
        window_start = str(as_of_date or "")
        scene_context["case_meta_path"] = str((scene_artifacts.get("_paths") or {}).get("review_case_pack") or "")

    return {
        "review_scene": review_scene,
        "scene_label": str(defaults.get("scene_label") or review_scene),
        "evidence_level": evidence_level,
        "window_type": str(defaults.get("window_type") or ""),
        "window_start": window_start,
        "window_end": window_end,
        "producer_task_type": str(producer_task_type or ""),
        "scene_context": scene_context,
        "model_context": model_context,
    }


def generate_cloud_review_payload(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    prompt_path: str | Path = DEFAULT_PROMPT_PATH,
    review_scene: str | None = None,
    producer_task_type: str | None = None,
    write: bool = False,
) -> dict[str, Any]:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    prompt_path_obj = Path(prompt_path)
    out_last = output_root_path / _RUNTIME_REVIEW_DIR / "cloud_review_payload_last.json"
    out_hist_dir = output_root_path / _RUNTIME_REVIEW_DIR / "cloud_review_payload_history"

    artifact_paths = _artifact_paths(input_root_path)
    scene_paths = _scene_artifact_paths(input_root_path)
    formal_evidence_summary, formal_input_sources = _build_formal_evidence_summary(input_root=input_root_path)
    loaded: dict[str, dict[str, Any] | None] = {
        key: _try_read_json(path) for key, path in artifact_paths.items()
    }
    scene_artifacts: dict[str, Any] = {
        "rl_high_budget_training_last": _try_read_json(scene_paths["rl_high_budget_training_last"]),
        "rl_manual_compat_training_last": _try_read_json(scene_paths["rl_manual_compat_training_last"]),
        "rl_training_batch_last": _load_training_batch_compact(scene_paths["rl_training_batch_last"]),
        "distribution_r_track_isolated_training_result_readout_last": _load_distribution_r_track_training_readout_compact(
            scene_paths["distribution_r_track_isolated_training_result_readout_last"]
        ),
        "paper_trading_last": _try_read_json(scene_paths["paper_trading_last"]),
        "paper_auto_evolution_last": _try_read_json(scene_paths["paper_auto_evolution_last"]),
        "training_history_latest": _load_training_history_compact(scene_paths["training_history"]),
        "_paths": {key: path.as_posix() for key, path in scene_paths.items()},
    }
    required_keys = ("review_case_pack", "review_memory", "strategy_quality")
    missing_required = [key for key in required_keys if not isinstance(loaded.get(key), dict)]
    optional_missing = [
        key
        for key in (
            "stock_selection_quality",
            "style_fit_shadow_report",
            "held_action_score_report",
            "stock_selection_quality_weekly_rollup",
            "stock_selection_quality_regime_slice",
            "stock_selection_factor_governance",
            "trading_plan_brief",
            "market_env_regime_similarity",
        )
        if not isinstance(loaded.get(key), dict)
    ]

    review_case_pack = loaded.get("review_case_pack") if isinstance(loaded.get("review_case_pack"), dict) else {}
    case_meta = review_case_pack.get("case_meta") if isinstance(review_case_pack.get("case_meta"), dict) else {}
    as_of_date = str(
        case_meta.get("as_of_date")
        or review_case_pack.get("as_of_date")
        or ((loaded.get("review_memory") or {}) if isinstance(loaded.get("review_memory"), dict) else {}).get("as_of_date")
        or ((loaded.get("strategy_quality") or {}) if isinstance(loaded.get("strategy_quality"), dict) else {}).get("as_of_date")
        or ""
    )
    normalized_requested_scene = _normalize_review_scene(review_scene)
    normalized_producer_task_type = str(producer_task_type or "").strip()
    resolved_review_scene = _infer_review_scene(
        requested_scene=normalized_requested_scene,
        producer_task_type=normalized_producer_task_type,
        review_case_pack=review_case_pack,
        scene_artifacts=scene_artifacts,
    )
    scene_metadata = _build_scene_metadata(
        review_scene=resolved_review_scene,
        producer_task_type=normalized_producer_task_type or resolved_review_scene,
        as_of_date=as_of_date,
        review_case_pack=review_case_pack,
        scene_artifacts=scene_artifacts,
    )
    prompt_contract = _load_prompt_contract(prompt_path_obj)
    user_prompt_template = str(prompt_contract.get("user_prompt_template") or "")
    review_request = _build_analysis_request_with_evidence(
        as_of_date=as_of_date,
        review_scene=scene_metadata["review_scene"],
        formal_evidence_summary=formal_evidence_summary,
    )
    prompt_bundle = {
        "prompt_path": prompt_path_obj.as_posix(),
        "schema_version": str(prompt_contract.get("schema_version") or ""),
        "name": str(prompt_contract.get("name") or ""),
        "system_prompt": str(prompt_contract.get("system_prompt") or ""),
        "user_prompt": user_prompt_template.format(
            payload_json=json.dumps(
                {
                    "as_of_date": as_of_date,
                    "review_scene": scene_metadata["review_scene"],
                    "evidence_level": scene_metadata["evidence_level"],
                    "window_type": scene_metadata["window_type"],
                    "window_start": scene_metadata["window_start"],
                    "window_end": scene_metadata["window_end"],
                    "producer_task_type": scene_metadata["producer_task_type"],
                    "scene_context": scene_metadata["scene_context"],
                    "model_context": scene_metadata["model_context"],
                    "review_request": review_request,
                    "formal_evidence_summary": formal_evidence_summary,
                    "formal_input_sources": formal_input_sources,
                    "artifacts": {
                        key: value
                        for key, value in loaded.items()
                        if isinstance(value, dict)
                    },
                    "scene_artifacts": {
                        key: value
                        for key, value in scene_artifacts.items()
                        if key != "_paths" and isinstance(value, dict)
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if user_prompt_template
        else "",
    }

    payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not missing_required else "missing_required_inputs",
        "read_only": True,
        "input_root": input_root_path.as_posix(),
        "as_of_date": as_of_date,
        "review_scene": scene_metadata["review_scene"],
        "scene_label": scene_metadata["scene_label"],
        "evidence_level": scene_metadata["evidence_level"],
        "window_type": scene_metadata["window_type"],
        "window_start": scene_metadata["window_start"],
        "window_end": scene_metadata["window_end"],
        "producer_task_type": scene_metadata["producer_task_type"],
        "missing_required_inputs": missing_required,
        "missing_optional_inputs": optional_missing,
        "input_sources": {
            key: path.as_posix() if isinstance(loaded.get(key), dict) else None
            for key, path in artifact_paths.items()
        },
        "scene_context": scene_metadata["scene_context"],
        "model_context": scene_metadata["model_context"],
        "prompt_contract": {
            "prompt_path": prompt_bundle["prompt_path"],
            "schema_version": prompt_bundle["schema_version"],
            "name": prompt_bundle["name"],
        },
        "review_request": review_request,
        "prompt_bundle": prompt_bundle,
        "formal_evidence_summary": formal_evidence_summary,
        "formal_input_sources": formal_input_sources,
        "artifacts": {
            key: value
            for key, value in loaded.items()
            if isinstance(value, dict)
        },
        "scene_artifacts": {
            key: value
            for key, value in scene_artifacts.items()
            if key != "_paths" and isinstance(value, dict)
        },
        "scene_input_sources": {
            key: path
            for key, path in (scene_artifacts.get("_paths") or {}).items()
        },
    }
    if write:
        _safe_write_json(out_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(
            out_hist_dir / f"{as_of_date or 'unknown'}__{stamp}.json",
            payload,
        )
    return payload

__all__ = [
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_PROMPT_PATH",
    "describe_cloud_review_scene",
    "generate_cloud_review_payload",
    "get_cloud_review_scene_catalog",
    "humanize_cloud_review_scene",
    "resolve_cloud_review_producer_task_type",
]
