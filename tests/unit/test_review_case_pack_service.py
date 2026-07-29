"""
文件路径：tests/unit/test_review_case_pack_service.py
文件名：test_review_case_pack_service.py
文件职责：验证统一复盘案卷只读聚合多份 SSOT，并把结论收口到固定 7 大区块。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard

import pytest

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.review_case_pack_service import generate_review_case_pack_report
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(_is_json_dict(row) for row in value)


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert _is_json_rows(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def _effective_scores_bounded_transfer_review_payload() -> dict[str, Any]:
    return {
        "status": "ok",
        "field": "effective_scores",
        "apply_path": "bounded_responsibility_transfer",
        "apply_path_status": "ready_for_bounded_transfer_review",
        "system_review_status": "blocked",
        "ready_for_deletion_discussion": True,
        "ready_for_formal_deletion": False,
        "formal_behavior_apply_allowed": False,
        "blocking_reason": "formal_behavior_blocked_but_bounded_transfer_review_allowed",
        "headline": "Step C 系统级复核：effective_scores 当前为 blocked，ready_for_deletion_discussion=yes，ready_for_formal_deletion=no",
        "hard_blockers": ["rl_closure_readiness_not_ready"],
        "path_blockers": [],
        "soft_warnings": [
            "effective_scores_replacement_source_shadow_ready",
            "effective_scores_explicit_bounded_transfer_contract_ready",
        ],
        "bounded_transfer_review": {
            "owner_module": "StockSelector effective scoring + RL post-processing diagnostics",
            "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
            "replacement_source": "effective_scores_rank_based",
            "replacement_policy": "rank_based_effective_score_v1",
            "behavior_delta_scope": {
                "allowed_changes": [
                    "confidence",
                    "raw_strength",
                    "effective_selection_score",
                ],
                "forbidden_changes": [
                    "target_position",
                    "action_hint",
                    "projection",
                    "seat_action_mode",
                    "orders",
                    "positions",
                    "reward",
                    "observation",
                    "action_space",
                    "rl_training_label",
                ],
            },
            "risk_bounds": [
                "no_order_or_position_change",
                "formal_rl_mainline_change_allowed_must_remain_false",
                "ready_for_formal_deletion_must_remain_false",
            ],
            "rollback_plan": "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only",
            "system_evidence_status": "review_ready_but_formal_behavior_blocked",
            "manual_review_required": True,
            "formal_deletion_allowed": False,
            "formal_behavior_apply_allowed": False,
            "ready_for_formal_deletion": False,
        },
    }






def test_review_case_pack_report_distinguishes_risk_blocked_no_order_from_low_conviction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-04-10"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {"orders": [], "status": "no_signals", "reason": "no_trader_signals"},
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {
                "risk_hard_limits": {"status": "risk_blocked"},
            },
            "trader_evidence": {
                "seat_state_snapshot_summary_by_trader": {
                    "stable": {
                        "constraints_applied": ["global_risk_blocked", "no_owned_signals_today"],
                        "evidence_source_summary": {"risk_hard_limits_status": "risk_blocked"},
                    }
                }
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    codes = [str(item.get("code") or "") for item in _json_rows(out, "local_hypothesis_candidates")]
    assert "risk_hard_limits_blocked_no_order" in codes
    assert "low_conviction_or_no_valid_order" not in codes


def test_review_case_pack_report_builds_focus_targets_from_formal_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-26"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "signals": [
                {"symbol": "300054.SZ", "target_position": 0.15, "team_score": 0.9, "confidence": 0.8, "owner_trader": "trend"},
                {"symbol": "300274.SZ", "target_position": 0.15, "team_score": 0.8, "confidence": 0.7, "owner_trader": "explorer"},
                {"symbol": "603019.SH", "target_position": 0.22, "team_score": 0.6, "confidence": 0.9, "owner_trader": "stable"},
                {"symbol": "600549.SH", "target_position": 0.0, "signal_action": "sell", "owner_trader": "stable"},
            ],
            "trading_plan": {
                "orders": [
                    {"symbol": "300054.SZ", "action": "buy", "owner_trader": "trend"},
                    {"symbol": "300274.SZ", "action": "buy", "owner_trader": "explorer"},
                    {"symbol": "603019.SH", "action": "buy", "owner_trader": "stable"},
                    {"symbol": "600549.SH", "action": "sell", "owner_trader": "stable"},
                ],
                "status": "ok",
            },
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {},
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    focus_targets = _json_rows(_json_object(out, "selected_targets_summary"), "focus_targets")
    assert [str(item["symbol"]) for item in focus_targets] == ["603019.SH", "300054.SZ", "300274.SZ"]
    assert all(str(item.get("symbol") or "") != "600549.SH" for item in focus_targets)


def test_review_case_pack_report_reads_final_only_historical_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-18"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {"orders": [], "status": "ok"},
            "trade_gate": {"trade_enabled": True},
            "diagnostics": {},
            "signals": [],
        },
    )

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    assert out["status"] == "ok"
    assert str(_json_object(out, "input_sources")["formal_team_plan"]).endswith(
        "reports/trader_plans/2026-06-18/trading_plan_final.json"
    )
