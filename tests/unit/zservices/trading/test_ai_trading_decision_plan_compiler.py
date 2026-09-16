"""
文件路径：tests/unit/zservices/trading/test_ai_trading_decision_plan_compiler.py
文件名：test_ai_trading_decision_plan_compiler.py
文件职责：验证 AI 研究目标编译、逐席 RAW 回退和正式写入口隔离。
"""

from __future__ import annotations

import ast
import json
from collections.abc import Mapping
from pathlib import Path

from jsonschema import Draft202012Validator

from zservices.trading.ai_trading_decision_plan_compiler import (
    compile_ai_trading_decision_target_plan,
)

TRADERS = ("stable", "trend", "opportunistic", "explorer")
FINGERPRINT = "a" * 64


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
            "policy_raw_target_rows": [
                {
                    "symbol": held,
                    "rl_target_position_seat_local": 0.10,
                    "rl_current_position_seat_local": 0.20,
                    "seat_to_account_position_scale": 0.25,
                },
                {
                    "symbol": candidate,
                    "rl_target_position_seat_local": 0.15,
                    "rl_current_position_seat_local": 0.0,
                    "seat_to_account_position_scale": 0.25,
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
        }
    return {
        "schema_version": "ai_trading_decision_compact_request_v3",
        "input_schema_version": "ai_trading_decision_input_v3",
        "track_id": "A",
        "research_only": True,
        "write_performed": False,
        "status": "ready",
        "ai_input_fingerprint": FINGERPRINT,
        "decision_clock": {
            "as_of_date": "2026-08-26",
            "execution_date": "2026-08-27",
        },
        "model_input": {
            "execution_contract": {"execution_semantics": "named_seat_t1_open_paper_venue_v1"},
            "traders": traders,
        },
        "preflight": {"status": "ready", "blockers": []},
        "leakage_guard": {"status": "passed", "forbidden_paths": []},
    }


def _response() -> dict[str, object]:
    decisions: dict[str, object] = {}
    for trader in TRADERS:
        held, candidate = _symbols(trader)
        decisions[trader] = {
            "status": "ready",
            "targets": [
                {
                    "symbol": held,
                    "target_position_seat_local": 0.10,
                    "reason_codes": ["raw_confirm"],
                    "evidence_refs": [
                        f"/model_input/traders/{trader}/policy_raw_target_rows/0"
                    ],
                },
                {
                    "symbol": candidate,
                    "target_position_seat_local": 0.20,
                    "reason_codes": ["selector_support", "raw_override"],
                    "evidence_refs": [
                        f"/model_input/traders/{trader}/selector_topn/0",
                        f"/model_input/traders/{trader}/policy_raw_target_rows/1",
                    ],
                },
            ],
            "abstain_reason": None,
        }
    return {
        "schema_version": "trading_decision_v1",
        "ai_input_fingerprint": FINGERPRINT,
        "status": "ready",
        "external_evidence": [],
        "decisions_by_trader": decisions,
    }


def _current_case() -> tuple[dict[str, object], dict[str, object]]:
    request = _compact_request()
    request["schema_version"] = "ai_trading_decision_compact_request_v4"
    request["input_schema_version"] = "ai_trading_decision_input_v4"
    model_input = _dict(request["model_input"])
    model_input["market"] = {
        "market_breadth": {
            "health_state": "healthy",
            "crosscheck": {"signal": "GREEN"},
        }
    }
    request["model_input"] = model_input

    response = _response()
    response["schema_version"] = "trading_decision_v2"
    decisions = _dict(response["decisions_by_trader"])
    market_ref = "/model_input/market/market_breadth/health_state"
    portfolio_targets: list[dict[str, object]] = []
    for trader in TRADERS:
        decision = _dict(decisions[trader])
        targets = [_dict(row) for row in _list(decision["targets"])]
        for target in targets:
            symbol = str(target["symbol"])
            position = float(target["target_position_seat_local"])
            target["comfortable_buy_price"] = 10.0 if position > 0.0 else None
            target_refs = [str(ref) for ref in _list(target["evidence_refs"])]
            portfolio_targets.append(
                {
                    "symbol": symbol,
                    "target_position_account": 0.10 if position > 0.0 else 0.0,
                    "comfortable_buy_price": 10.0 if position > 0.0 else None,
                    "source_traders": [trader] if position > 0.0 else [],
                    "reason_codes": list(_list(target["reason_codes"])),
                    "evidence_refs": [*target_refs, market_ref],
                    "supporting_evidence_refs": [target_refs[0], market_ref],
                    "opposing_evidence_refs": [],
                    "opposing_evidence_status": "no_dominant_opposition",
                    "opposing_evidence_assessment": "No dominant frozen opposition.",
                    "invalidation_condition": "The cited stock signal no longer holds.",
                    "invalidation_evidence_refs": [target_refs[0]],
                    "cash_comparison_status": "beats_cash",
                    "cash_comparison": "Expected opportunity is better than retaining cash.",
                    "cash_comparison_evidence_refs": [
                        f"/model_input/traders/{trader}/account",
                        market_ref,
                    ],
                }
            )
        decision["targets"] = targets
        decisions[trader] = decision
    response["decisions_by_trader"] = decisions
    response["portfolio_targets"] = portfolio_targets
    return request, response


def _portfolio_rows(response: Mapping[str, object]) -> list[dict[str, object]]:
    return [_dict(row) for row in _list(response["portfolio_targets"])]


def _add_discovery(
    request: dict[str, object],
    response: dict[str, object],
    *,
    trader: str,
    symbols: list[str],
    include_reason: bool = True,
) -> None:
    model_input = _dict(request["model_input"])
    traders = _dict(model_input["traders"])
    trader_input = _dict(traders[trader])
    discovery_rows = [
        {
            "symbol": symbol,
            "rank": 21 + index,
            "score": 0.7 - index * 0.01,
            "factors": {
                "avg_amount_60d": 1_000_000.0,
                "float_mv_billion": 100.0,
                "return_20d": 0.03,
                "volatility_20d": 0.02,
            },
        }
        for index, symbol in enumerate(symbols)
    ]
    trader_input["discovery_candidates"] = discovery_rows
    eligible = _list(trader_input["eligible_symbols"])
    trader_input["eligible_symbols"] = [*eligible, *symbols]
    traders[trader] = trader_input
    model_input["traders"] = traders
    request["model_input"] = model_input

    decisions = _dict(response["decisions_by_trader"])
    decision = _dict(decisions[trader])
    targets = [_dict(row) for row in _list(decision["targets"])]
    for index, symbol in enumerate(symbols):
        targets.append(
            {
                "symbol": symbol,
                "target_position_seat_local": 0.1,
                "reason_codes": (
                    ["ai_discovery"]
                    if include_reason
                    else ["selector_support"]
                ),
                "evidence_refs": [
                    f"/model_input/traders/{trader}/discovery_candidates/{index}"
                ],
            }
        )
    decision["targets"] = targets
    decisions[trader] = decision
    response["decisions_by_trader"] = decisions


def _compile(
    request: Mapping[str, object],
    response: Mapping[str, object],
) -> dict[str, object]:
    return compile_ai_trading_decision_target_plan(
        compact_request=request,
        response=response,
        max_position_seat_local=0.40,
        gross_exposure_seat_local=0.80,
    )


def test_compiler_accepts_four_complete_ai_seats_without_writing() -> None:
    result = _compile(_compact_request(), _response())

    assert result["status"] == "ready"
    assert result["write_performed"] is False
    seats = _dict(result["seats"])
    assert set(seats) == set(TRADERS)
    assert all(_dict(seats[trader])["decision_source"] == "ai_trading_decision" for trader in TRADERS)
    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 4
    assert diagnostics["orders_generated"] is False
    assert diagnostics["account_write_performed"] is False


def test_compiler_preserves_optional_comfortable_buy_price_for_display_only() -> None:
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[1]["comfortable_buy_price"] = 12.34
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(_compact_request(), response)
    stable_targets = _dict(_dict(result["seats"])["stable"])["targets"]
    candidate = next(
        _dict(row) for row in _list(stable_targets) if _dict(row)["symbol"] == "000002.SZ"
    )
    assert candidate["comfortable_buy_price"] == 12.34
    portfolio_candidate = next(
        _dict(row)
        for row in _list(result["portfolio_targets"])
        if _dict(row)["symbol"] == "000002.SZ"
    )
    assert portfolio_candidate["comfortable_buy_price"] == 12.34


def test_compiler_merges_same_symbol_holding_and_raw_rows() -> None:
    request, response = _current_case()
    decisions = _dict(response["decisions_by_trader"])
    trend = _dict(decisions["trend"])
    targets = [_dict(row) for row in _list(trend["targets"])]
    # The same held symbol is also a positive RAW symbol.  A provider may
    # serialize both source occurrences even though the business decision is
    # one symbol-keyed target.  Equal targets are safely merged by the
    # compiler and retain both evidence references.
    targets.append(
        {
            "symbol": "000003.SZ",
            "target_position_seat_local": 0.10,
            "reason_codes": ["holding_risk"],
            "evidence_refs": [
                "/model_input/traders/trend/account/positions/0"
            ],
            "comfortable_buy_price": None,
        }
    )
    trend["targets"] = targets
    decisions["trend"] = trend
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    assert result["status"] == "ready"
    compiled_trend = _dict(_dict(result["seats"])["trend"])
    assert compiled_trend["status"] == "accepted"
    held_rows = [
        _dict(row)
        for row in _list(compiled_trend["targets"])
        if _dict(row)["symbol"] == "000003.SZ"
    ]
    assert len(held_rows) == 1
    assert set(_list(held_rows[0]["reason_codes"])) == {
        "raw_confirm",
        "holding_risk",
    }
    assert set(_list(held_rows[0]["evidence_refs"])) == {
        "/model_input/traders/trend/policy_raw_target_rows/0",
        "/model_input/traders/trend/account/positions/0",
    }


def test_compiler_rejects_conflicting_same_symbol_rows() -> None:
    request, response = _current_case()
    decisions = _dict(response["decisions_by_trader"])
    trend = _dict(decisions["trend"])
    targets = [_dict(row) for row in _list(trend["targets"])]
    targets.append(
        {
            "symbol": "000003.SZ",
            "target_position_seat_local": 0.20,
            "reason_codes": ["raw_confirm"],
            "evidence_refs": [
                "/model_input/traders/trend/policy_raw_target_rows/0"
            ],
            "comfortable_buy_price": None,
        }
    )
    trend["targets"] = targets
    decisions["trend"] = trend
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    compiled_trend = _dict(_dict(result["seats"])["trend"])
    assert compiled_trend["status"] == "fallback"
    assert "target[2]:symbol_target_conflict" in _list(
        compiled_trend["rejection_reasons"]
    )


def test_unified_portfolio_does_not_sum_same_symbol_across_seats() -> None:
    request = _compact_request()
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    model_input = _dict(request["model_input"])
    traders_input = _dict(model_input["traders"])
    for trader in TRADERS:
        trader_input = _dict(traders_input[trader])
        trader_input["eligible_symbols"] = [
            *_list(trader_input["eligible_symbols"]),
            "600000.SH",
        ]
        raw_rows = [
            _dict(row) for row in _list(trader_input["policy_raw_target_rows"])
        ]
        raw_rows[0]["symbol"] = "600000.SH"
        trader_input["policy_raw_target_rows"] = raw_rows
        account_rows = [_dict(row) for row in _list(_dict(trader_input["account"])["positions"])]
        account_rows[0]["symbol"] = "600000.SH"
        account = _dict(trader_input["account"])
        account["positions"] = account_rows
        trader_input["account"] = account
        traders_input[trader] = trader_input
        decision = _dict(decisions[trader])
        targets = [_dict(row) for row in _list(decision["targets"])]
        targets[0]["symbol"] = "600000.SH"
        targets[0]["target_position_seat_local"] = 0.20
        decision["targets"] = targets
        decisions[trader] = decision
    model_input["traders"] = traders_input
    request["model_input"] = model_input
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)
    rows = [
        _dict(row)
        for row in _list(result["portfolio_targets"])
        if _dict(row)["symbol"] == "600000.SH"
    ]

    assert len(rows) == 1
    # Five positive symbols are compressed to the 0.80 account cap; the
    # shared symbol remains one row (0.16), never four summed seat targets.
    assert abs(float(rows[0]["target_position_account"]) - 0.16) < 1e-9
    assert set(_list(rows[0]["source_traders"])) == set(TRADERS)


def test_unified_portfolio_applies_account_gross_exposure_cap() -> None:
    result = _compile(_compact_request(), _response())
    rows = [_dict(row) for row in _list(result["portfolio_targets"])]
    positive_total = sum(
        float(row["target_position_account"])
        for row in rows
        if float(row["target_position_account"]) > 0.0
    )

    assert positive_total <= 0.80 + 1e-9
    assert all(0.0 <= float(row["target_position_account"]) <= 0.40 for row in rows)


def test_compiler_accepts_bounded_discovery_and_marks_candidate_source() -> None:
    request = _compact_request()
    response = _response()
    _add_discovery(
        request,
        response,
        trader="stable",
        symbols=["300001.SZ"],
    )

    result = _compile(request, response)

    stable = _dict(_dict(result["seats"])["stable"])
    target = next(
        _dict(row)
        for row in _list(stable["targets"])
        if _dict(row)["symbol"] == "300001.SZ"
    )
    assert stable["status"] == "accepted"
    assert target["candidate_source"] == "ai_discovery"


def test_discovery_reason_is_required_but_multiple_discoveries_are_allowed() -> None:
    request = _compact_request()
    response = _response()
    _add_discovery(
        request,
        response,
        trader="stable",
        symbols=["300001.SZ"],
        include_reason=False,
    )
    _add_discovery(
        request,
        response,
        trader="trend",
        symbols=["300002.SZ", "300003.SZ"],
    )

    result = _compile(request, response)

    seats = _dict(result["seats"])
    stable = _dict(seats["stable"])
    trend = _dict(seats["trend"])
    assert stable["decision_source"] == "policy_raw_fallback"
    assert "ai_discovery_reason_missing:300001.SZ" in _list(
        stable["rejection_reasons"]
    )
    assert trend["decision_source"] == "ai_trading_decision"
    assert not _list(trend["rejection_reasons"])
    assert all(
        _dict(row)["candidate_source"] == "policy_raw_fallback"
        for row in _list(stable["targets"])
    )
    assert _dict(seats["explorer"])["status"] == "accepted"


def test_ready_seat_must_explicitly_decide_every_positive_raw_target() -> None:
    request = _compact_request()
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    stable["targets"] = [_list(stable["targets"])[0]]
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    compiled = _dict(_dict(result["seats"])["stable"])
    assert compiled["decision_source"] == "policy_raw_fallback"
    assert "positive_policy_raw_target_missing:000002.SZ" in _list(
        compiled["rejection_reasons"]
    )


def test_positive_raw_symbol_is_rejected_when_eligible_list_omits_it() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    held, candidate = _symbols("stable")
    stable["account"] = {"cash": 30000.0, "positions": []}
    stable["eligible_symbols"] = [candidate]
    traders["stable"] = stable
    model_input["traders"] = traders
    request["model_input"] = model_input

    result = _compile(request, _response())

    compiled = _dict(_dict(result["seats"])["stable"])
    assert compiled["status"] == "fallback"
    assert f"target_universe_violation:{held}" in _list(compiled["rejection_reasons"])
    assert held not in _list(stable["eligible_symbols"])


def test_zero_raw_slot_promoted_by_ai_keeps_policy_raw_source() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    raw_only_symbol = "300003.SZ"
    raw_rows = [_dict(row) for row in _list(stable["policy_raw_target_rows"])]
    raw_rows.append(
        {
            "symbol": raw_only_symbol,
            "rl_target_position_seat_local": 0.0,
            "rl_current_position_seat_local": 0.0,
            "seat_to_account_position_scale": 0.25,
        }
    )
    stable["policy_raw_target_rows"] = raw_rows
    stable["eligible_symbols"] = [*_list(stable["eligible_symbols"]), raw_only_symbol]
    traders["stable"] = stable
    model_input["traders"] = traders
    request["model_input"] = model_input

    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable_response = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable_response["targets"])]
    targets.append(
        {
            "symbol": raw_only_symbol,
            "target_position_seat_local": 0.10,
            "reason_codes": ["raw_override"],
            "evidence_refs": [
                "/model_input/traders/stable/policy_raw_target_rows/2"
            ],
        }
    )
    stable_response["targets"] = targets
    decisions["stable"] = stable_response
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    stable_result = _dict(_dict(result["seats"])["stable"])
    target = next(
        _dict(row)
        for row in _list(stable_result["targets"])
        if _dict(row)["symbol"] == raw_only_symbol
    )
    assert stable_result["status"] == "accepted"
    assert target["candidate_source"] == "policy_raw"


def test_invalid_ai_seat_falls_back_to_unconstrained_raw_source_signals() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    raw_rows = [_dict(row) for row in _list(stable["policy_raw_target_rows"])]
    raw_rows.extend(
        [
            {
                "symbol": "300001.SZ",
                "rl_target_position_seat_local": 0.40,
                "rl_current_position_seat_local": 0.0,
                "seat_to_account_position_scale": 0.25,
            },
            {
                "symbol": "300002.SZ",
                "rl_target_position_seat_local": 0.40,
                "rl_current_position_seat_local": 0.0,
                "seat_to_account_position_scale": 0.25,
            },
        ]
    )
    stable["policy_raw_target_rows"] = raw_rows
    traders["stable"] = stable
    model_input["traders"] = traders
    request["model_input"] = model_input

    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable_response = _dict(decisions["stable"])
    stable_response["status"] = "unavailable"
    stable_response["targets"] = []
    stable_response["abstain_reason"] = "insufficient evidence"
    decisions["stable"] = stable_response
    response["decisions_by_trader"] = decisions
    response["status"] = "partial"

    result = _compile(request, response)

    compiled = _dict(_dict(result["seats"])["stable"])
    assert compiled["status"] == "fallback"
    assert compiled["decision_source"] == "policy_raw_fallback"
    assert len(_list(compiled["targets"])) == 4
    portfolio = [_dict(row) for row in _list(result["portfolio_targets"])]
    assert sum(float(row["target_position_account"]) for row in portfolio) <= 0.80


def test_multiple_seats_can_accept_discovery_targets_when_risk_limits_hold() -> None:
    request = _compact_request()
    response = _response()
    for index, trader in enumerate(TRADERS[:3]):
        _add_discovery(
            request,
            response,
            trader=trader,
            symbols=[f"30{index + 1:04d}.SZ"],
        )

    result = _compile(request, response)

    seats = _dict(result["seats"])
    for trader in TRADERS[:3]:
        seat = _dict(seats[trader])
        assert seat["decision_source"] == "ai_trading_decision"
        assert not _list(seat["rejection_reasons"])
    assert _dict(seats["explorer"])["decision_source"] == "ai_trading_decision"


def test_reason_code_requires_matching_evidence_category() -> None:
    request = _compact_request()
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[0]["reason_codes"] = ["holding_risk", "market_regime"]
    targets[0]["evidence_refs"] = [
        "/model_input/traders/stable/account/positions/0"
    ]
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    stable_result = _dict(_dict(result["seats"])["stable"])
    assert stable_result["decision_source"] == "policy_raw_fallback"
    assert "target[0]:reason_evidence_mismatch:market_regime" in _list(
        stable_result["rejection_reasons"]
    )


def test_partial_seat_falls_back_to_same_request_policy_raw() -> None:
    request = _compact_request()
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    explorer = _dict(decisions["explorer"])
    explorer["status"] = "unavailable"
    explorer["targets"] = []
    explorer["abstain_reason"] = "material evidence gap"
    decisions["explorer"] = explorer
    response["decisions_by_trader"] = decisions
    response["status"] = "partial"

    result = _compile(request, response)

    assert result["status"] == "partial"
    explorer_plan = _dict(_dict(result["seats"])["explorer"])
    assert explorer_plan["status"] == "fallback"
    assert explorer_plan["decision_source"] == "policy_raw_fallback"
    fallback_targets = [_dict(row) for row in _list(explorer_plan["targets"])]
    expected = _dict(_dict(_dict(request["model_input"])["traders"])["explorer"])
    expected_raw = [_dict(row) for row in _list(expected["policy_raw_target_rows"])]
    assert [row["target_position_seat_local"] for row in fallback_targets] == [
        row["rl_target_position_seat_local"] for row in expected_raw
    ]


def test_schema_invalid_response_falls_all_seats_back_to_raw() -> None:
    result = _compile(_compact_request(), {})

    assert result["status"] == "partial"
    seats = _dict(result["seats"])
    assert all(_dict(seats[trader])["status"] == "fallback" for trader in TRADERS)
    assert _dict(result["diagnostics"])["raw_fallback_seat_count"] == 4


def test_out_of_universe_target_falls_only_that_seat_back() -> None:
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[1]["symbol"] = "999999.SZ"
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(_compact_request(), response)

    seats = _dict(result["seats"])
    assert _dict(seats["stable"])["decision_source"] == "policy_raw_fallback"
    assert _dict(seats["trend"])["decision_source"] == "ai_trading_decision"


def test_missing_current_holding_and_bad_evidence_ref_trigger_fallback() -> None:
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    stable["targets"] = targets[1:]
    decisions["stable"] = stable
    trend = _dict(decisions["trend"])
    trend_targets = [_dict(row) for row in _list(trend["targets"])]
    trend_targets[0]["evidence_refs"] = ["/model_input/not-present"]
    trend["targets"] = trend_targets
    decisions["trend"] = trend
    response["decisions_by_trader"] = decisions

    result = _compile(_compact_request(), response)

    seats = _dict(result["seats"])
    assert _dict(seats["stable"])["status"] == "fallback"
    assert _dict(seats["trend"])["status"] == "fallback"
    assert _dict(seats["opportunistic"])["status"] == "accepted"


def test_frozen_evidence_reference_is_allowed() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    model_input["evidence"] = {
        "symbols": {"000001.SZ": {"stock_behavior": {"return_5d": 0.03}}}
    }
    request["model_input"] = model_input
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[0]["reason_codes"] = ["price_behavior"]
    targets[0]["evidence_refs"] = [
        "/model_input/evidence/symbols/000001.SZ/stock_behavior/return_5d"
    ]
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    stable_plan = _dict(_dict(result["seats"])["stable"])
    assert stable_plan["status"] == "accepted"
    assert stable_plan["decision_source"] == "ai_trading_decision"


def test_child_pointer_cannot_borrow_another_symbol_raw_row() -> None:
    request = _compact_request()
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[0]["evidence_refs"] = [
        "/model_input/traders/stable/policy_raw_target_rows/1/rl_target_position_seat_local"
    ]
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    stable_plan = _dict(_dict(result["seats"])['stable'])
    assert stable_plan["status"] == "fallback"


def test_child_pointer_of_symbol_scoped_external_evidence_is_specific() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    rows[0]["supporting_evidence_refs"] = ["/external_evidence/0/fact"]
    evidence = _list(response["external_evidence"])
    evidence.append({
        "category": "company",
        "symbols": [_symbols("stable")[0]],
        "fact": "symbol-specific fact",
        "source_url": "https://example.com/fact",
        "evidence_time": "2026-01-05T01:00:00+00:00",
        "source_grade": "A",
    })
    response["external_evidence"] = evidence
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    diagnostics = _dict(result["diagnostics"])
    assert "portfolio_target[0]:symbol_specific_supporting_evidence_missing" not in _list(
        diagnostics["response_errors"]
    )


def test_cap_violation_falls_seat_back_without_clipping_ai_target() -> None:
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[1]["target_position_seat_local"] = 0.50
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(_compact_request(), response)

    stable_plan = _dict(_dict(result["seats"])["stable"])
    assert stable_plan["status"] == "fallback"
    assert any(
        str(reason).startswith("target_position_cap_exceeded")
        for reason in _list(stable_plan["rejection_reasons"])
    )


def test_stale_response_fingerprint_is_never_accepted() -> None:
    response = _response()
    response["ai_input_fingerprint"] = "b" * 64

    result = _compile(_compact_request(), response)

    assert _dict(result["diagnostics"])["accepted_ai_seat_count"] == 0
    assert _dict(result["diagnostics"])["raw_fallback_seat_count"] == 4


def test_top_level_status_must_match_four_seat_statuses() -> None:
    response = _response()
    response["status"] = "unavailable"

    result = _compile(_compact_request(), response)

    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 0
    assert diagnostics["raw_fallback_seat_count"] == 4
    assert "response_status_seat_status_mismatch" in _list(diagnostics["response_errors"])


def test_empty_or_cross_seat_evidence_falls_only_affected_seats_back() -> None:
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    stable_targets = [_dict(row) for row in _list(stable["targets"])]
    stable_targets[0]["evidence_refs"] = []
    stable["targets"] = stable_targets
    decisions["stable"] = stable
    trend = _dict(decisions["trend"])
    trend_targets = [_dict(row) for row in _list(trend["targets"])]
    trend_targets[0]["evidence_refs"] = [
        "/model_input/traders/stable/policy_raw_target_rows/0"
    ]
    trend["targets"] = trend_targets
    decisions["trend"] = trend
    response["decisions_by_trader"] = decisions

    result = _compile(_compact_request(), response)

    seats = _dict(result["seats"])
    assert _dict(seats["stable"])["decision_source"] == "policy_raw_fallback"
    assert _dict(seats["trend"])["decision_source"] == "policy_raw_fallback"
    assert _dict(seats["opportunistic"])["decision_source"] == "ai_trading_decision"
    assert _dict(seats["explorer"])["decision_source"] == "ai_trading_decision"


def test_compiler_accepts_cutoff_safe_external_evidence_for_matching_symbol() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    model_input["decision_context"] = {
        "decision_cutoff": "2026-08-26T19:50:56+08:00"
    }
    request["model_input"] = model_input
    response = _response()
    stable_symbol = _symbols("stable")[0]
    response["external_evidence"] = [
        {
            "category": "announcement",
            "source_url": "https://example.com/announcement/1",
            "source_tier": "official",
            "evidence_time": "2026-08-26T18:00:00+08:00",
            "fact": "The issuer published a decision-relevant filing.",
            "symbols": [stable_symbol],
        }
    ]
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    targets = [_dict(row) for row in _list(stable["targets"])]
    targets[0]["reason_codes"] = ["event_evidence"]
    targets[0]["evidence_refs"] = ["/external_evidence/0"]
    stable["targets"] = targets
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions

    result = _compile(request, response)

    stable_result = _dict(_dict(result["seats"])["stable"])
    assert stable_result["decision_source"] == "ai_trading_decision"


def test_compiler_rejects_external_evidence_later_than_decision_cutoff() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    model_input["decision_context"] = {
        "decision_cutoff": "2026-08-26T19:50:56+08:00"
    }
    request["model_input"] = model_input
    response = _response()
    response["external_evidence"] = [
        {
            "category": "market",
            "source_url": "https://example.com/market/1",
            "source_tier": "authoritative_media",
            "evidence_time": "2026-08-26T20:00:00+08:00",
            "fact": "This fact arrived after the decision cutoff.",
            "symbols": [],
        }
    ]

    result = _compile(request, response)

    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 0
    assert "external_evidence[0]:evidence_time_invalid" in _list(
        diagnostics["response_errors"]
    )


def test_compiler_rejects_retrieval_failure_packaged_as_external_evidence() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    model_input["decision_context"] = {
        "decision_cutoff": "2026-08-26T19:50:56+08:00"
    }
    request["model_input"] = model_input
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
        }
    ]

    result = _compile(request, response)

    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 0
    assert "external_evidence[0]:fact_describes_retrieval_gap" in _list(
        diagnostics["response_errors"]
    )


def test_compiler_keeps_legitimate_company_failure_fact() -> None:
    request = _compact_request()
    model_input = _dict(request["model_input"])
    model_input["decision_context"] = {
        "decision_cutoff": "2026-08-26T19:50:56+08:00"
    }
    request["model_input"] = model_input
    response = _response()
    stable_symbol = _symbols("stable")[0]
    response["external_evidence"] = [
        {
            "category": "announcement",
            "source_url": "https://example.com/announcement/2",
            "source_tier": "primary",
            "evidence_time": "2026-08-26T18:00:00+08:00",
            "fact": "The company reported that its prior product trial failed its primary endpoint.",
            "symbols": [stable_symbol],
        }
    ]

    result = _compile(request, response)

    diagnostics = _dict(result["diagnostics"])
    assert "external_evidence[0]:fact_describes_retrieval_gap" not in _list(
        diagnostics["response_errors"]
    )


def test_invalid_raw_fallback_makes_only_affected_seat_unavailable() -> None:
    request = _compact_request()
    traders = _dict(_dict(request["model_input"])["traders"])
    stable_input = _dict(traders["stable"])
    stable_input["policy_raw_target_rows"] = []
    traders["stable"] = stable_input
    model_input = _dict(request["model_input"])
    model_input["traders"] = traders
    request["model_input"] = model_input
    response = _response()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    stable["status"] = "unavailable"
    stable["targets"] = []
    stable["abstain_reason"] = "no decision"
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions
    response["status"] = "partial"

    result = _compile(request, response)

    assert _dict(_dict(result["seats"])["stable"])["status"] == "unavailable"
    assert _dict(result["diagnostics"])["unavailable_seat_count"] == 1


def test_v2_accepts_explicit_account_portfolio_without_compiler_scaling() -> None:
    request, response = _current_case()
    expected = _portfolio_rows(response)

    result = _compile(request, response)

    assert result["status"] == "ready"
    assert result["portfolio_target_merge_policy"] == "ai_account_portfolio_v2"
    assert _list(result["portfolio_targets"]) == expected
    assert _dict(result["diagnostics"])["accepted_ai_seat_count"] == 4


def test_v2_fixture_satisfies_the_strict_output_schema() -> None:
    _, response = _current_case()
    schema_path = (
        Path(__file__).resolve().parents[4]
        / "config"
        / "schemas"
        / "trading_decision_v2.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    assert list(Draft202012Validator(schema).iter_errors(response)) == []


def test_v2_overweight_ai_portfolio_is_rejected_instead_of_scaled() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    for row in rows:
        row["target_position_account"] = 0.20
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert result["status"] == "partial"
    assert result["portfolio_target_merge_policy"] == "max_by_symbol_fallback_v1"
    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 0
    assert "portfolio_gross_exposure_exceeded" in _list(
        diagnostics["response_errors"]
    )
    assert _list(result["portfolio_targets"]) != rows


def test_v2_source_traders_must_exactly_match_positive_seat_proposals() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    rows[0]["source_traders"] = ["stable", "trend"]
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    diagnostics = _dict(result["diagnostics"])
    assert "portfolio_target[0]:source_traders_do_not_match_positive_seats" in _list(
        diagnostics["response_errors"]
    )
    assert diagnostics["accepted_ai_seat_count"] == 0


def test_v2_raw_and_selector_refs_are_one_supporting_evidence_family() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    rows[1]["supporting_evidence_refs"] = [
        "/model_input/traders/stable/selector_topn/0",
        "/model_input/traders/stable/policy_raw_target_rows/1",
    ]
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert "portfolio_target[1]:independent_supporting_evidence_missing" in _list(
        _dict(result["diagnostics"])["response_errors"]
    )


def test_v2_market_and_account_refs_do_not_replace_symbol_specific_support() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    rows[0]["supporting_evidence_refs"] = [
        "/model_input/market/market_breadth/health_state",
        "/model_input/traders/stable/account",
    ]
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert "portfolio_target[0]:symbol_specific_supporting_evidence_missing" in _list(
        _dict(result["diagnostics"])["response_errors"]
    )


def test_v2_positive_target_must_beat_cash() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    rows[0]["cash_comparison_status"] = "uncertain"
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert "portfolio_target[0]:cash_comparison_not_better" in _list(
        _dict(result["diagnostics"])["response_errors"]
    )


def test_v2_cash_comparison_may_reference_an_alternative_candidate() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    target_row = rows[0]
    alternative_row = rows[1]
    alternative_ref = str(_list(alternative_row["supporting_evidence_refs"])[0])
    target_row["cash_comparison_evidence_refs"] = [
        *_list(target_row["cash_comparison_evidence_refs"]),
        alternative_ref,
    ]
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert result["status"] == "ready"
    response_errors = _list(_dict(result["diagnostics"])["response_errors"])
    assert "portfolio_target[0]:cash_evidence_refs_invalid" not in response_errors


def test_v2_exposure_increase_cash_comparison_requires_account_evidence() -> None:
    request, response = _current_case()
    rows = _portfolio_rows(response)
    target_row = rows[0]
    target_row["cash_comparison_evidence_refs"] = [
        "/model_input/market/market_breadth/health_state",
    ]
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert "portfolio_target[0]:cash_comparison_evidence_insufficient" in _list(
        _dict(result["diagnostics"])["response_errors"]
    )


def test_v2_positive_holding_reduction_does_not_require_buy_evidence() -> None:
    request, response = _current_case()
    held_symbol = _symbols("stable")[0]
    model_input = _dict(request["model_input"])
    traders = _dict(model_input["traders"])
    stable_input = _dict(traders["stable"])
    account = _dict(stable_input["account"])
    account["cash"] = 80_000.0
    positions = [_dict(row) for row in _list(account["positions"])]
    positions[0]["market_value"] = 20_000.0
    account["positions"] = positions
    stable_input["account"] = account
    traders["stable"] = stable_input
    model_input["traders"] = traders
    request["model_input"] = model_input

    rows = _portfolio_rows(response)
    held_row = next(row for row in rows if row["symbol"] == held_symbol)
    held_row["target_position_account"] = 0.10
    held_row["comfortable_buy_price"] = None
    held_row["supporting_evidence_refs"] = []
    held_row["opposing_evidence_refs"] = []
    held_row["opposing_evidence_status"] = "not_applicable"
    held_row["opposing_evidence_assessment"] = None
    held_row["invalidation_condition"] = None
    held_row["invalidation_evidence_refs"] = []
    held_row["cash_comparison_status"] = "not_applicable"
    held_row["cash_comparison"] = None
    held_row["cash_comparison_evidence_refs"] = []
    response["portfolio_targets"] = rows

    schema_path = (
        Path(__file__).resolve().parents[4]
        / "config"
        / "schemas"
        / "trading_decision_v2.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert list(Draft202012Validator(schema).iter_errors(response)) == []

    result = _compile(request, response)

    assert result["status"] == "ready"
    assert result["portfolio_target_merge_policy"] == "ai_account_portfolio_v2"


def test_v2_portfolio_must_cover_current_a_account_holding() -> None:
    request, response = _current_case()
    omitted_symbol = _symbols("stable")[0]
    response["portfolio_targets"] = [
        row for row in _portfolio_rows(response) if row["symbol"] != omitted_symbol
    ]

    result = _compile(request, response)

    assert f"current_holding_missing_from_portfolio:{omitted_symbol}" in _list(
        _dict(result["diagnostics"])["response_errors"]
    )


def test_v2_adverse_market_must_be_recorded_as_opposing_evidence() -> None:
    request, response = _current_case()
    model_input = _dict(request["model_input"])
    market = _dict(model_input["market"])
    breadth = _dict(market["market_breadth"])
    breadth["health_state"] = "deteriorating"
    market["market_breadth"] = breadth
    model_input["market"] = market
    request["model_input"] = model_input

    result = _compile(request, response)

    assert "portfolio_target[0]:adverse_market_opposition_missing" in _list(
        _dict(result["diagnostics"])["response_errors"]
    )


def test_v2_any_nonready_seat_blocks_the_entire_ai_portfolio() -> None:
    request, response = _current_case()
    decisions = _dict(response["decisions_by_trader"])
    stable = _dict(decisions["stable"])
    stable["status"] = "unavailable"
    stable["targets"] = []
    stable["abstain_reason"] = "insufficient evidence"
    decisions["stable"] = stable
    response["decisions_by_trader"] = decisions
    response["status"] = "partial"

    result = _compile(request, response)

    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 0
    assert diagnostics["raw_fallback_seat_count"] == 4
    assert result["portfolio_target_merge_policy"] == "max_by_symbol_fallback_v1"


def test_v2_can_explicitly_reject_a_positive_seat_proposal_to_zero() -> None:
    request, response = _current_case()
    candidate = _symbols("stable")[1]
    rows = _portfolio_rows(response)
    candidate_row = next(row for row in rows if row["symbol"] == candidate)
    candidate_row["target_position_account"] = 0.0
    candidate_row["comfortable_buy_price"] = None
    response["portfolio_targets"] = rows

    result = _compile(request, response)

    assert result["status"] == "ready"
    compiled_row = next(
        _dict(row)
        for row in _list(result["portfolio_targets"])
        if _dict(row)["symbol"] == candidate
    )
    assert compiled_row["target_position_account"] == 0.0
    assert compiled_row["source_traders"] == ["stable"]


def test_v2_missing_portfolio_never_silently_uses_legacy_merge() -> None:
    request, response = _current_case()
    del response["portfolio_targets"]

    result = _compile(request, response)

    assert result["status"] == "partial"
    assert result["portfolio_target_merge_policy"] == "max_by_symbol_fallback_v1"
    diagnostics = _dict(result["diagnostics"])
    assert diagnostics["accepted_ai_seat_count"] == 0
    assert "response_top_level_schema_invalid" in _list(diagnostics["response_errors"])


def test_compiler_imports_no_formal_writer_ledger_or_registry_module() -> None:
    module_path = (
        Path(__file__).resolve().parents[4]
        / "zservices"
        / "trading"
        / "ai_trading_decision_plan_compiler.py"
    )
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    imported_modules = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules.update(
        str(node.module or "")
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    )

    assert not any(name.startswith("zservices.accounting") for name in imported_modules)
    assert "zservices.trading.formal_daily_execution_service" not in imported_modules
    assert not any("registry" in name for name in imported_modules)
