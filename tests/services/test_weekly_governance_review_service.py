"""
文件路径：tests/services/test_weekly_governance_review_service.py
文件名：test_weekly_governance_review_service.py
文件职责：验证 weekly_governance_review_service 的契约稳定（facts-only, monitoring-only）：
- 能生成 weekly_governance_review_last.json 与 history 回执
- 不依赖真实外部数据（通过 monkeypatch 依赖服务函数）
"""

from __future__ import annotations

import json
from pathlib import Path


def test_generate_weekly_governance_review_report_writes_ssot(tmp_path: Path, monkeypatch) -> None:
    # Patch output dirs to tmp (avoid polluting repo runtime_data).
    import zservices.preflight.weekly_governance_review_service as svc

    monkeypatch.setattr(svc, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "weekly_governance_review_last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "weekly_governance_review_history")
    written_alerts: list[dict] = []

    def _fake_write_alert_fact(**kwargs):
        written_alerts.append(dict(kwargs))
        out = tmp_path / "alerts" / "2026-02-06" / "alert.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("{}", encoding="utf-8")
        return out

    # Provide offline_eval_last snapshot input (A4 compare segment).
    (tmp_path / "trading_plan_offline_eval_last.json").write_text(
        json.dumps(
            {
                "window_end": "2026-02-06",
                "inputs": {
                    "team_arbitration_weight_policy_compare": {
                        "status": "ok",
                        "as_of_date": "2026-02-06",
                        "plan_path": "reports/trader_plans/2026-02-06/trading_plan_final.json",
                        "weights_effective": {"stable": 0.6, "trend": 0.4},
                        "weights_base": {"stable": 0.6, "trend": 0.4},
                        "weights_shadow": {"stable": 0.55, "trend": 0.45},
                        "delta_shadow_minus_base_abs_max": 0.05,
                        "facts_only": True,
                    }
                },
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Provide PositionSizing compare batch snapshot (fix-RL-1 Phase 1.5/2 evidence).
    (tmp_path / "position_sizing_mode_offline_compare_batch_last.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "batch_id": "test_batch",
                "generated_at": "2026-02-06T00:00:00Z",
                "status": "ok",
                "inputs_fingerprint": {
                    "sha1_12": "deadbeefcafe",
                    "inputs": {
                        "eval_horizon_trading_days": 60,
                        "mode_a": "kelly_cap_only",
                        "mode_b": "bayes_kelly",
                        "apply_mode": "enforce",
                        "snapshot_root": "runtime_data/stock_selection_history",
                        "plan_root_a": "reports/a",
                        "plan_root_b": "reports/b",
                        "max_trade_fraction_per_day": 0.5,
                        "require_evidence": True,
                    },
                },
                "inputs": {"window_ends": ["2026-02-06", "2026-01-30"], "resume": True, "continue_on_error": False},
                "usage_contract": {
                    "result_usage_scope": "historical_attribution_only",
                    "current_promote_guidance": "not_valid_for_current_promote_without_formal_current_pair",
                    "facts_only": True,
                },
                "items": [
                    {
                        "window_end": "2026-02-06",
                        "status": "ok",
                        "delta_total_return": -0.01,
                        "delta_max_drawdown": 0.005,
                        "delta_trade_count": -3,
                        "duration_sec": 1.0,
                    },
                    {
                        "window_end": "2026-01-30",
                        "status": "skipped",
                        "reason": "resume_skip_existing_ok",
                        "delta_total_return": -0.02,
                        "delta_max_drawdown": 0.006,
                        "delta_trade_count": -4,
                        "duration_sec": 0.0,
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Patch PositionSizing mode policy outputs to tmp.
    import zservices.trading.position_sizing_mode_policy_service as ps

    monkeypatch.setattr(ps, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(ps, "OUT_LAST", tmp_path / "position_sizing_mode_policy_last.json")
    monkeypatch.setattr(ps, "OUT_HIST_DIR", tmp_path / "position_sizing_mode_policy_history")
    monkeypatch.setattr(svc, "write_alert_fact", _fake_write_alert_fact)

    import zservices.trading.position_sizing_mode_offline_compare_service as psc

    monkeypatch.setattr(psc, "OUT_BATCH_LAST", tmp_path / "position_sizing_mode_offline_compare_batch_last.json")

    def _fake_compare_report(**kwargs):
        assert kwargs["window_ends_file"].endswith("runtime_data/window_ends_position_sizing_52.txt")
        assert kwargs["resume"] is True
        assert kwargs["continue_on_error"] is True
        return {
            "status": "ok",
            "batch_id": "weekly_compare_batch",
            "generated_at": "2026-02-06T01:00:00Z",
            "window_end": "2026-02-06",
        }

    monkeypatch.setattr(psc, "generate_position_sizing_mode_offline_compare_report", _fake_compare_report)

    import zservices.market_env.validation_report_service as mev

    monkeypatch.setattr(mev, "MARKET_ENV_VALIDATION_LAST_PATH", tmp_path / "market_env_validation_last.json")

    def _fake_market_env_validation(*, write: bool = True, **_kw):
        assert write is True
        return {
            "status": "ok",
            "summary": {
                "index_count_requested": 4,
                "index_count_ready": 4,
                "as_of_date_max": "2026-02-06",
                "semantic_agreement_rate_mean": 0.61,
            },
            "recommendations": [{"priority": "P0", "title": "扩正式多指数覆盖"}],
            "artifacts": {
                "last": str(tmp_path / "market_env_validation_last.json").replace("\\", "/"),
                "history": str(tmp_path / "market_env_validation_history" / "2026-02-06_demo.json").replace("\\", "/"),
            },
        }

    monkeypatch.setattr(mev, "generate_market_env_validation_report", _fake_market_env_validation)

    import zservices.sector.sector_validation_service as sev

    monkeypatch.setattr(sev, "SECTOR_ENV_VALIDATION_LAST_PATH", tmp_path / "sector_env_validation_last.json")

    def _fake_sector_env_validation(*, write: bool = True, **_kw):
        assert write is True
        return {
            "status": "research_only",
            "summary": {
                "summary_rows": 241,
                "data_end_date": "2026-02-06",
                "member_snapshot_effective_date": "2026-02-05",
                "member_snapshot_proxy_window_used": True,
                "ready_for_governed_reference": False,
                "claim_boundary": "research_only_member_snapshot_proxy",
            },
            "resonance_shadow_summary": {
                "status": "ready",
                "latest": {
                    "sector_heat_resonance_score": -0.55,
                },
                "switch_counts": {
                    "sector_heat_persistence_state": 8,
                },
                "no_behavior_change": True,
                "formal_consumers_changed": False,
            },
            "recommendations": [{"priority": "P0", "title": "先补板块成员历史快照"}],
            "artifacts": {
                "last": str(tmp_path / "sector_env_validation_last.json").replace("\\", "/"),
                "history": str(tmp_path / "sector_env_validation_history" / "2026-02-06_demo.json").replace("\\", "/"),
            },
        }

    monkeypatch.setattr(sev, "generate_sector_env_validation_report", _fake_sector_env_validation)

    # Patch walk-forward report module.
    import tools.diagnostics.walk_forward_governance_report as wf

    monkeypatch.setattr(wf, "OUT_LAST_JSON", tmp_path / "walk_forward_governance_report_last.json")
    monkeypatch.setattr(wf, "OUT_LAST_MD", tmp_path / "walk_forward_governance_report_last.md")

    def _fake_wf_report(*, max_files: int = 80, write: bool = True, **_kw):
        return {"status": "ok", "walk_forward": {"windows": [{"window_end": "2026-02-05"}]}}

    monkeypatch.setattr(wf, "generate_walk_forward_governance_report", _fake_wf_report)

    # Patch trading policy tuning.
    import zservices.trading.trading_plan_offline_evaluation_service as tp

    monkeypatch.setattr(tp, "POLICY_TUNING_OUT_LAST", tmp_path / "trading_policy_tuning_last.json")

    def _fake_tp_tuning(*, horizon_trading_days: int = 60, write: bool = True, **_kw):
        return {
            "status": "ok",
            "window_end": "2026-02-06",
            "best": {"candidate": {"cash_shift": 0.05, "turnover_scale": 1.0, "entry_delta_shift": 0.0}},
        }

    monkeypatch.setattr(tp, "generate_trading_policy_tuning_report", _fake_tp_tuning)

    (tmp_path / "market_breadth_daily_last.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "as_of_date": "2026-02-07",
                "source_trade_date": "2026-02-07",
                "breadth": 0.60,
                "health_state": "strong",
                "no_behavior_change": True,
                "market_state_crosscheck": {"status": "ready", "signal": "wrong_latest", "no_behavior_change": True},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    hist_dir = tmp_path / "market_breadth_daily_history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    (hist_dir / "2026-02-06_demo_market_breadth_daily.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "as_of_date": "2026-02-06",
                "source_trade_date": "2026-02-06",
                "breadth": 0.42,
                "down_breadth": 0.55,
                "net_breadth": -0.13,
                "health_state": "weak",
                "no_behavior_change": True,
                "market_state_crosscheck": {
                    "status": "ready",
                    "signal": "RED",
                    "risk_note": "index_up_but_sector_and_stock_down",
                    "index_direction": "up",
                    "sector_direction": "down",
                    "stock_direction": "down",
                    "stock_breadth": 0.42,
                    "sector_breadth_ratio": 0.38,
                    "no_behavior_change": True,
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    out = svc.generate_weekly_governance_review_report(write=True)
    assert out.get("status") in {"ok", "partial_error"}

    assert (tmp_path / "weekly_governance_review_last.json").exists()
    obj = json.loads((tmp_path / "weekly_governance_review_last.json").read_text(encoding="utf-8"))
    assert obj.get("facts_only") is True
    assert obj.get("window_end") == "2026-02-06"

    arts = obj.get("artifacts") or {}
    assert "weekly_governance_review_last" in arts
    assert "weekly_governance_review_history" in arts
    assert "current_fair25d_offline_eval" in arts
    assert "market_breadth_daily" in arts
    assert "market_env_validation_last" in arts
    assert "sector_env_validation_last" in arts

    res = obj.get("results") if isinstance(obj.get("results"), dict) else {}
    walk_forward = res.get("walk_forward_governance_report") if isinstance(res, dict) else None
    assert isinstance(walk_forward, dict)
    assert walk_forward.get("status") == "unavailable"
    assert walk_forward.get("reason") == "isolated_offline_eval_history_not_configured"
    market_env_policy = res.get("market_env_trader_weight_policy") if isinstance(res, dict) else None
    assert isinstance(market_env_policy, dict)
    assert market_env_policy.get("status") == "skipped"
    assert market_env_policy.get("reason") == "market_env_trader_policy_default_refresh_retired"
    market_breadth = res.get("market_breadth_crosscheck") if isinstance(res, dict) else None
    assert isinstance(market_breadth, dict)
    assert market_breadth.get("status") == "ready"
    assert market_breadth.get("crosscheck_signal") == "RED"
    assert market_breadth.get("risk_note") == "index_up_but_sector_and_stock_down"
    assert market_breadth.get("index_direction") == "up"
    assert market_breadth.get("sector_direction") == "down"
    assert market_breadth.get("stock_direction") == "down"
    assert market_breadth.get("facts_only") is True
    assert market_breadth.get("no_behavior_change") is True
    assert "orders" in market_breadth.get("forbidden_uses", [])
    assert "market_breadth_daily_history" in str(market_breadth.get("source_path") or "")
    market_env_validation = res.get("market_env_validation") if isinstance(res, dict) else None
    assert isinstance(market_env_validation, dict)
    assert market_env_validation.get("status") == "ok"
    assert market_env_validation.get("facts_only") is True
    assert (market_env_validation.get("summary") or {}).get("index_count_ready") == 4
    sector_env_validation = res.get("sector_env_validation") if isinstance(res, dict) else None
    assert isinstance(sector_env_validation, dict)
    assert sector_env_validation.get("status") == "research_only"
    assert sector_env_validation.get("facts_only") is True
    assert (sector_env_validation.get("summary") or {}).get("claim_boundary") == "research_only_member_snapshot_proxy"
    stable_shadow = res.get("stable_env_shadow_summary") if isinstance(res, dict) else None
    assert isinstance(stable_shadow, dict)
    assert stable_shadow.get("schema_version") == "stable_env_shadow_summary_v1"
    assert stable_shadow.get("stable_env_shadow_hint") == "risk_off_confirmed"
    assert stable_shadow.get("no_behavior_change") is True
    assert "orders" in stable_shadow.get("forbidden_uses", [])
    assert "sector_heat_resonance_level_code" not in (stable_shadow.get("sector_resonance") or {})
    assert "sector_heat_trend_phase_code" not in (stable_shadow.get("sector_resonance") or {})
    snap = res.get("team_arbitration_weight_policy_compare") if isinstance(res, dict) else None
    assert isinstance(snap, dict)
    assert snap.get("status") == "ok"
    assert snap.get("facts_only") is True

    ps_result = res.get("position_sizing_mode_offline_compare_batch") if isinstance(res, dict) else None
    assert isinstance(ps_result, dict)
    assert ps_result.get("facts_only") is True
    assert ps_result.get("status") == "skipped"
    assert ps_result.get("reason") == "bayes_kelly_default_maintenance_retired"
    assert (ps_result.get("usage_contract") or {}).get("result_usage_scope") == "explicit_research_only"
    rm_obj = ps_result.get("reason_metrics")
    rm = rm_obj if isinstance(rm_obj, dict) else {}
    assert int(rm.get("n_total") or 0) >= 0

    pol = res.get("position_sizing_mode_policy") if isinstance(res, dict) else None
    assert isinstance(pol, dict)
    assert pol.get("facts_only") is True
    assert pol.get("status") == "skipped"
    assert pol.get("reason") == "bayes_kelly_default_maintenance_retired"
    assert (pol.get("usage_contract") or {}).get("result_usage_scope") == "explicit_auto_bayes_research_only"
    auto_review = res.get("position_sizing_auto_review") if isinstance(res, dict) else None
    assert isinstance(auto_review, dict)
    assert auto_review.get("facts_only") is True
    assert auto_review.get("status") == "skipped"
    trader_style = res.get("trader_style_snapshot") if isinstance(res, dict) else None
    assert isinstance(trader_style, dict)
    assert trader_style.get("status") == "skipped"
    assert trader_style.get("reason") == "retired_human_readboard_only"
    compare_refresh = res.get("position_sizing_mode_compare_refresh") if isinstance(res, dict) else None
    assert isinstance(compare_refresh, dict)
    assert compare_refresh.get("status") == "skipped"
    assert compare_refresh.get("reason") == "bayes_kelly_default_maintenance_retired"
    assert not written_alerts

    hist_dir = tmp_path / "weekly_governance_review_history"
    assert hist_dir.exists()
    assert any(p.name.endswith("_weekly_governance_review.json") for p in hist_dir.glob("*.json"))
