"""
文件路径：zservices/trading/production_aligned_replay_account_timeline.py
文件名：production_aligned_replay_account_timeline.py
文件职责：为 research formal-current replay 构建逐日滚动的隔离账户快照，复用正式账本、账户快照与 seat 账本语义。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from zservices.accounting.account_ledger import AccountLedger, AccountLedgerPaths
from zservices.accounting.account_snapshot_service import AccountSnapshotPaths, AccountSnapshotService
from zservices.trading.named_seat_order_execution import (
    NamedSeatExecutionMarketSnapshotProvider,
    execute_named_seat_orders_at_open,
)

JsonDict = dict[str, object]

STATIC_RESEARCH_SEED_SOURCE = "max_position_size_offline_compare.research_initial_cash"
ROLLING_RESEARCH_SEED_SOURCE = "production_aligned_replay.rolling_research_initial_seed_v2"
FORMAL_ACCOUNTING_ROOT = Path("runtime_data/accounting")
_LANE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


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


def _float_or_zero(value: object) -> float:
    if not isinstance(value, (int, float, str)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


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


def _validated_seed_event_prefix(
    *,
    seed_account_root: Path,
    source_snapshot: Mapping[str, object],
    first_day: str,
    research_epoch_id: str,
) -> tuple[JsonDict, list[JsonDict]]:
    source_root = _account_base_dir(seed_account_root)
    source_epoch = _read_json_dict(source_root / "account_epoch.json")
    source_ledger = AccountLedger(paths=AccountLedgerPaths(base_dir=source_root))
    source_service = AccountSnapshotService(
        ledger=source_ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=source_root),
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
        payload = _dict_or_empty(cloned.get("payload"))
        if str(payload.get("source_scope") or "") == "official_team_plan":
            payload["source_epoch_id"] = research_epoch_id
        cloned["payload"] = payload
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
    evidence["lane_id"] = str(research_identity.get("lane_id") or "")
    evidence["seed_state_digest"] = str(
        research_identity.get("seed_state_digest") or ""
    )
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
        "seed_state_digest": seed_state_digest,
        "epoch_id": epoch_id,
        "research_only": True,
    }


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
    if evidence.get("research_only") is not True:
        return "account_snapshot_research_boundary_invalid"
    if str(evidence.get("lane_id") or "") != str(lane_id):
        return "account_snapshot_lane_mismatch"
    if str(evidence.get("seed_state_digest") or "") != str(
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
        project_root = next(
            (
                parent.parent
                for parent in (account_root, *account_root.parents)
                if parent.name == "ai_trading"
            ),
            account_root.parent.parent,
        )
        source_path = project_root / source_path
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
        if str(event.get("type") or "") != "fill":
            continue
        payload = _dict_or_empty(event.get("payload"))
        try:
            event_day = date.fromisoformat(str(event.get("event_time") or "")[:10])
        except ValueError:
            return "account_fill_event_time_invalid"
        if event_day > snapshot_day:
            # The ledger is append-only and may already contain later events;
            # a PIT snapshot must validate only its own event prefix.
            continue
        event_id = str(event.get("event_id") or "")
        source_scope = str(payload.get("source_scope") or "")
        if event_day <= reset_day or (
            source_scope == "official_team_plan" and event_id.startswith("formal_daily_")
        ):
            # Seed events may retain their original official source identity;
            # the cloned epoch is the research boundary, not a new trade.  A
            # formal_daily event id is the durable marker for copied seed
            # history when the source account already spans multiple dates.
            continue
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
    snapshot_service = AccountSnapshotService(
        ledger=AccountLedger(paths=AccountLedgerPaths(base_dir=account_root)),
        snapshot_paths=AccountSnapshotPaths(base_dir=account_root),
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
    observed: set[tuple[float, float]] = set()
    for payload in plan_payloads:
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        cost_model = _dict_or_empty(metadata.get("cost_model"))
        commission = _float_or_zero(cost_model.get("commission"))
        slippage = _float_or_zero(cost_model.get("slippage"))
        if commission >= 0.0 and slippage >= 0.0 and cost_model:
            observed.add((float(commission), float(slippage)))
    if len(observed) > 1:
        raise ValueError("rolling_research_account_plan_cost_model_mismatch")
    if observed:
        return next(iter(observed))
    from config.unified_config_v2 import get_backtest_config

    config = get_backtest_config()
    return float(config.commission), float(config.slippage)


def _validate_research_fill_provenance(
    *,
    fill: Mapping[str, object],
    research_identity: Mapping[str, object],
    prior_snapshot_date: str,
    execution_date: str,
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


def _snapshot_history_dir(account_root: Path) -> Path:
    return (
        account_root
        if account_root.name == "account_snapshot_history"
        else account_root / "account_snapshot_history"
    )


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
        if (
            str(evidence.get("source") or "").strip() == STATIC_RESEARCH_SEED_SOURCE
            and bool(evidence.get("research_only"))
            and bool(evidence.get("not_governed_safe"))
        ):
            static_seed_count += 1
    static_seed_only = inspected > 0 and static_seed_count == inspected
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
) -> JsonDict:
    """Create or safely resume the one-time seed used in a replay lane."""
    assert_isolated_research_account_root(account_root=output_root)
    normalized_lane = _normalize_lane_id(lane_id)
    source_path = _snapshot_history_dir(seed_account_root) / f"{first_day}_account_snapshot.json"
    source_snapshot = _read_json_dict(source_path)
    if str(source_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_initial_snapshot_missing")
    initial_cash = _float_or_zero(source_snapshot.get("cash"))
    initial_value = _float_or_zero(source_snapshot.get("current_portfolio_value"))
    if initial_cash <= 0.0 or initial_value <= 0.0:
        raise ValueError("rolling_research_account_initial_cash_invalid")
    seed_state_digest = _seed_state_digest(source_snapshot)
    epoch_id = (
        f"research_{normalized_lane.lower()}_{str(first_day).replace('-', '')}_"
        f"{seed_state_digest[:12]}"
    )
    research_identity: JsonDict = {
        "source": ROLLING_RESEARCH_SEED_SOURCE,
        "lane_id": normalized_lane,
        "seed_state_digest": seed_state_digest,
        "epoch_id": epoch_id,
        "research_only": True,
    }
    source_root = _account_base_dir(seed_account_root)
    source_has_provenance = all(
        source_snapshot.get(field) not in (None, "")
        for field in ("epoch_id", "source_event_count", "source_events_sha256")
    ) and (source_root / "account_epoch.json").is_file()
    source_epoch: JsonDict = {}
    cloned_seed_events: list[JsonDict] = []
    if source_has_provenance:
        source_epoch, cloned_seed_events = _validated_seed_event_prefix(
            seed_account_root=seed_account_root,
            source_snapshot=source_snapshot,
            first_day=first_day,
            research_epoch_id=epoch_id,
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
    if not source_has_provenance:
        reset_at = f"{first_day}T00:00:00+08:00"
        initial_capital = float(initial_value)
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
            "research_only": True,
        },
    )
    if source_has_provenance:
        AccountLedger(
            paths=AccountLedgerPaths(base_dir=output_root)
        ).append_events_atomically(cloned_seed_events)
        snapshot_service = AccountSnapshotService(
            ledger=AccountLedger(paths=AccountLedgerPaths(base_dir=output_root)),
            snapshot_paths=AccountSnapshotPaths(base_dir=output_root),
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
        # concrete account root so sibling A/R lanes cannot overwrite them.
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
    for trader_type in trader_types:
        if str(trader_type) == "default":
            continue
        plan_payload = _read_json_dict(prior_plan_day_root / f"trading_plan_{trader_type}.json")
        if not plan_payload:
            continue
        plan_path = prior_plan_day_root / f"trading_plan_{trader_type}.json"
        plan_sha256 = _file_sha256(plan_path)
        plan_payloads.append(plan_payload)
        trading_plan = _dict_or_empty(plan_payload.get("trading_plan"))
        orders = trading_plan.get("orders")
        if not isinstance(orders, list):
            continue
        for row in orders:
            if not isinstance(row, dict):
                continue
            canonical_orders.append(
                {
                    **dict(row),
                    "owner_trader": str(row.get("owner_trader") or trader_type),
                    "seat_id": str(row.get("seat_id") or row.get("owner_trader") or trader_type),
                    "source_scope": "research_track_plan",
                    "source_epoch_id": str(research_identity.get("epoch_id") or ""),
                    "source_plan_date": str(prior_snapshot_date),
                    "source_execution_date": str(execution_date),
                    "source_plan_path": str(plan_path).replace("\\", "/"),
                    "source_plan_sha256": plan_sha256,
                }
            )

    commission, slippage = _resolve_plan_cost_model(plan_payloads)
    execution = execute_named_seat_orders_at_open(
        prior_snapshot=prior_snapshot,
        orders=canonical_orders,
        plan_date=str(prior_snapshot_date),
        execution_date=str(execution_date),
        commission=float(commission),
        slippage=float(slippage),
        execution_market_snapshot=execution_market_snapshot,
        execution_market_snapshot_provider=execution_market_snapshot_provider,
    )
    raw_fills = execution.get("fills")
    raw_order_results = execution.get("orders")
    fills = [dict(row) for row in raw_fills if isinstance(row, dict)] if isinstance(raw_fills, list) else []
    order_results = (
        [dict(row) for row in raw_order_results if isinstance(row, dict)]
        if isinstance(raw_order_results, list)
        else []
    )
    for fill in fills:
        _validate_research_fill_provenance(
            fill=fill,
            research_identity=research_identity,
            prior_snapshot_date=str(prior_snapshot_date),
            execution_date=str(execution_date),
        )
        ledger.append_event(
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
                    "policy_scope": "seat",
                    "execution_semantics": str(execution.get("execution_semantics") or ""),
                    "source_scope": "research_track_plan",
                    "source_epoch_id": str(research_identity.get("epoch_id") or ""),
                    "source_plan_date": str(fill.get("source_plan_date") or prior_snapshot_date),
                    "source_execution_date": str(execution_date),
                    "source_plan_path": str(fill.get("source_plan_path") or ""),
                    "source_plan_sha256": str(fill.get("source_plan_sha256") or ""),
                    "execution_input_digest": str(
                        _dict_or_empty(execution.get("execution_input_identity")).get(
                            "digest"
                        )
                        or ""
                    ),
                    "planned_price": _float_or_zero(fill.get("planned_price")),
                },
            }
        )

    snapshot_service = AccountSnapshotService(
        ledger=ledger,
        snapshot_paths=AccountSnapshotPaths(base_dir=account_root),
    )
    account_config = snapshot_service.try_build_account_config(as_of_date=str(execution_date))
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
    persisted_snapshot_path = _snapshot_history_dir(account_root) / (
        f"{execution_date}_account_snapshot.json"
    )
    persisted_snapshot = _read_json_dict(persisted_snapshot_path)
    if str(persisted_snapshot.get("status") or "").strip().lower() != "ok":
        raise ValueError("rolling_research_account_next_snapshot_not_persisted")
    persisted_snapshot["seats"] = build_replay_account_seats(account_config)
    persisted_snapshot = _apply_research_snapshot_identity(
        account_root=account_root,
        snapshot=persisted_snapshot,
        research_identity=research_identity,
    )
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
    return next_account_config, {
        "execution_date": str(execution_date),
        "execution_semantics": str(execution.get("execution_semantics") or ""),
        "execution_input_identity": _dict_or_empty(
            execution.get("execution_input_identity")
        ),
        "appended_fill_count": int(len(fills)),
        "blocked_buy_count": int(
            sum(
                1
                for row in order_results
                if str(row.get("side") or "").lower() == "buy"
                and str(row.get("status") or "").upper() == "REJECTED"
            )
        ),
        "skipped_sell_count": int(
            sum(
                1
                for row in order_results
                if str(row.get("side") or "").lower() == "sell"
                and str(row.get("status") or "").upper() == "REJECTED"
            )
        ),
        "partial_fill_count": int(
            sum(1 for row in order_results if str(row.get("status") or "").upper() == "PARTIALLY_FILLED")
        ),
        "rejected_order_count": int(
            sum(1 for row in order_results if str(row.get("status") or "").upper() == "REJECTED")
        ),
        "facts_only": True,
    }


__all__ = [
    "append_prior_plan_fills_and_build_next_account_config",
    "assert_isolated_research_account_root",
    "build_account_config_from_rolling_snapshot",
    "inspect_static_research_seed_account_root",
    "prepare_rolling_research_account",
    "validate_rolling_research_account_snapshot_provenance",
]
