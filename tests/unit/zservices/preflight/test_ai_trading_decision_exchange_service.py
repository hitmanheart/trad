"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_exchange_service.py
文件名：test_ai_trading_decision_exchange_service.py
文件职责：验证 P1-4 outbox、runner receipt 信任边界和 Docker validated 发布。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest

from zservices.preflight import ai_trading_decision_exchange_service as exchange
from zservices.preflight.ai_trading_decision_exchange_service import (
    publish_ai_trading_decision_outbox,
    validate_and_publish_ai_trading_decision_response,
)
from zservices.preflight.ai_trading_decision_request_service import (
    calculate_ai_input_fingerprint,
)

TRADERS = ("stable", "trend", "opportunistic", "explorer")


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dict(value: object) -> dict[str, object]:
    assert isinstance(value, Mapping)
    return dict(value)


def _list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _symbols(trader: str) -> tuple[str, str]:
    offset = TRADERS.index(trader) * 2 + 1
    return f"{offset:06d}.SZ", f"{offset + 1:06d}.SZ"


def _compact_request() -> dict[str, object]:
    traders: dict[str, object] = {}
    for trader in TRADERS:
        held, candidate = _symbols(trader)
        traders[trader] = {
            "selector_topn": [{"symbol": candidate, "score": 0.8}],
            "discovery_candidates": [],
            "policy_raw_target_rows": [
                {
                    "symbol": held,
                    "rl_target_position_seat_local": 0.10,
                },
                {
                    "symbol": candidate,
                    "rl_target_position_seat_local": 0.15,
                },
            ],
            "account": {
                "cash": 30000.0,
                "positions": [
                    {
                        "symbol": held,
                        "shares_total": 1000.0,
                        "sellable_shares": 1000.0,
                        "locked_shares_today": 0.0,
                    }
                ],
            },
            "eligible_symbols": [candidate, held],
            "style_profile": {
                "facts_only": True,
                "trader_type": trader,
                "style_goal": f"{trader}-style",
                "turnover_bias": "medium",
                "exploration_bias": "low",
                "buy_step_ratio": 0.1,
                "continue_stage1_scale": 0.3,
                "continue_stage2_scale": 1.0,
                "stage1_pool_strategy": "broad_universe_shared",
                "stage2_pool_strategy": "candidate_order_prefix_then_seeded_backfill",
            },
        }
    request: dict[str, object] = {
        "schema_version": "ai_trading_decision_compact_request_v4",
        "input_schema_version": "ai_trading_decision_input_v4",
        "track_id": "A",
        "research_only": True,
        "write_performed": False,
        "status": "ready",
        "ai_input_fingerprint": "",
        "decision_clock": {
            "status": "ready",
            "as_of_date": "2026-08-26",
            "decision_cutoff": "2026-08-26T19:50:56+08:00",
            "execution_date": "2026-08-27",
            "timezone_semantics": "explicit_offset_from_formal_plan_generated_at",
            "blockers": [],
        },
        "upstream_identity_refs": {
            "formal_plan_content_digest": "a" * 64,
            "a_track_raw_plan_content_digest": "c" * 64,
            "execution_contract_digest": "d" * 64,
        },
        "model_input": {
            "decision_context": {
                "as_of_date": "2026-08-26",
                "decision_cutoff": "2026-08-26T19:50:56+08:00",
                "execution_date": "2026-08-27",
            },
            "market": {"market_env": {}, "market_breadth": {"crosscheck": {}}},
            "execution_contract": {
                "cost_model": {},
                "execution_semantics": "named_seat_t1_open_paper_venue_v1",
                "account_event_ordering_semantics": "event_time_then_ledger_line_order_v1",
                "seat_position_ordering_semantics": "symbol_ascending_v1",
            },
            "traders": traders,
            "evidence": {
                "as_of_date": "2026-08-26",
                "sector_resonance": {},
                "symbols": {
                    symbol: {"price_position": {"last_close": 10.0}}
                    for trader in TRADERS
                    for symbol in _symbols(trader)
                },
            },
            "evidence_gaps": [],
        },
        "preflight": {"status": "ready", "blockers": [], "warnings": []},
        "leakage_guard": {
            "status": "passed",
            "allowlist_version": "ai_trading_decision_model_input_allowlist_v10",
            "forbidden_paths": [],
        },
        "source_paths": {},
    }
    request["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=_dict(request["decision_clock"]),
        upstream_identity_refs=_dict(request["upstream_identity_refs"]),
        model_input=_dict(request["model_input"]),
    )
    return request


def _compact_request_for_day(*, as_of_date: str, execution_date: str) -> dict[str, object]:
    request = _compact_request()
    decision_clock = _dict(request["decision_clock"])
    decision_clock.update(
        {
            "as_of_date": as_of_date,
            "decision_cutoff": f"{as_of_date}T19:50:56+08:00",
            "execution_date": execution_date,
        }
    )
    request["decision_clock"] = decision_clock
    model_input = _dict(request["model_input"])
    decision_context = _dict(model_input["decision_context"])
    decision_context.update(
        {
            "as_of_date": as_of_date,
            "decision_cutoff": f"{as_of_date}T19:50:56+08:00",
            "execution_date": execution_date,
        }
    )
    model_input["decision_context"] = decision_context
    evidence = _dict(model_input["evidence"])
    evidence["as_of_date"] = as_of_date
    model_input["evidence"] = evidence
    request["model_input"] = model_input
    request["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=decision_clock,
        upstream_identity_refs=_dict(request["upstream_identity_refs"]),
        model_input=model_input,
    )
    return request


def _response() -> dict[str, object]:
    decisions: dict[str, object] = {}
    portfolio_targets: list[dict[str, object]] = []
    for trader in TRADERS:
        held, candidate = _symbols(trader)
        decisions[trader] = {
            "status": "ready",
            "targets": [
                {
                    "symbol": held,
                    "target_position_seat_local": 0.10,
                    "comfortable_buy_price": None,
                    "reason_codes": ["raw_confirm"],
                    "evidence_refs": [
                        f"/model_input/traders/{trader}/policy_raw_target_rows/0"
                    ],
                },
                {
                    "symbol": candidate,
                    "target_position_seat_local": 0.20,
                    "comfortable_buy_price": None,
                    "reason_codes": ["selector_support", "raw_override"],
                    "evidence_refs": [
                        f"/model_input/traders/{trader}/selector_topn/0",
                        f"/model_input/traders/{trader}/policy_raw_target_rows/1",
                    ],
                },
            ],
            "abstain_reason": None,
        }
        portfolio_targets.extend(
            [
                {
                    "symbol": held,
                    "target_position_account": 0.0,
                    "comfortable_buy_price": None,
                    "source_traders": [trader],
                    "reason_codes": ["raw_confirm"],
                    "evidence_refs": [
                        f"/model_input/traders/{trader}/policy_raw_target_rows/0"
                    ],
                    "supporting_evidence_refs": [],
                    "opposing_evidence_refs": [],
                    "opposing_evidence_status": "not_applicable",
                    "opposing_evidence_assessment": None,
                    "invalidation_condition": None,
                    "invalidation_evidence_refs": [],
                    "cash_comparison_status": "not_applicable",
                    "cash_comparison": None,
                    "cash_comparison_evidence_refs": [],
                },
                {
                    "symbol": candidate,
                    "target_position_account": 0.10,
                    "comfortable_buy_price": 10.0,
                    "source_traders": [trader],
                    "reason_codes": ["selector_support"],
                    "evidence_refs": [
                        f"/model_input/traders/{trader}/selector_topn/0",
                        "/model_input/market/market_env",
                    ],
                    "supporting_evidence_refs": [
                        f"/model_input/traders/{trader}/selector_topn/0",
                        f"/model_input/evidence/symbols/{candidate}/price_position",
                    ],
                    "opposing_evidence_refs": [
                        "/model_input/market/market_env"
                    ],
                    "opposing_evidence_status": "no_dominant_opposition",
                    "opposing_evidence_assessment": "No dominant market opposition.",
                    "invalidation_condition": "Price evidence no longer supports entry.",
                    "invalidation_evidence_refs": [
                        f"/model_input/evidence/symbols/{candidate}/price_position"
                    ],
                    "cash_comparison_status": "beats_cash",
                    "cash_comparison": "Expected opportunity is better than holding cash.",
                    "cash_comparison_evidence_refs": [
                        f"/model_input/traders/{trader}/account/cash",
                        "/model_input/market/market_env",
                    ],
                },
            ]
        )
    return {
        "schema_version": "trading_decision_v2",
        "ai_input_fingerprint": _compact_request()["ai_input_fingerprint"],
        "status": "ready",
        "external_evidence": [],
        "decisions_by_trader": decisions,
        "portfolio_targets": portfolio_targets,
    }


def _project_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    project_root = tmp_path / "project"
    repo_root = Path(__file__).resolve().parents[4]
    paths = (
        "ai_trading/skills/stock-discovery/SKILL.md",
        "ai_trading/skills/market-research/SKILL.md",
        "ai_trading/skills/trading-decision/SKILL.md",
        "ai_trading/skills/market-research/references/source-policy.md",
        "ai_trading/skills/trading-decision/references/evidence-policy.md",
        "ai_trading/skills/trading-decision/references/output-contract.md",
        "ai_trading/system/trading_system.md",
        "config/schemas/trading_decision_v2.schema.json",
    )
    for relative in paths:
        source = repo_root / relative
        target = project_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    policy_path = project_root / "config" / "ai_trading_decision_policy.json"
    _write_json(
        policy_path,
        {
            "schema_version": "ai_trading_decision_policy_v4",
            "enabled": True,
            "policy_version": "fixture-policy-v1",
            "transport": "codex_cli",
            "provider": "fixture-provider",
            "provider_base_url": "https://provider.example/v1",
            "provider_wire_api": "responses",
            "provider_env_key": "FIXTURE_API_KEY",
            "provider_requires_openai_auth": False,
            "model": "fixture-model",
            "reasoning_effort": "high",
            "tested_cli_version": "codex-cli 0.154.0",
            "timeout_seconds": 30,
            "max_attempts": 2,
            "premarket_timezone": "Asia/Shanghai",
            "premarket_window_start": "08:15",
            "premarket_deadline": "09:10",
            "skill_paths": [paths[0], paths[1], paths[2]],
            "reference_paths": [paths[3], paths[4], paths[5], paths[6]],
            "mcp_server": {
                "name": "tushareMcp",
                "required": False,
                "url_env_key": "TRAD_TUSHARE_MCP_URL",
                "allowed_host": "api.tushare.pro",
                "default_tools_approval_mode": "approve",
                "enabled_tools": ["daily_basic", "moneyflow"],
            },
            "output_schema_path": paths[7],
            "max_targets_per_seat": 80,
            "portfolio_max_position_account": 0.4,
            "portfolio_gross_exposure_account": 0.8,
        },
    )
    return project_root, policy_path, project_root / "ai_trading" / "test" / "exchange"


def _incident_recovery(research_root: Path) -> dict[str, object]:
    stable = {
        "schema_version": "ai_trading_decision_prepare_incident_v1",
        "status": "failed",
        "research_only": True,
        "stage": "shadow_prepare",
        "as_of_date": "2026-08-26",
        "error_type": "ValueError",
        "error": "shadow_plan_identity_invalid:trading_plan_explorer.json",
        "source": "scheduler_trader_plan_export",
        "formal_plan_path": "reports/trader_plans/2026-08-26/trading_plan_final.json",
        "trace_id": "fixture-trace",
    }
    incident_id = exchange._content_digest(stable)
    relative = Path("incidents") / "prepare" / "2026-08-26" / f"{incident_id}.json"
    path = research_root / relative
    _write_json(
        path,
        {
            **stable,
            "incident_id": incident_id,
            "observed_at": "2026-08-26T12:14:43+00:00",
        },
    )
    return {
        "schema_version": "ai_trading_decision_incident_recovery_v1",
        "mode": "authorized_rerun",
        "incident_id": incident_id,
        "incident_sha256": _file_sha256(path),
        "incident_path": relative.as_posix(),
        "failure_stage": "shadow_prepare",
        "failure_reason": stable["error"],
        "failure_observed_at": "2026-08-26T12:14:43+00:00",
        "as_of_date": "2026-08-26",
        "alpha_eligible": False,
    }


def test_validation_incident_recovery_is_bound_to_original_frozen_input(
    tmp_path: Path,
) -> None:
    research = tmp_path / "research"
    original_request_id = "atd_" + "1" * 32
    compact = _compact_request()
    original_outbox_path = research / "outbox" / f"{original_request_id}.json"
    response_path = research / "inbox" / original_request_id / "response.raw.json"
    _write_json(response_path, {"status": "ready"})
    original_outbox = {
        "request_id": original_request_id,
        "compact_request": compact,
        "policy_sha256": "a" * 64,
        "bundle": {"bundle_sha256": "b" * 64},
    }
    _write_json(original_outbox_path, original_outbox)
    stable = {
        "schema_version": "ai_trading_decision_validation_incident_v1",
        "status": "failed",
        "research_only": True,
        "stage": "shadow_validation",
        "as_of_date": "2026-08-26",
        "original_request_id": original_request_id,
        "error_type": "RuntimeError",
        "error": "compiler_duplicate_symbol_same_target",
        "source": "operator_authorized_validation_recovery",
        "original_outbox_sha256": _file_sha256(original_outbox_path),
        "original_response_sha256": _file_sha256(response_path),
    }
    incident_id = exchange._content_digest(stable)
    relative = (
        Path("incidents")
        / "validation"
        / "2026-08-26"
        / f"{incident_id}.json"
    )
    incident_path = research / relative
    _write_json(
        incident_path,
        {
            **stable,
            "incident_id": incident_id,
            "observed_at": "2026-08-27T00:30:00+00:00",
        },
    )
    recovery = {
        "schema_version": "ai_trading_decision_incident_recovery_v1",
        "mode": "authorized_rerun",
        "incident_id": incident_id,
        "incident_sha256": _file_sha256(incident_path),
        "incident_path": relative.as_posix(),
        "failure_stage": "shadow_validation",
        "failure_reason": stable["error"],
        "failure_observed_at": "2026-08-27T00:30:00+00:00",
        "as_of_date": "2026-08-26",
        "alpha_eligible": False,
    }
    envelope = {
        "compact_request": compact,
        "policy_sha256": "a" * 64,
        "bundle": {"bundle_sha256": "b" * 64},
        "incident_recovery": recovery,
    }

    assert exchange._incident_recovery_errors(
        envelope=envelope,
        compact=compact,
    ) == []
    assert exchange._incident_recovery_file_errors(
        research_root=research,
        envelope=envelope,
    ) == []

    envelope["compact_request"] = {**compact, "status": "tampered"}
    assert exchange._incident_recovery_file_errors(
        research_root=research,
        envelope=envelope,
    ) == ["incident_recovery_source_identity_invalid"]


def _publish_and_inbox(
    *,
    project_root: Path,
    policy_path: Path,
    research_root: Path,
    response: Mapping[str, object],
    compact_request: Mapping[str, object] | None = None,
    runner_status: str = "success",
    exit_code: int | None = 0,
    incident_recovery: Mapping[str, object] | None = None,
    started_at: str = "2026-08-27T00:20:00+00:00",
    finished_at: str = "2026-08-27T00:21:00+00:00",
    recovery_kind: str = "",
) -> str:
    request = deepcopy(compact_request or _compact_request())
    original_fingerprint = str(request.get("ai_input_fingerprint") or "")
    decision_clock = _dict(request["decision_clock"])
    as_of_date = str(decision_clock["as_of_date"])
    formal_plan_relative = (
        Path("reports")
        / "trader_plans"
        / as_of_date
        / "trading_plan_final.json"
    )
    formal_plan_path = project_root / formal_plan_relative
    _write_json(formal_plan_path, {"as_of_date": as_of_date})
    source_paths = _dict(request["source_paths"])
    source_paths["formal_plan"] = formal_plan_relative.as_posix()
    request["source_paths"] = source_paths
    upstream_identity_refs = _dict(request["upstream_identity_refs"])
    upstream_identity_refs["formal_plan_content_digest"] = _file_sha256(
        formal_plan_path
    )
    request["upstream_identity_refs"] = upstream_identity_refs
    request["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=decision_clock,
        upstream_identity_refs=upstream_identity_refs,
        model_input=_dict(request["model_input"]),
    )
    response_payload = deepcopy(response)
    if str(response_payload.get("ai_input_fingerprint") or "") == original_fingerprint:
        response_payload["ai_input_fingerprint"] = request["ai_input_fingerprint"]
    published = publish_ai_trading_decision_outbox(
        compact_request=request,
        project_root=project_root,
        policy_path=policy_path,
        research_root=research_root,
        incident_recovery=incident_recovery,
    )
    request_id = str(published["request_id"])
    envelope = _dict(
        json.loads((research_root / "outbox" / f"{request_id}.json").read_text(encoding="utf-8"))
    )
    outbox_path = research_root / "outbox" / f"{request_id}.json"
    inbox = research_root / "inbox" / request_id
    workspace = inbox / "runner_workspace"
    (workspace / "outbox.json").parent.mkdir(parents=True, exist_ok=True)
    (workspace / "outbox.json").write_bytes(outbox_path.read_bytes())
    bundle = _dict(envelope["bundle"])
    artifacts = [_dict(item) for item in _list(bundle["skills"])]
    artifacts.append(_dict(bundle["output_schema"]))
    artifacts.extend(_dict(item) for item in _list(bundle["references"]))
    for artifact in artifacts:
        relative_path = str(artifact["path"])
        source = project_root / relative_path
        target = workspace / str(artifact.get("workspace_path") or relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    response_path = inbox / "response.raw.json"
    _write_json(response_path, response_payload)
    _write_json(
        inbox / "runner_receipt.json",
        {
            "schema_version": "ai_trading_decision_runner_receipt_v2",
            "request_id": request_id,
            "status": runner_status,
            "attempt": 1,
            "started_at": started_at,
            "finished_at": finished_at,
            "exit_code": exit_code,
            "failure_reason": "" if runner_status == "success" else runner_status,
            "outbox_sha256": envelope["outbox_sha256"],
            "outbox_file_sha256": _file_sha256(outbox_path),
            "response_file_sha256": _file_sha256(response_path),
            "cli_version": "codex-cli 0.154.0",
            "provider": "fixture-provider",
            "provider_base_url": "https://provider.example/v1",
            "provider_wire_api": "responses",
            "provider_requires_openai_auth": False,
            "model": "fixture-model",
            "reasoning_effort": "high",
            "mcp_server": "" if incident_recovery else "tushareMcp",
            "mcp_status": (
                "disabled_for_authorized_rerun"
                if incident_recovery
                else "configured"
            ),
            "mcp_enabled_tools_count": 0 if incident_recovery else 2,
            "mcp_enabled_tools_sha256": hashlib.sha256(
                b"[]"
                if incident_recovery
                else b'["daily_basic","moneyflow"]'
            ).hexdigest(),
            "tool_activity_status": (
                "observed" if response_payload.get("external_evidence") else "none_observed"
            ),
            "tool_event_count": 1 if response_payload.get("external_evidence") else 0,
            "tool_call_count": 1 if response_payload.get("external_evidence") else 0,
            "tool_completed_count": 1 if response_payload.get("external_evidence") else 0,
            "tool_failed_count": 0,
            "tool_incomplete_count": 0,
            "tool_names": ["mcp_tool_call"] if response_payload.get("external_evidence") else [],
            "tool_events_sha256": hashlib.sha256(b"mcp_tool_call").hexdigest()
            if response_payload.get("external_evidence")
            else "",
            "sandbox": "read-only",
            "required_flags": [
                "--json",
                "--disable",
                "plugins",
                "--disable",
                "remote_plugin",
                "--output-schema",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--ignore-rules",
                "--skip-git-repo-check",
            ],
            "workspace_mode": "minimal_request_bundle_v1",
            "attempt_history": [],
            "recovery_mode": (
                "authorized_rerun" if incident_recovery else "normal"
            ),
            "recovery_kind": recovery_kind,
            "incident_id": (
                str(incident_recovery.get("incident_id") or "")
                if incident_recovery
                else ""
            ),
            "incident_sha256": (
                str(incident_recovery.get("incident_sha256") or "")
                if incident_recovery
                else ""
            ),
        },
    )
    return request_id


def _validate(project_root: Path, policy_path: Path, research_root: Path, request_id: str) -> dict[str, object]:
    return validate_and_publish_ai_trading_decision_response(
        request_id=request_id,
        project_root=project_root,
        policy_path=policy_path,
        research_root=research_root,
    )


def test_same_policy_identity_can_publish_on_different_days(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)

    first = publish_ai_trading_decision_outbox(
        compact_request=_compact_request(),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )
    second = publish_ai_trading_decision_outbox(
        compact_request=_compact_request_for_day(
            as_of_date="2026-08-27",
            execution_date="2026-08-28",
        ),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )

    assert first["status"] == "published"
    assert second["status"] == "published"
    assert first["request_id"] != second["request_id"]
    assert len(list((research / "outbox").glob("atd_*.json"))) == 2


def test_same_execution_day_changed_upstream_identity_publishes_new_request(
    tmp_path: Path,
) -> None:
    """A revised frozen input is a new immutable request, not a duplicate."""
    project, policy, research = _project_fixture(tmp_path)
    first_request = _compact_request_for_day(
        as_of_date="2026-08-26",
        execution_date="2026-08-27",
    )
    first = publish_ai_trading_decision_outbox(
        compact_request=first_request,
        project_root=project,
        policy_path=policy,
        research_root=research,
    )

    revised_request = _compact_request_for_day(
        as_of_date="2026-08-26",
        execution_date="2026-08-27",
    )
    revised_refs = _dict(revised_request["upstream_identity_refs"])
    revised_refs["formal_plan_content_digest"] = "b" * 64
    revised_request["upstream_identity_refs"] = revised_refs
    revised_request["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=_dict(revised_request["decision_clock"]),
        upstream_identity_refs=_dict(revised_request["upstream_identity_refs"]),
        model_input=_dict(revised_request["model_input"]),
    )
    second = publish_ai_trading_decision_outbox(
        compact_request=revised_request,
        project_root=project,
        policy_path=policy,
        research_root=research,
    )

    assert first["status"] == "published"
    assert second["status"] == "published"
    assert first["request_id"] != second["request_id"]
    assert len(list((research / "outbox").glob("atd_*.json"))) == 2


def test_same_policy_version_bundle_change_publishes_new_exact_identity(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    publish_ai_trading_decision_outbox(
        compact_request=_compact_request(),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )
    before = {path.name for path in (research / "outbox").glob("atd_*.json")}
    skill_path = project / "ai_trading/skills/stock-discovery/SKILL.md"
    skill_path.write_text(skill_path.read_text(encoding="utf-8") + "\nfixture drift\n", encoding="utf-8")

    result = publish_ai_trading_decision_outbox(
        compact_request=_compact_request_for_day(
            as_of_date="2026-08-27",
            execution_date="2026-08-28",
        ),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )

    after = {path.name for path in (research / "outbox").glob("atd_*.json")}
    assert result["status"] == "published"
    assert len(after - before) == 1


def test_same_policy_version_policy_content_change_publishes_new_exact_identity(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    first = publish_ai_trading_decision_outbox(
        compact_request=_compact_request(),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )
    policy_payload = _dict(json.loads(policy.read_text(encoding="utf-8")))
    policy_payload["reasoning_effort"] = "medium"
    _write_json(policy, policy_payload)

    second = publish_ai_trading_decision_outbox(
        compact_request=_compact_request(),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )

    assert first["status"] == "published"
    assert second["status"] == "published"
    assert first["request_id"] != second["request_id"]
    assert len(list((research / "outbox").glob("atd_*.json"))) == 2


def test_policy_version_upgrade_allows_new_bundle_identity(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    publish_ai_trading_decision_outbox(
        compact_request=_compact_request(),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )
    skill_path = project / "ai_trading/skills/stock-discovery/SKILL.md"
    skill_path.write_text(skill_path.read_text(encoding="utf-8") + "\nfixture drift\n", encoding="utf-8")
    policy_payload = _dict(json.loads(policy.read_text(encoding="utf-8")))
    policy_payload["policy_version"] = "fixture-policy-v2"
    _write_json(policy, policy_payload)

    result = publish_ai_trading_decision_outbox(
        compact_request=_compact_request_for_day(
            as_of_date="2026-08-27",
            execution_date="2026-08-28",
        ),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )

    assert result["status"] == "published"
    assert len(list((research / "outbox").glob("atd_*.json"))) == 2


def test_publish_lock_busy_fails_without_writing_outbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, policy, research = _project_fixture(tmp_path)

    def _busy_lock(**_: object) -> object:
        raise exchange.ProcessLockBusy("fixture_busy")

    monkeypatch.setattr(exchange, "acquire_process_lock", _busy_lock)

    with pytest.raises(ValueError, match="ai_trading_decision_outbox_publish_busy"):
        publish_ai_trading_decision_outbox(
            compact_request=_compact_request(),
            project_root=project,
            policy_path=policy,
            research_root=research,
        )

    assert not list((research / "outbox").glob("atd_*.json"))


def test_fixed_success_sample_publishes_validated_history(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated", "\n".join(
        str(item) for item in _list(result.get("errors"))
    )
    history = research / "history" / "2026-08-26" / request_id
    assert (history / "response.validated.json").is_file()
    assert (history / "target_portfolio.json").is_file()
    assert (history / "manifest.json").is_file()
    manifest = _dict(json.loads((history / "manifest.json").read_text(encoding="utf-8")))
    evidence = _dict(manifest["research_evidence"])
    assert evidence["status"] == "local_only"
    assert evidence["external_evidence_count"] == 0
    assert not (
        project
        / "ai_trading"
        / "runtime"
        / "event-risk"
        / "scan_receipts"
        / "2026-08-26.json"
    ).exists()


def test_validator_rejects_formal_plan_changed_after_request(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    envelope = _dict(
        json.loads(
            (research / "outbox" / f"{request_id}.json").read_text(encoding="utf-8")
        )
    )
    compact = _dict(envelope["compact_request"])
    source_paths = _dict(compact["source_paths"])
    formal_plan_path = project / str(source_paths["formal_plan"])
    _write_json(formal_plan_path, {"as_of_date": "2026-08-26", "changed": True})

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "current_formal_plan_digest_mismatch" in _list(result["errors"])


def test_market_tool_activity_does_not_satisfy_due_event_scan(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    compact = _compact_request()
    model_input = _dict(compact["model_input"])
    evidence = _dict(model_input["evidence"])
    evidence["event_risk"] = {
        "status": "no_matching_events",
        "scan_due": True,
        "events": [],
    }
    model_input["evidence"] = evidence
    compact["model_input"] = model_input
    compact["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=_dict(compact["decision_clock"]),
        upstream_identity_refs=_dict(compact["upstream_identity_refs"]),
        model_input=model_input,
    )
    response = _response()
    response["ai_input_fingerprint"] = compact["ai_input_fingerprint"]
    response["external_evidence"] = [
        {
            "category": "market",
            "source_url": "https://example.com/market/scan",
            "source_tier": "authoritative_media",
            "evidence_time": "2026-08-26T20:00:00+08:00",
            "fact": "A dated market fact observed during the bounded scan.",
            "symbols": [],
            "event": None,
        }
    ]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        compact_request=compact,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated"
    manifest = _dict(
        json.loads(
            (
                research
                / "history"
                / "2026-08-26"
                / request_id
                / "manifest.json"
            ).read_text(encoding="utf-8")
        )
    )
    evidence_manifest = _dict(manifest["research_evidence"])
    assert evidence_manifest["capture_time_scope"] == "response_received"
    assert evidence_manifest["exact_tool_capture_time"] == "unavailable"
    assert evidence_manifest["capture_time"] == _dict(
        json.loads((research / "inbox" / request_id / "runner_receipt.json").read_text(encoding="utf-8"))
    )["finished_at"]
    receipt = _dict(
        json.loads(
            (
                project
                / "ai_trading"
                / "runtime"
                / "event-risk"
                / "scan_receipts"
                / "2026-08-26.json"
            ).read_text(encoding="utf-8")
        )
    )
    assert receipt["request_id"] == request_id
    assert receipt["status"] == "not_observed"

    from zservices.preflight.ai_event_risk_ledger import scan_is_due

    assert scan_is_due(
        ledger_path=project / "ai_trading" / "runtime" / "event-risk" / "events.jsonl",
        today=date(2026, 8, 27),
    ) is True


def test_due_scan_with_event_tool_activity_records_attempt(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    compact = _compact_request()
    model_input = _dict(compact["model_input"])
    evidence = _dict(model_input["evidence"])
    evidence["event_risk"] = {"status": "no_matching_events", "scan_due": True, "events": []}
    model_input["evidence"] = evidence
    compact["model_input"] = model_input
    compact["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=_dict(compact["decision_clock"]),
        upstream_identity_refs=_dict(compact["upstream_identity_refs"]),
        model_input=model_input,
    )
    response = _response()
    response["ai_input_fingerprint"] = compact["ai_input_fingerprint"]
    request_id = _publish_and_inbox(
        project_root=project, policy_path=policy, research_root=research,
        compact_request=compact, response=response,
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    runner_receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    runner_receipt.update({
        "tool_activity_status": "observed",
        "tool_event_count": 1,
        "tool_call_count": 1,
        "tool_completed_count": 1,
        "tool_failed_count": 0,
        "tool_incomplete_count": 0,
        "tool_names": ["tushareMcp.share_float"],
        "tool_events_sha256": hashlib.sha256(b"share_float").hexdigest(),
    })
    _write_json(receipt_path, runner_receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated"
    scan_receipt = _dict(json.loads((
        project / "ai_trading" / "runtime" / "event-risk" / "scan_receipts" / "2026-08-26.json"
    ).read_text(encoding="utf-8")))
    assert scan_receipt["status"] == "attempted"


def test_due_scan_without_tool_activity_is_recorded_but_remains_due(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    compact = _compact_request()
    model_input = _dict(compact["model_input"])
    evidence = _dict(model_input["evidence"])
    evidence["event_risk"] = {
        "status": "no_matching_events",
        "scan_due": True,
        "events": [],
    }
    model_input["evidence"] = evidence
    compact["model_input"] = model_input
    compact["ai_input_fingerprint"] = calculate_ai_input_fingerprint(
        decision_clock=_dict(compact["decision_clock"]),
        upstream_identity_refs=_dict(compact["upstream_identity_refs"]),
        model_input=model_input,
    )
    response = _response()
    response["ai_input_fingerprint"] = compact["ai_input_fingerprint"]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        compact_request=compact,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated"
    receipt_path = (
        project / "ai_trading" / "runtime" / "event-risk" / "scan_receipts" / "2026-08-26.json"
    )
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    assert receipt["status"] == "not_observed"
    assert receipt["tool_activity_status"] == "none_observed"

    from zservices.preflight.ai_event_risk_ledger import scan_is_due

    assert scan_is_due(
        ledger_path=project / "ai_trading" / "runtime" / "event-risk" / "events.jsonl",
        today=date(2026, 8, 27),
    ) is True


@pytest.mark.parametrize("historical_marker", [None, False, True])
def test_daily_validator_rejects_explicit_historical_receipt_only(
    tmp_path: Path, historical_marker: bool | None
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    assert "historical_replay" not in receipt
    if historical_marker is not None:
        receipt["historical_replay"] = historical_marker
        _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    history = research / "history" / "2026-08-26" / request_id
    if historical_marker is True:
        assert result["status"] == "rejected"
        assert "runner_historical_replay_not_allowed" in _list(result["errors"])
        assert not history.exists()
        assert not (research / "manifest.json").exists()
    else:
        assert result["status"] == "validated"
        assert (history / "target_portfolio.json").is_file()


def test_rejected_latest_request_marks_root_pointer_stale(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    assert _validate(project, policy, research, request_id)["status"] == "validated"
    _write_json(
        research / "manifest.json",
        {
            "schema_version": "ai_trading_decision_research_manifest_v1",
            "status": "validated",
            "latest_request_id": request_id,
            "latest_as_of_date": "2026-08-26",
            "latest_manifest_path": (
                research / "history" / "2026-08-26" / request_id / "manifest.json"
            ).as_posix(),
        },
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt["required_flags"] = ["--invalid"]
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    root_manifest = _dict(json.loads((research / "manifest.json").read_text(encoding="utf-8")))
    assert root_manifest["status"] == "stale"
    assert root_manifest["latest_validator_status"] == "rejected"
    assert "runner_required_flags_mismatch" in _list(root_manifest["latest_validator_errors"])
    history_manifest = _dict(
        json.loads(
            (
                research
                / "history"
                / "2026-08-26"
                / request_id
                / "manifest.json"
            ).read_text(encoding="utf-8")
        )
    )
    assert history_manifest["status"] == "stale"
    assert history_manifest["validator_status"] == "rejected"
    assert "runner_required_flags_mismatch" in _list(history_manifest["validator_errors"])


def test_bundle_maps_canonical_ai_skills_into_ephemeral_discovery_paths(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    published = publish_ai_trading_decision_outbox(
        compact_request=_compact_request(),
        project_root=project,
        policy_path=policy,
        research_root=research,
    )
    request_id = str(published["request_id"])
    envelope = _dict(
        json.loads(
            (research / "outbox" / f"{request_id}.json").read_text(encoding="utf-8")
        )
    )
    bundle = _dict(envelope["bundle"])
    skills = [_dict(item) for item in _list(bundle["skills"])]

    assert [item["path"] for item in skills] == [
        "ai_trading/skills/stock-discovery/SKILL.md",
        "ai_trading/skills/market-research/SKILL.md",
        "ai_trading/skills/trading-decision/SKILL.md",
    ]
    assert [item["workspace_path"] for item in skills] == [
        ".agents/skills/stock-discovery/SKILL.md",
        ".agents/skills/market-research/SKILL.md",
        ".agents/skills/trading-decision/SKILL.md",
    ]
    references = [_dict(item) for item in _list(bundle["references"])]
    system_reference = next(
        item
        for item in references
        if item["path"] == "ai_trading/system/trading_system.md"
    )
    assert system_reference["workspace_path"] == ".agents/system/trading_system.md"
    assert system_reference["sha256"]


def test_external_evidence_after_local_cutoff_before_runner_finish_is_accepted(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    response["external_evidence"] = [
        {
            "category": "market",
            "source_url": "https://example.com/market/late",
            "source_tier": "authoritative_media",
            "evidence_time": "2026-08-26T20:00:00+08:00",
            "fact": "This fact arrived after the decision cutoff.",
            "symbols": [],
            "event": None,
        }
    ]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated"
    assert (research / "history" / "2026-08-26" / request_id).is_dir()


def test_external_evidence_requires_observed_tool_activity(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    response["external_evidence"] = [
        {
            "category": "market",
            "source_url": "https://example.com/market/claimed",
            "source_tier": "authoritative_media",
            "evidence_time": "2026-08-26T20:00:00+08:00",
            "fact": "A dated market fact.",
            "symbols": [],
            "event": None,
        }
    ]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt.update(
        {
            "tool_activity_status": "none_observed",
            "tool_event_count": 0,
            "tool_names": [],
            "tool_events_sha256": "",
        }
    )
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "external_evidence_without_observed_tool_activity" in _list(
        result["errors"]
    )


def test_runner_tool_call_summary_must_balance(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt.update(
        {
            "tool_activity_status": "observed",
            "tool_event_count": 2,
            "tool_call_count": 2,
            "tool_completed_count": 1,
            "tool_failed_count": 0,
            "tool_incomplete_count": 0,
            "tool_names": ["mcp_tool_call"],
            "tool_events_sha256": hashlib.sha256(b"mcp_tool_call").hexdigest(),
        }
    )
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "runner_tool_call_summary_mismatch" in _list(result["errors"])


def test_external_evidence_after_runner_finish_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    response["external_evidence"] = [
        {
            "category": "market",
            "source_url": "https://example.com/market/too-late",
            "source_tier": "authoritative_media",
            "evidence_time": "2026-08-27T08:22:00+08:00",
            "fact": "This fact was published after the runner finished.",
            "symbols": [],
            "event": None,
        }
    ]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "external_evidence[0]:evidence_time_invalid" in _list(result["errors"])


def test_retrieval_failure_packaged_as_funding_evidence_is_rejected(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    response["external_evidence"] = [
        {
            "category": "funding",
            "source_url": "https://tushare.pro/",
            "source_tier": "secondary",
            "evidence_time": "2026-08-26T18:00:00+08:00",
            "fact": (
                "Configured external-data calls required unavailable approval, and "
                "native web search was unavailable; no external funding claim was adopted."
            ),
            "symbols": [],
            "event": None,
        }
    ]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "external_evidence[0]:fact_describes_retrieval_gap" in _list(
        result["errors"]
    )
    assert not (research / "history" / "2026-08-26" / request_id).exists()


def test_v4_partial_response_is_rejected_instead_of_publishing_fallback(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    explorer = _dict(decisions["explorer"])
    explorer.update({"status": "unavailable", "targets": [], "abstain_reason": "evidence gap"})
    decisions["explorer"] = explorer
    response.update({"status": "partial", "decisions_by_trader": decisions})
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "compiled_target_not_ready" in _list(result["errors"])
    assert "compiled_target_seat_not_accepted:explorer" in _list(result["errors"])
    assert not (research / "history" / "2026-08-26" / request_id).exists()


def test_fixed_timeout_sample_keeps_receipt_without_validated_history(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
        runner_status="timeout",
        exit_code=None,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert not (research / "history" / "2026-08-26" / request_id).exists()
    assert (research / "inbox" / request_id / "validator_receipt.json").is_file()


def test_legacy_runner_receipt_schema_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt["schema_version"] = "ai_trading_decision_runner_receipt_v1"
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "runner_schema_version_mismatch" in _list(result["errors"])
    assert not (research / "history" / "2026-08-26" / request_id).exists()


@pytest.mark.parametrize(
    ("started_at", "finished_at", "expected_error"),
    [
        (
            "2026-08-26T23:59:00+00:00",
            "2026-08-27T00:01:00+00:00",
            "runner_started_outside_premarket_window",
        ),
        (
            "2026-08-27T01:00:00+00:00",
            "2026-08-27T01:11:00+00:00",
            "runner_finished_after_premarket_deadline",
        ),
    ],
)
def test_runner_outside_premarket_window_is_rejected(
    tmp_path: Path,
    started_at: str,
    finished_at: str,
    expected_error: str,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt["started_at"] = started_at
    receipt["finished_at"] = finished_at
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert expected_error in _list(result["errors"])


def test_authorized_rerun_after_deadline_is_validated_but_alpha_ineligible(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    recovery = _incident_recovery(research)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
        incident_recovery=recovery,
        started_at="2026-08-28T02:00:00+00:00",
        finished_at="2026-08-28T02:01:00+00:00",
        recovery_kind="authorized_rerun",
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated"
    manifest = _dict(
        json.loads(
            (
                research
                / "history"
                / "2026-08-26"
                / request_id
                / "manifest.json"
            ).read_text(encoding="utf-8")
        )
    )
    assert manifest["decision_timing"] == "authorized_rerun"
    assert manifest["alpha_eligible"] is False
    assert _dict(manifest["incident_recovery"])["incident_id"] == recovery["incident_id"]


def test_authorized_rerun_rejects_external_tool_activity_and_evidence(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    recovery = _incident_recovery(research)
    response = _response()
    response["external_evidence"] = [
        {
            "category": "market",
            "source_url": "https://example.com/market/premarket",
            "source_tier": "authoritative_media",
            "evidence_time": "2026-08-27T01:00:00+08:00",
            "fact": "This fact was available before the normal deadline.",
            "symbols": [],
            "event": None,
        }
    ]
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
        incident_recovery=recovery,
        started_at="2026-08-28T02:00:00+00:00",
        finished_at="2026-08-28T02:01:00+00:00",
        recovery_kind="authorized_rerun",
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    errors = _list(result["errors"])
    assert "authorized_rerun_external_tool_activity_forbidden" in errors
    assert "authorized_rerun_external_evidence_forbidden" in errors


def test_incident_recovery_requires_matching_runner_identity(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    recovery = _incident_recovery(research)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
        incident_recovery=recovery,
        started_at="2026-08-27T01:11:00+00:00",
        finished_at="2026-08-27T01:12:00+00:00",
        recovery_kind="authorized_rerun",
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt["incident_id"] = "c" * 64
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "runner_incident_id_mismatch" in _list(result["errors"])


def test_incident_recovery_requires_mcp_to_be_disabled(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    recovery = _incident_recovery(research)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
        incident_recovery=recovery,
        started_at="2026-08-27T01:11:00+00:00",
        finished_at="2026-08-27T01:12:00+00:00",
        recovery_kind="authorized_rerun",
    )
    receipt_path = research / "inbox" / request_id / "runner_receipt.json"
    receipt = _dict(json.loads(receipt_path.read_text(encoding="utf-8")))
    receipt["mcp_server"] = "tushareMcp"
    receipt["mcp_status"] = "configured"
    receipt["mcp_enabled_tools_count"] = 2
    _write_json(receipt_path, receipt)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "authorized_rerun_mcp_not_disabled" in _list(result["errors"])


def test_fixed_schema_invalid_sample_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response={"schema_version": "trading_decision_v1"},
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert any(str(item).startswith("response_schema:") for item in _list(result["errors"]))
    assert not (research / "history" / "2026-08-26" / request_id).exists()


def test_v4_response_without_account_portfolio_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    response.pop("portfolio_targets")
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert any(str(item).startswith("response_schema:") for item in _list(result["errors"]))
    assert not (research / "history" / "2026-08-26" / request_id).exists()


def test_v4_semantic_seat_errors_reject_atomic_account_portfolio(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    stable_targets = [_dict(item) for item in _list(stable["targets"])]
    stable_targets[1]["symbol"] = "999999.SZ"
    stable["targets"] = stable_targets
    decisions["stable"] = stable
    trend = _dict(decisions["trend"])
    trend_targets = [_dict(item) for item in _list(trend["targets"])]
    trend_targets[0]["evidence_refs"] = [
        "/model_input/traders/stable/policy_raw_target_rows/0"
    ]
    trend["targets"] = trend_targets
    decisions["trend"] = trend
    response["decisions_by_trader"] = decisions
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "compiled_target_not_ready" in _list(result["errors"])
    assert "compiled_target_seat_not_accepted:stable" in _list(result["errors"])
    assert "compiled_target_seat_not_accepted:trend" in _list(result["errors"])
    assert not (research / "history" / "2026-08-26" / request_id).exists()


def test_v4_cash_constraint_zero_portfolio_target_requires_own_account_evidence(
    tmp_path: Path,
) -> None:
    project, policy, research = _project_fixture(tmp_path)

    response = _response()
    portfolio_targets = [_dict(item) for item in _list(response["portfolio_targets"])]
    first = portfolio_targets[0]
    trader = str(_list(first["source_traders"])[0])
    first["reason_codes"] = ["cash_constraint"]
    first["evidence_refs"] = [
        f"/model_input/traders/{trader}/policy_raw_target_rows/0",
        f"/model_input/traders/{trader}/account/cash",
    ]
    response["portfolio_targets"] = portfolio_targets
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response,
    )

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "validated"

    response_without_cash = _response()
    portfolio_targets_without_cash = [
        _dict(item) for item in _list(response_without_cash["portfolio_targets"])
    ]
    first_without_cash = portfolio_targets_without_cash[0]
    trader_without_cash = str(_list(first_without_cash["source_traders"])[0])
    first_without_cash["reason_codes"] = ["cash_constraint"]
    first_without_cash["evidence_refs"] = [
        f"/model_input/traders/{trader_without_cash}/policy_raw_target_rows/0"
    ]
    response_without_cash["portfolio_targets"] = portfolio_targets_without_cash
    request_id_without_cash = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=response_without_cash,
    )

    rejected = _validate(project, policy, research, request_id_without_cash)

    assert rejected["status"] == "rejected"
    assert any(
        str(error).startswith("compiled_target_semantic:portfolio_target[0]:reason_evidence_mismatch:cash_constraint")
        for error in _list(rejected["errors"])
    )


def test_exchange_does_not_import_or_reference_legacy_cloud_review() -> None:
    root = Path(__file__).resolve().parents[4]
    service_text = (root / "zservices/preflight/ai_trading_decision_exchange_service.py").read_text(
        encoding="utf-8"
    )
    runner_text = (root / "tools/windows/run_ai_trading_decision_host.ps1").read_text(
        encoding="utf-8"
    )
    assert "cloud_review" not in service_text
    assert "cloud_review" not in runner_text
    assert '"minimal_request_bundle_v1"' in runner_text
    assert '"--ignore-user-config"' not in runner_text
    assert "Resolve-CodexProviderConfig" in runner_text
    assert '"--ignore-rules"' in runner_text
    assert '"--skip-git-repo-check"' in runner_text
    assert '"ai_research_root_not_isolated:' in runner_text
    assert "already_processed" in runner_text
    assert '"exec", "-C", $script:WorkspaceRoot' in runner_text
    assert '"exec", "-C", $resolvedProjectRoot' not in runner_text


def test_manual_compact_request_with_reused_fingerprint_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request = _compact_request()
    model_input = _dict(request["model_input"])
    model_input["evidence_gaps"] = ["manually_changed"]
    request["model_input"] = model_input

    with pytest.raises(ValueError, match="compact_request_fingerprint_mismatch"):
        publish_ai_trading_decision_outbox(
            compact_request=request,
            project_root=project,
            policy_path=policy,
            research_root=research,
        )


def test_manual_compact_request_with_traversal_date_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request = _compact_request()
    decision_clock = _dict(request["decision_clock"])
    decision_clock["as_of_date"] = "../../escaped"
    request["decision_clock"] = decision_clock

    with pytest.raises(ValueError, match="compact_request_as_of_date_invalid"):
        publish_ai_trading_decision_outbox(
            compact_request=request,
            project_root=project,
            policy_path=policy,
            research_root=research,
        )


def test_response_changed_after_runner_receipt_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    response_path = research / "inbox" / request_id / "response.raw.json"
    changed = _response()
    changed["status"] = "partial"
    _write_json(response_path, changed)

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "runner_response_file_sha256_mismatch" in _list(result["errors"])


def test_project_formal_account_root_cannot_be_used_as_research_root(tmp_path: Path) -> None:
    project, policy, _ = _project_fixture(tmp_path)

    with pytest.raises(ValueError, match="ai_research_root_not_isolated"):
        publish_ai_trading_decision_outbox(
            compact_request=_compact_request(),
            project_root=project,
            policy_path=policy,
            research_root=project / "runtime_data" / "accounting",
        )


def test_research_root_outside_project_contract_is_rejected(tmp_path: Path) -> None:
    project, policy, _ = _project_fixture(tmp_path)

    with pytest.raises(ValueError, match="ai_research_root_outside_project"):
        publish_ai_trading_decision_outbox(
            compact_request=_compact_request(),
            project_root=project,
            policy_path=policy,
            research_root=tmp_path / "outside",
        )


def test_retired_replay_run_research_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    replay_root = project / "ai_trading" / "runtime" / "replay" / "runs" / "demo_001"
    with pytest.raises(ValueError, match="ai_research_root_not_isolated"):
        exchange._resolve_research_root(project_root=project, research_root=replay_root)
    assert not replay_root.exists()


def test_legacy_runtime_test_root_is_rejected(tmp_path: Path) -> None:
    project, policy, _ = _project_fixture(tmp_path)

    with pytest.raises(ValueError, match="ai_research_root_not_isolated"):
        publish_ai_trading_decision_outbox(
            compact_request=_compact_request(),
            project_root=project,
            policy_path=policy,
            research_root=project / "runtime_data" / "test" / "legacy-ai",
        )


def test_runner_workspace_with_undeclared_file_is_rejected(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    extra_path = research / "inbox" / request_id / "runner_workspace" / "unexpected.json"
    _write_json(extra_path, {"formal_target": "must_not_be_visible"})

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert "runner_workspace_file_set_mismatch" in _list(result["errors"])


def test_frozen_trading_system_content_identity_is_validated(tmp_path: Path) -> None:
    project, policy, research = _project_fixture(tmp_path)
    request_id = _publish_and_inbox(
        project_root=project,
        policy_path=policy,
        research_root=research,
        response=_response(),
    )
    system_path = (
        research
        / "inbox"
        / request_id
        / "runner_workspace"
        / ".agents"
        / "system"
        / "trading_system.md"
    )
    system_path.write_text("tampered after bundle freeze\n", encoding="utf-8")

    result = _validate(project, policy, research, request_id)

    assert result["status"] == "rejected"
    assert (
        "runner_workspace_file_sha256_mismatch:.agents/system/trading_system.md"
        in _list(result["errors"])
    )
