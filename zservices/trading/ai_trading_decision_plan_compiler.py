"""
文件路径：zservices/trading/ai_trading_decision_plan_compiler.py
文件名：ai_trading_decision_plan_compiler.py
文件职责：
- 将可信 AI compact request 与不可信 trading_decision_v1 响应编译为内存研究目标计划。
- 校验四席、输入指纹、候选范围、当前持仓覆盖和席位内暴露边界。
- 对拒答或非法席位回退到同一 A 轨 request 的完整 policy RAW，不写订单或账户状态。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_DECISION_SCHEMA_VERSION = "trading_decision_v1"
AI_RESEARCH_TARGET_PLAN_SCHEMA_VERSION = "ai_research_target_plan_v1"
AI_DECISION_STATUSES = frozenset({"ready", "partial", "unavailable"})
AI_DECISION_REASON_CODES = frozenset(
    {
        "selector_support",
        "selector_coverage_limit",
        "raw_confirm",
        "raw_override",
        "holding_risk",
        "cash_constraint",
        "market_regime",
        "sector_state",
        "price_behavior",
        "event_evidence",
        "evidence_conflict",
        "evidence_gap",
    }
)
AI_TRACK_ID = "A"

_TRADERS = tuple(str(value) for value in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_SYMBOL_PATTERN = re.compile(r"^[0-9]{6}\.(SH|SZ|BJ)$")
_TOP_LEVEL_KEYS = frozenset(
    {"schema_version", "ai_input_fingerprint", "status", "decisions_by_trader"}
)
_SEAT_KEYS = frozenset({"status", "targets", "abstain_reason"})
_TARGET_KEYS = frozenset(
    {"symbol", "target_position_seat_local", "reason_codes", "evidence_refs"}
)
_SHARED_EVIDENCE_ROOTS = (
    "/model_input/decision_context",
    "/model_input/market",
    "/model_input/execution_contract",
    "/model_input/evidence_gaps",
)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _finite_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list):
        return None
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item:
            return None
        result.append(item)
    return result


def _decode_json_pointer_token(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def _json_pointer_exists(root: object, pointer: str) -> bool:
    if not pointer.startswith("/model_input"):
        return False
    current = root
    for raw_token in pointer.split("/")[1:]:
        token = _decode_json_pointer_token(raw_token)
        if isinstance(current, Mapping):
            if token not in current:
                return False
            current = current[token]
            continue
        if isinstance(current, list):
            if not token.isdigit():
                return False
            index = int(token)
            if index >= len(current):
                return False
            current = current[index]
            continue
        return False
    return True


def _evidence_ref_allowed_for_trader(*, trader: str, reference: str) -> bool:
    seat_root = f"/model_input/traders/{trader}"
    allowed_roots = (*_SHARED_EVIDENCE_ROOTS, seat_root)
    return any(reference == root or reference.startswith(f"{root}/") for root in allowed_roots)


def _response_envelope_errors(
    *,
    response: Mapping[str, object],
    expected_fingerprint: str,
) -> list[str]:
    errors: list[str] = []
    if set(response) != _TOP_LEVEL_KEYS:
        errors.append("response_top_level_schema_invalid")
    if str(response.get("schema_version") or "") != AI_DECISION_SCHEMA_VERSION:
        errors.append("response_schema_version_invalid")
    fingerprint = str(response.get("ai_input_fingerprint") or "")
    if not _SHA256_PATTERN.fullmatch(fingerprint):
        errors.append("response_ai_input_fingerprint_invalid")
    elif fingerprint != expected_fingerprint:
        errors.append("response_ai_input_fingerprint_mismatch")
    response_status = str(response.get("status") or "")
    if response_status not in AI_DECISION_STATUSES:
        errors.append("response_status_invalid")
    decisions = _dict_or_empty(response.get("decisions_by_trader"))
    if set(decisions) != set(_TRADERS):
        errors.append("response_trader_coverage_invalid")
    else:
        seat_statuses = [
            str(_dict_or_empty(decisions.get(trader)).get("status") or "")
            for trader in _TRADERS
        ]
        if all(status in AI_DECISION_STATUSES for status in seat_statuses):
            expected_status = "partial"
            if all(status == "ready" for status in seat_statuses):
                expected_status = "ready"
            elif all(status == "unavailable" for status in seat_statuses):
                expected_status = "unavailable"
            if response_status != expected_status:
                errors.append("response_status_seat_status_mismatch")
    return errors


def _parse_ai_seat_targets(
    *,
    trader: str,
    seat_response: Mapping[str, object],
    compact_request: Mapping[str, object],
) -> tuple[JsonRows, list[str], str]:
    errors: list[str] = []
    if set(seat_response) != _SEAT_KEYS:
        errors.append("seat_schema_invalid")
    seat_status = str(seat_response.get("status") or "")
    if seat_status not in AI_DECISION_STATUSES:
        errors.append("seat_status_invalid")
    abstain_raw = seat_response.get("abstain_reason")
    abstain_reason = abstain_raw if isinstance(abstain_raw, str) else ""
    if seat_status == "ready" and abstain_raw is not None:
        errors.append("ready_seat_abstain_reason_must_be_null")
    if seat_status != "ready" and not abstain_reason:
        errors.append("nonready_seat_abstain_reason_missing")
    if len(abstain_reason) > 240:
        errors.append("seat_abstain_reason_too_long")
    targets_value = seat_response.get("targets")
    if not isinstance(targets_value, list):
        return [], [*errors, "seat_targets_invalid"], seat_status
    if len(targets_value) > 80:
        errors.append("seat_targets_too_many")

    targets: JsonRows = []
    symbols: set[str] = set()
    for index, raw_target in enumerate(targets_value):
        target = _dict_or_empty(raw_target)
        prefix = f"target[{index}]"
        if not target or set(target) != _TARGET_KEYS:
            errors.append(f"{prefix}:schema_invalid")
            continue
        symbol = str(target.get("symbol") or "").strip()
        position = _finite_float(target.get("target_position_seat_local"))
        reason_codes = _string_list(target.get("reason_codes"))
        evidence_refs = _string_list(target.get("evidence_refs"))
        if not _SYMBOL_PATTERN.fullmatch(symbol):
            errors.append(f"{prefix}:symbol_invalid")
        elif symbol in symbols:
            errors.append(f"{prefix}:symbol_duplicate")
        else:
            symbols.add(symbol)
        if position is None or not 0.0 <= position <= 1.0:
            errors.append(f"{prefix}:target_position_seat_local_invalid")
        if (
            not reason_codes
            or len(reason_codes) > 6
            or len(reason_codes) != len(set(reason_codes))
            or any(code not in AI_DECISION_REASON_CODES for code in reason_codes)
        ):
            errors.append(f"{prefix}:reason_codes_invalid")
        if (
            not evidence_refs
            or len(evidence_refs) > 8
            or len(evidence_refs) != len(set(evidence_refs))
            or any(
                len(reference) > 256
                or not _evidence_ref_allowed_for_trader(
                    trader=trader,
                    reference=reference,
                )
                or not _json_pointer_exists(compact_request, reference)
                for reference in evidence_refs
            )
        ):
            errors.append(f"{prefix}:evidence_refs_invalid")
        if (
            symbol
            and position is not None
            and reason_codes is not None
            and evidence_refs is not None
        ):
            targets.append(
                {
                    "symbol": symbol,
                    "target_position_seat_local": float(position),
                    "reason_codes": list(reason_codes),
                    "evidence_refs": list(evidence_refs),
                    "source": "ai_trading_decision",
                }
            )
    return targets, errors, seat_status


def _request_trader_input(
    *,
    compact_request: Mapping[str, object],
    trader: str,
) -> JsonDict:
    model_input = _dict_or_empty(compact_request.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    return _dict_or_empty(traders.get(trader))


def _held_symbols(trader_input: Mapping[str, object]) -> set[str]:
    account = _dict_or_empty(trader_input.get("account"))
    positions = account.get("positions")
    if not isinstance(positions, list):
        return set()
    return {
        str(_dict_or_empty(row).get("symbol") or "").strip()
        for row in positions
        if str(_dict_or_empty(row).get("symbol") or "").strip()
    }


def _target_constraint_errors(
    *,
    trader_input: Mapping[str, object],
    targets: Sequence[Mapping[str, object]],
    max_position_seat_local: float,
    gross_exposure_seat_local: float,
) -> list[str]:
    errors: list[str] = []
    eligible_value = trader_input.get("eligible_symbols")
    eligible = {
        str(symbol).strip()
        for symbol in eligible_value
        if str(symbol).strip()
    } if isinstance(eligible_value, list) else set()
    target_symbols = {str(row.get("symbol") or "").strip() for row in targets}
    out_of_universe = sorted(target_symbols - eligible)
    missing_holdings = sorted(_held_symbols(trader_input) - target_symbols)
    if out_of_universe:
        errors.append(f"target_universe_violation:{','.join(out_of_universe)}")
    if missing_holdings:
        errors.append(f"current_holding_target_missing:{','.join(missing_holdings)}")
    gross = 0.0
    for row in targets:
        position = _finite_float(row.get("target_position_seat_local"))
        if position is None:
            errors.append("target_position_seat_local_invalid")
            continue
        gross += position
        if position > max_position_seat_local + 1e-12:
            errors.append(f"target_position_cap_exceeded:{row.get('symbol')}")
    if gross > gross_exposure_seat_local + 1e-12:
        errors.append("seat_gross_exposure_exceeded")
    return errors


def _raw_fallback_targets(
    *,
    trader: str,
    trader_input: Mapping[str, object],
    max_position_seat_local: float,
    gross_exposure_seat_local: float,
) -> tuple[JsonRows, list[str]]:
    rows_value = trader_input.get("policy_raw_target_rows")
    rows = rows_value if isinstance(rows_value, list) else []
    targets: JsonRows = []
    errors: list[str] = []
    seen: set[str] = set()
    for index, raw_row in enumerate(rows):
        row = _dict_or_empty(raw_row)
        symbol = str(row.get("symbol") or "").strip()
        position = _finite_float(row.get("rl_target_position_seat_local"))
        if not symbol or symbol in seen:
            errors.append(f"raw_fallback_symbol_invalid:{index}")
            continue
        seen.add(symbol)
        if position is None or not 0.0 <= position <= 1.0:
            errors.append(f"raw_fallback_target_invalid:{symbol}")
            continue
        targets.append(
            {
                "symbol": symbol,
                "target_position_seat_local": float(position),
                "source": "policy_raw_fallback",
                "evidence_refs": [
                    f"/model_input/traders/{trader}/policy_raw_target_rows/{index}"
                ],
            }
        )
    if not targets:
        errors.append("raw_fallback_targets_missing")
    errors.extend(
        _target_constraint_errors(
            trader_input=trader_input,
            targets=targets,
            max_position_seat_local=max_position_seat_local,
            gross_exposure_seat_local=gross_exposure_seat_local,
        )
    )
    return targets, errors


def _invalid_request_plan(*, errors: list[str]) -> JsonDict:
    return {
        "schema_version": AI_RESEARCH_TARGET_PLAN_SCHEMA_VERSION,
        "track_id": AI_TRACK_ID,
        "research_only": True,
        "write_performed": False,
        "status": "unavailable",
        "ai_input_fingerprint": "",
        "decision_clock": {},
        "execution_contract": {},
        "seats": {
            trader: {
                "status": "unavailable",
                "decision_source": "none",
                "targets": [],
                "rejection_reasons": list(errors),
            }
            for trader in _TRADERS
        },
        "diagnostics": {
            "request_errors": sorted(set(errors)),
            "response_errors": [],
            "accepted_ai_seat_count": 0,
            "raw_fallback_seat_count": 0,
            "unavailable_seat_count": len(_TRADERS),
        },
    }


def _request_errors(compact_request: Mapping[str, object]) -> list[str]:
    errors: list[str] = []
    if str(compact_request.get("status") or "") != "ready":
        errors.append("compact_request_not_ready")
    if str(compact_request.get("track_id") or "") != AI_TRACK_ID:
        errors.append("compact_request_track_invalid")
    fingerprint = str(compact_request.get("ai_input_fingerprint") or "")
    if not _SHA256_PATTERN.fullmatch(fingerprint):
        errors.append("compact_request_fingerprint_invalid")
    preflight = _dict_or_empty(compact_request.get("preflight"))
    if str(preflight.get("status") or "") != "ready":
        errors.append("compact_request_preflight_not_ready")
    leakage_guard = _dict_or_empty(compact_request.get("leakage_guard"))
    if str(leakage_guard.get("status") or "") != "passed":
        errors.append("compact_request_leakage_guard_not_passed")
    model_input = _dict_or_empty(compact_request.get("model_input"))
    if not _dict_or_empty(model_input.get("execution_contract")):
        errors.append("compact_request_execution_contract_missing")
    traders = _dict_or_empty(model_input.get("traders"))
    if set(traders) != set(_TRADERS):
        errors.append("compact_request_trader_coverage_invalid")
    return errors


def compile_ai_trading_decision_target_plan(
    *,
    compact_request: Mapping[str, object],
    response: Mapping[str, object],
    max_position_seat_local: float,
    gross_exposure_seat_local: float,
) -> JsonDict:
    """Compile a no-write A-track target plan and fail each bad seat back to its own RAW."""
    max_position = _finite_float(max_position_seat_local)
    gross_exposure = _finite_float(gross_exposure_seat_local)
    if max_position is None or not 0.0 < max_position <= 1.0:
        raise ValueError("max_position_seat_local_invalid")
    if gross_exposure is None or not 0.0 < gross_exposure <= 1.0:
        raise ValueError("gross_exposure_seat_local_invalid")

    request_errors = _request_errors(compact_request)
    if request_errors:
        return _invalid_request_plan(errors=request_errors)

    expected_fingerprint = str(compact_request.get("ai_input_fingerprint") or "")
    response_errors = _response_envelope_errors(
        response=response,
        expected_fingerprint=expected_fingerprint,
    )
    decisions = _dict_or_empty(response.get("decisions_by_trader"))
    compiled_seats: JsonDict = {}
    accepted_ai = 0
    fallback_count = 0
    unavailable_count = 0

    for trader in _TRADERS:
        trader_input = _request_trader_input(
            compact_request=compact_request,
            trader=trader,
        )
        seat_errors = list(response_errors)
        ai_targets: JsonRows = []
        seat_status = "unavailable"
        if not response_errors:
            seat_response = _dict_or_empty(decisions.get(trader))
            ai_targets, parse_errors, seat_status = _parse_ai_seat_targets(
                trader=trader,
                seat_response=seat_response,
                compact_request=compact_request,
            )
            seat_errors.extend(parse_errors)
            if seat_status != "ready":
                seat_errors.append(f"ai_seat_status_{seat_status or 'invalid'}")
            else:
                seat_errors.extend(
                    _target_constraint_errors(
                        trader_input=trader_input,
                        targets=ai_targets,
                        max_position_seat_local=max_position,
                        gross_exposure_seat_local=gross_exposure,
                    )
                )

        if not seat_errors:
            compiled_seats[trader] = {
                "status": "accepted",
                "decision_source": "ai_trading_decision",
                "targets": ai_targets,
                "rejection_reasons": [],
            }
            accepted_ai += 1
            continue

        fallback_targets, fallback_errors = _raw_fallback_targets(
            trader=trader,
            trader_input=trader_input,
            max_position_seat_local=max_position,
            gross_exposure_seat_local=gross_exposure,
        )
        if not fallback_errors:
            compiled_seats[trader] = {
                "status": "fallback",
                "decision_source": "policy_raw_fallback",
                "targets": fallback_targets,
                "rejection_reasons": sorted(set(seat_errors)),
            }
            fallback_count += 1
            continue
        compiled_seats[trader] = {
            "status": "unavailable",
            "decision_source": "none",
            "targets": [],
            "rejection_reasons": sorted(set([*seat_errors, *fallback_errors])),
        }
        unavailable_count += 1

    overall_status = "ready"
    if fallback_count or unavailable_count:
        overall_status = "partial" if unavailable_count < len(_TRADERS) else "unavailable"
    model_input = _dict_or_empty(compact_request.get("model_input"))
    return {
        "schema_version": AI_RESEARCH_TARGET_PLAN_SCHEMA_VERSION,
        "track_id": AI_TRACK_ID,
        "research_only": True,
        "write_performed": False,
        "status": overall_status,
        "ai_input_fingerprint": expected_fingerprint,
        "decision_clock": _dict_or_empty(compact_request.get("decision_clock")),
        "execution_contract": _dict_or_empty(model_input.get("execution_contract")),
        "seats": compiled_seats,
        "diagnostics": {
            "request_errors": [],
            "response_errors": sorted(set(response_errors)),
            "accepted_ai_seat_count": accepted_ai,
            "raw_fallback_seat_count": fallback_count,
            "unavailable_seat_count": unavailable_count,
            "max_position_seat_local": max_position,
            "gross_exposure_seat_local": gross_exposure,
            "orders_generated": False,
            "account_write_performed": False,
        },
    }


__all__ = [
    "AI_DECISION_REASON_CODES",
    "AI_DECISION_SCHEMA_VERSION",
    "AI_RESEARCH_TARGET_PLAN_SCHEMA_VERSION",
    "compile_ai_trading_decision_target_plan",
]
