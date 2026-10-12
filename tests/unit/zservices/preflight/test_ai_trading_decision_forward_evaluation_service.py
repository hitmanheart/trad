"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_forward_evaluation_service.py
文件名：test_ai_trading_decision_forward_evaluation_service.py
文件职责：验证 AI 组合决策 F/A 账户结果与 R RAW 动作归因前瞻评价的固定窗口、身份和只读边界。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from zservices.preflight import ai_trading_decision_forward_evaluation_service as svc
from zservices.preflight.ai_trading_decision_forward_evaluation_service import (
    build_ai_trading_decision_forward_evaluation,
)

TRADERS = ("stable", "trend", "opportunistic", "explorer")


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _append_jsonl(path: Path, payload: object) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _content_digest(value: object) -> str:
    content = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _plan_root_digest(root: Path) -> str:
    files = sorted(root.glob("trading_plan_*.json"))
    return _content_digest({path.name: _file_digest(path) for path in files})


def _write_epoch(account_root: Path, lane_id: str) -> None:
    _write_json(
        account_root / "account_epoch.json",
        {
            "lane_id": lane_id,
            "research_only": True,
            "initial_capital": 200_000.0,
            "seed_state_digest": "seed-digest",
            "seed_as_of_date": "2026-01-05",
        },
    )
    (account_root / "account_events.jsonl").write_text("", encoding="utf-8")


def _write_snapshot(account_root: Path, day: str, seat_values: dict[str, float]) -> None:
    _write_json(
        account_root / "account_snapshot_history" / f"{day}_account_snapshot.json",
        {
            "status": "ok",
            "as_of_date": day,
            "cash": sum(seat_values.values()),
            "current_portfolio_value": sum(seat_values.values()),
            "positions": {},
            "seats": {trader: {"cash": value, "positions": {}} for trader, value in seat_values.items()},
        },
    )


def _fixture_roots(tmp_path: Path) -> tuple[Path, Path, Path]:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "forward-evaluation"
    formal = project / "ai_trading" / "test" / "formal-account"
    _write_epoch(research / "accounts" / "R", "R")
    _write_epoch(research / "accounts" / "A", "A")
    (formal / "account_events.jsonl").parent.mkdir(parents=True, exist_ok=True)
    (formal / "account_events.jsonl").write_text("", encoding="utf-8")
    return project, research, formal


def test_period_before_a_seed_uses_stable_no_window_reason(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)

    result = build_ai_trading_decision_forward_evaluation(
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        outcome_end_date="2026-01-04",
    )

    assert result["status"] == "unavailable"
    assert result["reasons"] == ["outcome_end_date_has_no_complete_f_a_window"]


def test_invalid_a_seed_date_is_rejected_as_invalid_identity(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    epoch_path = research / "accounts" / "A" / "account_epoch.json"
    epoch = json.loads(epoch_path.read_text(encoding="utf-8"))
    epoch["seed_as_of_date"] = "bad-date"
    _write_json(epoch_path, epoch)

    with pytest.raises(ValueError, match="ai_forward_evaluation_seed_identity_invalid"):
        build_ai_trading_decision_forward_evaluation(
            project_root=project,
            research_root=research,
            formal_account_root=formal,
            outcome_end_date="2026-01-04",
        )


def _plan_payload(*, trader: str, quantity: float, marker: str) -> dict[str, object]:
    return {
        "diagnostics": {"marker": marker},
        "trading_plan": {
            "orders": [
                {
                    "symbol": f"{TRADERS.index(trader) + 1:06d}.SZ",
                    "action": "buy",
                    "quantity": quantity,
                    "seat_id": trader,
                    "owner_trader": trader,
                }
            ]
        },
    }


def _seed_outcome(
    *,
    research: Path,
    plan_day: str,
    outcome_day: str,
    index: int,
    policy_version: str = "fixture-v1",
    model: str = "gpt-fixture",
    bundle_marker: str | None = None,
    ai_call_valid: bool = True,
    modified_traders: set[str] | None = None,
    market_state: str = "neutral+medium_volatility",
    current_contract: bool = False,
) -> None:
    request_id = f"atd_{index:032x}"
    fallback_root = research / "plans" / "A" / "fallback" / plan_day
    validated_relative = Path("plans/A/validated") / plan_day / request_id
    validated_root = research / validated_relative
    modified = modified_traders or set()
    for trader in TRADERS:
        _write_json(
            fallback_root / f"trading_plan_{trader}.json",
            _plan_payload(trader=trader, quantity=100.0, marker="fallback"),
        )
        _write_json(
            validated_root / f"trading_plan_{trader}.json",
            _plan_payload(
                trader=trader,
                quantity=200.0 if trader in modified else 100.0,
                marker="validated",
            ),
        )
    policy: dict[str, object] = {
        "policy_version": policy_version,
        "transport": "codex_cli",
        "provider": "tokenbook",
        "model": model,
        "reasoning_effort": "high",
    }
    bundle_sha256 = _content_digest({"bundle": bundle_marker or policy_version})
    fingerprint = _content_digest({"request_id": request_id})
    outbox: dict[str, object] = {
        "request_id": request_id,
        "policy": policy,
        "policy_sha256": _content_digest(policy),
        "bundle": {"bundle_sha256": bundle_sha256},
        "compact_request": {
            **(
                {"schema_version": "ai_trading_decision_compact_request_v4"}
                if current_contract
                else {}
            ),
            "ai_input_fingerprint": fingerprint,
            "decision_clock": {
                "as_of_date": plan_day,
                "execution_date": outcome_day,
                "decision_cutoff": f"{plan_day}T15:30:00+08:00",
            },
            "model_input": {
                "market": {
                    "market_env": {"probability_combined_state": market_state}
                },
                **(
                    {
                        "traders": {
                            trader: {
                                "policy_raw_target_rows": [
                                    {
                                        "symbol": f"{TRADERS.index(trader) + 1:06d}.SZ",
                                        "rl_target_position_seat_local": 0.1,
                                    }
                                ],
                                "discovery_candidates": [],
                            }
                            for trader in TRADERS
                        }
                    }
                    if current_contract
                    else {}
                ),
            },
        },
    }
    _write_json(research / "outbox" / f"{request_id}.json", outbox)
    if ai_call_valid:
        response = {
            "external_evidence": [],
            **(
                {
                    "schema_version": "trading_decision_v2",
                    "decisions_by_trader": {
                        trader: {
                            "targets": [
                                {
                                    "symbol": f"{TRADERS.index(trader) + 1:06d}.SZ",
                                    "target_position_seat_local": 0.1,
                                }
                            ]
                        }
                        for trader in TRADERS
                    },
                }
                if current_contract
                else {}
            ),
        }
        target_portfolio = {
            "portfolio_targets": [
                {
                    "symbol": f"{TRADERS.index(trader) + 1:06d}.SZ",
                    "target_position_account": 0.1,
                    "comfortable_buy_price": float(TRADERS.index(trader) + 10),
                    "reason_codes": ["selector_support"],
                    "evidence_refs": [f"/model_input/traders/{trader}/policy_raw_target_rows/0"],
                    "source_traders": [trader],
                }
                for trader in TRADERS
            ]
        }
        _write_json(
            validated_root / "trading_plan_final.json",
            {
                "trading_plan": {
                    "orders": [
                        {
                            "symbol": f"{TRADERS.index(trader) + 1:06d}.SZ",
                            "action": "buy",
                            "quantity": 100.0,
                            "seat_id": "A",
                            "owner_trader": "A",
                        }
                        for trader in TRADERS
                    ]
                }
            },
        )
        history_root = research / "history" / plan_day / request_id
        _write_json(history_root / "response.validated.json", response)
        _write_json(history_root / "target_portfolio.json", target_portfolio)
        _write_json(
            history_root / "manifest.json",
            {
                "status": "validated",
                "request_id": request_id,
                "as_of_date": plan_day,
                "policy_version": policy_version,
                "bundle": {"bundle_sha256": bundle_sha256},
                "runner_identity": {
                    "provider": "tokenbook",
                    "model": model,
                    "reasoning_effort": "high",
                    "tool_activity_status": "none_observed",
                    "tool_event_count": 0,
                    "tool_call_count": 0,
                    "tool_completed_count": 0,
                    "tool_failed_count": 0,
                    "tool_incomplete_count": 0,
                },
                "research_evidence": {
                    "status": "local_only",
                    "external_evidence_count": 0,
                },
                "response_sha256": _content_digest(response),
                "target_portfolio_sha256": _content_digest(target_portfolio),
            },
        )
        _write_json(
            research / "inbox" / request_id / "validator_receipt.json",
            {"status": "validated", "request_id": request_id},
        )
        selected_relative = validated_relative
        selected_root = validated_root
    else:
        selected_relative = Path("plans/A/fallback") / plan_day
        selected_root = fallback_root
    _write_json(
        research / "execution_selections" / "A" / f"{outcome_day}.json",
        {
            "status": "sealed",
            "research_only": True,
            "track_id": "A",
            "plan_date": plan_day,
            "execution_date": outcome_day,
            "selection_source": "validated" if ai_call_valid else "fallback",
            "selected_plan_path": selected_relative.as_posix(),
            "selected_plan_content_digest": _plan_root_digest(selected_root),
            "request_id": request_id if ai_call_valid else None,
            "ai_input_fingerprint": fingerprint if ai_call_valid else None,
            "policy_version": policy_version if ai_call_valid else None,
        },
    )
    execution_plan_path = selected_root / "trading_plan_final.json"
    if not execution_plan_path.is_file():
        execution_plan_path = selected_root / "trading_plan_stable.json"
    if ai_call_valid:
        _append_jsonl(
            research / "accounts" / "A" / "account_events.jsonl",
            {
                "event_id": f"fixture-fill-{index}",
                "event_time": f"{outcome_day}T09:30:00+08:00",
                "type": "fill",
                "payload": {
                    "symbol": "000001.SZ",
                    "side": "buy",
                    "quantity": 100.0,
                    "price": 10.0,
                    "fees_total": 0.12,
                    "seat_id": "A",
                    "owner_trader": "A",
                    "source_plan_date": plan_day,
                    "source_execution_date": outcome_day,
                    "source_plan_path": execution_plan_path.as_posix(),
                    "source_plan_sha256": _file_digest(execution_plan_path),
                },
            },
        )


def _seed_days(
    *,
    research: Path,
    formal: Path,
    outcome_count: int,
    lane_values: dict[str, list[dict[str, float]]],
    policy_versions: list[str] | None = None,
    models: list[str] | None = None,
    bundle_markers: list[str | None] | None = None,
    ai_valid: list[bool] | None = None,
    modified_traders: set[str] | None = None,
    current_contract: bool = False,
) -> list[str]:
    start = date(2026, 1, 5)
    days = [(start + timedelta(days=index)).isoformat() for index in range(outcome_count + 1)]
    roots = {
        "F": formal,
        "R": research / "accounts" / "R",
        "A": research / "accounts" / "A",
    }
    for lane, root in roots.items():
        for day, values in zip(days, lane_values[lane], strict=True):
            _write_snapshot(root, day, values)
    for index in range(outcome_count):
        _seed_outcome(
            research=research,
            plan_day=days[index],
            outcome_day=days[index + 1],
            index=index + 1,
            policy_version=(policy_versions or ["fixture-v1"] * outcome_count)[index],
            model=(models or ["gpt-fixture"] * outcome_count)[index],
            bundle_marker=(bundle_markers or [None] * outcome_count)[index],
            ai_call_valid=(ai_valid or [True] * outcome_count)[index],
            modified_traders=modified_traders,
            market_state=("upward+low_volatility" if index % 2 == 0 else "downward+high_volatility"),
            current_contract=current_contract,
        )
    return days


def _flat_values(outcome_count: int) -> list[dict[str, float]]:
    return [{trader: 50_000.0 for trader in TRADERS} for _ in range(outcome_count + 1)]


def _resolve(project: Path, research: Path, formal: Path) -> dict[str, object]:
    return build_ai_trading_decision_forward_evaluation(
        project_root=project,
        research_root=research,
        formal_account_root=formal,
    )


def test_f_a_evaluation_does_not_read_retired_r_account(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values={lane: _flat_values(1) for lane in ("F", "R", "A")},
        modified_traders={"stable"},
    )
    original = svc._load_snapshots

    def read(root: Path, dates: list[str]) -> dict[str, dict[str, object]]:
        assert root != research / "accounts/R", "R has no current account consumer"
        return original(root, dates)

    monkeypatch.setattr(svc, "_load_snapshots", read)
    result = _resolve(project, research, formal)
    assert result["comparisons"]["A-F"]["team"]["total_return_after_fee"] == 0.0
    assert result["comparisons"]["A-R"]["status"] == "unavailable_f_raw_diagnostic_only"
    assert result["modification_attribution_by_trader"]["stable"]["ai_minus_raw_positive_day_count"] is None


@pytest.mark.parametrize("missing_lane", ["A", "F"])
def test_f_a_missing_day_cannot_be_hidden_by_intersection(
    tmp_path: Path,
    missing_lane: str,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    a_root = research / "accounts/A"
    for day in ("2026-01-05", "2026-01-06", "2026-01-07"):
        for lane, root in (("A", a_root), ("F", formal)):
            if lane == missing_lane and day == "2026-01-06":
                continue
            _write_snapshot(root, day, {trader: 50000.0 for trader in TRADERS})
    result = _resolve(project, research, formal)
    assert result["status"] == "unavailable"
    assert any("account_days_missing:2026-01-06" in reason for reason in result["reasons"])


def test_preroll_only_is_collecting_without_fake_outcome(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    seed = {trader: 50_000.0 for trader in TRADERS}
    for root in (formal, research / "accounts" / "R", research / "accounts" / "A"):
        _write_snapshot(root, "2026-01-05", seed)

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["outcome_day_count"] == 0
    assert result["technical_coverage_ratio"] is None


def test_one_validated_outcome_compares_execution_orders_not_file_metadata(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    values["A"][1]["stable"] = 53_000.0
    values["R"][1]["stable"] = 52_000.0
    values["F"][1]["stable"] = 51_000.0
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        modified_traders={"stable"},
    )

    result = _resolve(project, research, formal)

    assert result["comparisons"]["A-F"]["stable"]["total_return_after_fee"] == pytest.approx(0.04)
    attribution = result["modification_attribution_by_trader"]
    assert attribution["stable"]["modified_day_count"] == 1
    assert attribution["trend"]["modified_day_count"] == 0
    evidence = result["selection_evidence"][0]["research_evidence"]
    assert evidence == {
        "status": "local_only",
        "external_evidence_count": 0,
        "capture_time": None,
        "capture_time_scope": None,
        "exact_tool_capture_time": None,
        "tool_activity_status": "none_observed",
        "tool_event_count": 0,
        "tool_call_count": 0,
        "tool_completed_count": 0,
        "tool_failed_count": 0,
        "tool_incomplete_count": 0,
    }
    quality = result["selection_evidence"][0]["decision_quality"]
    assert quality["status"] == "facts_available"
    assert quality["positive_target_symbol_count"] == 4
    assert quality["buy_order_count"] == 4
    assert quality["sell_order_count"] == 0
    assert quality["comfortable_price_missing_buy_symbols"] == []
    assert len(quality["target_decision_facts"]) == 4
    assert len(quality["buy_target_facts"]) == 4
    assert quality["adopted_external_evidence"] == []
    assert quality["referenced_external_evidence"] == []


def test_research_evidence_attribution_keeps_legacy_missing_call_summary_readable() -> None:
    result = svc._research_evidence_attribution(
        {
            "runner_identity": {
                "tool_activity_status": "observed",
                "tool_event_count": 2,
            },
            "research_evidence": {
                "status": "local_only",
                "external_evidence_count": 0,
            },
        }
    )

    assert result["tool_event_count"] == 2
    assert result["capture_time"] is None
    assert result["capture_time_scope"] is None
    assert result["exact_tool_capture_time"] is None
    assert result["tool_call_count"] is None
    assert result["tool_completed_count"] is None
    assert result["tool_failed_count"] is None
    assert result["tool_incomplete_count"] is None


def test_unified_a_account_compares_team_without_fake_trader_returns(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    values["A"][1]["stable"] = 54_000.0
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        modified_traders={"stable"},
    )
    a_root = research / "accounts" / "A"
    for day in days:
        path = a_root / "account_snapshot_history" / f"{day}_account_snapshot.json"
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        snapshot["seats"] = {
            "A": {"cash": snapshot["current_portfolio_value"], "positions": {}}
        }
        snapshot["seat_cash_by_id"] = {"A": snapshot["current_portfolio_value"]}
        _write_json(path, snapshot)

    result = _resolve(project, research, formal)

    assert result["metrics_by_lane"]["A"]["team"]["total_return_after_fee"] == (
        pytest.approx(0.02)
    )
    assert "stable" not in result["metrics_by_lane"]["A"]
    assert result["comparisons"]["A-F"]["team"]["total_return_after_fee"] == (
        pytest.approx(0.02)
    )
    assert "stable" not in result["comparisons"]["A-F"]
    assert result["modification_attribution_by_trader"]["stable"]["modified_day_count"] == 1


def test_unified_a_account_ignores_empty_legacy_named_seat_placeholders(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        modified_traders={"stable"},
    )
    a_root = research / "accounts" / "A"
    for day in days:
        path = a_root / "account_snapshot_history" / f"{day}_account_snapshot.json"
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        snapshot["seats"] = {
            "A": {
                "cash": snapshot["current_portfolio_value"],
                "positions": {},
            },
            **{trader: {"cash": 0.0, "positions": {}} for trader in TRADERS},
        }
        snapshot["seat_cash_by_id"] = {
            "A": snapshot["current_portfolio_value"],
            **{trader: 0.0 for trader in TRADERS},
        }
        _write_json(path, snapshot)

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert "stable" not in result["metrics_by_lane"]["A"]
    assert result["metrics_by_lane"]["A"]["team"]["total_return_after_fee"] == (
        pytest.approx(0.0)
    )


def test_decision_quality_preserves_zero_target_reasons_and_evidence(
    tmp_path: Path,
) -> None:
    history = tmp_path / "history"
    selected = tmp_path / "selected"
    response = {
        "external_evidence": [
            {
                "category": "market",
                "source_url": "https://example.com/market",
                "fact": "Risk appetite remains weak.",
            }
        ]
    }
    target = {
        "portfolio_targets": [
            {
                "symbol": "600000.SH",
                "target_position_account": 0.0,
                "comfortable_buy_price": None,
                "reason_codes": ["market_regime", "cash_opportunity_cost"],
                "evidence_refs": ["/external_evidence/0"],
                "supporting_evidence_refs": [],
                "opposing_evidence_refs": ["/external_evidence/0"],
                "opposing_evidence_status": "dominant",
                "opposing_evidence_assessment": "Weak market blocks an entry.",
                "invalidation_condition": "Market breadth recovers.",
                "invalidation_evidence_refs": ["/external_evidence/0"],
                "cash_comparison_status": "cash_preferred",
                "cash_comparison": "Cash has the better risk-adjusted profile.",
                "cash_comparison_evidence_refs": ["/external_evidence/0"],
                "source_traders": ["stable"],
            }
        ]
    }
    _write_json(history / "response.validated.json", response)
    _write_json(history / "target_portfolio.json", target)
    _write_json(selected / "trading_plan_final.json", {"trading_plan": {"orders": []}})

    quality = svc._validated_decision_quality_facts(
        history_root=history,
        selected_root=selected,
        manifest={
            "response_sha256": svc._content_digest(response),
            "target_portfolio_sha256": svc._content_digest(target),
        },
        ai_call_valid=True,
    )

    assert quality["buy_order_count"] == 0
    assert quality["sell_order_count"] == 0
    assert quality["target_decision_facts"] == [
        {
            "symbol": "600000.SH",
            "target_position_account": 0.0,
            "comfortable_buy_price": None,
            "reason_codes": ["market_regime", "cash_opportunity_cost"],
            "evidence_refs": ["/external_evidence/0"],
            "supporting_evidence_refs": [],
            "opposing_evidence_refs": ["/external_evidence/0"],
            "opposing_evidence_status": "dominant",
            "opposing_evidence_assessment": "Weak market blocks an entry.",
            "invalidation_condition": "Market breadth recovers.",
            "invalidation_evidence_refs": ["/external_evidence/0"],
            "cash_comparison_status": "cash_preferred",
            "cash_comparison": "Cash has the better risk-adjusted profile.",
            "cash_comparison_evidence_refs": ["/external_evidence/0"],
            "source_traders": ["stable"],
        }
    ]
    assert quality["referenced_external_evidence"][0]["fact"] == (
        "Risk appetite remains weak."
    )


def test_decision_quality_collects_all_external_reference_families(
    tmp_path: Path,
) -> None:
    history = tmp_path / "history"
    selected = tmp_path / "selected"
    response = {
        "external_evidence": [
            {"fact": f"fact-{index}"} for index in range(5)
        ]
    }
    target = {
        "portfolio_targets": [
            {
                "symbol": "600000.SH",
                "target_position_account": 0.1,
                "evidence_refs": ["/external_evidence/0"],
                "supporting_evidence_refs": ["/external_evidence/1/fact"],
                "opposing_evidence_refs": ["/external_evidence/2"],
                "invalidation_evidence_refs": ["/external_evidence/3/source_url"],
                "cash_comparison_evidence_refs": ["/external_evidence/4"],
                "source_traders": ["stable"],
            }
        ]
    }
    _write_json(history / "response.validated.json", response)
    _write_json(history / "target_portfolio.json", target)
    _write_json(selected / "trading_plan_final.json", {"trading_plan": {"orders": []}})

    quality = svc._validated_decision_quality_facts(
        history_root=history,
        selected_root=selected,
        manifest={
            "response_sha256": svc._content_digest(response),
            "target_portfolio_sha256": svc._content_digest(target),
        },
        ai_call_valid=True,
    )

    assert [
        row["index"] for row in quality["referenced_external_evidence"]
    ] == [0, 1, 2, 3, 4]


def test_nonempty_sealed_plan_without_matching_fill_is_excluded_from_outcomes(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
    )
    (research / "accounts" / "A" / "account_events.jsonl").write_text("", encoding="utf-8")

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["observed_outcome_day_count"] == 1
    assert result["outcome_day_count"] == 0
    assert result["outcome_dates"] == []
    assert result["excluded_outcome_dates"] == [days[1]]
    assert result["evaluation_gaps"] == ["missing_corresponding_fill"]
    assert result["selection_evidence"] == []
    excluded = result["excluded_selection_evidence"][0]
    assert excluded["outcome_valid"] is False
    assert excluded["technical_valid"] is False
    assert excluded["execution_evidence"] == {
        "status": "missing_corresponding_fill",
        "valid": False,
        "expected_order_count": 4,
        "matched_fill_count": 0,
        "observed_plan_file_modes": [],
        "fallback_fill_count": 0,
        "fallback_fill_event_ids": [],
        "plan_date": days[0],
        "execution_date": days[1],
    }


def test_forward_evaluation_attributes_only_executed_discovery_orders(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        modified_traders={"stable"},
    )
    selection_path = research / "execution_selections" / "A" / f"{days[1]}.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    request_id = str(selection["request_id"])
    outbox_path = research / "outbox" / f"{request_id}.json"
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    outbox["compact_request"]["model_input"]["traders"] = {trader: {"discovery_candidates": ([{"symbol": "300001.SZ"}] if trader == "stable" else [{"symbol": "300999.SZ"}])} for trader in TRADERS}
    _write_json(outbox_path, outbox)
    selected_root = research / str(selection["selected_plan_path"])
    stable_path = selected_root / "trading_plan_stable.json"
    stable = json.loads(stable_path.read_text(encoding="utf-8"))
    stable["trading_plan"]["orders"][0]["symbol"] = "300001.SZ"
    _write_json(stable_path, stable)
    selection["selected_plan_content_digest"] = _plan_root_digest(selected_root)
    _write_json(selection_path, selection)

    result = _resolve(project, research, formal)

    evidence = result["selection_evidence"][0]
    assert evidence["executed_ai_discovery_symbols_by_trader"]["stable"] == ["300001.SZ"]
    assert evidence["executed_ai_discovery_symbols_by_trader"]["trend"] == []
    attribution = result["modification_attribution_by_trader"]
    assert attribution["stable"]["ai_discovery_executed_day_count"] == 1
    assert attribution["stable"]["ai_discovery_executed_symbol_count"] == 1
    assert attribution["trend"]["ai_discovery_executed_symbol_count"] == 0


def test_account_final_plan_drives_modification_and_source_attribution(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        modified_traders={"stable"},
        current_contract=True,
    )
    selection_path = research / "execution_selections" / "A" / f"{days[1]}.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    request_id = str(selection["request_id"])
    selected_root = research / str(selection["selected_plan_path"])
    fallback_root = research / "plans" / "A" / "fallback" / days[0]
    selected_final_path = selected_root / "trading_plan_final.json"
    selected_final = json.loads(selected_final_path.read_text(encoding="utf-8"))
    fallback_final = json.loads(selected_final_path.read_text(encoding="utf-8"))
    selected_orders = selected_final["trading_plan"]["orders"]
    assert isinstance(selected_orders, list)
    selected_orders[1]["quantity"] = 200.0
    _write_json(selected_final_path, selected_final)
    _write_json(fallback_root / "trading_plan_final.json", fallback_final)

    outbox_path = research / "outbox" / f"{request_id}.json"
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    outbox["compact_request"]["model_input"]["traders"] = {
        trader: {
            "discovery_candidates": (
                [{"symbol": "000001.SZ"}, {"symbol": "000002.SZ"}]
                if trader == "trend"
                else [{"symbol": f"{TRADERS.index(trader) + 1:06d}.SZ"}]
            )
        }
        for trader in TRADERS
    }
    _write_json(outbox_path, outbox)

    selection["selected_plan_content_digest"] = _plan_root_digest(selected_root)
    _write_json(selection_path, selection)
    events_path = research / "accounts" / "A" / "account_events.jsonl"
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    events[0]["payload"]["source_plan_sha256"] = _file_digest(selected_final_path)
    events_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in events) + "\n",
        encoding="utf-8",
    )

    result = _resolve(project, research, formal)

    evidence = result["selection_evidence"][0]
    assert evidence["account_plan_modified"] is True
    assert evidence["account_modified_symbols"] == ["000002.SZ"]
    assert evidence["modified_by_trader"]["stable"] is False
    assert evidence["modified_by_trader"]["trend"] is True
    assert evidence["executed_ai_discovery_symbols_by_trader"]["stable"] == [
        "000001.SZ"
    ]
    assert evidence["executed_ai_discovery_symbols_by_trader"]["trend"] == [
        "000002.SZ"
    ]


def test_current_all_cash_decision_records_account_and_seat_modification(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        current_contract=True,
    )
    selection_path = research / "execution_selections" / "A" / f"{days[1]}.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    request_id = str(selection["request_id"])
    selected_root = research / str(selection["selected_plan_path"])
    fallback_root = research / "plans" / "A" / "fallback" / days[0]
    fallback_final = {
        "trading_plan": {
            "orders": [
                {
                    "symbol": f"{TRADERS.index(trader) + 1:06d}.SZ",
                    "action": "buy",
                    "quantity": 100.0,
                }
                for trader in TRADERS
            ]
        }
    }
    _write_json(fallback_root / "trading_plan_final.json", fallback_final)
    _write_json(
        selected_root / "trading_plan_final.json",
        {"trading_plan": {"orders": []}},
    )

    history_root = research / "history" / days[0] / request_id
    response_path = history_root / "response.validated.json"
    response = json.loads(response_path.read_text(encoding="utf-8"))
    for decision in response["decisions_by_trader"].values():
        decision["targets"][0]["target_position_seat_local"] = 0.0
    _write_json(response_path, response)
    target_path = history_root / "target_portfolio.json"
    target = json.loads(target_path.read_text(encoding="utf-8"))
    target["portfolio_targets"] = []
    _write_json(target_path, target)
    manifest_path = history_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["response_sha256"] = _content_digest(response)
    manifest["target_portfolio_sha256"] = _content_digest(target)
    _write_json(manifest_path, manifest)
    selection["selected_plan_content_digest"] = _plan_root_digest(selected_root)
    _write_json(selection_path, selection)

    events_path = research / "accounts" / "A" / "account_events.jsonl"
    events = [
        json.loads(line)
        for line in events_path.read_text(encoding="utf-8").splitlines()
    ]
    events[0]["payload"]["source_plan_sha256"] = _file_digest(
        selected_root / "trading_plan_final.json"
    )
    events_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=True) for row in events) + "\n",
        encoding="utf-8",
    )

    result = _resolve(project, research, formal)

    evidence = result["selection_evidence"][0]
    assert evidence["account_plan_modified"] is True
    assert evidence["account_modified_symbols"] == [
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
        "000004.SZ",
    ]
    assert evidence["modified_by_trader"] == {
        trader: True for trader in TRADERS
    }


def test_decision_quality_rejects_validated_artifact_digest_drift(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
    )
    selection = json.loads((research / "execution_selections" / "A" / f"{days[1]}.json").read_text(encoding="utf-8"))
    response_path = research / "history" / days[0] / str(selection["request_id"]) / "response.validated.json"
    _write_json(response_path, {"external_evidence": [{"fact": "tampered"}]})

    with pytest.raises(
        ValueError,
        match="ai_forward_evaluation_decision_quality_digest_mismatch",
    ):
        _resolve(project, research, formal)


def test_fallback_day_remains_outcome_but_is_not_valid_ai_call(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        ai_valid=[False],
    )

    result = _resolve(project, research, formal)

    assert result["outcome_valid_day_count"] == 1
    assert result["ai_call_valid_day_count"] == 0
    assert result["fallback_day_count"] == 1
    assert result["metric_semantics"]["failed_ai_days"] == (
        "included_via_A_no_order_carry_forward_intention_to_treat"
    )
    assert result["selection_evidence"][0]["fallback_used"] is True
    assert result["selection_evidence"][0]["alpha_eligible"] is False


def test_fallback_without_same_day_outbox_remains_visible_without_ai_provenance(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        ai_valid=[False],
    )
    for path in (research / "outbox").glob("*.json"):
        path.unlink()

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["research_only"] is True
    assert result["write_performed"] is False
    assert result["outcome_day_count"] == 1
    assert result["outcome_valid_day_count"] == 1
    assert result["ai_call_valid_day_count"] == 0
    assert result["technical_valid_day_count"] == 0
    assert result["fallback_day_count"] == 1
    evidence = result["selection_evidence"][0]
    assert evidence["request_id"] == ""
    assert evidence["policy_version"] is None
    assert evidence["fallback_used"] is True
    assert evidence["ai_call_valid"] is False
    assert evidence["technical_valid"] is False
    assert evidence["evaluation_identity"]["identity_status"] == "unavailable_fallback_without_request"


def test_rejected_revalidation_is_structured_unavailable_not_traceback(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
    )
    selection = json.loads((research / "execution_selections" / "A" / "2026-01-06.json").read_text(encoding="utf-8"))
    request_id = str(selection["request_id"])
    manifest_path = research / "history" / "2026-01-05" / request_id / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["status"] = "stale"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    _write_json(
        research / "inbox" / request_id / "validator_receipt.json",
        {"status": "rejected", "request_id": request_id, "errors": ["policy_content_drift"]},
    )

    result = _resolve(project, research, formal)

    assert result["status"] == "unavailable"
    assert result["ai_call_valid_day_count"] == 0
    assert result["reasons"] == ["validated_ai_artifact_not_currently_validated:2026-01-06"]
    assert result["selection_evidence"][0]["ai_call_valid"] is False


def test_anonymous_fallback_keeps_unselected_same_day_outboxes_audit_only(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        ai_valid=[False],
    )
    original_path = next((research / "outbox").glob("*.json"))
    duplicate_request_id = "atd_ffffffffffffffffffffffffffffffff"
    duplicate = json.loads(original_path.read_text(encoding="utf-8"))
    duplicate["request_id"] = duplicate_request_id
    _write_json(research / "outbox" / f"{duplicate_request_id}.json", duplicate)

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["outcome_valid_day_count"] == 1
    assert result["ai_call_valid_day_count"] == 0
    evidence = result["selection_evidence"][0]
    assert evidence["request_id"] == ""
    assert evidence["policy_version"] is None
    assert evidence["evaluation_identity"]["identity_status"] == ("unavailable_fallback_without_request")
    audit = {row["request_id"]: row for row in evidence["same_day_outbox_audit"]}
    assert set(audit) == {original_path.stem, duplicate_request_id}
    assert all(row["selected_for_execution"] is False for row in audit.values())


def test_fallback_receipt_request_id_is_accepted_when_same_day_outbox_matches(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        ai_valid=[False],
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    request_id = next((research / "outbox").glob("*.json")).stem
    selection["request_id"] = request_id
    _write_json(selection_path, selection)

    result = _resolve(project, research, formal)

    assert result["outcome_valid_day_count"] == 1
    assert result["ai_call_valid_day_count"] == 0
    assert result["selection_evidence"][0]["fallback_used"] is True


def test_fallback_receipt_request_id_selects_exact_outbox_among_same_day_attempts(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        ai_valid=[False],
    )
    original_path = next((research / "outbox").glob("*.json"))
    selected_request_id = original_path.stem
    duplicate_request_id = "atd_ffffffffffffffffffffffffffffffff"
    duplicate = json.loads(original_path.read_text(encoding="utf-8"))
    duplicate["request_id"] = duplicate_request_id
    duplicate["policy"]["policy_version"] = "fixture-v2"
    duplicate["policy_sha256"] = _content_digest(duplicate["policy"])
    _write_json(research / "outbox" / f"{duplicate_request_id}.json", duplicate)

    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    selection["request_id"] = selected_request_id
    _write_json(selection_path, selection)

    result = _resolve(project, research, formal)

    assert result["outcome_valid_day_count"] == 1
    assert result["ai_call_valid_day_count"] == 0
    evidence = result["selection_evidence"][0]
    assert evidence["request_id"] == selected_request_id
    audit = {row["request_id"]: row for row in evidence["same_day_outbox_audit"]}
    assert set(audit) == {selected_request_id, duplicate_request_id}
    assert audit[selected_request_id]["selected_for_execution"] is True
    assert audit[duplicate_request_id]["selected_for_execution"] is False


def test_fallback_fill_is_excluded_from_account_outcome(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        ai_valid=[False],
    )
    fallback_plan = research / "plans" / "A" / "fallback" / days[0] / "trading_plan_stable.json"
    _append_jsonl(
        research / "accounts" / "A" / "account_events.jsonl",
        {
            "event_id": "historical-fallback-fill",
            "event_time": f"{days[1]}T09:30:00+08:00",
            "type": "fill",
            "payload": {
                "symbol": "000001.SZ",
                "side": "buy",
                "quantity": 100.0,
                "price": 10.0,
                "fees_total": 0.12,
                "seat_id": "A",
                "owner_trader": "A",
                "source_plan_date": days[0],
                "source_execution_date": days[1],
                "source_plan_path": fallback_plan.as_posix(),
                "source_plan_sha256": _file_digest(fallback_plan),
            },
        },
    )

    result = _resolve(project, research, formal)

    assert result["outcome_valid_day_count"] == 0
    assert result["selection_evidence"] == []
    assert result["evaluation_gaps"] == ["fallback_fill_observed"]
    excluded = result["excluded_selection_evidence"][0]
    assert excluded["execution_evidence"]["status"] == "fallback_fill_observed"
    assert excluded["execution_evidence"]["fallback_fill_count"] == 1
    assert excluded["execution_evidence"]["valid"] is False


def test_uncommitted_revision_selection_is_rejected(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
    )
    selection_path = research / "execution_selections" / "A" / f"{days[1]}.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert isinstance(selection, dict)
    request_id = str(selection["request_id"])
    selection.update(
        {
            "revision_scope": "pre_execution_selection",
            "incident_id": "c" * 64,
            "superseded_account_archive_path": (
                f"accounts/A/revision_history/{days[1]}/{request_id}"
            ),
        }
    )
    _write_json(selection_path, selection)

    with pytest.raises(
        ValueError,
        match=(
            "ai_forward_evaluation_selection_revision_invalid:"
            f"{days[1]}:a_execution_selection_revision_not_committed"
        ),
    ):
        _resolve(project, research, formal)


def test_technical_coverage_requires_valid_call_and_leakage_safe_clock(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
    )
    outbox_path = next((research / "outbox").glob("*.json"))
    outbox = json.loads(outbox_path.read_text(encoding="utf-8"))
    outbox["compact_request"]["decision_clock"]["decision_cutoff"] = f"{days[1]}T09:00:00+08:00"
    _write_json(outbox_path, outbox)

    result = _resolve(project, research, formal)

    assert result["ai_call_valid_day_count"] == 1
    assert result["outcome_valid_day_count"] == 0
    assert result["technical_valid_day_count"] == 0
    assert result["technical_coverage_ratio"] == 0.0
    assert result["future_leakage_zero"] is False


def test_authorized_rerun_becomes_preroll_for_later_premarket_outcome(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(2) for lane in ("F", "R", "A")}
    values["A"][1]["stable"] = 60_000.0
    values["A"][2]["stable"] = 66_000.0
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=2,
        lane_values=values,
    )
    rerun_selection_path = research / "execution_selections" / "A" / f"{days[1]}.json"
    rerun_selection = json.loads(rerun_selection_path.read_text(encoding="utf-8"))
    rerun_selection["decision_timing"] = "authorized_rerun"
    rerun_selection["alpha_eligible"] = False
    _write_json(rerun_selection_path, rerun_selection)
    rerun_manifest_path = research / "history" / days[0] / str(rerun_selection["request_id"]) / "manifest.json"
    rerun_manifest = json.loads(rerun_manifest_path.read_text(encoding="utf-8"))
    rerun_manifest["decision_timing"] = "authorized_rerun"
    rerun_manifest["alpha_eligible"] = False
    _write_json(rerun_manifest_path, rerun_manifest)

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["preroll_date"] == days[1]
    assert result["outcome_dates"] == [days[2]]
    assert result["outcome_day_count"] == 1
    assert result["alpha_ineligible_outcome_dates"] == [days[1]]
    assert result["metrics_by_lane"]["A"]["stable"]["total_return_after_fee"] == (pytest.approx(0.1))
    assert result["selection_evidence"][0]["decision_timing"] == "premarket"
    rerun_evidence = result["alpha_ineligible_selection_evidence"][0]
    assert rerun_evidence["execution_date"] == days[1]
    assert rerun_evidence["decision_timing"] == "authorized_rerun"
    assert rerun_evidence["alpha_eligible"] is False


def test_same_policy_version_model_identity_change_starts_new_segment(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(2) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=2,
        lane_values=values,
        models=["gpt-a", "gpt-b"],
    )

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["policy_version"] == "fixture-v1"
    assert result["outcome_day_count"] == 1
    assert len(result["selection_evidence"]) == 1
    assert result["selection_evidence"][0]["evaluation_identity"]["model"] == "gpt-b"
    assert "metrics_by_lane" in result
    assert "comparisons" in result
    assert "checkpoints" in result


def test_same_policy_version_bundle_change_starts_new_segment(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(2) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=2,
        lane_values=values,
        bundle_markers=["bundle-a", "bundle-b"],
    )

    result = _resolve(project, research, formal)

    assert result["status"] == "collecting"
    assert result["outcome_day_count"] == 1
    assert len(result["selection_evidence"]) == 1
    assert "metrics_by_lane" in result
    assert "comparisons" in result
    assert "checkpoints" in result


def test_day_5_is_observation_only_even_when_a_loses_money(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(5) for lane in ("F", "R", "A")}
    for index in range(1, 6):
        values["A"][index]["stable"] = 50_000.0 - 300.0 * index
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=5,
        lane_values=values,
        modified_traders={"stable"},
    )

    result = _resolve(project, research, formal)
    checkpoint = result["checkpoints"]["day_5"]
    stable = checkpoint["observations_by_trader"]["stable"]

    assert checkpoint["scope"] == "technical_and_risk_observation_only"
    assert checkpoint["alpha_decision_allowed"] is False
    assert checkpoint["rule_admission_allowed"] is False
    assert stable["status"] == "observed"
    assert stable["actual_change_observed"] is True
    assert stable["risk_observation"]["max_drawdown"] > 0.0
    assert "decision" not in stable
    assert "day_10" not in result["checkpoints"]
    assert "day_40" not in result["checkpoints"]


def test_day_21_does_not_rewrite_fixed_first_20_day_window(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(21) for lane in ("F", "R", "A")}
    for index in range(1, 21):
        values["A"][index]["stable"] = 50_000.0 + 100.0 * index
    values["A"][21]["stable"] = 45_000.0
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=21,
        lane_values=values,
        modified_traders={"stable"},
    )

    result = _resolve(project, research, formal)
    day_20 = result["checkpoints"]["day_20"]["window"]

    assert len(day_20["outcome_dates"]) == 20
    assert day_20["comparisons"]["A-F"]["stable"]["total_return_after_fee"] == pytest.approx(0.04)
    assert result["comparisons"]["A-F"]["stable"]["total_return_after_fee"] < 0.0


def test_policy_change_restarts_preroll_and_outcome_count(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(21) for lane in ("F", "R", "A")}
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=21,
        lane_values=values,
        policy_versions=["fixture-v1"] * 20 + ["fixture-v2"],
    )

    result = _resolve(project, research, formal)

    assert result["policy_version"] == "fixture-v2"
    assert result["outcome_day_count"] == 1
    assert result["preroll_date"] == "2026-01-25"


def test_selection_request_mismatch_is_rejected(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
    )
    selection_path = research / "execution_selections" / "A" / f"{days[1]}.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    selection["request_id"] = "atd_ffffffffffffffffffffffffffffffff"
    _write_json(selection_path, selection)

    with pytest.raises(ValueError, match="selected_outbox_missing"):
        _resolve(project, research, formal)


def test_multiple_same_day_outboxes_follow_selection_request_and_keep_audit(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(1) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=1,
        lane_values=values,
        modified_traders={"stable"},
    )
    selected_request_id = "atd_00000000000000000000000000000001"
    selected_path = research / "outbox" / f"{selected_request_id}.json"
    unselected_request_id = "atd_ffffffffffffffffffffffffffffffff"
    unselected = json.loads(selected_path.read_text(encoding="utf-8"))
    unselected["request_id"] = unselected_request_id
    unselected["policy"]["policy_version"] = "fixture-v2"
    unselected["policy_sha256"] = _content_digest(unselected["policy"])
    _write_json(research / "outbox" / f"{unselected_request_id}.json", unselected)
    _write_json(
        research / "inbox" / unselected_request_id / "runner_receipt.json",
        {"status": "failed", "failure_reason": "cli_version_mismatch"},
    )
    _write_json(
        research / "inbox" / unselected_request_id / "validator_receipt.json",
        {"status": "rejected"},
    )
    _write_json(
        research / "inbox" / unselected_request_id / "shadow_finalize_receipt.json",
        {"status": "validation_rejected"},
    )

    result = _resolve(project, research, formal)

    assert result["policy_version"] == "fixture-v1"
    assert result["outcome_dates"] == [days[1]]
    assert result["ai_call_valid_day_count"] == 1
    evidence = result["selection_evidence"][0]
    assert evidence["request_id"] == selected_request_id
    audit = {row["request_id"]: row for row in evidence["same_day_outbox_audit"]}
    assert set(audit) == {selected_request_id, unselected_request_id}
    assert audit[selected_request_id]["selected_for_execution"] is True
    assert audit[selected_request_id]["validated_history_present"] is True
    assert audit[unselected_request_id] == {
        "request_id": unselected_request_id,
        "policy_version": "fixture-v2",
        "selected_for_execution": False,
        "runner_status": "failed",
        "runner_failure_reason": "cli_version_mismatch",
        "validator_status": "rejected",
        "finalize_status": "validation_rejected",
        "validated_history_present": False,
    }


def test_day_60_is_not_due_after_validated_to_anonymous_fallback_identity_change(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(60) for lane in ("F", "R", "A")}
    for index in range(1, 61):
        values["A"][index]["stable"] = 50_000.0 + 100.0 * index
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=60,
        lane_values=values,
        ai_valid=[True] * 19 + [False] * 41,
        modified_traders={"stable"},
    )

    result = _resolve(project, research, formal)

    assert result["outcome_day_count"] == 41
    assert result["ai_call_valid_day_count"] == 0
    assert result["fallback_day_count"] == 41
    assert result["checkpoints"]["day_60"]["status"] == "not_due"


def test_day_60_requires_actual_ai_override_in_each_twenty_day_window(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(60) for lane in ("F", "R", "A")}
    for index in range(1, 61):
        values["A"][index]["stable"] = 50_000.0 + 100.0 * index
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=60,
        lane_values=values,
        modified_traders=set(),
    )

    result = _resolve(project, research, formal)
    stable = result["checkpoints"]["day_60"]["decisions_by_trader"]["stable"]

    assert stable["window_directions"] == ["positive", "positive", "positive"]
    assert stable["window_technical_ok"] is True
    assert stable["window_modified_day_counts"] == [0, 0, 0]
    assert stable["override_evidence_ok"] is False
    assert stable["criteria_met"] is False
    assert stable["rule_candidate_review_eligible"] is False


def test_day_60_allows_rule_candidate_review_after_three_modified_windows(
    tmp_path: Path,
) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(60) for lane in ("F", "R", "A")}
    for index in range(1, 61):
        values["A"][index]["stable"] = 50_000.0 + 100.0 * index
    _seed_days(
        research=research,
        formal=formal,
        outcome_count=60,
        lane_values=values,
        modified_traders={"stable"},
    )

    result = _resolve(project, research, formal)
    stable = result["checkpoints"]["day_60"]["decisions_by_trader"]["stable"]

    assert stable["window_modified_day_counts"] == [20, 20, 20]
    assert stable["override_evidence_ok"] is True
    assert stable["criteria_met"] is True
    assert stable["rule_candidate_review_eligible"] is True


def test_research_root_outside_project_contract_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    with pytest.raises(ValueError, match="ai_forward_evaluation_research_root_invalid"):
        build_ai_trading_decision_forward_evaluation(
            project_root=project,
            research_root=tmp_path / "outside",
            formal_account_root=project / "ai_trading" / "test" / "formal",
        )


def test_retired_replay_run_research_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    replay_root = project / "ai_trading" / "runtime" / "replay" / "runs" / "demo_001"
    replay_root.mkdir(parents=True)
    with pytest.raises(ValueError, match="ai_forward_evaluation_research_root_invalid"):
        svc._resolve_roots(
            project_root=project,
            research_root=replay_root,
            formal_account_root=project / "runtime_data" / "accounting",
        )


def test_retired_replay_formal_account_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    research_root = project / "ai_trading" / "runtime"
    formal_root = project / "ai_trading" / "runtime" / "replay" / "runs" / "f_lane_001" / "accounts" / "F"
    research_root.mkdir(parents=True)

    with pytest.raises(ValueError, match="ai_forward_evaluation_formal_account_root_invalid"):
        svc._resolve_roots(
            project_root=project,
            research_root=research_root,
            formal_account_root=formal_root,
        )


def test_legacy_runtime_test_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    with pytest.raises(ValueError, match="ai_forward_evaluation_research_root_invalid"):
        build_ai_trading_decision_forward_evaluation(
            project_root=project,
            research_root=project / "runtime_data" / "test" / "legacy-ai",
            formal_account_root=project / "ai_trading" / "test" / "formal",
        )


def test_outcome_end_date_freezes_evaluation_at_requested_day(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    values = {lane: _flat_values(5) for lane in ("F", "R", "A")}
    days = _seed_days(
        research=research,
        formal=formal,
        outcome_count=5,
        lane_values=values,
    )

    result = build_ai_trading_decision_forward_evaluation(
        project_root=project,
        research_root=research,
        formal_account_root=formal,
        outcome_end_date=days[3],
    )

    assert result["outcome_dates"] == days[1:4]
    assert result["outcome_day_count"] == 3


def test_outcome_end_date_rejects_invalid_date(tmp_path: Path) -> None:
    project, research, formal = _fixture_roots(tmp_path)
    with pytest.raises(ValueError, match="outcome_end_date_invalid"):
        build_ai_trading_decision_forward_evaluation(
            project_root=project,
            research_root=research,
            formal_account_root=formal,
            outcome_end_date="not-a-date",
        )
