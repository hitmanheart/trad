"""
文件路径：zservices/preflight/weekly_s1_s3_readonly_probe_service.py
文件名：weekly_s1_s3_readonly_probe_service.py
文件职责：只读汇总 S1 市场广度与 S3 stable env shadow 摘要，避免为了看 weekly 摘要触发完整 weekly 治理写入链。
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, cast

from zservices.preflight.stable_env_shadow_summary import build_stable_env_shadow_summary

SCHEMA_VERSION = "weekly_s1_s3_readonly_probe_v1"
DEFAULT_OUTPUT_DIR = Path("runtime_data") / "tmp"
OUT_LAST = DEFAULT_OUTPUT_DIR / "weekly_s1_s3_readonly_probe_last.json"
OUT_HIST_DIR = DEFAULT_OUTPUT_DIR / "weekly_s1_s3_readonly_probe_history"

FORBIDDEN_USES = [
    "orders",
    "positions",
    "target_position",
    "cap_factor",
    "arbitration_weights",
    "selector_registry",
    "rl_reward_observation_action_label_serving",
]

JsonObject = dict[str, object]


class WeeklyS1S3ReadonlyProbeReport(TypedDict):
    schema_version: str
    run_id: str
    generated_at: str
    status: str
    source: str
    purpose: str
    inputs: JsonObject
    results: JsonObject
    write_scope: JsonObject
    facts_only: bool
    no_behavior_change: bool
    formal_consumers_changed: bool
    forbidden_uses: list[str]
    next_step_hint: JsonObject
    artifacts: JsonObject


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return cast(JsonObject, payload) if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _path_text(path: Path) -> str:
    return str(path).replace("\\", "/")


def _json_object(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def _build_market_breadth_crosscheck(
    market_breadth: Mapping[str, object] | None,
    *,
    source_path: Path,
) -> JsonObject:
    if not isinstance(market_breadth, dict):
        return {
            "status": "missing",
            "reason": "market_breadth_daily_missing",
            "source_path": _path_text(source_path),
            "facts_only": True,
            "no_behavior_change": True,
            "usage_boundary": "weekly_s1_s3_readonly_probe_only",
            "forbidden_uses": list(FORBIDDEN_USES),
        }

    crosscheck = _json_object(market_breadth.get("market_state_crosscheck"))
    return {
        "status": str(crosscheck.get("status") or market_breadth.get("status") or ""),
        "reason": str(market_breadth.get("reason") or ""),
        "as_of_date": str(market_breadth.get("as_of_date") or ""),
        "source_trade_date": str(market_breadth.get("source_trade_date") or ""),
        "source_path": _path_text(source_path),
        "breadth": market_breadth.get("breadth"),
        "down_breadth": market_breadth.get("down_breadth"),
        "net_breadth": market_breadth.get("net_breadth"),
        "health_state": str(market_breadth.get("health_state") or ""),
        "crosscheck_signal": str(crosscheck.get("signal") or ""),
        "risk_note": str(crosscheck.get("risk_note") or ""),
        "index_direction": str(crosscheck.get("index_direction") or ""),
        "sector_direction": str(crosscheck.get("sector_direction") or ""),
        "stock_direction": str(crosscheck.get("stock_direction") or ""),
        "stock_breadth": crosscheck.get("stock_breadth"),
        "sector_breadth_ratio": crosscheck.get("sector_breadth_ratio"),
        "facts_only": True,
        "no_behavior_change": bool(market_breadth.get("no_behavior_change", True))
        and bool(crosscheck.get("no_behavior_change", True)),
        "usage_boundary": "weekly_s1_s3_readonly_probe_only",
        "forbidden_uses": list(FORBIDDEN_USES),
    }


def _build_weekly_current_status(weekly: Mapping[str, object] | None, *, source_path: Path) -> JsonObject:
    if not isinstance(weekly, dict):
        return {
            "status": "missing",
            "source_path": _path_text(source_path),
            "has_market_breadth_crosscheck": False,
            "has_stable_env_shadow_summary": False,
            "needs_full_weekly_refresh_for_formal_latest": False,
            "facts_only": True,
        }
    results = _json_object(weekly.get("results"))
    has_market = isinstance(results.get("market_breadth_crosscheck"), dict)
    has_stable = isinstance(results.get("stable_env_shadow_summary"), dict)
    return {
        "status": "ready" if has_market and has_stable else "stale_or_not_aligned",
        "source_path": _path_text(source_path),
        "generated_at": str(weekly.get("generated_at") or ""),
        "window_end": str(weekly.get("window_end") or ""),
        "has_market_breadth_crosscheck": bool(has_market),
        "has_stable_env_shadow_summary": bool(has_stable),
        "needs_full_weekly_refresh_for_formal_latest": not (has_market and has_stable),
        "facts_only": True,
    }


def _build_brief_status(brief: Mapping[str, object] | None, *, source_path: Path) -> JsonObject:
    if not isinstance(brief, dict):
        return {
            "status": "missing",
            "source_path": _path_text(source_path),
            "has_market_breadth_crosscheck": False,
            "has_stable_env_shadow_summary": False,
            "facts_only": True,
        }
    return {
        "status": "ready"
        if isinstance(brief.get("market_breadth_crosscheck"), dict)
        and isinstance(brief.get("stable_env_shadow_summary"), dict)
        else "partial",
        "source_path": _path_text(source_path),
        "generated_at": str(brief.get("generated_at") or ""),
        "as_of_date": str(brief.get("as_of_date") or ""),
        "has_market_breadth_crosscheck": isinstance(brief.get("market_breadth_crosscheck"), dict),
        "has_stable_env_shadow_summary": isinstance(brief.get("stable_env_shadow_summary"), dict),
        "facts_only": True,
    }


def generate_weekly_s1_s3_readonly_probe_report(
    *,
    runtime_root: str | Path = "runtime_data",
    output_root: str | Path | None = None,
    write: bool = True,
) -> WeeklyS1S3ReadonlyProbeReport:
    """
    Generate a read-only S1/S3 weekly display probe.

    This function only reads existing latest files. It never calls the full weekly
    governance generator, so it cannot refresh tuning, position sizing, walk-forward,
    alerts, orders, positions, selector registry, or RL artifacts.
    """

    runtime = Path(runtime_root)
    output = Path(output_root) if output_root is not None else runtime / "tmp"
    out_last = output / "weekly_s1_s3_readonly_probe_last.json"
    out_hist_dir = output / "weekly_s1_s3_readonly_probe_history"

    market_breadth_path = runtime / "market_breadth_daily_last.json"
    sector_env_path = runtime / "sector_env_validation_last.json"
    brief_path = runtime / "trading_plan_brief_last.json"
    weekly_path = runtime / "weekly_governance_review_last.json"

    market_breadth = _try_read_json(market_breadth_path)
    sector_env = _try_read_json(sector_env_path)
    brief = _try_read_json(brief_path)
    weekly = _try_read_json(weekly_path)

    brief_market = brief.get("market_breadth_crosscheck") if isinstance(brief, dict) else None
    market_crosscheck = (
        dict(_json_object(brief_market))
        if isinstance(brief_market, dict)
        else _build_market_breadth_crosscheck(market_breadth, source_path=market_breadth_path)
    )
    if "source_path" not in market_crosscheck:
        market_crosscheck["source_path"] = _path_text(brief_path)
    market_crosscheck["usage_boundary"] = "weekly_s1_s3_readonly_probe_only"
    market_crosscheck["facts_only"] = True
    market_crosscheck["forbidden_uses"] = list(FORBIDDEN_USES)

    brief_stable = brief.get("stable_env_shadow_summary") if isinstance(brief, dict) else None
    if isinstance(brief_stable, dict):
        stable_summary = dict(_json_object(brief_stable))
    else:
        resonance = (
            _json_object(sector_env.get("resonance_shadow_summary"))
            if isinstance(sector_env, dict) and isinstance(sector_env.get("resonance_shadow_summary"), dict)
            else {}
        )
        stable_summary = dict(
            _json_object(
                build_stable_env_shadow_summary(
                    market_breadth_crosscheck=market_crosscheck,
                    sector_resonance_shadow=resonance,
                    market_breadth_source_path=_path_text(market_breadth_path),
                    sector_resonance_source_path=_path_text(sector_env_path),
                )
            )
        )
    stable_summary["usage_boundary"] = "weekly_s1_s3_readonly_probe_only"
    stable_summary["facts_only"] = True
    stable_summary["formal_consumers_changed"] = False
    stable_summary["forbidden_uses"] = list(FORBIDDEN_USES)

    run_id = uuid.uuid4().hex[:12]
    generated_at = _utc_now_iso()
    out_weekly_status = _build_weekly_current_status(weekly, source_path=weekly_path)
    out: WeeklyS1S3ReadonlyProbeReport = {
        "schema_version": SCHEMA_VERSION,
        "run_id": f"weekly_s1_s3_readonly_probe_{run_id}",
        "generated_at": generated_at,
        "status": "ok",
        "source": "existing_runtime_latest_only",
        "purpose": "weekly_s1_s3_readonly_display_without_full_weekly_refresh",
        "inputs": {
            "runtime_root": _path_text(runtime),
            "market_breadth_daily_last": _path_text(market_breadth_path),
            "sector_env_validation_last": _path_text(sector_env_path),
            "trading_plan_brief_last": _path_text(brief_path),
            "weekly_governance_review_last": _path_text(weekly_path),
        },
        "results": {
            "brief_latest_status": _build_brief_status(brief, source_path=brief_path),
            "weekly_latest_status": out_weekly_status,
            "market_breadth_crosscheck": market_crosscheck,
            "stable_env_shadow_summary": stable_summary,
        },
        "write_scope": {
            "status": "tmp_only" if write else "no_write",
            "allowed_outputs": [_path_text(out_last), _path_text(out_hist_dir / "*.json")] if write else [],
            "forbidden_outputs": [
                "runtime_data/weekly_governance_review_last.json",
                "runtime_data/trading_policy_tuning_last.json",
                "runtime_data/position_sizing_mode_offline_compare_batch_last.json",
                "runtime_data/position_sizing_mode_policy_last.json",
                "runtime_data/governance/walk_forward_governance_report_last.json",
                "runtime_data/alerts/**",
                "orders",
                "positions",
                "selector_registry",
                "rl_reward_observation_action_label_serving",
            ],
        },
        "facts_only": True,
        "no_behavior_change": bool(market_crosscheck.get("no_behavior_change", True))
        and bool(stable_summary.get("no_behavior_change", True)),
        "formal_consumers_changed": False,
        "forbidden_uses": list(FORBIDDEN_USES),
        "next_step_hint": {
            "recommended": "use_probe_for_readonly_weekly_s1_s3_display",
            "full_weekly_refresh_required": bool(out_weekly_status.get("needs_full_weekly_refresh_for_formal_latest")),
            "full_weekly_refresh_requires_user_ack": True,
        },
        "artifacts": {},
    }

    if write:
        out_hist_dir.mkdir(parents=True, exist_ok=True)
        stable_market_breadth = _json_object(stable_summary.get("market_breadth"))
        hist_key = (
            str(stable_market_breadth.get("source_trade_date") or "")
            if stable_market_breadth
            else ""
        )
        if not hist_key:
            hist_key = str((brief or {}).get("as_of_date") or (weekly or {}).get("window_end") or "unknown")
        hist_path = out_hist_dir / f"{hist_key}_{run_id}_weekly_s1_s3_readonly_probe.json"
        out["artifacts"] = {
            "last": _path_text(out_last),
            "history": _path_text(hist_path),
        }
        _safe_write_json(out_last, out)
        _safe_write_json(hist_path, out)
    return out


__all__ = [
    "DEFAULT_OUTPUT_DIR",
    "FORBIDDEN_USES",
    "OUT_HIST_DIR",
    "OUT_LAST",
    "SCHEMA_VERSION",
    "generate_weekly_s1_s3_readonly_probe_report",
]
