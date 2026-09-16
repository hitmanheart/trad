"""
文件路径：zservices/trading/ai_trading_decision_plan_compiler.py
文件名：ai_trading_decision_plan_compiler.py
文件职责：
- 将可信 AI compact request 与不可信 trading_decision_v1/v2 响应编译为内存研究目标计划。
- 校验四席、输入指纹、候选范围、当前持仓覆盖和席位内暴露边界。
- 对拒答或非法席位回退到同一 A 轨 request 的完整 policy RAW，不写订单或账户状态。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from datetime import datetime

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_DECISION_SCHEMA_VERSION = "trading_decision_v2"
AI_DECISION_LEGACY_SCHEMA_VERSION = "trading_decision_v1"
AI_RESEARCH_TARGET_PLAN_SCHEMA_VERSION = "ai_research_target_plan_v1"
AI_REQUEST_SCHEMA_VERSION = "ai_trading_decision_compact_request_v4"
AI_INPUT_SCHEMA_VERSION = "ai_trading_decision_input_v4"
AI_REQUEST_LEGACY_SCHEMA_VERSION = "ai_trading_decision_compact_request_v3"
AI_INPUT_LEGACY_SCHEMA_VERSION = "ai_trading_decision_input_v3"
AI_DECISION_STATUSES = frozenset({"ready", "partial", "unavailable"})
AI_DECISION_REASON_CODES = frozenset(
    {
        "selector_support",
        "selector_coverage_limit",
        "ai_discovery",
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
    {
        "schema_version",
        "ai_input_fingerprint",
        "status",
        "external_evidence",
        "decisions_by_trader",
        "portfolio_targets",
    }
)
_LEGACY_TOP_LEVEL_KEYS = _TOP_LEVEL_KEYS - {"portfolio_targets"}
_SEAT_KEYS = frozenset({"status", "targets", "abstain_reason"})
_REQUIRED_TARGET_KEYS = frozenset(
    {"symbol", "target_position_seat_local", "reason_codes", "evidence_refs"}
)
_TARGET_KEYS = frozenset({*_REQUIRED_TARGET_KEYS, "comfortable_buy_price"})
_PORTFOLIO_TARGET_KEYS = frozenset(
    {
        "symbol",
        "target_position_account",
        "comfortable_buy_price",
        "source_traders",
        "reason_codes",
        "evidence_refs",
        "supporting_evidence_refs",
        "opposing_evidence_refs",
        "opposing_evidence_status",
        "opposing_evidence_assessment",
        "invalidation_condition",
        "invalidation_evidence_refs",
        "cash_comparison_status",
        "cash_comparison",
        "cash_comparison_evidence_refs",
    }
)
_POSITIVE_OPPOSITION_STATUSES = frozenset({"no_dominant_opposition", "resolved"})
_SUPPORTING_EVIDENCE_FAMILIES = frozenset(
    {
        "model_intent",
        "symbol_technical",
        "symbol_fundamental",
        "event",
        "sector",
        "market",
        "macro",
        "funding",
    }
)
_SHARED_EVIDENCE_ROOTS = (
    "/model_input/decision_context",
    "/model_input/market",
    "/model_input/execution_contract",
    "/model_input/evidence",
    "/model_input/evidence_gaps",
)
_EXTERNAL_EVIDENCE_KEYS = frozenset(
    {"category", "source_url", "source_tier", "evidence_time", "fact", "symbols"}
)
_EVENT_KEYS = frozenset(
    {
        "event_type", "event_stage", "event_date", "announcement_date",
        "quantity", "shares_ratio", "estimated_value", "holder_identity",
        "next_check_date", "status",
    }
)
_EXTERNAL_EVIDENCE_CATEGORIES = frozenset(
    {"market", "macro", "policy", "sector", "funding", "announcement", "news", "stock"}
)
_EXTERNAL_SOURCE_TIERS = frozenset(
    {"official", "primary", "authoritative_media", "secondary"}
)
_RETRIEVAL_GAP_PATTERN = re.compile(
    r"(?:"
    r"\b(?:external[- ]?data|tool|web search|search|query|api|endpoint|source|permission|quota)\b"
    r".{0,100}\b(?:unavailable|inaccessible|failed|failure|denied|not found|"
    r"required approval|could not|unable to|not adopted|not retrieved)\b"
    r"|\b(?:unavailable|inaccessible|failed|failure|denied|not found|could not|unable to)\b"
    r".{0,100}\b(?:external[- ]?data|tool|web search|search|query|api)\b"
    r"|\bno external\b.{0,100}\b(?:evidence|claim|fact)s?\b.{0,40}\b(?:adopted|available|found|retrieved)\b"
    r"|(?:工具|搜索|查询|接口|数据源|网页|权限|配额).{0,50}"
    r"(?:失败|不可用|无法|未能|未查到|未找到|无权限|权限不足|限流|未返回|未获取)"
    r"|(?:失败|不可用|无法|未能|未查到|未找到|无权限|权限不足|限流|未返回|未获取).{0,50}"
    r"(?:工具|搜索|查询|接口|数据源|网页)"
    r")",
    re.IGNORECASE,
)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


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
    if not pointer.startswith("/"):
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


def _json_pointer_value(root: object, pointer: str) -> object | None:
    if not pointer.startswith("/"):
        return None
    current = root
    for raw_token in pointer.split("/")[1:]:
        token = _decode_json_pointer_token(raw_token)
        if isinstance(current, Mapping):
            if token not in current:
                return None
            current = current[token]
        elif isinstance(current, list) and token.isdigit():
            index = int(token)
            if index >= len(current):
                return None
            current = current[index]
        else:
            return None
    return current


def _reference_symbol_consistent(
    *, root: object, reference: str, target_symbol: str
) -> bool:
    symbol_prefix = "/model_input/evidence/symbols/"
    if reference.startswith(symbol_prefix):
        suffix = reference[len(symbol_prefix):]
        return suffix.split("/", 1)[0] == target_symbol
    trader_markers = (
        "/selector_topn/",
        "/policy_raw_target_rows/",
        "/discovery_candidates/",
        "/account/positions/",
    )
    if reference.startswith("/model_input/traders/") and any(
        marker in reference for marker in trader_markers
    ):
        for marker in trader_markers:
            marker_pos = reference.find(marker)
            if marker_pos < 0:
                continue
            suffix = reference[marker_pos + len(marker) :].lstrip("/")
            row_index = suffix.split("/", 1)[0]
            if not row_index.isdigit():
                return True
            row_pointer = reference[: marker_pos + len(marker)] + row_index
            row = _json_pointer_value(root, row_pointer)
            return isinstance(row, Mapping) and str(row.get("symbol") or "") == target_symbol
    return True


def _parse_aware_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _eligible_symbols(compact_request: Mapping[str, object]) -> set[str]:
    model_input = _dict_or_empty(compact_request.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    eligible: set[str] = set()
    for trader in _TRADERS:
        trader_input = _dict_or_empty(traders.get(trader))
        values = trader_input.get("eligible_symbols")
        if isinstance(values, list):
            eligible.update(str(value) for value in values if isinstance(value, str))
    return eligible


def _fact_describes_retrieval_gap(fact: str) -> bool:
    return _RETRIEVAL_GAP_PATTERN.search(fact) is not None


def validate_external_ai_decision_evidence(
    *,
    compact_request: Mapping[str, object],
    response: Mapping[str, object],
    external_evidence_cutoff: datetime | None = None,
) -> list[str]:
    evidence = response.get("external_evidence")
    if not isinstance(evidence, list) or len(evidence) > 20:
        return ["external_evidence_invalid"]
    model_input = _dict_or_empty(compact_request.get("model_input"))
    decision_context = _dict_or_empty(model_input.get("decision_context"))
    local_decision_cutoff = _parse_aware_datetime(
        decision_context.get("decision_cutoff")
    )
    evidence_cutoff = external_evidence_cutoff or local_decision_cutoff
    if evidence_cutoff is not None and evidence_cutoff.tzinfo is None:
        evidence_cutoff = None
    eligible = _eligible_symbols(compact_request)
    errors: list[str] = []
    for index, raw_item in enumerate(evidence):
        item = _dict_or_empty(raw_item)
        prefix = f"external_evidence[{index}]"
        if not item or not _EXTERNAL_EVIDENCE_KEYS.issubset(item) or set(item) - _EXTERNAL_EVIDENCE_KEYS - {"event"}:
            errors.append(f"{prefix}:schema_invalid")
            continue
        event = item.get("event")
        if event is not None and (
            not isinstance(event, Mapping)
            or not {"event_type", "event_stage", "event_date"}.issubset(event)
            or set(event) - _EVENT_KEYS
        ):
            errors.append(f"{prefix}:event_schema_invalid")
        if str(item.get("category") or "") not in _EXTERNAL_EVIDENCE_CATEGORIES:
            errors.append(f"{prefix}:category_invalid")
        source_url = str(item.get("source_url") or "")
        if not source_url.startswith("https://") or len(source_url) > 500:
            errors.append(f"{prefix}:source_url_invalid")
        if str(item.get("source_tier") or "") not in _EXTERNAL_SOURCE_TIERS:
            errors.append(f"{prefix}:source_tier_invalid")
        evidence_time = _parse_aware_datetime(item.get("evidence_time"))
        if (
            evidence_time is None
            or evidence_cutoff is None
            or evidence_time > evidence_cutoff
        ):
            errors.append(f"{prefix}:evidence_time_invalid")
        fact = item.get("fact")
        if not isinstance(fact, str) or not fact.strip() or len(fact) > 500:
            errors.append(f"{prefix}:fact_invalid")
        elif _fact_describes_retrieval_gap(fact):
            errors.append(f"{prefix}:fact_describes_retrieval_gap")
        symbols = item.get("symbols")
        symbol_values = (
            [symbol for symbol in symbols if isinstance(symbol, str)]
            if isinstance(symbols, list)
            else []
        )
        if (
            not isinstance(symbols, list)
            or len(symbols) > 8
            or len(symbol_values) != len(symbols)
            or len(symbol_values) != len(set(symbol_values))
            or any(
                not _SYMBOL_PATTERN.fullmatch(symbol)
                or symbol not in eligible
                for symbol in symbol_values
            )
        ):
            errors.append(f"{prefix}:symbols_invalid")
    return errors


def _evidence_ref_allowed_for_target(
    *,
    trader: str,
    target_symbol: str,
    reference: str,
    response: Mapping[str, object],
) -> bool:
    if reference.startswith("/external_evidence/"):
        tokens = reference.split("/")
        if len(tokens) < 3 or not tokens[2].isdigit():
            return False
        evidence = response.get("external_evidence")
        if not isinstance(evidence, list):
            return False
        index = int(tokens[2])
        if index >= len(evidence):
            return False
        item = _dict_or_empty(evidence[index])
        symbols = item.get("symbols")
        return isinstance(symbols, list) and (
            not symbols or target_symbol in symbols
        )
    seat_root = f"/model_input/traders/{trader}"
    allowed_roots = (*_SHARED_EVIDENCE_ROOTS, seat_root)
    return any(reference == root or reference.startswith(f"{root}/") for root in allowed_roots)


def _external_evidence_category(
    *,
    reference: str,
    response: Mapping[str, object],
) -> str:
    if not reference.startswith("/external_evidence/"):
        return ""
    tokens = reference.split("/")
    if len(tokens) < 3 or not tokens[2].isdigit():
        return ""
    evidence = response.get("external_evidence")
    index = int(tokens[2])
    if not isinstance(evidence, list) or index >= len(evidence):
        return ""
    return str(_dict_or_empty(evidence[index]).get("category") or "")


def _reference_supports_reason(
    *,
    trader: str,
    symbol: str,
    reason: str,
    reference: str,
    response: Mapping[str, object],
) -> bool:
    seat_root = f"/model_input/traders/{trader}"
    local_symbol_root = f"/model_input/evidence/symbols/{symbol}"
    external_category = _external_evidence_category(
        reference=reference,
        response=response,
    )
    if reason in {"selector_support", "selector_coverage_limit"}:
        return reference.startswith(f"{seat_root}/selector_topn/")
    if reason == "ai_discovery":
        return reference.startswith(f"{seat_root}/discovery_candidates/")
    if reason in {"raw_confirm", "raw_override"}:
        return reference.startswith(f"{seat_root}/policy_raw_target_rows/")
    if reason == "holding_risk":
        return reference.startswith(f"{seat_root}/account/positions/")
    if reason == "cash_constraint":
        return reference == f"{seat_root}/account" or reference.startswith(
            f"{seat_root}/account/"
        ) or reference.startswith("/model_input/execution_contract")
    if reason == "market_regime":
        return reference.startswith("/model_input/market/") or external_category in {
            "market",
            "macro",
            "policy",
        }
    if reason == "sector_state":
        return reference.startswith("/model_input/evidence/sector_resonance") or external_category == "sector"
    if reason == "price_behavior":
        return reference.startswith(f"{local_symbol_root}/price_position") or reference.startswith(
            f"{local_symbol_root}/stock_behavior"
        ) or reference.startswith(f"{local_symbol_root}/structure_intent") or external_category in {
            "stock",
            "funding",
        }
    if reason == "event_evidence":
        return reference.startswith("/model_input/evidence/event_risk/events/") or external_category in {
            "announcement",
            "news",
            "policy",
        }
    if reason == "evidence_gap":
        return reference.startswith("/model_input/evidence_gaps")
    if reason == "evidence_conflict":
        return reference.startswith("/model_input/evidence") or bool(external_category)
    return False


def _response_envelope_errors(
    *,
    response: Mapping[str, object],
    expected_fingerprint: str,
    expected_schema_version: str,
) -> list[str]:
    errors: list[str] = []
    expected_keys = (
        _TOP_LEVEL_KEYS
        if expected_schema_version == AI_DECISION_SCHEMA_VERSION
        else _LEGACY_TOP_LEVEL_KEYS
    )
    if set(response) != expected_keys:
        errors.append("response_top_level_schema_invalid")
    if str(response.get("schema_version") or "") != expected_schema_version:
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
    response: Mapping[str, object],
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

    trader_input = _request_trader_input(
        compact_request=compact_request,
        trader=trader,
    )
    discovery_symbols = _discovery_symbols(trader_input)
    selector_symbols = _selector_symbols(trader_input)
    held_symbols = _held_symbols(trader_input)
    raw_symbols = _raw_symbols(trader_input)
    targets: JsonRows = []
    # The business input is a symbol-keyed union: a holding can also appear
    # in RAW/selector rows.  Providers occasionally serialize those source
    # occurrences as two identical target rows despite the prompt requiring a
    # merged map.  Keep the compiler responsible for this mechanical merge;
    # only conflicting decisions remain a hard seat error.
    target_index_by_symbol: dict[str, int] = {}
    for index, raw_target in enumerate(targets_value):
        target = _dict_or_empty(raw_target)
        prefix = f"target[{index}]"
        if not target or not _REQUIRED_TARGET_KEYS.issubset(target) or not set(target).issubset(_TARGET_KEYS):
            errors.append(f"{prefix}:schema_invalid")
            continue
        symbol = str(target.get("symbol") or "").strip()
        position = _finite_float(target.get("target_position_seat_local"))
        comfortable_price = target.get("comfortable_buy_price")
        if comfortable_price is not None:
            comfortable_price = _finite_float(comfortable_price)
            if comfortable_price is None or comfortable_price <= 0.0:
                errors.append(f"{prefix}:comfortable_buy_price_invalid")
        reason_codes = _string_list(target.get("reason_codes"))
        evidence_refs = _string_list(target.get("evidence_refs"))
        if not _SYMBOL_PATTERN.fullmatch(symbol):
            errors.append(f"{prefix}:symbol_invalid")
        elif symbol in target_index_by_symbol:
            existing = targets[target_index_by_symbol[symbol]]
            existing_position = _finite_float(existing.get("target_position_seat_local"))
            if (
                existing_position is not None
                and position is not None
                and abs(existing_position - position) > 1e-12
            ):
                errors.append(f"{prefix}:symbol_target_conflict")
        if position is None or not 0.0 <= position <= 1.0:
            errors.append(f"{prefix}:target_position_seat_local_invalid")
        if (
            not reason_codes
            or len(reason_codes) > 6
            or len(reason_codes) != len(set(reason_codes))
            or any(code not in AI_DECISION_REASON_CODES for code in reason_codes)
        ):
            errors.append(f"{prefix}:reason_codes_invalid")
        evidence_root = {
            "model_input": compact_request.get("model_input"),
            "external_evidence": response.get("external_evidence"),
        }
        if (
            not evidence_refs
            or len(evidence_refs) > 8
            or len(evidence_refs) != len(set(evidence_refs))
            or any(
                len(reference) > 256
                or not _evidence_ref_allowed_for_target(
                    trader=trader,
                    target_symbol=symbol,
                    reference=reference,
                    response=response,
                )
                or not _json_pointer_exists(evidence_root, reference)
                or not _reference_symbol_consistent(
                    root=evidence_root,
                    reference=reference,
                    target_symbol=symbol,
                )
                for reference in evidence_refs
            )
        ):
            errors.append(f"{prefix}:evidence_refs_invalid")
        elif reason_codes is not None:
            for reason in reason_codes:
                if not any(
                    _reference_supports_reason(
                        trader=trader,
                        symbol=symbol,
                        reason=reason,
                        reference=reference,
                        response=response,
                    )
                    for reference in evidence_refs
                ):
                    errors.append(f"{prefix}:reason_evidence_mismatch:{reason}")
        if (
            symbol
            and position is not None
            and reason_codes is not None
            and evidence_refs is not None
        ):
            candidate_source = (
                "ai_discovery"
                if symbol in discovery_symbols
                else "selector_or_holding"
                if symbol in selector_symbols or symbol in held_symbols
                else "policy_raw"
                if symbol in raw_symbols
                else "eligible_other"
            )
            parsed_target: JsonDict = {
                "symbol": symbol,
                "target_position_seat_local": float(position),
                "reason_codes": list(reason_codes),
                "evidence_refs": list(evidence_refs),
                "source": "ai_trading_decision",
                "candidate_source": candidate_source,
            }
            if comfortable_price is not None:
                parsed_target["comfortable_buy_price"] = float(comfortable_price)

            existing_index = target_index_by_symbol.get(symbol)
            if existing_index is None:
                target_index_by_symbol[symbol] = len(targets)
                targets.append(parsed_target)
            else:
                existing = targets[existing_index]
                merged_reasons = list(
                    dict.fromkeys(
                        [
                            *(_string_list(existing.get("reason_codes")) or []),
                            *list(reason_codes),
                        ]
                    )
                )
                merged_refs = list(
                    dict.fromkeys(
                        [
                            *(_string_list(existing.get("evidence_refs")) or []),
                            *list(evidence_refs),
                        ]
                    )
                )
                if len(merged_reasons) > 6:
                    errors.append(f"{prefix}:reason_codes_too_many_after_merge")
                if len(merged_refs) > 8:
                    errors.append(f"{prefix}:evidence_refs_too_many_after_merge")
                existing["reason_codes"] = merged_reasons
                existing["evidence_refs"] = merged_refs
                if "comfortable_buy_price" not in existing and comfortable_price is not None:
                    existing["comfortable_buy_price"] = float(comfortable_price)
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


def _selector_symbols(trader_input: Mapping[str, object]) -> set[str]:
    rows = trader_input.get("selector_topn")
    if not isinstance(rows, list):
        return set()
    return {
        str(_dict_or_empty(row).get("symbol") or "").strip()
        for row in rows
        if str(_dict_or_empty(row).get("symbol") or "").strip()
    }


def _discovery_symbols(trader_input: Mapping[str, object]) -> set[str]:
    rows = trader_input.get("discovery_candidates")
    if not isinstance(rows, list):
        return set()
    return {
        str(_dict_or_empty(row).get("symbol") or "").strip()
        for row in rows
        if str(_dict_or_empty(row).get("symbol") or "").strip()
    }


def _positive_raw_symbols(trader_input: Mapping[str, object]) -> set[str]:
    rows = trader_input.get("policy_raw_target_rows")
    if not isinstance(rows, list):
        return set()
    symbols: set[str] = set()
    for item in rows:
        row = _dict_or_empty(item)
        symbol = str(row.get("symbol") or "").strip()
        position = _finite_float(row.get("rl_target_position_seat_local"))
        if symbol and position is not None and position > 0.0:
            symbols.add(symbol)
    return symbols


def _raw_symbols(trader_input: Mapping[str, object]) -> set[str]:
    rows = trader_input.get("policy_raw_target_rows")
    if not isinstance(rows, list):
        return set()
    return {
        str(_dict_or_empty(item).get("symbol") or "").strip()
        for item in rows
        if str(_dict_or_empty(item).get("symbol") or "").strip()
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
    held_symbols = _held_symbols(trader_input)
    positive_raw_symbols = _positive_raw_symbols(trader_input)
    out_of_universe = sorted(target_symbols - eligible)
    missing_holdings = sorted(held_symbols - target_symbols)
    missing_positive_raw = sorted(positive_raw_symbols - target_symbols)
    if out_of_universe:
        errors.append(f"target_universe_violation:{','.join(out_of_universe)}")
    if missing_holdings:
        errors.append(f"current_holding_target_missing:{','.join(missing_holdings)}")
    if missing_positive_raw:
        errors.append(
            f"positive_policy_raw_target_missing:{','.join(missing_positive_raw)}"
        )
    gross = 0.0
    discovery_symbols = _discovery_symbols(trader_input)
    for row in targets:
        position = _finite_float(row.get("target_position_seat_local"))
        if position is None:
            errors.append("target_position_seat_local_invalid")
            continue
        gross += position
        symbol = str(row.get("symbol") or "").strip()
        reason_codes = _string_list(row.get("reason_codes")) or []
        is_positive_discovery = symbol in discovery_symbols and position > 0.0
        if is_positive_discovery:
            if "ai_discovery" not in reason_codes:
                errors.append(f"ai_discovery_reason_missing:{symbol}")
        elif "ai_discovery" in reason_codes:
            errors.append(f"ai_discovery_reason_invalid:{symbol}")
        if position > max_position_seat_local + 1e-12:
            errors.append(f"target_position_cap_exceeded:{row.get('symbol')}")
    if gross > gross_exposure_seat_local + 1e-12:
        errors.append("seat_gross_exposure_exceeded")
    return errors


def _portfolio_evidence_ref_allowed(
    *, target_symbol: str, reference: str, response: Mapping[str, object]
) -> bool:
    if reference.startswith("/external_evidence/"):
        return _evidence_ref_allowed_for_target(
            trader=_TRADERS[0],
            target_symbol=target_symbol,
            reference=reference,
            response=response,
        )
    return reference.startswith(_SHARED_EVIDENCE_ROOTS) or any(
        reference == f"/model_input/traders/{trader}"
        or reference.startswith(f"/model_input/traders/{trader}/")
        for trader in _TRADERS
    )


def _portfolio_evidence_family(
    *, reference: str, response: Mapping[str, object]
) -> str:
    if reference.startswith("/external_evidence/"):
        category = _external_evidence_category(reference=reference, response=response)
        if category in {"announcement", "news", "policy"}:
            return "event"
        if category in {"stock"}:
            return "symbol_fundamental"
        return category
    if any(
        marker in reference
        for marker in (
            "/selector_topn/",
            "/policy_raw_target_rows/",
            "/discovery_candidates/",
        )
    ):
        return "model_intent"
    if reference.startswith("/model_input/evidence/symbols/"):
        return "symbol_technical"
    if reference.startswith("/model_input/evidence/sector_resonance"):
        return "sector"
    if reference.startswith("/model_input/evidence/event_risk"):
        return "event"
    if reference.startswith("/model_input/market/"):
        return "market"
    if "/account" in reference:
        return "account"
    if reference.startswith("/model_input/execution_contract"):
        return "execution"
    return "other"


def _portfolio_ref_is_symbol_specific(
    *, root: object, target_symbol: str, reference: str, response: Mapping[str, object]
) -> bool:
    if reference.startswith(f"/model_input/evidence/symbols/{target_symbol}/"):
        return True
    if reference.startswith("/external_evidence/"):
        tokens = reference.split("/")
        if len(tokens) >= 3 and tokens[2].isdigit():
            row = _json_pointer_value(root, "/" + "/".join(tokens[:3]))
            if isinstance(row, Mapping):
                symbols = row.get("symbols")
                return isinstance(symbols, list) and target_symbol in symbols
        return False
    if any(
        marker in reference
        for marker in (
            "/selector_topn/",
            "/policy_raw_target_rows/",
            "/discovery_candidates/",
            "/account/positions/",
        )
    ):
        return _reference_symbol_consistent(
            root=root,
            reference=reference,
            target_symbol=target_symbol,
        )
    return False


def _market_is_adverse(compact_request: Mapping[str, object]) -> bool:
    model_input = _dict_or_empty(compact_request.get("model_input"))
    market = _dict_or_empty(model_input.get("market"))
    breadth = _dict_or_empty(market.get("market_breadth"))
    crosscheck = _dict_or_empty(breadth.get("crosscheck"))
    market_env = _dict_or_empty(market.get("market_env"))
    return (
        str(crosscheck.get("signal") or "").upper() == "RED"
        or str(breadth.get("health_state") or "").lower() == "deteriorating"
        or str(market_env.get("probability_direction_top1") or "").lower()
        == "trend_down"
    )


def _current_a_account_weights(
    compact_request: Mapping[str, object],
) -> dict[str, float]:
    """Derive current A-account weights from the account facts visible to the model."""
    model_input = _dict_or_empty(compact_request.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    weights: dict[str, float] = {}
    for trader in _TRADERS:
        account = _dict_or_empty(_dict_or_empty(traders.get(trader)).get("account"))
        cash = _finite_float(account.get("cash"))
        position_values: dict[str, float] = {}
        complete = cash is not None and cash >= 0.0
        for raw_position in _list_or_empty(account.get("positions")):
            position = _dict_or_empty(raw_position)
            symbol = str(position.get("symbol") or "").strip()
            market_value = _finite_float(position.get("market_value"))
            if market_value is None:
                shares = _finite_float(position.get("shares_total"))
                last_price = _finite_float(position.get("last_price"))
                if shares is not None and last_price is not None:
                    market_value = shares * last_price
            if not symbol or market_value is None or market_value < 0.0:
                complete = False
                continue
            position_values[symbol] = market_value
        total_equity = (cash or 0.0) + sum(position_values.values())
        if not complete or total_equity <= 0.0:
            continue
        for symbol, market_value in position_values.items():
            weights[symbol] = max(
                weights.get(symbol, 0.0),
                market_value / total_equity,
            )
    return weights


def _parse_ai_portfolio_targets(
    *,
    compact_request: Mapping[str, object],
    response: Mapping[str, object],
    ai_targets_by_trader: Mapping[str, Sequence[Mapping[str, object]]],
    max_position: float,
    gross_exposure: float,
) -> tuple[JsonRows, list[str]]:
    raw_targets = response.get("portfolio_targets")
    if not isinstance(raw_targets, list):
        return [], ["portfolio_targets_invalid"]
    if len(raw_targets) > 80:
        return [], ["portfolio_targets_too_many"]
    model_input = _dict_or_empty(compact_request.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    evidence_root = {
        "model_input": model_input,
        "external_evidence": response.get("external_evidence"),
    }
    eligible: set[str] = set()
    held: set[str] = set()
    positive_proposals: set[str] = set()
    positive_by_trader: dict[str, set[str]] = {}
    for trader in _TRADERS:
        trader_input = _dict_or_empty(traders.get(trader))
        eligible.update(
            str(item).strip()
            for item in _list_or_empty(trader_input.get("eligible_symbols"))
            if str(item).strip()
        )
        held.update(_held_symbols(trader_input))
        symbols = {
            str(row.get("symbol") or "").strip()
            for row in ai_targets_by_trader.get(trader, [])
            if (_finite_float(row.get("target_position_seat_local")) or 0.0) > 0.0
        }
        positive_by_trader[trader] = symbols
        positive_proposals.update(symbols)

    errors: list[str] = []
    rows: JsonRows = []
    seen: set[str] = set()
    gross = 0.0
    adverse_market = _market_is_adverse(compact_request)
    current_weights = _current_a_account_weights(compact_request)
    for index, value in enumerate(raw_targets):
        row = _dict_or_empty(value)
        prefix = f"portfolio_target[{index}]"
        if not row or set(row) != _PORTFOLIO_TARGET_KEYS:
            errors.append(f"{prefix}:schema_invalid")
            continue
        symbol = str(row.get("symbol") or "").strip()
        position = _finite_float(row.get("target_position_account"))
        comfortable_price = _finite_float(row.get("comfortable_buy_price"))
        source_traders = _string_list(row.get("source_traders"))
        reason_codes = _string_list(row.get("reason_codes"))
        evidence_refs = _string_list(row.get("evidence_refs"))
        supporting_refs = _string_list(row.get("supporting_evidence_refs"))
        opposing_refs = _string_list(row.get("opposing_evidence_refs"))
        invalidation_refs = _string_list(row.get("invalidation_evidence_refs"))
        cash_refs = _string_list(row.get("cash_comparison_evidence_refs"))
        if not _SYMBOL_PATTERN.fullmatch(symbol):
            errors.append(f"{prefix}:symbol_invalid")
        elif symbol in seen:
            errors.append(f"{prefix}:symbol_duplicate")
        else:
            seen.add(symbol)
        if symbol not in eligible:
            errors.append(f"{prefix}:symbol_outside_eligible_universe")
        if position is None or not 0.0 <= position <= max_position:
            errors.append(f"{prefix}:target_position_account_invalid")
            continue
        gross += position
        positive = position > 0.0
        current_weight = current_weights.get(symbol)
        increases_exposure = positive and (
            symbol not in held
            or current_weight is None
            or position > current_weight + 1e-12
        )
        if (
            source_traders is None
            or len(source_traders) != len(set(source_traders))
            or any(trader not in _TRADERS for trader in source_traders)
        ):
            errors.append(f"{prefix}:source_traders_invalid")
            source_traders = []
        expected_sources = [
            trader
            for trader in _TRADERS
            if symbol in positive_by_trader.get(trader, set())
        ]
        if source_traders is not None and set(source_traders) != set(expected_sources):
            errors.append(f"{prefix}:source_traders_do_not_match_positive_seats")
        if positive and symbol not in positive_proposals:
            errors.append(f"{prefix}:positive_target_without_seat_proposal")
        if (
            not reason_codes
            or len(reason_codes) > 6
            or len(reason_codes) != len(set(reason_codes))
            or any(code not in AI_DECISION_REASON_CODES for code in reason_codes)
        ):
            errors.append(f"{prefix}:reason_codes_invalid")
        ref_groups = {
            "evidence": evidence_refs,
            "supporting": supporting_refs,
            "opposing": opposing_refs,
            "invalidation": invalidation_refs,
            "cash": cash_refs,
        }
        for group_name, refs in ref_groups.items():
            if (
                refs is None
                or (group_name == "evidence" and not refs)
                or len(refs) > 8
                or len(refs) != len(set(refs))
            ):
                errors.append(f"{prefix}:{group_name}_evidence_refs_invalid")
                continue
            if any(
                not _portfolio_evidence_ref_allowed(
                    target_symbol=symbol,
                    reference=reference,
                    response=response,
                )
                or not _json_pointer_exists(evidence_root, reference)
                or (
                    group_name != "cash"
                    and not _reference_symbol_consistent(
                        root=evidence_root,
                        reference=reference,
                        target_symbol=symbol,
                    )
                )
                for reference in refs
            ):
                errors.append(f"{prefix}:{group_name}_evidence_refs_invalid")
        if evidence_refs and reason_codes:
            for reason in reason_codes:
                if not any(
                    _reference_supports_reason(
                        trader=trader,
                        symbol=symbol,
                        reason=reason,
                        reference=reference,
                        response=response,
                    )
                    for trader in _TRADERS
                    for reference in evidence_refs
                ):
                    errors.append(f"{prefix}:reason_evidence_mismatch:{reason}")
        if increases_exposure:
            if comfortable_price is None or comfortable_price <= 0.0:
                errors.append(f"{prefix}:comfortable_buy_price_missing")
            families = {
                _portfolio_evidence_family(reference=reference, response=response)
                for reference in (supporting_refs or [])
            } & _SUPPORTING_EVIDENCE_FAMILIES
            if len(families) < 2:
                errors.append(f"{prefix}:independent_supporting_evidence_missing")
            if not any(
                _portfolio_ref_is_symbol_specific(
                    root=evidence_root,
                    target_symbol=symbol,
                    reference=reference,
                    response=response,
                )
                for reference in (supporting_refs or [])
            ):
                errors.append(f"{prefix}:symbol_specific_supporting_evidence_missing")
            opposing_status = str(row.get("opposing_evidence_status") or "")
            if opposing_status not in _POSITIVE_OPPOSITION_STATUSES:
                errors.append(f"{prefix}:opposing_evidence_unresolved")
            if not str(row.get("opposing_evidence_assessment") or "").strip():
                errors.append(f"{prefix}:opposing_evidence_assessment_missing")
            if not str(row.get("invalidation_condition") or "").strip() or not invalidation_refs:
                errors.append(f"{prefix}:invalidation_basis_missing")
            if str(row.get("cash_comparison_status") or "") != "beats_cash":
                errors.append(f"{prefix}:cash_comparison_not_better")
            if not str(row.get("cash_comparison") or "").strip():
                errors.append(f"{prefix}:cash_comparison_missing")
            cash_families = {
                _portfolio_evidence_family(reference=reference, response=response)
                for reference in (cash_refs or [])
            }
            if "account" not in cash_families or not (
                cash_families & _SUPPORTING_EVIDENCE_FAMILIES
            ):
                errors.append(f"{prefix}:cash_comparison_evidence_insufficient")
            all_decision_refs = [
                *(evidence_refs or []),
                *(supporting_refs or []),
                *(opposing_refs or []),
                *(invalidation_refs or []),
                *(cash_refs or []),
            ]
            if not any(reference.startswith("/model_input/market/") for reference in all_decision_refs):
                errors.append(f"{prefix}:market_evidence_missing")
            if adverse_market and not any(
                reference.startswith("/model_input/market/")
                for reference in (opposing_refs or [])
            ):
                errors.append(f"{prefix}:adverse_market_opposition_missing")
        rows.append(dict(row))
    if gross > gross_exposure + 1e-12:
        errors.append("portfolio_gross_exposure_exceeded")
    missing_proposals = sorted(positive_proposals - seen)
    if missing_proposals:
        errors.append("positive_seat_proposal_missing_from_portfolio:" + ",".join(missing_proposals))
    missing_holdings = sorted(held - seen)
    if missing_holdings:
        errors.append("current_holding_missing_from_portfolio:" + ",".join(missing_holdings))
    return sorted(rows, key=lambda row: str(row.get("symbol") or "")), errors


def _raw_fallback_targets(
    *,
    trader: str,
    trader_input: Mapping[str, object],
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
                "candidate_source": "policy_raw_fallback",
                "evidence_refs": [
                    f"/model_input/traders/{trader}/policy_raw_target_rows/{index}"
                ],
            }
        )
    if not targets:
        errors.append("raw_fallback_targets_missing")
    # Policy RAW rows are frozen source signals, not an already constrained
    # portfolio. The unified A-account merge applies position and gross caps.
    return targets, errors


def _build_unified_portfolio_targets(
    *,
    compact_request: Mapping[str, object],
    compiled_seats: Mapping[str, object],
    max_position: float,
    gross_exposure: float,
) -> JsonRows:
    """Merge seat signals into one conservative A-account target list.

    The four seats remain the source of style/attribution only.  A positive
    target is the largest accepted seat target for a symbol (never a sum),
    which prevents the old 4x capital amplification when A is compiled as a
    single account.  Existing holdings are emitted as explicit zero targets
    when every seat releases them so the account can sell them deterministically.
    """
    merged: dict[str, JsonDict] = {}
    for trader in _TRADERS:
        seat = _dict_or_empty(compiled_seats.get(trader))
        status = str(seat.get("status") or "")
        if status not in {"accepted", "fallback"}:
            continue
        for raw_target in _list_or_empty(seat.get("targets")):
            target = _dict_or_empty(raw_target)
            symbol = str(target.get("symbol") or "").strip()
            position = _finite_float(target.get("target_position_seat_local"))
            if not symbol or position is None:
                continue
            row = merged.get(symbol)
            existing_position = _finite_float(row.get("target_position_account")) if row else None
            if row is None or position > float(existing_position or 0.0):
                row = {
                    "symbol": symbol,
                    "target_position_account": float(position),
                    "source_traders": [],
                    "reason_codes": list(_string_list(target.get("reason_codes")) or []),
                    "evidence_refs": list(_string_list(target.get("evidence_refs")) or []),
                }
                comfortable_price = _finite_float(target.get("comfortable_buy_price"))
                if comfortable_price is not None and comfortable_price > 0.0:
                    row["comfortable_buy_price"] = float(comfortable_price)
                merged[symbol] = row
            elif position == float(existing_position or 0.0):
                row["reason_codes"] = list(dict.fromkeys([
                    *(_string_list(row.get("reason_codes")) or []),
                    *(_string_list(target.get("reason_codes")) or []),
                ]))
                row["evidence_refs"] = list(dict.fromkeys([
                    *(_string_list(row.get("evidence_refs")) or []),
                    *(_string_list(target.get("evidence_refs")) or []),
                ]))
                if "comfortable_buy_price" not in row:
                    comfortable_price = _finite_float(target.get("comfortable_buy_price"))
                    if comfortable_price is not None and comfortable_price > 0.0:
                        row["comfortable_buy_price"] = float(comfortable_price)
            sources = row.setdefault("source_traders", [])
            if position > 0.0 and isinstance(sources, list) and trader not in sources:
                sources.append(trader)
    model_input = _dict_or_empty(compact_request.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    held: set[str] = set()
    for trader in _TRADERS:
        held.update(_held_symbols(_dict_or_empty(traders.get(trader))))
    for symbol in sorted(held):
        merged.setdefault(
            symbol,
            {
                "symbol": symbol,
                "target_position_account": 0.0,
                "source_traders": [],
                "reason_codes": ["holding_risk"],
                "evidence_refs": ["/model_input/decision_context"],
            },
        )
    rows = sorted(merged.values(), key=lambda row: str(row.get("symbol") or ""))
    for row in rows:
        current_position = _finite_float(row.get("target_position_account")) or 0.0
        row["target_position_account"] = min(float(max_position), max(0.0, current_position))
    positive = [
        row for row in rows
        if (_finite_float(row.get("target_position_account")) or 0.0) > 0.0
    ]
    total = sum(_finite_float(row.get("target_position_account")) or 0.0 for row in positive)
    if total > float(gross_exposure) and total > 0.0:
        scale = float(gross_exposure) / total
        for row in positive:
            row["target_position_account"] = (_finite_float(row.get("target_position_account")) or 0.0) * scale
    return rows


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
    request_identity = (
        str(compact_request.get("schema_version") or ""),
        str(compact_request.get("input_schema_version") or ""),
    )
    supported_identities = {
        (AI_REQUEST_SCHEMA_VERSION, AI_INPUT_SCHEMA_VERSION),
        (AI_REQUEST_LEGACY_SCHEMA_VERSION, AI_INPUT_LEGACY_SCHEMA_VERSION),
    }
    if request_identity not in supported_identities:
        errors.append("compact_request_schema_version_invalid")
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


def _uses_ai_account_portfolio(compact_request: Mapping[str, object]) -> bool:
    return (
        str(compact_request.get("schema_version") or "") == AI_REQUEST_SCHEMA_VERSION
        and str(compact_request.get("input_schema_version") or "")
        == AI_INPUT_SCHEMA_VERSION
    )


def compile_ai_trading_decision_target_plan(
    *,
    compact_request: Mapping[str, object],
    response: Mapping[str, object],
    max_position_seat_local: float,
    gross_exposure_seat_local: float,
    external_evidence_cutoff: datetime | None = None,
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

    uses_ai_account_portfolio = _uses_ai_account_portfolio(compact_request)
    expected_response_schema = (
        AI_DECISION_SCHEMA_VERSION
        if uses_ai_account_portfolio
        else AI_DECISION_LEGACY_SCHEMA_VERSION
    )
    expected_fingerprint = str(compact_request.get("ai_input_fingerprint") or "")
    response_errors = _response_envelope_errors(
        response=response,
        expected_fingerprint=expected_fingerprint,
        expected_schema_version=expected_response_schema,
    )
    response_errors.extend(
        validate_external_ai_decision_evidence(
            compact_request=compact_request,
            response=response,
            external_evidence_cutoff=external_evidence_cutoff,
        )
    )
    decisions = _dict_or_empty(response.get("decisions_by_trader"))
    trader_inputs: dict[str, JsonDict] = {}
    ai_targets_by_trader: dict[str, JsonRows] = {}
    seat_errors_by_trader: dict[str, list[str]] = {}

    for trader in _TRADERS:
        trader_input = _request_trader_input(
            compact_request=compact_request,
            trader=trader,
        )
        trader_inputs[trader] = trader_input
        seat_errors = list(response_errors)
        ai_targets: JsonRows = []
        seat_status = "unavailable"
        if not response_errors:
            seat_response = _dict_or_empty(decisions.get(trader))
            ai_targets, parse_errors, seat_status = _parse_ai_seat_targets(
                trader=trader,
                seat_response=seat_response,
                compact_request=compact_request,
                response=response,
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
        ai_targets_by_trader[trader] = ai_targets
        seat_errors_by_trader[trader] = seat_errors

    ai_portfolio_targets: JsonRows = []
    portfolio_errors: list[str] = []
    if uses_ai_account_portfolio and not any(seat_errors_by_trader.values()):
        ai_portfolio_targets, portfolio_errors = _parse_ai_portfolio_targets(
            compact_request=compact_request,
            response=response,
            ai_targets_by_trader=ai_targets_by_trader,
            max_position=max_position,
            gross_exposure=gross_exposure,
        )
    elif uses_ai_account_portfolio:
        portfolio_errors.append("portfolio_not_evaluated_due_to_seat_rejection")

    compiled_seats: JsonDict = {}
    accepted_ai = 0
    fallback_count = 0
    unavailable_count = 0

    atomic_ai_portfolio_accepted = (
        uses_ai_account_portfolio
        and not response_errors
        and not portfolio_errors
        and not any(seat_errors_by_trader.values())
    )

    for trader in _TRADERS:
        trader_input = trader_inputs[trader]
        seat_errors = list(seat_errors_by_trader[trader])
        ai_targets = ai_targets_by_trader[trader]

        if uses_ai_account_portfolio and not atomic_ai_portfolio_accepted:
            seat_errors.extend(portfolio_errors)

        if not seat_errors and (
            not uses_ai_account_portfolio or atomic_ai_portfolio_accepted
        ):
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
    if atomic_ai_portfolio_accepted:
        unified_targets = ai_portfolio_targets
        merge_policy = "ai_account_portfolio_v2"
    else:
        unified_targets = _build_unified_portfolio_targets(
            compact_request=compact_request,
            compiled_seats=compiled_seats,
            max_position=max_position,
            gross_exposure=gross_exposure,
        )
        merge_policy = (
            "max_by_symbol_fallback_v1"
            if uses_ai_account_portfolio
            else "max_by_symbol_v1"
        )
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
        "portfolio_targets": unified_targets,
        "portfolio_target_merge_policy": merge_policy,
        "portfolio_max_position_account": max_position,
        "portfolio_gross_exposure_account": gross_exposure,
        "diagnostics": {
            "request_errors": [],
            "response_errors": sorted(set([*response_errors, *portfolio_errors])),
            "accepted_ai_seat_count": accepted_ai,
            "raw_fallback_seat_count": fallback_count,
            "unavailable_seat_count": unavailable_count,
            "max_position_seat_local": max_position,
            "gross_exposure_seat_local": gross_exposure,
            "unified_portfolio_target_count": len(unified_targets),
            "unified_portfolio_target_merge_policy": merge_policy,
            "orders_generated": False,
            "account_write_performed": False,
        },
    }


__all__ = [
    "AI_DECISION_REASON_CODES",
    "AI_DECISION_SCHEMA_VERSION",
    "AI_RESEARCH_TARGET_PLAN_SCHEMA_VERSION",
    "compile_ai_trading_decision_target_plan",
    "validate_external_ai_decision_evidence",
]
