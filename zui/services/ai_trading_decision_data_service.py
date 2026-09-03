"""
文件路径：zui/services/ai_trading_decision_data_service.py
文件名：ai_trading_decision_data_service.py
文件职责：按页面精确日期解析 validated A 轨 AI 业务目标和技术差异，只读且不跨日回退。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zui.services.ai_trading_decision_read_model import (
    build_ai_trading_decision_technical_difference_view_model,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

DEFAULT_AI_POLICY_PATH = Path("config/ai_trading_decision_policy.json")
DEFAULT_AI_RESEARCH_ROOT = Path("ai_trading/runtime")

_TRADERS = tuple(str(value) for value in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_REQUEST_ID_PATTERN = re.compile(r"^atd_[0-9a-f]{32}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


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


def _string_list(value: object) -> list[str] | None:
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return None
    return [str(item) for item in value]


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _content_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _valid_iso_date(value: str) -> bool:
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _unavailable(*, as_of_date: str, blockers: list[str]) -> JsonDict:
    return {
        "status": "unavailable",
        "enabled": False,
        "as_of_date": as_of_date,
        "research_only": True,
        "blockers": sorted(set(blockers)),
        "target_rows": [],
        "technical_difference": {},
        "source_paths": {},
    }


def _resolve_fallback_selection_status(
    *,
    as_of_date: str,
    research_root: Path,
) -> JsonDict | None:
    """Return an explicit no-AI status when this date sealed a fallback plan.

    A fallback is useful for continuity and for an intention-to-treat
    comparison, but it is not a validated AI decision.  Keep this read-only
    resolver deliberately small: it reads only the immutable A selection
    receipts and never attempts to reinterpret the fallback plan as an AI
    target.
    """
    selection_root = research_root / "execution_selections" / "A"
    if not selection_root.is_dir():
        return None
    matches: list[tuple[Path, JsonDict]] = []
    for path in sorted(selection_root.glob("*.json")):
        payload = _read_json_dict(path)
        if payload is None:
            continue
        if (
            str(payload.get("plan_date") or "") == as_of_date
            and str(payload.get("selection_source") or "") == "fallback"
            and str(payload.get("track_id") or "") == "A"
            and payload.get("research_only") is True
            and payload.get("immutable") is True
        ):
            matches.append((path, payload))
    if not matches:
        return None
    if len(matches) > 1:
        return _unavailable(
            as_of_date=as_of_date,
            blockers=["ai_fallback_selection_conflict"],
        )
    path, payload = matches[0]
    return {
        "status": "fallback",
        "enabled": False,
        "as_of_date": as_of_date,
        "research_only": True,
        "selection_source": "fallback",
        "ai_call_valid": False,
        "fallback_used": True,
        "blockers": ["ai_call_not_validated_fallback_used"],
        "target_rows": [],
        "technical_difference": {},
        "source_paths": {"execution_selection": path.as_posix()},
        "execution_date": payload.get("execution_date"),
        "request_id": payload.get("request_id"),
    }


def _load_enabled_policy(path: Path) -> tuple[JsonDict | None, list[str]]:
    policy = _read_json_dict(path)
    if policy is None:
        return None, ["ai_policy_missing_or_invalid"]
    if policy.get("enabled") is not True:
        return None, ["ai_policy_disabled"]
    if str(policy.get("schema_version") or "") != "ai_trading_decision_policy_v3":
        return None, ["ai_policy_schema_invalid"]
    if not str(policy.get("policy_version") or "").strip():
        return None, ["ai_policy_version_missing"]
    return policy, []


def _outbox_compact_request(
    *,
    path: Path,
    request_id: str,
    as_of_date: str,
    fingerprint: str,
    expected_outbox_sha256: str,
) -> tuple[JsonDict | None, list[str]]:
    envelope = _read_json_dict(path)
    if envelope is None:
        return None, ["ai_outbox_missing_or_invalid"]
    errors: list[str] = []
    recorded_digest = str(envelope.get("outbox_sha256") or "")
    without_digest = dict(envelope)
    without_digest.pop("outbox_sha256", None)
    if not _SHA256_PATTERN.fullmatch(recorded_digest) or recorded_digest != _content_digest(
        without_digest
    ):
        errors.append("ai_outbox_digest_invalid")
    if (
        not _SHA256_PATTERN.fullmatch(expected_outbox_sha256)
        or recorded_digest != expected_outbox_sha256
    ):
        errors.append("ai_manifest_outbox_digest_mismatch")
    if str(envelope.get("request_id") or "") != request_id:
        errors.append("ai_outbox_request_id_mismatch")
    if str(envelope.get("as_of_date") or "") != as_of_date:
        errors.append("ai_outbox_as_of_date_mismatch")
    if str(envelope.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_outbox_fingerprint_mismatch")
    compact = _dict_or_empty(envelope.get("compact_request"))
    clock = _dict_or_empty(compact.get("decision_clock"))
    if str(compact.get("status") or "") != "ready":
        errors.append("ai_compact_request_not_ready")
    if compact.get("research_only") is not True or str(compact.get("track_id") or "") != "A":
        errors.append("ai_compact_request_boundary_invalid")
    if str(clock.get("as_of_date") or "") != as_of_date:
        errors.append("ai_compact_request_as_of_date_mismatch")
    if str(compact.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_compact_request_fingerprint_mismatch")
    return (None, errors) if errors else (compact, [])


def _build_target_rows(target: Mapping[str, object]) -> tuple[JsonRows, list[str]]:
    errors: list[str] = []
    result: JsonRows = []
    seats = _dict_or_empty(target.get("seats"))
    if set(seats) != set(_TRADERS):
        return [], ["ai_target_trader_coverage_invalid"]
    for trader in _TRADERS:
        seat = _dict_or_empty(seats.get(trader))
        source = str(seat.get("decision_source") or "")
        status = str(seat.get("status") or "")
        rejection_reasons = _string_list(seat.get("rejection_reasons"))
        rows = _mapping_rows(seat.get("targets"))
        if rejection_reasons is None or rows is None:
            errors.append(f"ai_target_seat_invalid:{trader}")
            continue
        observed: set[str] = set()
        for index, row in enumerate(rows):
            symbol = str(row.get("symbol") or "").strip()
            position = _finite_number(row.get("target_position_seat_local"))
            if (
                not symbol
                or symbol in observed
                or position is None
                or not 0.0 <= position <= 1.0
            ):
                errors.append(f"ai_target_row_invalid:{trader}:{index}")
                continue
            observed.add(symbol)
            result.append(
                {
                    "trader": trader,
                    "symbol": symbol,
                    "target_position_seat_local": position,
                    "compiler_status": status,
                    "decision_source": source,
                    "not_adopted_reasons": list(rejection_reasons),
                }
            )
    return result, errors


def _resolve_candidate(
    *,
    candidate_dir: Path,
    as_of_date: str,
    policy: Mapping[str, object],
    research_root: Path,
    formal_plan: Mapping[str, object],
) -> tuple[JsonDict | None, list[str]]:
    request_id = candidate_dir.name
    if not _REQUEST_ID_PATTERN.fullmatch(request_id):
        return None, ["ai_request_id_invalid"]
    manifest_path = candidate_dir / "manifest.json"
    target_path = candidate_dir / "target_portfolio.json"
    response_path = candidate_dir / "response.validated.json"
    validator_receipt_path = research_root / "inbox" / request_id / "validator_receipt.json"
    manifest = _read_json_dict(manifest_path)
    target = _read_json_dict(target_path)
    response = _read_json_dict(response_path)
    validator_receipt = _read_json_dict(validator_receipt_path)
    if manifest is None or target is None or response is None:
        return None, ["ai_validated_bundle_missing_or_invalid"]

    errors: list[str] = []
    if str(manifest.get("schema_version") or "") != "ai_trading_decision_research_manifest_v1":
        errors.append("ai_manifest_schema_invalid")
    if str(manifest.get("status") or "") != "validated" or manifest.get("research_only") is not True:
        errors.append("ai_manifest_not_validated_research")
    if str(manifest.get("request_id") or "") != request_id:
        errors.append("ai_manifest_request_id_mismatch")
    if str(manifest.get("as_of_date") or "") != as_of_date:
        errors.append("ai_manifest_as_of_date_mismatch")
    if str(manifest.get("policy_version") or "") != str(policy.get("policy_version") or ""):
        errors.append("ai_manifest_policy_version_mismatch")
    if str(manifest.get("target_portfolio_sha256") or "") != _content_digest(target):
        errors.append("ai_target_digest_mismatch")
    if str(manifest.get("response_sha256") or "") != _content_digest(response):
        errors.append("ai_response_digest_mismatch")

    fingerprint = str(manifest.get("ai_input_fingerprint") or "")
    manifest_outbox_sha256 = str(manifest.get("outbox_sha256") or "")
    if not _SHA256_PATTERN.fullmatch(fingerprint):
        errors.append("ai_manifest_fingerprint_invalid")
    if not _SHA256_PATTERN.fullmatch(manifest_outbox_sha256):
        errors.append("ai_manifest_outbox_digest_invalid")
    if str(target.get("schema_version") or "") != "ai_research_target_plan_v1":
        errors.append("ai_target_schema_invalid")
    if str(target.get("track_id") or "") != "A" or target.get("research_only") is not True:
        errors.append("ai_target_boundary_invalid")
    if str(target.get("status") or "") not in {"ready", "partial"}:
        errors.append("ai_target_status_not_displayable")
    target_clock = _dict_or_empty(target.get("decision_clock"))
    if str(target_clock.get("as_of_date") or "") != as_of_date:
        errors.append("ai_target_as_of_date_mismatch")
    if str(target.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_target_fingerprint_mismatch")
    if str(response.get("ai_input_fingerprint") or "") != fingerprint:
        errors.append("ai_response_fingerprint_mismatch")
    if validator_receipt is None:
        errors.append("ai_validator_receipt_missing_or_invalid")
    else:
        if str(validator_receipt.get("status") or "") != "validated":
            errors.append("ai_validator_receipt_not_validated")
        if str(validator_receipt.get("request_id") or "") != request_id:
            errors.append("ai_validator_receipt_request_id_mismatch")
    if errors:
        return None, errors

    compact, outbox_errors = _outbox_compact_request(
        path=research_root / "outbox" / f"{request_id}.json",
        request_id=request_id,
        as_of_date=as_of_date,
        fingerprint=fingerprint,
        expected_outbox_sha256=manifest_outbox_sha256,
    )
    if compact is None:
        return None, outbox_errors
    technical = build_ai_trading_decision_technical_difference_view_model(
        formal_plan=formal_plan,
        compact_request=compact,
        validated_ai_response=response,
        compiler_target=target,
    )
    if str(technical.get("status") or "") != "ready":
        blockers = _string_list(technical.get("blockers")) or []
        return None, ["ai_technical_difference_unavailable", *blockers]
    target_rows, target_errors = _build_target_rows(target)
    if target_errors:
        return None, target_errors
    return {
        "status": "ready",
        "enabled": True,
        "as_of_date": as_of_date,
        "request_id": request_id,
        "research_only": True,
        "policy_version": policy.get("policy_version"),
        "validated_at": manifest.get("validated_at"),
        "ai_input_fingerprint": fingerprint,
        "diagnostics": _dict_or_empty(target.get("diagnostics")),
        "target_rows": target_rows,
        "technical_difference": technical,
        "source_paths": {
            "manifest": manifest_path.as_posix(),
            "target": target_path.as_posix(),
            "response": response_path.as_posix(),
        },
    }, []


def resolve_ai_trading_decision_research_view_for_date(
    *,
    as_of_date: str,
    formal_plan: Mapping[str, object],
    policy_path: str | Path = DEFAULT_AI_POLICY_PATH,
    research_root: str | Path = DEFAULT_AI_RESEARCH_ROOT,
) -> JsonDict:
    """Resolve one exact-date validated A view; never use a latest or cross-date fallback."""
    requested_date = str(as_of_date or "").strip()
    if not _valid_iso_date(requested_date):
        return _unavailable(as_of_date=requested_date, blockers=["ai_as_of_date_invalid"])
    policy, policy_errors = _load_enabled_policy(Path(policy_path))
    if policy is None:
        return _unavailable(as_of_date=requested_date, blockers=policy_errors)
    formal_metadata = _dict_or_empty(formal_plan.get("plan_metadata"))
    if str(formal_metadata.get("as_of_date") or "") != requested_date:
        return _unavailable(
            as_of_date=requested_date,
            blockers=["formal_plan_as_of_date_mismatch"],
        )

    root = Path(research_root)
    fallback = _resolve_fallback_selection_status(
        as_of_date=requested_date,
        research_root=root,
    )
    date_root = root / "history" / requested_date
    if not date_root.is_dir():
        if fallback is not None:
            return fallback
        return _unavailable(
            as_of_date=requested_date,
            blockers=["ai_exact_date_history_missing"],
        )
    candidates: list[JsonDict] = []
    observed_errors: list[str] = []
    for candidate_dir in sorted(path for path in date_root.iterdir() if path.is_dir()):
        candidate, errors = _resolve_candidate(
            candidate_dir=candidate_dir,
            as_of_date=requested_date,
            policy=policy,
            research_root=root,
            formal_plan=formal_plan,
        )
        if candidate is not None:
            candidates.append(candidate)
        else:
            observed_errors.extend(errors)
    if not candidates:
        if fallback is not None:
            return fallback
        return _unavailable(
            as_of_date=requested_date,
            blockers=observed_errors or ["ai_exact_date_validated_target_missing"],
        )
    candidates.sort(
        key=lambda item: (
            str(item.get("validated_at") or ""),
            str(item.get("request_id") or ""),
        )
    )
    return candidates[-1]


__all__ = [
    "DEFAULT_AI_POLICY_PATH",
    "DEFAULT_AI_RESEARCH_ROOT",
    "resolve_ai_trading_decision_research_view_for_date",
]
