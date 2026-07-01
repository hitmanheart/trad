#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/analyze_raw_vs_formal_by_regime_bucket.py
文件名：analyze_raw_vs_formal_by_regime_bucket.py
文件职责：基于既有 raw vs formal 只读分析结果，按正式四档市场环境补充分桶统计。
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    return obj if isinstance(obj, dict) else {}


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _to_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _avg(rows: list[dict[str, Any]], key: str) -> float | None:
    vals: list[float] = []
    for row in rows:
        value = _to_float(row.get(key))
        if value is not None:
            vals.append(value)
    if not vals:
        return None
    return float(sum(vals) / len(vals))


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    raw_better = 0
    formal_better = 0
    same = 0
    valid = 0
    for row in rows:
        d = _to_float(row.get("total_return_delta_raw_minus_formal"))
        if d is None:
            continue
        valid += 1
        if d > 0:
            raw_better += 1
        elif d < 0:
            formal_better += 1
        else:
            same += 1
    return {
        "window_count": int(len(rows)),
        "valid_delta_window_count": int(valid),
        "raw_better_return_count": int(raw_better),
        "formal_better_return_count": int(formal_better),
        "same_return_count": int(same),
        "avg_return_delta_raw_minus_formal": _avg(rows, "total_return_delta_raw_minus_formal"),
        "avg_drawdown_delta_raw_minus_formal": _avg(rows, "max_drawdown_delta_raw_minus_formal"),
        "avg_invested_ratio_delta_raw_minus_formal": _avg(rows, "avg_invested_ratio_delta_raw_minus_formal"),
        "avg_trade_count_delta_raw_minus_formal": _avg(rows, "trade_count_delta_raw_minus_formal"),
    }


def _formal_bucket_for(plan_root: Path, window_end: str) -> str:
    from zservices.trading.trading_plan_generation_shared import (
        resolve_current_formal_team_plan_path,
    )

    day_dir = plan_root / str(window_end)
    path = resolve_current_formal_team_plan_path(day_dir) or (day_dir / "trading_plan_final.json")
    if not path.exists():
        return "missing_plan"
    obj = _read_json(path)
    diagnostics = _dict_or_empty(obj.get("diagnostics"))
    position_sizing = _dict_or_empty(diagnostics.get("position_sizing"))
    read = _dict_or_empty(position_sizing.get("position_cap_4_state_read"))
    bucket = str(read.get("bucket_4_state") or "").strip()
    return bucket or "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description="补充 raw vs formal 正式四档分桶统计")
    parser.add_argument("--analysis-json", required=True)
    parser.add_argument("--formal-plan-root", required=True)
    parser.add_argument("--output-json", default=None)
    args = parser.parse_args()

    analysis_path = Path(str(args.analysis_json))
    plan_root = Path(str(args.formal_plan_root))
    payload = _read_json(analysis_path)
    rows = list(payload.get("window_rows") or [])

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    enriched_rows: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        bucket = _formal_bucket_for(plan_root, str(item.get("window_end") or ""))
        item["formal_regime_bucket_4_state"] = str(bucket)
        grouped[str(bucket)].append(item)
        enriched_rows.append(item)

    out = {
        "status": "ok",
        "inputs": {
            "analysis_json": str(analysis_path).replace("\\", "/"),
            "formal_plan_root": str(plan_root).replace("\\", "/"),
        },
        "summary_by_formal_regime_bucket_4_state": {
            bucket: _summarize(bucket_rows)
            for bucket, bucket_rows in sorted(grouped.items())
        },
        "window_rows": enriched_rows,
        "facts_only": True,
    }
    output_path = Path(str(args.output_json)) if args.output_json else analysis_path.with_name("raw_vs_formal_by_regime_bucket_last.json")
    _safe_write_json(output_path, out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
