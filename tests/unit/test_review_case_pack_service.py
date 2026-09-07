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

import zservices.preflight.review_case_pack_service as review_case_pack_service
from zservices.preflight.review_case_pack_service import generate_review_case_pack_report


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


def test_runtime_reader_and_appendix_preserve_actual_preferred_root_path(tmp_path: Path) -> None:
    preferred_root = tmp_path / "research_runtime"
    source_path = preferred_root / "paper_trading_last.json"
    _write_json(source_path, {"as_of_date": "2026-06-18"})

    payload, loaded_path = review_case_pack_service._try_read_runtime_json_with_path(
        relative_path=Path("paper_trading_last.json"),
        preferred_root=preferred_root,
    )
    assert payload is not None
    assert loaded_path == source_path

    references, missing = review_case_pack_service._build_analysis_appendix_references(
        preferred_root=preferred_root,
    )
    paper_reference = next(row for row in references if row["key"] == "paper_trading_last")
    assert paper_reference["snapshot_path"] == source_path.as_posix()
    assert "paper_trading_last" not in missing


def test_review_case_pack_passes_actual_team_snapshot_path_to_formal_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-18"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {"trading_plan": {"orders": []}, "trade_gate": {}, "diagnostics": {}, "signals": []},
    )
    preferred_root = tmp_path / "research_runtime"
    team_path = preferred_root / "team_seat_budget_last.json"
    _write_json(
        team_path,
        {
            "inputs": {
                "account_source": "ssot(runtime_data/accounting)",
                "account_snapshot_path": "runtime_data/accounting/account_snapshot_last.json",
            }
        },
    )

    captured: list[Path | None] = []

    def _capture_guard(*, key: str, payload: object, loaded_path: object | None = None) -> object:
        _ = (key, payload)
        captured.append(loaded_path if isinstance(loaded_path, Path) else None)
        return payload

    monkeypatch.setattr(review_case_pack_service, "filter_formal_team_snapshot_payload", _capture_guard)
    out = generate_review_case_pack_report(
        as_of_date=as_of,
        source_lane="real",
        output_root=preferred_root,
        write=False,
    )

    assert captured == [team_path]
    sources = _json_object(out, "input_sources")
    assert sources["team_seat_budget_last"] == team_path.as_posix()
