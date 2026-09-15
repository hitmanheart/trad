"""
文件路径：zservices/preflight/ai_trading_decision_forward_evaluation_quality.py
文件名：ai_trading_decision_forward_evaluation_quality.py
文件职责：只读投影 AI 统一账户决策的质量证据，供前瞻评价编排器复用。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

_TRADERS = tuple(str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _finite_float(value: object) -> float | None:
    try:
        number = float(value) if isinstance(value, (str, int, float)) else None
    except (TypeError, ValueError):
        return None
    return number if number is not None and math.isfinite(number) else None


def _read_json(path: Path) -> JsonDict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None
    return dict(payload) if isinstance(payload, dict) else None


def _content_digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _decision_fact(symbol: str, target: Mapping[str, object]) -> JsonDict:
    return {
        "symbol": symbol,
        "target_position_account": _finite_float(
            target.get("target_position_account")
        ),
        "comfortable_buy_price": _finite_float(target.get("comfortable_buy_price")),
        "reason_codes": [
            str(item) for item in _list_or_empty(target.get("reason_codes"))
        ],
        "evidence_refs": [
            str(item) for item in _list_or_empty(target.get("evidence_refs"))
        ],
        "supporting_evidence_refs": [
            str(item)
            for item in _list_or_empty(target.get("supporting_evidence_refs"))
        ],
        "opposing_evidence_refs": [
            str(item)
            for item in _list_or_empty(target.get("opposing_evidence_refs"))
        ],
        "opposing_evidence_status": str(
            target.get("opposing_evidence_status") or ""
        )
        or None,
        "opposing_evidence_assessment": str(
            target.get("opposing_evidence_assessment") or ""
        )
        or None,
        "invalidation_condition": str(target.get("invalidation_condition") or "")
        or None,
        "invalidation_evidence_refs": [
            str(item)
            for item in _list_or_empty(target.get("invalidation_evidence_refs"))
        ],
        "cash_comparison_status": str(target.get("cash_comparison_status") or "")
        or None,
        "cash_comparison": str(target.get("cash_comparison") or "") or None,
        "cash_comparison_evidence_refs": [
            str(item)
            for item in _list_or_empty(target.get("cash_comparison_evidence_refs"))
        ],
        "source_traders": [
            str(item) for item in _list_or_empty(target.get("source_traders"))
        ],
    }


def _validated_decision_quality_facts(
    *,
    history_root: Path,
    selected_root: Path,
    manifest: Mapping[str, object],
    ai_call_valid: bool,
    compact_request: Mapping[str, object] | None = None,
) -> JsonDict:
    if not ai_call_valid:
        return {"status": "unavailable_invalid_ai_call"}
    response = _read_json(history_root / "response.validated.json")
    target_portfolio = _read_json(history_root / "target_portfolio.json")
    final_plan = _read_json(selected_root / "trading_plan_final.json")
    if response is None or target_portfolio is None or final_plan is None:
        raise ValueError("ai_forward_evaluation_decision_quality_artifact_missing")
    if (
        _content_digest(response) != str(manifest.get("response_sha256") or "")
        or _content_digest(target_portfolio)
        != str(manifest.get("target_portfolio_sha256") or "")
    ):
        raise ValueError("ai_forward_evaluation_decision_quality_digest_mismatch")

    trading_plan = _dict_or_empty(final_plan.get("trading_plan"))
    order_symbols: dict[str, set[str]] = {"buy": set(), "sell": set()}
    order_counts = {"buy": 0, "sell": 0}
    for item in _list_or_empty(trading_plan.get("orders")):
        order = _dict_or_empty(item)
        action = str(
            order.get("action") or order.get("action_type") or order.get("side") or ""
        ).lower()
        symbol = str(order.get("symbol") or order.get("asset_id") or "").strip()
        quantity = _finite_float(order.get("quantity"))
        if action not in order_symbols or not symbol or quantity is None or quantity <= 0:
            continue
        order_counts[action] += 1
        order_symbols[action].add(symbol)

    target_rows: dict[str, JsonDict] = {}
    for raw in _list_or_empty(target_portfolio.get("portfolio_targets")):
        row = _dict_or_empty(raw)
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            target_rows[symbol] = row

    target_decision_facts = [
        _decision_fact(symbol, target) for symbol, target in sorted(target_rows.items())
    ]
    buy_target_facts = [
        _decision_fact(symbol, _dict_or_empty(target_rows.get(symbol)))
        for symbol in sorted(order_symbols["buy"])
    ]
    positive_target_symbols = sorted(
        symbol
        for symbol, row in target_rows.items()
        if (_finite_float(row.get("target_position_account")) or 0.0) > 0.0
    )

    referenced_external_indexes: set[int] = set()
    reference_fields = (
        "evidence_refs",
        "supporting_evidence_refs",
        "opposing_evidence_refs",
        "invalidation_evidence_refs",
        "cash_comparison_evidence_refs",
    )
    for fact in target_decision_facts:
        for field in reference_fields:
            for ref in _list_or_empty(fact.get(field)):
                ref_text = str(ref)
                if not ref_text.startswith("/external_evidence/"):
                    continue
                index_text = ref_text.removeprefix("/external_evidence/").split(
                    "/", 1
                )[0]
                try:
                    referenced_external_indexes.add(int(index_text))
                except ValueError:
                    continue

    external_evidence = _list_or_empty(response.get("external_evidence"))
    adopted_external_evidence = [
        {"index": index, **fact}
        for index, raw in enumerate(external_evidence)
        if (fact := _dict_or_empty(raw))
    ]
    referenced_external_evidence: JsonRows = []
    for index in sorted(referenced_external_indexes):
        if 0 <= index < len(external_evidence):
            fact = _dict_or_empty(external_evidence[index])
            referenced_external_evidence.append({"index": index, **fact})

    missing_prices = sorted(
        str(row["symbol"])
        for row in buy_target_facts
        if _finite_float(row.get("comfortable_buy_price")) is None
    )
    seat_raw_change_symbols: JsonDict = {}
    compact_model_input = _dict_or_empty(
        _dict_or_empty(compact_request).get("model_input")
    )
    compact_traders = _dict_or_empty(compact_model_input.get("traders"))
    response_traders = _dict_or_empty(response.get("decisions_by_trader"))
    for trader in _TRADERS:
        raw_rows = _list_or_empty(
            _dict_or_empty(compact_traders.get(trader)).get(
                "policy_raw_target_rows"
            )
        )
        ai_rows = _list_or_empty(
            _dict_or_empty(response_traders.get(trader)).get("targets")
        )
        raw_targets = {
            str(row.get("symbol") or "").strip(): _finite_float(
                row.get("rl_target_position_seat_local")
            )
            for raw in raw_rows
            if (row := _dict_or_empty(raw))
            and str(row.get("symbol") or "").strip()
        }
        ai_targets = {
            str(row.get("symbol") or "").strip(): _finite_float(
                row.get("target_position_seat_local")
            )
            for raw in ai_rows
            if (row := _dict_or_empty(raw))
            and str(row.get("symbol") or "").strip()
        }
        seat_raw_change_symbols[trader] = sorted(
            symbol
            for symbol in set(raw_targets) | set(ai_targets)
            if raw_targets.get(symbol, 0.0) is not None
            and ai_targets.get(symbol, 0.0) is not None
            and abs(
                float(raw_targets.get(symbol, 0.0) or 0.0)
                - float(ai_targets.get(symbol, 0.0) or 0.0)
            )
            > 1e-12
        )

    return {
        "status": "facts_available",
        "positive_target_symbol_count": len(positive_target_symbols),
        "positive_target_symbols": positive_target_symbols,
        "buy_order_count": order_counts["buy"],
        "buy_order_symbols": sorted(order_symbols["buy"]),
        "sell_order_count": order_counts["sell"],
        "sell_order_symbols": sorted(order_symbols["sell"]),
        "comfortable_price_missing_buy_symbols": missing_prices,
        "target_decision_facts": target_decision_facts,
        "buy_target_facts": buy_target_facts,
        "adopted_external_evidence": adopted_external_evidence,
        "referenced_external_evidence": referenced_external_evidence,
        "seat_raw_change_symbols_by_trader": seat_raw_change_symbols,
    }


def _portfolio_sources_by_symbol(
    decision_quality: Mapping[str, object],
) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for raw in _list_or_empty(decision_quality.get("target_decision_facts")):
        row = _dict_or_empty(raw)
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        result[symbol] = {
            str(item).strip()
            for item in _list_or_empty(row.get("source_traders"))
            if str(item).strip() in _TRADERS
        }
    return result
