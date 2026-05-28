"""
文件路径：tools/tmp_trend_soft_gate_promote_scope_probe_20260520.py
文件名：tmp_trend_soft_gate_promote_scope_probe_20260520.py
文件职责：基于已完成的 trend soft gate probe 与 promote preflight，
补充一层更小范围 promote 评估，明确当前是否只适合 selector-scope shadow，
以及阻塞 formal current promote 的主要 bucket / 窗口。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

INPUT_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_soft_gate_promote_scope_probe_20260520.json")
POST_SCHEMA_CUTOFF = "2024-12-02"
HORIZONS = [5, 10, 20]
REQUIRED_FIELDS = {
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
}


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _safe_float(value: Any) -> float:
    return float(value)


def _extract_delta(row: dict[str, Any], horizon: int) -> dict[str, Any]:
    return dict((row.get("selected_top12_delta") or {}).get(f"{horizon}d") or {})


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "window_count": int(len(rows)),
        "full_field_ready_windows": int(
            sum(1 for row in rows if REQUIRED_FIELDS.issubset(set(list(row.get("used_fields") or []))))
        ),
        "by_horizon": {},
        "by_bucket": {},
    }
    for horizon in HORIZONS:
        avg_deltas = [
            _safe_float(_extract_delta(row, horizon).get("avg_delta"))
            for row in rows
            if _extract_delta(row, horizon).get("avg_delta") is not None
        ]
        hit_deltas = [
            _safe_float(_extract_delta(row, horizon).get("hit_delta"))
            for row in rows
            if _extract_delta(row, horizon).get("hit_delta") is not None
        ]
        out["by_horizon"][f"{horizon}d"] = {
            "avg_delta_mean": _mean(avg_deltas),
            "hit_delta_mean": _mean(hit_deltas),
            "avg_better_days": int(sum(1 for value in avg_deltas if value > 0.0)),
            "hit_better_days": int(sum(1 for value in hit_deltas if value > 0.0)),
        }
    buckets = sorted({str(row.get("formal_bucket_4_state") or "unknown") for row in rows})
    for bucket in buckets:
        scoped = [row for row in rows if str(row.get("formal_bucket_4_state") or "unknown") == bucket]
        bucket_summary: dict[str, Any] = {
            "count": int(len(scoped)),
            "negative_20d_windows": [],
            "negative_10d_windows": [],
        }
        for horizon in HORIZONS:
            avg_deltas = [
                _safe_float(_extract_delta(row, horizon).get("avg_delta"))
                for row in scoped
                if _extract_delta(row, horizon).get("avg_delta") is not None
            ]
            bucket_summary[f"{horizon}d_avg_delta_mean"] = _mean(avg_deltas)
        bucket_summary["negative_20d_windows"] = [
            str(row.get("date") or "")
            for row in scoped
            if _extract_delta(row, 20).get("avg_delta") is not None
            and float(_extract_delta(row, 20)["avg_delta"]) < 0.0
        ]
        bucket_summary["negative_10d_windows"] = [
            str(row.get("date") or "")
            for row in scoped
            if _extract_delta(row, 10).get("avg_delta") is not None
            and float(_extract_delta(row, 10)["avg_delta"]) < 0.0
        ]
        out["by_bucket"][bucket] = bucket_summary
    return out


def _recommendation(post_schema_rows: list[dict[str, Any]], summary: dict[str, Any]) -> dict[str, Any]:
    overall_10d = summary.get("by_horizon", {}).get("10d", {}).get("avg_delta_mean")
    overall_20d = summary.get("by_horizon", {}).get("20d", {}).get("avg_delta_mean")
    normal_20d = summary.get("by_bucket", {}).get("normal", {}).get("20d_avg_delta_mean")
    strong_20d = summary.get("by_bucket", {}).get("strong", {}).get("20d_avg_delta_mean")
    field_ready = int(summary.get("full_field_ready_windows") or 0)
    field_window_count = int(summary.get("window_count") or 0)

    blocker_reasons: list[str] = []
    if overall_10d is None or float(overall_10d) < 0.0:
        blocker_reasons.append("post-schema 10d avg_delta_mean 尚未转正")
    if overall_20d is None or float(overall_20d) <= 0.0:
        blocker_reasons.append("post-schema 20d avg_delta_mean 尚未稳定为正")
    if normal_20d is not None and float(normal_20d) < 0.0:
        blocker_reasons.append("post-schema normal bucket 的 20d 均值仍为负")
    if strong_20d is not None and float(strong_20d) < 0.0:
        blocker_reasons.append("post-schema strong bucket 的 20d 均值仍未完全收口")
    if field_ready < field_window_count:
        blocker_reasons.append("仍有 post-schema 窗口未完整消费量能画像字段")

    shadow_ready = (
        field_window_count >= 10
        and field_ready == field_window_count
        and overall_10d is not None
        and float(overall_10d) >= 0.0
        and overall_20d is not None
        and float(overall_20d) > 0.0
    )
    formal_current_ready = shadow_ready and not blocker_reasons

    blocker_windows = [
        {
            "date": str(row.get("date") or ""),
            "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or "unknown"),
            "10d_avg_delta": _extract_delta(row, 10).get("avg_delta"),
            "20d_avg_delta": _extract_delta(row, 20).get("avg_delta"),
        }
        for row in post_schema_rows
        if (
            (_extract_delta(row, 20).get("avg_delta") is not None and float(_extract_delta(row, 20)["avg_delta"]) < 0.0)
            or (_extract_delta(row, 10).get("avg_delta") is not None and float(_extract_delta(row, 10)["avg_delta"]) < 0.0)
        )
    ]

    return {
        "selector_scope_shadow_ready": bool(shadow_ready),
        "formal_current_ready": bool(formal_current_ready),
        "recommended_scope": (
            "post-schema selector-scope shadow / promote-review only"
            if shadow_ready and not formal_current_ready
            else "remain candidate-only"
        ),
        "blocking_reasons_for_formal_current": blocker_reasons,
        "blocking_windows": blocker_windows,
        "next_focus": [
            "继续沿 soft gate 单一口径收口，不新增市场状态分流机制",
            "优先解释并减轻 normal bucket 的负拖累窗口",
            "在 formal current 之前，继续保持选股职责边界内验证，不切去 reward lane",
        ],
    }


def main() -> int:
    payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    all_rows = [dict(row) for row in list(payload.get("rows") or []) if isinstance(row, dict)]
    post_schema_rows: list[dict[str, Any]] = []
    for row in all_rows:
        if str(row.get("date") or "") < POST_SCHEMA_CUTOFF:
            continue
        post_schema_rows.append(
            {
                "date": str(row.get("date") or ""),
                "year": int(row.get("year") or 0),
                "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or "unknown"),
                "used_fields": list((row.get("challenger") or {}).get("used_fields") or []),
                "degrade_reason": str((row.get("challenger") or {}).get("degrade_reason") or ""),
                "selected_top12_delta": dict(row.get("selected_top12_delta") or {}),
            }
        )

    summary = _summarize(post_schema_rows)
    out = {
        "schema_version": "trend_soft_gate_promote_scope_probe_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "post_schema_cutoff": POST_SCHEMA_CUTOFF,
        "summary": summary,
        "recommendation": _recommendation(post_schema_rows, summary),
        "rows": post_schema_rows,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "ok",
                "output_path": str(OUTPUT_PATH).replace("\\", "/"),
                "post_schema_windows": len(post_schema_rows),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
