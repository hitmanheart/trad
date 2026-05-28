"""
文件路径：tools/tmp_trend_soft_gate_conditional_constraint_probe_20260520.py
文件名：tmp_trend_soft_gate_conditional_constraint_probe_20260520.py
文件职责：基于 trend 当前 soft gate 研究口径，验证一个更窄的 conditional constraint，
只抑制“高确认 + 低持续性 + 高波动”的前段票，评估 post-schema 12 窗口里的只读效果。
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import numpy as np

from tools.tmp_trend_candidate_generation_challenger_18d_probe_20260520 import (
    HORIZONS,
    _extract_eval_delta,
    _load_available_snapshot_days,
    _load_feature_frame,
    _run_one_policy,
)
from trad_data.stock_pool_factory import StockPoolManagerFactory
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context

TRADER = "trend"
POST_SCHEMA_CUTOFF = "2024-12-02"
INPUT_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_soft_gate_conditional_constraint_probe_20260520.json")


def _current_config() -> dict[str, Any]:
    return {
        "config_version_id": "cg_fix_fengge1_trend_challenger_soft_gate_probe_20260520",
        "min_return_20d": 0.02,
        "policy_weights": {
            "avg_amount_60d": 0.30,
            "return_20d": 1.05,
            "volatility_20d": -0.20,
            "trend_persistence_10d": 0.55,
            "amount_ratio_10v10": 0.18,
            "volume_ratio_10v10": 0.18,
            "energy_confirm_uptrend": 0.22,
            "energy_stall_risk": -0.20,
        },
        "contextual_zero_weight_gates": [
            {
                "target_weight_fields": [
                    "amount_ratio_10v10",
                    "volume_ratio_10v10",
                ],
                "conditions": [
                    {"field": "return_20d", "op": ">=", "value": 0.18},
                    {"field": "energy_stall_risk", "op": ">=", "value": 0.16},
                ],
            }
        ],
    }


def _conditional_constraint_config() -> dict[str, Any]:
    cfg = deepcopy(_current_config())
    cfg["config_version_id"] = "cg_fix_fengge1_trend_conditional_constraint_v1_20260520"
    cfg["contextual_zero_weight_gates"] = list(cfg.get("contextual_zero_weight_gates") or []) + [
        {
            "target_weight_fields": [
                "amount_ratio_10v10",
                "volume_ratio_10v10",
                "energy_confirm_uptrend",
            ],
            "conditions": [
                {"field": "energy_confirm_uptrend", "op": ">=", "value": 0.95},
                {"field": "trend_persistence_10d", "op": "<=", "value": 0.70},
                {"field": "volatility_20d", "op": ">=", "value": 0.050},
            ],
        }
    ]
    return cfg


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_float(value: Any) -> float:
    return float(value)


def _delta(row: dict[str, Any], field_name: str, horizon: int) -> dict[str, Any]:
    return _as_dict(_as_dict(row.get(field_name)).get(f"{horizon}d"))


def _summarize_delta_rows(rows: list[dict[str, Any]], field_name: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "window_count": int(len(rows)),
        "selected_changed_days": int(sum(1 for row in rows if bool(row.get("selected_changed")))),
        "candidate_changed_days": int(sum(1 for row in rows if bool(row.get("candidate_changed")))),
        "by_horizon": {},
        "by_bucket": {},
    }
    for horizon in HORIZONS:
        avg_deltas = [
            _safe_float(_delta(row, field_name, horizon).get("avg_delta"))
            for row in rows
            if _delta(row, field_name, horizon).get("avg_delta") is not None
        ]
        hit_deltas = [
            _safe_float(_delta(row, field_name, horizon).get("hit_delta"))
            for row in rows
            if _delta(row, field_name, horizon).get("hit_delta") is not None
        ]
        out["by_horizon"][f"{horizon}d"] = {
            "avg_delta_mean": _mean(avg_deltas),
            "hit_delta_mean": _mean(hit_deltas),
            "avg_better_days": int(sum(1 for value in avg_deltas if value > 0.0)),
            "hit_better_days": int(sum(1 for value in hit_deltas if value > 0.0)),
        }
    for bucket in sorted({str(row.get("formal_bucket_4_state") or "unknown") for row in rows}):
        scoped = [row for row in rows if str(row.get("formal_bucket_4_state") or "unknown") == bucket]
        bucket_summary: dict[str, Any] = {"count": int(len(scoped))}
        for horizon in HORIZONS:
            avg_deltas = [
                _safe_float(_delta(row, field_name, horizon).get("avg_delta"))
                for row in scoped
                if _delta(row, field_name, horizon).get("avg_delta") is not None
            ]
            bucket_summary[f"{horizon}d_avg_delta_mean"] = _mean(avg_deltas)
        out["by_bucket"][bucket] = bucket_summary
    return out


def main() -> int:
    existing_payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    windows = [
        dict(row)
        for row in list(existing_payload.get("rows") or [])
        if isinstance(row, dict) and str(row.get("date") or "") >= POST_SCHEMA_CUTOFF
    ]
    ctx = _build_selection_runner_context(trace_id="trend_soft_gate_conditional_constraint_probe_20260520")
    selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})

    factory = StockPoolManagerFactory.get_instance()
    spm = factory.get_stock_pool_manager(config_manager=None)
    if not spm.is_initialized:
        spm.initialize()

    snapshot_days = _load_available_snapshot_days()
    snapshot_index = {day: idx for idx, day in enumerate(snapshot_days)}
    snapshot_cache: dict[str, Any] = {}
    selector_cache: dict[str, Any] = {}

    conditional_cfg = _conditional_constraint_config()

    rows: list[dict[str, Any]] = []
    for meta in windows:
        date_key = str(meta["date"])
        feature_frame = _load_feature_frame(as_of_date=date_key, spm=spm, snapshot_cache=snapshot_cache)
        base = dict(meta.get("base") or {})
        current = dict(meta.get("challenger") or {})
        conditional = _run_one_policy(
            as_of_date=date_key,
            policy_config=conditional_cfg,
            feature_frame=feature_frame,
            ctx=ctx,
            selector_cfg=selector_cfg,
            selector_cache=selector_cache,
            snapshot_days=snapshot_days,
            snapshot_index=snapshot_index,
            snapshot_cache=snapshot_cache,
        )

        row: dict[str, Any] = {
            "date": date_key,
            "year": int(meta["year"]),
            "formal_bucket_4_state": str(meta["formal_bucket_4_state"]),
            "reason": str(meta["reason"]),
            "base": base,
            "current": current,
            "conditional": conditional,
            "candidate_changed": list(current.get("candidate_top20") or []) != list(conditional.get("candidate_top20") or []),
            "selected_changed": list(current.get("selected_top12") or []) != list(conditional.get("selected_top12") or []),
            "base_vs_current_selected_top12_delta": {},
            "base_vs_conditional_selected_top12_delta": {},
            "conditional_vs_current_selected_top12_delta": {},
            "base_vs_current_candidate_top20_delta": {},
            "base_vs_conditional_candidate_top20_delta": {},
            "conditional_vs_current_candidate_top20_delta": {},
        }
        for horizon in HORIZONS:
            key = f"{horizon}d"
            row["base_vs_current_selected_top12_delta"][key] = _extract_eval_delta(
                dict(base.get("selected_top12_eval") or {}),
                dict(current.get("selected_top12_eval") or {}),
                horizon=int(horizon),
            )
            row["base_vs_conditional_selected_top12_delta"][key] = _extract_eval_delta(
                dict(base.get("selected_top12_eval") or {}),
                dict(conditional.get("selected_top12_eval") or {}),
                horizon=int(horizon),
            )
            row["conditional_vs_current_selected_top12_delta"][key] = _extract_eval_delta(
                dict(current.get("selected_top12_eval") or {}),
                dict(conditional.get("selected_top12_eval") or {}),
                horizon=int(horizon),
            )
            row["base_vs_current_candidate_top20_delta"][key] = _extract_eval_delta(
                dict(base.get("candidate_top20_eval") or {}),
                dict(current.get("candidate_top20_eval") or {}),
                horizon=int(horizon),
            )
            row["base_vs_conditional_candidate_top20_delta"][key] = _extract_eval_delta(
                dict(base.get("candidate_top20_eval") or {}),
                dict(conditional.get("candidate_top20_eval") or {}),
                horizon=int(horizon),
            )
            row["conditional_vs_current_candidate_top20_delta"][key] = _extract_eval_delta(
                dict(current.get("candidate_top20_eval") or {}),
                dict(conditional.get("candidate_top20_eval") or {}),
                horizon=int(horizon),
            )
        rows.append(row)

    payload = {
        "schema_version": "trend_soft_gate_conditional_constraint_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "post_schema_cutoff": POST_SCHEMA_CUTOFF,
        "window_count": int(len(rows)),
        "current_config_version_id": str(existing_payload.get("challenger_candidate_generation_version_id") or ""),
        "conditional_config_version_id": str(conditional_cfg.get("config_version_id") or ""),
        "conditional_gate": list(conditional_cfg.get("contextual_zero_weight_gates") or [])[-1],
        "summary": {
            "base_vs_current_selected": _summarize_delta_rows(rows, "base_vs_current_selected_top12_delta"),
            "base_vs_conditional_selected": _summarize_delta_rows(rows, "base_vs_conditional_selected_top12_delta"),
            "conditional_vs_current_selected": _summarize_delta_rows(rows, "conditional_vs_current_selected_top12_delta"),
            "base_vs_current_candidate": _summarize_delta_rows(rows, "base_vs_current_candidate_top20_delta"),
            "base_vs_conditional_candidate": _summarize_delta_rows(rows, "base_vs_conditional_candidate_top20_delta"),
            "conditional_vs_current_candidate": _summarize_delta_rows(rows, "conditional_vs_current_candidate_top20_delta"),
        },
        "rows": rows,
    }
    OUTPUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(rows)},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
