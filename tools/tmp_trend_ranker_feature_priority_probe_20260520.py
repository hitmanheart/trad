"""
文件路径：tools/tmp_trend_ranker_feature_priority_probe_20260520.py
文件名：tmp_trend_ranker_feature_priority_probe_20260520.py
文件职责：固化 trend 正式 ranker 的特征重要性、关键字段在实际 feature_cols 中的存在情况，
并与 selector mismatch 证据并排输出，服务于 trend raw ranker 最小修题设计。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from strategies.stock_selector import create_stock_selector
from zservices.trading.team_gate_long_window_compare_service import _build_selection_runner_context

REGISTRY_PATH = Path("runtime_data/stock_selector_registry__global.json")
MISMATCH_PATH = Path("runtime_data/tmp/trend_selector_rank_mismatch_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_ranker_feature_priority_probe_20260520.json")
TRADER = "trend"

KEY_FEATURES = [
    "relative_strength_20d",
    "volume_ratio_10d",
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "trend_persistence_10d",
    "return_20d",
    "return_10d",
    "ma_spread_5_20",
    "ma_spread_20_60",
    "structure_pullback_quality",
    "structure_distribution_risk_score",
    "market_env_prob_trend_up",
    "market_env_prob_trend_down",
    "pb",
    "total_mv_log",
    "avg_amount_60d",
    "atr_20d",
]


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def main() -> int:
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    current = dict(registry.get("current") or {})
    metadata = dict(current.get("metadata") or {})
    trend_registry_meta = dict((metadata.get("per_trader_overrides") or {}).get(TRADER) or {})

    ctx = _build_selection_runner_context(trace_id="trend_ranker_feature_priority_probe_20260520")
    selector = create_stock_selector(dict(getattr(ctx, "selector_config", {}) or {}), data_manager=ctx.data_manager)
    payload = selector._load_lgbm_ranker_model(TRADER)  # noqa: SLF001
    if not isinstance(payload, dict):
        raise RuntimeError("missing_trend_lgbm_payload")

    model = payload["model"]
    feature_cols = [str(col) for col in list(payload.get("feature_cols") or []) if str(col)]
    importances = getattr(model, "feature_importances_", None)
    if importances is None:
        importances = model.booster_.feature_importance()
    importance_pairs = sorted(
        [(str(col), float(val)) for col, val in zip(feature_cols, list(importances), strict=True)],
        key=lambda item: float(item[1]),
        reverse=True,
    )
    importance_rank = {name: idx + 1 for idx, (name, _value) in enumerate(importance_pairs)}
    importance_map = {name: float(value) for name, value in importance_pairs}

    mismatch_payload = json.loads(MISMATCH_PATH.read_text(encoding="utf-8"))
    mismatch_summary = dict(mismatch_payload.get("summary") or {})

    out = {
        "schema_version": "trend_ranker_feature_priority_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "trader": TRADER,
        "model_version_id": str(current.get("version_id") or ""),
        "registry_feature_scope_id": str(trend_registry_meta.get("feature_scope_id") or ""),
        "registry_feature_scope_signature": str(trend_registry_meta.get("feature_scope_signature") or ""),
        "payload_feature_count": int(len(feature_cols)),
        "top_feature_importances": [
            {"feature": str(name), "importance": float(value), "rank": idx + 1}
            for idx, (name, value) in enumerate(importance_pairs[:30])
        ],
        "key_feature_presence": [
            {
                "feature": str(name),
                "present_in_payload_feature_cols": bool(name in set(feature_cols)),
                "importance_rank": int(importance_rank[name]) if name in importance_rank else None,
                "importance": _safe_float(importance_map.get(name)),
            }
            for name in KEY_FEATURES
        ],
        "mismatch_summary": {
            "missed_good_group": dict(mismatch_summary.get("missed_good_group") or {}),
            "selected_group": dict(mismatch_summary.get("selected_group") or {}),
            "top_feature_diffs_missed_good_vs_selected": list(
                mismatch_summary.get("top_feature_diffs_missed_good_vs_selected") or []
            ),
        },
        "method_note": (
            "本 probe 只固化 trend ranker 本体的重要性读法与关键字段存在情况；"
            "用于支持 selector/raw ranker 最小修题，不替代正式 compare。"
        ),
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace('\\', '/'), "feature_count": len(feature_cols)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
