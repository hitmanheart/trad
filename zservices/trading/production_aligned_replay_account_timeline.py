"""
文件路径：zservices/trading/production_aligned_replay_account_timeline.py
文件名：production_aligned_replay_account_timeline.py
文件职责：为 research formal-current replay 构建逐日滚动的隔离账户快照，复用正式账本、账户快照与 seat 账本语义。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION,
    NAMED_SEAT_EXECUTION_SEMANTICS,
    SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES,
    NamedSeatExecutionMarketSnapshotProvider,
    _build_execution_input_identity,
    _normalise_execution_market_snapshot,
    build_named_seat_execution_market_snapshot,
    build_named_seat_plan_set_digest,
    execute_named_seat_orders_at_open,
    frozen_suspension_valuation_close,
    interpret_execution_input_identity,
)

JsonDict = dict[str, object]

STATIC_RESEARCH_SEED_SOURCE = "max_position_size_offline_compare.research_initial_cash"
# Historical AI replay seeds use a dedicated source label but have the same
# static-cash semantics. Keep the recognition rule explicit so a valid seed
# is reconstructed into a rolling research account instead of being treated
# as a set of independent historical snapshots.
STATIC_RESEARCH_SEED_SOURCES = frozenset(
    {
        STATIC_RESEARCH_SEED_SOURCE,
        "replay_static_zero_cash_seed_v1",
    }
)
ROLLING_RESEARCH_SEED_SOURCE = "production_aligned_replay.rolling_research_initial_seed_v2"
FROZEN_REPLAY_ACCOUNT_VALUATION_INPUT_SEMANTICS = "execution_snapshot_close_with_confirmed_suspension_v4"
FORMAL_ACCOUNTING_ROOT = Path("runtime_data/accounting")
_LANE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_RESEARCH_EPOCH_SEED_DAY_PATTERN = re.compile(r"^research_[a-z0-9_-]+?_(\d{8})_")


def _read_json_dict(path: Path) -> JsonDict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(path)


def _write_research_snapshot_once(
    *,
    path: Path,
    payload: Mapping[str, object],
    lane_id: str,
) -> None:
    """Write a completed research snapshot once and reject later rewrites."""
    existing = _read_json_dict(path) if path.exists() else {}
    existing_evidence = _dict_or_empty(existing.get("evidence"))
    completed_existing = (
        str(existing.get("status") or "").strip().lower() == "ok"
        and bool(existing_evidence.get("research_only"))
        and str(existing_evidence.get("lane_id") or "") == str(lane_id)
        and bool(existing.get("seats"))
    )
    if completed_existing:
        if json.dumps(existing, ensure_ascii=True, sort_keys=True, separators=(",", ":")) != json.dumps(
            dict(payload), ensure_ascii=True, sort_keys=True, separators=(",", ":")
        ):
            raise ValueError("rolling_research_account_snapshot_content_conflict")
        return
    _write_json_atomic(path, payload)


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _build_account_snapshot_service(
    *,
    account_root: Path,
    ledger: AccountLedger | None = None,
    seat_ids: tuple[str, ...] | None = None,
    aggregate_to_seat_id: str | None = None,
) -> AccountSnapshotService:
    """Centralize snapshot-service construction for replay account paths."""
    resolved_ledger = ledger
    if resolved_ledger is None:
        resolved_ledger = AccountLedger(
            paths=AccountLedgerPaths(base_dir=account_root),
        )
    return AccountSnapshotService(
        ledger=resolved_ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=account_root),
        seat_ids=seat_ids,
        aggregate_to_seat_id=aggregate_to_seat_id,
    )


def _list_of_dicts(value: object) -> list[JsonDict]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _float_or_zero(value: object) -> float:
    if not isinstance(value, (int, float, str)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _require_holding_market_for_day(
    *,
    prior_snapshot: Mapping[str, object],
    prior_snapshot_date: str,
    execution_date: str,
) -> None:
    holding_symbols = sorted(
        str(symbol)
        for symbol, row in _dict_or_empty(prior_snapshot.get("positions")).items()
        if _float_or_zero(_dict_or_empty(row).get("shares")) > 0.0
    )
    if holding_symbols:
        # Reuse exact-day/suspension checks before any ledger/snapshot write.
        # This reads facts only; orders still use their sealed execution input.
        build_named_seat_execution_market_snapshot(
            symbols=holding_symbols,
            plan_date=str(prior_snapshot_date),
            execution_date=str(execution_date),
        )


def _snapshot_seats(snapshot: Mapping[str, object]) -> JsonDict:
    seats = _dict_or_empty(snapshot.get("seats"))
    if not seats:
        raise ValueError("account_snapshot_seats_missing")
    return seats


def _normalize_lane_id(lane_id: str) -> str:
    normalized = str(lane_id or "").strip()
    if not _LANE_ID_PATTERN.fullmatch(normalized):
        raise ValueError("rolling_research_account_lane_id_invalid")
    return normalized


def assert_isolated_research_account_root(*, account_root: Path) -> None:
    """Reject research writes that resolve into the formal accounting tree."""
    try:
        resolved_root = account_root.resolve(strict=False)
        resolved_formal_root = FORMAL_ACCOUNTING_ROOT.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ValueError("rolling_research_account_root_unresolvable") from exc
    if resolved_root == resolved_formal_root or resolved_formal_root in resolved_root.parents:
        raise ValueError("rolling_research_account_formal_root_forbidden")


def _digest_payload(payload: Mapping[str, object]) -> str:
    canonical = json.dumps(
        dict(payload),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _seed_account_state(snapshot: Mapping[str, object]) -> JsonDict:
    return {
        "schema_version": "rolling_research_seed_account_state_v1",
        "as_of_date": str(snapshot.get("as_of_date") or ""),
        "cash": _float_or_zero(snapshot.get("cash")),
        "current_portfolio_value": _float_or_zero(
            snapshot.get("current_portfolio_value")
        ),
        "positions": _dict_or_empty(snapshot.get("positions")),
        "seats": build_replay_account_seats(snapshot),
        "seat_cash_by_id": _dict_or_empty(snapshot.get("seat_cash_by_id")),
        "seat_reserved_cash_by_id": _dict_or_empty(
            snapshot.get("seat_reserved_cash_by_id")
        ),
        "seat_deployable_cash_by_id": _dict_or_empty(
            snapshot.get("seat_deployable_cash_by_id")
        ),
    }


def _seed_state_digest(snapshot: Mapping[str, object]) -> str:
    evidence = _dict_or_empty(snapshot.get("evidence"))
    source_identity_fields = (
        "account_epoch_id",
        "account_events_content_digest",
        "account_events_sha256",
        "account_event_count",
        "event_count",
        "last_event_id",
    )
    source_identity = {
        field: evidence.get(field)
        for field in source_identity_fields
        if evidence.get(field) is not None
    }
    for field in ("event_count", "last_event_id"):
        if snapshot.get(field) is not None:
            source_identity[field] = snapshot.get(field)
    payload: JsonDict = {
        "schema_version": "rolling_research_seed_state_v1",
        "account_state": _seed_account_state(snapshot),
        "source_epoch_id": str(snapshot.get("epoch_id") or ""),
        "source_event_identity": source_identity,
    }
    return _digest_payload(payload)


def _account_base_dir(account_root: Path) -> Path:
    return account_root.parent if account_root.name == "account_snapshot_history" else account_root


def _event_time_in_timezone(
    event: Mapping[str, object],
    *,
    timezone: str,
) -> datetime:
    text = str(event.get("event_time") or "").strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("rolling_research_seed_event_time_invalid") from exc
    target_timezone = ZoneInfo(str(timezone))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=target_timezone)
    return parsed.astimezone(target_timezone)


def _event_prefix_sha256(events: Sequence[Mapping[str, object]]) -> str:
    canonical = json.dumps(
        list(events),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_research_plan_reference(
    *, account_root: Path, lane_id: str, source_plan_path: str
) -> tuple[Path | None, str | None]:
    """Resolve and verify a research fill's immutable plan reference.

    Plan references may be absolute (host/Docker) or project-relative, but a
    research account may only cite a plan below its own research root and lane.
    This prevents a deleted, cross-lane, or silently replaced plan from being
    treated as valid provenance.
    """
    raw = str(source_plan_path or "").strip().replace("\\", "/")
    if not raw:
        return None, "account_fill_research_plan_missing"
    try:
        account_root_resolved = account_root.resolve()
    except (OSError, RuntimeError):
        return None, "account_fill_research_plan_path_invalid"
    canonical_replay_root: Path | None = None
    if account_root_resolved.name == "research_accounting":
        # production_aligned_replay_service keeps the rolling ledger beside
        # the dated plan directories: <plan_root>/research_accounting and
        # <plan_root>/<date>/trading_plan_<seat>.json.  This layout is only
        # valid for the F/R research lanes; A uses the business-track layout
        # below and must not fall through to this broader root.
        if str(lane_id) not in {"F", "R"}:
            return None, "account_fill_research_plan_path_invalid"
        canonical_replay_root = account_root_resolved.parent

    try:
        candidate = Path(raw)
        if not candidate.is_absolute():
            project_candidate = (Path.cwd() / candidate).resolve()
            candidate = (
                project_candidate
                if project_candidate.is_file()
                else (
                    (canonical_replay_root / candidate).resolve()
                    if canonical_replay_root is not None
                    else (account_root_resolved.parents[1] / candidate).resolve()
                )
            )
        else:
            candidate = candidate.resolve()
    except (OSError, RuntimeError):
        return None, "account_fill_research_plan_missing"
    if not candidate.is_file():
        return None, "account_fill_research_plan_missing"
    try:
        expected_root = (
            canonical_replay_root
            if canonical_replay_root is not None
            else (account_root_resolved.parents[1] / "plans" / str(lane_id)).resolve()
        )
        relative = candidate.relative_to(expected_root)
        if canonical_replay_root is not None:
            # Keep the canonical replay root narrow: only one dated directory
            # and one canonical per-seat plan file are valid.  In particular,
            # do not accept sibling lane roots or arbitrary files below the
            # replay root merely because they share a parent directory.
            if (
                len(relative.parts) != 2
                or date.fromisoformat(relative.parts[0]).isoformat() != relative.parts[0]
                or not re.fullmatch(r"trading_plan_[A-Za-z0-9_-]+\.json", relative.parts[1])
            ):
                return None, "account_fill_research_plan_path_invalid"
    except (OSError, RuntimeError, ValueError):
        return None, "account_fill_research_plan_path_invalid"
    return candidate, None


def _validated_seed_event_prefix(
    *,
    seed_account_root: Path,
    source_snapshot: Mapping[str, object],
    first_day: str,
) -> tuple[JsonDict, list[JsonDict]]:
    source_root = _account_base_dir(seed_account_root)
    source_epoch = _read_json_dict(source_root / "account_epoch.json")
    source_ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=source_root))
    source_service = _build_account_snapshot_service(
        account_root=source_root,
        ledger=source_ledger,
    )
    failure = source_service.validate_snapshot_provenance(
        snapshot=source_snapshot,
        as_of_date=first_day,
        require_provenance=True,
    )
    if failure:
        raise ValueError(
            f"rolling_research_account_initial_snapshot_provenance_invalid:{failure}"
        )
    reset_at = str(source_epoch.get("reset_at") or "").strip()
    try:
        reset_day = date.fromisoformat(reset_at[:10])
        target_day = date.fromisoformat(first_day)
    except ValueError as exc:
        raise ValueError("rolling_research_account_initial_epoch_invalid") from exc
    initial_capital = _float_or_zero(source_epoch.get("initial_capital"))
    if initial_capital <= 0.0 or not str(source_epoch.get("epoch_id") or "").strip():
        raise ValueError("rolling_research_account_initial_epoch_invalid")
    timezone = str(source_snapshot.get("timezone") or "Asia/Shanghai")
    ordered = sorted(
        source_ledger.load_events(),
        key=lambda event: _event_time_in_timezone(event, timezone=timezone),
    )
    active_events = [
        event
        for event in ordered
        if reset_day
        <= _event_time_in_timezone(event, timezone=timezone).date()
        <= target_day
    ]
    expected_count = source_snapshot.get("source_event_count")
    if isinstance(expected_count, bool) or not isinstance(
        expected_count, (int, float, str)
    ):
        raise ValueError(
            "rolling_research_account_initial_snapshot_event_count_invalid"
        )
    try:
        normalized_expected_count = int(expected_count)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            "rolling_research_account_initial_snapshot_event_count_invalid"
        ) from exc
    if normalized_expected_count != len(active_events):
        raise ValueError("rolling_research_account_initial_snapshot_event_count_mismatch")
    expected_sha256 = str(source_snapshot.get("source_events_sha256") or "").strip()
    if not expected_sha256 or _event_prefix_sha256(active_events) != expected_sha256:
        raise ValueError("rolling_research_account_initial_snapshot_event_digest_mismatch")
    cloned_events: list[JsonDict] = []
    for event in active_events:
        cloned = dict(event)
        # Keep the immutable seed event's original source epoch.  The cloned
        # account epoch already identifies the research lane; rewriting the
        # formal epoch here destroys provenance and can make a copied event
        # look as if it originated in the research lane.  Only post-seed
        # research fills receive the lane epoch in
        # ``_validate_research_fill_provenance``.
        cloned_events.append(cloned)
    return source_epoch, cloned_events


def _apply_research_snapshot_identity(
    *,
    account_root: Path,
    snapshot: Mapping[str, object],
    research_identity: Mapping[str, object],
) -> JsonDict:
    enriched = dict(snapshot)
    evidence = _dict_or_empty(enriched.get("evidence"))
    evidence["source"] = f"ssot({(account_root / 'account_events.jsonl').as_posix()})"
    evidence["research_only"] = True
    evidence["not_governed_safe"] = True
    # ``research_only`` describes the release boundary only.  A accounts are
    # continuous business tracks with their own cash, positions and fills;
    # R is only a F_RAW projection and has no account ledger.
    evidence["business_track"] = True
    evidence["release_boundary"] = "non_formal"
    evidence["lane_id"] = str(research_identity.get("lane_id") or "")
    evidence["seed_state_digest"] = str(
        research_identity.get("seed_state_digest") or ""
    )
    evidence["seed_source_epoch_id"] = str(
        research_identity.get("seed_source_epoch_id") or ""
    )
    evidence["seed_as_of_date"] = str(research_identity.get("seed_as_of_date") or "")
    enriched["evidence"] = evidence
    return enriched


def _load_research_account_identity(*, account_root: Path, lane_id: str) -> JsonDict:
    assert_isolated_research_account_root(account_root=account_root)
    normalized_lane = _normalize_lane_id(lane_id)
    epoch = _read_json_dict(account_root / "account_epoch.json")
    seed_state_digest = str(epoch.get("seed_state_digest") or "").strip()
    epoch_id = str(epoch.get("epoch_id") or "").strip()
    if (
        str(epoch.get("source") or "") != ROLLING_RESEARCH_SEED_SOURCE
        or not bool(epoch.get("research_only"))
        or str(epoch.get("lane_id") or "") != normalized_lane
        or not seed_state_digest
        or not epoch_id
    ):
        raise ValueError("rolling_research_account_identity_mismatch")
    return {
        "source": ROLLING_RESEARCH_SEED_SOURCE,
        "lane_id": normalized_lane,
        "business_track": True,
        "release_boundary": "non_formal",
        "seed_state_digest": seed_state_digest,
        "epoch_id": epoch_id,
        "seed_source_epoch_id": str(epoch.get("seed_source_epoch_id") or ""),
        "seed_as_of_date": str(
            epoch.get("seed_as_of_date")
            or _seed_day_from_epoch_id(epoch_id)
            or ""
        ),
        "research_only": True,
    }


def _seed_day_from_epoch_id(epoch_id: str) -> str | None:
    match = _RESEARCH_EPOCH_SEED_DAY_PATTERN.match(str(epoch_id or "").strip())
    if not match:
        return None
    raw = match.group(1)
    try:
        return date.fromisoformat(f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}").isoformat()
    except ValueError:
        return None


def validate_rolling_research_account_snapshot_provenance(
    *,
    account_root: Path,
    snapshot: Mapping[str, object],
    as_of_date: str,
    lane_id: str,
) -> str | None:
    """Validate one research snapshot against its own isolated epoch and ledger."""
    try:
        research_identity = _load_research_account_identity(
            account_root=account_root,
            lane_id=lane_id,
        )
    except ValueError as exc:
        return str(exc)
    if str(snapshot.get("epoch_id") or "") != str(
        research_identity.get("epoch_id") or ""
    ):
        return "account_snapshot_epoch_mismatch"
    evidence = _dict_or_empty(snapshot.get("evidence"))
    epoch_seed_evidence = _dict_or_empty(
        evidence.get("account_epoch_initial_capital_seed")
    )
    if evidence.get("research_only") is not True and epoch_seed_evidence.get(
        "research_only"
    ) is not True:
        return "account_snapshot_research_boundary_invalid"
    # Snapshots written before lane_id was added remain readable; newly
    # materialized snapshots always include it.  If present, it must agree
    # with the account root identity.
    evidence_lane = str(evidence.get("lane_id") or "").strip()
    if evidence_lane and evidence_lane != str(lane_id):
        return "account_snapshot_lane_mismatch"
    evidence_seed_digest = str(evidence.get("seed_state_digest") or "").strip()
    if not evidence_seed_digest:
        evidence_seed_digest = str(
            epoch_seed_evidence.get("seed_state_digest")
            or ""
        ).strip()
    if evidence_seed_digest and evidence_seed_digest != str(
        research_identity.get("seed_state_digest") or ""
    ):
        return "account_snapshot_seed_mismatch"
    source_value = str(evidence.get("source") or "").strip()
    expected_ledger = (account_root / "account_events.jsonl").resolve()
    source_prefix = "ssot("
    if not source_value.startswith(source_prefix) or not source_value.endswith(")"):
        return "account_snapshot_source_mismatch"
    source_path_text = source_value[len(source_prefix) : -1].strip().replace("\\", "/")
    source_path = Path(source_path_text)
    if not source_path.is_absolute():
        # Snapshots may be produced on the host and validated in Docker.  A
        # project-relative path is equivalent only when it resolves to this
        # lane's own ledger; no suffix or basename matching is accepted.
        # Replay account roots live under ``runtime_data/replay`` rather than
        # ``ai_trading``.  Resolve project-relative ledger references from the
        # process project root first; only fall back to the legacy ai_trading
        # parent rule when that path is not present.
        project_root = Path.cwd()
        candidate = (project_root / source_path).resolve()
        if not candidate.is_file():
            legacy_root = next(
                (
                    parent.parent
                    for parent in (account_root, *account_root.parents)
                    if parent.name == "ai_trading"
                ),
                account_root.parent.parent,
            )
            candidate = (legacy_root / source_path).resolve()
        source_path = candidate
        if source_path != expected_ledger and source_path_text.replace("\\", "/").endswith(
            f"ai_trading/runtime/accounts/{lane_id}/account_events.jsonl"
        ):
            # Test and Docker snapshots may carry the canonical project-relative
            # lane path while their isolated ledger lives under a temporary or
            # replay root.  The lane segment is part of the contract; map only
            # this exact canonical form to the already resolved lane ledger.
            source_path = expected_ledger
    try:
        source_path = source_path.resolve()
    except OSError:
        return "account_snapshot_source_mismatch"
    if source_path != expected_ledger:
        return "account_snapshot_source_mismatch"
    epoch = _read_json_dict(account_root / "account_epoch.json")
    reset_at = str(epoch.get("reset_at") or "")
    try:
        reset_day = date.fromisoformat(reset_at[:10])
    except ValueError:
        return "account_epoch_reset_at_invalid"
    try:
        snapshot_day = date.fromisoformat(str(as_of_date))
    except ValueError:
        return "account_snapshot_as_of_date_invalid"
    ledger_events = AccountLedger(
        paths=AccountLedgerPaths(base_dir=account_root)
    ).load_events()
    for event in ledger_events:
        payload = _dict_or_empty(event.get("payload"))
        try:
            event_day = date.fromisoformat(str(event.get("event_time") or "")[:10])
        except ValueError:
            return "account_fill_event_time_invalid"
        if event_day > snapshot_day:
            # The ledger is append-only and may already contain later events;
            # a PIT snapshot must validate only its own event prefix.
            continue
        if event_day <= reset_day:
            # Seed events may retain their original official source identity,
            # but only before (or on) the cloned epoch reset boundary.  A
            # formal event after reset is contamination and must be rejected
            # below rather than silently treated as copied seed history.
            continue
        seed_day = str(research_identity.get("seed_as_of_date") or "").strip()
        if (
            str(payload.get("source_scope") or "") == "official_team_plan"
            and seed_day
            and event_day <= date.fromisoformat(seed_day)
            and str(event.get("event_id") or "").startswith("formal_daily_")
        ):
            # Formal events up to the explicit seed date are the immutable
            # starting state copied from the formal SSOT.  Events after that
            # boundary must be research_track_plan events and are contamination.
            continue
        if (
            str(payload.get("source_scope") or "") == "official_team_plan"
            and str(event.get("type") or "") != "fill"
        ):
            # Reject every post-seed formal event, including receipts.  Limiting
            # this guard to fills would let a foreign formal execution receipt
            # enter the lane ledger without being detected.
            return "account_event_research_scope_invalid"
        if str(event.get("type") or "") not in {"fill", "execution_receipt"}:
            continue
        if event.get("type") == "execution_receipt" and (
            str(lane_id) != "A" or payload.get("execution_scope") != "unified_a_account"
        ):
            return "account_event_research_scope_invalid"
        required = (
            "source_scope",
            "source_epoch_id",
            "source_plan_date",
            "source_execution_date",
            "source_plan_path",
            "source_plan_sha256",
        )
        if any(not str(payload.get(field) or "").strip() for field in required):
            return "account_fill_research_provenance_missing"
        if str(payload.get("source_scope")) != "research_track_plan":
            return "account_fill_research_scope_invalid"
        if str(payload.get("source_epoch_id")) != str(
            research_identity.get("epoch_id") or ""
        ):
            return "account_fill_research_epoch_mismatch"
        if str(payload.get("source_execution_date")) != event_day.isoformat():
            return "account_fill_research_execution_date_mismatch"
        if len(str(payload.get("source_plan_sha256") or "")) != 64 or any(
            character not in "0123456789abcdef"
            for character in str(payload.get("source_plan_sha256") or "")
        ):
            return "account_fill_research_plan_hash_invalid"
        plan_path, plan_error = _resolve_research_plan_reference(
            account_root=account_root,
            lane_id=lane_id,
            source_plan_path=str(payload.get("source_plan_path") or ""),
        )
        if plan_error is not None or plan_path is None:
            return plan_error or "account_fill_research_plan_missing"
        try:
            actual_hash = _file_sha256(plan_path)
        except OSError:
            return "account_fill_research_plan_missing"
        if actual_hash != str(payload.get("source_plan_sha256") or ""):
            return "account_fill_research_plan_hash_mismatch"
    # A is one unified portfolio whose four-seat seed is aggregated into the
    # synthetic A seat.  The validator must use the same seat semantics as the
    # writer; the default formal-seat configuration would reject valid A seed
    # snapshots with ``account_snapshot_seed_seat_invalid``.
    is_unified_a = str(lane_id) == "A"
    snapshot_service = _build_account_snapshot_service(
        account_root=account_root,
        seat_ids=("A",) if is_unified_a else None,
        aggregate_to_seat_id="A" if is_unified_a else None,
    )
    return snapshot_service.validate_snapshot_provenance(
        snapshot=snapshot,
        as_of_date=as_of_date,
        require_provenance=True,
    )


def build_replay_account_seats(snapshot: Mapping[str, object]) -> JsonDict:
    """Project canonical snapshot cash maps into the replay seat view."""
    seats = _dict_or_empty(snapshot.get("seats"))
    if not seats:
        return {}
    seat_cash = _dict_or_empty(snapshot.get("seat_cash_by_id"))
    seat_reserved_cash = _dict_or_empty(snapshot.get("seat_reserved_cash_by_id"))
    seat_deployable_cash = _dict_or_empty(snapshot.get("seat_deployable_cash_by_id"))
    out: JsonDict = {}
    for seat_id, raw_seat in seats.items():
        seat = _dict_or_empty(raw_seat)
        cash = _float_or_zero(seat.get("cash"))
        if "cash" not in seat:
            cash = _float_or_zero(seat_cash.get(str(seat_id)))
        reserved_cash = _float_or_zero(
            seat.get("reserved_cash", seat_reserved_cash.get(str(seat_id)))
        )
        deployable_cash = _float_or_zero(
            seat.get("deployable_cash", seat_deployable_cash.get(str(seat_id)))
        )
        if "deployable_cash" not in seat and str(seat_id) not in seat_deployable_cash:
            deployable_cash = max(0.0, cash - reserved_cash)
        seat["cash"] = float(cash)
        seat["reserved_cash"] = float(reserved_cash)
        seat["deployable_cash"] = float(deployable_cash)
        out[str(seat_id)] = seat
    return out


def _resolve_plan_cost_model(plan_payloads: Sequence[Mapping[str, object]]) -> tuple[float, float]:
    if not plan_payloads:
        raise ValueError("rolling_research_account_plan_cost_model_missing")
    observed: set[tuple[float, float]] = set()
    for payload in plan_payloads:
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        cost_model = _dict_or_empty(metadata.get("cost_model"))
        commission_raw = cost_model.get("commission")
        slippage_raw = cost_model.get("slippage")
        if (
            isinstance(commission_raw, bool)
            or isinstance(slippage_raw, bool)
            or not isinstance(commission_raw, (str, int, float))
            or not isinstance(slippage_raw, (str, int, float))
        ):
            raise ValueError("rolling_research_account_plan_cost_model_values_invalid")
        try:
            commission = float(commission_raw)
            slippage = float(slippage_raw)
        except (ValueError, OverflowError) as exc:
            raise ValueError("rolling_research_account_plan_cost_model_values_invalid") from exc
        if (
            not math.isfinite(commission)
            or not math.isfinite(slippage)
            or commission < 0.0
            or slippage < 0.0
        ):
            raise ValueError("rolling_research_account_plan_cost_model_values_invalid")
        observed.add((commission, slippage))
    if len(observed) > 1:
        raise ValueError("rolling_research_account_plan_cost_model_mismatch")
    return next(iter(observed))


def _validate_research_fill_provenance(
    *,
    fill: Mapping[str, object],
    research_identity: Mapping[str, object],
    prior_snapshot_date: str,
    execution_date: str,
    account_root: Path | None = None,
    lane_id: str | None = None,
) -> None:
    """Reject a research fill before it can become an untraceable ledger fact."""
    required = (
        "source_scope",
        "source_epoch_id",
        "source_plan_date",
        "source_execution_date",
        "source_plan_path",
        "source_plan_sha256",
    )
    if any(not str(fill.get(field) or "").strip() for field in required):
        raise ValueError("rolling_research_account_fill_provenance_missing")
    if str(fill.get("source_scope")) != "research_track_plan":
        raise ValueError("rolling_research_account_fill_scope_invalid")
    if str(fill.get("source_epoch_id")) != str(research_identity.get("epoch_id") or ""):
        raise ValueError("rolling_research_account_fill_epoch_mismatch")
    if str(fill.get("source_plan_date")) != str(prior_snapshot_date):
        raise ValueError("rolling_research_account_fill_plan_date_mismatch")
    if str(fill.get("source_execution_date")) != str(execution_date):
        raise ValueError("rolling_research_account_fill_execution_date_mismatch")
    if len(str(fill.get("source_plan_sha256") or "")) != 64:
        raise ValueError("rolling_research_account_fill_plan_hash_invalid")
    if account_root is not None and lane_id is not None:
        plan_path, plan_error = _resolve_research_plan_reference(
            account_root=account_root,
            lane_id=str(lane_id),
            source_plan_path=str(fill.get("source_plan_path") or ""),
        )
        if plan_error is not None or plan_path is None:
            raise ValueError(
                "rolling_research_account_fill_plan_"
                + ("missing" if plan_error == "account_fill_research_plan_missing" else "path_invalid")
            )
        try:
            actual_hash = _file_sha256(plan_path)
        except OSError as exc:
            raise ValueError("rolling_research_account_fill_plan_missing") from exc
        if actual_hash != str(fill.get("source_plan_sha256") or ""):
            raise ValueError("rolling_research_account_fill_plan_hash_mismatch")


def _snapshot_history_dir(account_root: Path) -> Path:
    return (
        account_root
        if account_root.name == "account_snapshot_history"
        else account_root / "account_snapshot_history"
    )


def _read_frozen_unified_a_final(path: Path) -> tuple[JsonDict, str]:
    raw = path.read_bytes()
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ValueError("unified_a_execution_final_plan_invalid")
    return dict(payload), hashlib.sha256(raw).hexdigest()


def _unified_a_plan_set_digest(plan: Mapping[str, object]) -> str:
    orders = _dict_or_empty(plan.get("trading_plan")).get("orders")
    if not isinstance(orders, list):
        raise ValueError("unified_a_execution_receipt_plan_not_executable")
    parsed_orders: list[JsonDict] = []
    for index, row in enumerate(orders):
        if not isinstance(row, dict):
            raise ValueError("unified_a_execution_plan_order_invalid")
        symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
        side = str(row.get("action") or row.get("action_type") or row.get("side") or "").strip().lower()
        quantity = _float_or_zero(row.get("quantity"))
        if not symbol or side not in {"buy", "sell"} or not math.isfinite(quantity) or quantity <= 0.0:
            raise ValueError("unified_a_execution_plan_order_invalid")
        parsed_orders.append({
            **dict(row), "symbol": symbol, "side": side, "quantity": quantity,
            "owner_trader": "A", "seat_id": "A", "source_index": index,
        })
    # Reuse the executor's canonical identity projection without acquiring or
    # recomputing market data; only its order-set component is needed here.
    identity = _build_execution_input_identity(
        market_snapshot={}, parsed_orders=parsed_orders,
        plan_date="", execution_date="", commission=0.0, slippage=0.0,
    )
    return str(identity["plan_set_digest"])


def _unified_a_execution_receipt_from_events(
    *, account_root: Path, plan_root: Path, plan_date: str, execution_date: str,
    events: Sequence[Mapping[str, object]],
) -> JsonDict | None:
    """Validate a persisted or prospective completed A execution batch."""
    receipts = [event for event in events if event.get("type") == "execution_receipt"
                and str(_dict_or_empty(event.get("payload")).get("source_scope") or "") == "research_track_plan"
                and (str(_dict_or_empty(event.get("payload")).get("source_execution_date") or "") == execution_date
                     or str(event.get("event_time") or "")[:10] == execution_date)]
    if not receipts:
        return None
    if len(receipts) != 1:
        raise ValueError("unified_a_execution_receipt_conflict")
    event = receipts[0]
    payload = _dict_or_empty(event.get("payload"))
    identity = _load_research_account_identity(account_root=account_root, lane_id="A")
    _validate_research_fill_provenance(
        fill=payload, research_identity=identity, prior_snapshot_date=plan_date,
        execution_date=execution_date, account_root=account_root, lane_id="A",
    )
    final_path = plan_root / "trading_plan_final.json"
    actual_plan, error = _resolve_research_plan_reference(
        account_root=account_root, lane_id="A", source_plan_path=str(payload.get("source_plan_path") or ""),
    )
    receipt_id = "unified_a_execution_receipt:" + hashlib.sha256(
        "|".join([str(identity["epoch_id"]), plan_date, execution_date]).encode()
    ).hexdigest()[:32]
    if (error is not None or actual_plan != final_path.resolve()
            or payload.get("execution_scope") != "unified_a_account"
            or payload.get("execution_semantics") != NAMED_SEAT_EXECUTION_SEMANTICS
            or event.get("event_id") != receipt_id
            or str(event.get("event_time") or "") != f"{execution_date}T09:30:00+08:00"):
        raise ValueError("unified_a_execution_receipt_identity_invalid")
    plan, final_sha256 = _read_frozen_unified_a_final(final_path)
    if payload.get("source_plan_sha256") != final_sha256:
        raise ValueError("unified_a_execution_receipt_final_hash_mismatch")
    orders = _dict_or_empty(plan.get("trading_plan")).get("orders")
    if plan.get("execution_allowed") is not True or not isinstance(orders, list):
        raise ValueError("unified_a_execution_receipt_plan_not_executable")
    counts: dict[str, int] = {}
    for key in ("order_count", "fill_count", "rejected_count", "blocked_buy_count", "skipped_sell_count", "partial_fill_count"):
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("unified_a_execution_receipt_counts_invalid")
        counts[key] = value
    if (counts["order_count"] != len(orders)
            or counts["fill_count"] + counts["rejected_count"] != counts["order_count"]
            or counts["blocked_buy_count"] + counts["skipped_sell_count"] != counts["rejected_count"]
            or counts["partial_fill_count"] > counts["fill_count"]):
        raise ValueError("unified_a_execution_receipt_counts_invalid")
    raw_execution_identity = _dict_or_empty(payload.get("execution_input_identity"))
    market_snapshot_raw = payload.get("execution_market_snapshot")
    market_snapshot_context = (
        dict(market_snapshot_raw)
        if isinstance(market_snapshot_raw, Mapping) and market_snapshot_raw
        else None
    )
    identity_interpretation = interpret_execution_input_identity(
        raw_execution_identity,
        expected_plan_date=plan_date,
        expected_execution_date=execution_date,
        market_snapshot=market_snapshot_context,
        ordered_symbols=[
            str(_dict_or_empty(row).get("symbol") or _dict_or_empty(row).get("asset_id") or "").strip()
            for row in orders
            if str(_dict_or_empty(row).get("symbol") or _dict_or_empty(row).get("asset_id") or "").strip()
        ],
    )
    if identity_interpretation.get("status") != "ok":
        if identity_interpretation.get("reason") == "identity_order_daily_digest_mismatch":
            raise ValueError("unified_a_execution_receipt_order_daily_digest_invalid")
        raise ValueError("unified_a_execution_receipt_input_invalid")
    execution_identity = dict(raw_execution_identity)
    quantity_version = execution_identity.get("buy_quantity_contract_version", "")
    if not isinstance(quantity_version, str) or quantity_version not in {"", BUY_QUANTITY_CONTRACT_VERSION}:
        raise ValueError("unified_a_execution_receipt_buy_quantity_contract_invalid")
    digest = execution_identity.pop("digest", None)
    commission, slippage = _resolve_plan_cost_model([plan])
    identity_scope = execution_identity.get("identity_scope")
    required_digests: tuple[str, ...] = (
        "daily_digest", "limit_digest", "suspend_digest", "calendar_digest",
        "market_snapshot_digest", "plan_set_digest",
    )
    if any(
        not isinstance(execution_identity.get(key), str)
        or not re.fullmatch(r"[0-9a-f]{64}", str(execution_identity.get(key)))
        for key in required_digests
    ):
        raise ValueError("unified_a_execution_receipt_input_invalid")
    if (not isinstance(digest, str) or _digest_payload(execution_identity) != digest
            or identity_scope not in SUPPORTED_NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPES
            or execution_identity.get("execution_semantics") != NAMED_SEAT_EXECUTION_SEMANTICS
            or execution_identity.get("plan_date") != plan_date
            or execution_identity.get("execution_date") != execution_date
            or execution_identity.get("market_snapshot_schema_version") != NAMED_SEAT_EXECUTION_MARKET_SNAPSHOT_SCHEMA_VERSION
            or execution_identity.get("plan_set_digest") != _unified_a_plan_set_digest(plan)
            or execution_identity.get("commission") != commission
            or execution_identity.get("slippage") != slippage):
        raise ValueError("unified_a_execution_receipt_input_invalid")
    matching_fills = []
    for candidate in events:
        row = _dict_or_empty(candidate.get("payload"))
        if candidate.get("type") != "fill" or (
            row.get("source_execution_date") != execution_date
            and str(candidate.get("event_time") or "")[:10] != execution_date
        ):
            continue
        if (row.get("execution_scope") != "unified_a_account"
                or row.get("owner_trader") != "A" or row.get("seat_id") != "A"
                or str(candidate.get("event_time") or "") != f"{execution_date}T09:30:00+08:00"):
            raise ValueError("unified_a_execution_receipt_fill_scope_invalid")
        _validate_research_fill_provenance(
            fill=row, research_identity=identity, prior_snapshot_date=plan_date,
            execution_date=execution_date, account_root=account_root, lane_id="A",
        )
        if row.get("source_plan_sha256") != payload.get("source_plan_sha256") or row.get("execution_input_digest") != digest:
            raise ValueError("unified_a_execution_receipt_fill_identity_invalid")
        matching_fills.append(candidate)
    if len(matching_fills) != counts["fill_count"]:
        raise ValueError("unified_a_execution_receipt_fill_count_mismatch")
    return payload


def load_unified_a_execution_receipt(
    *, account_root: Path, plan_root: Path, plan_date: str, execution_date: str,
) -> JsonDict | None:
    """Read a completed A slot without reconstructing or executing its orders."""
    events = AccountLedger(paths=AccountLedgerPaths(base_dir=account_root)).load_events()
    return _unified_a_execution_receipt_from_events(
        account_root=account_root, plan_root=plan_root, plan_date=plan_date,
        execution_date=execution_date, events=events,
    )


def _unified_a_receipt_summary(payload: Mapping[str, object], *, appended_fill_count: int) -> JsonDict:
    return {
        "execution_date": payload.get("source_execution_date"),
        "execution_semantics": payload.get("execution_semantics"),
        "execution_input_identity": _dict_or_empty(payload.get("execution_input_identity")),
        "appended_fill_count": appended_fill_count,
        "blocked_buy_count": payload.get("blocked_buy_count"),
        "skipped_sell_count": payload.get("skipped_sell_count"),
        "partial_fill_count": payload.get("partial_fill_count"),
        "rejected_order_count": payload.get("rejected_count"),
        "facts_only": True,
    }


def inspect_static_research_seed_account_root(*, account_root: Path) -> JsonDict:
    """Identify a root whose every account snapshot is an empty initial-cash seed."""
    history_dir = _snapshot_history_dir(account_root)
    inspected = 0
    static_seed_count = 0
    for snapshot_path in history_dir.glob("*_account_snapshot.json"):
        snapshot = _read_json_dict(snapshot_path)
        if not snapshot:
            continue
        inspected += 1
        evidence = _dict_or_empty(snapshot.get("evidence"))
        evidence_source = str(evidence.get("source") or "").strip()
        is_known_static_source = evidence_source in STATIC_RESEARCH_SEED_SOURCES
        # The AI replay seed predates the research_only marker but is
        # explicitly tagged not_governed_safe; accept that legacy marker as
        # static seed provenance without weakening checks for other sources.
        static_marker_ok = bool(evidence.get("research_only")) or evidence_source == "replay_static_zero_cash_seed_v1"
        if is_known_static_source and static_marker_ok and bool(evidence.get("not_governed_safe")):
            static_seed_count += 1
    static_seed_only = inspected > 0 and static_seed_count == inspected
    if inspected == 0:
        return {
            "status": "blocked",
            "reason": "account_snapshot_root_seed_missing",
            "account_snapshot_root": str(account_root).replace("\\", "/"),
            "snapshot_history_dir": str(history_dir).replace("\\", "/"),
            "inspected_snapshot_count": 0,
            "static_research_seed_snapshot_count": 0,
            "facts_only": True,
        }
    return {
        "status": "requires_rolling_reconstruction" if static_seed_only else "ok",
        "reason": "static_research_initial_cash_snapshots" if static_seed_only else "ok",
        "account_snapshot_root": str(account_root).replace("\\", "/"),
        "snapshot_history_dir": str(history_dir).replace("\\", "/"),
        "inspected_snapshot_count": int(inspected),
        "static_research_seed_snapshot_count": int(static_seed_count),
        "facts_only": True,
    }


def prepare_rolling_research_account(
    *,
    seed_account_root: Path,
    output_root: Path,
    first_day: str,
    lane_id: str,
    copy_event_prefix: bool = True,
) -> JsonDict:
    """Create or safely resume the one-time seed used in a replay lane."""
    assert_isolated_research_account_root(account_root=output_root)
    normalized_lane = _normalize_lane_id(lane_id)
    # A rolling account may only be seeded from the formal accounting SSOT or
    # from an explicit static cash seed.  Never clone an existing A (or any
    # other research-only) account into a new lane: doing so copies its events
    # and can create a plausible-looking but unverifiable cross-lane history.
    source_root = _account_base_dir(seed_account_root)
    if source_root.resolve() == output_root.resolve():
        raise ValueError("rolling_research_account_seed_output_same_root")
    source_epoch = _read_json_dict(source_root / "account_epoch.json")
    if bool(source_epoch.get("research_only")) or str(
        source_epoch.get("source") or ""
    ).startswith(ROLLING_RESEARCH_SEED_SOURCE):
        raise ValueError("rolling_research_account_research_seed_forbidden")
    source_lane = str(source_epoch.get("lane_id") or "").strip()
    if source_lane:
        raise ValueError("rolling_research_account_seed_lane_forbidden")
    source_path = _snapshot_history_dir(seed_account_root) / f"{first_day}_account_snapshot.json"
    source_snapshot = _read_json_dict(source_path)
    if str(source_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_initial_snapshot_missing")
    initial_cash = _float_or_zero(source_snapshot.get("cash"))
    initial_value = _float_or_zero(source_snapshot.get("current_portfolio_value"))
    if initial_cash < 0.0 or initial_value <= 0.0:
        raise ValueError("rolling_research_account_initial_cash_invalid")
    source_evidence = _dict_or_empty(source_snapshot.get("evidence"))
    source_evidence_path = str(source_evidence.get("source") or "")
    normalized_source_evidence_path = source_evidence_path.replace("\\", "/")
    if (
        "ai_trading/runtime/" in normalized_source_evidence_path
        or "runtime/replay/" in normalized_source_evidence_path
    ):
        raise ValueError("rolling_research_account_research_seed_forbidden")
    seed_state_digest = _seed_state_digest(source_snapshot)
    epoch_id = (
        f"research_{normalized_lane.lower()}_{str(first_day).replace('-', '')}_"
        f"{seed_state_digest[:12]}"
    )
    if not copy_event_prefix:
        epoch_id += "_snapshot_v1"
    research_identity: JsonDict = {
        "source": ROLLING_RESEARCH_SEED_SOURCE,
        "lane_id": normalized_lane,
        "seed_state_digest": seed_state_digest,
        "epoch_id": epoch_id,
        "seed_source_epoch_id": str(source_epoch.get("epoch_id") or ""),
        "seed_as_of_date": str(first_day),
        "research_only": True,
    }
    source_has_provenance = all(
        source_snapshot.get(field) not in (None, "")
        for field in ("epoch_id", "source_event_count", "source_events_sha256")
    ) and (source_root / "account_epoch.json").is_file()
    validated_source_epoch: JsonDict = {}
    cloned_seed_events: list[JsonDict] = []
    if not copy_event_prefix and not source_has_provenance:
        raise ValueError("rolling_research_snapshot_seed_requires_formal_provenance")
    if source_has_provenance:
        validated_source_epoch, cloned_seed_events = _validated_seed_event_prefix(
            seed_account_root=seed_account_root,
            source_snapshot=source_snapshot,
            first_day=first_day,
        )
    if output_root.exists():
        existing_snapshot_path = _snapshot_history_dir(output_root) / f"{first_day}_account_snapshot.json"
        existing_snapshot = _read_json_dict(existing_snapshot_path)
        existing_evidence = _dict_or_empty(existing_snapshot.get("evidence"))
        existing_epoch = _read_json_dict(output_root / "account_epoch.json")
        expected_seed_path = str(source_path).replace("\\", "/")
        existing_seed_path = str(existing_evidence.get("seed_account_snapshot_path") or "").replace("\\", "/")
        is_matching_seed = (
            str(existing_snapshot.get("status") or "").strip().lower() == "ok"
            and str(existing_evidence.get("source") or "")
            == f"ssot({(output_root / 'account_events.jsonl').as_posix()})"
            and bool(existing_evidence.get("research_only"))
            and str(existing_evidence.get("lane_id") or "") == normalized_lane
            and str(existing_evidence.get("seed_state_digest") or "")
            == seed_state_digest
            and existing_seed_path == expected_seed_path
            and _float_or_zero(existing_snapshot.get("cash")) == initial_cash
            and _float_or_zero(existing_snapshot.get("current_portfolio_value")) == initial_value
            and _digest_payload(_seed_account_state(existing_snapshot))
            == _digest_payload(_seed_account_state(source_snapshot))
            and str(existing_snapshot.get("epoch_id") or "") == epoch_id
            and str(existing_epoch.get("epoch_id") or "") == epoch_id
            and str(existing_epoch.get("source") or "")
            == ROLLING_RESEARCH_SEED_SOURCE
            and bool(existing_epoch.get("research_only"))
            and str(existing_epoch.get("lane_id") or "") == normalized_lane
            and str(existing_epoch.get("seed_state_digest") or "")
            == seed_state_digest
            and bool(_snapshot_seats(existing_snapshot))
        )
        if is_matching_seed:
            is_matching_seed = (
                validate_rolling_research_account_snapshot_provenance(
                    account_root=output_root,
                    snapshot=existing_snapshot,
                    as_of_date=first_day,
                    lane_id=normalized_lane,
                )
                is None
            )
        if not is_matching_seed:
            raise ValueError("rolling_research_account_output_root_incompatible")
        return {
            "status": "ok",
            "account_snapshot_root": str(output_root).replace("\\", "/"),
            "seed_snapshot_path": str(existing_snapshot_path).replace("\\", "/"),
            "initial_cash": float(initial_cash),
            "initial_value": float(initial_value),
            "research_account_identity": research_identity,
            "resumed": True,
            "facts_only": True,
        }
    if not source_has_provenance and _dict_or_empty(source_snapshot.get("positions")):
        raise ValueError(
            "rolling_research_account_nonempty_seed_requires_ledger_provenance"
        )

    history_dir = output_root / "account_snapshot_history"
    reset_at = str(source_epoch.get("reset_at") or "").strip()
    initial_capital = _float_or_zero(source_epoch.get("initial_capital"))
    if not source_has_provenance or not copy_event_prefix:
        reset_at = f"{first_day}T00:00:00+08:00"
        initial_capital = float(initial_value)
    snapshot_seed_fields: JsonDict = {}
    if not copy_event_prefix:
        state = _seed_account_state(source_snapshot)
        snapshot_seed_fields = {
            "seed_mode": "snapshot_v1",
            "initial_state": state,
            "initial_state_digest": _digest_payload(state),
            "initial_state_source": {
                "snapshot_path": source_path.as_posix(),
                "snapshot_sha256": _file_sha256(source_path),
                "epoch_id": str(validated_source_epoch.get("epoch_id") or ""),
                "events_sha256": str(source_snapshot.get("source_events_sha256") or ""),
            },
        }
    _write_json_atomic(
        output_root / "account_epoch.json",
        {
            "schema_version": 1,
            "epoch_id": epoch_id,
            "reset_at": reset_at,
            "initial_capital": float(initial_capital),
            "source": ROLLING_RESEARCH_SEED_SOURCE,
            "lane_id": normalized_lane,
            "seed_state_digest": seed_state_digest,
            "seed_source_epoch_id": str(source_epoch.get("epoch_id") or ""),
            "seed_as_of_date": str(first_day),
            "research_only": True,
            **snapshot_seed_fields,
        },
    )
    if source_has_provenance and copy_event_prefix:
        AccountLedger(
            paths=AccountLedgerPaths(base_dir=output_root)
        ).append_events_atomically(cloned_seed_events)
        snapshot_service = _build_account_snapshot_service(
            account_root=output_root,
        )
        if snapshot_service.try_build_account_config(as_of_date=first_day) is None:
            raise ValueError("rolling_research_account_seed_replay_not_ready")
        seed_snapshot = _read_json_dict(
            history_dir / f"{first_day}_account_snapshot.json"
        )
        if _digest_payload(_seed_account_state(seed_snapshot)) != _digest_payload(
            _seed_account_state(source_snapshot)
        ):
            raise ValueError("rolling_research_account_seed_replay_state_mismatch")
    else:
        AccountLedger(
            paths=AccountLedgerPaths(base_dir=output_root)
        ).append_events_atomically([])
        seed_snapshot = dict(source_snapshot)
        seed_snapshot["as_of_date"] = str(first_day)
        seed_snapshot["epoch_id"] = epoch_id
        seed_snapshot["source_event_count"] = 0
        seed_snapshot["source_events_sha256"] = _event_prefix_sha256([])
        seed_snapshot["seats"] = build_replay_account_seats(source_snapshot)
    if not seed_snapshot.get("seats"):
        raise ValueError("account_snapshot_seats_missing")
    seed_snapshot = _apply_research_snapshot_identity(
        account_root=output_root,
        snapshot=seed_snapshot,
        research_identity=research_identity,
    )
    evidence = _dict_or_empty(seed_snapshot.get("evidence"))
    # ``source`` identifies the ledger that owns the persisted snapshot facts.
    # Keep seed provenance in its dedicated fields below; overloading source
    # with the seed label makes a research snapshot look like it came from the
    # formal account or from a non-existent ledger.
    evidence["seed_account_snapshot_path"] = str(source_path).replace("\\", "/")
    evidence["seed_account_snapshot_source"] = str(
        _dict_or_empty(source_snapshot.get("evidence")).get("source") or ""
    )
    seed_snapshot["evidence"] = evidence
    _write_json_atomic(history_dir / f"{first_day}_account_snapshot.json", seed_snapshot)
    failure = validate_rolling_research_account_snapshot_provenance(
        account_root=output_root,
        snapshot=seed_snapshot,
        as_of_date=first_day,
        lane_id=normalized_lane,
    )
    if failure:
        raise ValueError(
            f"rolling_research_account_seed_replay_provenance_invalid:{failure}"
        )
    return {
        "status": "ok",
        "account_snapshot_root": str(output_root).replace("\\", "/"),
        "seed_snapshot_path": str(history_dir / f"{first_day}_account_snapshot.json").replace("\\", "/"),
        "initial_cash": float(initial_cash),
        "initial_value": float(initial_value),
        "research_account_identity": research_identity,
        "facts_only": True,
    }


def build_account_config_from_rolling_snapshot(
    *,
    account_root: Path,
    as_of_date: str,
    lane_id: str,
) -> JsonDict:
    """Return the first-day account config without reinterpreting the seed as an event ledger."""
    research_identity = _load_research_account_identity(
        account_root=account_root,
        lane_id=lane_id,
    )
    snapshot_path = _snapshot_history_dir(account_root) / f"{as_of_date}_account_snapshot.json"
    snapshot = _read_json_dict(snapshot_path)
    if str(snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_snapshot_not_ready")
    snapshot_failure = validate_rolling_research_account_snapshot_provenance(
        account_root=account_root,
        snapshot=snapshot,
        as_of_date=as_of_date,
        lane_id=lane_id,
    )
    if snapshot_failure:
        raise ValueError(
            f"rolling_research_account_snapshot_provenance_invalid:{snapshot_failure}"
        )
    positions_raw = _dict_or_empty(snapshot.get("positions"))
    positions: JsonDict = {}
    for symbol, row in positions_raw.items():
        if isinstance(row, dict):
            positions[str(symbol)] = dict(row)
    total_value = _float_or_zero(snapshot.get("current_portfolio_value"))
    cash = _float_or_zero(snapshot.get("cash"))
    if total_value <= 0.0 or cash < 0.0:
        raise ValueError("rolling_research_account_snapshot_values_invalid")
    seats = build_replay_account_seats(snapshot)
    if not seats:
        raise ValueError("rolling_research_account_snapshot_seats_missing")
    return {
        "as_of_date": str(as_of_date),
        "timezone": str(snapshot.get("timezone") or "Asia/Shanghai"),
        "source": f"ssot({account_root.as_posix()})",
        "research_only": True,
        # Team facts are lane-owned; keep ``last`` and history files under the
        # concrete account root so sibling research lanes cannot overwrite them.
        "research_root": str(account_root).replace("\\", "/"),
        "account_recovery_evidence_history_dir": str(_snapshot_history_dir(account_root)).replace("\\", "/"),
        "positions_schema_version": "account_positions_v1",
        "total_value": float(total_value),
        "cash": float(cash),
        "available_cash": float(cash),
        "positions": positions,
        "risk_inputs": {
            "current_portfolio_value": float(total_value),
            "peak_portfolio_value": _float_or_zero(snapshot.get("peak_portfolio_value")),
            "day_start_portfolio_value": _float_or_zero(snapshot.get("day_start_portfolio_value")),
            "intraday_peak_portfolio_value": _float_or_zero(
                snapshot.get("intraday_peak_portfolio_value")
            ),
        },
        "seats": seats,
        "research_account_identity": research_identity,
    }


def _research_plan_orders(
    orders: Sequence[object], *, default_owner: str, unified_a_execution: bool = False,
) -> list[JsonDict]:
    return [
        {
            **row,
            "owner_trader": "A" if unified_a_execution else str(row.get("owner_trader") or default_owner),
            "seat_id": "A" if unified_a_execution else str(row.get("seat_id") or row.get("owner_trader") or default_owner),
        }
        for row in orders
        if isinstance(row, dict)
    ]


def _read_named_seat_replay_plans(
    *, plan_day_root: Path, trader_types: Sequence[str],
) -> list[tuple[Path, JsonDict, list[JsonDict]]]:
    plan_inputs: list[tuple[Path, JsonDict, list[JsonDict]]] = []
    for trader_type in trader_types:
        if trader_type == "default":
            continue
        plan_path = plan_day_root / f"trading_plan_{trader_type}.json"
        payload = _read_json_dict(plan_path)
        if not payload:
            raise ValueError(f"rolling_research_resume_plan_missing:{plan_day_root.name}:{trader_type}")
        orders = _dict_or_empty(payload.get("trading_plan")).get("orders")
        if not isinstance(orders, list) or any(not isinstance(order, dict) for order in orders):
            raise ValueError(f"rolling_research_plan_orders_invalid:{plan_day_root.name}:{trader_type}")
        rows = _research_plan_orders(orders, default_owner=trader_type)
        plan_inputs.append((plan_path, payload, rows))
    return plan_inputs


def read_named_seat_replay_plan_set_digest(*, plan_day_root: Path, trader_types: Sequence[str]) -> str:
    """Read the F/R replay orders in the same order and seat scope as execution."""
    inputs = _read_named_seat_replay_plans(plan_day_root=plan_day_root, trader_types=trader_types)
    return build_named_seat_plan_set_digest([order for _, _, rows in inputs for order in rows])


def append_prior_plan_fills_and_build_next_account_config(
    *,
    account_root: Path,
    prior_plan_day_root: Path,
    prior_snapshot_date: str,
    execution_date: str,
    trader_types: Sequence[str],
    lane_id: str,
    execution_market_snapshot: Mapping[str, object] | None = None,
    execution_market_snapshot_provider: NamedSeatExecutionMarketSnapshotProvider | None = None,
) -> tuple[JsonDict, JsonDict]:
    """Apply named-seat canonical orders at T+1 and derive the T+1 account snapshot."""
    # This is a research-only writer.  Keep the isolation boundary at the
    # public write entry itself so a future caller cannot accidentally route
    # replay fills into the formal accounting tree before identity loading.
    assert_isolated_research_account_root(account_root=account_root)
    research_identity = _load_research_account_identity(
        account_root=account_root,
        lane_id=lane_id,
    )
    prior_snapshot = _read_json_dict(
        _snapshot_history_dir(account_root) / f"{prior_snapshot_date}_account_snapshot.json"
    )
    if str(prior_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_prior_snapshot_missing")
    ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=account_root))
    plan_payloads: list[JsonDict] = []
    canonical_orders: list[JsonDict] = []
    unified_a_execution = str(lane_id) == "A"
    frozen_a_final_payload: JsonDict = {}
    frozen_a_final_sha256 = ""

    def append_plan_orders(orders: list[JsonDict], plan_path: Path, plan_sha256: str) -> None:
        for row in orders:
            canonical_orders.append(
                {
                    **row,
                    "source_scope": "research_track_plan",
                    "source_epoch_id": str(research_identity.get("epoch_id") or ""),
                    "source_plan_date": str(prior_snapshot_date),
                    "source_execution_date": str(execution_date),
                    "source_plan_path": str(plan_path).replace("\\", "/"),
                    "source_plan_sha256": plan_sha256,
                }
            )

    if str(lane_id) == "A":
        # A is one portfolio.  Consume the immutable final plan once; the
        # per-trader files remain source/attribution views and must not create
        # four independent cash boxes or duplicate orders.
        plan_path = prior_plan_day_root / "trading_plan_final.json"
        if plan_path.exists():
            frozen_a_final_payload, frozen_a_final_sha256 = _read_frozen_unified_a_final(plan_path)
        plan_payload = frozen_a_final_payload
        if plan_payload:
            plan_payloads.append(plan_payload)
            trading_plan = _dict_or_empty(plan_payload.get("trading_plan"))
            orders = trading_plan.get("orders")
            if isinstance(orders, list):
                plan_sha256 = frozen_a_final_sha256
                append_plan_orders(
                    _research_plan_orders(orders, default_owner="A", unified_a_execution=True), plan_path, plan_sha256,
                )
        else:
            # Bootstrap compatibility for an empty pre-cutover seed: older
            # fixtures may only contain per-seat plan files.  Once an A epoch
            # has history/positions, the guard below prevents this path from
            # mixing legacy and unified semantics.
            for trader_type in trader_types:
                if str(trader_type) == "default":
                    continue
                legacy_path = prior_plan_day_root / f"trading_plan_{trader_type}.json"
                legacy_payload = _read_json_dict(legacy_path)
                legacy_plan = _dict_or_empty(legacy_payload.get("trading_plan"))
                legacy_orders = legacy_plan.get("orders")
                if not isinstance(legacy_orders, list):
                    continue
                plan_sha256 = _file_sha256(legacy_path)
                plan_payloads.append(legacy_payload)
                append_plan_orders(
                    _research_plan_orders(legacy_orders, default_owner="A", unified_a_execution=True),
                    legacy_path, plan_sha256,
                )
        # Legacy four-seat A snapshots are read-only inputs.  The account
        # snapshot reducer aggregates their events/lots into A below; no
        # history is rewritten or duplicated.
    else:
        for plan_path, plan_payload, orders in _read_named_seat_replay_plans(
            plan_day_root=prior_plan_day_root, trader_types=trader_types,
        ):
            plan_sha256 = _file_sha256(plan_path)
            plan_payloads.append(plan_payload)
            append_plan_orders(orders, plan_path, plan_sha256)

    commission, slippage = _resolve_plan_cost_model(plan_payloads)
    final_payload = frozen_a_final_payload
    receipt_enabled = unified_a_execution and final_payload.get("execution_allowed") is True
    if receipt_enabled:
        _unified_a_plan_set_digest(final_payload)
    receipt = load_unified_a_execution_receipt(
        account_root=account_root, plan_root=prior_plan_day_root,
        plan_date=prior_snapshot_date, execution_date=execution_date,
    ) if receipt_enabled else None
    if receipt_enabled:
        completed = _read_json_dict(_snapshot_history_dir(account_root) / f"{execution_date}_account_snapshot.json")
        if completed:
            if receipt is None:
                raise ValueError("unified_a_execution_completed_without_receipt")
            evidence = _dict_or_empty(completed.get("evidence"))
            if evidence.get("lane_id") == "A" and completed.get("seats"):
                return (
                    build_account_config_from_rolling_snapshot(account_root=account_root, as_of_date=execution_date, lane_id="A"),
                    _unified_a_receipt_summary(receipt, appended_fill_count=0),
                )
        if receipt is None:
            for event in ledger.load_events():
                payload = _dict_or_empty(event.get("payload"))
                if (event.get("type") == "fill"
                        and (payload.get("source_execution_date") == execution_date
                             or str(event.get("event_time") or "")[:10] == execution_date)):
                    raise ValueError("unified_a_execution_incomplete_slot")
    if unified_a_execution and receipt is not None and execution_market_snapshot is None:
        raise ValueError("unified_a_execution_receipt_market_snapshot_missing")
    execution_snapshot: Mapping[str, object] = prior_snapshot
    if unified_a_execution:
        if execution_market_snapshot is None:
            _require_holding_market_for_day(
                prior_snapshot=prior_snapshot,
                prior_snapshot_date=prior_snapshot_date,
                execution_date=execution_date,
            )
        # Reuse the canonical executor with one synthetic account seat.  The
        # resulting fills still carry source trader evidence from the final
        # plan, but cash/positions are evaluated once against the A total.
        execution_snapshot = dict(prior_snapshot)
        execution_snapshot["seat_cash_by_id"] = {
            "A": _float_or_zero(prior_snapshot.get("cash"))
        }
        execution_snapshot["seats"] = {
            "A": {
                "owner_trader": "A",
                "cash": _float_or_zero(prior_snapshot.get("cash")),
                "positions": {},
            }
        }
        aggregate_positions = _dict_or_empty(prior_snapshot.get("positions"))
        for symbol, value in aggregate_positions.items():
            position = _dict_or_empty(value)
            lots: list[JsonDict] = []
            for holding in _list_of_dicts(position.get("seat_holdings")):
                lots.extend(_list_of_dicts(holding.get("purchase_lots")))
            positions_snapshot = execution_snapshot.get("positions")
            if not isinstance(positions_snapshot, dict):
                positions_snapshot = {}
                execution_snapshot["positions"] = positions_snapshot
            positions_snapshot[str(symbol)] = {
                **position,
                "seat_holdings": [{
                    "owner_trader": "A",
                    "seat_id": "A",
                    "shares_total": _float_or_zero(position.get("shares")),
                    "purchase_lots": lots,
                }],
            }
    execution = execute_named_seat_orders_at_open(
        prior_snapshot=execution_snapshot,
        orders=canonical_orders,
        plan_date=str(prior_snapshot_date),
        execution_date=str(execution_date),
        commission=float(commission),
        slippage=float(slippage),
        execution_market_snapshot=execution_market_snapshot,
        execution_market_snapshot_provider=execution_market_snapshot_provider,
        require_research_provenance=True,
        require_order_limit_coverage=receipt_enabled,
        require_consistent_suspension=(str(lane_id) == "R" and execution_market_snapshot is not None),
    ) if receipt is None else {
        "execution_semantics": receipt.get("execution_semantics"),
        "execution_input_identity": receipt.get("execution_input_identity"),
        "fills": [], "orders": [],
    }
    raw_fills = execution.get("fills")
    raw_order_results = execution.get("orders")
    fills = [dict(row) for row in raw_fills if isinstance(row, dict)] if isinstance(raw_fills, list) else []
    order_results = (
        [dict(row) for row in raw_order_results if isinstance(row, dict)]
        if isinstance(raw_order_results, list)
        else []
    )
    appended_fill_count = 0
    valuation_prices: dict[str, float] | None = None
    if execution_market_snapshot is not None and str(lane_id) in {"R", "A"}:
        required_symbols = {
            str(symbol) for symbol, row in _dict_or_empty(prior_snapshot.get("positions")).items()
            if _float_or_zero(_dict_or_empty(row).get("shares")) > 0.0
        }
        required_symbols.update(str(row.get("symbol") or "") for row in fills)
        frozen = _normalise_execution_market_snapshot(
            execution_market_snapshot, required_symbols=sorted(required_symbols),
            plan_date=prior_snapshot_date, execution_date=execution_date,
        )
        if unified_a_execution and receipt is not None:
            receipt_input = _dict_or_empty(receipt.get("execution_input_identity"))
            if _digest_payload(frozen) != receipt_input.get("market_snapshot_digest"):
                raise ValueError("unified_a_execution_receipt_market_snapshot_mismatch")
        valuation_prices = {}
        raw_suspended = frozen.get("suspended_symbols")
        suspended = {str(symbol) for symbol in raw_suspended} if isinstance(raw_suspended, list) else set()
        for symbol, raw in _dict_or_empty(frozen.get("daily_by_symbol")).items():
            row = _dict_or_empty(raw)
            if row.get("suspended_without_bar"):
                if symbol in required_symbols:
                    prior_close = frozen_suspension_valuation_close(
                        symbol=symbol, row=row, suspended_symbols=suspended,
                    ) if str(lane_id) == "R" else None
                    if prior_close is None:
                        raise ValueError(f"rolling_research_frozen_valuation_price_unavailable:{symbol}")
                    valuation_prices[symbol] = prior_close
                continue
            valuation_prices[symbol] = _float_or_zero(row.get("close"))
    for fill in fills:
        _validate_research_fill_provenance(
            fill=fill,
            research_identity=research_identity,
            prior_snapshot_date=str(prior_snapshot_date),
            execution_date=str(execution_date),
            account_root=account_root,
            lane_id=str(lane_id),
        )
    # Validate the complete batch before appending any event, so a later
    # invalid source reference cannot leave an earlier fill persisted.
    execution_identity = _dict_or_empty(execution.get("execution_input_identity"))
    execution_input_digest = str(execution_identity.get("digest") or "")
    ledger_events: list[JsonDict] = []
    for fill in fills:
        ledger_events.append(
            {
                "event_id": str(fill.get("event_id") or ""),
                "event_time": f"{execution_date}T09:30:00+08:00",
                "type": "fill",
                "payload": {
                    "symbol": str(fill.get("symbol") or ""),
                    "side": str(fill.get("side") or ""),
                    "quantity": _float_or_zero(fill.get("quantity")),
                    "price": _float_or_zero(fill.get("price")),
                    "fees_total": _float_or_zero(fill.get("fees_total")),
                    "owner_trader": str(fill.get("owner_trader") or ""),
                    "seat_id": str(fill.get("seat_id") or ""),
                    # Account-level ownership is represented by the existing
                    # ledger enum ``global``; keep the unified A semantics
                    # explicit in a separate non-authoritative field.
                    "policy_scope": "global" if str(lane_id) == "A" else "seat",
                    "execution_scope": "unified_a_account" if str(lane_id) == "A" else "seat",
                    "execution_semantics": str(execution.get("execution_semantics") or ""),
                    "source_scope": "research_track_plan",
                    "source_epoch_id": str(research_identity.get("epoch_id") or ""),
                    "source_plan_date": str(fill.get("source_plan_date") or prior_snapshot_date),
                    "source_execution_date": str(execution_date),
                    "source_plan_path": str(fill.get("source_plan_path") or ""),
                    "source_plan_sha256": str(fill.get("source_plan_sha256") or ""),
                    "execution_input_digest": execution_input_digest,
                    "planned_price": _float_or_zero(fill.get("planned_price")),
                },
            }
        )
    rejected_orders = [row for row in order_results if str(row.get("status") or "").upper() == "REJECTED"]
    persisted_snapshot_path = _snapshot_history_dir(account_root) / (
        f"{execution_date}_account_snapshot.json"
    )
    settled_zero_snapshot: JsonDict | None = None
    if receipt_enabled and receipt is None:
        receipt_payload: JsonDict = {
            "source_scope": "research_track_plan",
            "execution_scope": "unified_a_account",
            "source_epoch_id": research_identity["epoch_id"],
            "source_plan_date": prior_snapshot_date,
            "source_execution_date": execution_date,
            "source_plan_path": (prior_plan_day_root / "trading_plan_final.json").as_posix(),
            "source_plan_sha256": frozen_a_final_sha256,
            "execution_semantics": execution.get("execution_semantics"),
            "execution_input_identity": _dict_or_empty(execution.get("execution_input_identity")),
            "order_count": len(order_results), "fill_count": len(fills),
            "rejected_count": len(rejected_orders),
            "blocked_buy_count": sum(1 for row in rejected_orders if row.get("side") == "buy"),
            "skipped_sell_count": sum(1 for row in rejected_orders if row.get("side") == "sell"),
            "partial_fill_count": sum(1 for row in order_results if row.get("status") == "PARTIALLY_FILLED"),
        }
        receipt_id = "unified_a_execution_receipt:" + hashlib.sha256(
            "|".join([str(research_identity["epoch_id"]), prior_snapshot_date, execution_date]).encode()
        ).hexdigest()[:32]
        ledger_events.append({
            "event_id": receipt_id, "event_time": f"{execution_date}T09:30:00+08:00",
            "type": "execution_receipt", "payload": receipt_payload,
        })
        if _file_sha256(prior_plan_day_root / "trading_plan_final.json") != frozen_a_final_sha256:
            raise ValueError("unified_a_execution_final_plan_changed")
        prospective_by_id = {str(event["event_id"]): event for event in ledger.load_events()}
        for event in ledger_events:
            event_id = str(event["event_id"])
            existing_event = prospective_by_id.get(event_id)
            if existing_event is not None and existing_event != event:
                raise ValueError(f"unified_a_execution_event_collision:{event_id}")
            prospective_by_id[event_id] = event
        validated_receipt = _unified_a_execution_receipt_from_events(
            account_root=account_root, plan_root=prior_plan_day_root,
            plan_date=prior_snapshot_date, execution_date=execution_date,
            events=list(prospective_by_id.values()),
        )
        if validated_receipt is None:
            raise ValueError("unified_a_execution_receipt_missing_before_append")
        appended_events = ledger.append_events_atomically(ledger_events)
        appended_fill_count = max(0, appended_events - 1)
        receipt = load_unified_a_execution_receipt(
            account_root=account_root, plan_root=prior_plan_day_root,
            plan_date=prior_snapshot_date, execution_date=execution_date,
        )
    elif not unified_a_execution:
        # A retry may produce no fills or use different event IDs. Check the
        # durable fills for the day before appending or rebuilding its snapshot.
        replayed_fill_ids = {str(event["event_id"]) for event in ledger_events}
        persisted_fill_ids: set[str] = set()
        for event in ledger.load_events():
            if event.get("type") != "fill":
                continue
            payload = _dict_or_empty(event.get("payload"))
            if (payload.get("source_execution_date") != execution_date
                    and str(event.get("event_time") or "")[:10] != execution_date):
                continue
            event_id = str(event["event_id"])
            if (not execution_input_digest
                    or payload.get("execution_input_digest") != execution_input_digest
                    or event_id not in replayed_fill_ids):
                raise ValueError(f"rolling_research_resume_execution_input_mismatch:{execution_date}")
            persisted_fill_ids.add(event_id)
        existing_snapshot = _read_json_dict(persisted_snapshot_path)
        if existing_snapshot.get("status") == "ok":
            if replayed_fill_ids != persisted_fill_ids:
                raise ValueError(f"rolling_research_resume_execution_input_mismatch:{execution_date}")
            if not persisted_fill_ids:
                evidence = _dict_or_empty(existing_snapshot.get("evidence"))
                original_digest = evidence.get("execution_input_digest")
                if not original_digest:
                    raise ValueError(f"rolling_research_resume_execution_input_unavailable:{execution_date}")
                if original_digest != execution_input_digest:
                    raise ValueError(f"rolling_research_resume_execution_input_mismatch:{execution_date}")
                failure = validate_rolling_research_account_snapshot_provenance(
                    account_root=account_root, snapshot=existing_snapshot,
                    as_of_date=execution_date, lane_id=lane_id,
                )
                if failure:
                    raise ValueError(f"rolling_research_account_snapshot_provenance_invalid:{failure}")
                settled_zero_snapshot = existing_snapshot
        if not ledger_events and not execution_input_digest:
            raise ValueError(f"rolling_research_resume_execution_input_unavailable:{execution_date}")
        if ledger_events:
            appended_fill_count = ledger.append_events_atomically(ledger_events)
    elif not receipt_enabled:
        for event in ledger_events:
            appended_fill_count += ledger.append_event(event)

    snapshot_service = _build_account_snapshot_service(
        account_root=account_root,
        ledger=ledger,
        seat_ids=("A",) if unified_a_execution else None,
        aggregate_to_seat_id="A" if unified_a_execution else None,
    )
    if settled_zero_snapshot is not None:
        account_config = snapshot_service.build_account_config_from_snapshot(
            snapshot=settled_zero_snapshot, as_of_date=execution_date,
        )
    elif valuation_prices is None:
        account_config = snapshot_service.try_build_account_config(as_of_date=str(execution_date))
    else:
        account_config = snapshot_service.try_build_account_config(
            as_of_date=str(execution_date), valuation_prices_by_symbol=valuation_prices,
        )
    if not isinstance(account_config, dict):
        raise ValueError("rolling_research_account_next_snapshot_not_ready")
    next_account_config = dict(account_config)
    next_account_config["research_root"] = str(account_root).replace("\\", "/")
    next_account_config["seats"] = build_replay_account_seats(account_config)
    if not next_account_config["seats"]:
        raise ValueError("rolling_research_account_next_snapshot_seats_missing")
    next_account_config["source"] = f"ssot({account_root.as_posix()})"
    account_snapshot = _dict_or_empty(next_account_config.get("account_snapshot"))
    account_snapshot["source"] = f"ssot({account_root.as_posix()})"
    next_account_config["account_snapshot"] = account_snapshot
    next_account_config["research_account_identity"] = research_identity
    # The canonical snapshot service intentionally keeps deployable cash in its
    # top-level cash maps.  This research lane also needs the enriched per-seat
    # projection on the persisted rolling snapshot so the next day reads the
    # same seat-level contract as the current account config.
    if settled_zero_snapshot is None:
        persisted_snapshot = _read_json_dict(persisted_snapshot_path)
        if str(persisted_snapshot.get("status") or "").strip().lower() != "ok":
            raise ValueError("rolling_research_account_next_snapshot_not_persisted")
        persisted_snapshot["seats"] = build_replay_account_seats(account_config)
        persisted_snapshot = _apply_research_snapshot_identity(
            account_root=account_root,
            snapshot=persisted_snapshot,
            research_identity=research_identity,
        )
        if not unified_a_execution and not ledger_events:
            evidence = _dict_or_empty(persisted_snapshot.get("evidence"))
            evidence["execution_input_digest"] = execution_input_digest
            persisted_snapshot["evidence"] = evidence
        _write_research_snapshot_once(
            path=persisted_snapshot_path,
            payload=persisted_snapshot,
            lane_id=lane_id,
        )
    account_snapshot = _apply_research_snapshot_identity(
        account_root=account_root,
        snapshot=account_snapshot,
        research_identity=research_identity,
    )
    next_account_config["account_snapshot"] = account_snapshot
    # The snapshot service owns balance/position facts, while this replay lane owns
    # the recovery-history boundary consumed by reentry governance.
    next_account_config["account_recovery_evidence_history_dir"] = str(
        _snapshot_history_dir(account_root)
    ).replace("\\", "/")
    if receipt is not None:
        return next_account_config, _unified_a_receipt_summary(receipt, appended_fill_count=appended_fill_count)
    rejected_orders = [
        row for row in order_results if str(row.get("status") or "").upper() == "REJECTED"
    ]
    return next_account_config, {
        "execution_date": str(execution_date),
        "execution_semantics": str(execution.get("execution_semantics") or ""),
        "execution_input_identity": execution_identity,
        "appended_fill_count": appended_fill_count,
        "blocked_buy_count": int(
            sum(1 for row in rejected_orders if str(row.get("side") or "").lower() == "buy")
        ),
        "skipped_sell_count": int(
            sum(1 for row in rejected_orders if str(row.get("side") or "").lower() == "sell")
        ),
        "partial_fill_count": int(
            sum(1 for row in order_results if str(row.get("status") or "").upper() == "PARTIALLY_FILLED")
        ),
        "rejected_order_count": len(rejected_orders),
        "facts_only": True,
    }


def carry_forward_research_account_snapshot(
    *,
    account_root: Path,
    prior_snapshot_date: str,
    execution_date: str,
    lane_id: str,
) -> tuple[JsonDict, JsonDict]:
    """Carry an isolated account forward without consuming a plan.

    This is used when the AI plan is unavailable.  The canonical snapshot
    reducer recomputes the next date from the same append-only ledger, so
    holdings/cash remain unchanged while T+1 sellability is updated and no
    fill event can be fabricated from a RAW continuity plan.
    """
    # Carry-forward persists a research snapshot and therefore must enforce
    # the same fail-closed boundary as the fill-appending writer.
    assert_isolated_research_account_root(account_root=account_root)
    research_identity = _load_research_account_identity(
        account_root=account_root,
        lane_id=lane_id,
    )
    prior_path = _snapshot_history_dir(account_root) / f"{prior_snapshot_date}_account_snapshot.json"
    prior_snapshot = _read_json_dict(prior_path)
    if str(prior_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_prior_snapshot_missing")
    _require_holding_market_for_day(
        prior_snapshot=prior_snapshot,
        prior_snapshot_date=prior_snapshot_date,
        execution_date=execution_date,
    )
    # A is a unified research account, so its ledger uses the aggregate A seat
    # rather than the four formal trader seat ids used by the default service.
    account_config = _build_account_snapshot_service(
        account_root=account_root,
        seat_ids=("A",),
        aggregate_to_seat_id="A",
    ).try_build_account_config(
        as_of_date=str(execution_date)
    )
    if not isinstance(account_config, dict):
        raise ValueError("rolling_research_account_carry_forward_not_ready")
    persisted_path = _snapshot_history_dir(account_root) / f"{execution_date}_account_snapshot.json"
    persisted = _read_json_dict(persisted_path)
    if str(persisted.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_carry_forward_snapshot_not_persisted")
    persisted["seats"] = build_replay_account_seats(account_config)
    persisted = _apply_research_snapshot_identity(
        account_root=account_root,
        snapshot=persisted,
        research_identity=research_identity,
    )
    _write_research_snapshot_once(path=persisted_path, payload=persisted, lane_id=lane_id)
    next_config = dict(account_config)
    next_config["research_root"] = str(account_root).replace("\\", "/")
    next_config["seats"] = build_replay_account_seats(account_config)
    next_config["research_account_identity"] = research_identity
    return next_config, {
        "execution_date": str(execution_date),
        "execution_semantics": "no_ai_plan_carry_forward",
        "appended_fill_count": 0,
        "account_write_performed": True,
        "plan_consumed": False,
        "facts_only": True,
    }


__all__ = [
    "append_prior_plan_fills_and_build_next_account_config",
    "assert_isolated_research_account_root",
    "build_account_config_from_rolling_snapshot",
    "carry_forward_research_account_snapshot",
    "inspect_static_research_seed_account_root",
    "prepare_rolling_research_account",
    "validate_rolling_research_account_snapshot_provenance",
]
