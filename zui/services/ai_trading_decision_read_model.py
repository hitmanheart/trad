"""
文件路径：zui/services/ai_trading_decision_read_model.py
文件名：ai_trading_decision_read_model.py
文件职责：构建 A 轨 AI 业务决策四源同日技术差异读模型，不读写任何运行态文件。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_TECHNICAL_DIFFERENCE_SCHEMA_VERSION = "ai_trading_decision_technical_difference_v1"

_TRADERS = tuple(str(value) for value in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_EPSILON = 1e-12


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _mapping_rows(value: object) -> JsonRows | None:
    if not isinstance(value, list):
        return None
    rows: JsonRows = []
    for item in value:
        if not isinstance(item, Mapping):
            return None
        rows.append(dict(item))
    return rows


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            return None
        result.append(item)
    return result


def _same_position(left: float | None, right: float | None) -> bool | None:
    if left is None or right is None:
        return None
    return abs(left - right) <= _EPSILON


def _difference(left: float | None, right: float | None) -> bool | None:
    same = _same_position(left, right)
    return None if same is None else not same


def _research_position_intent(
    *,
    current_position: float | None,
    target_position: float | None,
) -> str | None:
    if current_position is None or target_position is None:
        return None
    if current_position <= _EPSILON and target_position > _EPSILON:
        return "open"
    if current_position > _EPSILON and target_position <= _EPSILON:
        return "exit"
    if target_position > current_position + _EPSILON:
        return "increase"
    if target_position < current_position - _EPSILON:
        return "reduce"
    return "maintain"


def _unavailable_result(
    *,
    blockers: Sequence[str],
    as_of_date: str = "",
    ai_input_fingerprint: str = "",
    account_portfolio_status: str = "legacy_unavailable",
    account_portfolio_blockers: Sequence[str] = (),
    account_portfolio_rows: Sequence[Mapping[str, object]] = (),
) -> JsonDict:
    return {
        "schema_version": AI_TECHNICAL_DIFFERENCE_SCHEMA_VERSION,
        "status": "unavailable",
        "research_only": True,
        "write_performed": False,
        "performance_evidence": False,
        "as_of_date": as_of_date,
        "ai_input_fingerprint": ai_input_fingerprint,
        "blockers": sorted(set(str(item) for item in blockers)),
        "account_portfolio_status": account_portfolio_status,
        "account_portfolio_blockers": sorted(
            set(str(item) for item in account_portfolio_blockers)
        ),
        "account_portfolio_rows": [dict(item) for item in account_portfolio_rows],
        "seat_summaries": [],
        "rows": [],
    }


def _identity_blockers(
    *,
    formal_plan: Mapping[str, object],
    compact_request: Mapping[str, object],
    validated_ai_response: Mapping[str, object],
    compiler_target: Mapping[str, object],
) -> tuple[list[str], str, str]:
    blockers: list[str] = []
    metadata = _dict_or_empty(formal_plan.get("plan_metadata"))
    formal_date = str(metadata.get("as_of_date") or "").strip()
    if not formal_date:
        blockers.append("formal_plan_as_of_date_missing")
    if str(metadata.get("plan_type") or "") != "official":
        blockers.append("formal_plan_type_not_official")

    if str(compact_request.get("status") or "") != "ready":
        blockers.append("compact_request_not_ready")
    if compact_request.get("research_only") is not True:
        blockers.append("compact_request_not_research_only")
    request_clock = _dict_or_empty(compact_request.get("decision_clock"))
    request_date = str(request_clock.get("as_of_date") or "").strip()
    if request_date != formal_date:
        blockers.append("formal_request_as_of_date_mismatch")

    fingerprint = str(compact_request.get("ai_input_fingerprint") or "")
    if not _SHA256_PATTERN.fullmatch(fingerprint):
        blockers.append("compact_request_fingerprint_invalid")
    if str(validated_ai_response.get("ai_input_fingerprint") or "") != fingerprint:
        blockers.append("validated_response_fingerprint_mismatch")
    if str(compiler_target.get("ai_input_fingerprint") or "") != fingerprint:
        blockers.append("compiler_target_fingerprint_mismatch")
    request_schema = str(compact_request.get("schema_version") or "")
    response_schema = str(validated_ai_response.get("schema_version") or "")
    if (request_schema, response_schema) not in {
        ("ai_trading_decision_compact_request_v3", "trading_decision_v1"),
        ("ai_trading_decision_compact_request_v4", "trading_decision_v2"),
    }:
        blockers.append("validated_response_schema_invalid")
    if str(compiler_target.get("schema_version") or "") != "ai_research_target_plan_v1":
        blockers.append("compiler_target_schema_invalid")
    if compiler_target.get("research_only") is not True:
        blockers.append("compiler_target_not_research_only")
    if str(compiler_target.get("track_id") or "") != "A":
        blockers.append("compiler_target_track_invalid")
    compiler_clock = _dict_or_empty(compiler_target.get("decision_clock"))
    compiler_date = str(compiler_clock.get("as_of_date") or "").strip()
    if compiler_date != formal_date:
        blockers.append("formal_compiler_as_of_date_mismatch")
    return blockers, formal_date, fingerprint


def _parse_formal_targets(
    formal_plan: Mapping[str, object],
) -> tuple[dict[str, dict[str, float]], list[str]]:
    blockers: list[str] = []
    targets: dict[str, dict[str, float]] = {trader: {} for trader in _TRADERS}
    rows = _mapping_rows(formal_plan.get("signals"))
    if rows is None:
        return targets, ["formal_signals_invalid"]
    for index, row in enumerate(rows):
        owner = str(row.get("owner_trader") or "").strip()
        seat_id = str(row.get("seat_id") or "").strip()
        trader = owner or seat_id
        symbol = str(row.get("symbol") or "").strip()
        position = _finite_number(row.get("target_position"))
        if trader not in targets:
            blockers.append(f"formal_signal_trader_invalid:{index}")
            continue
        if owner and seat_id and owner != seat_id:
            blockers.append(f"formal_signal_owner_seat_mismatch:{index}")
            continue
        if not symbol or position is None or position < 0.0:
            blockers.append(f"formal_signal_target_invalid:{index}")
            continue
        if symbol in targets[trader]:
            blockers.append(f"formal_signal_duplicate:{trader}:{symbol}")
            continue
        targets[trader][symbol] = position
    return targets, blockers


def _parse_raw_inputs(
    compact_request: Mapping[str, object],
) -> tuple[
    dict[str, dict[str, float]],
    dict[str, dict[str, float]],
    dict[str, float | None],
    dict[str, set[str]],
    dict[str, set[str]],
    dict[str, set[str]],
    dict[str, set[str]],
    list[str],
]:
    blockers: list[str] = []
    raw_targets: dict[str, dict[str, float]] = {trader: {} for trader in _TRADERS}
    raw_current_positions: dict[str, dict[str, float]] = {
        trader: {} for trader in _TRADERS
    }
    scales: dict[str, float | None] = {}
    held_symbols: dict[str, set[str]] = {trader: set() for trader in _TRADERS}
    eligible_symbols: dict[str, set[str]] = {trader: set() for trader in _TRADERS}
    discovery_symbols: dict[str, set[str]] = {trader: set() for trader in _TRADERS}
    selector_symbols: dict[str, set[str]] = {trader: set() for trader in _TRADERS}
    model_input = _dict_or_empty(compact_request.get("model_input"))
    unified_account_contract = (
        str(compact_request.get("schema_version") or "")
        == "ai_trading_decision_compact_request_v4"
    )
    traders = _dict_or_empty(model_input.get("traders"))
    if set(traders) != set(_TRADERS):
        return (
            raw_targets,
            raw_current_positions,
            scales,
            held_symbols,
            eligible_symbols,
            discovery_symbols,
            selector_symbols,
            ["raw_trader_coverage_invalid"],
        )

    for trader in _TRADERS:
        trader_input = _dict_or_empty(traders.get(trader))
        raw_rows = _mapping_rows(trader_input.get("policy_raw_target_rows"))
        if not raw_rows:
            blockers.append(f"policy_raw_rows_missing:{trader}")
            continue
        observed_scales: list[float] = []
        for index, row in enumerate(raw_rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("rl_target_position_seat_local"))
            if not symbol or position is None or not 0.0 <= position <= 1.0:
                blockers.append(f"policy_raw_target_invalid:{trader}:{index}")
                continue
            if unified_account_contract:
                if symbol in raw_targets[trader]:
                    blockers.append(f"policy_raw_symbol_duplicate:{trader}:{symbol}")
                    continue
                raw_targets[trader][symbol] = position
                continue
            current_position = _finite_number(
                row.get("rl_current_position_seat_local")
            )
            scale = _finite_number(row.get("seat_to_account_position_scale"))
            if current_position is None or not 0.0 <= current_position <= 1.0:
                blockers.append(f"policy_raw_current_invalid:{trader}:{index}")
                continue
            if scale is None or not 0.0 < scale <= 1.0:
                blockers.append(f"policy_raw_scale_invalid:{trader}:{index}")
                continue
            if symbol in raw_targets[trader]:
                blockers.append(f"policy_raw_symbol_duplicate:{trader}:{symbol}")
                continue
            raw_targets[trader][symbol] = position
            raw_current_positions[trader][symbol] = current_position
            observed_scales.append(scale)
        if unified_account_contract:
            scales[trader] = None
        elif not observed_scales:
            continue
        else:
            first_scale = observed_scales[0]
            if any(
                abs(value - first_scale) > _EPSILON
                for value in observed_scales[1:]
            ):
                blockers.append(f"policy_raw_scale_inconsistent:{trader}")
            else:
                scales[trader] = first_scale

        account = _dict_or_empty(trader_input.get("account"))
        positions = _mapping_rows(account.get("positions"))
        if positions is None:
            blockers.append(f"account_positions_invalid:{trader}")
        else:
            held_symbols[trader] = {
                str(row.get("symbol") or "").strip()
                for row in positions
                if str(row.get("symbol") or "").strip()
            }
        eligible_value = trader_input.get("eligible_symbols")
        if not isinstance(eligible_value, list) or any(
            not isinstance(item, str) or not item.strip() for item in eligible_value
        ):
            blockers.append(f"eligible_symbols_invalid:{trader}")
        else:
            eligible_symbols[trader] = {str(item).strip() for item in eligible_value}
        discovery_rows = _mapping_rows(trader_input.get("discovery_candidates"))
        if discovery_rows is not None:
            discovery_symbols[trader] = {
                str(row.get("symbol") or "").strip()
                for row in discovery_rows
                if str(row.get("symbol") or "").strip()
            }
        selector_rows = _mapping_rows(trader_input.get("selector_topn"))
        if selector_rows is not None:
            selector_symbols[trader] = {
                str(row.get("symbol") or "").strip()
                for row in selector_rows
                if str(row.get("symbol") or "").strip()
            }
    return (
        raw_targets,
        raw_current_positions,
        scales,
        held_symbols,
        eligible_symbols,
        discovery_symbols,
        selector_symbols,
        blockers,
    )


def _parse_ai_targets(
    validated_ai_response: Mapping[str, object],
) -> tuple[dict[str, dict[str, JsonDict]], dict[str, str], list[str]]:
    blockers: list[str] = []
    targets: dict[str, dict[str, JsonDict]] = {trader: {} for trader in _TRADERS}
    statuses: dict[str, str] = {}
    decisions = _dict_or_empty(validated_ai_response.get("decisions_by_trader"))
    if set(decisions) != set(_TRADERS):
        return targets, statuses, ["validated_response_trader_coverage_invalid"]
    for trader in _TRADERS:
        decision = _dict_or_empty(decisions.get(trader))
        statuses[trader] = str(decision.get("status") or "")
        rows = _mapping_rows(decision.get("targets"))
        if rows is None:
            blockers.append(f"validated_response_targets_invalid:{trader}")
            continue
        for index, row in enumerate(rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("target_position_seat_local"))
            reason_codes = _string_list(row.get("reason_codes"))
            evidence_refs = _string_list(row.get("evidence_refs"))
            if (
                not symbol
                or position is None
                or not 0.0 <= position <= 1.0
                or reason_codes is None
                or evidence_refs is None
            ):
                blockers.append(f"validated_response_target_invalid:{trader}:{index}")
                continue
            if symbol in targets[trader]:
                blockers.append(f"validated_response_symbol_duplicate:{trader}:{symbol}")
                continue
            targets[trader][symbol] = {
                "position": position,
                "reason_codes": reason_codes,
                "evidence_refs": evidence_refs,
            }
    return targets, statuses, blockers


def _parse_account_portfolio(
    *,
    validated_ai_response: Mapping[str, object],
    compiler_target: Mapping[str, object],
) -> tuple[str, JsonRows, list[str]]:
    """Read the AI-owned account portfolio while preserving legacy histories."""
    response_value = validated_ai_response.get("portfolio_targets")
    compiled_value = compiler_target.get("portfolio_targets")
    if response_value is None and compiled_value is None:
        return "legacy_unavailable", [], []
    response_rows = _mapping_rows(response_value)
    compiled_rows = _mapping_rows(compiled_value)
    if response_rows is None or compiled_rows is None:
        return "invalid", [], ["account_portfolio_rows_invalid"]

    proposals: dict[str, dict[str, float]] = {}
    decisions = _dict_or_empty(validated_ai_response.get("decisions_by_trader"))
    for trader in _TRADERS:
        seat = _dict_or_empty(decisions.get(trader))
        seat_rows = _mapping_rows(seat.get("targets")) or []
        for index, row in enumerate(seat_rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("target_position_seat_local"))
            if not symbol or position is None or not 0.0 <= position <= 1.0:
                return (
                    "invalid",
                    [],
                    [f"account_portfolio_seat_proposal_invalid:{trader}:{index}"],
                )
            proposals.setdefault(symbol, {})[trader] = position

    response_by_symbol: dict[str, JsonDict] = {}
    compiled_by_symbol: dict[str, JsonDict] = {}
    errors: list[str] = []
    for label, rows, destination in (
        ("response", response_rows, response_by_symbol),
        ("compiled", compiled_rows, compiled_by_symbol),
    ):
        for index, row in enumerate(rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("target_position_account"))
            source_traders = _string_list(row.get("source_traders"))
            if (
                not symbol
                or position is None
                or not 0.0 <= position <= 1.0
                or source_traders is None
                or any(item not in _TRADERS for item in source_traders)
                or symbol in destination
            ):
                errors.append(f"account_portfolio_{label}_row_invalid:{index}")
                continue
            destination[symbol] = row
    if errors:
        return "invalid", [], errors
    if set(response_by_symbol) != set(compiled_by_symbol):
        return "invalid", [], ["account_portfolio_symbol_coverage_mismatch"]

    result: JsonRows = []
    for symbol in sorted(compiled_by_symbol):
        proposed = response_by_symbol[symbol]
        compiled = compiled_by_symbol[symbol]
        proposed_position = _finite_number(proposed.get("target_position_account"))
        compiled_position = _finite_number(compiled.get("target_position_account"))
        sources = list(_string_list(compiled.get("source_traders")) or [])
        proposed_sources = list(_string_list(proposed.get("source_traders")) or [])
        proposal_rows: JsonRows = []
        for trader, position in sorted(proposals.get(symbol, {}).items()):
            if position > _EPSILON:
                adoption_status = "adopted" if trader in sources else "not_adopted"
            elif (compiled_position or 0.0) <= _EPSILON:
                adoption_status = "zero_confirmed"
            else:
                adoption_status = "overridden_by_portfolio"
            proposal_rows.append(
                {
                    "trader": trader,
                    "target_position_seat_local": position,
                    "adoption_status": adoption_status,
                }
            )
        audit_source = proposed
        result.append(
            {
                "symbol": symbol,
                "ai_target_position_account": proposed_position,
                "compiled_target_position_account": compiled_position,
                "ai_portfolio_adopted": _same_position(
                    proposed_position, compiled_position
                )
                is True
                and set(sources) == set(proposed_sources),
                "source_traders": sources,
                "seat_proposals": proposal_rows,
                "comfortable_buy_price": _finite_number(
                    audit_source.get("comfortable_buy_price")
                ),
                "reason_codes": list(
                    _string_list(audit_source.get("reason_codes")) or []
                ),
                "evidence_refs": list(
                    _string_list(audit_source.get("evidence_refs")) or []
                ),
                "supporting_evidence_refs": list(
                    _string_list(audit_source.get("supporting_evidence_refs")) or []
                ),
                "opposing_evidence_refs": list(
                    _string_list(audit_source.get("opposing_evidence_refs")) or []
                ),
                "opposing_evidence_status": str(
                    audit_source.get("opposing_evidence_status") or ""
                )
                or None,
                "opposing_evidence_assessment": str(
                    audit_source.get("opposing_evidence_assessment") or ""
                )
                or None,
                "invalidation_condition": str(
                    audit_source.get("invalidation_condition") or ""
                )
                or None,
                "invalidation_evidence_refs": list(
                    _string_list(audit_source.get("invalidation_evidence_refs")) or []
                ),
                "cash_comparison_status": str(
                    audit_source.get("cash_comparison_status") or ""
                )
                or None,
                "cash_comparison": str(audit_source.get("cash_comparison") or "")
                or None,
                "cash_comparison_evidence_refs": list(
                    _string_list(
                        audit_source.get("cash_comparison_evidence_refs")
                    )
                    or []
                ),
            }
        )
    return "ready", result, []


def _parse_compiler_targets(
    compiler_target: Mapping[str, object],
) -> tuple[
    dict[str, dict[str, float]],
    dict[str, JsonDict],
    list[str],
]:
    blockers: list[str] = []
    targets: dict[str, dict[str, float]] = {trader: {} for trader in _TRADERS}
    seat_metadata: dict[str, JsonDict] = {}
    seats = _dict_or_empty(compiler_target.get("seats"))
    if set(seats) != set(_TRADERS):
        return targets, seat_metadata, ["compiler_target_trader_coverage_invalid"]
    for trader in _TRADERS:
        seat = _dict_or_empty(seats.get(trader))
        reasons = _string_list(seat.get("rejection_reasons"))
        if reasons is None:
            blockers.append(f"compiler_rejection_reasons_invalid:{trader}")
            reasons = []
        seat_metadata[trader] = {
            "status": str(seat.get("status") or ""),
            "decision_source": str(seat.get("decision_source") or ""),
            "rejection_reasons": reasons,
        }
        rows = _mapping_rows(seat.get("targets"))
        if rows is None:
            blockers.append(f"compiler_targets_invalid:{trader}")
            continue
        for index, row in enumerate(rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("target_position_seat_local"))
            if not symbol or position is None or not 0.0 <= position <= 1.0:
                blockers.append(f"compiler_target_invalid:{trader}:{index}")
                continue
            if symbol in targets[trader]:
                blockers.append(f"compiler_symbol_duplicate:{trader}:{symbol}")
                continue
            targets[trader][symbol] = position
    return targets, seat_metadata, blockers


def _implicit_zero(
    *,
    symbol: str,
    explicit: Mapping[str, float],
    held_symbols: set[str],
    unavailable: bool = False,
) -> float | None:
    if symbol in explicit:
        return explicit[symbol]
    if unavailable or symbol in held_symbols:
        return None
    return 0.0


def build_ai_trading_decision_technical_difference_view_model(
    *,
    formal_plan: Mapping[str, object],
    compact_request: Mapping[str, object],
    validated_ai_response: Mapping[str, object],
    compiler_target: Mapping[str, object],
) -> JsonDict:
    """Return a no-write same-day technical comparison; never evaluate performance."""
    (
        account_portfolio_status,
        account_portfolio_rows,
        account_portfolio_errors,
    ) = _parse_account_portfolio(
        validated_ai_response=validated_ai_response,
        compiler_target=compiler_target,
    )
    identity_errors, as_of_date, fingerprint = _identity_blockers(
        formal_plan=formal_plan,
        compact_request=compact_request,
        validated_ai_response=validated_ai_response,
        compiler_target=compiler_target,
    )
    formal_targets, formal_errors = _parse_formal_targets(formal_plan)
    (
        raw_targets,
        raw_current_positions,
        scales,
        held,
        eligible,
        discovery,
        selector,
        raw_errors,
    ) = _parse_raw_inputs(compact_request)
    ai_targets, ai_statuses, ai_errors = _parse_ai_targets(validated_ai_response)
    compiled_targets, compiler_seats, compiler_errors = _parse_compiler_targets(compiler_target)
    blockers = [
        *identity_errors,
        *formal_errors,
        *raw_errors,
        *ai_errors,
        *compiler_errors,
    ]
    unified_account_contract = (
        str(compact_request.get("schema_version") or "")
        == "ai_trading_decision_compact_request_v4"
    )

    for trader in _TRADERS:
        missing_held_raw = sorted(held[trader] - set(raw_targets[trader]))
        if missing_held_raw and not unified_account_contract:
            blockers.append(
                f"policy_raw_holding_incomplete:{trader}:{','.join(missing_held_raw)}"
            )
        out_of_universe = sorted(
            (set(ai_targets[trader]) | set(compiled_targets[trader])) - eligible[trader]
        )
        if out_of_universe:
            blockers.append(f"research_target_universe_invalid:{trader}:{','.join(out_of_universe)}")
        if trader not in scales and not unified_account_contract:
            blockers.append(f"policy_raw_scale_missing:{trader}")

    if blockers:
        return _unavailable_result(
            blockers=blockers,
            as_of_date=as_of_date,
            ai_input_fingerprint=fingerprint,
            account_portfolio_status=account_portfolio_status,
            account_portfolio_blockers=account_portfolio_errors,
            account_portfolio_rows=account_portfolio_rows,
        )

    rows: JsonRows = []
    seat_summaries: JsonRows = []
    for trader in _TRADERS:
        scale = scales.get(trader)
        compiler_seat = compiler_seats[trader]
        decision_source = str(compiler_seat.get("decision_source") or "")
        rejection_reasons = list(
            _string_list(compiler_seat.get("rejection_reasons")) or []
        )
        symbols = sorted(
            set(raw_targets[trader])
            | set(formal_targets[trader])
            | set(ai_targets[trader])
            | set(compiled_targets[trader])
        )
        changed_ai_count = 0
        not_adopted_count = 0
        for symbol in symbols:
            formal_account = _implicit_zero(
                symbol=symbol,
                explicit=formal_targets[trader],
                held_symbols=held[trader],
            )
            formal_seat_local = (
                formal_account / scale
                if formal_account is not None and scale is not None
                else None
            )
            raw_position = raw_targets[trader].get(symbol, 0.0)
            raw_current_position = raw_current_positions[trader].get(symbol)
            if not unified_account_contract and raw_current_position is None:
                raw_current_position = 0.0
            ai_row = ai_targets[trader].get(symbol)
            ai_explicit = ai_row is not None
            ai_position = (
                _finite_number(ai_row.get("position"))
                if ai_row is not None
                else None if symbol in held[trader] else 0.0
            )
            compiled_position = _implicit_zero(
                symbol=symbol,
                explicit=compiled_targets[trader],
                held_symbols=held[trader],
                unavailable=str(compiler_seat.get("status") or "") == "unavailable",
            )
            ai_differs_from_raw = _difference(ai_position, raw_position)
            if ai_differs_from_raw is True:
                changed_ai_count += 1
            ai_adopted = (
                decision_source == "ai_trading_decision"
                and _same_position(ai_position, compiled_position) is True
            )
            not_adopted_reasons: list[str] = []
            if not ai_adopted:
                not_adopted_reasons = list(rejection_reasons)
                if not not_adopted_reasons:
                    not_adopted_reasons.append("compiled_target_differs_from_ai_target")
                not_adopted_count += 1
            rows.append(
                {
                    "trader": trader,
                    "symbol": symbol,
                    "candidate_source": (
                        "ai_discovery"
                        if symbol in discovery[trader]
                        else "selector_or_holding"
                        if symbol in selector[trader] or symbol in held[trader]
                        else "policy_raw"
                        if symbol in raw_targets[trader]
                        else "eligible_other"
                    ),
                    "seat_to_account_position_scale": scale,
                    "formal_target_position_account": formal_account,
                    "formal_target_position_seat_local": formal_seat_local,
                    "raw_target_position_seat_local": raw_position,
                    "raw_current_position_seat_local": raw_current_position,
                    "ai_target_explicit": ai_explicit,
                    "ai_target_position_seat_local": ai_position,
                    "compiled_target_position_seat_local": compiled_position,
                    "research_position_intent": _research_position_intent(
                        current_position=raw_current_position,
                        target_position=compiled_position,
                    ),
                    "formal_differs_from_raw": _difference(formal_seat_local, raw_position),
                    "ai_differs_from_raw": ai_differs_from_raw,
                    "compiled_differs_from_ai": _difference(compiled_position, ai_position),
                    "compiler_decision_source": decision_source,
                    "ai_adopted": ai_adopted,
                    "ai_reason_codes": (
                        list(_string_list(ai_row.get("reason_codes")) or [])
                        if ai_row is not None
                        else []
                    ),
                    "ai_evidence_refs": (
                        list(_string_list(ai_row.get("evidence_refs")) or [])
                        if ai_row is not None
                        else []
                    ),
                    "not_adopted_reasons": not_adopted_reasons,
                }
            )
        seat_summaries.append(
            {
                "trader": trader,
                "ai_response_status": ai_statuses.get(trader, ""),
                "compiler_status": str(compiler_seat.get("status") or ""),
                "compiler_decision_source": decision_source,
                "compiler_rejection_reasons": rejection_reasons,
                "row_count": len(symbols),
                "ai_changed_raw_count": changed_ai_count,
                "ai_not_adopted_row_count": not_adopted_count,
            }
        )

    return {
        "schema_version": AI_TECHNICAL_DIFFERENCE_SCHEMA_VERSION,
        "status": "ready",
        "research_only": True,
        "write_performed": False,
        "performance_evidence": False,
        "as_of_date": as_of_date,
        "ai_input_fingerprint": fingerprint,
        "blockers": [],
        "account_portfolio_status": account_portfolio_status,
        "account_portfolio_blockers": account_portfolio_errors,
        "account_portfolio_rows": account_portfolio_rows,
        "seat_summaries": seat_summaries,
        "rows": rows,
    }


__all__ = [
    "AI_TECHNICAL_DIFFERENCE_SCHEMA_VERSION",
    "build_ai_trading_decision_technical_difference_view_model",
]
