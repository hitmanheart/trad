"""
文件路径：zservices/preflight/ai_trading_decision_shadow_service.py
文件名：ai_trading_decision_shadow_service.py
文件职责：编排隔离的 A AI 业务轨与 R 对照轨日级计划、连续账户和 A 计划封存。
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import try_acquire_process_lock
from zservices.preflight.ai_stock_watch_service import run_ai_stock_watch_maintenance
from zservices.preflight.ai_trading_decision_exchange_service import (
    AI_TEST_ROOT,
    DEFAULT_POLICY_PATH,
    DEFAULT_RESEARCH_ROOT,
    load_ai_trading_decision_policy,
    publish_ai_trading_decision_outbox,
    validate_and_publish_ai_trading_decision_response,
)
from zservices.preflight.ai_trading_decision_request_service import (
    TradingCalendarLike,
    build_ai_trading_decision_account_input,
    build_ai_trading_decision_request,
)
from zservices.trading.named_seat_order_execution import (
    build_named_seat_execution_market_snapshot,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    append_prior_plan_fills_and_build_next_account_config,
    build_account_config_from_rolling_snapshot,
    prepare_rolling_research_account,
)
from zservices.trading.replay.index_service import (
    adapt_generated_plan_orders_from_policy_raw,
    build_replay_plan_generation_config,
)
from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    build_executable_orders_from_signals,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

AI_SHADOW_PLAN_SCHEMA_VERSION = "ai_trading_decision_shadow_plan_v1"
AI_EXECUTION_SELECTION_SCHEMA_VERSION = "ai_trading_decision_execution_selection_v1"
AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION = "ai_trading_decision_shadow_finalize_receipt_v1"
AI_TRACK_ID = "A"
RAW_TRACK_ID = "R"
_TRADERS = tuple(str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
_REQUEST_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{7,127}$")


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


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    content = json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)


def _write_immutable_json(path: Path, payload: Mapping[str, object]) -> str:
    existing = _read_json_dict(path) if path.exists() else None
    if existing is not None:
        if _canonical_json(existing) != _canonical_json(payload):
            raise ValueError(f"immutable_json_content_conflict:{path.as_posix()}")
        return "exists"
    if path.exists():
        raise ValueError(f"immutable_json_existing_invalid:{path.as_posix()}")
    _write_json_atomic(path, payload)
    return "published"


def _resolve_path(*, project_root: Path, value: str | Path) -> Path:
    raw = str(value).strip().replace("\\", "/")
    if raw == "/app":
        return project_root
    if raw.startswith("/app/"):
        return project_root / raw[len("/app/") :]
    path = Path(value)
    return path if path.is_absolute() else project_root / path


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(parent.resolve(strict=False))
    except ValueError:
        return False
    return True


def _resolve_research_root(*, project_root: Path, research_root: str | Path) -> Path:
    root = _resolve_path(project_root=project_root, value=research_root)
    default_root = project_root / DEFAULT_RESEARCH_ROOT
    test_root = project_root / AI_TEST_ROOT
    if (
        root.resolve(strict=False) != default_root.resolve(strict=False)
        and not _is_relative_to(root, test_root)
    ):
        raise ValueError("ai_shadow_research_root_outside_allowed_roots")
    forbidden = (
        project_root / "runtime_data" / "accounting",
        project_root / "reports" / "trader_plans",
        project_root / "runtime_data" / "stock_selection_history",
    )
    if any(_is_relative_to(root, item) for item in forbidden):
        raise ValueError("ai_shadow_research_root_overlaps_formal_state")
    return root


def _resolve_seed_account_root(
    *,
    project_root: Path,
    research_root: Path,
    seed_account_root: str | Path,
) -> Path:
    seed_root = _resolve_path(project_root=project_root, value=seed_account_root)
    formal_account_root = project_root / "runtime_data" / "accounting"
    if seed_root.resolve(strict=False) == formal_account_root.resolve(strict=False):
        return seed_root
    test_root = project_root / AI_TEST_ROOT
    if _is_relative_to(research_root, test_root):
        return seed_root
    raise ValueError("ai_shadow_canonical_seed_account_root_invalid")


def _validate_iso_date(value: str, *, field: str) -> str:
    text = str(value).strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field}_invalid") from exc
    return parsed.isoformat()


def _account_snapshot_path(account_root: Path, as_of_date: str) -> Path:
    return account_root / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json"


def _account_history_days(*, research_root: Path, lane_id: str, before_date: str) -> list[str]:
    history_root = research_root / "accounts" / lane_id / "account_snapshot_history"
    days: list[str] = []
    for path in history_root.glob("*_account_snapshot.json"):
        day_text = path.name[:10]
        try:
            parsed = date.fromisoformat(day_text)
        except ValueError:
            continue
        if parsed.isoformat() < before_date:
            days.append(parsed.isoformat())
    return sorted(set(days))


def _resolve_previous_as_of_date(
    *,
    research_root: Path,
    as_of_date: str,
    explicit_previous_as_of_date: str | None,
) -> str | None:
    """Advance only the current A epoch; R is a plan projection, not an account."""
    epoch = _read_json_dict(
        research_root / "accounts" / AI_TRACK_ID / "account_epoch.json"
    ) or {}
    seed_day = str(epoch.get("seed_as_of_date") or "")
    if seed_day and as_of_date < seed_day:
        raise ValueError("a_plan_date_before_account_epoch")
    days = _account_history_days(
        research_root=research_root,
        lane_id=AI_TRACK_ID,
        before_date=as_of_date,
    )
    if seed_day:
        days = [day for day in days if day >= seed_day]
    resolved = days[-1] if days else None
    if seed_day == as_of_date:
        if explicit_previous_as_of_date is not None:
            raise ValueError("a_seed_day_cannot_advance_previous_epoch")
        return None
    if (
        explicit_previous_as_of_date is not None
        and resolved is not None
        and explicit_previous_as_of_date != resolved
    ):
        raise ValueError(
            "explicit_previous_as_of_date_mismatch:"
            f"explicit={explicit_previous_as_of_date}:automatic={resolved}"
        )
    if epoch and resolved is None:
        raise ValueError("a_account_history_missing_for_existing_epoch")
    return explicit_previous_as_of_date if resolved is None else resolved


def _plan_files(plan_root: Path) -> list[Path]:
    return sorted(
        path
        for path in plan_root.glob("trading_plan_*.json")
        if path.is_file()
    )


def _plan_root_digest(plan_root: Path) -> str:
    files = _plan_files(plan_root)
    required = {f"trading_plan_{trader}.json" for trader in _TRADERS}
    observed = {path.name for path in files}
    missing = sorted(required - observed)
    if missing:
        raise ValueError(f"shadow_plan_files_missing:{','.join(missing)}")
    return _content_digest({path.name: _file_digest(path) for path in files})


def _plan_order_symbols(plan_root: Path) -> list[str]:
    symbols: set[str] = set()
    for path in _plan_files(plan_root):
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"shadow_plan_invalid_json:{path.name}")
        trading_plan = _dict_or_empty(payload.get("trading_plan"))
        for row_raw in _list_or_empty(trading_plan.get("orders")):
            row = _dict_or_empty(row_raw)
            symbol = str(row.get("symbol") or row.get("asset_id") or "").strip()
            if symbol:
                symbols.add(symbol)
    return sorted(symbols)


def _formal_decision_cutoff(*, formal_plan_path: Path, as_of_date: str) -> str:
    payload = _read_json_dict(formal_plan_path)
    if payload is None:
        raise ValueError("formal_plan_missing_or_invalid")
    metadata = _dict_or_empty(payload.get("plan_metadata"))
    if str(metadata.get("as_of_date") or "") != as_of_date:
        raise ValueError("formal_plan_as_of_date_mismatch")
    cutoff = str(metadata.get("generated_at") or "").strip()
    if not cutoff:
        raise ValueError("formal_plan_decision_cutoff_missing")
    return cutoff


def _formal_market_env_evidence(*, formal_plan_path: Path, as_of_date: str) -> JsonDict:
    """Read only the formal day's already-recorded MarketEnv evidence.

    Returning an explicit unavailable payload is intentional: daily A/R must
    use the formal plan's evidence rather than a possibly newer current pointer.
    """
    payload = _read_json_dict(formal_plan_path)
    diagnostics = _dict_or_empty(payload.get("diagnostics")) if payload is not None else {}
    evidence = _dict_or_empty(diagnostics.get("market_env"))
    evidence_date = str(evidence.get("as_of_date") or "").strip()
    if evidence and evidence_date == str(as_of_date):
        evidence = dict(evidence)
        evidence["replay_bound"] = True
        return evidence
    metadata = _dict_or_empty(payload.get("plan_metadata")) if payload is not None else {}
    metadata_evidence = _dict_or_empty(metadata.get("market_env"))
    if metadata_evidence and str(metadata_evidence.get("as_of_date") or "").strip() == str(as_of_date):
        metadata_evidence = dict(metadata_evidence)
        metadata_evidence["replay_bound"] = True
        return metadata_evidence
    return {
        "status": "unavailable",
        "as_of_date": str(as_of_date),
        "source": "formal_plan_market_env_evidence_missing",
        "replay_bound": True,
    }


def _load_policy_if_enabled(*, project_root: Path, policy_path: str | Path) -> JsonDict | None:
    policy = load_ai_trading_decision_policy(
        project_root=project_root,
        policy_path=policy_path,
    )
    return policy if policy.get("enabled") is True else None


def _validate_existing_plan_root(
    *,
    plan_root: Path,
    lane_id: str,
    as_of_date: str,
    plan_kind: str,
) -> None:
    _plan_root_digest(plan_root)
    for path in _plan_files(plan_root):
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"shadow_plan_invalid_json:{path.name}")
        shadow = _dict_or_empty(payload.get("shadow_plan"))
        if (
            payload.get("research_only") is not True
            or str(payload.get("track_id") or "") != lane_id
            or str(shadow.get("as_of_date") or "") != as_of_date
            or str(shadow.get("plan_kind") or "") != plan_kind
        ):
            raise ValueError(f"shadow_plan_identity_invalid:{path.name}")


def _tag_generated_plan_root(
    *,
    plan_root: Path,
    lane_id: str,
    as_of_date: str,
    plan_kind: str,
    decision_cutoff: str,
    account_identity: Mapping[str, object],
) -> None:
    files = _plan_files(plan_root)
    required = {"trading_plan_final.json", *{f"trading_plan_{item}.json" for item in _TRADERS}}
    missing = sorted(required - {path.name for path in files})
    if missing:
        raise ValueError(f"generated_shadow_plan_files_missing:{','.join(missing)}")
    for path in files:
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"generated_shadow_plan_invalid_json:{path.name}")
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        metadata.update(
            {
                "as_of_date": as_of_date,
                "decision_cutoff": decision_cutoff,
                "plan_type": "research_shadow",
                "evaluation_track_id": lane_id,
                "account_epoch_id": str(account_identity.get("epoch_id") or ""),
            }
        )
        payload.update(
            {
                "research_only": True,
                "track_id": lane_id,
                "account_identity": dict(account_identity),
                "shadow_plan": {
                    "schema_version": AI_SHADOW_PLAN_SCHEMA_VERSION,
                    "as_of_date": as_of_date,
                    "lane_id": lane_id,
                    "plan_kind": plan_kind,
                    "immutable": True,
                },
                "plan_metadata": metadata,
            }
        )
        _write_json_atomic(path, payload)


def _publish_staged_directory(*, staging_root: Path, target_root: Path) -> None:
    if target_root.exists():
        raise ValueError(f"immutable_plan_root_conflict:{target_root.as_posix()}")
    target_root.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staging_root, target_root)


def _remove_abandoned_staging_directory(*, staging_root: Path, target_root: Path) -> None:
    if not staging_root.exists():
        return
    if target_root.exists() or staging_root.parent != target_root.parent:
        raise ValueError(f"shadow_staging_recovery_identity_invalid:{staging_root.as_posix()}")
    if not staging_root.is_dir() or not staging_root.name.startswith("."):
        raise ValueError(f"shadow_staging_recovery_path_invalid:{staging_root.as_posix()}")
    shutil.rmtree(staging_root)




def _export_formal_f_raw_plan(*, formal_plan_path: Path, target_root: Path, as_of_date: str, decision_cutoff: str) -> JsonDict:
    """Freeze the production plan payload as the research F_RAW source.

    The payload already contains diagnostics/per_trader/rl_serving_summary,
    including complete policy_raw_target_rows. No research-account generation
    is performed here; this is an immutable, provenance-preserving export.
    """
    if target_root.exists():
        _validate_existing_plan_root(plan_root=target_root, lane_id=RAW_TRACK_ID, as_of_date=as_of_date, plan_kind="f_raw")
        return {"status": "exists", "path": target_root.as_posix(), "content_digest": _plan_root_digest(target_root)}
    payload = _read_json_dict(formal_plan_path)
    if payload is None:
        raise ValueError("formal_f_raw_source_missing_or_invalid")
    source_metadata = _dict_or_empty(payload.get("plan_metadata"))
    source_date = str(source_metadata.get("as_of_date") or "")
    if source_date and source_date != as_of_date:
        raise ValueError("formal_f_raw_source_date_mismatch")
    source_cutoff = str(source_metadata.get("decision_cutoff") or "")
    if source_cutoff and source_cutoff != decision_cutoff:
        raise ValueError("formal_f_raw_source_cutoff_mismatch")
    source_shadow = _dict_or_empty(payload.get("shadow_plan"))
    source_shadow_date = str(source_shadow.get("as_of_date") or "")
    if source_shadow_date and source_shadow_date != as_of_date:
        raise ValueError("formal_f_raw_source_shadow_date_mismatch")
    staging_root = target_root.with_name(f".{target_root.name}.FRAW.staging")
    _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    staging_root.mkdir(parents=True, exist_ok=False)
    try:
        for name in ["trading_plan_final.json", *[f"trading_plan_{trader}.json" for trader in _TRADERS]]:
            exported = dict(payload)
            trader_name = name.removeprefix("trading_plan_").removesuffix(".json")
            diagnostics = _dict_or_empty(exported.get("diagnostics"))
            per_trader = _dict_or_empty(diagnostics.get("per_trader"))
            if trader_name in per_trader:
                diagnostics["trader"] = per_trader[trader_name]
            if trader_name in _TRADERS:
                serving = _dict_or_empty(per_trader.get(trader_name)).get("rl_serving_summary")
                serving = _dict_or_empty(serving)
                if not isinstance(serving.get("policy_raw_target_rows"), list) or not isinstance(serving.get("active_symbols"), list):
                    raise ValueError(f"formal_f_raw_rows_missing:{trader_name}")
            exported["diagnostics"] = diagnostics
            metadata = _dict_or_empty(exported.get("plan_metadata"))
            metadata.update({"source_lane": "F_RAW", "source_formal_plan": formal_plan_path.as_posix(), "as_of_date": as_of_date, "decision_cutoff": decision_cutoff})
            exported.update(
                {
                    "research_only": True,
                    "track_id": RAW_TRACK_ID,
                    "plan_metadata": metadata,
                    "shadow_plan": {
                        "schema_version": AI_SHADOW_PLAN_SCHEMA_VERSION,
                        "as_of_date": as_of_date,
                        "lane_id": RAW_TRACK_ID,
                        "plan_kind": "f_raw",
                        "immutable": True,
                    },
                }
            )
            _write_json_atomic(staging_root / name, exported)
        _publish_staged_directory(staging_root=staging_root, target_root=target_root)
    finally:
        if staging_root.exists() and not target_root.exists():
            _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    return {"status": "published", "path": target_root.as_posix(), "content_digest": _plan_root_digest(target_root)}


def _project_raw_plan_to_ai_fallback(
    *,
    source_root: Path,
    target_root: Path,
    as_of_date: str,
    decision_cutoff: str,
    account_config: Mapping[str, object],
    account_identity: Mapping[str, object],
    base_generation_config: TradingPlanGenerationConfig | None,
) -> JsonDict:
    """Project the production-aligned R RAW plan onto the A account.

    This deliberately reuses the frozen R RAW/trader outputs and only rebuilds
    executable orders against A's independent cash/holdings/T+1 state.
    """
    if target_root.exists():
        _validate_existing_plan_root(
            plan_root=target_root,
            lane_id=AI_TRACK_ID,
            as_of_date=as_of_date,
            plan_kind="a_fallback",
        )
        return {"status": "exists", "path": target_root.as_posix(), "content_digest": _plan_root_digest(target_root)}
    if not source_root.exists():
        raise ValueError("a_fallback_raw_source_missing")
    staging_root = target_root.with_name(f".{target_root.name}.A.staging")
    _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    shutil.copytree(source_root, staging_root)
    try:
        generation_config = build_replay_plan_generation_config(
            generated_plan_root=staging_root,
            evaluation_seat_allocation_mode="equal_seat",
            evaluation_target_source="policy_raw_seat_local",
            base_config=base_generation_config,
        )
        for trader in _TRADERS:
            adapt_generated_plan_orders_from_policy_raw(
                plan_path=staging_root / f"trading_plan_{trader}.json",
                trader_type=trader,
                as_of_date=as_of_date,
                account_config=account_config,
                generation_config=generation_config,
                evaluation_target_source="policy_raw_seat_local",
            )
        # The frozen F final file is provenance only; its executable orders
        # are bound to the F account and must never become A orders.  Build the
        # A aggregate from the already adapted per-trader plans.
        final_path = staging_root / "trading_plan_final.json"
        final_payload = _read_json_dict(final_path)
        if final_payload is None:
            raise ValueError("a_fallback_final_plan_invalid")
        aggregate_orders: list[JsonDict] = []
        aggregate_signals: list[JsonDict] = []
        seen_order_keys: set[tuple[str, str, str, str]] = set()
        seen_signal_keys: set[tuple[str, str]] = set()
        for trader in _TRADERS:
            trader_payload = _read_json_dict(staging_root / f"trading_plan_{trader}.json")
            if trader_payload is None:
                raise ValueError(f"a_fallback_trader_plan_invalid:{trader}")
            for raw_order in _list_or_empty(_dict_or_empty(trader_payload.get("trading_plan")).get("orders")):
                order = _dict_or_empty(raw_order)
                key = (
                    str(order.get("symbol") or order.get("asset_id") or ""),
                    str(order.get("side") or order.get("action") or ""),
                    str(order.get("owner_trader") or trader),
                    str(order.get("seat_id") or trader),
                )
                if key not in seen_order_keys:
                    seen_order_keys.add(key)
                    aggregate_orders.append(order)
            for raw_signal in _list_or_empty(trader_payload.get("signals")):
                signal = _dict_or_empty(raw_signal)
                signal_key = (str(signal.get("symbol") or ""), str(signal.get("owner_trader") or trader))
                if signal_key not in seen_signal_keys:
                    seen_signal_keys.add(signal_key)
                    aggregate_signals.append(signal)
        final_plan = _dict_or_empty(final_payload.get("trading_plan"))
        final_plan["orders"] = aggregate_orders
        final_plan["status"] = "success" if aggregate_orders else "no_orders"
        final_plan["source"] = "f_raw_a_account_projection_v1"
        final_payload["trading_plan"] = final_plan
        final_payload["signals"] = aggregate_signals
        final_metadata = _dict_or_empty(final_payload.get("plan_metadata"))
        final_metadata.update(
            {
                "source_lane": "F_RAW",
                "base_plan_source": "formal_F_raw_projection",
                "a_account_projection": True,
            }
        )
        final_payload["plan_metadata"] = final_metadata
        _write_json_atomic(final_path, final_payload)
        for path in _plan_files(staging_root):
            payload = _read_json_dict(path)
            if payload is None:
                raise ValueError(f"a_fallback_raw_plan_invalid:{path.name}")
            metadata = _dict_or_empty(payload.get("plan_metadata"))
            metadata.update(
                {
                    "source_lane": "F_RAW",
                    "base_plan_source": "formal_F_raw_projection",
                    "source_plan_root": source_root.as_posix(),
                }
            )
            payload["plan_metadata"] = metadata
            _write_json_atomic(path, payload)
        _tag_generated_plan_root(
            plan_root=staging_root,
            lane_id=AI_TRACK_ID,
            as_of_date=as_of_date,
            plan_kind="a_fallback",
            decision_cutoff=decision_cutoff,
            account_identity=account_identity,
        )
        _publish_staged_directory(staging_root=staging_root, target_root=target_root)
    finally:
        if staging_root.exists() and not target_root.exists():
            _remove_abandoned_staging_directory(staging_root=staging_root, target_root=target_root)
    return {"status": "published", "path": target_root.as_posix(), "content_digest": _plan_root_digest(target_root)}


def _selection_path(*, research_root: Path, execution_date: str) -> Path:
    return research_root / "execution_selections" / AI_TRACK_ID / f"{execution_date}.json"


def _execution_market_snapshot_path(*, research_root: Path, execution_date: str) -> Path:
    return research_root / "execution_market_snapshots" / f"{execution_date}.json"


def _research_relative_path(*, research_root: Path, path: Path) -> str:
    try:
        relative = path.resolve(strict=False).relative_to(
            research_root.resolve(strict=False)
        )
    except ValueError as exc:
        raise ValueError("shadow_plan_path_outside_research_root") from exc
    return relative.as_posix()


def _validated_plan_identity(plan_root: Path) -> JsonDict:
    payload = _read_json_dict(plan_root / "trading_plan_final.json")
    if payload is None:
        raise ValueError("validated_shadow_final_plan_missing")
    shadow = _dict_or_empty(payload.get("shadow_plan"))
    if (
        payload.get("research_only") is not True
        or str(payload.get("track_id") or "") != AI_TRACK_ID
        or str(shadow.get("plan_kind") or "") != "a_validated"
    ):
        raise ValueError("validated_shadow_plan_identity_invalid")
    return shadow


def _validated_artifact_errors(
    *,
    research_root: Path,
    plan_date: str,
    request_id: str,
) -> list[str]:
    """Require the plan's current validation evidence before A can consume it."""
    errors: list[str] = []
    manifest = _read_json_dict(
        research_root / "history" / plan_date / request_id / "manifest.json"
    )
    if manifest is None:
        errors.append("history_manifest_missing_or_invalid")
    else:
        if str(manifest.get("status") or "") != "validated":
            errors.append("history_manifest_not_validated")
        if manifest.get("research_only") is not True:
            errors.append("history_manifest_not_research_only")
        if str(manifest.get("request_id") or "") != request_id:
            errors.append("history_manifest_request_id_mismatch")
        if str(manifest.get("as_of_date") or "") != plan_date:
            errors.append("history_manifest_date_mismatch")
    validator = _read_json_dict(
        research_root / "inbox" / request_id / "validator_receipt.json"
    )
    if validator is None:
        errors.append("validator_receipt_missing_or_invalid")
    else:
        if str(validator.get("status") or "") != "validated":
            errors.append("validator_receipt_not_validated")
        if str(validator.get("request_id") or "") != request_id:
            errors.append("validator_receipt_request_id_mismatch")
    return errors


def _request_identity_from_outbox(
    *,
    research_root: Path,
    request_id: str,
) -> JsonDict:
    if not _REQUEST_ID_PATTERN.fullmatch(request_id):
        raise ValueError("ai_trading_decision_request_id_invalid")
    envelope = _read_json_dict(research_root / "outbox" / f"{request_id}.json")
    if envelope is None or str(envelope.get("request_id") or "") != request_id:
        raise ValueError("a_execution_selection_outbox_missing_or_invalid")
    compact = _dict_or_empty(envelope.get("compact_request"))
    clock = _dict_or_empty(compact.get("decision_clock"))
    policy = _dict_or_empty(envelope.get("policy"))
    fingerprint = str(compact.get("ai_input_fingerprint") or "")
    policy_version = str(policy.get("policy_version") or "")
    if not fingerprint or not policy_version:
        raise ValueError("a_execution_selection_outbox_identity_invalid")
    return {
        "request_id": request_id,
        "ai_input_fingerprint": fingerprint,
        "policy_version": policy_version,
        "plan_date": str(clock.get("as_of_date") or ""),
        "execution_date": str(clock.get("execution_date") or ""),
    }


def seal_ai_trading_decision_execution_selection(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    plan_date: str,
    execution_date: str,
    request_id: str | None = None,
    use_validated: bool = True,
) -> JsonDict:
    """Choose exactly one immutable A plan before advancing the A account."""
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    plan_day = _validate_iso_date(plan_date, field="plan_date")
    execution_day = _validate_iso_date(execution_date, field="execution_date")
    if execution_day <= plan_day:
        raise ValueError("execution_date_must_follow_plan_date")
    selection_path = _selection_path(research_root=research, execution_date=execution_day)
    a_epoch = _read_json_dict(research / "accounts" / AI_TRACK_ID / "account_epoch.json")
    a_epoch_id = str(_dict_or_empty(a_epoch).get("epoch_id") or "").strip()

    fallback_root = research / "plans" / AI_TRACK_ID / "fallback" / plan_day
    _validate_existing_plan_root(
        plan_root=fallback_root,
        lane_id=AI_TRACK_ID,
        as_of_date=plan_day,
        plan_kind="a_fallback",
    )
    candidate_rows: list[tuple[Path, JsonDict]] = []
    request_identity: JsonDict = {}
    if request_id is not None:
        request_identity = _request_identity_from_outbox(
            research_root=research,
            request_id=request_id,
        )
        if (
            str(request_identity.get("plan_date") or "") != plan_day
            or str(request_identity.get("execution_date") or "") != execution_day
        ):
            raise ValueError("a_execution_selection_request_clock_mismatch")
        exact_candidate = (
            research
            / "plans"
            / AI_TRACK_ID
            / "validated"
            / plan_day
            / request_id
        )
        if use_validated and exact_candidate.is_dir():
            _validate_existing_plan_root(
                plan_root=exact_candidate,
                lane_id=AI_TRACK_ID,
                as_of_date=plan_day,
                plan_kind="a_validated",
            )
            artifact_errors = _validated_artifact_errors(
                research_root=research,
                plan_date=plan_day,
                request_id=request_id,
            )
            # A rejected or stale validated artifact must never outrank the
            # deterministic fallback plan.
            if not artifact_errors:
                exact_identity = _validated_plan_identity(exact_candidate)
                if (
                    str(exact_identity.get("request_id") or "") != request_id
                    or str(exact_identity.get("ai_input_fingerprint") or "")
                    != str(request_identity.get("ai_input_fingerprint") or "")
                    or str(exact_identity.get("policy_version") or "")
                    != str(request_identity.get("policy_version") or "")
                ):
                    raise ValueError("validated_shadow_plan_request_identity_mismatch")
                candidate_rows.append((exact_candidate, exact_identity))
    elif use_validated:
        validated_day_root = research / "plans" / AI_TRACK_ID / "validated" / plan_day
        candidates = (
            sorted(path for path in validated_day_root.iterdir() if path.is_dir())
            if validated_day_root.is_dir()
            else []
        )
        for candidate in candidates:
            _validate_existing_plan_root(
                plan_root=candidate,
                lane_id=AI_TRACK_ID,
                as_of_date=plan_day,
                plan_kind="a_validated",
            )
            candidate_identity = _validated_plan_identity(candidate)
            candidate_request_id = str(candidate_identity.get("request_id") or "")
            if not candidate_request_id or _validated_artifact_errors(
                research_root=research,
                plan_date=plan_day,
                request_id=candidate_request_id,
            ):
                continue
            candidate_rows.append((candidate, candidate_identity))
        if len(candidate_rows) > 1:
            identities = {
                (
                    str(row.get("ai_input_fingerprint") or ""),
                    str(row.get("policy_version") or ""),
                    _plan_root_digest(path),
                )
                for path, row in candidate_rows
            }
            if len(identities) != 1:
                raise ValueError("validated_shadow_plan_candidates_conflict")
    selected_root = candidate_rows[0][0] if candidate_rows else fallback_root
    selected_identity = (
        candidate_rows[0][1]
        if candidate_rows
        else request_identity
    )
    source = "validated" if candidate_rows else "fallback"
    receipt: JsonDict = {
        "schema_version": AI_EXECUTION_SELECTION_SCHEMA_VERSION,
        "status": "sealed",
        "research_only": True,
        "track_id": AI_TRACK_ID,
        "plan_date": plan_day,
        "execution_date": execution_day,
        "selection_source": source,
        "selected_plan_path": _research_relative_path(
            research_root=research,
            path=selected_root,
        ),
        "selected_plan_content_digest": _plan_root_digest(selected_root),
        "request_id": selected_identity.get("request_id"),
        "ai_input_fingerprint": selected_identity.get("ai_input_fingerprint"),
        "policy_version": selected_identity.get("policy_version"),
        "immutable": True,
    }
    if a_epoch_id:
        receipt["account_epoch_id"] = a_epoch_id
    # A prior finalizer may have sealed the same fallback before the next
    # prepare call advances the rolling account.  The prepare-side seal has
    # no request id, while the finalizer's immutable receipt does.  Treat
    # that exact fallback identity as idempotent; a changed plan still fails
    # through the normal immutable-content check below.
    existing = _read_json_dict(selection_path)
    if (
        request_id is None
        and existing is not None
        and str(existing.get("selection_source") or "") == "fallback"
        and all(
            existing.get(field) == receipt.get(field)
            for field in (
                "schema_version",
                "status",
                "research_only",
                "track_id",
                "plan_date",
                "execution_date",
                "selection_source",
                "selected_plan_path",
                "selected_plan_content_digest",
                "immutable",
            )
        )
    ):
        return {
            **existing,
            "write_status": "exists",
            "selection_path": selection_path.as_posix(),
        }
    write_status = _write_immutable_json(selection_path, receipt)
    return {**receipt, "write_status": write_status, "selection_path": selection_path.as_posix()}


def _load_sealed_selection_plan_root(
    *,
    research_root: Path,
    plan_date: str,
    execution_date: str,
) -> Path:
    path = _selection_path(research_root=research_root, execution_date=execution_date)
    receipt = _read_json_dict(path)
    if receipt is None:
        raise ValueError("a_execution_selection_missing_or_invalid")
    epoch = _read_json_dict(research_root / "accounts" / AI_TRACK_ID / "account_epoch.json")
    expected_epoch_id = str(_dict_or_empty(epoch).get("epoch_id") or "").strip()
    seed_day = str(_dict_or_empty(epoch).get("seed_as_of_date") or "")
    receipt_epoch = str(receipt.get("account_epoch_id") or "")
    if expected_epoch_id and (
        receipt_epoch not in {"", expected_epoch_id}
        or (not receipt_epoch and seed_day and str(receipt.get("plan_date") or "") >= seed_day)
    ):
        raise ValueError("a_execution_selection_account_epoch_mismatch")
    if (
        str(receipt.get("status") or "") != "sealed"
        or receipt.get("research_only") is not True
        or str(receipt.get("track_id") or "") != AI_TRACK_ID
        or str(receipt.get("plan_date") or "") != plan_date
        or str(receipt.get("execution_date") or "") != execution_date
    ):
        raise ValueError("a_execution_selection_identity_invalid")
    selected_relative = Path(str(receipt.get("selected_plan_path") or ""))
    if (
        not selected_relative.as_posix()
        or selected_relative.is_absolute()
        or ".." in selected_relative.parts
    ):
        raise ValueError("a_execution_selection_plan_path_invalid")
    selected = research_root / selected_relative
    if not _is_relative_to(selected, research_root):
        raise ValueError("a_execution_selection_plan_path_invalid")
    source = str(receipt.get("selection_source") or "")
    if source == "validated":
        request_id = str(receipt.get("request_id") or "")
        expected = (
            research_root
            / "plans"
            / AI_TRACK_ID
            / "validated"
            / plan_date
            / request_id
        )
    elif source == "fallback":
        expected = research_root / "plans" / AI_TRACK_ID / "fallback" / plan_date
    else:
        raise ValueError("a_execution_selection_source_invalid")
    if selected.resolve(strict=False) != expected.resolve(strict=False):
        raise ValueError("a_execution_selection_plan_path_invalid")
    actual_digest = _plan_root_digest(selected)
    if actual_digest != str(receipt.get("selected_plan_content_digest") or ""):
        raise ValueError("a_execution_selection_plan_content_changed")
    if source == "validated":
        errors = _validated_artifact_errors(
            research_root=research_root,
            plan_date=plan_date,
            request_id=request_id,
        )
        if errors:
            raise ValueError(
                "a_execution_selection_validated_artifact_invalid:"
                + ",".join(errors)
            )
    return selected


def _ensure_lane_account_for_day(
    *,
    project_root: Path,
    research_root: Path,
    seed_account_root: Path,
    lane_id: str,
    as_of_date: str,
    previous_as_of_date: str | None,
    execution_market_snapshot: Mapping[str, object] | None,
) -> tuple[JsonDict, JsonDict]:
    account_root = research_root / "accounts" / lane_id
    snapshot_path = _account_snapshot_path(account_root, as_of_date)
    epoch_path = account_root / "account_epoch.json"
    existing_account_config: JsonDict | None = None
    if epoch_path.is_file():
        identity_day = as_of_date if snapshot_path.is_file() else previous_as_of_date
        if identity_day is None:
            raise ValueError(f"research_account_resume_snapshot_missing:{lane_id}")
        existing_account_config = build_account_config_from_rolling_snapshot(
            account_root=account_root,
            as_of_date=identity_day,
            lane_id=lane_id,
        )
        prepared: JsonDict = {
            "status": "existing_epoch",
            "account_snapshot_root": account_root.as_posix(),
            "research_account_identity": _dict_or_empty(
                existing_account_config.get("research_account_identity")
            ),
            "resumed": True,
            "facts_only": True,
        }
    else:
        prepared = prepare_rolling_research_account(
            seed_account_root=seed_account_root,
            output_root=account_root,
            first_day=as_of_date if previous_as_of_date is None else previous_as_of_date,
            lane_id=lane_id,
            # Architecture migration starts A from one verified formal snapshot;
            # it must not copy the formal event prefix into the independent A ledger.
            copy_event_prefix=False,
        )
    if snapshot_path.is_file():
        if lane_id == AI_TRACK_ID and previous_as_of_date is not None:
            _load_sealed_selection_plan_root(
                research_root=research_root,
                plan_date=previous_as_of_date,
                execution_date=as_of_date,
            )
        return (
            existing_account_config
            or build_account_config_from_rolling_snapshot(
                account_root=account_root, as_of_date=as_of_date, lane_id=lane_id
            ),
            {"status": "already_advanced", "prepared": prepared},
        )
    if previous_as_of_date is None:
        raise ValueError(f"initial_research_account_snapshot_missing:{lane_id}")
    if lane_id == RAW_TRACK_ID:
        prior_plan_root = research_root / "plans" / RAW_TRACK_ID / previous_as_of_date
    else:
        seal_ai_trading_decision_execution_selection(
            project_root=project_root,
            research_root=research_root,
            plan_date=previous_as_of_date,
            execution_date=as_of_date,
        )
        prior_plan_root = _load_sealed_selection_plan_root(
            research_root=research_root,
            plan_date=previous_as_of_date,
            execution_date=as_of_date,
        )
    account_config, execution = append_prior_plan_fills_and_build_next_account_config(
        account_root=account_root,
        prior_plan_day_root=prior_plan_root,
        prior_snapshot_date=previous_as_of_date,
        execution_date=as_of_date,
        trader_types=_TRADERS,
        lane_id=lane_id,
        execution_market_snapshot=execution_market_snapshot,
    )
    return account_config, {"status": "advanced", "prepared": prepared, "execution": execution}


def _prepare_ai_trading_decision_shadow_day_unlocked(
    *,
    as_of_date: str,
    selector_snapshot_path: str | Path,
    seed_account_root: str | Path,
    previous_as_of_date: str | None = None,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    formal_plan_path: str | Path | None = None,
    market_breadth_path: str | Path | None = None,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
    calendar_service: TradingCalendarLike | None = None,
) -> JsonDict:
    """Prepare one R/A day and publish the A outbox without touching formal state.

    The public wrapper below owns the per-research-root process lock.  Keeping
    the implementation unlocked makes the lock boundary explicit and keeps all
    existing data/identity validation in one place.
    """
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    day = _validate_iso_date(as_of_date, field="as_of_date")
    explicit_previous_day = (
        _validate_iso_date(previous_as_of_date, field="previous_as_of_date")
        if previous_as_of_date is not None
        else None
    )
    if explicit_previous_day is not None and explicit_previous_day >= day:
        raise ValueError("previous_as_of_date_must_precede_as_of_date")
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "as_of_date": day,
            "research_only": True,
            "write_performed": False,
        }
    previous_day = _resolve_previous_as_of_date(
        research_root=research,
        as_of_date=day,
        explicit_previous_as_of_date=explicit_previous_day,
    )
    seed_root = _resolve_seed_account_root(
        project_root=project,
        research_root=research,
        seed_account_root=seed_account_root,
    )
    lane_current_presence = {
        lane_id: _account_snapshot_path(
            research / "accounts" / lane_id,
            day,
        ).is_file()
        for lane_id in (RAW_TRACK_ID, AI_TRACK_ID)
    }
    lane_current_presence[RAW_TRACK_ID] = (research / "plans" / RAW_TRACK_ID / day).is_dir()
    lane_epoch_presence = {
        lane_id: (
            research / "accounts" / lane_id / "account_epoch.json"
        ).is_file()
        for lane_id in (RAW_TRACK_ID, AI_TRACK_ID)
    }
    lane_epoch_presence[RAW_TRACK_ID] = True
    existing_identities: dict[str, JsonDict] = {}
    for lane_id, epoch_exists in lane_epoch_presence.items():
        if lane_id == RAW_TRACK_ID:
            continue
        if not epoch_exists:
            continue
        identity_day = day if lane_current_presence[lane_id] else previous_day
        if identity_day is None:
            raise ValueError("shadow_lane_account_epoch_presence_misaligned")
        existing_config = build_account_config_from_rolling_snapshot(
            account_root=research / "accounts" / lane_id,
            as_of_date=identity_day,
            lane_id=lane_id,
        )
        identity = _dict_or_empty(existing_config.get("research_account_identity"))
        if (
            identity.get("research_only") is not True
            or str(identity.get("lane_id") or "") != lane_id
            or not str(identity.get("seed_state_digest") or "")
        ):
            raise ValueError(f"shadow_account_input_invalid:{lane_id}:research_identity_invalid")
        existing_identities[lane_id] = identity
    existing_seed_digests = {
        str(identity.get("seed_state_digest") or "")
        for identity in existing_identities.values()
    }
    if len(existing_seed_digests) > 1:
        raise ValueError("shadow_lane_seed_state_digest_mismatch")
    selector_path = _resolve_path(project_root=project, value=selector_snapshot_path)
    if not selector_path.is_file():
        raise ValueError("canonical_selector_snapshot_missing")
    formal_path = _resolve_path(
        project_root=project,
        value=formal_plan_path or f"reports/trader_plans/{day}/trading_plan_final.json",
    )
    cutoff = _formal_decision_cutoff(formal_plan_path=formal_path, as_of_date=day)
    shared_execution_market_snapshot: JsonDict | None = None
    # Only the A account advances from its prior A selection.  R is a
    # read-only F_RAW projection and must never be an execution dependency.
    if previous_day is not None and not lane_current_presence[AI_TRACK_ID]:
        seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=research,
            plan_date=previous_day,
            execution_date=day,
        )
        a_prior_plan_root = _load_sealed_selection_plan_root(
            research_root=research,
            plan_date=previous_day,
            execution_date=day,
        )
        execution_symbols = sorted(set(_plan_order_symbols(a_prior_plan_root)))
        market_snapshot_path = _execution_market_snapshot_path(
            research_root=research,
            execution_date=day,
        )
        shared_execution_market_snapshot = _read_json_dict(market_snapshot_path)
        if shared_execution_market_snapshot is None:
            if market_snapshot_path.exists():
                raise ValueError("shadow_execution_market_snapshot_invalid")
            if lane_current_presence[AI_TRACK_ID]:
                raise ValueError("shadow_partial_day_execution_market_snapshot_missing")
            shared_execution_market_snapshot = build_named_seat_execution_market_snapshot(
                symbols=execution_symbols,
                plan_date=previous_day,
                execution_date=day,
            )
            _write_immutable_json(
                market_snapshot_path,
                shared_execution_market_snapshot,
            )

    account_configs: dict[str, JsonDict] = {}
    account_steps: dict[str, JsonDict] = {}
    account_identities: dict[str, JsonDict] = {}
    for lane_id in (RAW_TRACK_ID, AI_TRACK_ID):
        if lane_id == RAW_TRACK_ID:
            # R is now a read-only F RAW projection.  It has no rolling
            # account and must never advance or regenerate a research ledger.
            account_configs[lane_id] = {"research_only": True, "source_lane": "F_RAW"}
            account_steps[lane_id] = {"status": "f_raw_only", "source_lane": "F_RAW"}
            account_identities[lane_id] = {
                "research_only": True,
                "lane_id": RAW_TRACK_ID,
                "epoch_id": "formal_f_raw",
                "seed_state_digest": "formal_f_raw",
            }
            continue
        config, account_step = _ensure_lane_account_for_day(
            project_root=project,
            research_root=research,
            seed_account_root=seed_root,
            lane_id=lane_id,
            as_of_date=day,
            previous_as_of_date=previous_day,
            execution_market_snapshot=shared_execution_market_snapshot,
        )
        account_configs[lane_id] = config
        account_steps[lane_id] = account_step
        if lane_id == AI_TRACK_ID:
            _, identity, blockers = build_ai_trading_decision_account_input(
                project_root=project,
                a_track_account_root=research / "accounts" / lane_id,
                a_track_account_snapshot_path=_account_snapshot_path(
                    research / "accounts" / lane_id,
                    day,
                ),
                as_of_date=day,
            )
            if blockers:
                raise ValueError(
                    f"shadow_account_input_invalid:{lane_id}:"
                    f"{','.join(sorted(set(blockers)))}"
                )
        else:
            identity = _dict_or_empty(config.get("research_account_identity"))
            if (
                identity.get("research_only") is not True
                or str(identity.get("lane_id") or "") != RAW_TRACK_ID
                or not str(identity.get("seed_state_digest") or "")
            ):
                raise ValueError("shadow_account_input_invalid:R:research_identity_invalid")
        account_identities[lane_id] = identity
    if not _account_snapshot_path(research / "accounts" / AI_TRACK_ID, day).is_file():
        raise ValueError("shadow_lane_current_account_snapshot_misaligned")
    if shared_execution_market_snapshot is not None:
        market_snapshot_digests = {
            str(
                _dict_or_empty(
                    _dict_or_empty(account_steps[lane_id].get("execution")).get(
                        "execution_input_identity"
                    )
                ).get("market_snapshot_digest")
                or ""
            )
            for lane_id in (RAW_TRACK_ID, AI_TRACK_ID)
            if str(account_steps[lane_id].get("status") or "") == "advanced"
        }
        if market_snapshot_digests and (
            "" in market_snapshot_digests
            or market_snapshot_digests != {_content_digest(shared_execution_market_snapshot)}
        ):
            raise ValueError("shadow_lane_execution_market_snapshot_identity_mismatch")
    # R has no account seed; only A owns a rolling account after migration.

    stock_watch_root = research / "watchlist"
    try:
        stock_watch_maintenance = run_ai_stock_watch_maintenance(
            project_root=project,
            as_of_date=day,
            account_path=_account_snapshot_path(
                research / "accounts" / AI_TRACK_ID,
                day,
            ),
            watch_root=stock_watch_root,
        )
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
        stock_watch_maintenance = {
            "status": "failed_nonblocking",
            "as_of_date": day,
            "research_only": True,
            "automatic_buy": False,
            "reason": f"{type(exc).__name__}:{exc}",
        }

    r_plan = _export_formal_f_raw_plan(
        formal_plan_path=formal_path,
        target_root=research / "plans" / RAW_TRACK_ID / day,
        as_of_date=day,
        decision_cutoff=cutoff,
    )
    a_fallback = _project_raw_plan_to_ai_fallback(
        source_root=research / "plans" / RAW_TRACK_ID / day,
        target_root=research / "plans" / AI_TRACK_ID / "fallback" / day,
        as_of_date=day,
        decision_cutoff=cutoff,
        account_config=account_configs[AI_TRACK_ID],
        account_identity=account_identities[AI_TRACK_ID],
        base_generation_config=base_generation_config,
    )
    compact_request = build_ai_trading_decision_request(
        as_of_date=day,
        project_root=project,
        formal_plan_path=formal_path,
        raw_plan_path=research / "plans" / AI_TRACK_ID / "fallback" / day / "trading_plan_final.json",
        selector_snapshot_path=selector_path,
        a_track_account_root=research / "accounts" / AI_TRACK_ID,
        a_track_account_snapshot_path=_account_snapshot_path(
            research / "accounts" / AI_TRACK_ID,
            day,
        ),
        market_breadth_path=market_breadth_path,
        stock_watch_root=stock_watch_root,
        calendar_service=calendar_service,
    )
    if str(compact_request.get("status") or "") != "ready":
        preflight = _dict_or_empty(compact_request.get("preflight"))
        return {
            "status": "input_unavailable",
            "as_of_date": day,
            "research_only": True,
            "account_steps": account_steps,
            "stock_watch_maintenance": stock_watch_maintenance,
            "plans": {RAW_TRACK_ID: r_plan, AI_TRACK_ID: a_fallback},
            "blockers": _list_or_empty(preflight.get("blockers")),
        }
    outbox = publish_ai_trading_decision_outbox(
        compact_request=compact_request,
        project_root=project,
        policy_path=policy_path,
        research_root=research,
    )
    return {
        "status": "prepared",
        "as_of_date": day,
        "research_only": True,
        "policy_version": policy.get("policy_version"),
        "ai_input_fingerprint": compact_request.get("ai_input_fingerprint"),
        "account_steps": account_steps,
        "stock_watch_maintenance": stock_watch_maintenance,
        "plans": {RAW_TRACK_ID: r_plan, AI_TRACK_ID: a_fallback},
        "outbox": outbox,
    }


def prepare_ai_trading_decision_shadow_day(
    *,
    as_of_date: str,
    selector_snapshot_path: str | Path,
    seed_account_root: str | Path,
    previous_as_of_date: str | None = None,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    formal_plan_path: str | Path | None = None,
    market_breadth_path: str | Path | None = None,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
    calendar_service: TradingCalendarLike | None = None,
) -> JsonDict:
    """Prepare one R/A day under a per-research-root cross-process lock.

    The lock only serializes the shadow preparation transaction.  It is not a
    business fact or a new SSOT; callers receive an explicit ``busy`` result
    and may retry through the existing scheduler policy.
    """
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    lock_path = research / "locks" / "prepare_ai_trading_decision_shadow.lock"
    lock = try_acquire_process_lock(path=str(lock_path))
    if lock is None:
        return {
            "status": "busy",
            "as_of_date": str(as_of_date),
            "research_only": True,
            "reason": "shadow_prepare_process_lock_busy",
            "lock_path": lock_path.as_posix(),
        }
    try:
        return _prepare_ai_trading_decision_shadow_day_unlocked(
            as_of_date=as_of_date,
            selector_snapshot_path=selector_snapshot_path,
            seed_account_root=seed_account_root,
            previous_as_of_date=previous_as_of_date,
            project_root=project_root,
            research_root=research_root,
            policy_path=policy_path,
            formal_plan_path=formal_plan_path,
            market_breadth_path=market_breadth_path,
            trader_rl_serving_registry_path=trader_rl_serving_registry_path,
            base_generation_config=base_generation_config,
            calendar_service=calendar_service,
        )
    finally:
        lock.release()


def _finite_float(value: object) -> float | None:
    if not isinstance(value, (str, int, float)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _seat_snapshot_from_fallback(*, fallback_plan: Mapping[str, object], trader: str) -> JsonDict:
    plan_inputs = _dict_or_empty(fallback_plan.get("plan_inputs"))
    default_input = _dict_or_empty(plan_inputs.get("default"))
    portfolio_context = _dict_or_empty(default_input.get("portfolio_context"))
    snapshot = _dict_or_empty(portfolio_context.get("seat_state_snapshot"))
    seats = _dict_or_empty(snapshot.get("seats"))
    seat = _dict_or_empty(seats.get(trader))
    if not seat:
        raise ValueError(f"validated_plan_seat_state_missing:{trader}")
    seat["status"] = "active"
    seat["constraints_applied"] = [
        item
        for item in _list_or_empty(seat.get("constraints_applied"))
        if str(item) != "no_owned_signals_today"
    ]
    seats[trader] = seat
    snapshot["seats"] = seats
    return snapshot


def _seat_scale(*, compact_request: Mapping[str, object], trader: str) -> float:
    model_input = _dict_or_empty(compact_request.get("model_input"))
    traders = _dict_or_empty(model_input.get("traders"))
    trader_input = _dict_or_empty(traders.get(trader))
    rows = [_dict_or_empty(item) for item in _list_or_empty(trader_input.get("policy_raw_target_rows"))]
    scales = {
        number
        for number in (_finite_float(row.get("seat_to_account_position_scale")) for row in rows)
        if number is not None and 0.0 < number <= 1.0
    }
    if len(scales) != 1:
        raise ValueError(f"validated_plan_seat_scale_invalid:{trader}")
    return next(iter(scales))


def _seat_shares(*, account_config: Mapping[str, object], trader: str) -> dict[str, float]:
    seats = _dict_or_empty(account_config.get("seats"))
    seat = _dict_or_empty(seats.get(trader))
    positions = _dict_or_empty(seat.get("positions"))
    shares: dict[str, float] = {}
    for symbol, value in positions.items():
        row = _dict_or_empty(value)
        quantity = _finite_float(row.get("shares_total"))
        if quantity is not None and quantity > 0.0:
            shares[str(symbol)] = quantity
    return shares


def _account_shares(*, account_config: Mapping[str, object]) -> dict[str, float]:
    """Return aggregate A-account shares, independent of seat attribution."""
    shares: dict[str, float] = {}
    for symbol, value in _dict_or_empty(account_config.get("positions")).items():
        row = _dict_or_empty(value)
        quantity = _finite_float(row.get("shares"))
        if quantity is not None and quantity > 0.0:
            shares[str(symbol)] = float(quantity)
    return shares


def _account_order_builder_snapshot(*, account_config: Mapping[str, object]) -> JsonDict:
    """Build the single synthetic seat context consumed by the existing order builder."""
    total_value = max(0.0, _finite_float(account_config.get("total_value")) or 0.0)
    cash = max(0.0, _finite_float(account_config.get("cash")) or 0.0)
    return {
        "facts_only": True,
        "read_only": True,
        "as_of_date": str(account_config.get("as_of_date") or ""),
        "seats": {
            "A": {
                "owner_trader": "A",
                "status": "active",
                "cash": cash,
                "deployable_cash": cash,
                "reserved_cash": 0.0,
                "approved_buying_power": cash,
                "feature_snapshot": {
                    "total_capital_estimate": total_value,
                },
            }
        },
    }


def _build_validated_plan_payloads(
    *,
    request_id: str,
    compact_request: Mapping[str, object],
    target_plan: Mapping[str, object],
    fallback_root: Path,
    account_config: Mapping[str, object],
    generation_config: TradingPlanGenerationConfig,
    policy_version: str,
) -> dict[str, JsonDict]:
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    as_of_date = str(decision_clock.get("as_of_date") or "")
    fingerprint = str(compact_request.get("ai_input_fingerprint") or "")
    target_seats = _dict_or_empty(target_plan.get("seats"))
    portfolio_targets = [
        _dict_or_empty(item)
        for item in _list_or_empty(target_plan.get("portfolio_targets"))
    ]
    if not portfolio_targets:
        # Older validated target artifacts predate the unified field.  Derive
        # the same max-by-symbol view once at the boundary so history remains
        # readable without reviving seat-scaled execution.
        merged: dict[str, JsonDict] = {}
        for trader in _TRADERS:
            seat = _dict_or_empty(target_seats.get(trader))
            if str(seat.get("status") or "") not in {"accepted", "fallback"}:
                continue
            for item in _list_or_empty(seat.get("targets")):
                row = _dict_or_empty(item)
                symbol = str(row.get("symbol") or "").strip()
                position = _finite_float(row.get("target_position_seat_local"))
                if not symbol or position is None:
                    continue
                existing = merged.get(symbol)
                existing_position = _finite_float(existing.get("target_position_account")) if existing else None
                if existing is None or position > float(existing_position or 0.0):
                    merged[symbol] = {
                        "symbol": symbol,
                        "target_position_account": float(position),
                        "source_traders": [trader],
                    }
                elif position == float(existing_position or 0.0):
                    sources = existing.setdefault("source_traders", [])
                    if isinstance(sources, list) and trader not in sources:
                        sources.append(trader)
        portfolio_targets = sorted(merged.values(), key=lambda row: str(row.get("symbol") or ""))
    payloads: dict[str, JsonDict] = {}
    for path in _plan_files(fallback_root):
        payload = _read_json_dict(path)
        if payload is None:
            raise ValueError(f"fallback_plan_invalid_json:{path.name}")
        payloads[path.name] = payload
    for trader in _TRADERS:
        filename = f"trading_plan_{trader}.json"
        payload = payloads.get(filename)
        if payload is None:
            raise ValueError(f"fallback_trader_plan_missing:{trader}")
        seat_plan = _dict_or_empty(target_seats.get(trader))
        targets = [_dict_or_empty(item) for item in _list_or_empty(seat_plan.get("targets"))]
        if str(seat_plan.get("status") or "") not in {"accepted", "fallback"}:
            raise ValueError(f"validated_target_seat_unavailable:{trader}")
        signals: dict[str, JsonDict] = {}
        for target in targets:
            symbol = str(target.get("symbol") or "").strip()
            local_target = _finite_float(target.get("target_position_seat_local"))
            if not symbol or local_target is None or not 0.0 <= local_target <= 1.0:
                raise ValueError(f"validated_target_row_invalid:{trader}")
            signals[symbol] = {
                **target,
                "symbol": symbol,
                "target_position": float(local_target),
                "target_position_seat_local": float(local_target),
                "target_position_semantic": "ai_seat_signal_for_attribution_only_v1",
                "owner_trader": trader,
                "seat_id": trader,
                "policy_scope": "source_signal",
            }
        trading_plan = _dict_or_empty(payload.get("trading_plan"))
        trading_plan.update(
            {
                "orders": [],
                "status": "source_signals_only",
                "source": "ai_trading_decision_source_signals_v1",
            }
        )
        payload["trading_plan"] = trading_plan
        payload["signals"] = list(signals.values())
        diagnostics_root = _dict_or_empty(payload.get("diagnostics"))
        diagnostics_root["ai_target_order_adapter"] = {
            "status": "ok",
            "decision_source": seat_plan.get("decision_source"),
            "execution_role": "source_attribution_only",
        }
        payload["diagnostics"] = diagnostics_root
    final_payload = payloads.get("trading_plan_final.json")
    if final_payload is None:
        raise ValueError("fallback_final_plan_missing")
    unified_signals: dict[str, JsonDict] = {}
    for target in portfolio_targets:
        symbol = str(target.get("symbol") or "").strip()
        position = _finite_float(target.get("target_position_account"))
        if not symbol or position is None or not 0.0 <= position <= 1.0:
            raise ValueError("validated_portfolio_target_row_invalid")
        unified_signals[symbol] = {
            **target,
            "symbol": symbol,
            "target_position": float(position),
            "target_position_account": float(position),
            "target_position_semantic": "ai_unified_account_target_v1",
            "owner_trader": "A",
            "seat_id": "A",
            # Account-level ownership uses the existing ledger vocabulary.
            # ``execution_scope`` carries the A unified-account meaning without
            # introducing a new policy_scope enum value.
            "policy_scope": "global",
            "execution_scope": "unified_a_account",
        }
    aggregate_orders, aggregate_diagnostics = build_executable_orders_from_signals(
        as_of_date=as_of_date,
        cfg=replace(
            generation_config,
            max_position_size=1.0,
            max_orders_per_trader=max(16, int(generation_config.max_orders_per_trader)),
            max_orders_per_trader_cap=max(16, int(generation_config.max_orders_per_trader_cap)),
            rebalance_scheduler_mode_requested_override="off",
            rebalance_scheduler_apply_mode_requested_override="shadow",
        ),
        portfolio={
            "total_value": account_config.get("total_value"),
            "cash": account_config.get("cash"),
        },
        shares_by_symbol=_account_shares(account_config=account_config),
        signals=unified_signals,
        seat_state_snapshot=_account_order_builder_snapshot(account_config=account_config),
        risk_hard_limits=None,
        enable_rebalance=False,
    )
    final_trading_plan = _dict_or_empty(final_payload.get("trading_plan"))
    final_trading_plan.update(
        {
            "orders": aggregate_orders,
            "status": "success" if aggregate_orders else "no_orders",
            "source": "ai_trading_decision_target_converter_v1",
        }
    )
    final_payload["trading_plan"] = final_trading_plan
    final_payload["signals"] = list(unified_signals.values())
    final_diagnostics = _dict_or_empty(final_payload.get("diagnostics"))
    final_diagnostics["ai_target_order_adapter"] = {
        "status": "ok",
        "order_builder": "build_executable_orders_from_signals",
        "execution_scope": "unified_a_account",
        "source_trader_plan_count": len(_TRADERS),
        "order_count": len(aggregate_orders),
        "order_diagnostics": dict(aggregate_diagnostics),
    }
    final_payload["diagnostics"] = final_diagnostics
    shadow_identity: JsonDict = {
        "schema_version": AI_SHADOW_PLAN_SCHEMA_VERSION,
        "as_of_date": as_of_date,
        "lane_id": AI_TRACK_ID,
        "plan_kind": "a_validated",
        "request_id": request_id,
        "ai_input_fingerprint": fingerprint,
        "policy_version": policy_version,
        "immutable": True,
    }
    for payload in payloads.values():
        payload["research_only"] = True
        payload["track_id"] = AI_TRACK_ID
        payload["shadow_plan"] = dict(shadow_identity)
        metadata = _dict_or_empty(payload.get("plan_metadata"))
        metadata.update(
            {
                "plan_type": "research_shadow",
                "evaluation_track_id": AI_TRACK_ID,
                "evaluation_target_source": "ai_trading_decision_unified_account_target",
            }
        )
        payload["plan_metadata"] = metadata
    return payloads


def _write_finalize_receipt(
    *,
    research_root: Path,
    request_id: str,
    payload: Mapping[str, object],
) -> JsonDict:
    path = research_root / "inbox" / request_id / "shadow_finalize_receipt.json"
    write_status = _write_immutable_json(path, payload)
    return {**dict(payload), "write_status": write_status, "path": path.as_posix()}


def _seal_selection_for_finalize(
    *,
    project_root: Path,
    research_root: Path,
    plan_date: str,
    execution_date: str,
    request_id: str,
    use_validated: bool,
    reuse_existing: bool = False,
) -> JsonDict:
    """Seal a request or resolve an already sealed selection without rewriting it."""

    selection_path = _selection_path(
        research_root=research_root,
        execution_date=execution_date,
    )
    if reuse_existing and selection_path.exists():
        # Rejection paths must not compete with a selection already chosen for
        # this execution date.  Validate the immutable receipt and referenced
        # plan before returning it; malformed or changed content remains a
        # hard failure.
        _load_sealed_selection_plan_root(
            research_root=research_root,
            plan_date=plan_date,
            execution_date=execution_date,
        )
        existing = _read_json_dict(selection_path)
        if existing is None:
            raise ValueError("a_execution_selection_missing_or_invalid")
        return {
            **existing,
            "write_status": "exists",
            "selection_resolution": "already_sealed",
            "selection_path": selection_path.as_posix(),
        }

    try:
        return seal_ai_trading_decision_execution_selection(
            project_root=project_root,
            research_root=research_root,
            plan_date=plan_date,
            execution_date=execution_date,
            request_id=request_id,
            use_validated=use_validated,
        )
    except ValueError as exc:
        error = str(exc)
        prefix = "immutable_json_content_conflict:"
        if not error.startswith(prefix):
            raise
        existing = _read_json_dict(selection_path)
        if existing is None:
            # Preserve the original fail-closed behavior if the conflict is
            # not backed by a readable immutable selection.
            raise
        return {
            "status": "conflict",
            "reason": "execution_date_already_sealed",
            "error": "immutable_json_content_conflict",
            "selection_path": selection_path.as_posix(),
            "request_id": request_id,
            "existing_selection": existing,
        }


def finalize_ai_trading_decision_shadow_plan(
    *,
    request_id: str,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
) -> JsonDict:
    """Validate one inbox and materialize an immutable A plan unless execution is sealed."""
    if not _REQUEST_ID_PATTERN.fullmatch(str(request_id)):
        raise ValueError("ai_trading_decision_request_id_invalid")
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "request_id": request_id,
            "research_only": True,
            "write_performed": False,
        }
    existing_finalize_receipt = _read_json_dict(
        research / "inbox" / request_id / "shadow_finalize_receipt.json"
    )
    if existing_finalize_receipt is not None:
        if str(existing_finalize_receipt.get("request_id") or "") != request_id:
            raise ValueError("shadow_finalize_receipt_identity_invalid")
        # Finalizer receipts are immutable, but the inputs they attest to can
        # be re-checked as the validator contract evolves.  Do not let an old
        # materialized status mask a now-invalid runner receipt (for example,
        # a receipt produced before the required --json flag was recorded).
        validation_recheck = validate_and_publish_ai_trading_decision_response(
            request_id=request_id,
            project_root=project,
            policy_path=policy_path,
            research_root=research,
        )
        if str(validation_recheck.get("status") or "") != "validated":
            return {
                "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
                "status": "validation_rejected",
                "request_id": request_id,
                "research_only": True,
                "track_id": AI_TRACK_ID,
                "account_write_performed": False,
                "validation": validation_recheck,
                "existing_finalize_receipt": existing_finalize_receipt,
                "write_status": "exists",
                "path": (
                    research / "inbox" / request_id / "shadow_finalize_receipt.json"
                ).as_posix(),
            }
        return {
            **existing_finalize_receipt,
            "write_status": "exists",
            "validation_recheck": {"status": "validated"},
            "path": (
                research / "inbox" / request_id / "shadow_finalize_receipt.json"
            ).as_posix(),
        }
    validation = validate_and_publish_ai_trading_decision_response(
        request_id=request_id,
        project_root=project,
        policy_path=policy_path,
        research_root=research,
    )
    if str(validation.get("status") or "") != "validated":
        runner_receipt = _read_json_dict(
            research / "inbox" / request_id / "runner_receipt.json"
        )
        selection: JsonDict = {}
        if str((runner_receipt or {}).get("status") or "") in {"success", "failed"}:
            request_identity = _request_identity_from_outbox(
                research_root=research,
                request_id=request_id,
            )
            selection = _seal_selection_for_finalize(
                project_root=project,
                research_root=research,
                plan_date=str(request_identity.get("plan_date") or ""),
                execution_date=str(request_identity.get("execution_date") or ""),
                request_id=request_id,
                use_validated=False,
                reuse_existing=True,
            )
            if str(selection.get("status") or "") == "conflict":
                return _write_finalize_receipt(
                    research_root=research,
                    request_id=request_id,
                    payload={
                        "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
                        "status": "execution_selection_conflict",
                        "request_id": request_id,
                        "research_only": True,
                        "track_id": AI_TRACK_ID,
                        "account_write_performed": False,
                        "validation": validation,
                        "execution_selection": selection,
                    },
                )
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
                "status": "validation_rejected",
                "request_id": request_id,
                "research_only": True,
                "track_id": AI_TRACK_ID,
                "account_write_performed": False,
                "validation": validation,
                "execution_selection": selection,
            },
        )
    outbox = _read_json_dict(research / "outbox" / f"{request_id}.json")
    if outbox is None:
        raise ValueError("validated_shadow_outbox_missing")
    compact_request = _dict_or_empty(outbox.get("compact_request"))
    decision_clock = _dict_or_empty(compact_request.get("decision_clock"))
    plan_day = _validate_iso_date(str(decision_clock.get("as_of_date") or ""), field="plan_date")
    execution_day = _validate_iso_date(
        str(decision_clock.get("execution_date") or ""),
        field="execution_date",
    )
    selection_path = _selection_path(research_root=research, execution_date=execution_day)
    execution_snapshot = _account_snapshot_path(research / "accounts" / AI_TRACK_ID, execution_day)
    late = selection_path.exists() or execution_snapshot.exists()
    receipt_base: JsonDict = {
        "schema_version": AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
        "research_only": True,
        "track_id": AI_TRACK_ID,
        "request_id": request_id,
        "as_of_date": plan_day,
        "execution_date": execution_day,
        "ai_input_fingerprint": compact_request.get("ai_input_fingerprint"),
        "policy_version": policy.get("policy_version"),
    }
    if late:
        existing_selection = _read_json_dict(selection_path)
        if (
            not execution_snapshot.exists()
            and existing_selection is not None
            and str(existing_selection.get("selection_source") or "") == "validated"
            and str(existing_selection.get("request_id") or "") == request_id
        ):
            # Recover a crash after sealing this exact plan but before the
            # finalizer receipt was written; never replace an execution choice.
            selected_root = _load_sealed_selection_plan_root(
                research_root=research,
                plan_date=plan_day,
                execution_date=execution_day,
            )
            selection = _seal_selection_for_finalize(
                project_root=project,
                research_root=research,
                plan_date=plan_day,
                execution_date=execution_day,
                request_id=request_id,
                use_validated=True,
            )
            if str(selection.get("status") or "") != "conflict":
                return _write_finalize_receipt(
                    research_root=research,
                    request_id=request_id,
                    payload={
                        **receipt_base,
                        "status": "materialized",
                        "validated_plan_path": selected_root.as_posix(),
                        "validated_plan_content_digest": _plan_root_digest(selected_root),
                        "execution_selection": selection,
                        "account_write_performed": False,
                    },
                )
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                **receipt_base,
                "status": "late_after_execution_seal",
                "selection_exists": selection_path.exists(),
                "execution_snapshot_exists": execution_snapshot.exists(),
                "account_write_performed": False,
            },
        )

    history_root = research / "history" / plan_day / request_id
    manifest = _read_json_dict(history_root / "manifest.json")
    target_plan = _read_json_dict(history_root / "target_portfolio.json")
    if manifest is None or target_plan is None:
        raise ValueError("validated_shadow_history_incomplete")
    if (
        str(manifest.get("status") or "") != "validated"
        or manifest.get("research_only") is not True
        or str(manifest.get("request_id") or "") != request_id
        or str(manifest.get("as_of_date") or "") != plan_day
        or str(manifest.get("ai_input_fingerprint") or "")
        != str(compact_request.get("ai_input_fingerprint") or "")
        or str(manifest.get("target_portfolio_sha256") or "") != _content_digest(target_plan)
    ):
        raise ValueError("validated_shadow_history_identity_invalid")
    target_seats = _dict_or_empty(target_plan.get("seats"))
    unavailable_seats = sorted(
        trader
        for trader in _TRADERS
        if str(_dict_or_empty(target_seats.get(trader)).get("status") or "")
        not in {"accepted", "fallback"}
    )
    if unavailable_seats:
        selection = _seal_selection_for_finalize(
            project_root=project,
            research_root=research,
            plan_date=plan_day,
            execution_date=execution_day,
            request_id=request_id,
            use_validated=False,
            reuse_existing=True,
        )
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                **receipt_base,
                "status": "materialization_rejected",
                "errors": [
                    f"validated_target_seat_unavailable:{trader}"
                    for trader in unavailable_seats
                ],
                "execution_selection": selection,
                "account_write_performed": False,
            },
        )
    account_root = research / "accounts" / AI_TRACK_ID
    account_config = build_account_config_from_rolling_snapshot(
        account_root=account_root,
        as_of_date=plan_day,
        lane_id=AI_TRACK_ID,
    )
    fallback_root = research / "plans" / AI_TRACK_ID / "fallback" / plan_day
    _validate_existing_plan_root(
        plan_root=fallback_root,
        lane_id=AI_TRACK_ID,
        as_of_date=plan_day,
        plan_kind="a_fallback",
    )
    generation_config = build_replay_plan_generation_config(
        generated_plan_root=research / "plans" / AI_TRACK_ID / "validated",
        trader_rl_serving_registry_path=trader_rl_serving_registry_path,
        evaluation_seat_allocation_mode="equal_seat",
        evaluation_target_source="policy_raw_seat_local",
        base_config=base_generation_config,
    )
    payloads = _build_validated_plan_payloads(
        request_id=request_id,
        compact_request=compact_request,
        target_plan=target_plan,
        fallback_root=fallback_root,
        account_config=account_config,
        generation_config=generation_config,
        policy_version=str(policy.get("policy_version") or ""),
    )
    target_root = research / "plans" / AI_TRACK_ID / "validated" / plan_day / request_id
    if target_root.exists():
        _validate_existing_plan_root(
            plan_root=target_root,
            lane_id=AI_TRACK_ID,
            as_of_date=plan_day,
            plan_kind="a_validated",
        )
        status = "materialized"
    else:
        staging_root = target_root.with_name(f".{request_id}.staging")
        _remove_abandoned_staging_directory(
            staging_root=staging_root,
            target_root=target_root,
        )
        staging_root.mkdir(parents=True, exist_ok=False)
        try:
            for filename, payload in payloads.items():
                _write_json_atomic(staging_root / filename, payload)
            if selection_path.exists() or execution_snapshot.exists():
                return _write_finalize_receipt(
                    research_root=research,
                    request_id=request_id,
                    payload={
                        **receipt_base,
                        "status": "late_after_execution_seal",
                        "selection_exists": selection_path.exists(),
                        "execution_snapshot_exists": execution_snapshot.exists(),
                        "account_write_performed": False,
                    },
                )
            _publish_staged_directory(staging_root=staging_root, target_root=target_root)
        finally:
            if staging_root.exists() and not target_root.exists():
                _remove_abandoned_staging_directory(
                    staging_root=staging_root,
                    target_root=target_root,
                )
        status = "materialized"
    selection = _seal_selection_for_finalize(
        project_root=project,
        research_root=research,
        plan_date=plan_day,
        execution_date=execution_day,
        request_id=request_id,
        use_validated=True,
    )
    if str(selection.get("status") or "") == "conflict":
        return _write_finalize_receipt(
            research_root=research,
            request_id=request_id,
            payload={
                **receipt_base,
                "status": "execution_selection_conflict",
                "validated_plan_path": target_root.as_posix(),
                "validated_plan_content_digest": _plan_root_digest(target_root),
                "execution_selection": selection,
                "account_write_performed": False,
            },
        )
    return _write_finalize_receipt(
        research_root=research,
        request_id=request_id,
        payload={
            **receipt_base,
            "status": status,
            "validated_plan_path": target_root.as_posix(),
            "validated_plan_content_digest": _plan_root_digest(target_root),
            "execution_selection": selection,
            "account_write_performed": False,
        },
    )


def finalize_pending_ai_trading_decision_shadow_plans(
    *,
    project_root: str | Path = ".",
    research_root: str | Path = DEFAULT_RESEARCH_ROOT,
    policy_path: str | Path = DEFAULT_POLICY_PATH,
    max_requests: int = 20,
    trader_rl_serving_registry_path: str | None = None,
    base_generation_config: TradingPlanGenerationConfig | None = None,
) -> JsonDict:
    """Finalize a bounded set of immutable runner receipts awaiting Docker validation."""
    if max_requests <= 0:
        raise ValueError("ai_shadow_finalize_max_requests_invalid")
    project = Path(project_root)
    research = _resolve_research_root(project_root=project, research_root=research_root)
    policy = _load_policy_if_enabled(project_root=project, policy_path=policy_path)
    if policy is None:
        return {
            "status": "disabled",
            "research_only": True,
            "write_performed": False,
            "processed_count": 0,
            "results": [],
        }
    inbox_root = research / "inbox"
    request_ids = sorted(
        path.name
        for path in inbox_root.iterdir()
        if path.is_dir()
        and _REQUEST_ID_PATTERN.fullmatch(path.name)
        and (path / "runner_receipt.json").is_file()
        and not (path / "shadow_finalize_receipt.json").exists()
    ) if inbox_root.is_dir() else []
    selected = request_ids[:max_requests]
    results: JsonRows = []
    for request_id in selected:
        try:
            results.append(
                finalize_ai_trading_decision_shadow_plan(
                    request_id=request_id,
                    project_root=project,
                    research_root=research,
                    policy_path=policy_path,
                    trader_rl_serving_registry_path=trader_rl_serving_registry_path,
                    base_generation_config=base_generation_config,
                )
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            results.append(
                {
                    "status": "failed",
                    "request_id": request_id,
                    "research_only": True,
                    "error": f"{type(exc).__name__}:{exc}",
                }
            )
    failed_count = sum(1 for row in results if str(row.get("status") or "") == "failed")
    return {
        "status": "failed" if failed_count else "processed" if results else "idle",
        "research_only": True,
        "processed_count": len(results),
        "failed_count": failed_count,
        "remaining_count": max(0, len(request_ids) - len(selected)),
        "results": results,
    }


__all__ = [
    "AI_EXECUTION_SELECTION_SCHEMA_VERSION",
    "AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION",
    "AI_SHADOW_PLAN_SCHEMA_VERSION",
    "finalize_ai_trading_decision_shadow_plan",
    "finalize_pending_ai_trading_decision_shadow_plans",
    "prepare_ai_trading_decision_shadow_day",
    "seal_ai_trading_decision_execution_selection",
]
