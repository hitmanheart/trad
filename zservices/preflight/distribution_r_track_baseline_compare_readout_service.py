"""
文件路径：zservices/preflight/distribution_r_track_baseline_compare_readout_service.py
文件名：distribution_r_track_baseline_compare_readout_service.py
文件职责：
- 为 `fix-yj-1 -> P2-R1` 生成 R轨 baseline vs candidate 的只读对比读板；
- 读取 `distribution_r_track_isolated_training_result_readout + trader_rl_incumbent_registry`，比较开/不开 R 轨的同窗结果；
- 只写 research-only latest/history，不接正式 RL observation/reward/action/label/serving。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from zservices.preflight.distribution_risk_shared_loader import (
    normalize_iso_date,
    prune_history,
    resolve_runtime_latest_or_history_payload,
    safe_write_json,
    try_read_json,
    utc_now_iso,
    utc_now_stamp,
)

SCHEMA_VERSION = "distribution_r_track_baseline_compare_readout_v1"
PRODUCER_VERSION = "distribution_r_track_baseline_compare_readout_service_v1"
DEFAULT_RUNTIME_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "research" / "distribution_r_track"
DEFAULT_HISTORY_KEEP = 30
BASELINE_REGISTRY_PATH = Path("runtime_data") / "trader_rl_incumbent_registry.json"
BOOTSTRAP_REGISTRY_PATH = Path("runtime_data") / "trader_rl_bootstrap_incumbent_registry.json"
EXPECTED_TRADERS = ("stable", "trend", "opportunistic", "explorer")
MIN_MULTI_SEED_COUNT = 2
MIN_LONG_WINDOW_DAYS = 120


def _safe_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _coerce_float(value: object) -> float | None:
    try:
        if value is None or value == "":
            return None
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed != parsed:
        return None
    return float(parsed)


def _load_registry_payload(path: Path) -> dict[str, Any]:
    payload = try_read_json(path)
    return payload if isinstance(payload, dict) else {}


def _coerce_positive_int(value: object) -> int | None:
    try:
        if value is None or value == "":
            return None
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if parsed > 0 else None


def _build_candidate_evidence_summary(
    *,
    candidate_payload: dict[str, Any],
    candidate_by_trader: dict[str, Any],
    candidate_first_pass: dict[str, Any],
) -> dict[str, Any]:
    requested_traders = [
        str(item)
        for item in _safe_list(candidate_first_pass.get("requested_traders"))
        if str(item or "").strip()
    ]
    completed_traders = [
        str(item)
        for item in _safe_list(candidate_first_pass.get("completed_traders"))
        if str(item or "").strip()
    ]
    effective_traders = requested_traders or [str(item) for item in candidate_by_trader.keys() if str(item).strip()]
    trader_seed_counts: dict[str, int] = {}
    recent_horizon_window_days_by_trader: dict[str, int] = {}
    for trader in effective_traders:
        card = _safe_dict(candidate_by_trader.get(trader))
        seed_list = [int(item) for item in _safe_list(card.get("seed_list")) if _coerce_positive_int(item) is not None]
        trader_seed_counts[str(trader)] = int(len(seed_list))
        metrics = _safe_dict(card.get("metrics"))
        recent_days = _coerce_positive_int(metrics.get("recent_horizon_window_days"))
        if recent_days is not None:
            recent_horizon_window_days_by_trader[str(trader)] = recent_days
    seed_counts = list(trader_seed_counts.values())
    min_seed_count = min(seed_counts) if seed_counts else 0
    long_window_values = list(recent_horizon_window_days_by_trader.values())
    min_recent_horizon_window_days = min(long_window_values) if long_window_values else None
    all_four_traders_completed = all(trader in completed_traders for trader in EXPECTED_TRADERS)
    multi_seed_ready = bool(effective_traders) and all(
        int(trader_seed_counts.get(trader) or 0) >= MIN_MULTI_SEED_COUNT for trader in effective_traders
    )
    long_window_ready = (
        min_recent_horizon_window_days is not None and int(min_recent_horizon_window_days) >= MIN_LONG_WINDOW_DAYS
    )
    evidence_gaps: list[str] = []
    if not all_four_traders_completed:
        evidence_gaps.append("candidate_trader_scope_incomplete")
    if not multi_seed_ready:
        evidence_gaps.append("candidate_multi_seed_insufficient")
    if not long_window_ready:
        evidence_gaps.append("candidate_long_window_scope_missing")
    return {
        "requested_traders": effective_traders,
        "completed_traders": completed_traders,
        "expected_traders": list(EXPECTED_TRADERS),
        "all_four_traders_completed": all_four_traders_completed,
        "trader_seed_counts": trader_seed_counts,
        "min_seed_count": int(min_seed_count),
        "multi_seed_ready": multi_seed_ready,
        "recent_horizon_window_days_by_trader": recent_horizon_window_days_by_trader,
        "min_recent_horizon_window_days": min_recent_horizon_window_days,
        "long_window_ready": long_window_ready,
        "evidence_gaps": evidence_gaps,
        "candidate_review_status": str(_safe_dict(candidate_payload.get("review_summary")).get("review_status") or ""),
    }


def _metric_delta(candidate: float | None, baseline: float | None) -> float | None:
    if candidate is None or baseline is None:
        return None
    return float(candidate - baseline)


def _metric_better(
    *,
    metric_name: str,
    candidate: float | None,
    baseline: float | None,
) -> bool | None:
    if candidate is None or baseline is None:
        return None
    if metric_name in {"profitability_after_fee", "risk_adjusted_return_mean", "win_rate_mean"}:
        return bool(candidate >= baseline)
    if metric_name == "max_drawdown_mean":
        return bool(candidate >= baseline)
    if metric_name == "turnover_cost_ratio":
        return bool(candidate <= baseline)
    return None


def _build_trader_compare_row(
    *,
    trader: str,
    candidate_card: dict[str, Any],
    baseline_card: dict[str, Any],
    baseline_source: str,
) -> dict[str, Any]:
    candidate_metrics = _safe_dict(candidate_card.get("metrics"))
    baseline_metrics = _safe_dict(baseline_card.get("summary"))
    deltas = {
        key: _metric_delta(_coerce_float(candidate_metrics.get(key)), _coerce_float(baseline_metrics.get(key)))
        for key in ("profitability_after_fee", "risk_adjusted_return_mean", "max_drawdown_mean", "win_rate_mean", "turnover_cost_ratio")
    }
    better_flags = {
        key: _metric_better(
            metric_name=key,
            candidate=_coerce_float(candidate_metrics.get(key)),
            baseline=_coerce_float(baseline_metrics.get(key)),
        )
        for key in deltas
    }
    compared_metrics = [value for value in better_flags.values() if value is not None]
    better_count = int(sum(1 for value in better_flags.values() if value is True))
    worse_count = int(sum(1 for value in better_flags.values() if value is False))
    if not compared_metrics:
        verdict = "baseline_missing"
    elif better_count >= 3:
        verdict = "candidate_better"
    elif worse_count >= 3:
        verdict = "candidate_worse"
    else:
        verdict = "mixed"
    baseline_available = bool(baseline_card)
    return {
        "trader_type": trader,
        "baseline_available": baseline_available,
        "baseline_source": baseline_source,
        "candidate_metrics": {
            "profitability_after_fee": _coerce_float(candidate_metrics.get("profitability_after_fee")),
            "risk_adjusted_return_mean": _coerce_float(candidate_metrics.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _coerce_float(candidate_metrics.get("max_drawdown_mean")),
            "win_rate_mean": _coerce_float(candidate_metrics.get("win_rate_mean")),
            "turnover_cost_ratio": _coerce_float(candidate_metrics.get("turnover_cost_ratio")),
        },
        "baseline_metrics": {
            "profitability_after_fee": _coerce_float(baseline_metrics.get("profitability_after_fee")),
            "risk_adjusted_return_mean": _coerce_float(baseline_metrics.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _coerce_float(baseline_metrics.get("max_drawdown_mean")),
            "win_rate_mean": _coerce_float(baseline_metrics.get("win_rate_mean")),
            "turnover_cost_ratio": _coerce_float(baseline_metrics.get("turnover_cost_ratio")),
        },
        "delta_metrics": deltas,
        "better_flags": better_flags,
        "better_count": better_count,
        "worse_count": worse_count,
        "verdict": verdict,
        "summary_line": (
            "candidate 在多数指标上优于基线"
            if verdict == "candidate_better"
            else "candidate 在多数指标上弱于基线"
            if verdict == "candidate_worse"
            else "candidate 与基线呈混合表现"
            if verdict == "mixed"
            else "基线缺失，无法比较"
        ),
    }


def generate_distribution_r_track_baseline_compare_readout(
    *,
    runtime_root: str | Path = DEFAULT_RUNTIME_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    runtime_root_path = Path(runtime_root)
    output_root_path = Path(output_root)
    out_last = output_root_path / "distribution_r_track_baseline_compare_readout_last.json"
    out_hist_dir = output_root_path / "distribution_r_track_baseline_compare_readout_history"
    target_date = normalize_iso_date(as_of_date)

    candidate_payload, candidate_path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root_path / "research" / "distribution_r_track",
        stem="distribution_r_track_isolated_training_result_readout",
        as_of_date=target_date,
    )
    candidate_payload = _safe_dict(candidate_payload)
    candidate_by_trader = _safe_dict(candidate_payload.get("by_trader"))
    candidate_first_pass = _safe_dict(candidate_payload.get("first_pass_result_summary"))
    evidence_summary = _build_candidate_evidence_summary(
        candidate_payload=candidate_payload,
        candidate_by_trader=candidate_by_trader,
        candidate_first_pass=candidate_first_pass,
    )
    registry_payload = _load_registry_payload(runtime_root_path / BASELINE_REGISTRY_PATH.name)
    bootstrap_payload = _load_registry_payload(runtime_root_path / BOOTSTRAP_REGISTRY_PATH.name)
    incumbents = _safe_dict(registry_payload.get("incumbents"))
    bootstrap_incumbents = _safe_dict(bootstrap_payload.get("incumbents"))

    trader_order = [
        str(item)
        for item in _safe_list(candidate_first_pass.get("requested_traders"))
        if str(item or "").strip()
    ]
    if not trader_order:
        trader_order = [str(item) for item in candidate_by_trader.keys() if str(item).strip()]
    if not trader_order:
        trader_order = [str(item) for item in incumbents.keys() if str(item).strip()]

    compare_rows: list[dict[str, Any]] = []
    baseline_missing_traders: list[str] = []
    candidate_better_count = 0
    candidate_worse_count = 0
    mixed_count = 0
    for trader in trader_order:
        candidate_card = _safe_dict(candidate_by_trader.get(trader))
        baseline_card = _safe_dict(incumbents.get(trader))
        baseline_source = BASELINE_REGISTRY_PATH.as_posix()
        if not baseline_card:
            baseline_card = _safe_dict(bootstrap_incumbents.get(trader))
            baseline_source = BOOTSTRAP_REGISTRY_PATH.as_posix()
        row = _build_trader_compare_row(
            trader=trader,
            candidate_card=candidate_card,
            baseline_card=baseline_card,
            baseline_source=baseline_source if baseline_card else "",
        )
        compare_rows.append(row)
        if row["verdict"] == "candidate_better":
            candidate_better_count += 1
        elif row["verdict"] == "candidate_worse":
            candidate_worse_count += 1
        elif row["verdict"] == "mixed":
            mixed_count += 1
        else:
            baseline_missing_traders.append(trader)

    baseline_available_count = int(sum(1 for row in compare_rows if bool(row.get("baseline_available"))))
    baseline_missing_count = int(len(compare_rows) - baseline_available_count)
    all_baseline_available = baseline_missing_count == 0 and bool(compare_rows)
    if not candidate_payload:
        status = "missing_candidate_readout"
        review_status = "missing_candidate_readout"
        summary_line = "缺少 R轨隔离训练结果读板，无法生成开/不开 R 的对比。"
    elif not registry_payload and not bootstrap_payload:
        status = "missing_baseline_registry"
        review_status = "missing_baseline_registry"
        summary_line = "缺少正式 baseline registry，无法生成开/不开 R 的对比。"
    elif all_baseline_available:
        status = "ready_for_manual_baseline_compare_review"
        review_status = "ready_for_manual_baseline_compare_review"
        if bool(evidence_summary.get("all_four_traders_completed")) and bool(evidence_summary.get("multi_seed_ready")):
            summary_line = "R轨 baseline vs candidate 对比已就绪，4 trader 与多 seed 证据均已具备，可人工复核开/不开 R 的同窗差异。"
        elif bool(evidence_summary.get("all_four_traders_completed")):
            summary_line = "R轨 baseline vs candidate 对比已就绪，4 trader 已齐，但多 seed 仍偏薄；当前更适合先看同窗差异，再决定是否继续补样本。"
        else:
            summary_line = "R轨 baseline vs candidate 对比已就绪，但 trader 覆盖仍不完整；当前更适合作为补样本前的只读差异参考。"
    else:
        status = "partial_baseline_compare_ready"
        review_status = "partial_baseline_compare_ready"
        summary_line = "R轨对比已生成，但 baseline registry 覆盖不全，暂不宜直接作为正式决策依据。"

    effective_date = normalize_iso_date(
        candidate_payload.get("as_of_date")
        or target_date
    )
    payload = {
        "schema_version": SCHEMA_VERSION,
        "producer_version": PRODUCER_VERSION,
        "generated_at": utc_now_iso(),
        "status": status,
        "track_id": "r_track",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": "research_only/baseline_compare",
        "claim_boundary": "baseline_vs_candidate_readout_only",
        "as_of_date": effective_date,
        "review_summary": {
            "review_status": review_status,
            "ready_for_manual_review": bool(candidate_payload and compare_rows),
            "summary_line": summary_line,
            "blocking_reasons": (
                ["candidate_readout_missing"]
                if not candidate_payload
                else ["baseline_registry_missing"]
                if not registry_payload and not bootstrap_payload
                else ["baseline_registry_partial"]
                if not all_baseline_available
                else []
            ),
            "evidence_gaps": list(evidence_summary.get("evidence_gaps") or []),
        },
        "compare_scope": {
            "candidate_readout_path": candidate_path or "",
            "baseline_registry_path": BASELINE_REGISTRY_PATH.as_posix(),
            "bootstrap_registry_path": BOOTSTRAP_REGISTRY_PATH.as_posix(),
            "traders_compared": trader_order,
        },
        "summary": {
            "candidate_trader_count": int(len(candidate_by_trader)),
            "baseline_available_trader_count": baseline_available_count,
            "baseline_missing_trader_count": baseline_missing_count,
            "candidate_better_count": candidate_better_count,
            "candidate_worse_count": candidate_worse_count,
            "candidate_mixed_count": mixed_count,
            "all_baseline_available": all_baseline_available,
        },
        "candidate_evidence_summary": evidence_summary,
        "compare_rows": compare_rows,
        "input_sources": {
            "distribution_r_track_isolated_training_result_readout": candidate_path or "",
            "trader_rl_incumbent_registry": BASELINE_REGISTRY_PATH.as_posix(),
            "trader_rl_bootstrap_incumbent_registry": BOOTSTRAP_REGISTRY_PATH.as_posix(),
        },
        "formal_consumers": [],
        "ready_for_training_run": False,
        "ready_for_runtime_profile": False,
        "ready_for_formal_promotion": False,
        "must_not_read_as": [
            "formal_rl_promotion_decision",
            "formal_rl_cutover",
            "formal_incumbent_registry_write",
            "formal_serving_snapshot_publish",
        ],
        "next_actions": [
            "先人工看 compare_rows，再判断 R 轨是否具备推进正式链的条件。",
            "若 4 trader 已齐但 multi-seed 仍不足，则优先补第二轮以上 seed，再讨论是否推进正式链。",
            "若 baseline 缺失，则先补齐 baseline registry，再讨论是否允许正式接线。",
        ],
        "artifacts": {},
    }
    if write:
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_hist_dir.as_posix(),
        }
        safe_write_json(out_last, payload)
        safe_write_json(out_hist_dir / f"{effective_date or 'unknown'}__{utc_now_stamp()}.json", payload)
        prune_history(out_hist_dir, int(history_keep))
    return payload


__all__ = [
    "BASELINE_REGISTRY_PATH",
    "BOOTSTRAP_REGISTRY_PATH",
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RUNTIME_ROOT",
    "PRODUCER_VERSION",
    "SCHEMA_VERSION",
    "generate_distribution_r_track_baseline_compare_readout",
]
