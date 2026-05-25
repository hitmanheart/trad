#!/usr/bin/env python3
"""
文件路径：tools/rl_evaluation_p1_facts.py
文件名：rl_evaluation_p1_facts.py
文件职责：
- 为 RL 训练后的统一读板补充 P1 级 facts-only 结论：
  - baseline_delta（相对业务基线 / incumbent 的提升）
  - multi_window_consistency（多窗口稳定性）
  - cross_seed_consistency（跨 seed 稳定性）
- 当前定位：research-only helper（研究辅助脚本），用于训练解释，不是正式赚钱结论默认入口。
- 只读已有落盘事实，不改训练主链、不改正式放行逻辑。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_OFFLINE_EVAL_LAST_PATH = Path("runtime_data/trading_plan_offline_eval_last.json")
_OFFLINE_EVAL_HISTORY_DIR = Path("runtime_data/trading_plan_offline_eval_history")
_TRAINING_RUNS_ROOT = Path("runtime_data/training_runs")

_CROSS_SEED_STABLE_THRESHOLDS = {
    "profitability_after_fee_spread": 0.03,
    "trade_win_rate_spread": 0.03,
    "max_drawdown_spread": 0.03,
}
_VALID_COMPLETED_STATUSES = {"success", "completed"}


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected dict json: {path}")
    return obj


def _host_path_from_container_path(raw: str) -> Path:
    value = str(raw or "").strip()
    if value.startswith("/app/"):
        value = value[len("/app/") :]
    return Path(value)


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _fmt_signed(value: float | None, ndigits: int = 4) -> str:
    if value is None:
        return "-"
    return f"{float(value):+.{ndigits}f}"


def _extract_turnover_cost_ratio(evalm: dict[str, Any]) -> float | None:
    direct = _coerce_float(evalm.get("turnover_cost_ratio"))
    if direct is not None:
        return direct
    fees = evalm.get("cost_diagnostics") if isinstance(evalm.get("cost_diagnostics"), dict) else {}
    fee_ratio = (
        fees.get("estimated_fees_ratio_of_notional")
        if isinstance(fees.get("estimated_fees_ratio_of_notional"), dict)
        else {}
    )
    return _coerce_float(fee_ratio.get("realistic_with_min_commission"))


def _extract_profitability_after_fee(evalm: dict[str, Any]) -> float | None:
    payload = (
        evalm.get("profitability_after_fee_estimate")
        if isinstance(evalm.get("profitability_after_fee_estimate"), dict)
        else {}
    )
    return _coerce_float(payload.get("realistic_with_min_commission"))


def _load_manifest_metadata_from_result(result_node: dict[str, Any]) -> dict[str, Any]:
    raw = str(result_node.get("manifest_path") or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists():
        path = _host_path_from_container_path(raw)
    if not path.exists():
        return {}
    try:
        manifest = _read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return {}
    metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    return dict(metadata)


def build_baseline_delta(
    *,
    trader: str,
    result_node: dict[str, Any],
    offline_eval_last_path: Path = _OFFLINE_EVAL_LAST_PATH,
) -> dict[str, Any]:
    result = dict(result_node or {})
    promotion = result.get("promotion_decision") if isinstance(result.get("promotion_decision"), dict) else {}
    incumbent = (
        promotion.get("incumbent_compare_summary")
        if isinstance(promotion.get("incumbent_compare_summary"), dict)
        else {}
    )
    challenger = (
        promotion.get("challenger_compare_summary")
        if isinstance(promotion.get("challenger_compare_summary"), dict)
        else {}
    )
    out: dict[str, Any] = {
        "status": "partial",
        "equal_weight": {
            "status": "missing_offline_eval",
            "horizon_days": 20,
            "window_end": "",
            "facts_scope": "current_trading_plan_candidate_vs_equal_weight",
            "total_return_delta": None,
            "max_drawdown_delta": None,
            "turnover_delta": None,
            "trade_count_delta": None,
            "summary_line": "业务基线缺少 offline_eval_last，暂时无法判断当前交易计划相对 equal_weight 的差距。",
        },
        "incumbent": {
            "status": "no_incumbent_baseline",
            "source": "promotion_decision",
            "compare_score_delta": None,
            "profitability_mean_delta": None,
            "max_drawdown_mean_delta": None,
            "trade_win_rate_mean_delta": None,
            "turnover_cost_ratio_delta": None,
            "summary_line": "本轮没有可比较的 incumbent 训练基线。",
        },
    }

    if offline_eval_last_path.exists():
        try:
            offline_obj = _read_json(offline_eval_last_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            offline_obj = {}
        result_key = f"{str(trader)}__20"
        node = offline_obj.get("results", {}).get(result_key) if isinstance(offline_obj.get("results"), dict) else {}
        node = node if isinstance(node, dict) else {}
        candidate_metrics = (
            node.get("candidate", {}).get("metrics")
            if isinstance(node.get("candidate"), dict) and isinstance(node.get("candidate", {}).get("metrics"), dict)
            else {}
        )
        baselines = node.get("baselines") if isinstance(node.get("baselines"), dict) else {}
        equal_weight_metrics = (
            baselines.get("equal_weight", {}).get("metrics")
            if isinstance(baselines.get("equal_weight"), dict)
            and isinstance(baselines.get("equal_weight", {}).get("metrics"), dict)
            else {}
        )
        if candidate_metrics and equal_weight_metrics:
            candidate_total_return = _coerce_float(candidate_metrics.get("total_return"))
            equal_total_return = _coerce_float(equal_weight_metrics.get("total_return"))
            candidate_mdd = _coerce_float(candidate_metrics.get("max_drawdown"))
            equal_mdd = _coerce_float(equal_weight_metrics.get("max_drawdown"))
            candidate_trade_count = _coerce_float(candidate_metrics.get("trade_count"))
            equal_trade_count = _coerce_float(equal_weight_metrics.get("trade_count"))
            ew_total_return_delta = (
                float(candidate_total_return) - float(equal_total_return)
                if candidate_total_return is not None and equal_total_return is not None
                else None
            )
            ew_max_drawdown_delta = (
                float(candidate_mdd) - float(equal_mdd)
                if candidate_mdd is not None and equal_mdd is not None
                else None
            )
            ew_trade_count_delta = (
                float(candidate_trade_count) - float(equal_trade_count)
                if candidate_trade_count is not None and equal_trade_count is not None
                else None
            )
            out["equal_weight"] = {
                "status": "ready",
                "horizon_days": 20,
                "window_end": str(node.get("window_end") or offline_obj.get("window_end") or ""),
                "facts_scope": "current_trading_plan_candidate_vs_equal_weight",
                "total_return_delta": ew_total_return_delta,
                "max_drawdown_delta": ew_max_drawdown_delta,
                "turnover_delta": None,
                "trade_count_delta": ew_trade_count_delta,
                "summary_line": (
                    "当前交易计划近20日相对 equal_weight："
                    f"超额收益{_fmt_signed(ew_total_return_delta, 4)}，"
                    f"回撤差{_fmt_signed(ew_max_drawdown_delta, 4)}，"
                    f"成交笔数差{_fmt_signed(ew_trade_count_delta, 1)}。"
                ),
            }

    if challenger and incumbent:
        challenger_compare_score = _coerce_float(promotion.get("challenger_compare_score"))
        incumbent_compare_score = _coerce_float(promotion.get("incumbent_compare_score"))
        compare_score_delta = (
            float(challenger_compare_score) - float(incumbent_compare_score)
            if challenger_compare_score is not None and incumbent_compare_score is not None
            else None
        )
        profitability_delta = (
            float(_coerce_float(challenger.get("profitability_mean")) or 0.0)
            - float(_coerce_float(incumbent.get("profitability_mean")) or 0.0)
        )
        max_drawdown_delta = (
            float(_coerce_float(challenger.get("max_drawdown_mean")) or 0.0)
            - float(_coerce_float(incumbent.get("max_drawdown_mean")) or 0.0)
        )
        trade_win_rate_delta = (
            float(_coerce_float(challenger.get("trade_win_rate_mean")) or 0.0)
            - float(_coerce_float(incumbent.get("trade_win_rate_mean")) or 0.0)
        )
        turnover_cost_delta = (
            float(_coerce_float(challenger.get("turnover_cost_ratio")) or 0.0)
            - float(_coerce_float(incumbent.get("turnover_cost_ratio")) or 0.0)
        )
        out["incumbent"] = {
            "status": "ready",
            "source": "promotion_decision",
            "compare_score_delta": compare_score_delta,
            "profitability_mean_delta": profitability_delta,
            "max_drawdown_mean_delta": max_drawdown_delta,
            "trade_win_rate_mean_delta": trade_win_rate_delta,
            "turnover_cost_ratio_delta": turnover_cost_delta,
            "summary_line": (
                "本轮 challenger 相对 incumbent："
                f"compare_score{_fmt_signed(compare_score_delta, 4)}，"
                f"收益{_fmt_signed(profitability_delta, 4)}，"
                f"回撤差{_fmt_signed(max_drawdown_delta, 4)}，"
                f"换手成本差{_fmt_signed(turnover_cost_delta, 6)}。"
            ),
        }

    statuses = {str(out["equal_weight"].get("status")), str(out["incumbent"].get("status"))}
    out["status"] = "ready" if "ready" in statuses else "partial"
    out["summary_line"] = (
        f"{out['equal_weight']['summary_line']} {out['incumbent']['summary_line']}"
    ).strip()
    return out


def build_multi_window_consistency(
    *,
    trader: str,
    horizon_days: int = 20,
    history_dir: Path = _OFFLINE_EVAL_HISTORY_DIR,
) -> dict[str, Any]:
    if not history_dir.exists():
        return {
            "status": "insufficient_windows",
            "sample_windows": 0,
            "positive_window_ratio": None,
            "avg_delta_vs_equal_weight": None,
            "window_end_min": "",
            "window_end_max": "",
            "summary_line": "缺少 offline_eval_history，暂时无法判断多窗口稳定性。",
        }

    result_key = f"{str(trader)}__{int(horizon_days)}"
    latest_by_window_end: dict[str, dict[str, Any]] = {}
    for path in sorted(history_dir.glob("*.json")):
        try:
            obj = _read_json(path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        results = obj.get("results") if isinstance(obj.get("results"), dict) else {}
        node = results.get(result_key) if isinstance(results.get(result_key), dict) else {}
        if not isinstance(node, dict):
            continue
        baselines = node.get("baselines") if isinstance(node.get("baselines"), dict) else {}
        equal_weight = baselines.get("equal_weight") if isinstance(baselines.get("equal_weight"), dict) else {}
        candidate_metrics = node.get("candidate", {}).get("metrics") if isinstance(node.get("candidate"), dict) else {}
        equal_weight_metrics = equal_weight.get("metrics") if isinstance(equal_weight.get("metrics"), dict) else {}
        candidate_total_return = _coerce_float(candidate_metrics.get("total_return"))
        equal_weight_total_return = _coerce_float(equal_weight_metrics.get("total_return"))
        window_end = str(node.get("window_end") or obj.get("window_end") or "").strip()
        generated_at = str(obj.get("generated_at") or "")
        if candidate_total_return is None or equal_weight_total_return is None or not window_end:
            continue
        row = {
            "window_end": window_end,
            "generated_at": generated_at,
            "delta_vs_equal_weight": float(candidate_total_return) - float(equal_weight_total_return),
        }
        prev = latest_by_window_end.get(window_end)
        if prev is None or str(row["generated_at"]) >= str(prev.get("generated_at") or ""):
            latest_by_window_end[window_end] = row

    rows = sorted(latest_by_window_end.values(), key=lambda item: str(item.get("window_end") or ""))
    if len(rows) < 3:
        return {
            "status": "insufficient_windows",
            "sample_windows": len(rows),
            "positive_window_ratio": None,
            "avg_delta_vs_equal_weight": None,
            "window_end_min": str(rows[0]["window_end"]) if rows else "",
            "window_end_max": str(rows[-1]["window_end"]) if rows else "",
            "summary_line": f"可比较窗口仅 {len(rows)} 个，暂时不足以判断多窗口稳定性。",
        }

    deltas = [float(row["delta_vs_equal_weight"]) for row in rows]
    positive_ratio = sum(1 for value in deltas if value > 0.0) / float(len(deltas))
    avg_delta = sum(deltas) / float(len(deltas))
    status = "stable" if positive_ratio >= 0.55 and avg_delta > 0.0 else "unstable"
    return {
        "status": status,
        "sample_windows": len(rows),
        "positive_window_ratio": round(positive_ratio, 6),
        "avg_delta_vs_equal_weight": round(avg_delta, 6),
        "window_end_min": str(rows[0]["window_end"]),
        "window_end_max": str(rows[-1]["window_end"]),
        "summary_line": (
            f"近{len(rows)}个窗口里，相对 equal_weight 的胜率为 {positive_ratio:.1%}，"
            f"平均超额 {_fmt_signed(avg_delta, 4)}，结论={status}。"
        ),
    }


def build_cross_seed_consistency(
    *,
    trader: str,
    manifest_meta: dict[str, Any],
    training_runs_root: Path = _TRAINING_RUNS_ROOT,
) -> dict[str, Any]:
    if not training_runs_root.exists():
        return {
            "status": "insufficient_runs",
            "sample_runs": 0,
            "seed_list": [],
            "metric_spread": {},
            "summary_line": "缺少 training_runs 历史，暂时无法判断跨 seed 稳定性。",
        }

    signature = (
        manifest_meta.get("model_compatibility_signature")
        if isinstance(manifest_meta.get("model_compatibility_signature"), dict)
        else {}
    )
    current_obs = str(
        manifest_meta.get("observation_schema_version")
        or manifest_meta.get("observation_profile")
        or ""
    ).strip()
    current_feature_set = str(manifest_meta.get("feature_set_id") or "").strip()
    current_pack_id = str(manifest_meta.get("optimization_pack_id") or "").strip()
    current_training_mode = str(manifest_meta.get("training_mode") or "").strip()
    current_algo = str(signature.get("algo") or "").strip()

    latest_by_seed: dict[int, dict[str, Any]] = {}
    for manifest_path in sorted(training_runs_root.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            manifest = _read_json(manifest_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
            continue
        if str(manifest.get("status") or "").strip().lower() not in _VALID_COMPLETED_STATUSES:
            continue
        if str(manifest.get("trader_type") or "").strip() != str(trader):
            continue
        meta = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
        meta_signature = meta.get("model_compatibility_signature") if isinstance(meta.get("model_compatibility_signature"), dict) else {}
        if current_obs and str(meta.get("observation_schema_version") or "").strip() != current_obs:
            continue
        if current_feature_set and str(meta.get("feature_set_id") or "").strip() != current_feature_set:
            continue
        if current_pack_id and str(meta.get("optimization_pack_id") or "").strip() != current_pack_id:
            continue
        if current_training_mode and str(meta.get("training_mode") or "").strip() != current_training_mode:
            continue
        if current_algo and str(meta_signature.get("algo") or "").strip() != current_algo:
            continue
        seed_value = manifest.get("seed")
        if seed_value is None:
            seed_value = meta.get("seed")
        try:
            seed = int(seed_value)
        except (TypeError, ValueError, OverflowError):
            continue
        metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
        evalm = metrics.get("eval") if isinstance(metrics.get("eval"), dict) else {}
        row = {
            "seed": seed,
            "run_id": str(manifest.get("run_id") or ""),
            "manifest_path": str(manifest_path.as_posix()),
            "profitability_after_fee": _extract_profitability_after_fee(evalm),
            "trade_win_rate_mean": _coerce_float(evalm.get("trade_win_rate_mean")),
            "max_drawdown_mean": _coerce_float(evalm.get("max_drawdown_mean")),
        }
        if seed not in latest_by_seed:
            latest_by_seed[seed] = row

    rows = list(latest_by_seed.values())
    if len(rows) < 2:
        return {
            "status": "insufficient_runs",
            "sample_runs": len(rows),
            "seed_list": sorted(int(seed) for seed in latest_by_seed.keys()),
            "metric_spread": {},
            "summary_line": f"当前仅找到 {len(rows)} 个可比较 seed，暂时不足以判断跨 seed 稳定性。",
        }

    def _spread(key: str) -> float | None:
        values = [float(row[key]) for row in rows if _coerce_float(row.get(key)) is not None]
        if len(values) < 2:
            return None
        return max(values) - min(values)

    metric_spread = {
        "profitability_after_fee_spread": _spread("profitability_after_fee"),
        "trade_win_rate_spread": _spread("trade_win_rate_mean"),
        "max_drawdown_spread": _spread("max_drawdown_mean"),
    }
    status = "stable"
    for key, threshold in _CROSS_SEED_STABLE_THRESHOLDS.items():
        value = _coerce_float(metric_spread.get(key))
        if value is not None and float(value) > float(threshold):
            status = "unstable"
            break

    return {
        "status": status,
        "sample_runs": len(rows),
        "seed_list": sorted(int(seed) for seed in latest_by_seed.keys()),
        "metric_spread": {
            key: round(float(value), 6) if _coerce_float(value) is not None else None
            for key, value in metric_spread.items()
        },
        "summary_line": (
            f"跨 seed 样本 {len(rows)} 个，"
            f"扣费后收益 spread={_fmt_signed(_coerce_float(metric_spread.get('profitability_after_fee_spread')), 4)}，"
            f"交易胜率 spread={_fmt_signed(_coerce_float(metric_spread.get('trade_win_rate_spread')), 4)}，"
            f"回撤 spread={_fmt_signed(_coerce_float(metric_spread.get('max_drawdown_spread')), 4)}，"
            f"结论={status}。"
        ),
    }


def build_market_stage_fit_facts(
    *,
    baseline_delta: dict[str, Any],
    multi_window_consistency: dict[str, Any],
    cross_seed_consistency: dict[str, Any],
) -> dict[str, Any]:
    equal_weight = baseline_delta.get("equal_weight") if isinstance(baseline_delta.get("equal_weight"), dict) else {}
    current_delta = _coerce_float(equal_weight.get("total_return_delta"))
    multi_status = str(multi_window_consistency.get("status") or "").strip()
    cross_status = str(cross_seed_consistency.get("status") or "").strip()

    current_window_state = "unknown"
    if current_delta is not None:
        current_window_state = "positive" if float(current_delta) > 0.0 else "negative_or_flat"

    if current_window_state == "positive" and multi_status == "stable":
        stage_label = "当前阶段顺风"
    elif current_window_state == "positive" and multi_status in {"unstable", "insufficient_windows"}:
        stage_label = "当前阶段命中但泛化待观察"
    elif current_window_state == "negative_or_flat" and multi_status == "stable":
        stage_label = "长期有效但当前阶段承压"
    elif current_window_state == "negative_or_flat" and multi_status in {"unstable", "insufficient_windows"}:
        stage_label = "当前阶段不适配"
    else:
        stage_label = "阶段证据不足"

    robustness = "未知"
    if cross_status == "stable":
        robustness = "跨seed更稳"
    elif cross_status == "unstable":
        robustness = "跨seed易漂移"
    elif cross_status == "insufficient_runs":
        robustness = "跨seed证据不足"

    return {
        "status": "ready" if current_window_state != "unknown" or multi_status or cross_status else "insufficient_evidence",
        "current_window_state": current_window_state,
        "current_window_delta_vs_equal_weight": current_delta,
        "multi_window_state": multi_status or "unknown",
        "cross_seed_state": cross_status or "unknown",
        "stage_label": stage_label,
        "robustness_label": robustness,
        "summary_line": (
            f"{stage_label}："
            f"当前20日相对equal_weight={_fmt_signed(current_delta, 4)}；"
            f"多窗口={multi_status or 'unknown'}；"
            f"跨seed={cross_status or 'unknown'}；"
            f"{robustness}。"
        ),
    }


def build_plan_input_consistency_facts(
    *,
    trader: str,
    plan_root: Path | None = None,
) -> dict[str, Any]:
    from datetime import date as _date

    from zservices.trading.trading_plan_offline_evaluation_service import (
        _build_window_end_plan_input_consistency_snapshot,
        get_latest_plan_window_end,
    )

    resolved_plan_root = Path(plan_root) if plan_root is not None else (Path("reports") / "trader_plans")
    latest_window_end = str(get_latest_plan_window_end(plan_root=str(resolved_plan_root).replace("\\", "/")) or "").strip()
    if not latest_window_end:
        return {
            "status": "missing_plan_window",
            "window_end": "",
            "source": "filesystem(reports/trader_plans)",
            "stale_plan_inputs": False,
            "trader_status": "missing_plan_window",
            "global_status": "missing_plan_window",
            "stale_traders": [],
            "missing_metadata_keys": [],
            "mismatch_fields": [],
            "summary_line": "当前没有可检查的最新 trader plan，暂时无法判断 plan_input_consistency。",
        }

    snapshot = _build_window_end_plan_input_consistency_snapshot(
        plan_root=resolved_plan_root,
        window_end_day=_date.fromisoformat(latest_window_end),
        trader_types=["default", str(trader)],
    )
    by_trader = snapshot.get("by_trader") if isinstance(snapshot.get("by_trader"), dict) else {}
    trader_key = str(trader) if str(trader) in by_trader else "default" if "default" in by_trader else ""
    node = by_trader.get(trader_key) if isinstance(by_trader.get(trader_key), dict) else {}
    trader_status = str(node.get("status") or snapshot.get("status") or "unknown")
    global_status = str(snapshot.get("status") or "unknown")
    stale_traders = [str(x) for x in (snapshot.get("stale_traders") or []) if str(x).strip()]
    stale_plan_inputs = bool(snapshot.get("stale_plan_inputs"))
    return {
        "status": "ready",
        "window_end": str(latest_window_end),
        "source": "filesystem(reports/trader_plans)",
        "stale_plan_inputs": bool(stale_plan_inputs),
        "trader_status": trader_status,
        "global_status": global_status,
        "stale_traders": list(stale_traders),
        "missing_metadata_keys": list(node.get("missing_metadata_keys") or []),
        "mismatch_fields": list(node.get("mismatch_fields") or []),
        "summary_line": (
            f"最新 plan 窗口={latest_window_end}；"
            f"当前 trader={str(trader_key or trader)} 状态={trader_status}；"
            f"全局={global_status}；"
            f"stale_traders={','.join(stale_traders) if stale_traders else '-'}。"
        ),
    }


def build_rl_evaluation_p1_facts(
    *,
    trader: str,
    result_node: dict[str, Any],
    manifest_meta: dict[str, Any] | None = None,
    offline_eval_last_path: Path = _OFFLINE_EVAL_LAST_PATH,
    history_dir: Path = _OFFLINE_EVAL_HISTORY_DIR,
    training_runs_root: Path = _TRAINING_RUNS_ROOT,
) -> dict[str, Any]:
    current_result = dict(result_node or {})
    current_meta = dict(manifest_meta or {}) or _load_manifest_metadata_from_result(current_result)
    baseline_delta = build_baseline_delta(
        trader=trader,
        result_node=current_result,
        offline_eval_last_path=offline_eval_last_path,
    )
    multi_window = build_multi_window_consistency(
        trader=trader,
        horizon_days=20,
        history_dir=history_dir,
    )
    cross_seed = build_cross_seed_consistency(
        trader=trader,
        manifest_meta=current_meta,
        training_runs_root=training_runs_root,
    )
    plan_input_consistency = build_plan_input_consistency_facts(trader=trader)
    market_stage_fit = build_market_stage_fit_facts(
        baseline_delta=baseline_delta,
        multi_window_consistency=multi_window,
        cross_seed_consistency=cross_seed,
    )
    return {
        "baseline_delta": baseline_delta,
        "multi_window_consistency": multi_window,
        "cross_seed_consistency": cross_seed,
        "plan_input_consistency": plan_input_consistency,
        "market_stage_fit": market_stage_fit,
        "summary_line": (
            f"baseline={baseline_delta.get('status')}；"
            f"multi_window={multi_window.get('status')}；"
            f"cross_seed={cross_seed.get('status')}；"
            f"plan_inputs={plan_input_consistency.get('trader_status')}；"
            f"stage_fit={market_stage_fit.get('stage_label')}"
        ),
    }
