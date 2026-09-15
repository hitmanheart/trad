"""
文件路径：tests/unit/zui/test_ai_trading_decision_read_model.py
文件名：test_ai_trading_decision_read_model.py
文件职责：验证 AI 决策 P1-6 技术差异读模型的同日、同单位、回退和只读边界。
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from pathlib import Path

from zui.services.ai_trading_decision_read_model import (
    build_ai_trading_decision_technical_difference_view_model,
)

TRADERS = ("stable", "trend", "opportunistic", "explorer")
FINGERPRINT = "a" * 64


def _dict(value: object) -> dict[str, object]:
    assert isinstance(value, Mapping)
    return dict(value)


def _rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_dict(item) for item in value]


def _symbols(trader: str) -> tuple[str, str]:
    offset = TRADERS.index(trader) * 2 + 1
    return f"{offset:06d}.SZ", f"{offset + 1:06d}.SZ"


def _formal_plan() -> dict[str, object]:
    signals: list[dict[str, object]] = []
    for trader in TRADERS:
        held, candidate = _symbols(trader)
        signals.extend(
            [
                {
                    "symbol": held,
                    "owner_trader": trader,
                    "seat_id": trader,
                    "target_position": 0.025,
                },
                {
                    "symbol": candidate,
                    "owner_trader": trader,
                    "seat_id": trader,
                    "target_position": 0.05,
                },
            ]
        )
    return {
        "plan_metadata": {"as_of_date": "2026-08-26", "plan_type": "official"},
        "signals": signals,
    }


def _compact_request(*, current: bool = False) -> dict[str, object]:
    traders: dict[str, object] = {}
    for trader in TRADERS:
        held, candidate = _symbols(trader)
        raw_rows = [
            {
                "symbol": held,
                "rl_target_position_seat_local": 0.10,
                "rl_current_position_seat_local": 0.20,
                "seat_to_account_position_scale": 0.25,
            },
            {
                "symbol": candidate,
                "rl_target_position_seat_local": 0.20,
                "rl_current_position_seat_local": 0.0,
                "seat_to_account_position_scale": 0.25,
            },
        ]
        if current:
            for row in raw_rows:
                row.pop("rl_current_position_seat_local")
                row.pop("seat_to_account_position_scale")
        traders[trader] = {
            "discovery_candidates": [],
            "selector_topn": [
                {"symbol": held, "score": 0.8},
                {"symbol": candidate, "score": 0.7},
            ],
            "policy_raw_target_rows": raw_rows,
            "account": {
                "cash": 30000.0,
                "positions": [{"symbol": held, "shares_total": 100.0}],
            },
            "eligible_symbols": [held, candidate],
        }
    return {
        "schema_version": (
            "ai_trading_decision_compact_request_v4"
            if current
            else "ai_trading_decision_compact_request_v3"
        ),
        "status": "ready",
        "track_id": "A",
        "research_only": True,
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {"as_of_date": "2026-08-26"},
        "model_input": {"traders": traders},
    }


def _validated_response(*, current: bool = False) -> dict[str, object]:
    decisions: dict[str, object] = {}
    for trader in TRADERS:
        held, candidate = _symbols(trader)
        targets = [
            {
                "symbol": held,
                "target_position_seat_local": 0.10,
                "reason_codes": ["raw_confirm"],
                "evidence_refs": [f"/model_input/traders/{trader}/policy_raw_target_rows/0"],
            },
            {
                "symbol": candidate,
                "target_position_seat_local": 0.30,
                "reason_codes": ["raw_override"],
                "evidence_refs": [f"/model_input/traders/{trader}/policy_raw_target_rows/1"],
            },
        ]
        if trader == "explorer":
            targets = targets[:1]
        decisions[trader] = {
            "status": "ready",
            "targets": targets,
            "abstain_reason": None,
        }
    return {
        "schema_version": "trading_decision_v2" if current else "trading_decision_v1",
        "ai_input_fingerprint": FINGERPRINT,
        "status": "ready",
        "external_evidence": [],
        "decisions_by_trader": decisions,
    }


def _compiler_target(*, current: bool = False) -> dict[str, object]:
    response = _validated_response(current=current)
    decisions = _dict(response["decisions_by_trader"])
    seats: dict[str, object] = {}
    for trader in TRADERS:
        decision = _dict(decisions[trader])
        targets = _rows(decision["targets"])
        compiled_rows = [
            {
                "symbol": row["symbol"],
                "target_position_seat_local": row["target_position_seat_local"],
                "source": "ai_trading_decision",
            }
            for row in targets
        ]
        seats[trader] = {
            "status": "accepted",
            "decision_source": "ai_trading_decision",
            "targets": compiled_rows,
            "rejection_reasons": [],
        }
    return {
        "schema_version": "ai_research_target_plan_v1",
        "track_id": "A",
        "research_only": True,
        "write_performed": False,
        "status": "ready",
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {"as_of_date": "2026-08-26"},
        "seats": seats,
    }


def _build(
    *,
    formal: Mapping[str, object] | None = None,
    request: Mapping[str, object] | None = None,
    response: Mapping[str, object] | None = None,
    compiled: Mapping[str, object] | None = None,
) -> dict[str, object]:
    return build_ai_trading_decision_technical_difference_view_model(
        formal_plan=formal or _formal_plan(),
        compact_request=request or _compact_request(),
        validated_ai_response=response or _validated_response(),
        compiler_target=compiled or _compiler_target(),
    )


def test_ready_report_normalizes_formal_account_target_to_seat_local() -> None:
    result = _build()

    assert result["status"] == "ready"
    assert result["research_only"] is True
    assert result["write_performed"] is False
    assert result["performance_evidence"] is False
    stable_held, stable_candidate = _symbols("stable")
    rows = {
        (str(row["trader"]), str(row["symbol"])): row
        for row in _rows(result["rows"])
    }
    held = rows[("stable", stable_held)]
    assert held["formal_target_position_account"] == 0.025
    assert held["formal_target_position_seat_local"] == 0.10
    assert held["raw_target_position_seat_local"] == 0.10
    assert held["raw_current_position_seat_local"] == 0.20
    assert held["research_position_intent"] == "reduce"
    candidate = rows[("stable", stable_candidate)]
    assert candidate["formal_target_position_seat_local"] == 0.20
    assert candidate["ai_target_position_seat_local"] == 0.30
    assert candidate["compiled_target_position_seat_local"] == 0.30
    assert candidate["raw_current_position_seat_local"] == 0.0
    assert candidate["research_position_intent"] == "open"
    assert candidate["ai_adopted"] is True
    assert candidate["candidate_source"] == "selector_or_holding"


def test_account_portfolio_exposes_final_target_and_seat_adoption() -> None:
    response = _validated_response()
    symbol = _symbols("stable")[1]
    decisions = _dict(response["decisions_by_trader"])
    trend = _dict(decisions["trend"])
    trend_targets = _rows(trend["targets"])
    trend_targets.append(
        {
            "symbol": symbol,
            "target_position_seat_local": 0.2,
            "reason_codes": ["raw_override"],
            "evidence_refs": [
                "/model_input/traders/stable/policy_raw_target_rows/1"
            ],
        }
    )
    trend["targets"] = trend_targets
    decisions["trend"] = trend
    response["decisions_by_trader"] = decisions
    portfolio_row = {
        "symbol": symbol,
        "target_position_account": 0.2,
        "comfortable_buy_price": 12.34,
        "source_traders": ["stable"],
        "reason_codes": ["raw_override"],
        "evidence_refs": [
            "/model_input/traders/stable/policy_raw_target_rows/1"
        ],
        "supporting_evidence_refs": [
            "/model_input/traders/stable/policy_raw_target_rows/1",
            "/model_input/evidence/symbols/000002.SZ/technical",
        ],
        "opposing_evidence_refs": ["/model_input/market/market_breadth"],
        "opposing_evidence_status": "resolved",
        "opposing_evidence_assessment": "Weak breadth is offset by stock evidence.",
        "invalidation_condition": "Relative strength breaks.",
        "invalidation_evidence_refs": [
            "/model_input/evidence/symbols/000002.SZ/technical"
        ],
        "cash_comparison_status": "beats_cash",
        "cash_comparison": "Expected return compensates for risk.",
        "cash_comparison_evidence_refs": [
            "/model_input/traders/stable/account",
            "/model_input/evidence/symbols/000002.SZ/technical",
        ],
    }
    response["portfolio_targets"] = [portfolio_row]
    compiled = _compiler_target()
    compiled["portfolio_targets"] = [portfolio_row]

    result = _build(response=response, compiled=compiled)

    assert result["account_portfolio_status"] == "ready"
    rows = _rows(result["account_portfolio_rows"])
    assert len(rows) == 1
    row = rows[0]
    assert row["compiled_target_position_account"] == 0.2
    assert row["source_traders"] == ["stable"]
    assert row["cash_comparison_status"] == "beats_cash"
    proposals = {
        item["trader"]: item
        for item in _rows(row["seat_proposals"])
    }
    assert proposals["stable"]["adoption_status"] == "adopted"
    assert proposals["trend"]["adoption_status"] == "not_adopted"


def test_legacy_history_without_account_portfolio_remains_readable() -> None:
    result = _build()

    assert result["status"] == "ready"
    assert result["account_portfolio_status"] == "legacy_unavailable"
    assert result["account_portfolio_rows"] == []
    assert result["rows"]


def test_current_v4_v2_reads_unified_account_without_legacy_scale_fields() -> None:
    request = _compact_request(current=True)
    traders = _dict(_dict(request["model_input"])["traders"])
    stable = _dict(traders["stable"])
    stable_held, _stable_candidate = _symbols("stable")
    stable["policy_raw_target_rows"] = [
        row
        for row in _rows(stable["policy_raw_target_rows"])
        if row["symbol"] != stable_held
    ]
    traders["stable"] = stable
    request["model_input"] = {"traders": traders}
    response = _validated_response(current=True)
    compiled = _compiler_target(current=True)
    portfolio_row = {
        "symbol": stable_held,
        "target_position_account": 0.1,
        "source_traders": ["stable"],
    }
    response["portfolio_targets"] = [portfolio_row]
    compiled["portfolio_targets"] = [portfolio_row]

    result = _build(request=request, response=response, compiled=compiled)

    assert result["status"] == "ready"
    assert result["account_portfolio_status"] == "ready"
    assert not any(
        str(item).startswith("policy_raw_holding_incomplete")
        for item in result["blockers"]
    )
    row = next(
        item
        for item in _rows(result["rows"])
        if item["trader"] == "stable" and item["symbol"] == stable_held
    )
    assert row["seat_to_account_position_scale"] is None
    assert row["formal_target_position_seat_local"] is None
    assert row["raw_current_position_seat_local"] is None


def test_current_v4_v2_empty_portfolio_is_a_valid_all_cash_decision() -> None:
    response = _validated_response(current=True)
    decisions = _dict(response["decisions_by_trader"])
    compiled = _compiler_target(current=True)
    seats = _dict(compiled["seats"])
    for trader in TRADERS:
        decision = _dict(decisions[trader])
        targets = _rows(decision["targets"])
        for row in targets:
            row["target_position_seat_local"] = 0.0
        decision["targets"] = targets
        decisions[trader] = decision
        seat = _dict(seats[trader])
        compiled_targets = _rows(seat["targets"])
        for row in compiled_targets:
            row["target_position_seat_local"] = 0.0
        seat["targets"] = compiled_targets
        seats[trader] = seat
    response["decisions_by_trader"] = decisions
    response["portfolio_targets"] = []
    compiled["seats"] = seats
    compiled["portfolio_targets"] = []

    result = _build(
        request=_compact_request(current=True),
        response=response,
        compiled=compiled,
    )

    assert result["status"] == "ready"
    assert result["account_portfolio_status"] == "ready"
    assert result["account_portfolio_rows"] == []


def test_request_response_schema_generations_cannot_be_crossed() -> None:
    result = _build(
        request=_compact_request(current=True),
        response=_validated_response(),
        compiled=_compiler_target(current=True),
    )

    assert result["status"] == "unavailable"
    assert "validated_response_schema_invalid" in result["blockers"]


def test_discovery_candidate_source_is_exposed_without_becoming_advice() -> None:
    request = _compact_request()
    traders = _dict(_dict(request["model_input"])["traders"])
    stable = _dict(traders["stable"])
    discovery_symbol = "300001.SZ"
    stable["discovery_candidates"] = [
        {
            "symbol": discovery_symbol,
            "rank": 21,
            "score": 0.7,
            "factors": {},
        }
    ]
    eligible = stable["eligible_symbols"]
    assert isinstance(eligible, list)
    stable["eligible_symbols"] = [*eligible, discovery_symbol]
    traders["stable"] = stable
    request["model_input"] = {"traders": traders}

    response = _validated_response()
    decisions = _dict(response["decisions_by_trader"])
    stable_decision = _dict(decisions["stable"])
    response_targets = _rows(stable_decision["targets"])
    response_targets.append(
        {
            "symbol": discovery_symbol,
            "target_position_seat_local": 0.1,
            "reason_codes": ["ai_discovery"],
            "evidence_refs": [
                "/model_input/traders/stable/discovery_candidates/0"
            ],
        }
    )
    stable_decision["targets"] = response_targets
    decisions["stable"] = stable_decision
    response["decisions_by_trader"] = decisions

    compiled = _compiler_target()
    seats = _dict(compiled["seats"])
    stable_seat = _dict(seats["stable"])
    compiled_targets = _rows(stable_seat["targets"])
    compiled_targets.append(
        {
            "symbol": discovery_symbol,
            "target_position_seat_local": 0.1,
            "source": "ai_trading_decision",
            "candidate_source": "ai_discovery",
        }
    )
    stable_seat["targets"] = compiled_targets
    seats["stable"] = stable_seat
    compiled["seats"] = seats

    result = _build(request=request, response=response, compiled=compiled)

    row = next(
        row
        for row in _rows(result["rows"])
        if row["trader"] == "stable" and row["symbol"] == discovery_symbol
    )
    assert row["candidate_source"] == "ai_discovery"
    assert result["performance_evidence"] is False


def test_raw_only_candidate_source_is_exposed_without_selector_attribution() -> None:
    request = _compact_request()
    traders = _dict(_dict(request["model_input"])["traders"])
    stable = _dict(traders["stable"])
    raw_only_symbol = "300003.SZ"
    raw_rows = _rows(stable["policy_raw_target_rows"])
    raw_rows.append(
        {
            "symbol": raw_only_symbol,
            "rl_target_position_seat_local": 0.0,
            "rl_current_position_seat_local": 0.0,
            "seat_to_account_position_scale": 0.25,
        }
    )
    stable["policy_raw_target_rows"] = raw_rows
    eligible = stable["eligible_symbols"]
    assert isinstance(eligible, list)
    stable["eligible_symbols"] = [*eligible, raw_only_symbol]
    traders["stable"] = stable
    request["model_input"] = {"traders": traders}

    response = _validated_response()
    decisions = _dict(response["decisions_by_trader"])
    stable_decision = _dict(decisions["stable"])
    response_targets = _rows(stable_decision["targets"])
    response_targets.append(
        {
            "symbol": raw_only_symbol,
            "target_position_seat_local": 0.10,
            "reason_codes": ["raw_override"],
            "evidence_refs": [
                "/model_input/traders/stable/policy_raw_target_rows/2"
            ],
        }
    )
    stable_decision["targets"] = response_targets
    decisions["stable"] = stable_decision
    response["decisions_by_trader"] = decisions

    compiled = _compiler_target()
    seats = _dict(compiled["seats"])
    stable_seat = _dict(seats["stable"])
    compiled_targets = _rows(stable_seat["targets"])
    compiled_targets.append(
        {
            "symbol": raw_only_symbol,
            "target_position_seat_local": 0.10,
            "source": "ai_trading_decision",
            "candidate_source": "policy_raw",
        }
    )
    stable_seat["targets"] = compiled_targets
    seats["stable"] = stable_seat
    compiled["seats"] = seats

    result = _build(request=request, response=response, compiled=compiled)

    row = next(
        row
        for row in _rows(result["rows"])
        if row["trader"] == "stable" and row["symbol"] == raw_only_symbol
    )
    assert row["candidate_source"] == "policy_raw"


def test_nonheld_omitted_ai_target_is_explicit_technical_zero() -> None:
    result = _build()

    _, explorer_candidate = _symbols("explorer")
    row = next(
        row
        for row in _rows(result["rows"])
        if row["trader"] == "explorer" and row["symbol"] == explorer_candidate
    )
    assert row["ai_target_explicit"] is False
    assert row["ai_target_position_seat_local"] == 0.0
    assert row["compiled_target_position_seat_local"] == 0.0
    assert row["ai_adopted"] is True


def test_raw_fallback_exposes_compiler_rejection_without_profit_claim() -> None:
    compiled = _compiler_target()
    seats = _dict(compiled["seats"])
    trend = _dict(seats["trend"])
    held, candidate = _symbols("trend")
    trend.update(
        {
            "status": "fallback",
            "decision_source": "policy_raw_fallback",
            "targets": [
                {"symbol": held, "target_position_seat_local": 0.10},
                {"symbol": candidate, "target_position_seat_local": 0.20},
            ],
            "rejection_reasons": ["target_position_cap_exceeded"],
        }
    )
    seats["trend"] = trend
    compiled["seats"] = seats
    compiled["status"] = "partial"

    result = _build(compiled=compiled)

    row = next(
        row
        for row in _rows(result["rows"])
        if row["trader"] == "trend" and row["symbol"] == candidate
    )
    assert row["ai_target_position_seat_local"] == 0.30
    assert row["compiled_target_position_seat_local"] == 0.20
    assert row["ai_adopted"] is False
    assert row["not_adopted_reasons"] == ["target_position_cap_exceeded"]
    assert "return" not in result
    assert "profit" not in result


def test_identity_mismatch_fails_closed_without_partial_rows() -> None:
    compiled = _compiler_target()
    compiled["decision_clock"] = {"as_of_date": "2026-08-25"}

    result = _build(compiled=compiled)

    assert result["status"] == "unavailable"
    assert result["rows"] == []
    assert "formal_compiler_as_of_date_mismatch" in result["blockers"]


def test_formal_only_nonheld_symbols_use_technical_raw_zero() -> None:
    request = _compact_request()
    traders = _dict(_dict(request["model_input"])["traders"])
    stable = _dict(traders["stable"])
    eligible_only = "900001.SZ"
    outside_a_universe = "900002.SZ"
    eligible = stable["eligible_symbols"]
    assert isinstance(eligible, list)
    stable["eligible_symbols"] = [*eligible, eligible_only]
    traders["stable"] = stable
    request["model_input"] = {"traders": traders}

    formal = _formal_plan()
    signals = _rows(formal["signals"])
    signals.extend(
        [
            {
                "symbol": eligible_only,
                "owner_trader": "stable",
                "seat_id": "stable",
                "target_position": 0.025,
            },
            {
                "symbol": outside_a_universe,
                "owner_trader": "stable",
                "seat_id": "stable",
                "target_position": 0.025,
            },
        ]
    )
    formal["signals"] = signals

    result = _build(formal=formal, request=request)

    assert result["status"] == "ready"
    rows = {
        str(row["symbol"]): row
        for row in _rows(result["rows"])
        if row["trader"] == "stable"
    }
    for symbol in (eligible_only, outside_a_universe):
        assert rows[symbol]["raw_target_position_seat_local"] == 0.0
        assert rows[symbol]["ai_target_position_seat_local"] == 0.0
        assert rows[symbol]["compiled_target_position_seat_local"] == 0.0


def test_missing_current_holding_raw_row_fails_closed() -> None:
    request = _compact_request()
    traders = _dict(_dict(request["model_input"])["traders"])
    stable = _dict(traders["stable"])
    raw = _rows(stable["policy_raw_target_rows"])
    held, _ = _symbols("stable")
    stable["policy_raw_target_rows"] = [row for row in raw if row["symbol"] != held]
    traders["stable"] = stable
    request["model_input"] = {"traders": traders}

    result = _build(request=request)

    assert result["status"] == "unavailable"
    blockers = [str(item) for item in result["blockers"]]
    assert f"policy_raw_holding_incomplete:stable:{held}" in blockers


def test_research_position_intent_covers_all_target_changes() -> None:
    response = _validated_response()
    decisions = _dict(response["decisions_by_trader"])
    compiled = _compiler_target()
    seats = _dict(compiled["seats"])
    expected = {
        "stable": (0.0, "exit"),
        "trend": (0.30, "increase"),
        "opportunistic": (0.20, "maintain"),
        "explorer": (0.10, "reduce"),
    }
    for trader, (target_position, _) in expected.items():
        held, _ = _symbols(trader)
        decision = _dict(decisions[trader])
        response_targets = _rows(decision["targets"])
        response_targets[0]["target_position_seat_local"] = target_position
        decision["targets"] = response_targets
        decisions[trader] = decision

        seat = _dict(seats[trader])
        compiled_targets = _rows(seat["targets"])
        compiled_targets[0]["target_position_seat_local"] = target_position
        seat["targets"] = compiled_targets
        seats[trader] = seat
        assert compiled_targets[0]["symbol"] == held
    response["decisions_by_trader"] = decisions
    compiled["seats"] = seats

    result = _build(response=response, compiled=compiled)

    rows = {
        (str(row["trader"]), str(row["symbol"])): row
        for row in _rows(result["rows"])
    }
    for trader, (_, intent) in expected.items():
        held, candidate = _symbols(trader)
        assert rows[(trader, held)]["research_position_intent"] == intent
        if trader != "explorer":
            assert rows[(trader, candidate)]["research_position_intent"] == "open"


def test_invalid_raw_current_position_fails_closed() -> None:
    request = _compact_request()
    traders = _dict(_dict(request["model_input"])["traders"])
    stable = _dict(traders["stable"])
    raw = _rows(stable["policy_raw_target_rows"])
    raw[0]["rl_current_position_seat_local"] = "invalid"
    stable["policy_raw_target_rows"] = raw
    traders["stable"] = stable
    request["model_input"] = {"traders": traders}

    result = _build(request=request)

    assert result["status"] == "unavailable"
    assert "policy_raw_current_invalid:stable:0" in result["blockers"]


def test_read_model_imports_no_writer_ledger_registry_or_file_api() -> None:
    module_path = (
        Path(__file__).resolve().parents[3]
        / "zui"
        / "services"
        / "ai_trading_decision_read_model.py"
    )
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    imported = {
        str(node.module or "")
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    imported.update(
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    )

    assert not any("writer" in name for name in imported)
    assert not any("ledger" in name for name in imported)
    assert not any("registry" in name for name in imported)
    assert not any(name.startswith("zservices") for name in imported)
    called_attributes = {
        str(node.attr)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load)
    }
    assert not {"read_text", "write_text", "open"} & called_attributes
