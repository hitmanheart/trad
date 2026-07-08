"""
File: tools/checks/observe_trading_plan_risk.py
Purpose: Read-only observer for trading plan artifacts; summarize risk hard-limit
         usage (status/reasons/thresholds) to support "facts-first" tuning.

Notes:
- This script is intentionally read-only (no writes).
- It scans JSON files under reports/trader_plans by default.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def _safe_load_json(path: Path) -> dict[str, Any] | None:
    try:
        with path.open("r", encoding="utf-8") as f:
            obj = json.load(f)
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _get_nested(d: dict[str, Any], keys: list[str]) -> Any:
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _as_str(v: Any) -> str:
    try:
        return str(v)
    except (TypeError, ValueError, OverflowError):
        return ""


def _float_bucket(v: Any, *, ndigits: int = 4) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return ""
    try:
        return f"{round(x, ndigits):.{ndigits}f}"
    except (TypeError, ValueError, OverflowError):
        return ""


def _iter_plan_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(root.rglob("trading_plan*.json"))


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Observe trading plan artifacts and summarize risk hard limits (read-only)."
    )
    ap.add_argument(
        "--root",
        default="reports/trader_plans",
        help="Root directory that contains per-day plan dirs (default: reports/trader_plans).",
    )
    ap.add_argument(
        "--max-files",
        type=int,
        default=2000,
        help="Safety cap on number of files to scan (default: 2000).",
    )
    ap.add_argument(
        "--examples",
        type=int,
        default=12,
        help="How many example files to print for top reasons (default: 12).",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Output machine-readable JSON summary to stdout.",
    )
    return ap.parse_args()


def _no_data_summary(root: Path) -> dict[str, Any]:
    return {
        "status": "no_data",
        "reason": f"no trading_plan*.json under {str(root)}",
        "root": str(root),
    }


def _risk_hard_limits_from_doc(doc: dict[str, Any]) -> dict[str, Any] | None:
    diag = _dict_or_empty(doc.get("diagnostics"))
    rh = _get_nested(diag, ["portfolio", "risk_hard_limits"])
    if not isinstance(rh, dict):
        rh = _get_nested(diag, ["executable_orders", "risk_hard_limits"])
    return rh if isinstance(rh, dict) else None


def _build_risk_observation_summary(
    *,
    files: list[Path],
    examples: int,
    root: Path,
) -> dict[str, Any]:
    plan_status_ctr: Counter[str] = Counter()
    risk_status_ctr: Counter[str] = Counter()
    reason_ctr: Counter[str] = Counter()
    reason_examples: dict[str, list[str]] = defaultdict(list)

    thresholds_ctr: Counter[str] = Counter()
    thresholds_samples: dict[str, dict[str, Any]] = {}

    rec_cap_ctr: Counter[str] = Counter()
    rec_base_max_pos_ctr: Counter[str] = Counter()
    rec_eff_max_pos_ctr: Counter[str] = Counter()

    for p in files:
        doc = _safe_load_json(p)
        if not doc:
            continue

        plan_meta = _dict_or_empty(doc.get("plan_metadata"))
        trader_type = _as_str(plan_meta.get("trader_type") or "unknown")
        as_of_date = _as_str(plan_meta.get("as_of_date") or p.parent.name)

        tp = _dict_or_empty(doc.get("trading_plan"))
        plan_status = _as_str(tp.get("status") or "missing")
        plan_status_ctr[f"{trader_type}:{plan_status}"] += 1

        rh = _risk_hard_limits_from_doc(doc)
        if rh is None:
            continue

        rstatus = _as_str(rh.get("status") or "missing")
        risk_status_ctr[rstatus] += 1

        reasons = rh.get("reasons")
        if isinstance(reasons, list):
            for r in reasons:
                rs = _as_str(r)
                if not rs:
                    continue
                reason_ctr[rs] += 1
                if len(reason_examples[rs]) < int(examples):
                    reason_examples[rs].append(f"{as_of_date} {trader_type} {p}")

        ev = _dict_or_empty(rh.get("evidence"))
        th = _dict_or_empty(ev.get("thresholds"))
        if th:
            key = json.dumps(th, sort_keys=True, ensure_ascii=False)
            thresholds_ctr[key] += 1
            # keep one sample per unique thresholds blob
            thresholds_samples.setdefault(key, {"thresholds": th, "example": f"{as_of_date} {trader_type} {p}"})

        diag = _dict_or_empty(doc.get("diagnostics"))
        rr = _dict_or_empty(diag.get("risk_recommendations"))
        if rr:
            cap_k = _float_bucket(rr.get("market_env_cap_factor"))
            if cap_k:
                rec_cap_ctr[cap_k] += 1
            base_k = _float_bucket(rr.get("base_max_position_size"))
            if base_k:
                rec_base_max_pos_ctr[base_k] += 1
            eff_k = _float_bucket(rr.get("effective_max_position_size_after_cap"))
            if eff_k:
                rec_eff_max_pos_ctr[eff_k] += 1

    return {
        "status": "ok",
        "root": str(root),
        "files_scanned": int(len(files)),
        "plan_status_top": plan_status_ctr.most_common(20),
        "risk_status": dict(risk_status_ctr),
        "risk_reason_top": reason_ctr.most_common(20),
        "threshold_profiles": {
            "unique": int(len(thresholds_ctr)),
            "top": thresholds_ctr.most_common(10),
            "samples": list(thresholds_samples.values())[: min(5, len(thresholds_samples))],
        },
        "risk_recommendations": {
            "cap_factor_top": rec_cap_ctr.most_common(10),
            "base_max_position_size_top": rec_base_max_pos_ctr.most_common(10),
            "effective_max_position_size_after_cap_top": rec_eff_max_pos_ctr.most_common(10),
        },
        "examples": {k: v for k, v in list(reason_examples.items())[: min(20, len(reason_examples))]},
    }


def _print_text_summary(summary: dict[str, Any]) -> None:
    print("files_scanned:", summary["files_scanned"])
    print("risk_status:", summary["risk_status"])
    print("top_risk_reasons:")
    for r, c in summary["risk_reason_top"][:12]:
        print(f"- {r}: {c}")
    print("top_plan_status:")
    for s, c in summary["plan_status_top"][:12]:
        print(f"- {s}: {c}")
    print("threshold_profiles_unique:", summary["threshold_profiles"]["unique"])
    for item in summary["threshold_profiles"]["samples"]:
        th = item.get("thresholds")
        ex = item.get("example")
        print(f"- thresholds={th} example={ex}")


def main() -> int:
    args = _parse_args()
    root = Path(str(args.root))
    files = _iter_plan_files(root)[: max(0, int(args.max_files))]
    if not files:
        print(json.dumps(_no_data_summary(root), ensure_ascii=False, indent=2))
        return 0

    summary = _build_risk_observation_summary(
        files=files,
        examples=int(args.examples),
        root=root,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_text_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
