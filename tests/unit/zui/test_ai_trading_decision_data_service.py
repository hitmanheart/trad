"""
文件路径：tests/unit/zui/test_ai_trading_decision_data_service.py
文件名：test_ai_trading_decision_data_service.py
文件职责：验证交易计划页只消费同日、摘要闭合的 validated A 轨研究产物。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from zui.services import ai_trading_decision_data_service as data_service
from zui.services.ai_trading_decision_data_service import (
    resolve_ai_trading_decision_research_view_for_date,
)

TRADERS = ("stable", "trend", "opportunistic", "explorer")
AS_OF_DATE = "2026-08-26"
FINGERPRINT = "a" * 64
REQUEST_ID = "atd_" + "b" * 32


def _dict(value: object) -> dict[str, object]:
    assert isinstance(value, Mapping)
    return dict(value)


def _rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    assert all(isinstance(row, Mapping) for row in value)
    return [dict(row) for row in value]


def _strings(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return list(value)


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _digest(value: object) -> str:
    content = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _write_formal_source(tmp_path: Path) -> dict[str, object]:
    relative_path = Path("reports/trader_plans") / AS_OF_DATE / "trading_plan_final.json"
    source_path = tmp_path / relative_path
    _write_json(source_path, _formal_plan())
    return {
        "source_paths": {"formal_plan": relative_path.as_posix()},
        "upstream_identity_refs": {
            "formal_plan_content_digest": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        },
    }


def _plan_root_digest(plan_root: Path) -> str:
    files = sorted(path for path in plan_root.glob("trading_plan_*.json") if path.is_file())
    return _digest(
        {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in files
        }
    )


def _write_selected_plan(
    *,
    research_root: Path,
    selection_source: str,
    execution_date: str,
    request_id: str,
    fingerprint: str,
    policy_version: str,
) -> None:
    plan_kind = "a_validated" if selection_source == "validated" else "a_fallback"
    relative_root = (
        Path("plans") / "A" / "validated" / AS_OF_DATE / request_id
        if selection_source == "validated"
        else Path("plans") / "A" / "fallback" / AS_OF_DATE
    )
    plan_root = research_root / relative_root
    shadow: dict[str, object] = {
        "schema_version": "ai_trading_decision_shadow_plan_v1",
        "as_of_date": AS_OF_DATE,
        "plan_kind": plan_kind,
        "immutable": True,
    }
    if selection_source == "validated":
        shadow.update(
            {
                "request_id": request_id,
                "ai_input_fingerprint": fingerprint,
                "policy_version": policy_version,
            }
        )
    plan: dict[str, object] = {
        "research_only": True,
        "track_id": "A",
        "execution_allowed": selection_source == "validated",
        "shadow_plan": shadow,
        "plan_metadata": {
            "as_of_date": AS_OF_DATE,
            "plan_type": "research_shadow",
        },
        "signals": [
            {
                "symbol": _symbol(0),
                "owner_trader": "stable",
                "target_position": 0.05,
            }
        ],
        "trading_plan": {
            "status": "ready",
            "orders": [
                {
                    "action": "buy",
                    "action_type": "buy",
                    "symbol": _symbol(0),
                    "owner_trader": "stable",
                    "quantity": 100,
                    "value": 1000.0,
                }
            ],
        },
    }
    for trader in (*TRADERS, "final"):
        _write_json(plan_root / f"trading_plan_{trader}.json", plan)
    _write_json(
        research_root / "execution_selections" / "A" / f"{execution_date}.json",
        {
            "schema_version": "ai_trading_decision_execution_selection_v1",
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": AS_OF_DATE,
            "execution_date": execution_date,
            "selection_source": selection_source,
            "selected_plan_path": relative_root.as_posix(),
            "selected_plan_content_digest": _plan_root_digest(plan_root),
            "request_id": request_id,
            "ai_input_fingerprint": fingerprint,
            "policy_version": policy_version,
            "execution_allowed": selection_source == "validated",
            "immutable": True,
        },
    )


def _symbol(index: int) -> str:
    return f"{index + 1:06d}.SZ"


def _formal_plan(as_of_date: str = AS_OF_DATE) -> dict[str, object]:
    return {
        "plan_metadata": {
            "as_of_date": as_of_date,
            "plan_type": "official",
        },
        "signals": [
            {
                "owner_trader": trader,
                "symbol": _symbol(index),
                "target_position": 0.05,
            }
            for index, trader in enumerate(TRADERS)
        ],
    }


def _seed_valid_bundle(tmp_path: Path) -> tuple[Path, Path]:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    compact_request: dict[str, object] = {
        "schema_version": "ai_trading_decision_compact_request_v4",
        "status": "ready",
        "track_id": "A",
        "research_only": True,
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {
            "as_of_date": AS_OF_DATE,
            "execution_date": "2026-08-27",
        },
        "model_input": {
            "traders": {
                trader: {
                    "policy_raw_target_rows": [
                        {
                            "symbol": _symbol(index),
                            "rl_target_position_seat_local": 0.1,
                        }
                    ],
                    "account": {"positions": []},
                    "eligible_symbols": [_symbol(index)],
                }
                for index, trader in enumerate(TRADERS)
            }
        },
    }
    response: dict[str, object] = {
        "schema_version": "trading_decision_v2",
        "ai_input_fingerprint": FINGERPRINT,
        "status": "ready",
        "external_evidence": [],
        "decisions_by_trader": {
            trader: {
                "status": "ready",
                "targets": [
                    {
                        "symbol": _symbol(index),
                        "target_position_seat_local": 0.2,
                        "reason_codes": ["raw_override"],
                        "evidence_refs": [
                            f"/model_input/traders/{trader}/policy_raw_target_rows/0"
                        ],
                    }
                ],
                "abstain_reason": None,
            }
            for index, trader in enumerate(TRADERS)
        },
        "portfolio_targets": [
            {
                "symbol": _symbol(index),
                "target_position_account": 0.1,
                "source_traders": [trader],
            }
            for index, trader in enumerate(TRADERS)
        ],
    }
    target: dict[str, object] = {
        "schema_version": "ai_research_target_plan_v1",
        "track_id": "A",
        "research_only": True,
        "status": "ready",
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {"as_of_date": AS_OF_DATE},
        "seats": {
            trader: {
                "status": "accepted",
                "decision_source": "ai_trading_decision",
                "targets": [
                    {
                        "symbol": _symbol(index),
                        "target_position_seat_local": 0.2,
                    }
                ],
                "rejection_reasons": [],
            }
            for index, trader in enumerate(TRADERS)
        },
        "portfolio_targets": [
            {
                "symbol": _symbol(index),
                "target_position_account": 0.1,
                "source_traders": [trader],
            }
            for index, trader in enumerate(TRADERS)
        ],
    }
    outbox: dict[str, object] = {
        "request_id": REQUEST_ID,
        "as_of_date": AS_OF_DATE,
        "ai_input_fingerprint": FINGERPRINT,
        "compact_request": compact_request,
        "policy": {
            "schema_version": "ai_trading_decision_policy_v4",
            "policy_version": "policy-v1",
        },
    }
    outbox["policy_sha256"] = _digest(outbox["policy"])
    outbox["outbox_sha256"] = _digest(outbox)
    _write_json(research_root / "outbox" / f"{REQUEST_ID}.json", outbox)

    candidate_root = research_root / "history" / AS_OF_DATE / REQUEST_ID
    _write_json(candidate_root / "response.validated.json", response)
    _write_json(candidate_root / "target_portfolio.json", target)
    _write_json(
        candidate_root / "manifest.json",
        {
            "schema_version": "ai_trading_decision_research_manifest_v1",
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": AS_OF_DATE,
            "validated_at": "2026-08-26T12:00:00+00:00",
            "policy_version": "policy-v1",
            "ai_input_fingerprint": FINGERPRINT,
            "outbox_sha256": outbox["outbox_sha256"],
            "response_sha256": _digest(response),
            "target_portfolio_sha256": _digest(target),
        },
    )
    _write_json(
        research_root / "inbox" / REQUEST_ID / "validator_receipt.json",
        {
            "schema_version": "ai_trading_decision_validator_receipt_v1",
            "status": "validated",
            "request_id": REQUEST_ID,
            "published_paths": {
                "manifest": (candidate_root / "manifest.json").as_posix(),
                "target": (candidate_root / "target_portfolio.json").as_posix(),
                "response": (candidate_root / "response.validated.json").as_posix(),
            },
        },
    )
    _write_selected_plan(
        research_root=research_root,
        selection_source="validated",
        execution_date="2026-08-27",
        request_id=REQUEST_ID,
        fingerprint=FINGERPRINT,
        policy_version="policy-v1",
    )
    return policy_path, research_root


def _resolve(tmp_path: Path, *, as_of_date: str = AS_OF_DATE) -> dict[str, object]:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    return resolve_ai_trading_decision_research_view_for_date(
        as_of_date=as_of_date,
        formal_plan=_formal_plan(as_of_date),
        policy_path=policy_path,
        research_root=research_root,
        project_root=tmp_path,
    )


def test_exact_date_validated_bundle_is_ready(tmp_path: Path) -> None:
    _seed_valid_bundle(tmp_path)

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert result["enabled"] is True
    assert result["research_only"] is True
    assert len(_rows(result["target_rows"])) == 4
    assert result["execution_date"] == "2026-08-27"
    assert result["execution_allowed"] is True
    assert result["execution_boundary_status"] == "allowed"
    assert _dict(result["selected_plan"])["track_id"] == "A"
    assert _dict(result["technical_difference"])["status"] == "ready"
    assert _dict(result["research_activity"]) == {
        "external_evidence_count": None,
        "capture_time": None,
        "capture_time_scope": None,
        "exact_tool_capture_time": None,
        "tool_call_count": None,
        "event_scan_due": None,
        "event_scan_status": None,
    }


def test_validated_view_projects_same_request_research_activity(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    outbox_path = research_root / "outbox" / f"{REQUEST_ID}.json"
    outbox = _dict(json.loads(outbox_path.read_text(encoding="utf-8")))
    compact = _dict(outbox["compact_request"])
    model_input = _dict(compact["model_input"])
    model_input["evidence"] = {"event_risk": {"scan_due": True}}
    compact["model_input"] = model_input
    outbox["compact_request"] = compact
    outbox.pop("outbox_sha256")
    outbox["outbox_sha256"] = _digest(outbox)
    _write_json(outbox_path, outbox)
    manifest_path = research_root / "history" / AS_OF_DATE / REQUEST_ID / "manifest.json"
    manifest = _dict(json.loads(manifest_path.read_text(encoding="utf-8")))
    manifest["outbox_sha256"] = outbox["outbox_sha256"]
    manifest["research_evidence"] = {"external_evidence_count": 0}
    manifest["runner_identity"] = {"tool_call_count": 0}
    _write_json(manifest_path, manifest)
    receipt_path = research_root / "inbox" / REQUEST_ID / "runner_receipt.json"
    _write_json(receipt_path, {
        "schema_version": "ai_trading_decision_runner_receipt_v2",
        "request_id": REQUEST_ID,
        "status": "success",
        "tool_activity_status": "none_observed",
        "tool_names": [],
    })

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert _dict(result["research_activity"]) == {
        "external_evidence_count": 0,
        "capture_time": None,
        "capture_time_scope": None,
        "exact_tool_capture_time": None,
        "tool_call_count": 0,
        "event_scan_due": True,
        "event_scan_status": "not_observed",
    }

    date_receipt = research_root / "event-risk" / "scan_receipts" / f"{AS_OF_DATE}.json"
    _write_json(date_receipt, {"request_id": "atd_" + "c" * 32, "status": "attempted"})
    assert _dict(_resolve(tmp_path)["research_activity"])["event_scan_status"] == "not_observed"

    _write_json(receipt_path, {
        "schema_version": "ai_trading_decision_runner_receipt_v2",
        "request_id": REQUEST_ID,
        "status": "success",
        "tool_activity_status": "observed",
        "tool_names": ["tushareMcp.share_float"],
    })
    assert _dict(_resolve(tmp_path)["research_activity"])["event_scan_status"] == "attempted"

    _write_json(date_receipt, {"request_id": "atd_" + "c" * 32, "status": "not_observed"})
    assert _dict(_resolve(tmp_path)["research_activity"])["event_scan_status"] == "attempted"

    _write_json(receipt_path, {
        "schema_version": "ai_trading_decision_runner_receipt_v2",
        "request_id": REQUEST_ID,
        "status": "success",
        "tool_activity_status": "observed",
        "tool_names": ["tushareMcp.daily_basic"],
    })
    assert _dict(_resolve(tmp_path)["research_activity"])["event_scan_status"] == "not_observed"

    _write_json(receipt_path, {
        "schema_version": "ai_trading_decision_runner_receipt_v2",
        "request_id": REQUEST_ID,
        "status": "success",
        "tool_activity_status": "observed",
    })
    assert _dict(_resolve(tmp_path)["research_activity"])["event_scan_status"] is None

    _write_json(receipt_path, {
        "schema_version": "ai_trading_decision_runner_receipt_v2",
        "request_id": "atd_" + "c" * 32,
        "status": "success",
        "tool_activity_status": "observed",
        "tool_names": ["tushareMcp.share_float"],
    })
    assert _dict(_resolve(tmp_path)["research_activity"])["event_scan_status"] is None


def test_validated_read_model_drops_legacy_fallback_diagnostics_without_rewriting_history(
    tmp_path: Path,
) -> None:
    _seed_valid_bundle(tmp_path)
    plan_root = (
        tmp_path
        / "runtime_data"
        / "research"
        / "ai_trading_decision"
        / "plans"
        / "A"
        / "validated"
        / AS_OF_DATE
        / REQUEST_ID
    )
    final_path = plan_root / "trading_plan_final.json"
    original_text = final_path.read_text(encoding="utf-8")
    final = _dict(json.loads(original_text))
    final["diagnostics"] = {
        "fallback_mode": "trader_models",
        "a_fallback_order_adapter": {"order_count": 99},
        "nested": {
            "items": [
                {
                    "fallback_mode": "trader_models",
                    "a_fallback_order_adapter": {"order_count": 98},
                    "kept_fact": "unchanged",
                }
            ]
        },
        "executable_orders": {"order_count": 99, "summary": {"order_count": 99}},
        "ai_target_order_adapter": {
            "order_count": 99,
            "order_diagnostics": {"order_count": 99, "summary": {"order_count": 99}},
        },
    }
    final["trade_gate"] = {"evidence": {"plan_summary": {"order_count": 99}}}
    final["trader_evidence"] = {"plan_summary": {"order_count": 99}}
    _write_json(final_path, final)
    sealed_history_text = final_path.read_text(encoding="utf-8")
    selection_path = (
        tmp_path
        / "runtime_data"
        / "research"
        / "ai_trading_decision"
        / "execution_selections"
        / "A"
        / "2026-08-27.json"
    )
    selection = _dict(json.loads(selection_path.read_text(encoding="utf-8")))
    selection["selected_plan_content_digest"] = _plan_root_digest(plan_root)
    _write_json(selection_path, selection)

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    selected = _dict(result["selected_plan"])
    diagnostics = _dict(selected["diagnostics"])
    assert "fallback_mode" not in diagnostics
    assert "a_fallback_order_adapter" not in diagnostics
    nested = _dict(diagnostics["nested"])
    assert isinstance(nested["items"], list)
    nested_item = _dict(nested["items"][0])
    assert "fallback_mode" not in nested_item
    assert "a_fallback_order_adapter" not in nested_item
    assert nested_item["kept_fact"] == "unchanged"
    assert _dict(diagnostics["executable_orders"])["order_count"] == 1
    assert _dict(_dict(diagnostics["ai_target_order_adapter"])["order_diagnostics"])["order_count"] == 1
    assert _dict(_dict(_dict(selected["trade_gate"])["evidence"])["plan_summary"])["order_count"] == 1
    assert _dict(_dict(selected["trader_evidence"])["plan_summary"])["order_count"] == 1
    assert final_path.read_text(encoding="utf-8") == sealed_history_text
    assert final_path.read_text(encoding="utf-8") != original_text


def test_validated_read_model_hides_legacy_f_raw_account_snapshot_without_rewriting_history() -> None:
    legacy = {
        "plan_inputs": {
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "as_of_date": "2026-09-29",
                        "artifacts": {
                            "account_snapshot_last_path": "runtime_data/accounting/account_snapshot_last.json",
                            "team_account_exposure_last_path": "runtime_data/team_account_exposure_last.json",
                            "team_seat_budget_last_path": "runtime_data/team_seat_budget_last.json",
                        },
                        "seats": {
                            "stable": {"cash": 100.0},
                            "trend": {"cash": 100.0},
                        },
                    }
                }
            }
        },
        "trader_evidence": {
            "seat_state_snapshot_summary": {
                "seat_count": 4,
                "seats_preview": ["stable", "trend"],
                "source_versions": {"budget_version": "team_seat_budget_v1"},
            },
            "seat_state_snapshot_summary_by_trader": {"stable": {"cash": 100.0}},
        },
    }

    projected = data_service._project_validated_plan_read_model(legacy)
    snapshot = _dict(
        _dict(_dict(projected["plan_inputs"])["default"])["portfolio_context"]
    )["seat_state_snapshot"]
    assert _dict(snapshot)["account_scope"] == "legacy_inconsistent"
    assert _dict(snapshot)["seats"] == {}
    assert _dict(_dict(projected["trader_evidence"])["seat_state_snapshot_summary"])[
        "account_evidence_status"
    ] == "legacy_inconsistent"
    assert _dict(projected["trader_evidence"])["seat_state_snapshot_summary_by_trader"] == {}
    assert "F_RAW" in str(
        _dict(_dict(projected["trader_evidence"])["seat_state_snapshot_summary"])["warning"]
    )
    assert legacy["plan_inputs"]["default"]["portfolio_context"]["seat_state_snapshot"]["seats"]


def test_current_policy_upgrade_does_not_hide_sealed_historical_plan(
    tmp_path: Path,
) -> None:
    policy_path, _ = _seed_valid_bundle(tmp_path)
    current_policy = _dict(json.loads(policy_path.read_text(encoding="utf-8")))
    current_policy["policy_version"] = "policy-v2"
    _write_json(policy_path, current_policy)

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert result["policy_version"] == "policy-v1"


@pytest.mark.parametrize("plan_permission", [False, None, "true", 1])
def test_validated_read_model_denies_legacy_plan_permission_without_rewriting_artifact(
    tmp_path: Path,
    plan_permission: object,
) -> None:
    _seed_valid_bundle(tmp_path)
    plan_path = (
        tmp_path
        / "runtime_data"
        / "research"
        / "ai_trading_decision"
        / "plans"
        / "A"
        / "validated"
        / AS_OF_DATE
        / REQUEST_ID
        / "trading_plan_final.json"
    )
    original = _dict(json.loads(plan_path.read_text(encoding="utf-8")))
    if plan_permission is None:
        original.pop("execution_allowed", None)
    else:
        original["execution_allowed"] = plan_permission
    original["alpha_eligible"] = False
    _write_json(plan_path, original)
    sealed_text = plan_path.read_text(encoding="utf-8")

    selection_path = (
        tmp_path
        / "runtime_data"
        / "research"
        / "ai_trading_decision"
        / "execution_selections"
        / "A"
        / "2026-08-27.json"
    )
    selection = _dict(json.loads(selection_path.read_text(encoding="utf-8")))
    selection["execution_allowed"] = True
    selection["alpha_eligible"] = True
    plan_root = plan_path.parent
    selection["selected_plan_content_digest"] = _plan_root_digest(plan_root)
    _write_json(selection_path, selection)

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    selected = _dict(result["selected_plan"])
    assert result["execution_allowed"] is False
    assert result["execution_boundary_status"] == (
        "missing" if plan_permission is None else "denied"
    )
    assert selected.get("execution_allowed") == plan_permission
    assert selected["alpha_eligible"] is True
    assert plan_path.read_text(encoding="utf-8") == sealed_text


@pytest.mark.parametrize("selection_permission", [None, False, "true", 1])
def test_validated_read_model_fails_closed_when_selection_permission_is_invalid(
    tmp_path: Path,
    selection_permission: object,
) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    selection_path = (
        research_root
        / "execution_selections"
        / "A"
        / "2026-08-27.json"
    )
    selection = _dict(json.loads(selection_path.read_text(encoding="utf-8")))
    if selection_permission is None:
        selection.pop("execution_allowed", None)
    else:
        selection["execution_allowed"] = selection_permission
    _write_json(selection_path, selection)

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert result["execution_allowed"] is False
    assert result["execution_boundary_status"] == (
        "missing" if selection_permission is None else "denied"
    )
    selected = _dict(result["selected_plan"])
    assert selected["execution_allowed"] is True


def test_historical_plan_rejects_tampered_frozen_policy(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    outbox_path = research_root / "outbox" / f"{REQUEST_ID}.json"
    outbox = _dict(json.loads(outbox_path.read_text(encoding="utf-8")))
    frozen_policy = _dict(outbox["policy"])
    frozen_policy["policy_version"] = "policy-v2"
    outbox["policy"] = frozen_policy
    outbox["policy_sha256"] = "invalid"
    outbox.pop("outbox_sha256")
    outbox["outbox_sha256"] = _digest(outbox)
    _write_json(outbox_path, outbox)
    manifest_path = research_root / "history" / AS_OF_DATE / REQUEST_ID / "manifest.json"
    manifest = _dict(json.loads(manifest_path.read_text(encoding="utf-8")))
    manifest["outbox_sha256"] = outbox["outbox_sha256"]
    _write_json(manifest_path, manifest)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_outbox_policy_version_mismatch" in _strings(result["blockers"])
    assert "ai_outbox_policy_sha256_invalid" in _strings(result["blockers"])


def test_technical_difference_gap_does_not_hide_validated_plan(
    tmp_path: Path,
    monkeypatch,
) -> None:
    _seed_valid_bundle(tmp_path)
    monkeypatch.setattr(
        data_service,
        "build_ai_trading_decision_technical_difference_view_model",
        lambda **_: {
            "status": "unavailable",
            "research_only": True,
            "write_performed": False,
            "performance_evidence": False,
            "blockers": ["policy_raw_holding_incomplete:stable:000001.SZ"],
            "rows": [],
        },
    )

    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert result["enabled"] is True
    assert result["selection_source"] == "validated"
    assert result["target_rows"]
    assert _dict(result["selected_plan"])["track_id"] == "A"
    technical = _dict(result["technical_difference"])
    assert technical["status"] == "unavailable"
    assert technical["blockers"] == ["policy_raw_holding_incomplete:stable:000001.SZ"]
    assert "ai_technical_difference_unavailable" not in _strings(result.get("blockers", []))


@pytest.mark.parametrize(
    ("finished_at", "validated_at", "expected_permission", "expected_boundary"),
    [
        ("2026-08-27T01:28:00+00:00", "2026-08-27T01:29:00+00:00", True, "allowed"),
        ("2026-08-27T01:30:00+00:00", "2026-08-27T01:31:00+00:00", False,
         "a_execution_selection_not_ready_before_open"),
        ("2026-08-27T01:28:00+00:00", "", False,
         "a_execution_selection_open_timing_unavailable"),
    ],
)
@pytest.mark.parametrize("timing_source", ["manifest", "selection", "both"])
def test_exact_date_authorized_rerun_uses_normal_validated_plan(
    tmp_path: Path,
    finished_at: str,
    validated_at: str,
    expected_permission: bool,
    expected_boundary: str,
    timing_source: str,
) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    candidate_root = research_root / "history" / AS_OF_DATE / REQUEST_ID
    manifest_path = candidate_root / "manifest.json"
    manifest = _dict(json.loads(manifest_path.read_text(encoding="utf-8")))
    manifest["decision_timing"] = "premarket" if timing_source == "selection" else "authorized_rerun"
    manifest["alpha_eligible"] = False
    manifest["incident_recovery"] = {
        "mode": "authorized_rerun",
        "incident_id": "c" * 64,
    }
    _write_json(manifest_path, manifest)
    if timing_source in {"selection", "both"}:
        selection_path = research_root / "execution_selections/A/2026-08-27.json"
        selection = _dict(json.loads(selection_path.read_text(encoding="utf-8")))
        selection["decision_timing"] = "authorized_rerun"
        _write_json(selection_path, selection)
    _write_json(
        research_root / "inbox" / REQUEST_ID / "runner_receipt.json",
        {"status": "success", "request_id": REQUEST_ID, "finished_at": finished_at},
    )
    _write_json(
        research_root / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID, "validated_at": validated_at},
    )
    protected = {
        path: path.read_bytes()
        for path in research_root.rglob("*")
        if path.is_file()
    }
    result = _resolve(tmp_path)

    assert result["status"] == "ready"
    assert result["selection_source"] == "validated"
    assert result["decision_timing"] == "authorized_rerun"
    assert result["alpha_eligible"] is False
    assert result["execution_allowed"] is expected_permission
    assert result["execution_boundary_status"] == expected_boundary
    selected = _dict(result["selected_plan"])
    assert selected["track_id"] == "A"
    assert selected["execution_allowed"] is True
    assert selected["alpha_eligible"] is False
    assert all(path.read_bytes() == content for path, content in protected.items())


def test_resolver_rejects_outbox_that_no_longer_matches_manifest(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    outbox_path = research_root / "outbox" / f"{REQUEST_ID}.json"
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    assert isinstance(outbox, dict)
    compact = _dict(outbox["compact_request"])
    model_input = _dict(compact["model_input"])
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    raw_rows = stable["policy_raw_target_rows"]
    assert isinstance(raw_rows, list)
    stable_raw = _dict(raw_rows[0])
    stable_raw["rl_target_position_seat_local"] = 0.3
    raw_rows[0] = stable_raw
    stable["policy_raw_target_rows"] = raw_rows
    traders["stable"] = stable
    model_input["traders"] = traders
    compact["model_input"] = model_input
    outbox["compact_request"] = compact
    outbox.pop("outbox_sha256")
    outbox["outbox_sha256"] = _digest(outbox)
    _write_json(outbox_path, outbox)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_manifest_outbox_digest_mismatch" in _strings(result["blockers"])


def test_resolver_never_uses_previous_date_history(tmp_path: Path) -> None:
    _seed_valid_bundle(tmp_path)

    result = _resolve(tmp_path, as_of_date="2026-08-27")

    assert result["status"] == "unavailable"
    assert result["blockers"] == ["ai_exact_date_history_missing"]


@pytest.mark.parametrize(
    ("unreadable_selection_date", "formal_plan_revised"),
    [(None, False), ("2026-08-26", False), ("2026-08-27", False), (None, True)],
)
def test_resolver_reports_prepared_but_unsealed_fallback(
    tmp_path: Path, unreadable_selection_date: str | None, formal_plan_revised: bool,
) -> None:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    _write_json(
        research_root
        / "plans"
        / "A"
        / "fallback"
        / AS_OF_DATE
        / "trading_plan_final.json",
        {
            "shadow_plan": {
                "as_of_date": AS_OF_DATE,
                "lane_id": "A",
                "plan_kind": "a_fallback",
            },
            "trading_plan": {
                "source": "f_raw_unified_a_account_projection_v1",
                "orders": [],
            },
        },
    )
    frozen_policy = {
        "schema_version": "ai_trading_decision_policy_v4",
        "enabled": True,
        "policy_version": "policy-v1",
    }
    outbox = {
        "request_id": REQUEST_ID,
        "policy": frozen_policy,
        "policy_sha256": _digest(frozen_policy),
        "compact_request": {
            **_write_formal_source(tmp_path),
            "decision_clock": {
                "as_of_date": AS_OF_DATE,
                "execution_date": "2026-08-27",
            }
        },
    }
    _write_json(
        research_root / "outbox" / f"{REQUEST_ID}.json",
        {**outbox, "outbox_sha256": _digest(outbox)},
    )

    if unreadable_selection_date is not None:
        selection = research_root / "execution_selections" / "A" / f"{unreadable_selection_date}.json"
        selection.parent.mkdir(parents=True)
        selection.write_text("{", encoding="utf-8")
    if formal_plan_revised:
        source_path = tmp_path / "reports" / "trader_plans" / AS_OF_DATE / "trading_plan_final.json"
        _write_json(source_path, {**_formal_plan(), "revision": 2})

    result = _resolve(tmp_path)

    assert result["execution_date"] == "2026-08-27"
    assert "selected_plan" not in result
    if unreadable_selection_date == "2026-08-27":
        assert result["status"] == "unavailable"
        assert result["blockers"] == ["ai_execution_selection_missing_or_invalid"]
    elif formal_plan_revised:
        assert result["status"] == "unavailable"
        assert result["blockers"] == ["current_formal_plan_digest_mismatch"]
    else:
        assert result["status"] == "prepared_unsealed"
        assert result["blockers"] == ["ai_fallback_prepared_selection_unsealed"]


def test_resolver_accepts_legacy_snapshot_epoch_selection(tmp_path: Path) -> None:
    policy_path, research_root = _seed_valid_bundle(tmp_path)
    epoch_id = "research_a_20260826_abcdef123456_snapshot_v1"
    _write_json(
        research_root / "accounts" / "A" / "account_epoch.json",
        {"epoch_id": epoch_id, "seed_as_of_date": AS_OF_DATE},
    )
    selection_path = research_root / "execution_selections" / "A" / "2026-08-27.json"
    selection = _dict(json.loads(selection_path.read_text(encoding="utf-8")))
    selection["account_epoch_id"] = epoch_id.removesuffix("_snapshot_v1")
    _write_json(selection_path, selection)

    result = resolve_ai_trading_decision_research_view_for_date(
        as_of_date=AS_OF_DATE,
        formal_plan=_formal_plan(),
        policy_path=policy_path,
        research_root=research_root,
    )

    assert result["status"] == "ready"
    assert "ai_execution_selection_account_epoch_mismatch" not in _strings(result.get("blockers", []))


@pytest.mark.parametrize("invalid_latest_digest", [False, True])
def test_resolver_uses_latest_same_day_outbox_for_unsealed_fallback(
    tmp_path: Path, invalid_latest_digest: bool,
) -> None:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    _write_json(
        research_root
        / "plans"
        / "A"
        / "fallback"
        / AS_OF_DATE
        / "trading_plan_final.json",
        {
            "shadow_plan": {
                "as_of_date": AS_OF_DATE,
                "lane_id": "A",
                "plan_kind": "a_fallback",
            },
            "trading_plan": {
                "source": "f_raw_unified_a_account_projection_v1",
                "orders": [],
            },
        },
    )
    frozen_policy = {
        "schema_version": "ai_trading_decision_policy_v4",
        "enabled": True,
        "policy_version": "policy-v1",
    }
    first = {
        "request_id": REQUEST_ID,
        "policy": frozen_policy,
        "policy_sha256": _digest(frozen_policy),
        "compact_request": {
            **_write_formal_source(tmp_path),
            "decision_clock": {
                "as_of_date": AS_OF_DATE,
                "execution_date": "2026-08-27",
                "decision_cutoff": "2026-08-26T19:00:00+08:00",
            }
        },
    }
    second_id = "atd_" + "c" * 32
    second = json.loads(json.dumps(first))
    second["request_id"] = second_id
    second["compact_request"]["decision_clock"]["decision_cutoff"] = "2026-08-26T20:00:00+08:00"
    first["outbox_sha256"] = _digest(first)
    second["outbox_sha256"] = first["outbox_sha256"] if invalid_latest_digest else _digest(second)
    _write_json(research_root / "outbox" / f"{REQUEST_ID}.json", first)
    _write_json(research_root / "outbox" / f"{second_id}.json", second)

    result = _resolve(tmp_path)

    assert result["status"] == "prepared_unsealed"
    audit = {row["request_id"]: row for row in _rows(result["same_day_outbox_audit"])}
    if invalid_latest_digest:
        assert result["request_id"] == REQUEST_ID
        assert set(audit) == {REQUEST_ID}
        assert audit[REQUEST_ID]["selected_for_diagnostic"] is True
    else:
        assert result["request_id"] == second_id
        assert audit[second_id]["selected_for_diagnostic"] is True
        assert audit[REQUEST_ID]["selected_for_diagnostic"] is False


def test_resolver_ignores_same_day_unsealed_outbox_from_stale_policy(
    tmp_path: Path,
) -> None:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    current_policy = {
        "schema_version": "ai_trading_decision_policy_v4",
        "enabled": True,
        "policy_version": "policy-v2",
    }
    _write_json(policy_path, current_policy)
    _write_json(
        research_root
        / "plans"
        / "A"
        / "fallback"
        / AS_OF_DATE
        / "trading_plan_final.json",
        {
            "shadow_plan": {
                "as_of_date": AS_OF_DATE,
                "lane_id": "A",
                "plan_kind": "a_fallback",
            },
            "trading_plan": {
                "source": "f_raw_unified_a_account_projection_v1",
                "orders": [],
            },
        },
    )
    stale_policy = dict(current_policy)
    stale_policy["policy_version"] = "policy-v1"
    outbox = {
        "request_id": REQUEST_ID,
        "policy": stale_policy,
        "policy_sha256": _digest(stale_policy),
        "compact_request": {
            "decision_clock": {
                "as_of_date": AS_OF_DATE,
                "execution_date": "2026-08-27",
                "decision_cutoff": "2026-08-26T20:00:00+08:00",
            }
        },
    }
    _write_json(
        research_root / "outbox" / f"{REQUEST_ID}.json",
        {**outbox, "outbox_sha256": _digest(outbox)},
    )

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert result["blockers"] == ["ai_exact_date_history_missing"]


def test_resolver_keeps_equal_cutoff_outboxes_fail_closed(tmp_path: Path) -> None:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    _write_json(
        research_root
        / "plans"
        / "A"
        / "fallback"
        / AS_OF_DATE
        / "trading_plan_final.json",
        {
            "shadow_plan": {"as_of_date": AS_OF_DATE, "lane_id": "A", "plan_kind": "a_fallback"},
            "trading_plan": {"source": "f_raw_unified_a_account_projection_v1", "orders": []},
        },
    )
    frozen_policy = {
        "schema_version": "ai_trading_decision_policy_v4",
        "enabled": True,
        "policy_version": "policy-v1",
    }
    payload = {
        "policy": frozen_policy,
        "policy_sha256": _digest(frozen_policy),
        "compact_request": {
            "decision_clock": {
                "as_of_date": AS_OF_DATE,
                "execution_date": "2026-08-27",
                "decision_cutoff": "2026-08-26T19:00:00+08:00",
            }
        }
    }
    for request_id in (REQUEST_ID, "atd_" + "c" * 32):
        item = json.loads(json.dumps(payload))
        item["request_id"] = request_id
        item["outbox_sha256"] = _digest(item)
        _write_json(research_root / "outbox" / f"{request_id}.json", item)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert result["blockers"] == ["ai_exact_date_history_missing"]


def test_resolver_ignores_outbox_with_non_future_execution_date(tmp_path: Path) -> None:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    _write_json(
        research_root
        / "plans"
        / "A"
        / "fallback"
        / AS_OF_DATE
        / "trading_plan_final.json",
        {
            "shadow_plan": {"as_of_date": AS_OF_DATE, "lane_id": "A", "plan_kind": "a_fallback"},
            "trading_plan": {"source": "f_raw_unified_a_account_projection_v1", "orders": []},
        },
    )
    policy = _dict(json.loads(policy_path.read_text(encoding="utf-8")))
    outbox = {
        "request_id": REQUEST_ID,
        "policy": policy,
        "policy_sha256": _digest(policy),
        "compact_request": {
            "decision_clock": {
                "as_of_date": AS_OF_DATE,
                "execution_date": AS_OF_DATE,
                "decision_cutoff": "2026-08-26T19:00:00+08:00",
            }
        },
    }
    _write_json(
        research_root / "outbox" / f"{REQUEST_ID}.json",
        {**outbox, "outbox_sha256": _digest(outbox)},
    )

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert result["blockers"] == ["ai_exact_date_history_missing"]


def test_resolver_keeps_mismatched_execution_dates_fail_closed(tmp_path: Path) -> None:
    policy_path = tmp_path / "config" / "ai_trading_decision_policy.json"
    research_root = tmp_path / "runtime_data" / "research" / "ai_trading_decision"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "policy-v1",
        },
    )
    _write_json(
        research_root
        / "plans"
        / "A"
        / "fallback"
        / AS_OF_DATE
        / "trading_plan_final.json",
        {
            "shadow_plan": {"as_of_date": AS_OF_DATE, "lane_id": "A", "plan_kind": "a_fallback"},
            "trading_plan": {"source": "f_raw_unified_a_account_projection_v1", "orders": []},
        },
    )
    policy = _dict(json.loads(policy_path.read_text(encoding="utf-8")))
    first = {
        "request_id": REQUEST_ID,
        "policy": policy,
        "policy_sha256": _digest(policy),
        "compact_request": {
            "decision_clock": {
                "as_of_date": AS_OF_DATE,
                "execution_date": "2026-08-27",
                "decision_cutoff": "2026-08-26T19:00:00+08:00",
            }
        },
    }
    second_id = "atd_" + "c" * 32
    second = json.loads(json.dumps(first))
    second["request_id"] = second_id
    second["compact_request"]["decision_clock"]["execution_date"] = "2026-08-28"
    second["compact_request"]["decision_clock"]["decision_cutoff"] = "2026-08-26T20:00:00+08:00"
    first["outbox_sha256"] = _digest(first)
    second["outbox_sha256"] = _digest(second)
    _write_json(research_root / "outbox" / f"{REQUEST_ID}.json", first)
    _write_json(research_root / "outbox" / f"{second_id}.json", second)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert result["blockers"] == ["ai_exact_date_history_missing"]


def test_disabled_policy_hides_research_view(tmp_path: Path) -> None:
    policy_path, _ = _seed_valid_bundle(tmp_path)
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    assert isinstance(policy, dict)
    policy["enabled"] = False
    _write_json(policy_path, policy)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert result["enabled"] is False
    assert result["blockers"] == ["ai_policy_disabled"]


def test_target_digest_tamper_is_rejected(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    target_path = research_root / "history" / AS_OF_DATE / REQUEST_ID / "target_portfolio.json"
    target = json.loads(target_path.read_text(encoding="utf-8"))
    assert isinstance(target, dict)
    target["status"] = "partial"
    _write_json(target_path, target)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_target_digest_mismatch" in _strings(result["blockers"])


def test_validator_rejection_is_not_displayed_as_validated_a_plan(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    receipt_path = research_root / "inbox" / REQUEST_ID / "validator_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert isinstance(receipt, dict)
    receipt["status"] = "rejected"
    _write_json(receipt_path, receipt)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"


def test_sealed_fallback_is_explicitly_non_ai(tmp_path: Path) -> None:
    """A sealed fallback is visible for continuity but never as a valid AI plan."""
    policy_path, research_root = _seed_valid_bundle(tmp_path)
    history_root = research_root / "history" / AS_OF_DATE
    for child in list(history_root.iterdir()):
        if child.is_dir():
            for nested in child.iterdir():
                nested.unlink()
            child.rmdir()
    _write_selected_plan(
        research_root=research_root,
        selection_source="fallback",
        execution_date="2026-08-27",
        request_id=REQUEST_ID,
        fingerprint=FINGERPRINT,
        policy_version="policy-v1",
    )

    result = _resolve(tmp_path)

    assert result["status"] == "no_ai_plan"
    assert result["enabled"] is False
    assert result["selection_source"] == "fallback"
    assert result["ai_call_valid"] is False
    assert result["alpha_eligible"] is False
    assert result["execution_allowed"] is False
    assert result["fallback_used"] is False
    assert result["blockers"] == ["ai_plan_not_generated"]
    assert result["target_rows"] == []
    assert "selected_plan" not in result


@pytest.mark.parametrize("fault", [
    "", "empty", "missing_report", "old_date", "wrong_request", "wrong_input",
    "changed_outbox", "failed", "executable", "naive_time", "before_open", "not_registered",
])
def test_late_reference_never_promotes_daily_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    _, root = _seed_valid_bundle(tmp_path)
    _write_selected_plan(
        research_root=root, selection_source="fallback", execution_date="2026-08-27",
        request_id=REQUEST_ID, fingerprint=FINGERPRINT, policy_version="policy-v1",
    )
    monkeypatch.setattr(data_service, "_LATE_REFERENCE_SAMPLES", {
        (AS_OF_DATE, "2026-08-27"): "late-decision-test",
    } if fault != "not_registered" else {})
    sample = root.parent / "test" / "late-decision-test"
    original = root / "outbox" / f"{REQUEST_ID}.json"
    new_id = "atd_" + "c" * 32
    flags: dict[str, object] = {
        "sample_kind": "late_frozen_input_reference", "research_only": True,
        "execution_allowed": False, "alpha_eligible": False,
    }
    provenance = {
        **flags, "original_request_id": REQUEST_ID, "new_request_id": new_id,
        "original_input_date": AS_OF_DATE, "original_execution_date": "2026-08-27",
        "runtime_hashes_before": {
            f"ai_trading/runtime/outbox/{REQUEST_ID}.json": hashlib.sha256(original.read_bytes()).hexdigest(),
        },
    }
    receipt = {
        **flags, "original_request_id": REQUEST_ID, "request_id": new_id,
        "started_at": "2026-08-27T05:07:24+00:00",
        "finished_at": "2026-08-27T05:12:24+00:00", "completed": True, "exit_code": 0,
    }
    validation = {
        **flags, "schema_and_business_valid": True, "errors": [], "response_status": "ready",
        "generated_at": receipt["finished_at"],
    }
    response = {"status": "ready", "ai_input_fingerprint": FINGERPRINT}
    if fault == "old_date":
        provenance["original_execution_date"] = "2026-08-26"
    if fault == "wrong_request":
        receipt["request_id"] = REQUEST_ID
    if fault == "wrong_input":
        response["ai_input_fingerprint"] = "0" * 64
    if fault == "failed":
        receipt["completed"] = False
    if fault == "executable":
        validation["execution_allowed"] = True
    if fault == "naive_time":
        receipt["finished_at"] = "2026-08-27T13:12:24"
    if fault == "before_open":
        receipt["started_at"] = "2026-08-27T01:00:00+00:00"
        receipt["finished_at"] = "2026-08-27T01:12:24+00:00"
        validation["generated_at"] = receipt["finished_at"]
    for filename, payload in [
        ("sample_provenance.json", provenance), ("sample_receipt.json", receipt),
        ("sample_validation.json", validation), ("response.raw.json", response),
    ]:
        _write_json(sample / filename, {} if fault == "empty" else payload)
    if fault != "missing_report":
        (sample / "今日A轨补跑参考结果.md").write_text("参考目标，不执行。", encoding="utf-8")
    if fault == "changed_outbox":
        original.write_text(original.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    result = _resolve(tmp_path)
    assert result["status"] == "no_ai_plan"
    assert result["enabled"] is False
    assert result["execution_allowed"] is False
    assert result["alpha_eligible"] is False
    assert result["target_rows"] == []
    reference = _dict(result["late_reference"])
    if fault:
        assert reference == {}
    else:
        assert reference["finished_at_beijing"] == "2026-08-27 13:12:24"
        assert reference["report_markdown"] == "参考目标，不执行。"
        assert _resolve(tmp_path) == result
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("receipt_change", [{}, {"request_id": "wrong"}, {"outbox_sha256": "0" * 64}])
def test_no_plan_audit_binds_runner_and_keeps_all_same_clock_requests(
    tmp_path: Path, receipt_change: dict[str, object]
) -> None:
    _, root = _seed_valid_bundle(tmp_path)
    path = root / "outbox" / f"{REQUEST_ID}.json"
    original = path.read_bytes()
    outbox = _dict(json.loads(original))
    receipt = {
        "request_id": REQUEST_ID,
        "outbox_sha256": outbox["outbox_sha256"],
        "outbox_file_sha256": hashlib.sha256(original).hexdigest(),
        "status": "failed",
        "failure_reason": "provider_identity_mismatch",
        **receipt_change,
    }
    _write_json(root / "inbox" / REQUEST_ID / "runner_receipt.json", receipt)
    second_id = "atd_" + "c" * 32
    other = dict(outbox)
    other["request_id"] = second_id
    other.pop("outbox_sha256")
    other["outbox_sha256"] = _digest(other)
    _write_json(root / "outbox" / f"{second_id}.json", other)
    rows = data_service._build_no_ai_plan_failure_audit(
        research_root=root, plan_date=AS_OF_DATE, execution_date="2026-08-27"
    )
    assert [row["request_id"] for row in rows] == [REQUEST_ID, second_id]
    assert rows[0]["runner_status"] == ("unknown" if receipt_change else "failed")
    assert rows[0]["failure_reason"] == ("" if receipt_change else "provider_identity_mismatch")
    assert rows[1]["runner_status"] == "unknown"
    assert path.read_bytes() == original
    assert data_service._build_no_ai_plan_failure_audit(
        research_root=root, plan_date=AS_OF_DATE, execution_date="2026-08-28"
    ) == []


@pytest.mark.parametrize("change", [{"as_of_date": "2026-08-25"}, {"outbox_sha256": "0" * 64}])
def test_no_plan_audit_excludes_old_date_or_corrupt_outbox(
    tmp_path: Path, change: dict[str, object]
) -> None:
    _, root = _seed_valid_bundle(tmp_path)
    path = root / "outbox" / f"{REQUEST_ID}.json"
    outbox = _dict(json.loads(path.read_text(encoding="utf-8")))
    outbox.update(change)
    _write_json(path, outbox)
    assert data_service._build_no_ai_plan_failure_audit(
        research_root=root, plan_date=AS_OF_DATE, execution_date="2026-08-27"
    ) == []


def test_unsealed_validated_target_is_not_displayed_as_business_plan(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    (research_root / "execution_selections" / "A" / "2026-08-27.json").unlink()

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_execution_selection_missing_or_invalid" in _strings(result["blockers"])


def test_uncommitted_revision_selection_is_not_displayed_as_business_plan(
    tmp_path: Path,
) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    selection_path = (
        research_root / "execution_selections" / "A" / "2026-08-27.json"
    )
    selection = _dict(json.loads(selection_path.read_text(encoding="utf-8")))
    selection.update(
        {
            "revision_scope": "pre_execution_selection",
            "incident_id": "c" * 64,
            "superseded_account_archive_path": (
                f"accounts/A/revision_history/2026-08-27/{REQUEST_ID}"
            ),
        }
    )
    _write_json(selection_path, selection)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "a_execution_selection_revision_not_committed" in _strings(result["blockers"])


def test_non_a_target_is_rejected_even_with_matching_digest(tmp_path: Path) -> None:
    _, research_root = _seed_valid_bundle(tmp_path)
    candidate_root = research_root / "history" / AS_OF_DATE / REQUEST_ID
    target_path = candidate_root / "target_portfolio.json"
    manifest_path = candidate_root / "manifest.json"
    target = json.loads(target_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert isinstance(target, dict)
    assert isinstance(manifest, dict)
    target["track_id"] = "R"
    manifest["target_portfolio_sha256"] = _digest(target)
    _write_json(target_path, target)
    _write_json(manifest_path, manifest)

    result = _resolve(tmp_path)

    assert result["status"] == "unavailable"
    assert "ai_target_boundary_invalid" in _strings(result["blockers"])
