#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_sector_env_validation.py
文件名：build_sector_env_validation.py
文件职责：
- 统一生成 SectorEnv 验证闭环报告（facts-only）；
- 输出 `runtime_data/sector_env_validation_last.json`（+ history）；
- 供 Docker 内定向验证与后续周治理接入复用。
"""

from __future__ import annotations

import argparse
import json

from zservices.sector.sector_validation_service import (
    SectorValidationConfig,
    generate_sector_env_validation_report,
)

JsonDict = dict[str, object]


def _as_dict(value: object) -> JsonDict:
    return value if isinstance(value, dict) else {}


def _safe_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _short(payload: JsonDict) -> JsonDict:
    summary = _as_dict(payload.get("summary"))
    feature_checks = _as_dict(payload.get("feature_checks"))
    resonance_shadow_summary = _as_dict(payload.get("resonance_shadow_summary"))
    member_history_audit = _as_dict(summary.get("member_history_audit"))
    top_features: list[JsonDict] = []
    for name, item in feature_checks.items():
        if not isinstance(item, dict):
            continue
        if item.get("status") != "ok":
            continue
        top_features.append(
            {
                "feature_name": name,
                "observed_relation": bool(item.get("observed_relation")),
                "signal_strength": item.get("signal_strength"),
                "future_sector_heat_strength_spread": item.get("future_sector_heat_strength_spread"),
                "future_sector_breadth_ratio_spread": item.get("future_sector_breadth_ratio_spread"),
            }
        )
    top_features.sort(key=lambda item: abs(_safe_float(item.get("signal_strength"))), reverse=True)
    return {
        "status": payload.get("status"),
        "run_id": payload.get("run_id"),
        "summary": {
            "summary_rows": summary.get("summary_rows"),
            "data_end_date": summary.get("data_end_date"),
            "ready_for_governed_reference": summary.get("ready_for_governed_reference"),
            "claim_boundary": summary.get("claim_boundary"),
            "member_snapshot_effective_date": summary.get("member_snapshot_effective_date"),
            "member_snapshot_proxy_window_used": summary.get("member_snapshot_proxy_window_used"),
            "member_snapshot_date_count": summary.get("member_snapshot_date_count"),
            "governed_reference_candidate_start_date": summary.get("governed_reference_candidate_start_date"),
            "governed_reference_candidate_rows": summary.get("governed_reference_candidate_rows"),
            "historical_member_backfill_feasible": summary.get("historical_member_backfill_feasible"),
            "historical_member_backfill_reason": summary.get("historical_member_backfill_reason"),
            "observed_feature_count": summary.get("observed_feature_count"),
        },
        "member_history_audit": {
            "schema_version": member_history_audit.get("schema_version"),
            "snapshot_count": member_history_audit.get("snapshot_count"),
            "snapshot_oldest_date": member_history_audit.get("snapshot_oldest_date"),
            "snapshot_latest_date": member_history_audit.get("snapshot_latest_date"),
            "latest_member_rows": member_history_audit.get("latest_member_rows"),
            "date_like_columns": member_history_audit.get("date_like_columns"),
            "membership_effective_date_columns": member_history_audit.get("membership_effective_date_columns"),
            "historical_member_backfill_feasible": member_history_audit.get("historical_member_backfill_feasible"),
            "partial_snapshot_replay_feasible": member_history_audit.get("partial_snapshot_replay_feasible"),
            "pre_snapshot_history_governed_safe": member_history_audit.get("pre_snapshot_history_governed_safe"),
            "governed_safe_start_date": member_history_audit.get("governed_safe_start_date"),
            "historical_member_backfill_reason": member_history_audit.get("historical_member_backfill_reason"),
            "claim_boundary": member_history_audit.get("claim_boundary"),
            "no_behavior_change": member_history_audit.get("no_behavior_change"),
        },
        "resonance_shadow_summary": {
            "status": resonance_shadow_summary.get("status"),
            "switch_counts": resonance_shadow_summary.get("switch_counts"),
            "latest": resonance_shadow_summary.get("latest"),
            "no_behavior_change": resonance_shadow_summary.get("no_behavior_change"),
            "formal_consumers_changed": resonance_shadow_summary.get("formal_consumers_changed"),
        },
        "top_feature_checks": top_features[:3],
        "recommendations": payload.get("recommendations"),
        "artifacts": payload.get("artifacts"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--window-days", type=int, default=365)
    parser.add_argument("--as-of-date", default=None, help="可选：指定验证截止日，默认今天。")
    parser.add_argument(
        "--future-horizon-days",
        type=int,
        default=int(SectorValidationConfig().future_horizon_days),
    )
    parser.add_argument("--no-write", action="store_true", help="只在 stdout 输出，不写 latest/history。")
    args = parser.parse_args()

    config = SectorValidationConfig(future_horizon_days=int(args.future_horizon_days))
    payload = generate_sector_env_validation_report(
        window_days=int(args.window_days),
        as_of_date=args.as_of_date,
        write=not bool(args.no_write),
        config=config,
    )
    print(json.dumps(_short(payload), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
