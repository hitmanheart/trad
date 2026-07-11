"""
文件路径：tests/unit/test_weekly_s1_s3_readonly_probe_service.py
文件名：test_weekly_s1_s3_readonly_probe_service.py
文件职责：验证 weekly S1/S3 只读探针只读现有 latest，并仅写 runtime_data/tmp 探针产物。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.weekly_s1_s3_readonly_probe_service import (
    generate_weekly_s1_s3_readonly_probe_report,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_weekly_s1_s3_readonly_probe_uses_existing_latest_only(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    output = runtime / "tmp"
    _write_json(
        runtime / "market_breadth_daily_last.json",
        {
            "status": "ready",
            "as_of_date": "2026-04-30",
            "source_trade_date": "2026-04-30",
            "breadth": 0.527,
            "down_breadth": 0.451,
            "net_breadth": 0.076,
            "health_state": "neutral",
            "no_behavior_change": True,
            "market_state_crosscheck": {
                "status": "ready",
                "signal": "YELLOW",
                "risk_note": "two_sources_agree_one_source_diverges",
                "index_direction": "up",
                "sector_direction": "up",
                "stock_direction": "flat",
                "stock_breadth": 0.527,
                "sector_breadth_ratio": 0.606,
                "no_behavior_change": True,
            },
        },
    )
    _write_json(
        runtime / "sector_env_validation_last.json",
        {
            "status": "research_only",
            "resonance_shadow_summary": {
                "status": "ready",
                "latest": {
                    "sector_heat_resonance_score": 0.0,
                },
                "no_behavior_change": True,
                "formal_consumers_changed": False,
            },
        },
    )
    _write_json(
        runtime / "trading_plan_brief_last.json",
        {
            "schema_version": "trading_plan_brief_v1",
            "generated_at": "2026-05-01T08:36:47+00:00",
            "status": "ok",
            "as_of_date": "2026-04-30",
            "market_breadth_crosscheck": {
                "status": "ready",
                "crosscheck_signal": "YELLOW",
                "breadth": 0.527,
                "no_behavior_change": True,
            },
            "stable_env_shadow_summary": {
                "schema_version": "stable_env_shadow_summary_v1",
                "status": "ready",
                "stable_env_shadow_hint": "mixed_or_divergent",
                "market_breadth": {"crosscheck_signal": "YELLOW", "breadth": 0.527},
                "sector_resonance": {
                    "status": "ready",
                    "sector_heat_resonance_score": 0.0,
                },
                "facts_only": True,
                "no_behavior_change": True,
                "formal_consumers_changed": False,
            },
        },
    )
    _write_json(
        runtime / "weekly_governance_review_last.json",
        {
            "generated_at": "2026-04-25T21:40:03+00:00",
            "window_end": "2026-04-23",
            "results": {},
            "facts_only": True,
        },
    )

    report = generate_weekly_s1_s3_readonly_probe_report(runtime_root=runtime, output_root=output, write=True)

    assert report["schema_version"] == "weekly_s1_s3_readonly_probe_v1"
    assert report["facts_only"] is True
    assert report["no_behavior_change"] is True
    assert report["formal_consumers_changed"] is False
    results = report["results"]
    brief_latest_status = _require_object(results["brief_latest_status"])
    weekly_latest_status = _require_object(results["weekly_latest_status"])
    market_breadth_crosscheck = _require_object(results["market_breadth_crosscheck"])
    stable_env_shadow_summary = _require_object(results["stable_env_shadow_summary"])
    sector_resonance = _require_object(stable_env_shadow_summary["sector_resonance"])
    assert brief_latest_status["status"] == "ready"
    assert weekly_latest_status["status"] == "stale_or_not_aligned"
    assert weekly_latest_status["needs_full_weekly_refresh_for_formal_latest"] is True
    assert market_breadth_crosscheck["crosscheck_signal"] == "YELLOW"
    assert stable_env_shadow_summary["stable_env_shadow_hint"] == "mixed_or_divergent"
    assert "sector_heat_resonance_level_code" not in sector_resonance
    assert "sector_heat_trend_phase_code" not in sector_resonance
    assert "orders" in report["forbidden_uses"]
    write_scope = _require_object(report["write_scope"])
    assert write_scope["status"] == "tmp_only"
    forbidden_outputs = write_scope["forbidden_outputs"]
    assert isinstance(forbidden_outputs, list)
    assert "runtime_data/weekly_governance_review_last.json" in forbidden_outputs

    last_path = output / "weekly_s1_s3_readonly_probe_last.json"
    assert last_path.exists()
    assert not (runtime / "trading_policy_tuning_last.json").exists()
    assert not (runtime / "position_sizing_mode_policy_last.json").exists()
    assert not (runtime / "governance" / "walk_forward_governance_report_last.json").exists()
    assert not (runtime / "alerts").exists()


def test_weekly_s1_s3_readonly_probe_no_write(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    report = generate_weekly_s1_s3_readonly_probe_report(runtime_root=runtime, write=False)

    assert _require_object(report["write_scope"])["status"] == "no_write"
    assert report["artifacts"] == {}
    assert not (runtime / "tmp" / "weekly_s1_s3_readonly_probe_last.json").exists()
