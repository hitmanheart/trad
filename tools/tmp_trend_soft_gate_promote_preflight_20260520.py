"""
文件路径：tools/tmp_trend_soft_gate_promote_preflight_20260520.py
文件名：tmp_trend_soft_gate_promote_preflight_20260520.py
文件职责：基于已完成的 trend soft gate 18 窗口 probe，抽取 post-schema 小窗口，做选股职责边界内的 promote preflight 判断。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

INPUT_PATH = Path("runtime_data/tmp/trend_candidate_generation_challenger_18d_probe_20260520.json")
OUTPUT_PATH = Path("runtime_data/tmp/trend_soft_gate_promote_preflight_20260520.json")
POST_SCHEMA_CUTOFF = "2024-12-02"
HORIZONS = [5, 10, 20]


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(np.mean(np.asarray(values, dtype=float)))


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_float(value: Any) -> float:
    return float(value)


def _delta(row: dict[str, Any], horizon: int) -> dict[str, Any]:
    return _as_dict(_as_dict(row.get("selected_top12_delta")).get(f"{horizon}d"))


def main() -> int:
    payload = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    rows = [row for row in list(payload.get("rows") or []) if str(row.get("date") or "") >= POST_SCHEMA_CUTOFF]
    out_rows: list[dict[str, Any]] = []
    for row in rows:
        out_rows.append(
            {
                "date": str(row.get("date") or ""),
                "year": int(row.get("year") or 0),
                "formal_bucket_4_state": str(row.get("formal_bucket_4_state") or "unknown"),
                "used_fields": list((row.get("challenger") or {}).get("used_fields") or []),
                "degrade_reason": str((row.get("challenger") or {}).get("degrade_reason") or ""),
                "selected_top12_delta": dict(row.get("selected_top12_delta") or {}),
            }
        )

    summary: dict[str, Any] = {
        "window_count": int(len(out_rows)),
        "post_schema_cutoff": str(POST_SCHEMA_CUTOFF),
        "by_horizon": {},
        "by_bucket": {},
    }
    for horizon in HORIZONS:
        avg_deltas = [
            _safe_float(_delta(row, horizon).get("avg_delta"))
            for row in out_rows
            if _delta(row, horizon).get("avg_delta") is not None
        ]
        hit_deltas = [
            _safe_float(_delta(row, horizon).get("hit_delta"))
            for row in out_rows
            if _delta(row, horizon).get("hit_delta") is not None
        ]
        summary["by_horizon"][f"{horizon}d"] = {
            "avg_delta_mean": _mean(avg_deltas),
            "hit_delta_mean": _mean(hit_deltas),
            "avg_better_days": int(sum(1 for x in avg_deltas if x > 0.0)),
            "hit_better_days": int(sum(1 for x in hit_deltas if x > 0.0)),
        }

    for bucket in sorted({str(row.get("formal_bucket_4_state") or "unknown") for row in out_rows}):
        scoped = [row for row in out_rows if str(row.get("formal_bucket_4_state") or "unknown") == bucket]
        bucket_summary: dict[str, Any] = {"count": int(len(scoped))}
        for horizon in HORIZONS:
            avg_deltas = [
                _safe_float(_delta(row, horizon).get("avg_delta"))
                for row in scoped
                if _delta(row, horizon).get("avg_delta") is not None
            ]
            bucket_summary[f"{horizon}d_avg_delta_mean"] = _mean(avg_deltas)
        summary["by_bucket"][bucket] = bucket_summary

    promote_readiness = {
        "post_schema_ready": bool(len(out_rows) >= 10),
        "used_fields_ready_windows": int(
            sum(
                1
                for row in out_rows
                if {"amount_ratio_10v10", "volume_ratio_10v10", "energy_confirm_uptrend", "energy_stall_risk"}.issubset(
                    set(list(row.get("used_fields") or []))
                )
            )
        ),
        "readiness_note": (
            "post-schema soft gate has promote-preflight value"
            if summary["by_horizon"].get("10d", {}).get("avg_delta_mean") is not None
            and float(summary["by_horizon"]["10d"]["avg_delta_mean"]) >= 0.0
            and summary["by_horizon"].get("20d", {}).get("avg_delta_mean") is not None
            and float(summary["by_horizon"]["20d"]["avg_delta_mean"]) > 0.0
            else "still candidate-only"
        ),
    }

    out = {
        "schema_version": "trend_soft_gate_promote_preflight_v1",
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "summary": summary,
        "promote_readiness": promote_readiness,
        "rows": out_rows,
    }
    OUTPUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "output_path": str(OUTPUT_PATH).replace("\\", "/"), "window_count": len(out_rows)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
