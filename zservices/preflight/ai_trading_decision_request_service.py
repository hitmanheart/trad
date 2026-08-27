"""
文件路径：zservices/preflight/ai_trading_decision_request_service.py
文件名：ai_trading_decision_request_service.py
主要功能/职责：
- 只读构建 research-only AI 组合决策 compact request。
- 统一决策时钟、上游内容身份、输入就绪检查与模型可见字段白名单。
- 不调用 replay runner，不写 outbox/inbox，不接入正式计划、订单、账户或 registry。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zservices.accounting.account_snapshot_service import (
    ACCOUNT_EVENT_ORDERING_SEMANTICS,
    SEAT_POSITION_ORDERING_SEMANTICS,
)
from zservices.trading.calendar_service import get_calendar_service
from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS
from zservices.trading.production_aligned_replay_account_timeline import (
    validate_rolling_research_account_snapshot_provenance,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_INPUT_SCHEMA_VERSION = "ai_trading_decision_input_v1"
AI_REQUEST_SCHEMA_VERSION = "ai_trading_decision_compact_request_v1"
AI_INPUT_ALLOWLIST_VERSION = "ai_trading_decision_model_input_allowlist_v3"
AI_TRACK_ID = "A"

_MARKET_ENV_FIELDS: tuple[str, ...] = (
    "as_of_date",
    "index_symbol",
    "probability_direction_top1",
    "probability_direction_confidence",
    "probability_direction_top2_margin",
    "probability_volatility_top1",
    "probability_volatility_confidence",
    "probability_volatility_top2_margin",
    "probability_combined_state",
    "probability_combined_confidence",
    "probability_combined_margin",
    "probability_axis_uncertain",
    "volatility_state",
    "trend_direction",
    "trend_strength",
    "model_version",
)
_MARKET_BREADTH_FIELDS: tuple[str, ...] = (
    "as_of_date",
    "breadth",
    "down_breadth",
    "net_breadth",
    "breadth_3d_avg",
    "breadth_5d_avg",
    "breadth_3d_trend",
    "breadth_5d_trend",
    "health_state",
)
_RAW_TARGET_FIELDS: tuple[str, ...] = (
    "symbol",
    "slot_index",
    "rl_target_position_seat_local",
    "rl_current_position_seat_local",
    "seat_to_account_position_scale",
    "action_hint",
    "confidence",
    "effective_selection_score",
    "has_position",
    "sellable_shares",
    "locked_shares_today",
    "avg_cost",
)
_ACCOUNT_POSITION_FIELDS: tuple[str, ...] = (
    "shares_total",
    "sellable_shares",
    "locked_shares_today",
    "avg_cost",
    "last_price",
    "market_value",
)
_STYLE_PROFILE_FIELDS: tuple[str, ...] = (
    "facts_only",
    "trader_type",
    "style_goal",
    "turnover_bias",
    "exploration_bias",
    "buy_step_ratio",
    "continue_stage1_scale",
    "continue_stage2_scale",
    "stage1_pool_strategy",
    "stage2_pool_strategy",
)
_FORBIDDEN_MODEL_INPUT_KEYS: frozenset[str] = frozenset(
    {
        "formal_target",
        "formal_targets",
        "orders",
        "trading_plan",
        "team_gate",
        "position_sizing",
        "future_outcome",
        "future_outcomes",
        "cloud_review",
        "ai_response",
    }
)
_MODEL_INPUT_KEYS = frozenset(
    {"decision_context", "market", "execution_contract", "traders", "evidence_gaps"}
)
_DECISION_CONTEXT_KEYS = frozenset({"as_of_date", "decision_cutoff", "execution_date"})
_MARKET_KEYS = frozenset({"market_env", "market_breadth"})
_MARKET_BREADTH_CROSSCHECK_KEYS = frozenset(
    {
        "signal",
        "risk_note",
        "index_direction",
        "sector_direction",
        "stock_direction",
        "sector_breadth_ratio",
    }
)
_EXECUTION_CONTRACT_KEYS = frozenset(
    {
        "cost_model",
        "execution_semantics",
        "account_event_ordering_semantics",
        "seat_position_ordering_semantics",
    }
)
_COST_MODEL_KEYS = frozenset(
    {"model_id", "commission", "slippage", "transaction_cost_rate"}
)
_TRADER_INPUT_KEYS = frozenset(
    {
        "selector_topn",
        "policy_raw_target_rows",
        "account",
        "eligible_symbols",
        "style_profile",
    }
)
_SELECTOR_TOPN_KEYS = frozenset({"symbol", "score"})
_ACCOUNT_KEYS = frozenset({"cash", "positions"})
_STYLE_PROFILE_KEYS = frozenset(_STYLE_PROFILE_FIELDS)


class TradingCalendarLike(Protocol):
    def get_trading_dates(
        self,
        start_date: str,
        end_date: str,
    ) -> list[str]: ...


class AccountSnapshotValidatorLike(Protocol):
    def validate_snapshot_provenance(
        self,
        *,
        snapshot: Mapping[str, object],
        as_of_date: str,
        require_provenance: bool = False,
    ) -> str | None: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _read_json_dict(path: Path) -> JsonDict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return dict(value) if isinstance(value, dict) else None


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _content_digest(value: object) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _project_path(raw_path: object, *, project_root: Path) -> Path | None:
    text = str(raw_path or "").strip().replace("\\", "/")
    if not text:
        return None
    if text == "/app":
        return project_root
    if text.startswith("/app/"):
        return project_root / text[len("/app/") :]
    candidate = Path(text)
    return candidate if candidate.is_absolute() else project_root / candidate


def _path_label(path: Path, *, project_root: Path) -> str:
    try:
        return path.resolve().relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _select_fields(value: Mapping[str, object], fields: tuple[str, ...]) -> JsonDict:
    return {field: value.get(field) for field in fields if field in value}


def _parse_aware_datetime(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _resolve_next_trading_day(
    *,
    as_of_date: str,
    calendar_service: TradingCalendarLike,
) -> str | None:
    try:
        current = date.fromisoformat(as_of_date)
    except ValueError:
        return None
    start = (current + timedelta(days=1)).isoformat()
    end = (current + timedelta(days=31)).isoformat()
    try:
        candidates = calendar_service.get_trading_dates(start, end)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    valid: list[str] = []
    for candidate in candidates:
        text = str(candidate).strip()
        try:
            parsed = date.fromisoformat(text)
        except ValueError:
            continue
        if parsed > current:
            valid.append(parsed.isoformat())
    return min(valid) if valid else None


def resolve_ai_decision_clock(
    *,
    plan_payload: Mapping[str, object],
    selector_snapshot: Mapping[str, object],
    calendar_service: TradingCalendarLike | None = None,
) -> JsonDict:
    """Resolve one fail-closed clock for all four A-track seats."""
    blockers: list[str] = []
    metadata = _dict_or_empty(plan_payload.get("plan_metadata"))
    plan_day = str(metadata.get("as_of_date") or "").strip()
    selector_day = str(selector_snapshot.get("as_of_date") or "").strip()
    try:
        _ = date.fromisoformat(plan_day)
    except ValueError:
        blockers.append("formal_plan_as_of_date_invalid")
    if selector_day != plan_day:
        blockers.append("selector_snapshot_as_of_date_mismatch")
    cutoff = _parse_aware_datetime(metadata.get("generated_at"))
    if cutoff is None:
        blockers.append("formal_plan_decision_cutoff_invalid")
    elif cutoff.date().isoformat() != plan_day:
        blockers.append("formal_plan_decision_cutoff_date_mismatch")

    resolved_calendar = calendar_service
    if resolved_calendar is None:
        try:
            resolved_calendar = get_calendar_service()
        except RuntimeError:
            blockers.append("trading_calendar_service_unavailable")
    execution_date = (
        _resolve_next_trading_day(as_of_date=plan_day, calendar_service=resolved_calendar)
        if resolved_calendar is not None and plan_day
        else None
    )
    if execution_date is None:
        blockers.append("next_trading_day_unavailable")
    return {
        "status": "ready" if not blockers else "unavailable",
        "as_of_date": plan_day,
        "decision_cutoff": cutoff.isoformat() if cutoff is not None else "",
        "execution_date": execution_date or "",
        "timezone_semantics": "explicit_offset_from_formal_plan_generated_at",
        "blockers": sorted(set(blockers)),
    }


def _identity_for_file(path: Path | None, *, project_root: Path) -> JsonDict:
    if path is None or not path.is_file():
        return {
            "status": "missing",
            "path": _path_label(path, project_root=project_root) if path is not None else "",
            "content_digest": "",
        }
    try:
        digest = _file_digest(path)
    except OSError:
        return {
            "status": "error",
            "path": _path_label(path, project_root=project_root),
            "content_digest": "",
        }
    return {
        "status": "ok",
        "path": _path_label(path, project_root=project_root),
        "content_digest": digest,
    }


def _build_selector_identity_refs(
    *,
    selector_snapshot: Mapping[str, object],
    selector_path: Path,
    project_root: Path,
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    snapshot_identity = _identity_for_file(selector_path, project_root=project_root)
    if str(snapshot_identity.get("status") or "") != "ok":
        blockers.append("canonical_selector_snapshot_digest_missing")
    by_trader = _dict_or_empty(selector_snapshot.get("stock_selection_by_trader"))
    trader_refs: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        row = _dict_or_empty(by_trader.get(trader))
        diagnostics = _dict_or_empty(row.get("diagnostics"))
        model_path = _project_path(diagnostics.get("model_path"), project_root=project_root)
        model_identity = _identity_for_file(model_path, project_root=project_root)
        if not row:
            blockers.append(f"selector_identity_missing:{trader}")
        if not str(row.get("stock_selector_version_id") or "").strip():
            blockers.append(f"selector_version_identity_missing:{trader}")
        if not str(row.get("feature_scope_signature") or "").strip():
            blockers.append(f"selector_feature_scope_identity_missing:{trader}")
        if str(model_identity.get("status") or "") != "ok":
            blockers.append(f"selector_model_content_identity_missing:{trader}")
        trader_refs[str(trader)] = {
            "stock_selector_version_id": str(row.get("stock_selector_version_id") or ""),
            "feature_scope_signature": str(row.get("feature_scope_signature") or ""),
            "label_version": str(diagnostics.get("label_version") or ""),
            "model_content_digest": str(model_identity.get("content_digest") or ""),
        }
    manifest_path = _project_path(
        selector_snapshot.get("stock_selector_manifest_path"),
        project_root=project_root,
    )
    manifest_identity = _identity_for_file(manifest_path, project_root=project_root)
    if str(manifest_identity.get("status") or "") != "ok":
        blockers.append("selector_manifest_content_identity_missing")
    return (
        {
            "snapshot_content_digest": str(snapshot_identity.get("content_digest") or ""),
            "snapshot_schema_version": str(selector_snapshot.get("snapshot_schema_version") or ""),
            "candidate_generation_version_id": str(
                selector_snapshot.get("candidate_generation_version_id") or ""
            ),
            "manifest_content_digest": str(manifest_identity.get("content_digest") or ""),
            "by_trader": trader_refs,
        },
        blockers,
    )


def _build_rl_identity_refs(
    *,
    plan_payload: Mapping[str, object],
    project_root: Path,
) -> tuple[JsonDict, JsonDict, list[str]]:
    blockers: list[str] = []
    metadata = _dict_or_empty(plan_payload.get("plan_metadata"))
    runtime = _dict_or_empty(metadata.get("rl_runtime"))
    incumbents = _dict_or_empty(runtime.get("incumbents_by_trader"))
    per_trader = _dict_or_empty(_dict_or_empty(plan_payload.get("diagnostics")).get("per_trader"))
    trader_refs: JsonDict = {}
    style_profiles: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        identity = _dict_or_empty(incumbents.get(trader))
        serving = _dict_or_empty(_dict_or_empty(per_trader.get(trader)).get("rl_serving_summary"))
        artifact_id = str(identity.get("artifact_id") or "").strip()
        manifest_path = _project_path(identity.get("manifest_path"), project_root=project_root)
        manifest_payload = _read_json_dict(manifest_path) if manifest_path is not None else None
        manifest_identity = _identity_for_file(manifest_path, project_root=project_root)
        model_identity = _identity_for_file(
            project_root / "models" / "models" / f"{artifact_id}.zip" if artifact_id else None,
            project_root=project_root,
        )
        metadata_identity = _identity_for_file(
            project_root / "models" / "metadata" / f"{artifact_id}.json" if artifact_id else None,
            project_root=project_root,
        )
        expected_serving_artifact = str(
            serving.get("rl_artifact_id") or serving.get("artifact_id") or ""
        ).strip()
        if not identity:
            blockers.append(f"rl_incumbent_identity_missing:{trader}")
        if not artifact_id or not str(identity.get("run_id") or "").strip():
            blockers.append(f"rl_incumbent_artifact_identity_missing:{trader}")
        if expected_serving_artifact != artifact_id:
            blockers.append(f"rl_serving_artifact_identity_mismatch:{trader}")
        for kind, content_identity in (
            ("manifest", manifest_identity),
            ("model", model_identity),
            ("metadata", metadata_identity),
        ):
            if str(content_identity.get("status") or "") != "ok":
                blockers.append(f"rl_{kind}_content_identity_missing:{trader}")
        signature_digest = str(identity.get("signature_digest") or "").strip()
        if not signature_digest or signature_digest == "unknown":
            blockers.append(f"rl_signature_digest_missing:{trader}")
        manifest_metadata = _dict_or_empty(_dict_or_empty(manifest_payload).get("metadata"))
        raw_style_profile = _dict_or_empty(manifest_metadata.get("trader_style_profile"))
        style_profile = _select_fields(raw_style_profile, _STYLE_PROFILE_FIELDS)
        if (
            set(style_profile) != set(_STYLE_PROFILE_FIELDS)
            or style_profile.get("facts_only") is not True
            or str(style_profile.get("trader_type") or "") != str(trader)
            or not str(style_profile.get("style_goal") or "").strip()
            or not str(style_profile.get("turnover_bias") or "").strip()
            or not str(style_profile.get("exploration_bias") or "").strip()
            or not str(style_profile.get("stage1_pool_strategy") or "").strip()
            or not str(style_profile.get("stage2_pool_strategy") or "").strip()
            or any(
                _finite_number(style_profile.get(field)) is None
                for field in (
                    "buy_step_ratio",
                    "continue_stage1_scale",
                    "continue_stage2_scale",
                )
            )
        ):
            blockers.append(f"rl_trader_style_profile_missing_or_invalid:{trader}")
        style_profiles[str(trader)] = style_profile
        trader_refs[str(trader)] = {
            "artifact_id": artifact_id,
            "run_id": str(identity.get("run_id") or ""),
            "signature_digest": signature_digest,
            "manifest_content_digest": str(manifest_identity.get("content_digest") or ""),
            "model_content_digest": str(model_identity.get("content_digest") or ""),
            "metadata_content_digest": str(metadata_identity.get("content_digest") or ""),
        }
    contract_version = str(runtime.get("incumbent_identity_contract_version") or "")
    if contract_version != "rl_incumbent_identity_v1":
        blockers.append("rl_incumbent_identity_contract_invalid")
    return (
        {
            "identity_contract_version": contract_version,
            "by_trader": trader_refs,
        },
        style_profiles,
        blockers,
    )


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _build_account_input(
    *,
    account_snapshot: Mapping[str, object],
    account_snapshot_path: Path,
    account_root: Path,
    project_root: Path,
    as_of_date: str,
    validator: AccountSnapshotValidatorLike | None,
) -> tuple[JsonDict, JsonDict, list[str]]:
    blockers: list[str] = []
    try:
        resolved_root = account_root.resolve(strict=False)
        resolved_snapshot = account_snapshot_path.resolve(strict=False)
        resolved_history_root = (account_root / "account_snapshot_history").resolve(
            strict=False
        )
        resolved_formal_root = (project_root / "runtime_data" / "accounting").resolve(
            strict=False
        )
    except (OSError, RuntimeError):
        blockers.append("a_track_account_path_unresolvable")
        resolved_root = account_root
        resolved_snapshot = account_snapshot_path
        resolved_history_root = account_root / "account_snapshot_history"
        resolved_formal_root = project_root / "runtime_data" / "accounting"
    if resolved_root == resolved_formal_root or resolved_formal_root in resolved_root.parents:
        blockers.append("a_track_formal_account_root_forbidden")
    if (
        resolved_snapshot == resolved_history_root
        or resolved_history_root not in resolved_snapshot.parents
    ):
        blockers.append("a_track_account_snapshot_outside_history_root")

    epoch_path = account_root / "account_epoch.json"
    epoch = _read_json_dict(epoch_path)
    epoch_identity = _identity_for_file(epoch_path, project_root=project_root)
    snapshot_identity = _identity_for_file(account_snapshot_path, project_root=project_root)
    epoch_id = str(_dict_or_empty(epoch).get("epoch_id") or "").strip()
    seed_state_digest = str(_dict_or_empty(epoch).get("seed_state_digest") or "").strip()
    if (
        epoch is None
        or epoch.get("research_only") is not True
        or str(epoch.get("lane_id") or "") != AI_TRACK_ID
        or not epoch_id
        or not seed_state_digest
    ):
        blockers.append("a_track_account_epoch_identity_invalid")
    if str(epoch_identity.get("status") or "") != "ok":
        blockers.append("a_track_account_epoch_content_identity_missing")
    if str(snapshot_identity.get("status") or "") != "ok":
        blockers.append("a_track_account_snapshot_content_identity_missing")
    if str(account_snapshot.get("as_of_date") or "") != as_of_date:
        blockers.append("a_track_account_snapshot_as_of_date_mismatch")
    if str(account_snapshot.get("epoch_id") or "") != epoch_id:
        blockers.append("a_track_account_snapshot_epoch_mismatch")
    snapshot_evidence = _dict_or_empty(account_snapshot.get("evidence"))
    if snapshot_evidence:
        if snapshot_evidence.get("research_only") is not True:
            blockers.append("a_track_account_snapshot_research_boundary_invalid")
        evidence_lane = str(snapshot_evidence.get("lane_id") or "").strip()
        if evidence_lane and evidence_lane != AI_TRACK_ID:
            blockers.append("a_track_account_snapshot_lane_mismatch")
        evidence_seed = str(snapshot_evidence.get("seed_state_digest") or "").strip()
        if evidence_seed and evidence_seed != seed_state_digest:
            blockers.append("a_track_account_snapshot_seed_mismatch")

    if validator is None:
        failure = validate_rolling_research_account_snapshot_provenance(
            account_root=account_root,
            snapshot=account_snapshot,
            as_of_date=as_of_date,
            lane_id=AI_TRACK_ID,
        )
    else:
        failure = validator.validate_snapshot_provenance(
            snapshot=account_snapshot,
            as_of_date=as_of_date,
            require_provenance=True,
        )
    if failure:
        blockers.append(str(failure))
    if str(account_snapshot.get("status") or "") != "ok":
        blockers.append("account_snapshot_status_not_ok")
    seats = _dict_or_empty(account_snapshot.get("seats"))
    seat_inputs: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        seat = _dict_or_empty(seats.get(trader))
        cash = _finite_number(seat.get("cash"))
        if cash is None or cash < 0.0:
            blockers.append(f"account_seat_cash_invalid:{trader}")
        positions = _dict_or_empty(seat.get("positions"))
        position_rows: JsonRows = []
        for symbol, raw_position in sorted(positions.items()):
            row = _dict_or_empty(raw_position)
            position_rows.append(
                {
                    "symbol": str(symbol),
                    **_select_fields(row, _ACCOUNT_POSITION_FIELDS),
                }
            )
        seat_inputs[str(trader)] = {
            "cash": cash if cash is not None else 0.0,
            "positions": position_rows,
        }
    identity = {
        "track_id": AI_TRACK_ID,
        "lane_id": AI_TRACK_ID,
        "research_only": True,
        "state_mode": "continuous_research_account",
        "account_root": _path_label(account_root, project_root=project_root),
        "account_snapshot_path": _path_label(
            account_snapshot_path,
            project_root=project_root,
        ),
        "epoch_id": epoch_id,
        "seed_state_digest": seed_state_digest,
        "epoch_content_digest": str(epoch_identity.get("content_digest") or ""),
        "snapshot_content_digest": str(snapshot_identity.get("content_digest") or ""),
        "source_event_count": account_snapshot.get("source_event_count"),
        "source_events_sha256": str(account_snapshot.get("source_events_sha256") or ""),
        "seat_state_content_digest": _content_digest(seat_inputs),
    }
    if not identity["source_events_sha256"]:
        blockers.append("account_snapshot_identity_missing")
    return seat_inputs, identity, blockers


def build_ai_trading_decision_account_input(
    *,
    project_root: str | Path,
    a_track_account_root: str | Path,
    a_track_account_snapshot_path: str | Path,
    as_of_date: str,
    account_snapshot_validator: AccountSnapshotValidatorLike | None = None,
) -> tuple[JsonDict, JsonDict, list[str]]:
    """Load one exact-date A account snapshot and reuse the compact-request identity rules."""
    root = Path(project_root)
    account_root = _project_path(a_track_account_root, project_root=root)
    account_snapshot_path = _project_path(
        a_track_account_snapshot_path,
        project_root=root,
    )
    blockers: list[str] = []
    if account_root is None:
        blockers.append("a_track_account_root_missing")
    account_snapshot = (
        _read_json_dict(account_snapshot_path)
        if account_snapshot_path is not None
        else None
    )
    if account_snapshot_path is None or account_snapshot is None:
        blockers.append("a_track_account_snapshot_missing_or_invalid")
    if account_root is None or account_snapshot_path is None or account_snapshot is None:
        return {}, {}, blockers
    return _build_account_input(
        account_snapshot=account_snapshot,
        account_snapshot_path=account_snapshot_path,
        account_root=account_root,
        project_root=root,
        as_of_date=as_of_date,
        validator=account_snapshot_validator,
    )


def _validate_a_track_raw_plan(
    *,
    raw_plan_payload: Mapping[str, object],
    decision_clock: Mapping[str, object],
    account_identity: Mapping[str, object],
) -> list[str]:
    blockers: list[str] = []
    metadata = _dict_or_empty(raw_plan_payload.get("plan_metadata"))
    if raw_plan_payload.get("research_only") is not True:
        blockers.append("a_track_raw_research_boundary_invalid")
    if str(raw_plan_payload.get("track_id") or "") != AI_TRACK_ID:
        blockers.append("a_track_raw_track_id_invalid")
    if str(metadata.get("plan_type") or "") == "official":
        blockers.append("a_track_raw_plan_type_invalid")
    if str(metadata.get("as_of_date") or "") != str(decision_clock.get("as_of_date") or ""):
        blockers.append("a_track_raw_as_of_date_mismatch")
    if str(metadata.get("decision_cutoff") or "") != str(
        decision_clock.get("decision_cutoff") or ""
    ):
        blockers.append("a_track_raw_decision_cutoff_mismatch")

    raw_account_identity = _dict_or_empty(raw_plan_payload.get("account_identity"))
    for field in (
        "track_id",
        "lane_id",
        "epoch_id",
        "seed_state_digest",
        "snapshot_content_digest",
        "seat_state_content_digest",
    ):
        if raw_account_identity.get(field) != account_identity.get(field):
            blockers.append(f"a_track_raw_account_identity_mismatch:{field}")
    return blockers


def _build_execution_contract(
    *,
    plan_payload: Mapping[str, object],
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    metadata = _dict_or_empty(plan_payload.get("plan_metadata"))
    cost = _dict_or_empty(metadata.get("cost_model"))
    if not str(cost.get("model_id") or "").strip():
        blockers.append("cost_model_id_missing")
    for field in ("commission", "slippage", "transaction_cost_rate"):
        number = _finite_number(cost.get(field))
        if number is None or number < 0.0:
            blockers.append(f"cost_model_value_invalid:{field}")
    contract: JsonDict = {
        "cost_model": _select_fields(
            cost,
            ("model_id", "commission", "slippage", "transaction_cost_rate"),
        ),
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "account_event_ordering_semantics": ACCOUNT_EVENT_ORDERING_SEMANTICS,
        "seat_position_ordering_semantics": SEAT_POSITION_ORDERING_SEMANTICS,
    }
    return contract, blockers


def _resolve_market_breadth_path(
    *,
    as_of_date: str,
    decision_cutoff: datetime | None,
    project_root: Path,
) -> Path | None:
    history_root = project_root / "runtime_data" / "market_breadth_daily_history"
    eligible: list[tuple[datetime, Path]] = []
    for candidate in history_root.glob(f"{as_of_date}_*_market_breadth_daily.json"):
        payload = _read_json_dict(candidate)
        if payload is None or str(payload.get("as_of_date") or "") != as_of_date:
            continue
        generated_at = _parse_aware_datetime(payload.get("generated_at_utc"))
        if generated_at is None or decision_cutoff is None or generated_at > decision_cutoff:
            continue
        eligible.append((generated_at, candidate))
    return max(eligible, key=lambda item: item[0])[1] if eligible else None


def _build_market_input(
    *,
    plan_payload: Mapping[str, object],
    breadth_payload: Mapping[str, object],
    as_of_date: str,
    decision_cutoff: datetime | None,
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    diagnostics = _dict_or_empty(plan_payload.get("diagnostics"))
    market_env = _dict_or_empty(diagnostics.get("market_env"))
    cache_diag = _dict_or_empty(market_env.get("cache_diag"))
    pointer_generated_at = _parse_aware_datetime(cache_diag.get("pointer_generated_at"))
    if str(market_env.get("as_of_date") or "") != as_of_date:
        blockers.append("market_env_as_of_date_mismatch")
    if pointer_generated_at is None or decision_cutoff is None or pointer_generated_at > decision_cutoff:
        blockers.append("market_env_cutoff_invalid")
    breadth_generated_at = _parse_aware_datetime(breadth_payload.get("generated_at_utc"))
    if str(breadth_payload.get("as_of_date") or "") != as_of_date:
        blockers.append("market_breadth_as_of_date_mismatch")
    if breadth_generated_at is None or decision_cutoff is None or breadth_generated_at > decision_cutoff:
        blockers.append("market_breadth_cutoff_invalid")
    crosscheck = _dict_or_empty(breadth_payload.get("market_state_crosscheck"))
    breadth = _select_fields(breadth_payload, _MARKET_BREADTH_FIELDS)
    breadth["crosscheck"] = _select_fields(
        crosscheck,
        (
            "signal",
            "risk_note",
            "index_direction",
            "sector_direction",
            "stock_direction",
            "sector_breadth_ratio",
        ),
    )
    return (
        {
            "market_env": _select_fields(market_env, _MARKET_ENV_FIELDS),
            "market_breadth": breadth,
        },
        blockers,
    )


def _build_trader_inputs(
    *,
    plan_payload: Mapping[str, object],
    selector_snapshot: Mapping[str, object],
    account_inputs: Mapping[str, object],
    style_profiles: Mapping[str, object],
) -> tuple[JsonDict, list[str]]:
    blockers: list[str] = []
    selector_by_trader = _dict_or_empty(selector_snapshot.get("stock_selection_by_trader"))
    per_trader_diag = _dict_or_empty(_dict_or_empty(plan_payload.get("diagnostics")).get("per_trader"))
    trader_inputs: JsonDict = {}
    for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        selector_row = _dict_or_empty(selector_by_trader.get(trader))
        selected_symbols = [str(item) for item in _list_or_empty(selector_row.get("selected_symbols"))]
        scores = _list_or_empty(selector_row.get("scores"))
        if not selected_symbols or len(selected_symbols) != len(scores):
            blockers.append(f"selector_topn_invalid:{trader}")
        selector_topn: JsonRows = [
            {"symbol": symbol, "score": scores[index]}
            for index, symbol in enumerate(selected_symbols)
            if index < len(scores)
        ]
        serving = _dict_or_empty(_dict_or_empty(per_trader_diag.get(trader)).get("rl_serving_summary"))
        raw_rows_value = serving.get("policy_raw_target_rows")
        raw_rows = raw_rows_value if isinstance(raw_rows_value, list) else []
        active_symbols = [str(item).strip() for item in _list_or_empty(serving.get("active_symbols")) if str(item).strip()]
        projected_raw: JsonRows = []
        observed_symbols: list[str] = []
        for raw_row in raw_rows:
            row = _dict_or_empty(raw_row)
            symbol = str(row.get("symbol") or "").strip()
            required_numbers = (
                _finite_number(row.get("rl_target_position_seat_local")),
                _finite_number(row.get("rl_current_position_seat_local")),
                _finite_number(row.get("seat_to_account_position_scale")),
            )
            if not symbol or any(value is None for value in required_numbers):
                continue
            observed_symbols.append(symbol)
            projected_raw.append(_select_fields(row, _RAW_TARGET_FIELDS))
        raw_status = str(serving.get("policy_raw_target_rows_status") or "")
        if raw_status != "complete_serving_rows":
            blockers.append(f"policy_raw_target_rows_status_invalid:{trader}")
        if (
            not projected_raw
            or len(projected_raw) != len(raw_rows)
            or len(observed_symbols) != len(set(observed_symbols))
            or set(observed_symbols) != set(active_symbols)
        ):
            blockers.append(f"policy_raw_target_rows_incomplete:{trader}")
        account = _dict_or_empty(account_inputs.get(trader))
        style_profile = _dict_or_empty(style_profiles.get(trader))
        if not style_profile:
            blockers.append(f"trader_style_profile_missing:{trader}")
        holdings = [
            str(_dict_or_empty(item).get("symbol") or "")
            for item in _list_or_empty(account.get("positions"))
        ]
        eligible_symbols = list(dict.fromkeys([*selected_symbols, *[item for item in holdings if item]]))
        trader_inputs[str(trader)] = {
            "selector_topn": selector_topn,
            "policy_raw_target_rows": projected_raw,
            "account": account,
            "eligible_symbols": eligible_symbols,
            "style_profile": style_profile,
        }
    return trader_inputs, blockers


def _forbidden_model_input_paths(value: object, *, prefix: str = "model_input") -> list[str]:
    findings: list[str] = []
    if isinstance(value, Mapping):
        for raw_key, child in value.items():
            key = str(raw_key)
            path = f"{prefix}.{key}"
            if key.lower() in _FORBIDDEN_MODEL_INPUT_KEYS:
                findings.append(path)
            findings.extend(_forbidden_model_input_paths(child, prefix=path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            findings.extend(_forbidden_model_input_paths(child, prefix=f"{prefix}[{index}]"))
    return findings


def _unexpected_mapping_keys(
    value: object,
    *,
    allowed: frozenset[str],
    prefix: str,
) -> list[str]:
    if not isinstance(value, Mapping):
        return [f"{prefix}:expected_mapping"]
    return [f"{prefix}.{key}" for key in sorted(str(item) for item in value) if key not in allowed]


def _row_allowlist_violations(
    value: object,
    *,
    allowed: frozenset[str],
    prefix: str,
) -> list[str]:
    if not isinstance(value, list):
        return [f"{prefix}:expected_list"]
    findings: list[str] = []
    for index, row in enumerate(value):
        findings.extend(
            _unexpected_mapping_keys(
                row,
                allowed=allowed,
                prefix=f"{prefix}[{index}]",
            )
        )
    return findings


def validate_ai_model_input_allowlist(model_input: object) -> list[str]:
    """Return every path outside the explicit model-visible P1 contract."""
    findings = _unexpected_mapping_keys(
        model_input,
        allowed=_MODEL_INPUT_KEYS,
        prefix="model_input",
    )
    if not isinstance(model_input, Mapping):
        return findings

    decision_context = model_input.get("decision_context")
    findings.extend(
        _unexpected_mapping_keys(
            decision_context,
            allowed=_DECISION_CONTEXT_KEYS,
            prefix="model_input.decision_context",
        )
    )
    market = model_input.get("market")
    findings.extend(
        _unexpected_mapping_keys(
            market,
            allowed=_MARKET_KEYS,
            prefix="model_input.market",
        )
    )
    if isinstance(market, Mapping):
        findings.extend(
            _unexpected_mapping_keys(
                market.get("market_env"),
                allowed=frozenset(_MARKET_ENV_FIELDS),
                prefix="model_input.market.market_env",
            )
        )
        breadth = market.get("market_breadth")
        findings.extend(
            _unexpected_mapping_keys(
                breadth,
                allowed=frozenset((*_MARKET_BREADTH_FIELDS, "crosscheck")),
                prefix="model_input.market.market_breadth",
            )
        )
        if isinstance(breadth, Mapping):
            findings.extend(
                _unexpected_mapping_keys(
                    breadth.get("crosscheck"),
                    allowed=_MARKET_BREADTH_CROSSCHECK_KEYS,
                    prefix="model_input.market.market_breadth.crosscheck",
                )
            )

    execution_contract = model_input.get("execution_contract")
    findings.extend(
        _unexpected_mapping_keys(
            execution_contract,
            allowed=_EXECUTION_CONTRACT_KEYS,
            prefix="model_input.execution_contract",
        )
    )
    if isinstance(execution_contract, Mapping):
        findings.extend(
            _unexpected_mapping_keys(
                execution_contract.get("cost_model"),
                allowed=_COST_MODEL_KEYS,
                prefix="model_input.execution_contract.cost_model",
            )
        )

    traders = model_input.get("traders")
    findings.extend(
        _unexpected_mapping_keys(
            traders,
            allowed=frozenset(str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES),
            prefix="model_input.traders",
        )
    )
    if isinstance(traders, Mapping):
        for trader in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            trader_input = traders.get(trader)
            trader_prefix = f"model_input.traders.{trader}"
            findings.extend(
                _unexpected_mapping_keys(
                    trader_input,
                    allowed=_TRADER_INPUT_KEYS,
                    prefix=trader_prefix,
                )
            )
            if not isinstance(trader_input, Mapping):
                continue
            findings.extend(
                _row_allowlist_violations(
                    trader_input.get("selector_topn"),
                    allowed=_SELECTOR_TOPN_KEYS,
                    prefix=f"{trader_prefix}.selector_topn",
                )
            )
            findings.extend(
                _row_allowlist_violations(
                    trader_input.get("policy_raw_target_rows"),
                    allowed=frozenset(_RAW_TARGET_FIELDS),
                    prefix=f"{trader_prefix}.policy_raw_target_rows",
                )
            )
            findings.extend(
                _unexpected_mapping_keys(
                    trader_input.get("style_profile"),
                    allowed=_STYLE_PROFILE_KEYS,
                    prefix=f"{trader_prefix}.style_profile",
                )
            )
            account = trader_input.get("account")
            findings.extend(
                _unexpected_mapping_keys(
                    account,
                    allowed=_ACCOUNT_KEYS,
                    prefix=f"{trader_prefix}.account",
                )
            )
            if isinstance(account, Mapping):
                findings.extend(
                    _row_allowlist_violations(
                        account.get("positions"),
                        allowed=frozenset(("symbol", *_ACCOUNT_POSITION_FIELDS)),
                        prefix=f"{trader_prefix}.account.positions",
                    )
                )
    evidence_gaps = model_input.get("evidence_gaps")
    if not isinstance(evidence_gaps, list) or any(
        not isinstance(item, str) for item in evidence_gaps
    ):
        findings.append("model_input.evidence_gaps:expected_string_list")
    findings.extend(_forbidden_model_input_paths(model_input))
    return sorted(set(findings))


def calculate_ai_input_fingerprint(
    *,
    decision_clock: Mapping[str, object],
    upstream_identity_refs: Mapping[str, object],
    model_input: Mapping[str, object],
) -> str:
    """Hash input content only; model/skill/provider policy is deliberately excluded."""
    identity_payload = {
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "decision_clock": {
            "as_of_date": decision_clock.get("as_of_date"),
            "decision_cutoff": decision_clock.get("decision_cutoff"),
            "execution_date": decision_clock.get("execution_date"),
        },
        "upstream_identity_refs": dict(upstream_identity_refs),
        "model_input": dict(model_input),
    }
    return _content_digest(identity_payload)


def _unavailable_request(*, blockers: list[str]) -> JsonDict:
    return {
        "schema_version": AI_REQUEST_SCHEMA_VERSION,
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "track_id": AI_TRACK_ID,
        "research_only": True,
        "write_performed": False,
        "status": "unavailable",
        "ai_input_fingerprint": "",
        "decision_clock": {},
        "upstream_identity_refs": {},
        "model_input": {},
        "preflight": {
            "status": "unavailable",
            "blockers": sorted(set(blockers)),
            "warnings": [],
        },
        "leakage_guard": {
            "status": "not_evaluated",
            "allowlist_version": AI_INPUT_ALLOWLIST_VERSION,
            "forbidden_paths": [],
        },
    }


def build_ai_trading_decision_request(
    *,
    as_of_date: str,
    project_root: str | Path = ".",
    formal_plan_path: str | Path | None = None,
    raw_plan_path: str | Path | None = None,
    selector_snapshot_path: str | Path | None = None,
    a_track_account_root: str | Path | None = None,
    a_track_account_snapshot_path: str | Path | None = None,
    market_breadth_path: str | Path | None = None,
    calendar_service: TradingCalendarLike | None = None,
    account_snapshot_validator: AccountSnapshotValidatorLike | None = None,
) -> JsonDict:
    """Build one deterministic, no-write P0 compact request."""
    root = Path(project_root)
    formal_plan_file = _project_path(
        formal_plan_path or f"reports/trader_plans/{as_of_date}/trading_plan_final.json",
        project_root=root,
    )
    raw_plan_file = _project_path(raw_plan_path, project_root=root)
    selector_file = _project_path(
        selector_snapshot_path
        or f"runtime_data/stock_selection_history/{as_of_date}_stock_selection_by_trader.json",
        project_root=root,
    )
    account_root = _project_path(a_track_account_root, project_root=root)
    account_file = _project_path(a_track_account_snapshot_path, project_root=root)
    formal_plan_payload = (
        _read_json_dict(formal_plan_file) if formal_plan_file is not None else None
    )
    raw_plan_payload = _read_json_dict(raw_plan_file) if raw_plan_file is not None else None
    selector_snapshot = _read_json_dict(selector_file) if selector_file is not None else None
    account_snapshot = _read_json_dict(account_file) if account_file is not None else None
    blockers: list[str] = []
    if formal_plan_file is None or formal_plan_payload is None:
        blockers.append("formal_plan_missing_or_invalid")
    if raw_plan_file is None:
        blockers.append("a_track_raw_source_missing")
    elif raw_plan_payload is None:
        blockers.append("a_track_raw_plan_missing_or_invalid")
    if selector_file is None or selector_snapshot is None:
        blockers.append("canonical_selector_snapshot_missing_or_invalid")
    if account_root is None:
        blockers.append("a_track_account_root_missing")
    if account_file is None or account_snapshot is None:
        blockers.append("a_track_account_snapshot_missing_or_invalid")
    if (
        blockers
        or formal_plan_file is None
        or raw_plan_file is None
        or selector_file is None
        or account_root is None
        or account_file is None
        or formal_plan_payload is None
        or raw_plan_payload is None
        or selector_snapshot is None
        or account_snapshot is None
    ):
        return _unavailable_request(blockers=blockers)
    try:
        if raw_plan_file.resolve(strict=False) == formal_plan_file.resolve(strict=False):
            blockers.append("a_track_raw_plan_must_not_be_formal_plan")
    except (OSError, RuntimeError):
        blockers.append("a_track_raw_plan_path_unresolvable")

    decision_clock = resolve_ai_decision_clock(
        plan_payload=formal_plan_payload,
        selector_snapshot=selector_snapshot,
        calendar_service=calendar_service,
    )
    blockers.extend(str(item) for item in _list_or_empty(decision_clock.get("blockers")))
    if str(decision_clock.get("as_of_date") or "") != str(as_of_date):
        blockers.append("requested_as_of_date_mismatch")
    plan_metadata = _dict_or_empty(formal_plan_payload.get("plan_metadata"))
    if str(plan_metadata.get("plan_type") or "") != "official":
        blockers.append("formal_plan_type_not_official")
    cutoff = _parse_aware_datetime(decision_clock.get("decision_cutoff"))
    resolved_breadth_path = _project_path(market_breadth_path, project_root=root)
    if resolved_breadth_path is None:
        resolved_breadth_path = _resolve_market_breadth_path(
            as_of_date=as_of_date,
            decision_cutoff=cutoff,
            project_root=root,
        )
    breadth_payload = (
        _read_json_dict(resolved_breadth_path) if resolved_breadth_path is not None else None
    )
    if breadth_payload is None:
        blockers.append("market_breadth_source_missing_or_invalid")
        breadth_payload = {}

    selector_refs, selector_blockers = _build_selector_identity_refs(
        selector_snapshot=selector_snapshot,
        selector_path=selector_file,
        project_root=root,
    )
    rl_refs, style_profiles, rl_blockers = _build_rl_identity_refs(
        plan_payload=raw_plan_payload,
        project_root=root,
    )
    account_inputs, account_ref, account_blockers = _build_account_input(
        account_snapshot=account_snapshot,
        account_snapshot_path=account_file,
        account_root=account_root,
        project_root=root,
        as_of_date=as_of_date,
        validator=account_snapshot_validator,
    )
    raw_plan_blockers = _validate_a_track_raw_plan(
        raw_plan_payload=raw_plan_payload,
        decision_clock=decision_clock,
        account_identity=account_ref,
    )
    execution_contract, execution_blockers = _build_execution_contract(
        plan_payload=raw_plan_payload
    )
    market_input, market_blockers = _build_market_input(
        plan_payload=raw_plan_payload,
        breadth_payload=breadth_payload,
        as_of_date=as_of_date,
        decision_cutoff=cutoff,
    )
    trader_inputs, trader_blockers = _build_trader_inputs(
        plan_payload=raw_plan_payload,
        selector_snapshot=selector_snapshot,
        account_inputs=account_inputs,
        style_profiles=style_profiles,
    )
    blockers.extend(
        [
            *selector_blockers,
            *rl_blockers,
            *account_blockers,
            *raw_plan_blockers,
            *execution_blockers,
            *market_blockers,
            *trader_blockers,
        ]
    )

    evidence_gaps = [
        "sector_evidence_missing",
        "stock_behavior_evidence_missing",
        "funding_evidence_missing",
        "external_evidence_missing",
    ]

    upstream_refs = {
        "selector": selector_refs,
        "rl_serving": rl_refs,
        "account_state": account_ref,
        "a_track_raw_plan_content_digest": _file_digest(raw_plan_file),
        "execution_contract_digest": _content_digest(execution_contract),
        "market_env_content_digest": _content_digest(market_input.get("market_env")),
        "market_breadth_content_digest": _content_digest(market_input.get("market_breadth")),
    }
    model_input = {
        "decision_context": {
            "as_of_date": decision_clock.get("as_of_date"),
            "decision_cutoff": decision_clock.get("decision_cutoff"),
            "execution_date": decision_clock.get("execution_date"),
        },
        "market": market_input,
        "execution_contract": execution_contract,
        "traders": trader_inputs,
        "evidence_gaps": sorted(set(evidence_gaps)),
    }
    forbidden_paths = validate_ai_model_input_allowlist(model_input)
    if forbidden_paths:
        blockers.append("model_input_allowlist_violation")
    unique_blockers = sorted(set(blockers))
    ready = not unique_blockers
    fingerprint = (
        calculate_ai_input_fingerprint(
            decision_clock=decision_clock,
            upstream_identity_refs=upstream_refs,
            model_input=model_input,
        )
        if ready
        else ""
    )
    return {
        "schema_version": AI_REQUEST_SCHEMA_VERSION,
        "input_schema_version": AI_INPUT_SCHEMA_VERSION,
        "track_id": AI_TRACK_ID,
        "research_only": True,
        "write_performed": False,
        "status": "ready" if ready else "unavailable",
        "ai_input_fingerprint": fingerprint,
        "decision_clock": decision_clock,
        "upstream_identity_refs": upstream_refs,
        "model_input": model_input if ready else {},
        "preflight": {
            "status": "ready" if ready else "unavailable",
            "blockers": unique_blockers,
            "warnings": sorted(set(evidence_gaps)),
        },
        "leakage_guard": {
            "status": "passed" if not forbidden_paths else "failed",
            "allowlist_version": AI_INPUT_ALLOWLIST_VERSION,
            "forbidden_paths": forbidden_paths,
        },
        "source_paths": {
            "formal_plan": _path_label(formal_plan_file, project_root=root),
            "a_track_raw_plan": _path_label(raw_plan_file, project_root=root),
            "selector_snapshot": _path_label(selector_file, project_root=root),
            "a_track_account_root": _path_label(account_root, project_root=root),
            "a_track_account_snapshot": _path_label(account_file, project_root=root),
            "market_breadth": (
                _path_label(resolved_breadth_path, project_root=root)
                if resolved_breadth_path is not None
                else ""
            ),
        },
    }


__all__ = [
    "AI_INPUT_ALLOWLIST_VERSION",
    "AI_INPUT_SCHEMA_VERSION",
    "AI_REQUEST_SCHEMA_VERSION",
    "build_ai_trading_decision_account_input",
    "build_ai_trading_decision_request",
    "calculate_ai_input_fingerprint",
    "resolve_ai_decision_clock",
    "validate_ai_model_input_allowlist",
]
